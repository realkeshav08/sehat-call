from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Any, Literal

PipeName = Literal["exotel", "browser"]
CallState = Literal["idle", "ringing", "connected", "ended", "failed"]


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


@dataclass
class PipeHealth:
    name: PipeName
    configured: bool
    healthy: bool
    credits_ok: bool
    message: str = ""
    virtual_number: str | None = None
    disabled_until: datetime | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "configured": self.configured,
            "healthy": self.healthy,
            "credits_ok": self.credits_ok,
            "available": self.configured and self.healthy and self.credits_ok,
            "message": self.message,
            "virtual_number": self.virtual_number,
            "disabled_until": self.disabled_until.isoformat() if self.disabled_until else None,
        }


@dataclass
class CallSession:
    id: str
    pipe: PipeName
    phone: str
    state: CallState = "idle"
    provider_call_id: str | None = None
    voice_session_id: str | None = None
    language: str = "hi"
    created_at: datetime = field(default_factory=utcnow)
    connected_at: datetime | None = None
    ended_at: datetime | None = None
    meta: dict[str, Any] = field(default_factory=dict)

    def to_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "pipe": self.pipe,
            "phone": self.phone,
            "state": self.state,
            "provider_call_id": self.provider_call_id,
            "voice_session_id": self.voice_session_id,
            "language": self.language,
            "created_at": self.created_at.isoformat(),
            "connected_at": self.connected_at.isoformat() if self.connected_at else None,
            "ended_at": self.ended_at.isoformat() if self.ended_at else None,
            "meta": self.meta,
        }


class TelephonyProvider(ABC):
    name: PipeName

    @abstractmethod
    def health(self) -> PipeHealth:
        ...

    @abstractmethod
    def mark_exhausted(self, reason: str, minutes: int = 30) -> None:
        ...

    def is_available(self) -> bool:
        h = self.health()
        if h.disabled_until and h.disabled_until > utcnow():
            return False
        return h.configured and h.healthy and h.credits_ok
