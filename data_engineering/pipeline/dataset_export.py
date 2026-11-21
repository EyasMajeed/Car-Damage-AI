"""Synchronized image/polygon transforms, train-only balancing, YOLO segmentation
export, archive re-validation and the damage-to-part association contract.

AI Plus Group 17 - Data Engineering.
"""
from __future__ import annotations

import io
import json
import math
import random
import zipfile
from collections import Counter, defaultdict
from pathlib import Path, PurePosixPath

import numpy as np

from annotation_utils import rasterize, validate_polygon
from data_pipeline import SPLITS, safe_member, sha256_bytes, sha256_file
from dataset_validation import decode_image


# --------------------------------------------------------------------------- transforms
def letterbox_matrix(width: int, height: int, size: int = 640) -> tuple[np.ndarray, tuple[int, int]]:
    """3x3 affine matrix mapping original pixels to a size x size letterboxed canvas."""
    s = min(size / width, size / height)
    nw, nh = round(width * s), round(height * s)
    dx, dy = (size - nw) / 2, (size - nh) / 2
    m = np.array([[s, 0, dx], [0, s, dy], [0, 0, 1]], dtype=float)
    return m, (nw, nh)


def hflip_matrix(width: int) -> np.ndarray:
    return np.array([[-1, 0, width], [0, 1, 0], [0, 0, 1]], dtype=float)


def apply_matrix(points_px: np.ndarray, m: np.ndarray) -> np.ndarray:
    p = np.asarray(points_px, dtype=float).reshape(-1, 2)
    h = np.hstack([p, np.ones((len(p), 1))])
    return (h @ m.T)[:, :2]


def letterbox_image(img, size: int = 640, fill=(114, 114, 114)):
    from PIL import Image
    m, (nw, nh) = letterbox_matrix(img.width, img.height, size)
    canvas = Image.new("RGB", (size, size), fill)
    canvas.paste(img.convert("RGB").resize((nw, nh), Image.BILINEAR), (int(m[0, 2]), int(m[1, 2])))
    return canvas, m


def clip_polygon(points_px: np.ndarray, width: int, height: int) -> tuple[list[np.ndarray], float]:
    """Clip to the canvas. Returns surviving parts and the retained area fraction
    (1.0 = untouched). Callers flag instances with fraction < 1 as truncated."""
    from shapely.geometry import Polygon, box
    g = Polygon(points_px)
    if not g.is_valid or g.area <= 0:
        return [], 0.0
    c = g.intersection(box(0, 0, width, height))
    frac = c.area / g.area
    geoms = [c] if c.geom_type == "Polygon" else [x for x in getattr(c, "geoms", []) if x.geom_type == "Polygon"]
    return [np.asarray(x.exterior.coords)[:-1] for x in geoms if x.area > 0], float(frac)


SIDE_SWAP = {"left": "right", "right": "left"}


def flip_class_name(name: str) -> str:
    """Swap explicit left/right tokens after a horizontal flip. The 13 baseline part
    classes carry no side, so they are returned unchanged."""
    toks = name.split("_")
    return "_".join(SIDE_SWAP.get(t, t) for t in toks)


