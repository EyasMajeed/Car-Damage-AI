
# Schemas: Pydantic response models for damage analysis.

from typing import Literal
from pydantic import BaseModel


# ==========================================
# 1. DAMAGE CLASSES
# ==========================================

DamageType = Literal[
    "dent",
    "scratch",
    "crack",
    "glass_shatter",
    "lamp_broken",
    "tire_flat",
]


# ==========================================
# 2. CAR PART CLASSES
# ==========================================

PartName = Literal[
    "rear_bumper",
    "rear_door",
    "rear_wheel",
    "rear_window",
    "rear_windshield",
    "fender",
    "front_bumper",
    "front_door",
    "front_wheel",
    "front_window",
    "grille",
    "headlight",
    "hood",
    "license_plate",
    "mirror",
    "quarter_panel",
    "rocker_panel",
    "roof",
    "taillight",
    "trunk",
    "windshield",

    # Backward compatibility
    "wheel",
    "tailgate",
    "unknown",
]


# ==========================================
# 3. DAMAGE RESPONSE
# ==========================================
class Damage(BaseModel):

    type: DamageType
    part: PartName

    # Unique damage and car part identifiers
    damage_id: int | None = None
    part_id: int | None = None

    # Damage model confidence
    confidence: float

    # Percentage of the entire image
    area_percent: float

    # Human inspection flag
    needs_inspection: bool

    # Car parts model confidence
    part_confidence: float | None = None

    # Percentage of the visible part affected
    affected_part_percent: float | None = None

    # Percentage of damage inside the matched part
    damage_overlap_percent: float | None = None

    # Total unique damaged area on the matched part
    unique_affected_percent: float | None = None

# ==========================================
# 4. REPAIR COST (one per damaged part)
# ==========================================

class CostSource(BaseModel):

    source: str
    url: str = ""
    car: str | None = None


class PartCost(BaseModel):

    part_id: int
    part: PartName
    damage_type: DamageType
    damaged_percent: float
    damage_ids: list[int]
    needs_inspection: bool

    severity: Literal["minor", "moderate", "severe"]
    action: str

    # None when no price was found
    min_sar: float | None = None
    max_sar: float | None = None

    sources: list[CostSource] = []
    note: str = ""


# ==========================================
# 5. API RESPONSE
# ==========================================

class AnalysisResponse(BaseModel):

    id: str
    status: str
    image_url: str
    processing_ms: int
    warnings: list[str]
    damages: list[Damage]

    costs: list[PartCost] = []
    total_min_sar: float | None = None
    total_max_sar: float | None = None
