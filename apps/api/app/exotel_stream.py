"""Exotel Voicebot bidirectional PCM bridge for a single live phone call.

The Voicebot applet streams 16-bit mono PCM over WebSocket. Sarvam handles
speech recognition and synthesis; the existing voice session owns all booking
decisions. No raw audio or transcript is stored in Postgres.
"""

from __future__ import annotations

import asyncio
import audioop
import base64
import binascii
import io
import logging
import time
import wave
from uuid import UUID

from fastapi import APIRouter, WebSocket, WebSocketDisconnect

from . import sarvam
from .config import settings
from .db import get_conn
from .events import bus
from . import service as svc
from .telephony.router import router as tel

router = APIRouter()
log = logging.getLogger("uvicorn.error")


def pcm_to_wav(pcm: bytes, sample_rate: int) -> bytes:
    out = io.BytesIO()
    with wave.open(out, "wb") as f:
        f.setnchannels(1)
        f.setsampwidth(2)
        f.setframerate(sample_rate)
        f.writeframes(pcm)
    return out.getvalue()


def tts_to_pcm(audio_base64: str, sample_rate: int) -> bytes:
    raw = base64.b64decode(audio_base64)
    with wave.open(io.BytesIO(raw), "rb") as f:
        frames = f.readframes(f.getnframes())
        width = f.getsampwidth()
        if f.getnchannels() == 2:
            frames = audioop.tomono(frames, width, 0.5, 0.5)
        if width != 2:
            frames = audioop.lin2lin(frames, width, 2)
        if f.getframerate() != sample_rate:
            frames = audioop.ratecv(frames, 2, 1, f.getframerate(), sample_rate, None)[0]
    return frames


def digit_for_step(digit: str, step: str) -> str:
    if step == "language":
        return {"1": "Hindi", "2": "English"}.get(digit, digit)
    if step in ("consent", "feedback_consent", "confirm_details"):
        return {"1": "haan", "2": "nahi"}.get(digit, digit)
    return digit


@router.websocket("/telephony/exotel/media")
async def exotel_media(ws: WebSocket) -> None:
    await _exotel_media(ws, ws.query_params.get("token"))


@router.websocket("/telephony/exotel/media/{path_token}")
async def exotel_media_path_token(ws: WebSocket, path_token: str) -> None:
    """Same bridge with the token in the path, for setups that drop the query string."""
    await _exotel_media(ws, path_token)


