"use client";

import { useCallback, useEffect, useRef, useState } from "react";
import { api, apiBase } from "@/lib/api";
import { Speaker } from "@/lib/speech";
import Icon from "../components/Icon";
import FlowMap from "./FlowMap";
import { BookingCard, Lang, Line, Transcript, bookingAnnouncement, formatClock } from "./parts";

type Theatre = "idle" | "ringing" | "connected" | "ended";

// The Ramesh scenario: Hindi, consent, skin, ₹500, Bikaner, pick #1, then feedback permission.
const RAMESH_SCRIPT = [
  "Hindi",
  "haan",
  "mummy ko skin problem",
  "skin doctor, about Rs 500, near Bikaner",
  "haan",
  "1",
  "haan", // optional feedback permission, asked last
];

// Where each call step sits in RAMESH_SCRIPT, so the demo can resume a live call
// from its current question instead of starting over.
const SCRIPT_RESUME: Record<string, number> = {
  language: 0, consent: 1, concern: 2, details: 3, confirm_details: 4, options: 5, feedback_consent: 6,
};

const QUICK_REPLIES: { label: string; text: string }[] = [
  { label: "Hindi", text: "Hindi" },
  { label: "English", text: "English" },
  { label: "Yes", text: "haan" },
  { label: "No", text: "nahi" },
  { label: "Skin concern", text: "mummy ko skin problem" },
  { label: "Skin · ₹500 · Bikaner", text: "skin doctor, about Rs 500, near Bikaner" },
  { label: "Status?", text: "status" },
  { label: "Cancel request", text: "cancel" },
  { label: "Noise", text: "noise" },
];

const sleep = (ms: number) => new Promise((r) => setTimeout(r, ms));

