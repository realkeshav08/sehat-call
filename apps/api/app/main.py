from __future__ import annotations

import asyncio
import json
from contextlib import asynccontextmanager
from typing import Any
from uuid import UUID

from fastapi import FastAPI, HTTPException, Query
from fastapi.middleware.cors import CORSMiddleware
from sse_starlette.sse import EventSourceResponse

from .config import settings
from .db import close_pool, get_conn, init_pool
from .events import bus
from . import service as svc
from .schemas import (
    ConsentRequest,
    CreatePendingRequest,
    FeedbackRequest,
    MatchRequest,
    WalkInRequest,
)
from .voice_routes import router as voice_router
from .telephony_routes import api as telephony_router
from .exotel_stream import router as exotel_stream_router


async def soft_hold_sweeper() -> None:
    while True:
        await asyncio.sleep(5)
        try:
            with get_conn() as conn:
                released = svc.expire_due_holds(conn)
            for b in released:
                await bus.publish("booking_expired", b)
                if b.get("session_id"):
                    with get_conn() as conn:
                        updates = svc.recompute_waits(conn, UUID(str(b["session_id"])))
                    await bus.publish("queue_updated", {"updates": updates})
        except Exception:
            # Demo sweeper — never crash the API
            pass


async def tunnel_watchdog() -> None:
    """Exotel can only reach us through PUBLIC_BASE_URL; mark the phone line
    unavailable as soon as that public tunnel stops answering."""
    import httpx
    from .telephony.base import utcnow
    from .telephony.router import router as tel

    exotel = tel.providers["exotel"]
    base = settings.public_base_url.rstrip("/")
    if not base.startswith("https://"):
        return  # local-only setup: nothing public to watch
    misses = 0
    async with httpx.AsyncClient(timeout=8.0) as client:
        while True:
            try:
                ok = (await client.get(f"{base}/health")).status_code == 200
            except Exception:
                ok = False
            misses = 0 if ok else misses + 1
            if ok:
                exotel.tunnel_ok = True
            elif misses >= 2:  # two misses in a row, so a single blip is ignored
                exotel.tunnel_ok = False
            exotel.tunnel_checked_at = utcnow()
            await asyncio.sleep(30 if ok else 10)


@asynccontextmanager
async def lifespan(_: FastAPI):
    init_pool()
    tasks = [asyncio.create_task(soft_hold_sweeper()), asyncio.create_task(tunnel_watchdog())]
    yield
    for task in tasks:
        task.cancel()
    close_pool()


