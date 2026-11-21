"""Source-specific annotation readers, polygon validation and taxonomy crosswalks.

AI Plus Group 17 - Data Engineering.

Design rules enforced here:
* Original class names and category IDs are always preserved next to any mapping.
* A bounding box is never promoted to an instance mask.
* Multipart polygons, holes and crowd/RLE annotations are reported explicitly,
  never silently merged or dropped.
"""
from __future__ import annotations

import json
import re
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import PurePosixPath

import numpy as np

from data_pipeline import DAMAGE_CLASSES, PARTS_CLASSES

try:
    from shapely.geometry import Polygon
    from shapely.validation import explain_validity
except ImportError:  # pragma: no cover - shapely is a pinned dependency
    Polygon = None


# --------------------------------------------------------------------------- data model
@dataclass
class Instance:
    instance_id: str
    source_class: str
    source_category_id: str
    kind: str                      # polygon | multipolygon | bbox | rle | image_label
    polygons_px: list = field(default_factory=list)   # list of (N,2) pixel arrays
    bbox_px: tuple | None = None   # x, y, w, h
    iscrowd: bool = False
    issues: list = field(default_factory=list)


@dataclass
class ImageRecord:
    source_id: str
    image_ref: str                 # path/member of the original image
    source_image_id: str
    width: int | None
    height: int | None
    source_split: str
    annotation_format: str
    instances: list = field(default_factory=list)
    issues: list = field(default_factory=list)


def norm_name(s: str) -> str:
    return re.sub(r"[^a-z0-9]+", "_", str(s).lower()).strip("_")


# --------------------------------------------------------------------------- polygon validation
def validate_polygon(points, width: int | None = None, height: int | None = None,
                     normalized: bool = False, min_area: float = 1e-10, tolerance: float = 1e-6) -> list[str]:
    """Return a list of issue codes; empty list means the polygon is valid."""
    issues = []
    a = np.asarray(points, dtype=float)
    if a.ndim == 1:
        if a.size % 2:
            return ["odd_coordinate_count"]
        a = a.reshape(-1, 2)
    if a.ndim != 2 or a.shape[1] != 2:
        return ["bad_shape"]
    if not np.isfinite(a).all():
        return ["non_finite_coordinate"]
    distinct = np.unique(np.round(a, 9), axis=0)
    if len(distinct) < 3:
        return ["fewer_than_three_distinct_vertices"]
    if normalized:
        if a.min() < -tolerance or a.max() > 1 + tolerance:
            issues.append("normalized_out_of_range")
    elif width and height:
        if a[:, 0].min() < -1 or a[:, 1].min() < -1 or a[:, 0].max() > width + 1 or a[:, 1].max() > height + 1:
            issues.append("outside_image_bounds")
    if Polygon is not None:
        g = Polygon(a)
        if not g.is_valid:
            reason = explain_validity(g).lower()
            issues.append("self_intersection" if "self-intersection" in reason else "invalid_topology")
        elif g.area <= min_area:
            issues.append("zero_or_negative_area")
    else:
        x, y = a[:, 0], a[:, 1]
        area = 0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1)))
        if area <= min_area:
            issues.append("zero_or_negative_area")
    return issues


def polygon_area(points) -> float:
    a = np.asarray(points, dtype=float).reshape(-1, 2)
    x, y = a[:, 0], a[:, 1]
    return float(0.5 * abs(np.dot(x, np.roll(y, -1)) - np.dot(y, np.roll(x, -1))))


