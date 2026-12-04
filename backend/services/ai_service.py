
# AI service: connects the backend to the real AI models.

import os
import sys
from pathlib import Path

from dotenv import load_dotenv
from PIL import Image, ImageDraw


# ==========================================
# 1. IMPORT AI INFERENCE
# ==========================================

PROJECT_ROOT = Path(__file__).resolve().parents[2]

if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))

from AI.ai_inference import run_inference
from cost.cost import estimate

load_dotenv()


# ==========================================
# 2. CONFIGURATION
# ==========================================

DROP_BELOW = float(
    os.getenv("CONFIDENCE_DROP_BELOW", "0.25")
)

INSPECT_BELOW = float(
    os.getenv("CONFIDENCE_INSPECT_BELOW", "0.40")
)

NO_DAMAGE_WARNING = (
    "No damage could be detected with enough confidence. "
    "Please upload a clearer, well-lit photo of the vehicle."
)

# RGB colors for each damage class.
DAMAGE_COLORS = {
    "dent": (239, 68, 68),
    "scratch": (245, 158, 11),
    "crack": (168, 85, 247),
    "glass_shatter": (59, 130, 246),
    "lamp_broken": (234, 179, 8),
    "tire_flat": (236, 72, 153),
}

# Mask transparency: 0 = invisible, 255 = opaque.
MASK_ALPHA = 90

PART_COLOR = (34, 197, 94)


# ==========================================
# 3. CONFIDENCE FILTERING
# ==========================================

def apply_confidence_rule(detections: list[dict]) -> list[dict]:

    kept = []

    for detection in detections:

        if detection["confidence"] < DROP_BELOW:
            continue

        needs_inspection = (
            detection["confidence"] < INSPECT_BELOW
            or detection["part"] == "unknown"
        )

        kept.append({
            **detection,
            "needs_inspection": needs_inspection
        })

    return kept


# ==========================================
# 4. SEGMENTATION VISUALIZATION
# ==========================================


def draw_annotations(
    image: Image.Image,
    detections: list[dict]
) -> Image.Image:

    annotated = image.convert("RGBA")
    line_width = max(2, image.width // 300)

    drawn_damages = set()
    drawn_parts = set()

    # --------------------------------------
    # A. Draw each damage mask only once
    # --------------------------------------

    for detection in detections:

        damage_id = detection["damage_id"]

        if damage_id in drawn_damages:
            continue

        drawn_damages.add(damage_id)

        polygon = detection.get("polygon", [])

        color = DAMAGE_COLORS.get(
            detection["type"],
            (239, 68, 68)
        )

        if len(polygon) >= 3:

            points = [tuple(p) for p in polygon]

            overlay = Image.new(
                "RGBA",
                annotated.size,
                (0, 0, 0, 0)
            )

            overlay_draw = ImageDraw.Draw(overlay)

            overlay_draw.polygon(
                points,
                fill=(*color, MASK_ALPHA)
            )

            annotated = Image.alpha_composite(
                annotated,
                overlay
            )

    # --------------------------------------
    # B. Draw each car part only once
    # --------------------------------------

    draw = ImageDraw.Draw(annotated)

    for detection in detections:

        part_id = detection["part_id"]

        if part_id is None or part_id in drawn_parts:
            continue

        drawn_parts.add(part_id)

        polygon = detection.get("part_polygon", [])

        if len(polygon) >= 3:

            points = [tuple(p) for p in polygon]

            draw.line(
                points + [points[0]],
                fill=(*PART_COLOR, 255),
                width=line_width
            )

    # --------------------------------------
    # C. Unique damage outlines and labels
    # --------------------------------------

    drawn_damages.clear()

    inspection_ids = {
        d["damage_id"]
        for d in detections
        if d["needs_inspection"]
    }

    for detection in detections:

        damage_id = detection["damage_id"]

        if damage_id in drawn_damages:
            continue

        drawn_damages.add(damage_id)

        color = DAMAGE_COLORS.get(
            detection["type"],
            (239, 68, 68)
        )

        polygon = detection.get("polygon", [])

        if len(polygon) >= 3:

            points = [tuple(p) for p in polygon]

            draw.line(
                points + [points[0]],
                fill=(*color, 255),
                width=line_width + 1
            )

        else:

            draw.rectangle(
                detection["box"],
                outline=(*color, 255),
                width=line_width
            )

        x1, y1, _, _ = detection["box"]

        damage_type = detection["type"].replace("_", " ")

        label = (
            f"D{damage_id}: {damage_type} "
            f'{detection["confidence"]:.0%}'
        )

        if damage_id in inspection_ids:
            label += " [Check]"

        draw.text(
            (max(0, x1), max(0, y1 - 15)),
            label,
            fill=(*color, 255),
            stroke_width=1,
            stroke_fill="white"
        )

    return annotated.convert("RGB")


# ==========================================
# 5. REPAIR COST ESTIMATE
# ==========================================

def estimate_costs(damages: list[dict]) -> list[dict]:
    """One estimate per damaged part, so a part is never charged twice.

    A damage that touches two parts appears once per part, and a part can
    have several damages. For each part we use the total damaged share of
    that part (unique_affected_percent) and keep the damage type that gives
    the highest estimate, because one repair covers the whole part.
    """

    by_part = {}

    for damage in damages:

        if damage["part"] == "unknown" or damage.get("part_id") is None:
            continue

        by_part.setdefault(damage["part_id"], []).append(damage)

    costs = []

    for part_id, group in by_part.items():

        part = group[0]["part"]

        percent = group[0].get("unique_affected_percent")

        if percent is None:
            percent = max(d.get("affected_part_percent") or 0 for d in group)

        best = None

        for damage_type in sorted({d["type"] for d in group}):

            result = estimate(part, damage_type, percent)
            rank = (result["max_sar"] is not None, result["max_sar"] or 0)

            if best is None or rank > best[0]:
                best = (rank, damage_type, result)

        _, damage_type, result = best

        costs.append({
            "part_id": part_id,
            "part": part,
            "damage_type": damage_type,
            "damaged_percent": round(percent, 2),
            "damage_ids": sorted({d["damage_id"] for d in group}),
            "needs_inspection": any(d["needs_inspection"] for d in group),
            **result,
        })

    costs.sort(key=lambda c: c["max_sar"] or 0, reverse=True)

    return costs


def cost_totals(costs: list[dict]) -> tuple[float | None, float | None]:
    """Sum of the priced parts. None when nothing could be priced."""

    priced = [c for c in costs if c["min_sar"] is not None]

    if not priced:
        return None, None

    return (
        round(sum(c["min_sar"] for c in priced), 2),
        round(sum(c["max_sar"] for c in priced), 2),
    )


# ==========================================
# 6. MAIN BACKEND ANALYSIS
# ==========================================

def analyze_image(
    image: Image.Image
) -> tuple[list[dict], list[str], Image.Image, list[dict]]:

    detections = run_inference(image)

    damages = apply_confidence_rule(detections)

    costs = estimate_costs(damages)

    warnings = []

    if not damages:
        warnings.append(NO_DAMAGE_WARNING)

    if any(d["needs_inspection"] for d in damages):

        warnings.append(
            "Some detections require manual inspection."
        )

    if any(c["min_sar"] is None for c in costs):

        warnings.append(
            "Some parts could not be priced and are not in the total."
        )

    annotated = draw_annotations(image, damages)

    return damages, warnings, annotated, costs