app = FastAPI(title="SEHAT CALL API", version="0.1.0", lifespan=lifespan)
app.add_middleware(
    CORSMiddleware,
    allow_origins=settings.origins + ["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)
app.include_router(voice_router)
app.include_router(telephony_router)
app.include_router(exotel_stream_router)


@app.get("/health")
def health() -> dict[str, Any]:
    from .telephony.router import router as tel

    tel_status = tel.status()
    return {
        "status": "ok",
        "service": "sehat-call",
        "gemini": bool(settings.gemini_api_key.strip()),
        "sarvam": bool(settings.sarvam_api_key.strip()),
        "telephony": {
            "chain": tel_status["chain"],
            "active_pstn": tel_status["active_pstn"],
            "fallback": "browser",
        },
    }


@app.get("/clinics")
def clinics(
    specialty: str | None = None,
    budget_inr: int | None = None,
    area: str | None = None,
) -> list[dict]:
    with get_conn() as conn:
        rows = svc.list_clinics(conn, specialty=specialty, budget=budget_inr, area=area)
    # annotate fee speech
    out = []
    for r in rows:
        d = dict(r)
        d["fee_spoken"] = (
            f"Rs {d['fee_inr']}" if d.get("fee_inr") is not None else "fee unknown"
        )
        out.append(d)
    return out


@app.post("/match")
def match(body: MatchRequest) -> dict[str, Any]:
    with get_conn() as conn:
        rows = svc.list_clinics(conn, specialty=body.specialty, budget=body.budget_inr, area=body.area)
    options = []
    for r in rows[:3]:
        fee = r.get("fee_inr")
        options.append(
            {
                "clinic_id": r["id"],
                "session_id": r["session_id"],
                "name": r["name"],
                "specialty": r["specialty"],
                "area": r["area"],
                "fee_inr": fee,
                "fee_spoken": f"Rs {fee}" if fee is not None else "unknown",
                "line_hi": (
                    f"{r['name']}, {r['area']}, "
                    f"{('fees Rs ' + str(fee)) if fee is not None else 'fees unknown'}"
                ),
            }
        )
    return {"options": options, "count": len(options)}


@app.get("/sessions")
def sessions() -> list[dict]:
    with get_conn() as conn:
        return svc.list_sessions(conn)


@app.post("/consent")
def consent(body: ConsentRequest) -> dict[str, Any]:
    if not body.consent_store:
        return {
            "ok": False,
            "stored": False,
            "message_hi": "Consent ke bina hum save nahi kar sakte. Call yahin rukti hai.",
            "message_en": "Without consent we cannot store. Call stops here.",
        }
    with get_conn() as conn:
        caller = svc.upsert_caller_after_consent(
            conn,
            phone=body.phone,
            language=body.language,
            consent_store=True,
            consent_feedback=body.consent_feedback,
        )
    return {"ok": True, "stored": True, "caller": caller}


@app.post("/bookings/pending")
async def create_pending(body: CreatePendingRequest) -> dict[str, Any]:
    try:
        with get_conn() as conn:
            booking = svc.create_pending(
                conn,
                phone=body.phone,
                clinic_id=body.clinic_id,
                language=body.language,
                intake_crux=body.intake_crux,
                idempotency_key=body.idempotency_key,
            )
            updates = svc.recompute_waits(conn, UUID(str(booking["session_id"])))
            booking = svc.get_booking(conn, UUID(str(booking["id"])))
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    await bus.publish("pending_created", booking)
    await bus.publish("queue_updated", {"updates": updates, "session_id": booking["session_id"]})
    return booking


@app.post("/bookings/{booking_id}/accept")
async def accept(booking_id: UUID) -> dict[str, Any]:
    try:
        with get_conn() as conn:
            booking = svc.accept_booking(conn, booking_id)
            updates = svc.recompute_waits(conn, UUID(str(booking["session_id"])))
            booking = svc.get_booking(conn, booking_id)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    await bus.publish("booking_confirmed", booking)
    await bus.publish("queue_updated", {"updates": updates, "session_id": booking["session_id"]})
    asyncio.create_task(_token_callback_if_needed(booking))
    return booking


async def _token_callback_if_needed(booking: dict[str, Any]) -> None:
    """Phone caller already hung up: call them back with the token. A caller still on
    the line hears it live from the bridge, and browser callers get an in-page callback."""
    from . import callbacks
    from .telephony.router import router as tel

import utils.transport
import utils.session
    if (booking.get("intake_crux") or {}).get("channel") != "exotel":
        return
    if tel.has_live_call(booking["phone"], pipe="exotel"):
        return
    result = await callbacks.place_token_callback(booking)
    await bus.publish("callback_placed" if result.get("ok") else "callback_failed", {
        "booking_id": str(booking["id"]), "phone": booking["phone"], "token": booking.get("token"),
        "reason": result.get("reason"),
    })


@app.post("/bookings/{booking_id}/cancel")
async def cancel(booking_id: UUID) -> dict[str, Any]:
    try:
        with get_conn() as conn:
            booking = svc.release_pending(conn, booking_id, "cancelled")
            if booking.get("session_id"):
                updates = svc.recompute_waits(conn, UUID(str(booking["session_id"])))
            else:
                updates = []
    except (LookupError, ValueError) as e:
        raise HTTPException(400, str(e)) from e
    await bus.publish("booking_cancelled", booking)
    await bus.publish("queue_updated", {"updates": updates})
    return booking


@app.post("/bookings/{booking_id}/expire")
async def expire(booking_id: UUID) -> dict[str, Any]:
    try:
        with get_conn() as conn:
            booking = svc.release_pending(conn, booking_id, "expired")
            updates = (
                svc.recompute_waits(conn, UUID(str(booking["session_id"])))
                if booking.get("session_id")
                else []
            )
    except (LookupError, ValueError) as e:
        raise HTTPException(400, str(e)) from e
    await bus.publish("booking_expired", booking)
    await bus.publish("queue_updated", {"updates": updates})
    return booking


@app.get("/desk/pending")
def desk_pending() -> list[dict[str, Any]]:
    """Pending requests across every clinic, so a request is never hidden behind
    whichever session the desk happens to be viewing."""
    with get_conn() as conn:
        rows = conn.execute(
            """SELECT b.*, c.name AS clinic_name, c.area AS clinic_area, c.city AS clinic_city
               FROM bookings b JOIN clinics c ON c.id = b.clinic_id
               WHERE b.state = 'pending' ORDER BY b.created_at"""
        ).fetchall()
    return [svc.row_booking(dict(r)) for r in rows]


@app.post("/desk/disconnect")
async def disconnect(clinic_id: UUID | None = None) -> dict[str, Any]:
    with get_conn() as conn:
        rows = svc.disconnect_clinic(conn, clinic_id)
    await bus.publish("clinic_disconnected", {"count": len(rows), "bookings": rows})
    return {"disconnected": len(rows), "bookings": rows}


@app.post("/desk/walkin")
async def walkin(body: WalkInRequest) -> dict[str, Any]:
    try:
        with get_conn() as conn:
            entry = svc.register_walkin(
                conn,
                session_id=body.session_id,
                clinic_id=body.clinic_id,
                display_name=body.display_name,
                intake_crux=body.intake_crux,
            )
            updates = svc.recompute_waits(conn, UUID(str(entry["session_id"])))
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    payload = {"entry": entry, "updates": updates, "session_id": entry["session_id"]}
    await bus.publish("walkin_registered", payload)
    await bus.publish("queue_updated", payload)
    return payload


@app.post("/bookings/{booking_id}/complete")
async def complete(booking_id: UUID, daytime_override: bool = False) -> dict[str, Any]:
    try:
        with get_conn() as conn:
            booking = svc.mark_complete(conn, booking_id, daytime_override=daytime_override)
            if booking.get("session_id"):
                updates = svc.recompute_waits(conn, UUID(str(booking["session_id"])))
            else:
                updates = []
    except (LookupError, ValueError) as e:
        raise HTTPException(400, str(e)) from e
    await bus.publish("visit_completed", booking)
    await bus.publish("queue_updated", {"updates": updates})
    return booking


@app.post("/bookings/{booking_id}/start-consult")
async def start_consult(booking_id: UUID) -> dict[str, Any]:
    try:
        with get_conn() as conn:
            entry = svc.start_consult(conn, booking_id)
            updates = svc.recompute_waits(conn, UUID(str(entry["session_id"])))
    except LookupError as e:
        raise HTTPException(404, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    await bus.publish("queue_updated", {"updates": updates, "session_id": entry["session_id"]})
    return entry


@app.post("/feedback")
def feedback(body: FeedbackRequest) -> dict[str, Any]:
    try:
        with get_conn() as conn:
            row = svc.record_feedback(
                conn, body.booking_id, body.action, body.rating, body.note
            )
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"feedback": row, "booking_unaffected": True}


@app.post("/bookings/{booking_id}/feedback-now")
def feedback_now(booking_id: UUID) -> dict[str, Any]:
    try:
        with get_conn() as conn:
            row = svc.schedule_feedback_now(conn, booking_id)
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e
    return {"feedback": row, "booking_unaffected": True, "demo_only": True}


@app.get("/bookings/{booking_id}")
def booking(booking_id: UUID) -> dict[str, Any]:
    try:
        with get_conn() as conn:
            return svc.get_booking(conn, booking_id)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


@app.get("/status")
def status(phone: str = Query(...)) -> dict[str, Any]:
    with get_conn() as conn:
        row = svc.get_status_by_phone(conn, phone)
    if not row:
        raise HTTPException(404, "No booking for phone")
    return row


@app.get("/history")
def history(phone: str = Query(...)) -> dict[str, Any]:
    with get_conn() as conn:
        events = svc.get_history(conn, phone)
    return {"phone": phone, "events": events, "note": "History is separate from live intake"}


@app.get("/board")
def board(session_id: UUID | None = None) -> dict[str, Any]:
    try:
        with get_conn() as conn:
            return svc.get_board(conn, session_id)
    except LookupError as e:
        raise HTTPException(404, str(e)) from e


@app.get("/events")
async def events():
    queue = bus.subscribe()

    async def gen():
        try:
            yield {"event": "ready", "data": json.dumps({"ok": True})}
            while True:
                msg = await queue.get()
                yield {"event": "sehat", "data": msg}
        finally:
            bus.unsubscribe(queue)

    return EventSourceResponse(gen())