# --------------------------------------------------------------------------- COCO
def read_coco(raw: bytes | str, source_id: str, split: str = "unknown") -> tuple[list[ImageRecord], list[dict]]:
    """Parse COCO instance JSON. Returns image records and a category table."""
    data = json.loads(raw)
    cats = {c["id"]: c["name"] for c in data.get("categories", [])}
    category_rows = [{"source_id": source_id, "source_category_id": k, "source_class": v,
                      "supercategory": next((c.get("supercategory", "") for c in data["categories"] if c["id"] == k), "")}
                     for k, v in cats.items()]
    images = {}
    seen_ids = set()
    for im in data.get("images", []):
        rec = ImageRecord(source_id, im.get("file_name", ""), str(im["id"]), im.get("width"), im.get("height"),
                          split, "coco_polygon")
        if im["id"] in seen_ids:
            rec.issues.append("duplicate_image_id")
        seen_ids.add(im["id"])
        images[im["id"]] = rec
    ann_ids = set()
    for ann in data.get("annotations", []):
        img = images.get(ann.get("image_id"))
        if img is None:
            continue  # orphan annotation; reported by coco_orphans()
        cid = ann.get("category_id")
        inst = Instance(str(ann.get("id")), cats.get(cid, f"unknown_category_{cid}"), str(cid), "polygon",
                        iscrowd=bool(ann.get("iscrowd", 0)))
        if ann.get("id") in ann_ids:
            inst.issues.append("duplicate_annotation_id")
        ann_ids.add(ann.get("id"))
        if cid not in cats:
            inst.issues.append("unknown_category_id")
        seg = ann.get("segmentation")
        if isinstance(seg, dict):
            inst.kind = "rle"
            inst.issues.append("rle_mask_requires_decoder")
        elif isinstance(seg, list) and seg:
            parts = [np.asarray(p, dtype=float).reshape(-1, 2) for p in seg if len(p) >= 6 and len(p) % 2 == 0]
            if len(parts) != len(seg):
                inst.issues.append("malformed_polygon_part")
            inst.polygons_px = parts
            inst.kind = "multipolygon" if len(parts) > 1 else "polygon"
            for p in parts:
                inst.issues += validate_polygon(p, img.width, img.height)
        else:
            inst.kind = "bbox"
            inst.issues.append("no_segmentation_bbox_only")
        if ann.get("bbox"):
            inst.bbox_px = tuple(float(v) for v in ann["bbox"])
        if inst.iscrowd:
            inst.issues.append("crowd_annotation")
        img.instances.append(inst)
    return list(images.values()), category_rows


def coco_orphans(raw: bytes | str) -> dict:
    data = json.loads(raw)
    img_ids = {i["id"] for i in data.get("images", [])}
    ann_img = {a["image_id"] for a in data.get("annotations", [])}
    return {"annotations_without_image": len(ann_img - img_ids),
            "images_without_annotations": len(img_ids - ann_img)}


# --------------------------------------------------------------------------- YOLO
def read_yolo_names(raw: bytes | str) -> dict[int, str]:
    import yaml
    names = yaml.safe_load(raw)["names"]
    d = {int(k): str(v) for k, v in names.items()} if isinstance(names, dict) else dict(enumerate(map(str, names)))
    if set(d) != set(range(len(d))):
        raise ValueError("Non-contiguous class IDs in data.yaml")
    if len(set(d.values())) != len(d):
        raise ValueError("Duplicate class names in data.yaml")
    return d


def read_yolo_label(raw: bytes | str, names: dict[int, str], width: int, height: int,
                    image_ref: str = "", source_id: str = "", split: str = "unknown") -> ImageRecord:
    """Parse one YOLO label file. 5-token rows are boxes (kept as bbox); longer rows are polygons."""
    text = raw.decode("utf-8") if isinstance(raw, bytes) else raw
    rec = ImageRecord(source_id, image_ref, PurePosixPath(image_ref).stem, width, height, split, "yolo")
    seen = set()
    for n, line in enumerate(text.splitlines()):
        tok = line.split()
        if not tok:
            continue
        try:
            cid = int(tok[0])
            vals = [float(t) for t in tok[1:]]
        except ValueError:
            rec.issues.append(f"unparseable_row_{n}")
            continue
        inst = Instance(f"{rec.source_image_id}_{n}", names.get(cid, f"unknown_class_{cid}"), str(cid), "polygon")
        if cid not in names:
            inst.issues.append("class_id_out_of_range")
        if len(vals) == 4:
            inst.kind = "bbox"
            cx, cy, w, h = vals
            inst.bbox_px = ((cx - w / 2) * width, (cy - h / 2) * height, w * width, h * height)
            inst.issues.append("bbox_row_not_mask")
        else:
            inst.issues += validate_polygon(vals, normalized=True)
            if not inst.issues:
                inst.polygons_px = [np.asarray(vals).reshape(-1, 2) * [width, height]]
        key = (cid, tuple(np.round(vals, 6)))
        if key in seen:
            inst.issues.append("duplicate_instance_row")
        seen.add(key)
        rec.instances.append(inst)
    if not rec.instances:
        rec.issues.append("empty_label_file")
    return rec