# --------------------------------------------------------------------------- balancing
def capped_repeat_plan(train_rows: list[dict], class_names: list[str], max_extra: int = 1200,
                       repeat_cap: int = 3, seed: int = 42) -> list[dict]:
    """Deterministic class-aware repeats for TRAIN rows only.

    Each row: {id, split, classes: list[str]}. A photo's weight is driven by its rarest
    class. Repeats never exceed ``repeat_cap`` extra exposures per photo, and the
    returned plan keeps the original photo id so repeats are never counted as photos."""
    if any(r["split"] != "train" for r in train_rows):
        raise ValueError("Balancing input must contain training rows only")
    photo_freq = Counter(c for r in train_rows for c in set(r["classes"]))
    if not photo_freq:
        return []
    target = max(photo_freq.values())
    deficit = {c: max(0, target - photo_freq.get(c, 0)) for c in class_names if photo_freq.get(c, 0)}
    rng = random.Random(seed)
    order = sorted(train_rows, key=lambda r: r["id"])
    rng.shuffle(order)
    extra = Counter()
    budget = max_extra
    progress = True
    while budget > 0 and progress:
        progress = False
        for r in sorted(order, key=lambda r: min((photo_freq.get(c, 1e9) for c in set(r["classes"])), default=1e9)):
            if budget <= 0:
                break
            need = [c for c in set(r["classes"]) if deficit.get(c, 0) > 0]
            if not need or extra[r["id"]] >= repeat_cap:
                continue
            extra[r["id"]] += 1
            budget -= 1
            progress = True
            for c in set(r["classes"]):
                if c in deficit:
                    deficit[c] = max(0, deficit[c] - 1)
    return [{"source_photo_id": i, "extra_exposures": n, "repeat_index": k + 1,
             "exposure_id": f"{i}__rep{k + 1}"} for i, n in sorted(extra.items()) for k in range(n)]


def exposure_summary(train_rows: list[dict], plan: list[dict], class_names: list[str]) -> list[dict]:
    by_id = {r["id"]: r for r in train_rows}
    base_photos, base_inst, rep_exp = Counter(), Counter(), Counter()
    for r in train_rows:
        for c in set(r["classes"]):
            base_photos[c] += 1
        for c in r["classes"]:
            base_inst[c] += 1
    for p in plan:
        for c in set(by_id[p["source_photo_id"]]["classes"]):
            rep_exp[c] += 1
    rows = []
    for c in class_names:
        rows.append({"class": c, "unique_train_photos": base_photos[c], "train_instances": base_inst[c],
                     "repeat_exposures": rep_exp[c], "total_photo_exposures": base_photos[c] + rep_exp[c]})
    return rows


# --------------------------------------------------------------------------- YOLO export
def write_data_yaml(path: Path, class_names: list[str], dataset_root: str = ".") -> None:
    import yaml
    data = {"path": dataset_root, "train": "images/train", "val": "images/val", "test": "images/test",
            "nc": len(class_names), "names": {i: n for i, n in enumerate(class_names)}}
    path.write_text(yaml.safe_dump(data, sort_keys=False), encoding="utf-8")


def export_yolo_dataset(records: list[dict], out_dir: str | Path, class_names: list[str],
                        repeat_plan: list[dict] | None = None, read_image=None) -> dict:
    """Write images/labels per split plus data.yaml and a manifest.

    Each record: {id, split, image_name, image_bytes|image_ref, label_rows: list[str], group}.
    Image bytes are copied unchanged so byte hashes remain traceable to the source.
    Repeat exposures (train only) are written as extra file pairs whose manifest row
    keeps the original ``source_photo_id``."""
    out = Path(out_dir)
    if out.exists() and any(out.iterdir()):
        raise FileExistsError(f"Export folder not empty: {out}")
    for s in SPLITS:
        (out / "images" / s).mkdir(parents=True, exist_ok=True)
        (out / "labels" / s).mkdir(parents=True, exist_ok=True)
    nc = len(class_names)
    manifest = []
    by_id = {}
    for r in records:
        if r["split"] not in SPLITS:
            raise ValueError(f"Record {r['id']} has split {r['split']}")
        for row in r["label_rows"]:
            cid = int(row.split()[0])
            if not 0 <= cid < nc:
                raise ValueError(f"Class id {cid} outside data.yaml range")
        raw = r.get("image_bytes") if r.get("image_bytes") is not None else read_image(r["image_ref"])
        ext = PurePosixPath(r["image_name"]).suffix.lower() or ".jpg"
        stem = r["id"]
        (out / "images" / r["split"] / f"{stem}{ext}").write_bytes(raw)
        (out / "labels" / r["split"] / f"{stem}.txt").write_text("\n".join(r["label_rows"]) + ("\n" if r["label_rows"] else ""), encoding="utf-8")
        by_id[r["id"]] = (r, raw, ext)
        manifest.append({"export_id": stem, "source_photo_id": r["id"], "split": r["split"], "group": r.get("group", ""),
                         "image": f"images/{r['split']}/{stem}{ext}", "label": f"labels/{r['split']}/{stem}.txt",
                         "byte_sha256": sha256_bytes(raw), "instances": len(r["label_rows"]), "is_repeat": False})
    for p in repeat_plan or []:
        r, raw, ext = by_id[p["source_photo_id"]]
        if r["split"] != "train":
            raise ValueError("Repeat plan references a non-training record")
        stem = p["exposure_id"]
        (out / "images" / "train" / f"{stem}{ext}").write_bytes(raw)
        (out / "labels" / "train" / f"{stem}.txt").write_text("\n".join(r["label_rows"]) + "\n", encoding="utf-8")
        manifest.append({"export_id": stem, "source_photo_id": r["id"], "split": "train", "group": r.get("group", ""),
                         "image": f"images/train/{stem}{ext}", "label": f"labels/train/{stem}.txt",
                         "byte_sha256": sha256_bytes(raw), "instances": len(r["label_rows"]), "is_repeat": True})
    write_data_yaml(out / "data.yaml", class_names)
    return {"export_dir": str(out), "files": len(manifest), "manifest": manifest}


