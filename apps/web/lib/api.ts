const API = process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000";

export function apiBase() {
  return API;
}

async function req<T>(path: string, init?: RequestInit): Promise<T> {
  const res = await fetch(`${API}${path}`, {
    ...init,
    headers: {
      "Content-Type": "application/json",
      ...(init?.headers || {}),
    },
  });
  if (!res.ok) {
    const text = await res.text();
    throw new Error(text || res.statusText);
  }
  return res.json() as Promise<T>;
}

export const api = {
  health: () => req<{ status: string }>("/health"),
  clinics: () => req<any[]>("/clinics"),
  sessions: () => req<any[]>("/sessions"),
  match: (body: { specialty: string; budget_inr?: number; area?: string }) =>
    req<{ options: any[] }>("/match", { method: "POST", body: JSON.stringify(body) }),
  consent: (body: {
    phone: string;
    language: "hi" | "en";
    consent_store: boolean;
    consent_feedback?: boolean;
  }) => req<any>("/consent", { method: "POST", body: JSON.stringify(body) }),
  pending: (body: {
    phone: string;
    clinic_id: string;
    language?: "hi" | "en";
    intake_crux?: Record<string, unknown>;
    idempotency_key?: string;
  }) => req<any>("/bookings/pending", { method: "POST", body: JSON.stringify(body) }),
  accept: (id: string) => req<any>(`/bookings/${id}/accept`, { method: "POST" }),
  startConsult: (id: string) => req<any>(`/bookings/${id}/start-consult`, { method: "POST" }),
  cancel: (id: string) => req<any>(`/bookings/${id}/cancel`, { method: "POST" }),
  expire: (id: string) => req<any>(`/bookings/${id}/expire`, { method: "POST" }),
  complete: (id: string) =>
    req<any>(`/bookings/${id}/complete`, { method: "POST" }),
  feedbackNow: (id: string) =>
    req<any>(`/bookings/${id}/feedback-now`, { method: "POST" }),
  disconnect: () => req<any>("/desk/disconnect", { method: "POST" }),
  deskPending: () => req<any[]>("/desk/pending"),
  walkin: (body: { display_name?: string; clinic_id?: string; session_id?: string }) =>
    req<any>("/desk/walkin", { method: "POST", body: JSON.stringify(body) }),
  board: (sessionId?: string) => req<any>(`/board${sessionId ? `?session_id=${encodeURIComponent(sessionId)}` : ""}`),
  status: (phone: string) => req<any>(`/status?phone=${encodeURIComponent(phone)}`),
  history: (phone: string) => req<any>(`/history?phone=${encodeURIComponent(phone)}`),
  feedback: (body: {
    booking_id: string;
    action: "complete" | "skip" | "decline" | "no_answer";
    rating?: number;
    note?: string;
  }) => req<any>("/feedback", { method: "POST", body: JSON.stringify(body) }),
  booking: (id: string) => req<any>(`/bookings/${id}`),
  voiceProviders: () =>
    req<{ sarvam: boolean; gemini: boolean; fallback: Record<string, string> }>(
      "/voice/providers"
    ),
  voiceSession: (body: { phone: string; language?: string }) =>
    req<any>("/voice/session", { method: "POST", body: JSON.stringify(body) }),
  voiceTurn: (body: { session_id: string; text: string }) =>
    req<any>("/voice/turn", { method: "POST", body: JSON.stringify(body) }),
  voiceTts: (body: { text: string; language?: string }) =>
    req<any>("/voice/tts", { method: "POST", body: JSON.stringify(body) }),
  voiceAsr: async (blob: Blob, language = "hi") => {
    const fd = new FormData();
    fd.append("file", blob, "audio.webm");
    fd.append("language", language);
    const res = await fetch(`${API}/voice/asr`, { method: "POST", body: fd });
    if (!res.ok) throw new Error(await res.text());
    return res.json();
  },
  telephonyStatus: () => req<any>("/telephony/status"),
  calls: (opts: { pipe?: string; active?: boolean } = {}) => {
    const q = new URLSearchParams();
    if (opts.pipe) q.set("pipe", opts.pipe);
    if (opts.active === false) q.set("active", "false");
    return req<any[]>(`/telephony/calls${q.toString() ? `?${q}` : ""}`);
  },
  call: (callId: string) => req<any>(`/telephony/calls/${callId}`),
  browserCallStart: (body: { phone: string; language?: string }) =>
    req<any>("/telephony/browser/start", { method: "POST", body: JSON.stringify(body) }),
  telephonyUtterance: (body: { call_id?: string; text: string }) =>
    req<any>("/telephony/utterance", { method: "POST", body: JSON.stringify(body) }),
  telephonyHangup: (callId: string) =>
    req<any>(`/telephony/hangup/${callId}`, { method: "POST" }),
  exhaustPipe: (body: { pipe: string; reason?: string; minutes?: number }) =>
    req<any>("/telephony/admin/exhaust", { method: "POST", body: JSON.stringify(body) }),
  clearExhaust: () => req<any>("/telephony/admin/clear-exhaust", { method: "POST" }),
  webhookUrls: () => req<any>("/telephony/webhook-urls"),
};
