from __future__ import annotations

from .base import PipeHealth, TelephonyProvider


class BrowserProvider(TelephonyProvider):
    """Always-on demo pipe — mic/text in /call. Never exhausted by credits."""

    name = "browser"

    def health(self) -> PipeHealth:
        return PipeHealth(
            name="browser",
            configured=True,
            healthy=True,
            credits_ok=True,
            message="Browser /call always available",
            virtual_number=None,
        )

    def mark_exhausted(self, reason: str, minutes: int = 30) -> None:
        # Browser is never exhausted
        return
