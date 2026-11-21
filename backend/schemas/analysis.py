# Schemas: Pydantic response models for damage analysis.
from typing import Literal

from pydantic import BaseModel

DamageType = Literal["dent", "scratch", "crack", "glass_shatter", "lamp_broken", "tire_flat"]

PartName = Literal[
    "rear_bumper", "rear_door", "rear_windshield", "taillight",
    "front_bumper", "front_door", "windshield", "headlight",
    "hood", "mirror", "tailgate", "trunk", "wheel", "unknown",
]


class Damage(BaseModel):
    type: DamageType
    part: PartName
    confidence: float          # 0.0 - 1.0
    area_percent: float        # share of the image covered by the damage, 0 - 100
    needs_inspection: bool     # True when confidence is low (a human should check)


class AnalysisResponse(BaseModel):
    id: str
    status: str                # "completed"
    image_url: str             # where to download the annotated image
    processing_ms: int
    warnings: list[str]
    damages: list[Damage]
