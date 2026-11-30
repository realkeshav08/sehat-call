"""Token callback: when the clinic accepts after a phone caller has hung up, call them back.

The callback goes through Exotel's "connect a number to a call flow" API, into the same
Voicebot flow. When that call's audio stream starts, the bridge recognises the number,
speaks the token message instead of starting a new intake, and hangs up.
"""

from __future__ import annotations

import re
import time
from typing import Any

import httpx

from .config import settings

# last 10 digits of the caller -> what to say when the callback is answered
_PENDING: dict[str, dict[str, Any]] = {}
_TTL_SECONDS = 15 * 60


def last10(number: str | None) -> str:
    return re.sub(r"\D", "", number or "")[-10:]


def configured() -> tuple[bool, str]:
    missing = [name for name, value in (
        ("EXOTEL_API_KEY", settings.exotel_api_key), ("EXOTEL_API_TOKEN", settings.exotel_api_token),
        ("EXOTEL_SID", settings.exotel_sid), ("EXOTEL_VIRTUAL_NUMBER", settings.exotel_virtual_number),
        ("EXOTEL_APP_ID", settings.exotel_app_id),
    ) if not value.strip()]
    return (not missing, "missing " + ", ".join(missing) if missing else "")


def callback_message(booking: dict[str, Any]) -> str:
    spoken = booking.get("spoken") or {}
    if (booking.get("language") or "hi") == "hi":
        return ("Namaste, main Sehat Call se bol raha hoon. " + (spoken.get("line_hi") or "")
                + " Dhanyavaad, apna khayal rakhiye.")
    return ("Hello, this is Sehat Call. " + (spoken.get("line_en") or "") + " Thank you, take care.")


def take(*numbers: str | None) -> dict[str, Any] | None:
    """Pop a waiting callback for any of these numbers (from / to of the stream)."""
    now = time.monotonic()
    for key in list(_PENDING):
        if _PENDING[key]["expires"] < now:
            _PENDING.pop(key, None)
    for number in numbers:
        key = last10(number)
        if key and key in _PENDING:
            return _PENDING.pop(key)
    return None


async def place_token_callback(booking: dict[str, Any]) -> dict[str, Any]:
    ok, reason = configured()
    if not ok:
        return {"ok": False, "reason": reason}
    phone = booking["phone"]
    _PENDING[last10(phone)] = {
        "booking_id": str(booking["id"]),
        "language": booking.get("language") or "hi",
        "message": callback_message(booking),
        "expires": time.monotonic() + _TTL_SECONDS,
    }
    flow_url = f"http://my.exotel.com/{settings.exotel_sid}/exoml/start_voice/{settings.exotel_app_id}"
    try:
        async with httpx.AsyncClient(timeout=20.0) as client:
            res = await client.post(
                f"https://{settings.exotel_subdomain}/v1/Accounts/{settings.exotel_sid}/Calls/connect.json",
                auth=(settings.exotel_api_key, settings.exotel_api_token),
                data={
                    "From": phone,
                    "CallerId": settings.exotel_virtual_number,
                    "Url": flow_url,
                    "CallType": "trans",
                    "TimeLimit": "180",
                    "TimeOut": "30",
                },
            )
    except httpx.HTTPError as exc:
        _PENDING.pop(last10(phone), None)
        return {"ok": False, "reason": f"Exotel unreachable: {type(exc).__name__}"}
    if res.status_code >= 300:
        _PENDING.pop(last10(phone), None)
        # Exotel's error text names the problem (e.g. unverified number on a trial account); no secrets in it.
        return {"ok": False, "reason": f"Exotel HTTP {res.status_code}: {res.text[:200]}"}
    sid = ((res.json() or {}).get("Call") or {}).get("Sid") if res.headers.get("content-type", "").startswith("application/json") else None
    return {"ok": True, "call_sid": sid}