export default function BrowserCall() {
  const [phone, setPhone] = useState("9876543210");
  const [language, setLanguage] = useState<Lang>("hi");
  const [theatre, setTheatre] = useState<Theatre>("idle");
  const [step, setStep] = useState("idle");
  const [lines, setLines] = useState<Line[]>([]);
  const [activity, setActivity] = useState<string[]>([]);
  const [options, setOptions] = useState<any[]>([]);
  const [booking, setBooking] = useState<any>(null);
  const [textInput, setTextInput] = useState("");
  const [textFallback, setTextFallback] = useState(false);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [listening, setListening] = useState(false);
  const [speaking, setSpeaking] = useState(false);
  const [autoRunning, setAutoRunning] = useState(false);
  const [sarvam, setSarvam] = useState(false);
  const [elapsed, setElapsed] = useState(0);
  const [intake, setIntake] = useState<any>(null);
  // Clinic accepted after the caller hung up: Sehat Call "calls back" in the page.
  const [incoming, setIncoming] = useState<any>(null);
  const [callbackLive, setCallbackLive] = useState(false);

  const sarvamRef = useRef(false);
  const speakerRef = useRef<Speaker | null>(null);
  const callIdRef = useRef<string | null>(null);
  const theatreRef = useRef<Theatre>("idle");
  const stepRef = useRef("idle");
  const languageRef = useRef<Lang>("hi");
  const bookingIdRef = useRef<string | null>(null);
  const bookingRef = useRef<any>(null);
  const lastStateAnnounce = useRef(0);
  const autoCtl = useRef<{ stop: boolean } | null>(null);
  const recorderRef = useRef<MediaRecorder | null>(null);
  const connectedAt = useRef<number>(0);

  if (!speakerRef.current && typeof window !== "undefined") {
    speakerRef.current = new Speaker(() => sarvamRef.current, setSpeaking);
  }
  const speaker = () => speakerRef.current!;

  const log = useCallback((line: string) => {
    const t = new Date().toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });
    setActivity((a) => [...a.slice(-40), `${t}  ${line}`]);
  }, []);

  const setTheatreBoth = (t: Theatre) => { theatreRef.current = t; setTheatre(t); };
  const setStepBoth = (s: string) => { stepRef.current = s; setStep(s); };

  const say = useCallback((text: string, lang?: Lang) => {
    setLines((L) => [...L, { role: "assistant", text }]);
    return speakerRef.current!.say(text, lang ?? languageRef.current);
  }, []);

  useEffect(() => {
    api.voiceProviders().then((p) => { sarvamRef.current = p.sarvam; setSarvam(p.sarvam); }).catch(() => null);
    return () => speakerRef.current?.stop();
  }, []);

  useEffect(() => {
    if (theatre !== "connected") return;
    const t = setInterval(() => setElapsed(Math.floor((Date.now() - connectedAt.current) / 1000)), 1000);
    return () => clearInterval(t);
  }, [theatre]);

  // Single entry point for booking changes from polling, SSE and turns.
  const handleBooking = useCallback((b: any) => {
    if (!b || b.id !== bookingIdRef.current) return;
    const prev = bookingRef.current;
    if (prev && ((prev.state === "confirmed" && b.state === "pending") ||
      (prev.state === "completed" && b.state !== "completed"))) return; // stale read
    bookingRef.current = b;
    setBooking(b);
    if (theatreRef.current === "ended" && b.state === "confirmed" && prev?.state !== "confirmed") {
      log(`Clinic accepted · token ${b.token} · Sehat Call is calling back`);
      setIncoming(b);
      return;
    }
    if (theatreRef.current !== "connected") return;
    const ann = bookingAnnouncement(prev, b, languageRef.current);
    if (!ann) return;
    if (ann.kind === "state") {
      lastStateAnnounce.current = Date.now();
      log(`Booking → ${b.state}${b.token != null ? ` · token ${b.token}` : ""}`);
      setStepBoth(b.state === "confirmed" ? "done" : b.state === "completed" ? "done" : "stopped");
    } else {
      // A wait recompute right after Accept is part of the same event; don't repeat it.
      if (Date.now() - lastStateAnnounce.current < 5000) return;
      log(`Queue changed → wait ${b.wait_minutes_low}–${b.wait_minutes_high} min`);
    }
    say(ann.line);
  }, [log, say]);

  const refreshBooking = useCallback(async () => {
    const id = bookingIdRef.current;
    if (!id || (theatreRef.current !== "connected" && theatreRef.current !== "ended")) return;
    try { handleBooking(await api.booking(id)); } catch { /* ignore */ }
  }, [handleBooking]);

  useEffect(() => {
    const t = setInterval(refreshBooking, 2500);
    return () => clearInterval(t);
  }, [refreshBooking]);

  useEffect(() => {
    const es = new EventSource(`${apiBase()}/events`);
    es.addEventListener("sehat", (ev) => {
      try {
        const data = JSON.parse((ev as MessageEvent).data);
        if (!bookingIdRef.current) return;
        if (["booking_confirmed", "booking_cancelled", "booking_expired", "visit_completed"].includes(data.type)) {
          if (data.payload?.id === bookingIdRef.current) handleBooking(data.payload);
        } else if (data.type === "queue_updated" || data.type === "clinic_disconnected" || data.type === "walkin_registered") {
          refreshBooking();
        }
      } catch { /* ignore */ }
    });
    return () => es.close();
  }, [handleBooking, refreshBooking]);

  const applyTurn = (res: any): Promise<void> => {
    if (res.language) { languageRef.current = res.language; setLanguage(res.language); }
    setStepBoth(res.step);
    setOptions(res.options || []);
    if (res.intake) setIntake(res.intake);
    setTextFallback(Boolean(res.text_fallback));
    if (res.booking_id && res.booking_id !== bookingIdRef.current) {
      bookingIdRef.current = res.booking_id;
      log(`Request sent to clinic · ${res.booking_id.slice(0, 8)}`);
    }
    if (res.booking) {
      const prev = bookingRef.current;
      if (!(prev?.state === "confirmed" && res.booking.state === "pending")) {
        bookingRef.current = res.booking; // the reply below already covers this state
        setBooking(res.booking);
      }
    }
    const tools = (res.tools_used || []).join(", ");
    if (tools) log(`${res.gemini_model ? `Gemini (${res.gemini_model}) → ` : ""}${tools}`);
    const spoken = say(res.reply, res.language || languageRef.current);
    // Caller said goodbye: let the closing line finish, then hang up.
    if (res.end_call) void spoken.then(() => { if (theatreRef.current === "connected") void hangUp(); });
    return spoken;
  };

  const startCall = async (): Promise<Promise<void> | null> => {
    speaker().stop();
    setError("");
    setLines([]);
    setActivity([]);
    setOptions([]);
    setBooking(null);
    setIntake(null);
    setIncoming(null);
    setCallbackLive(false);
    setTextFallback(false);
    bookingIdRef.current = null;
    bookingRef.current = null;
    callIdRef.current = null;
    languageRef.current = language;
    setStepBoth("idle");
    setBusy(true);
    setTheatreBoth("ringing");
    log("Incoming call on the browser line");
    try {
      await sleep(900);
      const res = await api.browserCallStart({ phone, language });
      callIdRef.current = res.call.id;
      connectedAt.current = Date.now();
      setElapsed(0);
      setTheatreBoth("connected");
      setStepBoth(res.voice.step);
      log(`Connected to assistant · call ${res.call.id.slice(0, 8)}`);
      return say(res.voice.reply, res.voice.language || language);
    } catch (e: any) {
      setError(e.message || "Could not start the call");
      setTheatreBoth("idle");
      return null;
    } finally {
      setBusy(false);
    }
  };

  /** Send one caller utterance. Resolves (outer) when the server replies; the
   *  returned inner promise resolves when the reply has finished playing. */
  const sendTurn = async (raw: string, interrupt = true): Promise<Promise<void> | null> => {
    const text = raw.trim();
    const callId = callIdRef.current;
    if (!text || !callId || theatreRef.current !== "connected") return null;
    if (interrupt) speaker().stop();
    setError("");
    setTextInput("");
    setLines((L) => [...L, { role: "caller", text }]);
    setBusy(true);
    try {
      const out = await api.telephonyUtterance({ call_id: callId, text });
      return applyTurn(out.turn);
    } catch (e: any) {
      setError(e.message || "The assistant did not respond");
      return null;
    } finally {
      setBusy(false);
    }
  };

  const userSend = (text: string) => {
    if (autoCtl.current) autoCtl.current.stop = true;
    void sendTurn(text);
  };

  const runScenario = async () => {
    if (autoCtl.current) {
      autoCtl.current.stop = true;
      speaker().stop();
      return;
    }
    // Live call: continue from the current question. No call: start a fresh one.
    const live = theatreRef.current === "connected";
    const from = live ? SCRIPT_RESUME[stepRef.current] : 0;
    if (live && from === undefined) {
      setLines((L) => [...L, {
        role: "system",
        text: "Scenario already done for this call. Accept it on the clinic desk, or end the call to run it again.",
      }]);
      return;
    }
    const ctl = { stop: false };
    autoCtl.current = ctl;
    setAutoRunning(true);
    try {
      if (!live) {
        const greeting = await startCall();
        if (!greeting) return;
        await greeting;
      } else {
        await speaker().idle();
      }
      for (const line of RAMESH_SCRIPT.slice(from)) {
        if (ctl.stop) break;
        await sleep(650);
        if (ctl.stop || theatreRef.current !== "connected") break;
        const spoken = await sendTurn(line, false);
        if (!spoken) break;
        await spoken;
      }
      if (!ctl.stop) log("Scenario finished · approve the request on the clinic desk");
    } finally {
      if (autoCtl.current === ctl) autoCtl.current = null;
      setAutoRunning(false);
    }
  };

  const hangUp = async (silent = false) => {
    if (autoCtl.current) autoCtl.current.stop = true;
    speaker().stop();
    if (recorderRef.current?.state === "recording") recorderRef.current.stop();
    const id = callIdRef.current;
    setTheatreBoth("ended");
    if (!silent) setLines((L) => [...L, { role: "system", text: "Call ended" }]);
    log("Call ended");
    if (id) {
      try { await api.telephonyHangup(id); } catch { /* ignore */ }
    }
  };

  const startRecognition = () => {
    const SR = (window as any).SpeechRecognition || (window as any).webkitSpeechRecognition;
    if (!SR) {
      setTextFallback(true);
      setError("This browser has no speech recognition. Type the reply instead.");
      return;
    }
    const rec = new SR();
    rec.lang = languageRef.current === "hi" ? "hi-IN" : "en-IN";
    rec.interimResults = false;
    rec.onstart = () => setListening(true);
    rec.onend = () => setListening(false);
    rec.onresult = (ev: any) => void sendTurn(ev.results[0][0].transcript);
    rec.onerror = (ev: any) => {
      setListening(false);
      if (ev.error === "no-speech") void sendTurn("noise");
      else {
        setTextFallback(true);
        setError("Microphone unavailable. Type the reply instead.");
      }
    };
    rec.start();
  };

  const toggleMic = async () => {
    if (recorderRef.current?.state === "recording") {
      recorderRef.current.stop();
      return;
    }
    if (autoCtl.current) autoCtl.current.stop = true;
    speaker().stop(); // never record over the assistant's own voice
    if (!sarvam || !navigator.mediaDevices?.getUserMedia || !(window as any).MediaRecorder) {
      startRecognition();
      return;
    }
    try {
      const stream = await navigator.mediaDevices.getUserMedia({
        audio: { echoCancellation: true, noiseSuppression: true },
      });
      const recorder = new MediaRecorder(stream);
      const chunks: Blob[] = [];
      recorderRef.current = recorder;
      const limit = setTimeout(() => recorder.state === "recording" && recorder.stop(), 15_000);
      recorder.ondataavailable = (e) => chunks.push(e.data);
      recorder.onstop = async () => {
        clearTimeout(limit);
        stream.getTracks().forEach((t) => t.stop());
        setListening(false);
        recorderRef.current = null;
        if (theatreRef.current !== "connected") return;
        setBusy(true);
        try {
          const result = await api.voiceAsr(new Blob(chunks, { type: recorder.mimeType }), languageRef.current);
          if (!result.ok) throw new Error("asr");
          setBusy(false);
          await sendTurn(result.transcript || "noise");
        } catch {
          setTextFallback(true);
          setError("Couldn't make out the audio. Try again or type the reply.");
        } finally {
          setBusy(false);
        }
      };
      recorder.start();
      setListening(true);
    } catch {
      startRecognition();
    }
  };

  const answerCallback = async () => {
    const b = incoming;
    setIncoming(null);
    if (!b) return;
    setCallbackLive(true);
    setLines((L) => [...L, { role: "system", text: "Incoming call from Sehat Call" }]);
    log("Callback answered");
    const lang = (b.language as Lang) || languageRef.current;
    const msg = lang === "hi"
      ? `Namaste, main Sehat Call se bol raha hoon. ${b.spoken?.line_hi || ""} Dhanyavaad, apna khayal rakhiye.`
      : `Hello, this is Sehat Call. ${b.spoken?.line_en || ""} Thank you, take care.`;
    await say(msg, lang);
    setLines((L) => [...L, { role: "system", text: "Call ended" }]);
    setCallbackLive(false);
  };

  const declineCallback = () => {
    const b = incoming;
    setIncoming(null);
    setLines((L) => [...L, { role: "system", text: `Missed call from Sehat Call · token ${b?.token ?? "—"} is shown in the booking card` }]);
  };

  const live = theatre === "connected";
  const mode = incoming ? "ringing"
    : callbackLive ? (speaking ? "speaking" : "thinking")
    : theatre === "ringing" ? "ringing"
    : !live ? "idle"
    : listening ? "listening"
    : busy ? "thinking"
    : speaking ? "speaking"
    : "ready";
  const modeLabel: Record<string, string> = {
    idle: theatre === "ended" ? "Call ended" : "Ready to call",
    ringing: incoming ? "Sehat Call is calling you back" : "Connecting to the assistant…",
    listening: sarvam ? "Listening — tap Send when done" : "Listening…",
    thinking: "Assistant is thinking…",
    speaking: "Assistant is speaking",
    ready: "Your turn — speak or type",
  };

  return (
    <>
      <section className="card tracker-card">
        <FlowMap
          theatre={theatre}
          step={step}
          booking={booking}
          optionsCount={step === "options" ? options.length : 0}
          channel="browser"
          intake={intake}
          clinicName={options.find((o) => o.clinic_id === booking?.clinic_id)?.name}
          speaking={speaking}
        />
      </section>

      <div className="call-grid">
        <div className="stack">
          <section className={`device is-${mode}`}>
            <div className="device-top">
              <span className="device-line"><span className="device-led" /> {incoming || callbackLive ? "Incoming call · Sehat Call" : "Browser line"}</span>
              <span className="device-timer mono">
                {live ? formatClock(elapsed) : theatre === "ringing" ? "··:··" : "00:00"}
              </span>
            </div>

            <div className="device-center">
              <div className="orb" aria-hidden="true">
                <span className="orb-ring r1" /><span className="orb-ring r2" /><span className="orb-ring r3" />
                <span className="orb-core">
                  <Icon name={mode === "listening" ? "mic" : mode === "idle" ? "phone" : "wave"} size={26} />
                </span>
              </div>
              <strong className="device-name">Sehat Call assistant</strong>
              <span className="device-status" key={mode}>{modeLabel[mode]}</span>
              <div className="wave" aria-hidden="true">
                {Array.from({ length: 28 }).map((_, i) => <i key={i} style={{ animationDelay: `${(i % 7) * 0.09 + (i % 3) * 0.05}s` }} />)}
              </div>
            </div>

            {incoming ? (
              <div className="device-controls">
                <div className="ctrl">
                  <button className="round round-call" onClick={() => void answerCallback()} aria-label="Answer">
                    <Icon name="phone" size={22} />
                  </button>
                  <span>Answer</span>
                </div>
                <div className="ctrl">
                  <button className="round round-end" onClick={declineCallback} aria-label="Decline">
                    <Icon name="phone-off" size={22} />
                  </button>
                  <span>Decline</span>
                </div>
              </div>
            ) : callbackLive ? (
              <p className="device-note">Telling you your token…</p>
            ) : !live && theatre !== "ringing" ? (
              <div className="device-setup">
                <div className="field-row">
                  <label className="field dark">
                    <span>Caller number</span>
                    <input value={phone} onChange={(e) => setPhone(e.target.value)} inputMode="tel" />
                  </label>
                  <label className="field dark">
                    <span>Language</span>
                    <select value={language} onChange={(e) => setLanguage(e.target.value as Lang)}>
                      <option value="hi">Hindi</option>
                      <option value="en">English</option>
                    </select>
                  </label>
                </div>
                <div className="device-actions">
                  <button className="round round-call" onClick={() => void startCall()} disabled={busy || autoRunning} aria-label="Start call">
                    <Icon name="phone" size={22} />
                  </button>
                  <button className="pill-btn" onClick={runScenario} disabled={busy && !autoRunning}>
                    <Icon name="play" size={13} /> Play Ramesh scenario
                  </button>
                </div>
                <p className="device-note">Microphone and speakers of this computer · voice: {sarvam ? "Sarvam" : "browser"}</p>
              </div>
            ) : theatre === "ringing" ? (
              <div className="device-actions">
                <button className="round round-end" onClick={() => void hangUp()} aria-label="Cancel"><Icon name="phone-off" size={22} /></button>
              </div>
            ) : (
              <div className="device-controls">
                <div className="ctrl">
                  <button className={`round round-mic ${listening ? "is-on" : ""}`} onClick={toggleMic} disabled={busy && !listening} aria-label={listening ? "Send recording" : "Speak"}>
                    <Icon name={listening && sarvam ? "send" : "mic"} size={22} />
                  </button>
                  <span>{listening ? (sarvam ? "Send" : "Listening") : "Speak"}</span>
                </div>
                <div className="ctrl">
                  <button className={`round round-soft ${autoRunning ? "is-on" : ""}`} onClick={runScenario} disabled={busy && !autoRunning} aria-label="Scenario">
                    <Icon name={autoRunning ? "stop" : "play"} size={20} />
                  </button>
                  <span>{autoRunning ? "Stop demo" : "Ramesh demo"}</span>
                </div>
                <div className="ctrl">
                  <button className="round round-end" onClick={() => void hangUp()} aria-label="End call">
                    <Icon name="phone-off" size={22} />
                  </button>
                  <span>End</span>
                </div>
              </div>
            )}
            {error && <p className="device-error">{error}</p>}
          </section>

          {live && (
            <section className="card reply-card">
              {options.length > 0 && step === "options" && (
                <div className="options">
                  <span className="label">Clinic options</span>
                  {options.map((o, i) => (
                    <button key={o.clinic_id} className="option" onClick={() => userSend(String(i + 1))} disabled={busy} style={{ animationDelay: `${i * 80}ms` }}>
                      <span className="option-num">{i + 1}</span>
                      <span className="option-body">
                        <strong>{o.name}</strong>
                        <small>{o.area} · {o.specialty_label || o.specialty}{o.over_budget ? " · above budget" : ""}</small>
                      </span>
                      <span className="option-fee">{o.fee_inr != null ? `₹${o.fee_inr}` : "Fee unknown"}</span>
                    </button>
                  ))}
                </div>
              )}
              <div>
                <span className="label">Quick replies</span>
                <div className="chips">
                  {QUICK_REPLIES.map((q) => (
                    <button key={q.label} className="chip-btn" onClick={() => userSend(q.text)} disabled={busy}>
                      {q.label}
                    </button>
                  ))}
                </div>
              </div>
              <form className="composer" onSubmit={(e) => { e.preventDefault(); userSend(textInput); }}>
                <input
                  value={textInput}
                  onChange={(e) => setTextInput(e.target.value)}
                  placeholder={textFallback ? "Audio unclear — type the reply" : "Type what the caller says…"}
                  aria-label="Caller reply"
                />
                <button className="btn btn-primary btn-icon" disabled={busy || !textInput.trim()} aria-label="Send"><Icon name="send" /></button>
              </form>
            </section>
          )}

          <BookingCard booking={booking} />

          <details className="card activity-card">
            <summary><h2>System activity</h2><span className="muted small">{activity.length} events</span></summary>
            <pre className="activity">{activity.join("\n") || "Events appear here during a call."}</pre>
          </details>
        </div>

        <section className="card transcript-card">
          <div className="card-head">
            <h2>Conversation</h2>
            <span className="chip chip-grey">{language === "hi" ? "Hindi" : "English"}</span>
          </div>
          <Transcript
            lines={lines}
            typing={live && busy && !listening}
            speaking={speaking}
            empty="Start a call to hear the assistant. Keep the clinic desk open in another window to accept the request."
          />
        </section>
      </div>
    </>
  );
}