def zip_directory(src: str | Path, zip_path: str | Path) -> str:
    src, zip_path = Path(src), Path(zip_path)
    if zip_path.exists():
        raise FileExistsError(zip_path)
    with zipfile.ZipFile(zip_path, "w", compression=zipfile.ZIP_DEFLATED) as z:
        for p in sorted(src.rglob("*")):
            if p.is_file():
                z.write(p, str(p.relative_to(src)).replace("\\", "/"))
    return sha256_file(zip_path)


def validate_yolo_zip(zip_path: str | Path, class_names: list[str], manifest: list[dict] | None = None) -> dict:
    """Re-open a saved export and verify paths, pairs, decode, geometry, class range,
    data.yaml order, split identity against the manifest and byte hashes."""
    import yaml
    issues = []
    coverage = defaultdict(Counter)
    photos = defaultdict(set)
    checksums = []
    with zipfile.ZipFile(zip_path) as z:
        if z.testzip() is not None:
            issues.append("zip_crc_failure")
        names = [n for n in z.namelist() if not n.endswith("/")]
        for n in names:
            if not safe_member(n):
                issues.append(f"unsafe_member:{n}")
        if "data.yaml" not in names:
            issues.append("missing_data_yaml")
        else:
            y = yaml.safe_load(z.read("data.yaml"))
            got = [y["names"][i] for i in sorted(y["names"])] if isinstance(y["names"], dict) else list(y["names"])
            if got != list(class_names):
                issues.append("data_yaml_class_order_mismatch")
            if int(y.get("nc", len(got))) != len(class_names):
                issues.append("data_yaml_nc_mismatch")
        images = {PurePosixPath(n).with_suffix("").as_posix().replace("images/", "", 1): n
                  for n in names if n.startswith("images/")}
        labels = {PurePosixPath(n).with_suffix("").as_posix().replace("labels/", "", 1): n
                  for n in names if n.startswith("labels/")}
        for k in sorted(set(images) - set(labels)):
            issues.append(f"image_without_label:{k}")
        for k in sorted(set(labels) - set(images)):
            issues.append(f"label_without_image:{k}")
        for k in sorted(set(images) & set(labels)):
            split = k.split("/")[0]
            raw = z.read(images[k])
            info = decode_image(raw, images[k])
            checksums.append({"member": images[k], "sha256": info["byte_sha256"]})
            checksums.append({"member": labels[k], "sha256": sha256_bytes(z.read(labels[k]))})
            if not info["decoded"]:
                issues.append(f"undecodable:{k}")
            for line in z.read(labels[k]).decode("utf-8").splitlines():
                t = line.split()
                if not t:
                    continue
                cid = int(t[0])
                if not 0 <= cid < len(class_names):
                    issues.append(f"class_out_of_range:{k}")
                    continue
                if len(t) < 7:
                    issues.append(f"not_polygon_row:{k}")
                    continue
                bad = validate_polygon([float(v) for v in t[1:]], normalized=True)
                if bad:
                    issues.append(f"invalid_polygon:{k}:{'|'.join(bad)}")
                coverage[split][class_names[cid]] += 1
                photos[(split, class_names[cid])].add(k)
    if manifest is not None:
        for m in manifest:
            k = PurePosixPath(m["image"]).with_suffix("").as_posix().replace("images/", "", 1)
            if k not in images:
                issues.append(f"manifest_member_missing:{k}")
            elif m["split"] != k.split("/")[0]:
                issues.append(f"split_identity_mismatch:{k}")
        by_member = {c["member"]: c["sha256"] for c in checksums}
        for m in manifest:
            if m["image"] in by_member and by_member[m["image"]] != m["byte_sha256"]:
                issues.append(f"byte_hash_mismatch:{m['image']}")
    cov_rows = [{"split": s, "class": c, "instances": coverage[s][c], "photos": len(photos[(s, c)])}
                for s in SPLITS for c in class_names]
    empty_splits = [s for s in SPLITS if not any(coverage[s].values())]
    unsupported = sorted({c for c in class_names if not any(coverage[s][c] for s in SPLITS)})
    return {"archive": Path(zip_path).name, "archive_sha256": sha256_file(zip_path), "issues": issues,
            "empty_splits": empty_splits, "unsupported_classes": unsupported,
            "status": "fail" if issues else ("partial_candidate" if empty_splits or unsupported else "pass"),
            "class_coverage": cov_rows, "checksums": checksums}


