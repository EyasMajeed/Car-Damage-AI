
from pathlib import Path
from collections import defaultdict
from functools import lru_cache
from threading import Lock

import cv2
import numpy as np
import torch
from PIL import Image
from ultralytics import YOLO


# ==========================================
# 1. CONFIGURATION
# ==========================================

BASE_DIR = Path(__file__).resolve().parent

DAMAGE_MODEL = BASE_DIR / "models" / "damage" / "best.pt"
PARTS_MODEL = BASE_DIR / "models" / "car_parts" / "best.pt"

DAMAGE_CONF = 0.25
PARTS_CONF = 0.50
IMAGE_SIZE = 640

DUPLICATE_IOU = 0.50
MIN_OVERLAP = 0.10

DEVICE = 0 if torch.cuda.is_available() else "cpu"

INFERENCE_LOCK = Lock()


# ==========================================
# 2. LOAD MODELS
# ==========================================

@lru_cache(maxsize=1)
def load_models():

    for path in [DAMAGE_MODEL, PARTS_MODEL]:
        if not path.exists():
            raise FileNotFoundError(
                f"Model not found: {path}"
            )

    damage_model = YOLO(str(DAMAGE_MODEL))
    parts_model = YOLO(str(PARTS_MODEL))

    if damage_model.task != "segment":
        raise ValueError("Invalid damage segmentation model.")

    if parts_model.task != "segment":
        raise ValueError("Invalid car parts segmentation model.")

    print("Both AI models loaded successfully.")
    print("Device:", DEVICE)

    return damage_model, parts_model


# ==========================================
# 3. EXTRACT SEGMENTATION MASKS
# ==========================================

def extract_predictions(result, class_names, height, width):

    predictions = []

    if result.masks is None or result.boxes is None:
        return predictions

    for index, polygon in enumerate(result.masks.xy):

        if len(polygon) < 3:
            continue

        mask = np.zeros(
            (height, width),
            dtype=np.uint8
        )

        points = np.round(polygon).astype(np.int32)

        cv2.fillPoly(mask, [points], 1)

        box = result.boxes[index]
        class_id = int(box.cls.item())

        predictions.append({
            "name": class_names[class_id],
            "confidence": float(box.conf.item()),
            "mask": mask.astype(bool),
            "box": box.xyxy[0].cpu().tolist(),
            "polygon": points.tolist()
        })

    return predictions


# ==========================================
# 4. MASK IoU
# ==========================================

def mask_iou(mask_a, mask_b):

    intersection = np.count_nonzero(mask_a & mask_b)
    union = np.count_nonzero(mask_a | mask_b)

    if union == 0:
        return 0.0

    return intersection / union


# ==========================================
# 5. REMOVE DUPLICATE DAMAGE DETECTIONS
# ==========================================

def remove_duplicates(predictions):

    sorted_predictions = sorted(
        predictions,
        key=lambda p: p["confidence"],
        reverse=True
    )

    kept = []

    for prediction in sorted_predictions:

        duplicate = False

        for existing in kept:

            if prediction["name"] != existing["name"]:
                continue

            iou = mask_iou(
                prediction["mask"],
                existing["mask"]
            )

            if iou >= DUPLICATE_IOU:
                duplicate = True
                break

        if not duplicate:
            kept.append(prediction)

    return kept



# ==========================================
# 6. MULTI-PART DAMAGE MATCHING
# ==========================================

def match_damages_to_parts(damages, parts):

    matches = []

    for damage in damages:

        damage_area = np.count_nonzero(damage["mask"])

        if damage_area == 0:
            continue

        candidates = []

        for part in parts:

            # Exclude license plates from repair matching.
            if part["name"] == "license-plate":
                continue

            part_area = np.count_nonzero(part["mask"])

            if part_area == 0:
                continue

            intersection = np.count_nonzero(
                damage["mask"] & part["mask"]
            )

            overlap = intersection / damage_area
            affected = intersection / part_area

            if overlap >= MIN_OVERLAP:

                candidates.append({
                    "part": part,
                    "overlap": overlap,
                    "affected": affected,
                    "intersection": intersection
                })

        # No matching car part.
        if not candidates:

            matches.append({
                "damage": damage,
                "part": None,
                "overlap": 0,
                "affected": None
            })

            continue

        # Sort matching parts by intersection size.
        candidates.sort(
            key=lambda item: item["intersection"],
            reverse=True
        )

        # Keep all qualifying parts, not just the best one.
        for candidate in candidates:

            matches.append({
                "damage": damage,
                "part": candidate["part"],
                "overlap": candidate["overlap"],
                "affected": candidate["affected"]
            })

    return matches


