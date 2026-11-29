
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
# 5. MAIN BACKEND ANALYSIS
# ==========================================

def analyze_image(
    image: Image.Image
) -> tuple[list[dict], list[str], Image.Image]:

    detections = run_inference(image)

    damages = apply_confidence_rule(detections)

    warnings = []

    if not damages:
        warnings.append(NO_DAMAGE_WARNING)

    if any(d["needs_inspection"] for d in damages):

        warnings.append(
            "Some detections require manual inspection."
        )

    annotated = draw_annotations(image, damages)

    return damages, warnings, annotated