async def _exotel_media(ws: WebSocket, token: str | None) -> None:
    if not settings.exotel_stream_token or token != settings.exotel_stream_token:
        # Log why (never the values) so a misconfigured Voicebot URL is easy to spot.
        reason = ("server token unset" if not settings.exotel_stream_token
                  else "token missing" if not token
                  else f"token mismatch (got {len(token)} chars, expected {len(settings.exotel_stream_token)})")
        log.warning("Exotel media rejected: %s; query keys=%s; path=%s",
                    reason, sorted(ws.query_params.keys()), ws.url.path.split("/media")[0] + "/media/…")
        await ws.close(code=1008)
        return
    if not sarvam.configured():
        await ws.close(code=1011, reason="SARVAM_API_KEY required for live audio")
        return

    await ws.accept()
    stream_sid = ""
    call_id: str | None = None
    provider_call_id = ""
    voice_session_id = ""
    sample_rate = 8000
    awaiting_mark = False
    mark_deadline = 0.0
    hang_up_after_reply = False  # caller said goodbye: end the call once the closing line has played
    speech = bytearray()
    speech_started = False
    silence_ms = 0
    last_booking: tuple | None = None
    last_check_at = time.monotonic()

    async def say(text: str, language: str = "hi") -> None:
        nonlocal awaiting_mark, mark_deadline
        result = await sarvam.synthesize(text, language=language)
        if not result.get("ok") or not result.get("audio_base64"):
            raise RuntimeError("Sarvam TTS unavailable")
        pcm = tts_to_pcm(result["audio_base64"], sample_rate)
        # Exotel accepts 3.2–100 KB PCM chunks, each a multiple of 320 bytes.
        for offset in range(0, len(pcm), 3200):
            chunk = pcm[offset:offset + 3200]
            chunk += bytes((-len(chunk)) % 3200)
            await ws.send_json({
                "event": "media", "stream_sid": stream_sid,
                "media": {"payload": base64.b64encode(chunk).decode("ascii")},
            })
        awaiting_mark = True
        # If Exotel never echoes the mark, stop ignoring the caller once the
        # reply has had time to play (16-bit mono PCM) plus a small margin.
        mark_deadline = time.monotonic() + len(pcm) / (sample_rate * 2) + 4.0
        await ws.send_json({"event": "mark", "stream_sid": stream_sid, "mark": {"name": "reply-end"}})

    async def turn(text: str) -> None:
        nonlocal last_booking, hang_up_after_reply
        out = await tel.ingest_utterance(provider_call_id=provider_call_id, text=text)
        reply = out["turn"]
        booking = reply.get("booking")
        if booking:
            last_booking = (booking["state"], booking.get("wait_minutes_low"), booking.get("wait_minutes_high"))
        hang_up_after_reply = bool(reply.get("end_call"))
        await say(reply["reply"], reply.get("language", "hi"))

    async def check_booking() -> None:
        nonlocal last_booking
        if not voice_session_id or awaiting_mark:
            return
        from .voice import get_session

        session = get_session(voice_session_id)
        if not session or not session.get("booking_id"):
            return
        with get_conn() as conn:
            booking = svc.get_booking(conn, UUID(session["booking_id"]))
        signature = (booking["state"], booking.get("wait_minutes_low"), booking.get("wait_minutes_high"))
        if last_booking is None:
            last_booking = signature
            return
        if signature == last_booking:
            return
        last_state = last_booking[0]
        last_booking = signature
        hindi = session["language"] == "hi"
        if booking["state"] in ("pending", "confirmed") and booking["state"] == (last_state or booking["state"]):
            low, high = signature[1:]
            if booking["state"] == "pending":
                line = (
                    f"Queue mein badlav hua. Anumanit intezaar {low} se {high} minute hai. Booking abhi pending hai."
                    if hindi else
                    f"The queue changed. Estimated wait is {low} to {high} minutes. Your booking is still pending."
                )
            else:
                line = (
                    f"Queue update: ab lagbhag {low} se {high} minute ka wait hai."
                    if hindi else f"Queue update: the wait is now about {low} to {high} minutes."
                )
        else:
            spoken = booking["spoken"]
            line = spoken["line_hi" if hindi else "line_en"]
        call = tel.get_call(call_id) if call_id else None
        if call:
            tel.announce(call, line)
            await bus.publish("call_turn", {
                "call_id": call.id, "pipe": call.pipe, "phone": call.phone,
                "caller": None, "reply": line, "step": session["step"], "booking_id": session["booking_id"],
            })
        await say(line, session["language"])

    try:
        while True:
            try:
                message = await asyncio.wait_for(ws.receive_json(), timeout=1.5)
            except asyncio.TimeoutError:
                if awaiting_mark and time.monotonic() > mark_deadline:
                    awaiting_mark = False
                    if hang_up_after_reply:
                        await ws.close(code=1000)
                        break
                await check_booking()
                continue
            if awaiting_mark and time.monotonic() > mark_deadline:
                awaiting_mark = False
                speech.clear()
                speech_started = False
                silence_ms = 0
            event = message.get("event")
            if event == "start":
                start = message.get("start") or {}
                stream_sid = str(start.get("stream_sid") or message.get("stream_sid") or "")
                provider_call_id = str(start.get("call_sid") or "")
                phone = str(start.get("from") or "")
                rate = int((start.get("media_format") or {}).get("sample_rate") or 8000)
                if not stream_sid or not provider_call_id or not phone or rate not in (8000, 16000, 24000):
                    await ws.close(code=1008, reason="invalid start payload")
                    return
                sample_rate = rate
                # Our own token callback (placed after clinic Accept): say the token, then hang up.
                from . import callbacks

                callback = callbacks.take(phone, start.get("to"), start.get("from"))
                if callback:
                    await bus.publish("callback_answered", {"booking_id": callback["booking_id"], "phone": phone})
                    hang_up_after_reply = True
                    await say(callback["message"], callback["language"])
                    continue
                started = await tel.inbound_pstn("exotel", phone, provider_call_id)
                if not started.get("ok"):
                    await ws.close(code=1011, reason="Exotel pipe unavailable")
                    return
                call_id = started["call"]["id"]
                voice_session_id = started["voice"]["session_id"]
                await say(started["speak"], "hi")
            elif event == "mark":
                awaiting_mark = False
                if hang_up_after_reply:
                    # Closing the Voicebot stream ends this leg; Exotel then finishes the flow.
                    await ws.close(code=1000)
                    break
                speech.clear()
                speech_started = False
                silence_ms = 0
            elif event == "dtmf" and provider_call_id and not awaiting_mark:
                from .voice import get_session

                digit = str((message.get("dtmf") or {}).get("digit") or "")
                session = get_session(voice_session_id)
                if digit and session:
                    await turn(digit_for_step(digit, session["step"]))
            elif event == "media" and provider_call_id and not awaiting_mark:
                try:
                    pcm = base64.b64decode((message.get("media") or {}).get("payload") or "", validate=True)
                except (ValueError, binascii.Error):
                    continue
                if len(pcm) < 2 or len(pcm) % 2:
                    continue
                duration_ms = len(pcm) * 1000 // (sample_rate * 2)
                is_voice = audioop.rms(pcm, 2) > 350
                if is_voice:
                    speech_started = True
                    silence_ms = 0
                elif speech_started:
                    silence_ms += duration_ms
                if speech_started:
                    speech.extend(pcm)
                if speech_started and (silence_ms >= 650 or len(speech) >= sample_rate * 2 * 12):
                    audio = pcm_to_wav(bytes(speech), sample_rate)
                    speech.clear()
                    speech_started = False
                    silence_ms = 0
                    from .voice import get_session

                    live = get_session(voice_session_id)
                    hindi = not live or live.get("language") == "hi"
                    result = await sarvam.transcribe(
                        audio, filename="call.wav", language_code="hi-IN" if hindi else "en-IN",
                        mode="translit" if hindi else "transcribe",
                    )
                    await turn((result.get("transcript") or "noise") if result.get("ok") else "noise")
            elif event == "stop":
                break
            if provider_call_id and time.monotonic() - last_check_at >= 1.5:
                last_check_at = time.monotonic()
                await check_booking()
    except (WebSocketDisconnect, RuntimeError, KeyError, ValueError):
        pass
    finally:
        if call_id:
            await bus.publish("call_ended", tel.hangup(call_id))
