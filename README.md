# Sehat Call

**Healthcare just a phone call away.** Families who use a basic keypad phone can find an affordable clinic and request a visit by voice, in Hindi, Hinglish or English. The clinic confirms every request before a token is issued.

Built by **DuoTech (Keshav & Komal)** for the Scaler × Wispr hackathon, *India Runs on Voice*: Healthcare track.

## How it works

1. **The caller dials in**, by phone through Exotel or with a browser call.
2. **Consent first.** Nothing is stored until the caller agrees.
3. **Short intake.** The assistant asks about the problem, budget and area, and understands everyday speech ("do din se khansi hai, budget do sau se teen sau, Bikaner").
4. **Matched clinics.** Up to three clinics by specialty, fee and area. If nothing fits the budget, it says so and offers the closest options.
5. **The clinic decides.** The request waits on the clinic desk as a soft hold. Only staff **Accept** issues a token and a wait estimate.
6. **The caller hears the outcome**, live on the call or through an automatic callback if they have hung up.

Ground rules the system enforces: no confirmation without clinic Accept, walk-ins and callers share one queue, waits are ranges (never fake clock times), "clinic offline" means "cannot confirm", payment only at the clinic, and emergencies are directed to 108.

## Two ways to call

| Channel | When to use | What you need |
|---|---|---|
| **Browser call** (`/call`) | Always available | Nothing; Sarvam key for natural voice |
| **Phone line** (Exotel) | A real phone number | Exotel Voicebot flow, public tunnel, Sarvam key. See [docs/TELEPHONY.md](docs/TELEPHONY.md) |

Both channels use the same assistant and land on the same clinic desk. If the Exotel trial limit runs out, pause it on the desk and keep using the browser call.

## Quick start

```bash
cp .env.example .env      # keys are optional
docker compose up --build
```

- Overview: http://localhost:3000
- Caller: http://localhost:3000/call
- Clinic desk: http://localhost:3000/desk
- API health: http://localhost:8000/health

Open `/call` and `/desk` side by side. Postgres runs on host port **5433**.

**Without any keys** the app still works: a rule-based assistant, browser speech recognition (or typing) and browser text-to-speech.
**With keys:**
- `SARVAM_API_KEY`: Sarvam speech recognition (romanized Hinglish) and Hindi/English voice
- `GEMINI_API_KEY`: Gemini helps interpret free speech. It only proposes structured intents; the booking engine validates and performs every action, so consent, queue state and confirmations never come from free-form model text.

## Clinic desk

- One live queue per clinic session, phone requests and walk-ins together
- Pending requests from every clinic, with a hold countdown and Accept / Decline
- Walk-in registration (a caller on the line hears the updated wait)
- Consult → complete → optional feedback (skipping feedback never changes a booking)
- Live calls, channel health, Pause Exotel, Simulate clinic offline
- Patient history kept separate from live intake

## Stack

| Piece | Choice |
|---|---|
| Web | Next.js 15 (React 19): `/call`, `/desk` |
| API | FastAPI, server-sent events for live updates |
| Database | Postgres 16 |
| Speech | Sarvam (ASR + TTS), browser speech as fallback |
| Phone | Exotel Voicebot (bidirectional audio over WebSocket) |
| Language understanding | Rule-based engine with optional Gemini intent extraction |

## Demo data

42 **fictional** clinics in Bikaner and Delhi across 8 specialties (general, skin, child, ENT, eye, dental, women's health, bone and joint), with fees from ₹100 to ₹800. One clinic has no listed fee, to show "fee unknown". Four walk-ins are pre-seeded in the Skin Care Clinic Bikaner queue. Data is created from `db/seed.sql` and `apps/api/app/migrations.sql` on startup.

## Privacy

Only the phone number and routing details (problem, specialty, budget, area) are stored, and only after consent. No diagnosis is made, no payment is taken, and raw call audio is not stored.
