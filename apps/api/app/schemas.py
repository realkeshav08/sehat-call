from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, Field


BookingState = Literal[
    "pending", "confirmed", "expired", "cancelled", "disconnected", "completed"
]
Source = Literal["phone", "walkin"]


class ConsentRequest(BaseModel):
    phone: str = Field(min_length=8, max_length=20)
    language: Literal["hi", "en"] = "hi"
    consent_store: bool
    consent_feedback: bool = False


class MatchRequest(BaseModel):
    specialty: str
    budget_inr: int | None = None
    area: str | None = None


class CreatePendingRequest(BaseModel):
    phone: str
    clinic_id: UUID
    language: Literal["hi", "en"] = "hi"
    intake_crux: dict[str, Any] = Field(default_factory=dict)
    idempotency_key: str | None = None


class WalkInRequest(BaseModel):
    clinic_id: UUID | None = None
    session_id: UUID | None = None
    display_name: str = "Walk-in"
    intake_crux: dict[str, Any] = Field(default_factory=dict)


class FeedbackRequest(BaseModel):
    booking_id: UUID
    action: Literal["complete", "skip", "decline", "no_answer"]
    rating: int | None = None
    note: str | None = None


class SpokenConfirm(BaseModel):
    """Template-locked lines — never invent confirmed."""

    can_confirm: bool
    line_hi: str
    line_en: str
    state: BookingState
    token: int | None = None
    wait_low: int | None = None
    wait_high: int | None = None
    pay_note_hi: str = "Clinic pe payment kijiye. SEHAT CALL paise nahi leta."
    pay_note_en: str = "Please pay at the clinic. SEHAT CALL never collects money."


class BookingOut(BaseModel):
    id: UUID
    phone: str
    clinic_id: UUID | None
    session_id: UUID | None
    state: BookingState
    source: Source
    token: int | None
    wait_minutes_low: int | None
    wait_minutes_high: int | None
    intake_crux: dict[str, Any]
    soft_hold_until: datetime | None
    spoken: SpokenConfirm | None = None


class QueueRow(BaseModel):
    id: UUID
    session_id: UUID
    booking_id: UUID | None
    source: Source
    display_name: str
    phone: str | None
    token: int | None
    state: str
    position: int | None
    intake_crux: dict[str, Any]
    wait_band: str | None = None


class BoardOut(BaseModel):
    session_id: UUID
    clinic_name: str
    specialty: str
    mean_consult_minutes: int
    rows: list[QueueRow]
    active_pending: list[BookingOut]
