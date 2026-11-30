"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, apiBase } from "@/lib/api";
import AppHeader from "../components/AppHeader";
import Icon from "../components/Icon";

function intakeSummary(crux: Record<string, any> | null) {
  if (!crux) return { main: "—", meta: "" };
  const main = crux.concern || crux.note || "Routing intake";
  const meta = [crux.specialty, crux.budget_inr != null ? `₹${crux.budget_inr}` : null, crux.area].filter(Boolean).join(" · ");
  return { main, meta };
}

function ChannelTag({ source, channel }: { source: string; channel?: string }) {
  if (source === "walkin") return <span className="tag tag-walkin">Walk-in</span>;
  return <span className="tag tag-phone">{channel === "exotel" ? "Phone · Exotel" : "Phone · Browser"}</span>;
}

const STATE_TEXT: Record<string, [string, string]> = {
  soft_hold: ["Awaiting Accept", "amber"],
  waiting: ["Waiting", "blue"],
  in_consult: ["In consult", "green"],
};

export default function DeskDashboard() {
  const [board, setBoard] = useState<any>(null);
  const [tel, setTel] = useState<any>(null);
  const [calls, setCalls] = useState<any[]>([]);
  const [sessions, setSessions] = useState<any[]>([]);
  const [sessionId, setSessionId] = useState("");
  const [selected, setSelected] = useState("");
  const [walkinName, setWalkinName] = useState("Walk-in E");
  const [historyPhone, setHistoryPhone] = useState("9876543210");
  const [history, setHistory] = useState<any>(null);
  const [toast, setToast] = useState<{ text: string; error?: boolean } | null>(null);
  const [flash, setFlash] = useState<string | null>(null);
  const [alertReq, setAlertReq] = useState<any>(null);
  const [allPending, setAllPending] = useState<any[]>([]);
  const loadedOnce = useRef(false);
  const [, setTick] = useState(0);
  const knownPending = useRef<Set<string>>(new Set());
  const toastTimer = useRef<ReturnType<typeof setTimeout> | undefined>(undefined);

  const notify = (text: string, error = false) => {
    setToast({ text, error });
    clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => setToast(null), 3500);
  };

  const refresh = useCallback(async () => {
    try {
      const [b, t, s, c, pend] = await Promise.all([
        api.board(sessionId || undefined),
        api.telephonyStatus(),
        api.sessions(),
        api.calls(),
        api.deskPending(),
      ]);
      // Requests from every clinic. A new one is highlighted and its clinic's
      // queue is opened, so a walk-in added next lands in the right queue.
      for (const p of pend) {
        if (!knownPending.current.has(p.id)) {
          if (loadedOnce.current) {
            setFlash(p.id);
            setAlertReq(p);
            if (String(p.session_id) !== String(b.session_id)) setSessionId(String(p.session_id));
          }
          knownPending.current.add(p.id);
        }
      }
      loadedOnce.current = true;
      setAllPending(pend);
      setBoard(b);
      setTel(t);
      setSessions(s);
      setCalls(c);
    } catch (e: any) {
      notify(e.message || "API unreachable", true);
    }
  }, [sessionId]);

  const notifyRef = useRef(notify);
  notifyRef.current = notify;
  const refreshRef = useRef(refresh);
  refreshRef.current = refresh;

  useEffect(() => {
    refreshRef.current();
    const timer = setInterval(() => refreshRef.current(), 3000);
    const events = new EventSource(`${apiBase()}/events`);
    events.addEventListener("sehat", (ev) => {
      refreshRef.current();
      try {
        const data = JSON.parse((ev as MessageEvent).data);
        // Phone patient had hung up: tell staff the system is calling them back with the token.
        if (data.type === "callback_placed") notifyRef.current(`Calling ${data.payload.phone} back with token ${data.payload.token}`);
        if (data.type === "callback_answered") notifyRef.current(`${data.payload.phone} answered · token message played`);
        if (data.type === "callback_failed") notifyRef.current(`Could not call ${data.payload.phone} back: ${data.payload.reason}`, true);
      } catch { /* ignore */ }
    });
    return () => { clearInterval(timer); events.close(); };
  }, [sessionId]);

  useEffect(() => {
    if (!allPending.length) return;
    const t = setInterval(() => setTick((n) => n + 1), 1000);
    return () => clearInterval(t);
  }, [allPending.length]);

  useEffect(() => {
    if (!alertReq) return;
    const t = setTimeout(() => setAlertReq(null), 6000);
    return () => clearTimeout(t);
  }, [alertReq]);

  useEffect(() => {
    if (!flash) return;
    const t = setTimeout(() => setFlash(null), 4000);
    return () => clearTimeout(t);
  }, [flash]);

  const run = async (label: string, fn: () => Promise<any>) => {
    try {
      const result = await fn();
      notify(`${label} — done`);
      await refresh();
      return result;
    } catch (e: any) {
      let msg = e.message || "failed";
      try { msg = JSON.parse(msg).detail || msg; } catch { /* plain text */ }
      notify(`${label}: ${msg}`, true);
    }
  };

  const rows = board?.rows || [];
  const pending = allPending;
  const inQueue = rows.filter((r: any) => r.state === "waiting" || r.state === "in_consult").length;
  const phoneCount = rows.filter((r: any) => r.source === "phone").length;
  const exotel = tel?.pipes?.find((p: any) => p.name === "exotel");
  const selectedRow = rows.find((r: any) => r.booking_id === selected);
  const selectedPending = pending.find((p: any) => p.id === selected);

  return (
    <>
      <AppHeader />
      <main className="page">
        <div className="page-head">
          <div>
            <h1>Clinic desk</h1>
            <p className="muted">
              {board?.clinic_name || "Loading…"} · average consultation {board?.mean_consult_minutes ?? "—"} min.
              Phone requests and walk-ins share one queue. Nothing is confirmed until you accept it.
            </p>
          </div>
          <label className="field field-inline">
            <span>Session</span>
            <select value={sessionId} onChange={(e) => { setSessionId(e.target.value); setSelected(""); }}>
              <option value="">Default (skin, morning)</option>
              {sessions.map((s) => <option key={s.id} value={s.id}>{s.clinic_name} · {s.label}</option>)}
            </select>
          </label>
        </div>

        <div className="stats">
          <div className="stat"><span className="stat-icon"><Icon name="users" /></span><div><span>In queue</span><strong key={inQueue}>{board ? inQueue : "—"}</strong></div></div>
          <div className={`stat ${pending.length ? "stat-amber" : ""}`}><span className="stat-icon"><Icon name="bell" /></span><div><span>Awaiting your Accept</span><strong key={pending.length}>{board ? pending.length : "—"}</strong></div></div>
          <div className="stat"><span className="stat-icon"><Icon name="phone" /></span><div><span>Phone patients</span><strong key={phoneCount}>{board ? phoneCount : "—"}</strong></div></div>
          <div className={`stat ${calls.length ? "stat-live" : ""}`}><span className="stat-icon"><Icon name="wave" /></span><div><span>Live calls</span><strong key={calls.length}>{calls.length}</strong></div></div>
        </div>

        <div className="desk-grid">
          <div className="stack">
            <section className="card">
              <div className="card-head">
                <h2>Pending requests</h2>
                <span className={`chip ${pending.length ? "chip-amber" : "chip-grey"}`}>{pending.length} waiting</span>
              </div>
              {pending.length === 0 ? (
                <p className="empty">No requests right now. New phone requests appear here with a short hold timer.</p>
              ) : (
                <ul className="requests">
                  {pending.map((p: any) => {
                    const intake = intakeSummary(p.intake_crux);
                    const until = p.soft_hold_until ? new Date(p.soft_hold_until).getTime() : null;
                    const total = until ? Math.max(1, until - new Date(p.created_at).getTime()) : 1;
                    const left = until ? Math.max(0, Math.round((until - Date.now()) / 1000)) : null;
                    const frac = until ? Math.max(0, Math.min(1, (until - Date.now()) / total)) : 0;
                    return (
                      <li key={p.id} className={`request ${selected === p.id ? "is-selected" : ""} ${flash === p.id ? "is-new" : ""}`}>
                        <div className="request-main" onClick={() => setSelected(p.id)}>
                          <div className="request-top">
                            <strong className="mono">{p.phone}</strong>
                            <ChannelTag source="phone" channel={p.intake_crux?.channel} />
                          </div>
                          <p>{intake.main}</p>
                          <small className="request-clinic">{p.clinic_name} · {p.clinic_area}, {p.clinic_city}</small>
                          <small>{intake.meta}</small>
                          {left != null && (
                            <div className={`hold ${frac < 0.3 ? "is-low" : ""}`}>
                              <span className="hold-bar"><i style={{ width: `${frac * 100}%` }} /></span>
                              <span className="mono">{left}s</span>
                            </div>
                          )}
                        </div>
                        <div className="request-actions">
                          <button className="btn btn-primary" onClick={() => { setSelected(p.id); run("Accepted", () => api.accept(p.id)); }}><Icon name="check" /> Accept</button>
                          <button className="btn" onClick={() => run("Request declined", () => api.cancel(p.id))}><Icon name="x" /> Decline</button>
                        </div>
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>

            <section className="card">
              <div className="card-head">
                <h2>Queue</h2>
                {board?.specialty && <span className="chip chip-grey">{board.specialty} OPD</span>}
              </div>
              <div className="table-wrap">
                <table className="table">
                  <thead>
                    <tr><th>#</th><th>Patient</th><th>Source</th><th>Status</th><th>Est. wait</th><th>Intake</th></tr>
                  </thead>
                  <tbody>
                    {rows.map((r: any) => {
                      const intake = intakeSummary(r.intake_crux);
                      const [label, tone] = STATE_TEXT[r.state] || [r.state, "grey"];
                      return (
                        <tr
                          key={r.id}
                          className={`${r.booking_id && r.booking_id === selected ? "is-selected" : ""} ${r.booking_id ? "is-clickable" : ""} ${flash && r.booking_id === flash ? "is-new" : ""}`}
                          onClick={() => r.booking_id && setSelected(r.booking_id)}
                        >
                          <td className="mono token">{r.token ?? "—"}</td>
                          <td><strong>{r.display_name}</strong>{r.phone && <small className="mono">{r.phone}</small>}</td>
                          <td><ChannelTag source={r.source} channel={r.intake_crux?.channel} /></td>
                          <td><span className={`chip chip-${tone}`}>{label}</span></td>
                          <td className="mono">{r.wait_band || "—"}</td>
                          <td><span className="cell-main">{intake.main}</span>{intake.meta && <small>{intake.meta}</small>}</td>
                        </tr>
                      );
                    })}
                    {!rows.length && <tr><td colSpan={6} className="empty">No patients in this session yet.</td></tr>}
                  </tbody>
                </table>
              </div>
              <p className="footnote">Waits are estimates from queue position, not appointment times. Payment happens at the clinic.</p>
            </section>
          </div>

          <aside className="stack">
            <section className="card">
              <div className="card-head"><h2>Selected patient</h2></div>
              {!selected ? (
                <p className="empty">Click a phone request or queue row to manage it.</p>
              ) : (
                <>
                  <p className="selected-line">
                    <strong>{selectedRow?.display_name || selectedPending?.phone || "Booking"}</strong>
                    <span className="mono muted small">{selected.slice(0, 8)}</span>
                  </p>
                  <div className="btn-grid">
                    <button className="btn btn-primary" onClick={() => run("Accepted", () => api.accept(selected))}><Icon name="check" /> Accept</button>
                    <button className="btn" onClick={() => run("Consult started", () => api.startConsult(selected))}>Start consult</button>
                    <button className="btn" onClick={() => run("Visit completed", () => api.complete(selected))}>Complete visit</button>
                    <button className="btn" onClick={() => run("Hold cancelled", () => api.cancel(selected))}>Cancel hold</button>
                    <button className="btn" onClick={() => run("Hold expired", () => api.expire(selected))}>Expire hold</button>
                    <button className="btn btn-ghost" onClick={() => setSelected("")}>Clear</button>
                  </div>
                  <div className="divider" />
                  <span className="label">After the visit (optional feedback)</span>
                  <div className="chips">
                    <button className="chip-btn" onClick={() => run("Feedback scheduled now", () => api.feedbackNow(selected))}>Run feedback now</button>
                    {(["skip", "decline", "no_answer", "complete"] as const).map((action) => (
                      <button key={action} className="chip-btn" onClick={() => run(`Feedback: ${action}`, () => api.feedback({ booking_id: selected, action, rating: action === "complete" ? 5 : undefined }))}>
                        {action === "no_answer" ? "No answer" : action === "complete" ? "Rate 5/5" : action[0].toUpperCase() + action.slice(1)}
                      </button>
                    ))}
                  </div>
                </>
              )}
            </section>

            <section className="card">
              <div className="card-head"><h2>Register walk-in</h2></div>
              <form className="composer" onSubmit={(e) => { e.preventDefault(); run("Walk-in added", () => api.walkin({ display_name: walkinName, session_id: board?.session_id })); }}>
                <input value={walkinName} onChange={(e) => setWalkinName(e.target.value)} aria-label="Walk-in name" />
                <button className="btn btn-primary"><Icon name="plus" /> Add</button>
              </form>
              <p className="note"><Icon name="info" size={15} />Adding a walk-in while a caller is on the line updates the wait they hear.</p>
            </section>

            <section className="card">
              <div className="card-head">
                <h2>Live calls</h2>
                <span className="muted small">{calls.length ? `${calls.length} active` : "none"}</span>
              </div>
              {calls.length === 0 ? (
                <p className="empty">Active browser and phone calls show here.</p>
              ) : (
                <ul className="live-calls">
                  {calls.map((c) => {
                    const last = (c.meta?.transcript || []).slice(-1)[0];
                    return (
                      <li key={c.id}>
                        <div className="request-top">
                          <span><span className="dot dot-green" /> <strong className="mono">{c.phone}</strong></span>
                          <span className="tag tag-phone">{c.pipe === "exotel" ? "Exotel" : "Browser"}</span>
                        </div>
                        {last && <small className="live-last">{last.role === "caller" ? "Caller: " : "Assistant: "}{last.text}</small>}
                      </li>
                    );
                  })}
                </ul>
              )}
            </section>

            <section className="card">
              <div className="card-head">
                <h2>Channels</h2>
              </div>
              <ul className="channels">
                <li><span><span className="dot dot-green" /> Browser</span><small>Always available</small></li>
                <li>
                  <span><span className={`dot ${exotel?.available ? "dot-green" : "dot-grey"}`} /> Exotel {exotel?.virtual_number && <span className="mono muted">{exotel.virtual_number}</span>}</span>
                  <small>{exotel?.message || "—"}</small>
                </li>
              </ul>
              <div className="btn-row">
                {exotel?.available ? (
                  <button className="btn" onClick={() => run("Exotel paused", () => api.exhaustPipe({ pipe: "exotel", reason: "trial limit reached", minutes: 240 }))}><Icon name="pause" /> Pause Exotel</button>
                ) : exotel?.disabled_until ? (
                  <button className="btn" onClick={() => run("Exotel resumed", () => api.clearExhaust())}><Icon name="play" size={14} /> Resume Exotel</button>
                ) : null}
                <button className="btn btn-danger" onClick={() => run("Clinic disconnected", () => api.disconnect())} title="Simulates losing the clinic link: all pending requests become unconfirmable">
                  <Icon name="wifi" /> Simulate clinic offline
                </button>
              </div>
            </section>

            <section className="card">
              <div className="card-head"><h2>Patient history</h2></div>
              <form className="composer" onSubmit={(e) => { e.preventDefault(); run("History loaded", async () => { const r = await api.history(historyPhone); setHistory(r); return r; }); }}>
                <input value={historyPhone} onChange={(e) => setHistoryPhone(e.target.value)} aria-label="Phone number" />
                <button className="btn"><Icon name="search" /> Look up</button>
              </form>
              {history && (
                <ul className="history">
                  {history.events.length === 0 && <li className="empty">No events for this number.</li>}
                  {history.events.slice(0, 12).map((ev: any) => (
                    <li key={ev.id}>
                      <span className="chip chip-grey">{ev.event_type.replace("_", " ")}</span>
                      <small>{new Date(ev.created_at).toLocaleString([], { dateStyle: "short", timeStyle: "short" })}</small>
                    </li>
                  ))}
                </ul>
              )}
              <p className="hint">History is kept separate from live intake.</p>
            </section>
          </aside>
        </div>

        {alertReq && (
          <div className="incoming" role="alert">
            <span className="incoming-icon"><Icon name="bell" /></span>
            <div>
              <strong>New phone request</strong>
              <small className="mono">{alertReq.phone} · {alertReq.intake_crux?.channel === "exotel" ? "Exotel" : "Browser"}</small>
            </div>
            <button className="btn btn-primary" onClick={() => { const id = alertReq.id; setAlertReq(null); setSelected(id); run("Accepted", () => api.accept(id)); }}>
              <Icon name="check" /> Accept
            </button>
            <button className="btn btn-ghost btn-icon" onClick={() => setAlertReq(null)} aria-label="Dismiss"><Icon name="x" /></button>
          </div>
        )}
        {toast && <div className={`toast ${toast.error ? "is-error" : ""}`} role="status">{toast.text}</div>}
      </main>
    </>
  );
}
