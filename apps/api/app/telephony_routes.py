from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from .events import bus
from .telephony.router import router as tel

api = APIRouter(prefix="/telephony", tags=["telephony"])

PipeName = Literal["exotel", "browser"]


class BrowserStart(BaseModel):
    phone: str = Field(min_length=8, max_length=20)
    language: str = "hi"


class UtteranceBody(BaseModel):
    call_id: str | None = None
    provider_call_id: str | None = None
    text: str = Field(min_length=0, max_length=2000)


class ExhaustBody(BaseModel):
    pipe: PipeName
    reason: str = "credits_exhausted"
    minutes: int = 30


@api.get("/status")
def telephony_status() -> dict[str, Any]:
    return tel.status()


@api.post("/browser/start")
async def browser_start(body: BrowserStart) -> dict[str, Any]:
    return await tel.start_browser_call(body.phone, body.language)


@api.post("/utterance")
async def utterance(body: UtteranceBody) -> dict[str, Any]:
    try:
        return await tel.ingest_utterance(
            call_id=body.call_id,
            provider_call_id=body.provider_call_id,
            text=body.text,
        )
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@api.post("/hangup/{call_id}")
async def hangup(call_id: str) -> dict[str, Any]:
    try:
        call = tel.hangup(call_id)
        await bus.publish("call_ended", call)
        return call
    except KeyError as e:
        raise HTTPException(404, str(e)) from e


@api.get("/calls")
def list_calls(active: bool = True, pipe: PipeName | None = None) -> list[dict[str, Any]]:
    return tel.list_calls(active_only=active, pipe=pipe)


@api.get("/calls/{call_id}")
def get_call(call_id: str) -> dict[str, Any]:
    call = tel.get_call(call_id)
    if not call:
        raise HTTPException(404, "call not found")
    return call.to_dict()


@api.post("/admin/exhaust")
def exhaust(body: ExhaustBody) -> dict[str, Any]:
    """Simulate trial exhaustion — forces fallback to next pipe."""
    return tel.mark_exhausted(body.pipe, body.reason, body.minutes)


@api.post("/admin/clear-exhaust")
def clear_exhaust(pipe: PipeName | None = None) -> dict[str, Any]:
    return tel.clear_exhausted(pipe)


# ─── Exotel webhooks ───────────────────────────────────────────────


@api.api_route("/exotel/inbound", methods=["GET", "POST"])
async def exotel_inbound(request: Request) -> dict[str, Any]:
    """Exotel passthru / applet webhook. Map CallSid + From into our session."""
    data = dict(request.query_params)
    if request.method == "POST":
        try:
            form = await request.form()
            data.update({k: str(v) for k, v in form.items()})
        except Exception:
            pass

    from_number = data.get("CallFrom") or data.get("From") or data.get("from") or "unknown"
    call_sid = data.get("CallSid") or data.get("call_sid") or data.get("Sid") or "exotel-unknown"

    result = await tel.inbound_pstn("exotel", from_number, str(call_sid))
    # Exotel often expects JSON/passthru URL behavior; return speak text for applet Speak
    return {
        "ok": result.get("ok", True),
        "destination": {"type": "absolute", "value": result.get("speak", "")},
        **result,
    }


@api.api_route("/exotel/status", methods=["GET", "POST"])
async def exotel_status(request: Request) -> dict[str, str]:
    data = dict(request.query_params)
    if request.method == "POST":
        try:
            form = await request.form()
            data.update({k: str(v) for k, v in form.items()})
        except Exception:
            pass
    status = (data.get("Status") or data.get("DialCallStatus") or "").lower()
    # A caller hanging up or a busy line is not a provider outage, so the pipe is
    # not paused automatically. Use the desk "Pause Exotel" control when the trial
    # limit is used up; the browser path is unaffected either way.
    await bus.publish("exotel_status", {"status": status, "call_sid": data.get("CallSid")})
    return {"ok": "true"}


@api.get("/webhook-urls")
def webhook_urls() -> dict[str, Any]:
    base = settings_public()
    wss = base.replace("https://", "wss://").replace("http://", "ws://")
    return {
        "exotel_inbound": f"{base}/telephony/exotel/inbound",
        "exotel_voicebot_wss": f"{wss}/telephony/exotel/media/<EXOTEL_STREAM_TOKEN>",
        "hint": "Exotel: use the Voicebot applet WSS URL with a public HTTPS tunnel and Sarvam key. Never expose the stream token publicly.",
    }


def settings_public() -> str:
    from .config import settings

    return settings.public_base_url.rstrip("/")
