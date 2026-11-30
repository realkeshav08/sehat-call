"use client";

import Link from "next/link";
import { usePathname } from "next/navigation";
import { useEffect, useState } from "react";
import { api } from "@/lib/api";

const NAV = [
  { href: "/", label: "Overview" },
  { href: "/call", label: "Caller" },
  { href: "/desk", label: "Clinic desk" },
];

export default function AppHeader() {
  const path = usePathname();
  const [tel, setTel] = useState<any>(null);
  const [apiUp, setApiUp] = useState<boolean | null>(null);

  useEffect(() => {
    const load = () =>
      api.telephonyStatus().then((t) => { setTel(t); setApiUp(true); }).catch(() => setApiUp(false));
    load();
    const t = setInterval(load, 8000);
    return () => clearInterval(t);
  }, []);

  const exotel = tel?.pipes?.find((p: any) => p.name === "exotel");

  return (
    <header className="appbar">
      <div className="appbar-inner">
        <Link href="/" className="logo" aria-label="Sehat Call home">
          <span className="logo-mark" aria-hidden="true" />
          Sehat Call
        </Link>
        <nav className="appnav" aria-label="Main">
          {NAV.map((n) => (
            <Link key={n.href} href={n.href} className={path === n.href ? "is-active" : ""}>
              {n.label}
            </Link>
          ))}
        </nav>
        <div className="appbar-status" aria-label="Channel status">
          {apiUp === false ? (
            <span className="pill pill-red"><i />API offline</span>
          ) : (
            <>
              <span className="pill pill-green" title="Browser calls are always available"><i />Browser</span>
              <span
                className={`pill ${exotel?.available ? "pill-green" : "pill-grey"}`}
                title={exotel?.message || "Exotel phone line"}
              >
                <i />Exotel {exotel?.available ? "ready" : exotel?.disabled_until ? "paused" : exotel?.configured ? "offline" : "off"}
              </span>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