# ==========================================
# 7. UNIQUE DAMAGED AREA PER PART
# ==========================================

def calculate_unique_affected_area(matches, height, width):

    groups = defaultdict(list)

    for match in matches:

        if match["part"] is not None:
            groups[id(match["part"])].append(match)

    unique_areas = {}

    for part_id, group in groups.items():

        part = group[0]["part"]

        union_mask = np.zeros(
            (height, width),
            dtype=bool
        )

        for match in group:

            union_mask |= (
                match["damage"]["mask"] & part["mask"]
            )

        part_area = np.count_nonzero(part["mask"])
        damaged_area = np.count_nonzero(union_mask)

        unique_areas[part_id] = (
            damaged_area / part_area * 100
            if part_area > 0 else 0
        )

    return unique_areas


# ==========================================
# 8. NORMALIZE CLASS NAMES
# ==========================================

def normalize_damage_name(name):

    return name.lower().replace(" ", "_").replace("-", "_")


def normalize_part_name(name):

    mapping = {
        "back-bumper": "rear_bumper",
        "back-door": "rear_door",
        "back-wheel": "rear_wheel",
        "back-window": "rear_window",
        "back-windshield": "rear_windshield",
        "tail-light": "taillight"
    }

    return mapping.get(
        name,
        name.lower().replace("-", "_").replace(" ", "_")
    )


# ==========================================
# 9. MAIN INFERENCE FUNCTION
# ==========================================

def run_inference(image: Image.Image) -> list[dict]:

    image = image.convert("RGB")

    width, height = image.size

    image_bgr = cv2.cvtColor(
        np.array(image),
        cv2.COLOR_RGB2BGR
    )

    # Load models once and protect shared inference.
    with INFERENCE_LOCK:

        damage_model, parts_model = load_models()

        damage_result = damage_model.predict(
            source=image_bgr,
            conf=DAMAGE_CONF,
            imgsz=IMAGE_SIZE,
            device=DEVICE,
            verbose=False
        )[0]

        parts_result = parts_model.predict(
            source=image_bgr,
            conf=PARTS_CONF,
            imgsz=IMAGE_SIZE,
            device=DEVICE,
            verbose=False
        )[0]

        damages = extract_predictions(
            damage_result,
            damage_model.names,
            height,
            width
        )

        parts = extract_predictions(
            parts_result,
            parts_model.names,
            height,
            width
        )

          
    # Remove duplicate damage detections.
    damages = remove_duplicates(damages)

    # Assign a unique ID to each damage instance.
    for index, damage in enumerate(damages, start=1):
        damage["damage_id"] = index

    # Assign a unique ID to each detected car part.
    for index, part in enumerate(parts, start=1):
        part["part_id"] = index

    # Match damage masks with car part masks.
    matches = match_damages_to_parts(
        damages,
        parts
    )


    # Calculate unique affected area.
    unique_areas = calculate_unique_affected_area(
        matches,
        height,
        width
    )

    detections = []

    for match in matches:

        damage = match["damage"]
        part = match["part"]

        damage_area = np.count_nonzero(
            damage["mask"]
        )

        image_area_percent = (
            damage_area / (width * height) * 100
        )

        detection = {
            "damage_id": damage["damage_id"],

            "part_id": (
                part["part_id"]
                if part is not None else None
            ),

            "type": normalize_damage_name(damage["name"]),

            "part": (
                normalize_part_name(part["name"])
                if part is not None else "unknown"
            ),

            "confidence": round(damage["confidence"], 4),

            "part_confidence": (
                round(part["confidence"], 4)
                if part is not None else None
            ),

            "area_percent": round(image_area_percent, 2),

            "affected_part_percent": (
                round(match["affected"] * 100, 2)
                if part is not None else None
            ),

            "damage_overlap_percent": (
                round(match["overlap"] * 100, 2)
                if part is not None else None
            ),

            "unique_affected_percent": (
                round(unique_areas[id(part)], 2)
                if part is not None else None
            ),

            "box": damage["box"],

            "polygon": damage["polygon"],

            "part_polygon": (
                part["polygon"]
                if part is not None else []
            )
        }

        detections.append(detection)

    return detections
