import Link from "next/link";
import AppHeader from "./components/AppHeader";
import Icon from "./components/Icon";

const STEPS = [
  { title: "Caller dials in", body: "From a keypad phone through Exotel, or a browser call for the demo. Hindi or English." },
  { title: "Consent, then intake", body: "Nothing is stored until the caller agrees. The assistant asks only for the need, budget and area." },
  { title: "Matched clinics", body: "Up to three clinics by specialty, fee and area. Unknown fees are said as unknown." },
  { title: "Clinic confirms", body: "The request waits on the desk. Only staff Accept issues a token and a wait estimate." },
];

const RULES = [
  "No confirmation without clinic Accept",
  "Walk-ins and callers share one queue",
  "Wait is a range, never a fake clock time",
  "Clinic offline means “cannot confirm”",
  "Payment only at the clinic",
  "Emergencies are sent to 108",
];

export default function Home() {
  return (
    <>
      <AppHeader />
      <main className="page page-home">
        <section className="hero">
          <div className="hero-copy">
            <span className="hero-kicker"><span className="dot dot-green" /> Voice booking for keypad phones</span>
            <h1>Clinic booking by a <em>simple phone call</em></h1>
            <p>
              Families near Bikaner find an affordable clinic and request a visit by voice, in Hindi or English, from
              any phone. The clinic desk confirms every request before a token is given.
            </p>
            <div className="btn-row">
              <Link className="btn btn-primary btn-lg" href="/call"><Icon name="phone" /> Open caller</Link>
              <Link className="btn btn-lg" href="/desk"><Icon name="building" /> Open clinic desk</Link>
            </div>
            <p className="hint">For the demo, open both side by side.</p>
          </div>

          <div className="hero-preview" aria-hidden="true">
            <div className="pv-card">
              <div className="pv-head">
                <span className="device-led" /> Live call · 01:42
                <span className="pv-wave">{Array.from({ length: 12 }).map((_, i) => <i key={i} style={{ animationDelay: `${i * 0.08}s` }} />)}</span>
              </div>
              <div className="pv-line pv-a" style={{ animationDelay: "0.2s" }}>Kis type ke doctor chahiye, budget aur area?</div>
              <div className="pv-line pv-c" style={{ animationDelay: "0.9s" }}>Skin doctor, 500 rupaye, Bikaner</div>
              <div className="pv-line pv-a" style={{ animationDelay: "1.6s" }}>3 clinic mile hain. Option 1: Skin Care Clinic, ₹400…</div>
              <div className="pv-line pv-c" style={{ animationDelay: "2.3s" }}>Pehla</div>
              <div className="pv-status" style={{ animationDelay: "3s" }}>
                <span className="chip chip-amber">Awaiting clinic</span>
                <Icon name="arrow" size={14} />
                <span className="chip chip-green">Accepted · Token 5</span>
              </div>
            </div>
          </div>
        </section>

        <section className="steps">
          {STEPS.map((s, i) => (
            <div className="card step" key={s.title}>
              <span className="step-num">{i + 1}</span>
              <h2>{s.title}</h2>
              <p>{s.body}</p>
            </div>
          ))}
        </section>

        <section className="card">
          <div className="card-head"><h2>What the system guarantees</h2></div>
          <ul className="rules">
            {RULES.map((r) => <li key={r}>{r}</li>)}
          </ul>
        </section>

        <section className="card">
          <div className="card-head"><h2>Two ways to call</h2></div>
          <div className="two-col">
            <div>
              <h3>Browser call</h3>
              <p className="muted">Always available. Uses the computer's microphone and speakers and runs the same assistant.</p>
            </div>
            <div>
              <h3>Phone line (Exotel)</h3>
              <p className="muted">A real phone number. Audio streams to the assistant; the caller page shows a live transcript. If the trial limit runs out, switch to the browser call.</p>
            </div>
          </div>
        </section>
      </main>
    </>
  );
}
