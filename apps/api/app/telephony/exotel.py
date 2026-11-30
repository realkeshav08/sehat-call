from __future__ import annotations

from datetime import datetime, timedelta

from ..config import settings
from .base import PipeHealth, TelephonyProvider, utcnow


class ExotelProvider(TelephonyProvider):
    """Optional live phone path via the Exotel Voicebot applet (WSS audio bridge).

    The Voicebot stream only needs EXOTEL_STREAM_TOKEN plus Sarvam for ASR/TTS.
    REST credentials are informational (dashboard / future outbound calls).
    """

    name = "exotel"

    def __init__(self) -> None:
        self._disabled_until: datetime | None = None
        self._disable_reason = ""
        self.last_live_at: datetime | None = None
        # Set by the tunnel watchdog: None = not checked yet / not applicable.
        self.tunnel_ok: bool | None = None
        self.tunnel_checked_at: datetime | None = None

    def note_live_call(self) -> None:
        self.last_live_at = utcnow()

    def missing(self) -> list[str]:
        out = []
        if not settings.exotel_stream_token.strip():
            out.append("EXOTEL_STREAM_TOKEN")
        if not settings.sarvam_api_key.strip():
            out.append("SARVAM_API_KEY")
        if not settings.exotel_virtual_number.strip():
            out.append("EXOTEL_VIRTUAL_NUMBER")
        return out

    def health(self) -> PipeHealth:
        missing = self.missing()
        configured = not missing
        disabled = bool(self._disabled_until and self._disabled_until > utcnow())
        tunnel_down = configured and self.tunnel_ok is False
        if disabled:
            message = f"Paused: {self._disable_reason}"
        elif not configured:
            message = "Missing " + ", ".join(missing)
        elif tunnel_down:
            message = "Public tunnel unreachable — run scripts/start_tunnel.ps1 and update the Exotel Voicebot URL"
        elif self.last_live_at:
            message = f"Last live call {self.last_live_at.strftime('%H:%M UTC')}"
        else:
            message = "Ready — no live call seen since API start"
        return PipeHealth(
            name="exotel",
            configured=configured,
            healthy=configured and not disabled and not tunnel_down,
            credits_ok=not disabled,
            message=message,
            virtual_number=settings.exotel_virtual_number or None,
            disabled_until=self._disabled_until if disabled else None,
        )

    def mark_exhausted(self, reason: str, minutes: int = 30) -> None:
        self._disabled_until = utcnow() + timedelta(minutes=minutes)
        self._disable_reason = reason
