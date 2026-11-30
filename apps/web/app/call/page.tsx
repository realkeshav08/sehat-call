"use client";

import { useEffect, useState } from "react";
import { api } from "@/lib/api";
import AppHeader from "../components/AppHeader";
import BrowserCall from "./BrowserCall";
import PhoneMonitor from "./PhoneMonitor";

type Channel = "browser" | "exotel";

export default function CallPage() {
  const [channel, setChannel] = useState<Channel>("browser");
  const [tel, setTel] = useState<any>(null);

  useEffect(() => {
    const load = () => api.telephonyStatus().then(setTel).catch(() => null);
    load();
    const t = setInterval(load, 5000);
    return () => clearInterval(t);
  }, []);

  const exotel = tel?.pipes?.find((p: any) => p.name === "exotel");

  return (
    <>
      <AppHeader />
      <main className="page">
        <div className="page-head">
          <div>
            <h1>Caller</h1>
            <p className="muted">
              Book a clinic visit by voice. The clinic desk confirms every request before a token is issued.
            </p>
          </div>
          <div className="segmented" role="tablist" aria-label="Calling channel">
            <button role="tab" aria-selected={channel === "browser"} className={channel === "browser" ? "is-on" : ""} onClick={() => setChannel("browser")}>
              Browser call
            </button>
            <button role="tab" aria-selected={channel === "exotel"} className={channel === "exotel" ? "is-on" : ""} onClick={() => setChannel("exotel")}>
              Phone line · Exotel
              <span className={`dot ${exotel?.available ? "dot-green" : "dot-grey"}`} aria-label={exotel?.available ? "ready" : "unavailable"} />
            </button>
          </div>
        </div>

        {/* Keep the browser call mounted so switching tabs never drops a live call. */}
        <div hidden={channel !== "browser"}><BrowserCall /></div>
        {channel === "exotel" && <PhoneMonitor tel={tel} onUseBrowser={() => setChannel("browser")} />}
      </main>
    </>
  );
}