# --------------------------------------------------------------------------- VIA (VehiDE)
VEHIDE_NATIVE = {
    "mop_lom": "dent", "tray_son": "paint_damage", "rach": "torn_component", "be_den": "broken_light",
    "mat_bo_phan": "missing_part", "thung": "puncture", "vo_kinh": "broken_glass",
}
# Narrow baseline-compatible view. Unlisted native classes stay unmapped by design.
VEHIDE_COMPATIBLE = {"mop_lom": "dent", "tray_son": "scratch", "be_den": "lamp_broken", "vo_kinh": "glass_shatter"}


def read_via(raw: bytes | str, source_id: str = "vehide", class_keys=("class", "name", "label"),
             split: str = "unknown") -> list[ImageRecord]:
    """Parse VIA-style polygon JSON (dict keyed by image, or VIA project with _via_img_metadata)."""
    data = json.loads(raw)
    if isinstance(data, dict) and "_via_img_metadata" in data:
        data = data["_via_img_metadata"]
    entries = data.values() if isinstance(data, dict) else data
    out = []
    for e in entries:
        fname = e.get("filename") or e.get("name") or ""
        rec = ImageRecord(source_id, fname, PurePosixPath(fname).stem, e.get("width"), e.get("height"), split, "via_polygon")
        regions = e.get("regions", [])
        if isinstance(regions, dict):
            regions = list(regions.values())
        for i, r in enumerate(regions):
            sa = r.get("shape_attributes", {})
            ra = r.get("region_attributes", {}) or {}
            label = next((str(ra[k]) for k in class_keys if k in ra and ra[k] != ""), "unlabelled")
            inst = Instance(f"{rec.source_image_id}_{i}", label, label, sa.get("name", "polygon"))
            if sa.get("name") in ("polygon", "polyline") and "all_points_x" in sa:
                pts = np.column_stack([sa["all_points_x"], sa["all_points_y"]]).astype(float)
                inst.kind = "polygon"
                inst.polygons_px = [pts]
                inst.issues += validate_polygon(pts, rec.width, rec.height)
                if sa.get("name") == "polyline":
                    inst.issues.append("polyline_not_closed_region")
            elif sa.get("name") == "rect":
                inst.kind = "bbox"
                inst.bbox_px = (sa["x"], sa["y"], sa["width"], sa["height"])
                inst.issues.append("bbox_row_not_mask")
            else:
                inst.issues.append(f"unsupported_shape_{sa.get('name')}")
            rec.instances.append(inst)
        if not regions:
            rec.issues.append("no_regions")
        out.append(rec)
    return out


# --------------------------------------------------------------------------- classification folders
def read_classification_members(members: list[str], source_id: str = "severity") -> list[ImageRecord]:
    """Image-level labels from ``<split>/<class>/<file>`` or ``<class>/<file>`` layouts."""
    from data_pipeline import IMAGE_EXTENSIONS, split_from_path
    out = []
    for m in members:
        p = PurePosixPath(m)
        if p.suffix.lower() not in IMAGE_EXTENSIONS or len(p.parts) < 2:
            continue
        rec = ImageRecord(source_id, m, p.stem, None, None, split_from_path(m), "classification_folder")
        rec.instances.append(Instance(p.stem, p.parent.name, p.parent.name, "image_label"))
        out.append(rec)
    return out


# --------------------------------------------------------------------------- crosswalk
DAMAGE_ALIASES = {k: k for k in DAMAGE_CLASSES}
DAMAGE_ALIASES.update({"cracked": "crack", "scratched": "scratch", "dented": "dent", "flat_tire": "tire_flat",
                       "broken_lamp": "lamp_broken", "shattered_glass": "glass_shatter",
                       "glass shatter": "glass_shatter", "lamp broken": "lamp_broken", "tire flat": "tire_flat"})
PART_ALIASES = {p: p for p in PARTS_CLASSES}
PART_ALIASES.update({
    "back_bumper": "rear_bumper", "back_door": "rear_door", "back_glass": "rear_windshield",
    "back_windshield": "rear_windshield", "back_light": "taillight", "tail_light": "taillight",
    "front_glass": "windshield", "front_light": "headlight", "front_wheel": "wheel", "back_wheel": "wheel",
})
SIDE_COLLAPSING = {}
for side in ("left", "right"):
    SIDE_COLLAPSING.update({
        f"back_{side}_door": "rear_door", f"front_{side}_door": "front_door",
        f"back_{side}_light": "taillight", f"front_{side}_light": "headlight", f"{side}_mirror": "mirror",
    })


