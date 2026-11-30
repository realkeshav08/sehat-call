"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, apiBase } from "@/lib/api";
import Icon from "../components/Icon";
import FlowMap from "./FlowMap";
import { BookingCard, Line, Transcript } from "./parts";

/**
 * Live view of real phone calls arriving through the Exotel Voicebot bridge.
 * Audio stays on the phone; this page shows what the assistant heard and said.
 */
export default function PhoneMonitor({ tel, onUseBrowser }: { tel: any; onUseBrowser: () => void }) {
  const [calls, setCalls] = useState<any[]>([]);
  const [selectedId, setSelectedId] = useState<string | null>(null);
  const [booking, setBooking] = useState<any>(null);
  const userPicked = useRef(false);

  const exotel = tel?.pipes?.find((p: any) => p.name === "exotel");
  const number = exotel?.virtual_number as string | undefined;

  const load = useCallback(async () => {
    try {
      const list = await api.calls({ pipe: "exotel", active: false });
      setCalls(list);
      setSelectedId((cur) => {
        const live = list.find((c) => c.state !== "ended");
        if (!userPicked.current && live) return live.id;
        return cur && list.some((c) => c.id === cur) ? cur : list[0]?.id ?? null;
      });
    } catch { /* API offline is shown in the header */ }
  }, []);

  useEffect(() => {
    load();
    const t = setInterval(load, 3000);
    const es = new EventSource(`${apiBase()}/events`);
    es.addEventListener("sehat", (ev) => {
      try {
        const data = JSON.parse((ev as MessageEvent).data);
        const pipe = data.payload?.pipe;
        if (["call_connected", "call_ended", "call_turn"].includes(data.type) && pipe === "exotel") load();
        if (["booking_confirmed", "booking_cancelled", "booking_expired", "queue_updated", "clinic_disconnected"].includes(data.type)) load();
      } catch { /* ignore */ }
    });
    return () => { clearInterval(t); es.close(); };
  }, [load]);

  const call = calls.find((c) => c.id === selectedId) || null;
  const live = calls.find((c) => c.state !== "ended");
  const bookingId: string | undefined = call?.meta?.booking_id;

  useEffect(() => {
    if (!bookingId) { setBooking(null); return; }
    let alive = true;
    const fetchIt = () => api.booking(bookingId).then((b) => alive && setBooking(b)).catch(() => null);
    fetchIt();
    const t = setInterval(fetchIt, 2500);
    return () => { alive = false; clearInterval(t); };
  }, [bookingId, calls]);

  const lines: Line[] = (call?.meta?.transcript || []).map((t: any) => ({ role: t.role, text: t.text }));
  if (call?.state === "ended") lines.push({ role: "system", text: "Call ended" });

  return (
    <>
      {!exotel?.available && (
        <div className="alert alert-warn banner">
          <div>
            <strong>Phone line unavailable.</strong>{" "}
            {exotel?.message || "Exotel is not configured."} The browser call runs the same assistant and the same clinic queue.
          </div>
          <button className="btn btn-primary" onClick={onUseBrowser}><Icon name="phone" /> Use browser call</button>
        </div>
      )}

      <section className="card tracker-card">
        <FlowMap
          theatre={!call ? "idle" : call.state === "ended" ? "ended" : "connected"}
          step={call?.meta?.step || "idle"}
          booking={booking}
          optionsCount={call?.meta?.step === "options" ? call?.meta?.options_count || 0 : 0}
          channel="exotel"
          intake={call?.meta?.intake}
        />
      </section>

      <div className="call-grid">
        <div className="stack">
          <section className={`device ${live ? "is-speaking" : exotel?.available ? "is-ready" : "is-idle"}`}>
            <div className="device-top">
              <span className="device-line"><span className="device-led" /> Exotel phone line</span>
              <span className="device-timer">{exotel?.available ? "Line ready" : exotel?.disabled_until ? "Paused" : exotel?.configured ? "Offline" : "Not configured"}</span>
            </div>
            <div className="device-center">
              <div className="orb" aria-hidden="true">
                <span className="orb-ring r1" /><span className="orb-ring r2" /><span className="orb-ring r3" />
                <span className="orb-core"><Icon name={live ? "wave" : "phone"} size={26} /></span>
              </div>
              <span className="device-status">{live ? `Live call from ${live.phone}` : "Call from any phone"}</span>
              <strong className="dial-number mono">{number || "—"}</strong>
              <div className="wave" aria-hidden="true">
                {Array.from({ length: 28 }).map((_, i) => <i key={i} style={{ animationDelay: `${(i % 7) * 0.09 + (i % 3) * 0.05}s` }} />)}
              </div>
            </div>
            <p className="device-note">
              Audio streams from Exotel to the assistant (Sarvam speech). Requests land on the same clinic desk.
              Trial numbers may ask unverified callers for a PIN.
            </p>
          </section>

          <section className="card">
            <div className="card-head"><h2>Phone calls</h2><span className="muted small">this API session</span></div>
            {calls.length === 0 ? (
              <p className="empty">No phone calls yet. Call the number above; it appears here as soon as Exotel connects.</p>
            ) : (
              <ul className="call-list">
                {calls.map((c) => (
                  <li key={c.id}>
                    <button
                      className={`call-item ${c.id === selectedId ? "is-selected" : ""}`}
                      onClick={() => { userPicked.current = true; setSelectedId(c.id); }}
                    >
                      <span className={`dot ${c.state === "ended" ? "dot-grey" : "dot-green"}`} />
                      <span className="call-item-body">
                        <strong className="mono">{c.phone}</strong>
                        <small>{new Date(c.created_at).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit" })} · {c.state === "ended" ? "ended" : "live"}</small>
                      </span>
                    </button>
                  </li>
                ))}
              </ul>
            )}
          </section>

          <BookingCard booking={booking} />
        </div>

        <section className="card transcript-card">
          <div className="card-head">
            <h2>Live transcript</h2>
            {call && <span className={`chip ${call.state === "ended" ? "chip-grey" : "chip-green"}`}>{call.state === "ended" ? "Ended" : "Live"}</span>}
          </div>
          <Transcript lines={lines} empty="The transcript of the selected phone call appears here, line by line." />
        </section>
      </div>
    </>
  );
}
