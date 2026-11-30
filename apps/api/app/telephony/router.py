from __future__ import annotations

import re
import uuid
from typing import Any

from .. import voice as voice_svc
from ..config import settings
from ..events import bus
from .base import CallSession, PipeName, TelephonyProvider, utcnow
from .browser import BrowserProvider
from .exotel import ExotelProvider

# Active call sessions (in-memory demo)
CALLS: dict[str, CallSession] = {}
CALLS_BY_PROVIDER: dict[str, str] = {}  # provider_call_id -> call id


class TelephonyRouter:
    def __init__(self) -> None:
        self.providers: dict[PipeName, TelephonyProvider] = {
            "exotel": ExotelProvider(),
            "browser": BrowserProvider(),
        }

    def chain(self) -> list[PipeName]:
        raw = settings.telephony_chain or "exotel,browser"
        names: list[PipeName] = []
        for part in raw.split(","):
            n = part.strip().lower()
            if n in self.providers and n not in names:
                names.append(n)  # type: ignore[arg-type]
        if "browser" not in names:
            names.append("browser")
        return names

    def status(self) -> dict[str, Any]:
        chain = self.chain()
        pipes = [self.providers[n].health().to_dict() for n in chain]
        active = next((p for p in pipes if p["available"] and p["name"] != "browser"), None)
        return {
            "chain": chain,
            "active_pstn": active["name"] if active else None,
            "fallback": "browser",
            "pipes": pipes,
            "numbers": {
                p["name"]: p["virtual_number"] for p in pipes if p.get("virtual_number")
            },
            "live_calls": {
                name: sum(1 for c in CALLS.values() if c.pipe == name and c.state != "ended")
                for name in chain
            },
            "exotel_last_live_at": (
                self.providers["exotel"].last_live_at.isoformat()  # type: ignore[attr-defined]
                if getattr(self.providers["exotel"], "last_live_at", None) else None
            ),
            "note": "Exotel 'ready' means the Voicebot bridge is configured; a live call proves it. Browser /call always works.",
        }

    def pick_pipe(self, prefer: PipeName | None = None) -> PipeName:
        if prefer and prefer in self.providers and self.providers[prefer].is_available():
            return prefer
        for name in self.chain():
            if self.providers[name].is_available():
                return name
        return "browser"

    def mark_exhausted(self, pipe: PipeName, reason: str, minutes: int = 30) -> dict[str, Any]:
        if pipe == "browser":
            return {"ok": False, "message": "browser cannot be exhausted"}
        self.providers[pipe].mark_exhausted(reason, minutes=minutes)
        return self.status()

    def clear_exhausted(self, pipe: PipeName | None = None) -> dict[str, Any]:
        targets = [pipe] if pipe else list(self.providers.keys())
        for name in targets:
            if name == "browser" or name not in self.providers:
                continue
            p = self.providers[name]
            if hasattr(p, "_disabled_until"):
                p._disabled_until = None  # type: ignore[attr-defined]
                p._disable_reason = ""  # type: ignore[attr-defined]
        return self.status()

    async def start_browser_call(self, phone: str, language: str = "hi") -> dict[str, Any]:
        """Ringing → connected theatre, then attach voice session."""
        call_id = str(uuid.uuid4())
        call = CallSession(
            id=call_id,
            pipe="browser",
            phone=phone,
            state="ringing",
            language="hi" if language.startswith("hi") else "en",
        )
        CALLS[call_id] = call
        await bus.publish("call_ringing", call.to_dict())

        # Attach SEHAT voice session (AI agent)
        voice = voice_svc.start_session(phone, call.language, channel="browser")
        call.voice_session_id = voice["session_id"]
        call.state = "connected"
        call.connected_at = utcnow()
        call.meta["greeting"] = voice["reply"]
        self._remember(call, "assistant", voice["reply"], step=voice["step"])
        await bus.publish("call_connected", call.to_dict())

        return {
            "call": call.to_dict(),
            "voice": voice,
            "pipe": "browser",
            "theatre": ["ringing", "connected"],
        }

    async def inbound_pstn(
        self,
        pipe: PipeName,
        from_number: str,
        provider_call_id: str,
        language: str = "hi",
    ) -> dict[str, Any]:
        """Handle inbound webhook from a PSTN provider."""
        if pipe != "exotel":
            raise ValueError("invalid pstn pipe")

        provider = self.providers[pipe]
        if not provider.is_available():
            # A failed phone call cannot transfer itself into the browser demo.
            return {
                "ok": False,
                "pipe": pipe,
                "fallback_pipe": "browser",
                "action": "reject_or_redirect",
                "message": "exotel unavailable; use browser demo",
                "speak": "SEHAT CALL number temporarily unavailable. Please use the browser demo or try again later.",
            }

        existing_id = CALLS_BY_PROVIDER.get(provider_call_id)
        existing = CALLS.get(existing_id) if existing_id else None
        if existing and existing.pipe == pipe and existing.voice_session_id and existing.state == "connected":
            return {
                "ok": True,
                "call": existing.to_dict(),
                "voice": {"session_id": existing.voice_session_id},
                "speak": existing.meta.get("greeting") or "Namaste. SEHAT CALL.",
                "pipe": pipe,
            }

        call_id = str(uuid.uuid4())
        call = CallSession(
            id=call_id,
            pipe=pipe,
            phone=from_number,
            state="ringing",
            provider_call_id=provider_call_id,
            language="hi" if language.startswith("hi") else "en",
        )
        CALLS[call_id] = call
        CALLS_BY_PROVIDER[provider_call_id] = call_id
        await bus.publish("call_ringing", call.to_dict())

        voice = voice_svc.start_session(from_number, call.language, channel=pipe)
        call.voice_session_id = voice["session_id"]
        call.state = "connected"
        call.connected_at = utcnow()
        call.meta["greeting"] = voice["reply"]
        self._remember(call, "assistant", voice["reply"], step=voice["step"])
        provider.note_live_call()  # type: ignore[attr-defined]
        await bus.publish("call_connected", call.to_dict())
        await self._publish_turn(call, None, voice["reply"], voice["step"], None)

        return {
            "ok": True,
            "call": call.to_dict(),
            "voice": voice,
            "speak": voice["reply"],
            "pipe": pipe,
        }

    async def ingest_utterance(
        self, call_id: str | None = None, provider_call_id: str | None = None, text: str = ""
    ) -> dict[str, Any]:
        call = None
        if call_id:
            call = CALLS.get(call_id)
        elif provider_call_id:
            cid = CALLS_BY_PROVIDER.get(provider_call_id)
            call = CALLS.get(cid) if cid else None
        if not call or not call.voice_session_id:
            raise KeyError("call not found")
        if call.state == "ended":
            raise PermissionError("call already ended")
        result = await voice_svc.handle_turn(call.voice_session_id, text)
        self._remember(call, "caller", text)
        call.meta["intake"] = result.get("intake")
        call.meta["options_count"] = len(result.get("options") or [])
        call.meta["language"] = result.get("language")
        self._remember(call, "assistant", result.get("reply") or "", step=result.get("step"),
                       booking_id=result.get("booking_id"))
        await self._publish_turn(call, text, result.get("reply") or "", result.get("step"), result.get("booking_id"))
        return {"call": call.to_dict(), "turn": result, "speak": result.get("reply")}

    def announce(self, call: CallSession, text: str) -> None:
        """Record an unprompted assistant line (queue update / Accept) for monitors."""
        self._remember(call, "assistant", text)

    @staticmethod
    def _remember(call: CallSession, role: str, text: str, step: str | None = None,
                  booking_id: str | None = None) -> None:
        transcript = call.meta.setdefault("transcript", [])
        transcript.append({"role": role, "text": text, "at": utcnow().isoformat()})
        del transcript[:-60]
        if step:
            call.meta["step"] = step
        if booking_id:
            call.meta["booking_id"] = booking_id

    async def _publish_turn(self, call: CallSession, caller: str | None, reply: str,
                            step: str | None, booking_id: str | None) -> None:
        await bus.publish("call_turn", {
            "call_id": call.id, "pipe": call.pipe, "phone": call.phone,
            "caller": caller, "reply": reply, "step": step, "booking_id": booking_id,
        })

    def list_calls(self, active_only: bool = True, pipe: str | None = None) -> list[dict[str, Any]]:
        calls = sorted(CALLS.values(), key=lambda c: c.created_at, reverse=True)
        out = []
        for call in calls:
            if active_only and call.state == "ended":
                continue
            if pipe and call.pipe != pipe:
                continue
            out.append(call.to_dict())
            if len(out) >= 20:
                break
        return out

    def has_live_call(self, phone: str, pipe: str | None = None) -> bool:
        digits = re.sub(r"\D", "", phone or "")[-10:]
        return any(
            c.state != "ended" and (pipe is None or c.pipe == pipe) and re.sub(r"\D", "", c.phone or "")[-10:] == digits
            for c in CALLS.values()
        )

    def hangup(self, call_id: str) -> dict[str, Any]:
        call = CALLS.get(call_id)
        if not call:
            raise KeyError("call not found")
        call.state = "ended"
        call.ended_at = utcnow()
        return call.to_dict()

    def get_call(self, call_id: str) -> CallSession | None:
        return CALLS.get(call_id)

    def get_by_provider_call_id(self, provider_call_id: str) -> CallSession | None:
        call_id = CALLS_BY_PROVIDER.get(provider_call_id)
        return CALLS.get(call_id) if call_id else None

router = TelephonyRouter()
