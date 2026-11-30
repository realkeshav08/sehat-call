from __future__ import annotations

from fastapi import APIRouter, File, Form, HTTPException, UploadFile
from pydantic import BaseModel, Field

from . import sarvam
from . import voice as voice_svc

router = APIRouter(prefix="/voice", tags=["voice"])


class StartBody(BaseModel):
    phone: str = Field(min_length=8, max_length=20)
    language: str = "hi"


class TurnBody(BaseModel):
    session_id: str
    text: str = Field(min_length=0, max_length=2000)


class TtsBody(BaseModel):
    text: str
    language: str = "hi"


@router.post("/session")
async def start_session(body: StartBody):
    return voice_svc.start_session(body.phone, "hi" if body.language.startswith("hi") else "en")


@router.post("/turn")
async def turn(body: TurnBody):
    try:
        return await voice_svc.handle_turn(body.session_id, body.text)
    except KeyError as e:
        raise HTTPException(404, str(e)) from e
    except PermissionError as e:
        raise HTTPException(403, str(e)) from e
    except ValueError as e:
        raise HTTPException(400, str(e)) from e


@router.get("/session/{session_id}")
def session_state(session_id: str):
    sess = voice_svc.get_session(session_id)
    if not sess:
        raise HTTPException(404, "session not found")
    return {
        "session_id": sess["id"],
        "phone": sess["phone"],
        "language": sess["language"],
        "step": sess["step"],
        "booking_id": sess.get("booking_id"),
        "options": sess.get("options") or [],
        "text_fallback": sess.get("text_fallback"),
        "stopped": sess.get("stopped"),
        "consent": sess.get("consent"),
        "consent_feedback": sess.get("consent_feedback"),
    }


@router.post("/asr")
async def asr(
    file: UploadFile = File(...),
    language: str = Form("hi"),
):
    raw = await file.read()
    lang = "hi-IN" if language.startswith("hi") else "en-IN"
    result = await sarvam.transcribe(raw, filename=file.filename or "audio.webm", language_code=lang,
        # Hindi callers are shown and understood as romanized Hinglish ("Mujhe khansi hai").
        mode="translit" if lang == "hi-IN" else "transcribe")
    return result


@router.post("/tts")
async def tts(body: TtsBody):
    return await sarvam.synthesize(body.text, language=body.language)


@router.get("/providers")
def providers():
    from .config import settings

    return {
        "sarvam": bool(settings.sarvam_api_key.strip()),
        "gemini": bool(settings.gemini_api_key.strip()),
        "fallback": {
            "asr": "browser SpeechRecognition or text",
            "tts": "browser speechSynthesis",
            "llm": "deterministic Ramesh-path tools",
        },
    }
