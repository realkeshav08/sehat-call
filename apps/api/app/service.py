"""Relay Core — booking state machine, soft-hold, wait bands, spoken templates."""

from __future__ import annotations

import json
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo
from typing import Any
from uuid import UUID, uuid4

from psycopg import Connection
from psycopg.types.json import Json

from .config import settings
from .schemas import SpokenConfirm


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


def next_feedback_slot(now: datetime, daytime_override: bool = False) -> datetime:
    """The next allowed contact time, 09:00–20:00 Asia/Kolkata."""
    if daytime_override:
        return now
    local = now.astimezone(ZoneInfo("Asia/Kolkata"))
    if local.hour < 9:
        local = local.replace(hour=9, minute=0, second=0, microsecond=0)
    elif local.hour >= 20:
        local = (local + timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    return local.astimezone(timezone.utc)


def wait_band(position: int, mean_minutes: int) -> tuple[int, int]:
    """Speak wait as a band from position × mean consult time — never exact clock."""
    if position <= 0:
        return 0, max(5, mean_minutes)
    low = max(5, int((position - 1) * mean_minutes * 0.8))
    high = max(low + 5, int(position * mean_minutes * 1.2))
    return low, high


def spoken_for(state: str, token: int | None, low: int | None, high: int | None) -> SpokenConfirm:
    if state == "confirmed" and token is not None:
        band = f"{low}-{high} minute" if low is not None and high is not None else "thodi der"
        return SpokenConfirm(
            can_confirm=True,
            state="confirmed",
            token=token,
            wait_low=low,
            wait_high=high,
            line_hi=(
                f"Clinic ne aapki booking accept kar li hai. Aapka token {token} hai. "
                f"Abhi lagbhag {band} ka wait ho sakta hai. Payment clinic par hi kijiye."
            ),
            line_en=(
                f"The clinic has accepted your booking. Your token is {token}. "
                f"The estimated wait is {band}. Please pay at the clinic."
            ),
        )
    if state == "pending":
        return SpokenConfirm(
            can_confirm=False,
            state="pending",
            line_hi="Aapki request clinic ko bhej di hai. Clinic ki manzoori ke baad hi booking confirm hogi.",
            line_en="I've sent your request to the clinic. Your booking is only confirmed after they accept it.",
        )
    if state == "disconnected":
        return SpokenConfirm(
            can_confirm=False,
            state="disconnected",
            line_hi="Clinic se abhi connection nahi ho pa raha, isliye main booking confirm nahi kar sakta. Thodi der baad phir koshish kijiye.",
            line_en="I can't reach the clinic right now, so I can't confirm your booking. Please try again later.",
        )
    if state in ("expired", "cancelled"):
        return SpokenConfirm(
            can_confirm=False,
            state=state,  # type: ignore[arg-type]
            line_hi="Aapki request band ho gayi hai aur seat free ho gayi. Koi token nahi bana. Chahein to dobara request kar sakte hain.",
            line_en="Your request has ended and the place is free. No token was issued. You can try again.",
        )
    if state == "completed":
        return SpokenConfirm(
            can_confirm=False,
            state="completed",
            line_hi="Aapki visit poori ho gayi. Feedback dena aapki marzi hai; skip karne se booking par koi asar nahi padega.",
            line_en="Your visit is complete. Feedback is optional; skipping it won't change your booking.",
        )
    return SpokenConfirm(
        can_confirm=False,
        state="pending",
        line_hi="Status abhi clear nahi hai.",
        line_en="Status is not clear yet.",
    )


def row_booking(r: dict[str, Any]) -> dict[str, Any]:
    spoken = spoken_for(
        r["state"], r.get("token"), r.get("wait_minutes_low"), r.get("wait_minutes_high")
    )
    return {**r, "spoken": spoken.model_dump()}


def list_clinics(
    conn: Connection, specialty: str | None = None,
    budget: int | None = None, area: str | None = None,
) -> list[dict]:
    q = """
      SELECT c.*, s.id AS session_id, s.label AS session_label, s.mean_consult_minutes
      FROM clinics c
      JOIN sessions s ON s.clinic_id = c.id AND s.open = TRUE
      WHERE c.active = TRUE
    """
    params: list[Any] = []
    if specialty:
        q += " AND (c.specialty ILIKE %s OR %s = ANY(c.services))"
        params.extend([specialty, specialty.lower()])
    if area:
        q += " AND (c.city ILIKE %s OR c.area ILIKE %s)"
        params.extend([f"%{area.strip()}%", f"%{area.strip()}%"])
    q += " ORDER BY c.fee_inr NULLS LAST, c.name"
    rows = conn.execute(q, params).fetchall()
    if budget is not None:
        matched = [r for r in rows if r["fee_inr"] is not None and r["fee_inr"] <= budget]
        # Missing fees are displayed as unknown, never described as within budget.
        unknowns = [r for r in rows if r["fee_inr"] is None]
        return matched + unknowns
    return list(rows)


def list_sessions(conn: Connection) -> list[dict]:
    return list(conn.execute(
        """SELECT s.id, s.clinic_id, s.label, s.open, c.name AS clinic_name
           FROM sessions s JOIN clinics c ON c.id = s.clinic_id
           WHERE s.open = TRUE ORDER BY c.name"""
    ).fetchall())


def upsert_caller_after_consent(
    conn: Connection,
    phone: str,
    language: str,
    consent_store: bool,
    consent_feedback: bool,
) -> dict[str, Any] | None:
    if not consent_store:
        return None
    row = conn.execute(
        """
        INSERT INTO callers (phone, consent_store, consent_feedback, language)
        VALUES (%s, %s, %s, %s)
        ON CONFLICT (phone) DO UPDATE SET
          consent_store = EXCLUDED.consent_store,
          consent_feedback = EXCLUDED.consent_feedback,
          language = EXCLUDED.language,
          updated_at = NOW()
        RETURNING *
        """,
        (phone, True, consent_feedback, language),
    ).fetchone()
    conn.commit()
    return dict(row) if row else None


def create_pending(
    conn: Connection,
    phone: str,
    clinic_id: UUID,
    language: str,
    intake_crux: dict[str, Any],
    idempotency_key: str | None,
) -> dict[str, Any]:
    if idempotency_key:
        existing = conn.execute(
            "SELECT * FROM bookings WHERE idempotency_key = %s", (idempotency_key,)
        ).fetchone()
        if existing:
            return row_booking(dict(existing))

    session = conn.execute(
        "SELECT * FROM sessions WHERE clinic_id = %s AND open = TRUE LIMIT 1 FOR UPDATE",
        (str(clinic_id),),
    ).fetchone()
    if not session:
        raise ValueError("No open session for clinic")

    caller = conn.execute("SELECT * FROM callers WHERE phone = %s", (phone,)).fetchone()
    if not caller or not caller["consent_store"]:
        raise PermissionError("Consent required before store")
    if _waiting_count(conn, str(session["id"])) >= session["capacity"]:
        raise ValueError("Session queue is full")

    hold_until = utcnow() + timedelta(seconds=settings.soft_hold_seconds)
    key = idempotency_key or f"pending-{uuid4()}"

    booking = conn.execute(
        """
        INSERT INTO bookings (
          caller_id, clinic_id, session_id, phone, language, state, source,
          idempotency_key, soft_hold_until, intake_crux
        ) VALUES (%s,%s,%s,%s,%s,'pending','phone',%s,%s,%s)
        RETURNING *
        """,
        (
            str(caller["id"]),
            str(clinic_id),
            str(session["id"]),
            phone,
            language,
            key,
            hold_until,
            Json(intake_crux),
        ),
    ).fetchone()

    # Soft-hold seat on queue (no token yet)
    conn.execute(
        """
        INSERT INTO queue_entries (
          session_id, booking_id, source, display_name, phone, state, position, intake_crux
        ) VALUES (%s,%s,'phone',%s,%s,'soft_hold', NULL, %s)
        """,
        (
            str(session["id"]),
            str(booking["id"]),
            f"Phone {phone[-4:]}",
            phone,
            Json(intake_crux),
        ),
    )

    conn.execute(
        """
        INSERT INTO intake (caller_id, booking_id, crux)
        VALUES (%s,%s,%s)
        """,
        (str(caller["id"]), str(booking["id"]), Json(intake_crux)),
    )

    conn.execute(
        """
        INSERT INTO history_events (caller_id, phone, booking_id, event_type, payload)
        VALUES (%s,%s,%s,'pending_created',%s)
        """,
        (
            str(caller["id"]),
            phone,
            str(booking["id"]),
            Json({"clinic_id": str(clinic_id)}),
        ),
    )
    conn.commit()
    return row_booking(dict(booking))


def _next_token(conn: Connection, session_id: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(MAX(token), 0) AS m FROM queue_entries WHERE session_id = %s",
        (session_id,),
    ).fetchone()
    return int(row["m"]) + 1


def _waiting_count(conn: Connection, session_id: str) -> int:
    row = conn.execute(
        """
        SELECT COUNT(*) AS c FROM queue_entries
        WHERE session_id = %s AND state IN ('waiting', 'in_consult', 'soft_hold')
        """,
        (session_id,),
    ).fetchone()
    return int(row["c"])


def accept_booking(conn: Connection, booking_id: UUID) -> dict[str, Any]:
    # Serialize token assignment with walk-ins and other accepts in this session.
    target = conn.execute(
        "SELECT session_id FROM bookings WHERE id = %s", (str(booking_id),)
    ).fetchone()
    if not target:
        raise LookupError("Booking not found")
    conn.execute("SELECT id FROM sessions WHERE id = %s FOR UPDATE", (str(target["session_id"]),))
    booking = conn.execute(
        "SELECT * FROM bookings WHERE id = %s FOR UPDATE", (str(booking_id),)
    ).fetchone()
    if not booking:
        raise LookupError("Booking not found")
    if booking["state"] == "confirmed":
        return row_booking(dict(booking))
    if booking["state"] != "pending":
        raise ValueError(f"Cannot accept booking in state {booking['state']}")
    if booking["soft_hold_until"] and booking["soft_hold_until"] <= utcnow():
        release_pending(conn, booking_id, "expired")
        raise ValueError("Pending hold expired before Accept")

    session = conn.execute(
        "SELECT * FROM sessions WHERE id = %s", (str(booking["session_id"]),)
    ).fetchone()
    mean = session["mean_consult_minutes"] if session else settings.mean_consult_minutes

    token = _next_token(conn, str(booking["session_id"]))
    # position ≈ people ahead after accept
    ahead = _waiting_count(conn, str(booking["session_id"]))
    # soft_hold for this booking counts in ahead; position for wait = waiting ahead of this one
    soft = conn.execute(
        """
        SELECT id FROM queue_entries
        WHERE booking_id = %s AND state = 'soft_hold'
        """,
        (str(booking_id),),
    ).fetchone()
    position = max(1, ahead)  # includes this soft hold
    low, high = wait_band(position, mean)

    updated = conn.execute(
        """
        UPDATE bookings SET
          state = 'confirmed',
          token = %s,
          wait_minutes_low = %s,
          wait_minutes_high = %s,
          soft_hold_until = NULL,
          updated_at = NOW()
        WHERE id = %s
        RETURNING *
        """,
        (token, low, high, str(booking_id)),
    ).fetchone()

    conn.execute(
        """
        UPDATE queue_entries SET
          state = 'waiting',
          token = %s,
          position = %s,
          updated_at = NOW()
        WHERE booking_id = %s AND state = 'soft_hold'
        """,
        (token, position, str(booking_id)),
    )
    if not soft:
        conn.execute(
            """
            INSERT INTO queue_entries (
              session_id, booking_id, source, display_name, phone, token, state, position, intake_crux
            ) VALUES (%s,%s,'phone',%s,%s,%s,'waiting',%s,%s)
            """,
            (
                str(booking["session_id"]),
                str(booking_id),
                f"Phone {booking['phone'][-4:]}",
                booking["phone"],
                token,
                position,
                Json(booking["intake_crux"] or {}),
            ),
        )

    conn.execute(
        """
        INSERT INTO history_events (caller_id, phone, booking_id, event_type, payload)
        VALUES (%s,%s,%s,'confirmed',%s)
        """,
        (
            str(booking["caller_id"]) if booking["caller_id"] else None,
            booking["phone"],
            str(booking_id),
            Json({"token": token, "wait": [low, high]}),
        ),
    )
    conn.commit()
    return row_booking(dict(updated))


def release_pending(conn: Connection, booking_id: UUID, new_state: str) -> dict[str, Any]:
    if new_state not in ("expired", "cancelled"):
        raise ValueError("new_state must be expired or cancelled")
    booking = conn.execute(
        "SELECT * FROM bookings WHERE id = %s FOR UPDATE", (str(booking_id),)
    ).fetchone()
    if not booking:
        raise LookupError("Booking not found")
    if booking["state"] != "pending":
        raise ValueError(f"Cannot release booking in state {booking['state']}")

    updated = conn.execute(
        """
        UPDATE bookings SET state = %s, soft_hold_until = NULL, updated_at = NOW()
        WHERE id = %s RETURNING *
        """,
        (new_state, str(booking_id)),
    ).fetchone()

    conn.execute(
        """
        UPDATE queue_entries SET state = 'released', updated_at = NOW()
        WHERE booking_id = %s AND state = 'soft_hold'
        """,
        (str(booking_id),),
    )
    conn.execute(
        """
        INSERT INTO history_events (caller_id, phone, booking_id, event_type, payload)
        VALUES (%s,%s,%s,%s,'{}'::jsonb)
        """,
        (
            str(booking["caller_id"]) if booking["caller_id"] else None,
            booking["phone"],
            str(booking_id),
            new_state,
        ),
    )
    conn.commit()
    return row_booking(dict(updated))


def disconnect_clinic(conn: Connection, clinic_id: UUID | None = None) -> list[dict]:
    """Any pending for clinic (or all) become disconnected — refuse fake confirm."""
    if clinic_id:
        rows = conn.execute(
            """
            UPDATE bookings SET state = 'disconnected', soft_hold_until = NULL,
              disconnect_reason = 'clinic_disconnect', updated_at = NOW()
            WHERE state = 'pending' AND clinic_id = %s
            RETURNING *
            """,
            (str(clinic_id),),
        ).fetchall()
    else:
        rows = conn.execute(
            """
            UPDATE bookings SET state = 'disconnected', soft_hold_until = NULL,
              disconnect_reason = 'clinic_disconnect', updated_at = NOW()
            WHERE state = 'pending'
            RETURNING *
            """
        ).fetchall()

    ids = [str(r["id"]) for r in rows]
    if ids:
        conn.execute(
            """
            UPDATE queue_entries SET state = 'released', updated_at = NOW()
            WHERE booking_id = ANY(%s::uuid[]) AND state = 'soft_hold'
            """,
            (ids,),
        )
    conn.commit()
    return [row_booking(dict(r)) for r in rows]


def register_walkin(
    conn: Connection,
    session_id: UUID | None,
    clinic_id: UUID | None,
    display_name: str,
    intake_crux: dict[str, Any],
) -> dict[str, Any]:
    if session_id:
        session = conn.execute(
            "SELECT * FROM sessions WHERE id = %s AND open = TRUE FOR UPDATE", (str(session_id),)
        ).fetchone()
    elif clinic_id:
        session = conn.execute(
            "SELECT * FROM sessions WHERE clinic_id = %s AND open = TRUE LIMIT 1 FOR UPDATE",
            (str(clinic_id),),
        ).fetchone()
    else:
        session = conn.execute(
            "SELECT * FROM sessions WHERE open = TRUE ORDER BY created_at LIMIT 1 FOR UPDATE"
        ).fetchone()
    if not session:
        raise ValueError("No open session")
    if _waiting_count(conn, str(session["id"])) >= session["capacity"]:
        raise ValueError("Session queue is full")

    token = _next_token(conn, str(session["id"]))
    waiting = conn.execute(
        """
        SELECT COUNT(*) AS c FROM queue_entries
        WHERE session_id = %s AND state IN ('waiting', 'in_consult')
        """,
        (str(session["id"]),),
    ).fetchone()
    position = int(waiting["c"]) + 1
    mean = session["mean_consult_minutes"]
    low, high = wait_band(position, mean)

    entry = conn.execute(
        """
        INSERT INTO queue_entries (
          session_id, source, display_name, token, state, position, intake_crux
        ) VALUES (%s,'walkin',%s,%s,'waiting',%s,%s)
        RETURNING *
        """,
        (
            str(session["id"]),
            display_name,
            token,
            position,
            Json(intake_crux),
        ),
    ).fetchone()
    conn.commit()
    out = dict(entry)
    out["wait_minutes_low"] = low
    out["wait_minutes_high"] = high
    out["wait_band"] = f"{low}-{high} min"
    out["session_id"] = session["id"]
    return out


def recompute_waits(conn: Connection, session_id: UUID) -> list[dict]:
    session = conn.execute(
        "SELECT * FROM sessions WHERE id = %s", (str(session_id),)
    ).fetchone()
    mean = session["mean_consult_minutes"] if session else settings.mean_consult_minutes
    rows = conn.execute(
        """
        SELECT * FROM queue_entries
        WHERE session_id = %s AND state IN ('waiting', 'in_consult', 'soft_hold')
        ORDER BY
          CASE WHEN token IS NULL THEN 1 ELSE 0 END,
          token NULLS LAST,
          created_at
        """,
        (str(session_id),),
    ).fetchall()
    updates = []
    for i, r in enumerate(rows, start=1):
        low, high = wait_band(i, mean)
        if r["booking_id"] and r["state"] in ("waiting", "in_consult", "soft_hold"):
            conn.execute(
                """
                UPDATE bookings SET wait_minutes_low = %s, wait_minutes_high = %s, updated_at = NOW()
                WHERE id = %s AND state IN ('pending', 'confirmed')
                """,
                (low, high, str(r["booking_id"])),
            )
        conn.execute(
            "UPDATE queue_entries SET position = %s, updated_at = NOW() WHERE id = %s",
            (i, str(r["id"])),
        )
        updates.append(
            {
                "queue_id": str(r["id"]),
                "booking_id": str(r["booking_id"]) if r["booking_id"] else None,
                "position": i,
                "wait_low": low,
                "wait_high": high,
                "token": r["token"],
                "source": r["source"],
            }
        )
    conn.commit()
    return updates


def start_consult(conn: Connection, booking_id: UUID) -> dict[str, Any]:
    booking = conn.execute(
        "SELECT * FROM bookings WHERE id = %s FOR UPDATE", (str(booking_id),)
    ).fetchone()
    if not booking:
        raise LookupError("Booking not found")
    if booking["state"] != "confirmed":
        raise ValueError("Only confirmed bookings can start consult")
    entry = conn.execute(
        """UPDATE queue_entries SET state = 'in_consult', updated_at = NOW()
           WHERE booking_id = %s AND state = 'waiting' RETURNING *""",
        (str(booking_id),),
    ).fetchone()
    if not entry:
        raise ValueError("Booking is not waiting")
    conn.commit()
    return dict(entry)


def get_board(conn: Connection, session_id: UUID | None = None) -> dict[str, Any]:
    if session_id:
        session = conn.execute(
            """
            SELECT s.*, c.name AS clinic_name, c.specialty
            FROM sessions s JOIN clinics c ON c.id = s.clinic_id
            WHERE s.id = %s
            """,
            (str(session_id),),
        ).fetchone()
    else:
        session = conn.execute(
            """
            SELECT s.*, c.name AS clinic_name, c.specialty
            FROM sessions s JOIN clinics c ON c.id = s.clinic_id
            WHERE s.open = TRUE
            ORDER BY s.created_at LIMIT 1
            """
        ).fetchone()
    if not session:
        raise LookupError("No session")

    rows = conn.execute(
        """
        SELECT * FROM queue_entries
        WHERE session_id = %s AND state IN ('soft_hold', 'waiting', 'in_consult')
        ORDER BY
          CASE WHEN token IS NULL THEN 1 ELSE 0 END,
          token NULLS LAST,
          created_at
        """,
        (str(session["id"]),),
    ).fetchall()

    mean = session["mean_consult_minutes"]
    out_rows = []
    for i, r in enumerate(rows, start=1):
        low, high = wait_band(i, mean)
        d = dict(r)
        d["wait_band"] = f"{low}-{high} min"
        out_rows.append(d)

    pending = conn.execute(
        """
        SELECT * FROM bookings
        WHERE session_id = %s AND state = 'pending'
        ORDER BY created_at
        """,
        (str(session["id"]),),
    ).fetchall()

    return {
        "session_id": session["id"],
        "clinic_name": session["clinic_name"],
        "specialty": session["specialty"],
        "mean_consult_minutes": mean,
        "rows": out_rows,
        "active_pending": [row_booking(dict(p)) for p in pending],
    }


def get_booking(conn: Connection, booking_id: UUID) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM bookings WHERE id = %s", (str(booking_id),)).fetchone()
    if not row:
        raise LookupError("Booking not found")
    return row_booking(dict(row))


def get_status_by_phone(conn: Connection, phone: str) -> dict[str, Any] | None:
    row = conn.execute(
        """
        SELECT * FROM bookings WHERE phone = %s
        ORDER BY created_at DESC LIMIT 1
        """,
        (phone,),
    ).fetchone()
    return row_booking(dict(row)) if row else None


def mark_complete(conn: Connection, booking_id: UUID, daytime_override: bool = False) -> dict[str, Any]:
    booking = conn.execute(
        "SELECT * FROM bookings WHERE id = %s FOR UPDATE", (str(booking_id),)
    ).fetchone()
    if not booking:
        raise LookupError("Booking not found")
    if booking["state"] not in ("confirmed",):
        raise ValueError("Only confirmed bookings can complete")

    updated = conn.execute(
        """
        UPDATE bookings SET state = 'completed', updated_at = NOW()
        WHERE id = %s RETURNING *
        """,
        (str(booking_id),),
    ).fetchone()
    conn.execute(
        """
        UPDATE queue_entries SET state = 'done', updated_at = NOW()
        WHERE booking_id = %s
        """,
        (str(booking_id),),
    )

    consent = conn.execute(
        "SELECT consent_feedback FROM callers WHERE id = %s", (str(booking["caller_id"]),)
    ).fetchone()
    scheduled = next_feedback_slot(utcnow(), daytime_override) if consent and consent["consent_feedback"] else None
    if scheduled:
        conn.execute(
            """INSERT INTO feedback (booking_id, status, scheduled_for)
               VALUES (%s, 'pending', %s)""",
            (str(booking_id), scheduled),
        )
    conn.execute(
        """
        INSERT INTO history_events (caller_id, phone, booking_id, event_type, payload)
        VALUES (%s,%s,%s,'completed',%s)
        """,
        (
            str(booking["caller_id"]) if booking["caller_id"] else None,
            booking["phone"],
            str(booking_id),
            Json({"feedback_scheduled_for": scheduled.isoformat() if scheduled else None}),
        ),
    )
    conn.commit()
    return {**row_booking(dict(updated)), "feedback_scheduled_for": scheduled}


def schedule_feedback_now(conn: Connection, booking_id: UUID) -> dict[str, Any]:
    """Daytime demo override for an opted-in, completed visit; no outgoing call."""
    booking = conn.execute(
        """SELECT b.state, c.consent_feedback FROM bookings b
           JOIN callers c ON c.id = b.caller_id WHERE b.id = %s""",
        (str(booking_id),),
    ).fetchone()
    if not booking or booking["state"] != "completed":
        raise ValueError("Complete the visit before running feedback")
    if not booking["consent_feedback"]:
        raise PermissionError("Caller did not opt in to feedback contact")
    row = conn.execute(
        """UPDATE feedback SET scheduled_for = NOW()
           WHERE booking_id = %s AND status = 'pending' RETURNING *""",
        (str(booking_id),),
    ).fetchone()
    if not row:
        raise ValueError("No pending feedback to run")
    conn.commit()
    return dict(row)


def record_feedback(
    conn: Connection,
    booking_id: UUID,
    action: str,
    rating: int | None,
    note: str | None,
) -> dict[str, Any]:
    status_map = {
        "complete": "completed",
        "skip": "skipped",
        "decline": "declined",
        "no_answer": "no_answer",
    }
    status = status_map[action]
    booking = conn.execute(
        """SELECT b.state, c.consent_feedback FROM bookings b
           JOIN callers c ON c.id = b.caller_id WHERE b.id = %s""",
        (str(booking_id),),
    ).fetchone()
    if not booking or booking["state"] != "completed":
        raise ValueError("Feedback requires a completed visit")
    if not booking["consent_feedback"]:
        raise PermissionError("Caller did not opt in to feedback contact")
    row = conn.execute(
        """
        UPDATE feedback SET
          status = %s,
          rating = %s,
          note = %s,
          completed_at = NOW()
        WHERE booking_id = %s
        RETURNING *
        """,
        (status, rating, note, str(booking_id)),
    ).fetchone()
    if not row:
        row = conn.execute(
            """
            INSERT INTO feedback (booking_id, status, rating, note, completed_at)
            VALUES (%s,%s,%s,%s,NOW()) RETURNING *
            """,
            (str(booking_id), status, rating, note),
        ).fetchone()
    # Explicit: feedback never mutates booking state.
    conn.execute(
        """
        INSERT INTO history_events (phone, booking_id, event_type, payload)
        SELECT phone, id, 'feedback', %s FROM bookings WHERE id = %s
        """,
        (
            Json({"status": status, "booking_unchanged": True, "state": booking["state"] if booking else None}),
            str(booking_id),
        ),
    )
    conn.commit()
    return dict(row)


def get_history(conn: Connection, phone: str) -> list[dict]:
    """Separate history panel — not live intake form."""
    return list(
        conn.execute(
            """
            SELECT * FROM history_events
            WHERE phone = %s
            ORDER BY created_at DESC
            LIMIT 50
            """,
            (phone,),
        ).fetchall()
    )


def expire_due_holds(conn: Connection) -> list[dict]:
    due = conn.execute(
        """
        SELECT id FROM bookings
        WHERE state = 'pending' AND soft_hold_until IS NOT NULL AND soft_hold_until < NOW()
        """
    ).fetchall()
    released = []
    for r in due:
        released.append(release_pending(conn, UUID(str(r["id"])), "expired"))
    return released