def crosswalk_row(source_id: str, source_class: str, source_category_id: str, task: str) -> dict:
    """Map a source class to the canonical taxonomy, recording why and with what caveat."""
    n = norm_name(source_class)
    row = {"source_id": source_id, "task": task, "source_class": source_class,
           "source_category_id": source_category_id, "normalized_name": n,
           "canonical_class": "", "mapping_type": "unmapped", "side_collapsed": False, "requires_review": False,
           "note": ""}
    if task == "damage":
        if source_id == "vehide":
            row["native_class"] = VEHIDE_NATIVE.get(n, "")
            if n in VEHIDE_COMPATIBLE:
                row.update(canonical_class=VEHIDE_COMPATIBLE[n], mapping_type="compatible_view", requires_review=True,
                           note="VehiDE native semantics broader than canonical class; view only")
            return row
        key = n if n in DAMAGE_ALIASES else source_class.lower()
        if key in DAMAGE_ALIASES:
            row.update(canonical_class=DAMAGE_ALIASES[key],
                       mapping_type="identity" if DAMAGE_ALIASES[key] == n else "alias")
    elif task == "parts":
        if n in PART_ALIASES:
            row.update(canonical_class=PART_ALIASES[n], mapping_type="identity" if PART_ALIASES[n] == n else "alias")
        elif n in SIDE_COLLAPSING:
            row.update(canonical_class=SIDE_COLLAPSING[n], mapping_type="side_collapsed", side_collapsed=True,
                       note="Vehicle side removed to match 13-class baseline; original kept")
        if row["canonical_class"] in ("tailgate", "trunk"):
            row["requires_review"] = True
            row["note"] = (row["note"] + "; " if row["note"] else "") + "sedan trunk vs tailgate needs visual adjudication"
    return row


def to_yolo_rows(instances: list[Instance], class_to_id: dict[str, int], width: int, height: int,
                 mapping: dict[str, str]) -> tuple[list[str], list[dict]]:
    """Convert validated polygon instances to YOLO polygon rows. Boxes and invalid
    geometry are returned as exclusions, never converted."""
    rows, excluded = [], []
    for inst in instances:
        canon = mapping.get(inst.source_class, "")
        reason = ""
        if inst.kind not in ("polygon", "multipolygon"):
            reason = f"not_a_mask:{inst.kind}"
        elif inst.issues:
            reason = "invalid_geometry:" + "|".join(sorted(set(inst.issues)))
        elif canon not in class_to_id:
            reason = f"unmapped_class:{inst.source_class}"
        elif inst.kind == "multipolygon":
            reason = "multipart_instance_needs_review"
        if reason:
            excluded.append({"instance_id": inst.instance_id, "source_class": inst.source_class, "reason": reason})
            continue
        pts = inst.polygons_px[0] / np.array([width, height], dtype=float)
        pts = np.clip(pts, 0.0, 1.0)
        rows.append(f"{class_to_id[canon]} " + " ".join(f"{v:.6f}" for v in pts.reshape(-1)))
    return rows, excluded


def rasterize(polygons_px: list, width: int, height: int) -> np.ndarray:
    """Binary mask from pixel polygons (even-odd fill is not used; parts are unioned)."""
    from PIL import Image, ImageDraw
    m = Image.new("L", (width, height), 0)
    d = ImageDraw.Draw(m)
    for p in polygons_px:
        d.polygon([tuple(map(float, xy)) for xy in np.asarray(p).reshape(-1, 2)], fill=1)
    return np.asarray(m, dtype=bool)


def summarize_records(records: list[ImageRecord]) -> dict:
    by_class = defaultdict(int)
    photos_by_class = defaultdict(set)
    issues = defaultdict(int)
    for r in records:
        for i in r.instances:
            by_class[i.source_class] += 1
            photos_by_class[i.source_class].add(r.image_ref)
            for code in i.issues:
                issues[code] += 1
        for code in r.issues:
            issues[code] += 1
    return {"images": len(records), "instances": sum(by_class.values()),
            "instances_by_class": dict(by_class),
            "photos_by_class": {k: len(v) for k, v in photos_by_class.items()},
            "issue_counts": dict(issues)}
