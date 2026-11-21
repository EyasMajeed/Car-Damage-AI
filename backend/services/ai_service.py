# AI service: bridges the backend to the AI inference module and returns its results.
import hashlib
import os
import random

from dotenv import load_dotenv
from PIL import Image, ImageDraw

load_dotenv()

# Confidence rule (values come from .env)
DROP_BELOW = float(os.getenv("CONFIDENCE_DROP_BELOW", "0.25"))        # discard under this
INSPECT_BELOW = float(os.getenv("CONFIDENCE_INSPECT_BELOW", "0.40"))  # flag for inspection under this

NO_DAMAGE_WARNING = (
    "No damage could be detected with enough confidence. "
    "Please upload a clearer, well-lit photo of the vehicle."
)


# ---------------------------------------------------------------------------
# The ONE function the AI team replaces.
#
# Expected signature (to be implemented in AI/ai_inference.py):
#
#   def run_inference(image: PIL.Image.Image) -> list[dict]:
#       """Return one dict per detection:
#       {
#           "type": "dent",               # dent|scratch|crack|glass_shatter|lamp_broken|tire_flat
#           "part": "rear_bumper",        # a part name from schemas/analysis.py, or "unknown"
#           "confidence": 0.87,           # float 0-1
#           "area_percent": 4.2,          # float 0-100, share of the image area
#           "box": [x1, y1, x2, y2],      # pixel coordinates, used to draw the annotated image
#       }
#       """
#
# To switch: delete the sample code below and call AI/ai_inference.py instead.
# ---------------------------------------------------------------------------
def run_inference(image: Image.Image) -> list[dict]:
    """Sample results for now: realistic fake detections, stable for the same image."""
    seed = int(hashlib.sha256(image.tobytes()[:4096]).hexdigest(), 16)
    rng = random.Random(seed)
    width, height = image.size

    samples = [
        ("dent", "rear_bumper"), ("scratch", "front_door"), ("crack", "windshield"),
        ("lamp_broken", "headlight"), ("glass_shatter", "rear_windshield"),
        ("tire_flat", "wheel"), ("scratch", "hood"), ("dent", "unknown"),
    ]
    detections = []
    for damage_type, part in rng.sample(samples, k=rng.randint(2, 4)):
        box_w = rng.uniform(0.10, 0.30) * width
        box_h = rng.uniform(0.08, 0.25) * height
        x1 = rng.uniform(0, width - box_w)
        y1 = rng.uniform(0, height - box_h)
        detections.append({
            "type": damage_type,
            "part": part,
            "confidence": round(rng.uniform(0.15, 0.95), 2),
            "area_percent": round(box_w * box_h / (width * height) * 100, 1),
            "box": [x1, y1, x1 + box_w, y1 + box_h],
        })
    return detections


def apply_confidence_rule(detections: list[dict]) -> list[dict]:
    """Drop weak detections and flag borderline ones for inspection."""
    kept = []
    for d in detections:
        if d["confidence"] < DROP_BELOW:
            continue
        kept.append({**d, "needs_inspection": d["confidence"] < INSPECT_BELOW})
    return kept


def draw_annotations(image: Image.Image, detections: list[dict]) -> Image.Image:
    """Return a copy of the image with a labelled box around each damage."""
    annotated = image.copy()
    draw = ImageDraw.Draw(annotated)
    line = max(2, image.width // 300)
    for d in detections:
        color = "orange" if d["needs_inspection"] else "red"
        draw.rectangle(d["box"], outline=color, width=line)
        draw.text((d["box"][0] + 4, d["box"][1] + 4),
                  f'{d["type"]} {d["confidence"]:.0%}', fill=color)
    return annotated


def analyze_image(image: Image.Image) -> tuple[list[dict], list[str], Image.Image]:
    """Run the AI, apply the confidence rule, and draw the annotated image.

    Returns (damages, warnings, annotated_image). This is what the routes call.
    """
    damages = apply_confidence_rule(run_inference(image))
    warnings = [] if damages else [NO_DAMAGE_WARNING]
    return damages, warnings, draw_annotations(image, damages)
