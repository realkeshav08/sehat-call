"""Sarvam ASR/TTS — real API when key set; clear fallbacks otherwise."""

from __future__ import annotations

import base64
from typing import Any

import httpx

from .config import settings

SARVAM_BASE = "https://api.sarvam.ai"


def configured() -> bool:
    return bool(settings.sarvam_api_key.strip())


async def transcribe(
    audio_bytes: bytes, filename: str = "audio.webm",
    language_code: str | None = None, mode: str = "transcribe",
) -> dict[str, Any]:
    if not configured():
        return {
            "ok": False,
            "provider": "fallback",
            "transcript": "",
            "message": "SARVAM_API_KEY missing — use browser ASR or text fallback",
        }

    data = {
        "model": "saaras:v4",
        "mode": mode,
    }
    if language_code:
        data["language_code"] = language_code

    async with httpx.AsyncClient(timeout=60.0) as client:
        res = await client.post(
            f"{SARVAM_BASE}/speech-to-text",
            headers={"api-subscription-key": settings.sarvam_api_key},
            data=data,
            files={"file": (filename, audio_bytes, "application/octet-stream")},
        )
    if res.status_code >= 400:
        return {
            "ok": False,
            "provider": "sarvam",
            "transcript": "",
            "message": res.text,
            "status_code": res.status_code,
        }
    body = res.json()
    return {
        "ok": True,
        "provider": "sarvam",
        "transcript": body.get("transcript") or "",
        "language_code": body.get("language_code"),
        "raw": body,
    }


async def synthesize(text: str, language: str = "hi") -> dict[str, Any]:
    if not configured():
        return {
            "ok": False,
            "provider": "fallback",
            "audio_base64": None,
            "message": "SARVAM_API_KEY missing — use browser speechSynthesis",
            "text": text,
        }

    lang = "hi-IN" if language.startswith("hi") else "en-IN"
    speaker = "ishita" if lang.startswith("hi") else "shubh"
    payload = {
        "text": text[:2400],
        "language_code": lang,
        "model": "bulbul:v3",
        "speaker": speaker,
        "pace": 1.0,
        "speech_sample_rate": 22050,
        "output_audio_codec": "wav",
        "enable_preprocessing": True,
    }
    async with httpx.AsyncClient(timeout=60.0) as client:
        res = await client.post(
            f"{SARVAM_BASE}/text-to-speech",
            headers={
                "api-subscription-key": settings.sarvam_api_key,
                "Content-Type": "application/json",
            },
            json=payload,
        )

    if res.status_code >= 400:
        return {
            "ok": False,
            "provider": "sarvam",
            "audio_base64": None,
            "message": res.text,
            "status_code": res.status_code,
            "text": text,
        }

    body = res.json()
    audios = body.get("audios") or []
    b64 = audios[0] if audios else None
    return {
        "ok": bool(b64),
        "provider": "sarvam",
        "audio_base64": b64,
        "mime": "audio/wav",
        "text": text,
        "raw": {"request_id": body.get("request_id")},
    }


def decode_audio_b64(b64: str) -> bytes:
    return base64.b64decode(b64)
