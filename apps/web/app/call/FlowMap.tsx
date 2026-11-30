import Icon from "../components/Icon";

type Theatre = "idle" | "ringing" | "connected" | "ended";
type Booking = {
  state?: string;
  token?: number | null;
  wait_minutes_low?: number | null;
  wait_minutes_high?: number | null;
} | null;
type Intake = { specialty?: string | null; budget_inr?: number | null; area?: string | null } | null | undefined;

type FlowMapProps = {
  theatre: Theatre;
  step: string;
  booking: Booking;
  optionsCount: number;
  channel?: "browser" | "exotel";
  intake?: Intake;
  clinicName?: string | null;
  speaking?: boolean;
};

type NodeState = "todo" | "active" | "done" | "stopped" | "skipped";

const INTAKE_STEPS = ["Language", "Consent", "Need", "Details", "Confirm"];
const INTAKE_ORDER: Record<string, number> = {
  language: 0, consent: 1, concern: 2, details: 3, confirm_details: 4,
};

/**
 * Live flowchart of one call: caller → assistant → matcher → clinic desk → queue.
 * Nodes carry the real data captured so far; a signal travels along the
 * connector into whichever node is working right now.
 */
export default function FlowMap({
  theatre, step, booking, optionsCount, channel = "browser", intake, clinicName, speaking,
}: FlowMapProps) {
  const state = booking?.state || "";
  const stopped = ["disconnected", "cancelled", "expired"].includes(state);
  const confirmed = state === "confirmed" || state === "completed";
  const pending = state === "pending";
  const emergencyStop = step === "stopped" && !booking;
  const inIntake = step in INTAKE_ORDER;
  const intakeIdx = inIntake ? INTAKE_ORDER[step] : step === "idle" ? -1 : 5;

  let current = -1;
  if (theatre === "ringing") current = 0;
  else if (theatre === "connected" || theatre === "ended") {
    if (stopped) current = 3;
    else if (confirmed) current = state === "completed" ? 5 : 4;
    else if (pending) current = 3;
    else if (step === "options") current = 2;
    else current = 1;
  }

  const wait = booking?.wait_minutes_low != null && booking?.wait_minutes_high != null
    ? `${booking.wait_minutes_low}–${booking.wait_minutes_high} min`
    : null;
  const need = [intake?.specialty, intake?.budget_inr != null ? `₹${intake.budget_inr}` : null, intake?.area]
    .filter(Boolean).join(" · ");

  const nodeState = (i: number): NodeState => {
    if (emergencyStop && i >= 1) return i === 1 ? "stopped" : "skipped";
    if (stopped && i >= 3) return i === 3 ? "stopped" : "skipped";
    if (current < 0) return "todo";
    if (i < current) return "done";
    if (i === current) return current === 4 && confirmed ? "done" : "active";
    return "todo";
  };

  const nodes = [
    {
      icon: "phone",
      actor: channel === "exotel" ? "Caller · phone line" : "Caller · browser",
      title: theatre === "ringing" ? "Ringing" : theatre === "ended" ? "Call ended" : theatre === "connected" ? "On the line" : "Waiting for a call",
      detail: theatre === "connected" ? (speaking ? "Hearing the assistant" : "Talking to the assistant") : channel === "exotel" ? "Dials the Exotel number" : "Starts a browser call",
    },
    {
      icon: "wave",
      actor: "Voice assistant",
      title: emergencyStop ? "Stopped" : step === "consent" ? "Asking consent" : step === "language" ? "Choosing language" : inIntake ? "Taking intake" : current > 1 ? "Intake captured" : "Consent & intake",
      detail: emergencyStop ? "Ended without booking" : need || "Nothing stored before consent",
      progress: true,
    },
    {
      icon: "search",
      actor: "Clinic matcher",
      title: optionsCount ? `${optionsCount} clinic${optionsCount > 1 ? "s" : ""} matched` : current > 2 ? "Clinic chosen" : "Match clinics",
      detail: clinicName || (optionsCount ? "Caller picks by number" : "Specialty, fee and area"),
    },
    {
      icon: "building",
      actor: "Clinic desk",
      title: stopped ? (state === "disconnected" ? "Clinic unreachable" : state === "expired" ? "Hold expired" : "Request cancelled")
        : pending ? "Awaiting Accept" : confirmed ? "Accepted" : "Review request",
      detail: stopped ? "No token, no false promise" : pending ? (step === "feedback_consent" ? "Caller asked about feedback" : "Soft hold · no token yet") : confirmed ? "Confirmed by staff" : "Only staff can confirm",
    },
    {
      icon: "list",
      actor: "Shared queue",
      title: booking?.token != null ? `Token ${booking.token}` : "Issue token",
      detail: state === "completed" ? "Visit completed" : wait ? `Wait about ${wait}` : "Walk-ins and calls together",
    },
  ];

  const outcome = stopped
    ? { tone: "red", text: "The caller is told the booking is not confirmed. No token was issued." }
    : emergencyStop
      ? { tone: "red", text: "The call stopped before booking. Nothing was saved without consent." }
      : confirmed
        ? { tone: "green", text: `Caller hears: token ${booking?.token}${wait ? `, wait about ${wait}` : ""}, pay at the clinic.` }
        : pending
          ? { tone: "amber", text: "The request is with the clinic. The caller hears it is not confirmed yet." }
          : current >= 0
            ? { tone: "blue", text: "The assistant only promises what the clinic desk has confirmed." }
            : { tone: "grey", text: "Start a call to watch the request move through each step." };

  const progress = stopped || emergencyStop ? 100 : Math.max(0, Math.min(100, ((current + (current >= 0 ? 0.5 : 0)) / 5) * 100));

  return (
    <div className={`flow ${stopped || emergencyStop ? "is-failed" : ""}`} aria-label="Live call flow">
      <div className="flow-head">
        <div>
          <span className="flow-kicker">Live call flow</span>
          <p className={`flow-outcome tone-${outcome.tone}`} key={outcome.text}>{outcome.text}</p>
        </div>
        <div className="flow-rail" aria-hidden="true">
          <span style={{ width: `${progress}%` }} />
        </div>
      </div>
      <ol className="flow-row">
        {nodes.map((n, i) => {
          const s = nodeState(i);
          const edge = i === 0 ? null
            : s === "skipped" ? "cut"
            : s === "stopped" ? "stopped"
            : s === "active" ? "flowing"
            : s === "done" ? "done" : "idle";
          return (
            <li key={n.actor} className="flow-cell">
              {edge && <span className={`flow-edge is-${edge}`} aria-hidden="true"><i /><b /></span>}
              <div className={`flow-node is-${s}`} aria-current={s === "active" ? "step" : undefined}>
                <div className="flow-node-top">
                  <span className="flow-icon" aria-hidden="true">
                    <Icon name={s === "done" ? "check" : s === "stopped" ? "x" : n.icon} size={16} />
                  </span>
                  <span className="flow-actor">{n.actor}</span>
                </div>
                <strong key={n.title}>{n.title}</strong>
                <small>{n.detail}</small>
                {n.progress && (
                  <span className="flow-sub" aria-label="Intake progress">
                    {INTAKE_STEPS.map((label, j) => (
                      <span
                        key={label}
                        title={label}
                        className={j < intakeIdx ? "is-done" : j === intakeIdx && current === 1 ? "is-now" : ""}
                      />
                    ))}
                  </span>
                )}
              </div>
            </li>
          );
        })}
      </ol>
    </div>
  );
}
