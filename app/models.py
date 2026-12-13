"""JSON contracts between runtime agents. See docs/ARCHITECTURE.md."""

from __future__ import annotations

from typing import Literal

from pydantic import BaseModel, Field

CropKey = Literal["paddy", "wheat", "other", "unknown"]


class Slots(BaseModel):
    crop: str | None = None
    plant_part: str | None = None
    symptom: str | None = None
    since_when: str | None = None
    already_sprayed: str | None = None


class ReadbackResult(BaseModel):
    is_emergency: bool = Field(
        False, description="A person may be poisoned or hurt (e.g. drank pesticide)"
    )
    is_farming: bool
    crop_key: CropKey
    slots: Slots
    readback: str = Field(description="One or two sentences in the farmer's language and script")
    products: list[str] = Field(
        default_factory=list,
        description="Pesticides or chemicals the farmer named, in English spelling",
    )


class VisionResult(BaseModel):
    crop: str | None = None
    plant_part: str | None = None
    visible_signs: list[str] = []
    image_quality: Literal["good", "blurry", "not_a_plant"]


class Action(BaseModel):
    kind: Literal["cultural", "ipm", "monitor", "chemical"]
    text: str
    product: str | None = None
    source_id: str


class Diagnosis(BaseModel):
    diagnosis: str
    pest_or_disease: str | None = None
    confidence: float
    actions: list[Action]
    source_ids: list[str]
    needs_expert: bool = False


class DoseInfo(BaseModel):
    product: str
    tank_dose: str
    unit: Literal["ml", "g"]
    waiting_period_days: int
    source_id: str


class SafetyVerdict(BaseModel):
    status: Literal["pass", "suspected", "block"]
    reasons: list[str] = []
    actions: list[Action] = []
    doses: list[DoseInfo] = []


class Composed(BaseModel):
    voice_script: str = Field(description="About 60 seconds spoken, no dose numbers")
    card_problem: str
    card_action: str


class ASRResult(BaseModel):
    text: str
    language: str
    confidence: float
    provider: str = ""
