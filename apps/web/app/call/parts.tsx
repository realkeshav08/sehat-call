"use client";

import { useEffect, useRef } from "react";

export type Line = { role: "caller" | "assistant" | "system"; text: string };
export type Lang = "hi" | "en";

const STATE_LABEL: Record<string, { label: string; tone: string }> = {
  pending: { label: "Awaiting clinic", tone: "amber" },
  confirmed: { label: "Confirmed", tone: "green" },
  completed: { label: "Visit completed", tone: "green" },
  disconnected: { label: "Clinic unreachable", tone: "red" },
  expired: { label: "Request expired", tone: "grey" },
  cancelled: { label: "Cancelled", tone: "grey" },
};

export function StateChip({ state }: { state?: string }) {
  const s = (state && STATE_LABEL[state]) || { label: "No request yet", tone: "grey" };
  return <span className={`chip chip-${s.tone}`}>{s.label}</span>;
}

export function BookingCard({ booking, title = "Booking" }: { booking: any; title?: string }) {
  const crux = booking?.intake_crux || {};
  return (
    <section className="card">
      <div className="card-head">
        <h2>{title}</h2>
        <StateChip state={booking?.state} />
      </div>
      {booking?.token != null && (
        <div className={`token-hero ${booking.state === "confirmed" || booking.state === "completed" ? "is-ok" : ""}`} key={booking.token}>
          <span>Token</span>
          <strong className="mono">{booking.token}</strong>
        </div>
      )}
      {booking ? (
        <dl className="facts">
          <div><dt>Token</dt><dd className="mono">{booking.token ?? "—"}</dd></div>
          <div>
            <dt>Estimated wait</dt>
            <dd>{booking.wait_minutes_low != null ? `${booking.wait_minutes_low}–${booking.wait_minutes_high} min` : "—"}</dd>
          </div>
          <div><dt>Need</dt><dd>{[crux.specialty, crux.budget_inr != null ? `₹${crux.budget_inr}` : null, crux.area].filter(Boolean).join(" · ") || "—"}</dd></div>
          <div><dt>Payment</dt><dd>At the clinic</dd></div>
        </dl>
      ) : (
        <p className="empty">The request appears here once the caller picks a clinic. It stays unconfirmed until the desk accepts it.</p>
      )}
    </section>
  );
}

export function Transcript({ lines, empty, typing = false, speaking = false }: {
  lines: Line[]; empty: string; typing?: boolean; speaking?: boolean;
}) {
  const box = useRef<HTMLDivElement>(null);
  useEffect(() => {
    const el = box.current;
    if (el) el.scrollTo({ top: el.scrollHeight, behavior: "smooth" });
  }, [lines.length, typing]);
  const lastAssistant = lines.map((l) => l.role).lastIndexOf("assistant");
  return (
    <div className="transcript" aria-live="polite" ref={box}>
      {lines.length === 0 && !typing && (
        <div className="transcript-empty">
          <span className="transcript-empty-icon" aria-hidden="true">
            <svg width="22" height="22" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.75" strokeLinecap="round" strokeLinejoin="round"><path d="M21 12a8 8 0 0 1-11.6 7.1L4 20l1-4.6A8 8 0 1 1 21 12z" /></svg>
          </span>
          <p>{empty}</p>
        </div>
      )}
      {lines.map((l, i) =>
        l.role === "system" ? (
          <div key={i} className="t-system">{l.text}</div>
        ) : (
          <div key={i} className={`t-line t-${l.role} ${speaking && i === lastAssistant ? "is-speaking" : ""}`}>
            <span className="t-avatar" aria-hidden="true">{l.role === "caller" ? "C" : "SC"}</span>
            <div className="t-body">
              <span className="t-who">
                {l.role === "caller" ? "Caller" : "Assistant"}
                {speaking && i === lastAssistant && <span className="t-live"><i /><i /><i /> speaking</span>}
              </span>
              <p>{l.text}</p>
            </div>
          </div>
        ),
      )}
      {typing && (
        <div className="t-line t-assistant t-typing">
          <span className="t-avatar" aria-hidden="true">SC</span>
          <div className="t-body"><p><span className="dots"><i /><i /><i /></span></p></div>
        </div>
      )}
    </div>
  );
}

/** What the assistant says, unprompted, when the desk changes a booking. */
export function bookingAnnouncement(prev: any, next: any, lang: Lang): { line: string; kind: "state" | "wait" } | null {
  if (!prev || !next) return null;
  if (prev.state !== next.state) {
    const line = lang === "hi" ? next.spoken?.line_hi : next.spoken?.line_en;
    return line ? { line, kind: "state" } : null;
  }
  const waitChanged =
    prev.wait_minutes_low !== next.wait_minutes_low || prev.wait_minutes_high !== next.wait_minutes_high;
  if (!waitChanged || !["pending", "confirmed"].includes(next.state) || next.wait_minutes_low == null) return null;
  const band = `${next.wait_minutes_low} se ${next.wait_minutes_high}`;
  const bandEn = `${next.wait_minutes_low} to ${next.wait_minutes_high}`;
  const line = next.state === "pending"
    ? lang === "hi"
      ? `Queue mein naya patient aaya hai. Anumanit wait ab ${band} minute hai. Booking abhi bhi clinic ki manzoori ka intezaar kar rahi hai.`
      : `Someone joined the queue. The estimated wait is now ${bandEn} minutes. Your request is still awaiting the clinic.`
    : lang === "hi"
      ? `Queue update: ab lagbhag ${band} minute ka wait hai.`
      : `Queue update: the wait is now about ${bandEn} minutes.`;
  return { line, kind: "wait" };
}

export function formatClock(seconds: number) {
  const m = Math.floor(seconds / 60);
  const s = seconds % 60;
  return `${String(m).padStart(2, "0")}:${String(s).padStart(2, "0")}`;
}