def evaluation_partitions_identical(manifest_a: list[dict], manifest_b: list[dict]) -> bool:
    a = {(m["split"], m["source_photo_id"], m["byte_sha256"]) for m in manifest_a if m["split"] in ("val", "test")}
    b = {(m["split"], m["source_photo_id"], m["byte_sha256"]) for m in manifest_b if m["split"] in ("val", "test")}
    return a == b


# --------------------------------------------------------------------------- association
ASSOCIATION_FIELDS = [
    "image_id", "damage_instance_id", "damage_class", "part_instance_id", "part_class", "mask_width",
    "mask_height", "intersection_px", "damage_area_px", "part_area_px", "intersection_over_damage",
    "intersection_over_part", "link_rank", "multiple_links", "assignment_status", "geometry_basis",
]

ASSOCIATION_SCHEMA = {
    "$schema": "https://json-schema.org/draft/2020-12/schema",
    "title": "Damage_Part_Association",
    "description": ("Links one damage instance to vehicle-part instances in the same original image "
                    "coordinate frame. Normalized area is a proxy for visible surface damage, not a "
                    "physical measurement, structural diagnosis or calibrated mechanical severity."),
    "type": "object",
    "required": ["schema_version", "records"],
    "properties": {
        "schema_version": {"type": "string"},
        "records": {"type": "array", "items": {
            "type": "object",
            "required": ASSOCIATION_FIELDS,
            "properties": {
                "image_id": {"type": "string"},
                "damage_instance_id": {"type": "string"},
                "damage_class": {"type": "string"},
                "part_instance_id": {"type": ["string", "null"]},
                "part_class": {"type": ["string", "null"]},
                "mask_width": {"type": "integer", "minimum": 1},
                "mask_height": {"type": "integer", "minimum": 1},
                "intersection_px": {"type": "integer", "minimum": 0},
                "damage_area_px": {"type": "integer", "minimum": 1},
                "part_area_px": {"type": ["integer", "null"], "minimum": 1},
                "intersection_over_damage": {"type": "number", "minimum": 0, "maximum": 1},
                "intersection_over_part": {"type": ["number", "null"], "minimum": 0, "maximum": 1},
                "link_rank": {"type": ["integer", "null"], "minimum": 1},
                "multiple_links": {"type": "boolean"},
                "assignment_status": {"enum": ["assigned", "multiple_candidates", "unassigned"]},
                "geometry_basis": {"enum": ["mask_to_mask", "box_to_polygon_demonstration"]},
            },
        }},
    },
}


