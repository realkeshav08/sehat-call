# SEHAT CALL — Telephony pipes

Browser `/call` is the **primary demo** and always works. Exotel is an optional phone integration.

## Fallback chain

```
exotel → browser
```

Set via `TELEPHONY_CHAIN`. This chain reports optional PSTN availability; `/call` always starts directly on the browser pipe, independent of Exotel.

## Optional Exotel setup

1. Copy `.env.example` → `.env` and fill Exotel keys if you want to test phone calls.
2. Expose the API publicly through a WebSocket-capable HTTPS tunnel and set `PUBLIC_BASE_URL`.
3. Configure the Exotel ExoPhone's App Bazaar flow with **Greeting → Voicebot**. The Voicebot URL must be a public `wss://` endpoint, not an HTTP answer URL.

| Provider | Webhook |
|---|---|
| Exotel | `{PUBLIC_BASE_URL}/telephony/exotel/inbound` (session stub; use Voicebot WSS for two-way audio) |

List URLs: `GET /telephony/webhook-urls`

### Exotel Voicebot audio

Set `EXOTEL_API_KEY`, `EXOTEL_API_TOKEN`, `EXOTEL_SID`, `EXOTEL_VIRTUAL_NUMBER`, `EXOTEL_STREAM_TOKEN` (a long random value), and `SARVAM_API_KEY` in the ignored root `.env`. Restart the API/container. Publish port 8000 through an HTTPS tunnel that supports WebSockets, set `PUBLIC_BASE_URL` to that tunnel origin, and enter this URL in the **Voicebot** applet:

```
wss://<your-public-host>/telephony/exotel/media/<EXOTEL_STREAM_TOKEN>
```

The bridge consumes Exotel's 8 kHz raw PCM, transcribes utterances with Sarvam, sends turns through the same consent/booking state machine, and plays Sarvam TTS back. It checks for desk Accept and provisional wait changes while the call remains open. Do not save the flow with an empty or placeholder URL. The browser demo continues to work without any of these keys.

The helper script starts a Cloudflare quick tunnel, writes `PUBLIC_BASE_URL` into `.env`, restarts the API and prints the exact Voicebot URL to paste into Exotel:

```powershell
.\scripts\start_tunnel.ps1          # new tunnel
.\scripts\start_tunnel.ps1 -Check   # check the current tunnel, change nothing
```

A quick tunnel gets a new hostname each time it starts, so paste the printed URL into the Voicebot applet again after a restart. While the tunnel is down, the app shows the Exotel line as offline.

### Token callback

If the caller has already hung up when the clinic accepts, the API calls them back through Exotel's connect-to-flow API (set `EXOTEL_APP_ID` to the flow id) and speaks the token. Trial accounts can only call verified numbers.

## Demo without keys

- `/call` → **Start call** (ringing → connected → AI)
- `/desk` → pipe health + **Pause Exotel** to show fallback lights
- Booking path unchanged

## Trial honesty

- **Exotel:** India-shaped; trial number may require PIN for unverified callers

When a pipe is exhausted, call `POST /telephony/admin/exhaust` (or desk button). Core app never dies.

Pipe health indicates configured credentials and simulated exhaustion, not a live credit check. An Exotel call cannot transfer itself into the browser; the browser demo remains available separately. Validate the Exotel phone call before describing it as live-verified.