def associate_masks(image_id: str, width: int, height: int, damages: list[dict], parts: list[dict],
                    min_iod: float = 0.05, basis: str = "mask_to_mask") -> list[dict]:
    """damages/parts: [{instance_id, class, polygons_px}]. One row per (damage, part) link
    with IoD >= min_iod, or one unassigned row per damage without links."""
    part_masks = [(p, rasterize(p["polygons_px"], width, height)) for p in parts]
    rows = []
    for d in damages:
        dm = rasterize(d["polygons_px"], width, height)
        da = int(dm.sum())
        if da == 0:
            continue
        links = []
        for p, pm in part_masks:
            inter = int((dm & pm).sum())
            pa = int(pm.sum())
            if pa and inter / da >= min_iod:
                links.append((inter, p, pa))
        links.sort(key=lambda t: (-t[0], t[1]["instance_id"]))
        if not links:
            rows.append({"image_id": image_id, "damage_instance_id": d["instance_id"], "damage_class": d["class"],
                         "part_instance_id": None, "part_class": None, "mask_width": width, "mask_height": height,
                         "intersection_px": 0, "damage_area_px": da, "part_area_px": None,
                         "intersection_over_damage": 0.0, "intersection_over_part": None, "link_rank": None,
                         "multiple_links": False, "assignment_status": "unassigned", "geometry_basis": basis})
            continue
        for rank, (inter, p, pa) in enumerate(links, 1):
            rows.append({"image_id": image_id, "damage_instance_id": d["instance_id"], "damage_class": d["class"],
                         "part_instance_id": p["instance_id"], "part_class": p["class"], "mask_width": width,
                         "mask_height": height, "intersection_px": inter, "damage_area_px": da, "part_area_px": pa,
                         "intersection_over_damage": round(inter / da, 6), "intersection_over_part": round(inter / pa, 6),
                         "link_rank": rank, "multiple_links": len(links) > 1,
                         "assignment_status": "multiple_candidates" if len(links) > 1 else "assigned",
                         "geometry_basis": basis})
    return rows


def validate_association(doc: dict) -> list[str]:
    """Minimal schema validator (no external dependency)."""
    errs = []
    if not isinstance(doc, dict) or "records" not in doc or "schema_version" not in doc:
        return ["missing_top_level_fields"]
    props = ASSOCIATION_SCHEMA["properties"]["records"]["items"]["properties"]
    tmap = {"string": str, "integer": int, "number": (int, float), "boolean": bool, "null": type(None)}
    for i, r in enumerate(doc["records"]):
        for f in ASSOCIATION_FIELDS:
            if f not in r:
                errs.append(f"record {i}: missing {f}")
                continue
            spec, v = props[f], r[f]
            if "enum" in spec:
                if v not in spec["enum"]:
                    errs.append(f"record {i}: {f} not in enum")
                continue
            types = spec["type"] if isinstance(spec["type"], list) else [spec["type"]]
            if isinstance(v, bool) and "boolean" not in types:
                errs.append(f"record {i}: {f} wrong type")
                continue
            if not any(isinstance(v, tmap[t]) for t in types):
                errs.append(f"record {i}: {f} wrong type")
                continue
            if v is not None and not isinstance(v, bool):
                if "minimum" in spec and v < spec["minimum"]:
                    errs.append(f"record {i}: {f} below minimum")
                if "maximum" in spec and v > spec["maximum"]:
                    errs.append(f"record {i}: {f} above maximum")
        if r.get("intersection_px", 0) > r.get("damage_area_px", 1):
            errs.append(f"record {i}: intersection exceeds damage area")
        if r.get("assignment_status") == "unassigned" and r.get("part_instance_id") is not None:
            errs.append(f"record {i}: unassigned row has a part")
    return errs
