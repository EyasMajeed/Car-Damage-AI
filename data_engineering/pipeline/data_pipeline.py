"""Core configuration, run management and inventory utilities.

AI Plus Group 17 - Data Engineering. Repair Cost Estimation for Car Damage (sedans only).

The module never modifies source archives. Every write goes through ``RunContext``,
which confines output to a single UTC-timestamped run folder and refuses to
overwrite an existing file.
"""
from __future__ import annotations

import csv
import hashlib
import io
import json
import os
import platform
import shutil
import sys
import zipfile
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Iterable

PROJECT_LABEL = "AI Plus Group 17 - Data Engineering"
DEFAULT_SEED = 42

DAMAGE_CLASSES = ["dent", "scratch", "crack", "glass_shatter", "lamp_broken", "tire_flat"]
PARTS_CLASSES = [
    "rear_bumper", "rear_door", "rear_windshield", "taillight", "front_bumper",
    "front_door", "windshield", "headlight", "hood", "mirror",
    "tailgate", "trunk", "wheel",
]
SPLITS = ("train", "val", "test")
IMAGE_EXTENSIONS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".tif", ".tiff"}
ANNOTATION_EXTENSIONS = {".json", ".txt", ".xml", ".yaml", ".yml", ".csv"}

# Eight source families. ``archive`` is the Drive artifact relative to
# 01_Raw_Dataset_References. ``modality`` states what the annotations really are.
SOURCE_FAMILIES = [
    {"source_id": "cardd", "family": "CarDD", "archive": "CarDD_release",
     "archive_kind": "folder", "annotation_format": "coco_polygon",
     "modality": "real_photo_instance_masks", "task_role": "primary_damage_segmentation",
     "historical_policy": "baseline candidate"},
    {"source_id": "primary", "family": "Carparts-Seg", "archive": "carparts-seg.zip",
     "archive_kind": "zip", "annotation_format": "yolo_segmentation",
     "modality": "real_photo_instance_masks", "task_role": "primary_parts_segmentation",
     "historical_policy": "baseline candidate"},
    {"source_id": "hitl", "family": "HITL: Car Parts and Car Damages",
     "archive": "Car parts and car damages dataset.zip", "archive_kind": "zip",
     "annotation_format": "coco_polygon_or_masks", "modality": "real_photo_part_and_damage_annotations",
     "task_role": "separate_external_part_damage_analysis", "historical_policy": "review only"},
    {"source_id": "vehide", "family": "VehiDE", "archive": "VehiDE_Original.zip",
     "archive_kind": "zip", "annotation_format": "via_polygon",
     "modality": "real_photo_damage_polygons", "task_role": "native_damage_and_compatible_mapping",
     "historical_policy": "review only"},
    {"source_id": "syndcar", "family": "SYNDCAR", "archive": "SYNDCAR.zip", "archive_kind": "zip",
     "annotation_format": "part_polygons_and_damage_boxes", "modality": "synthetic_render_parts_polygons_damage_boxes",
     "task_role": "synthetic_geometry_research", "historical_policy": "separate research"},
    {"source_id": "severity", "family": "Car Damage Severity", "archive": "Car Damage Severity.zip",
     "archive_kind": "zip", "annotation_format": "classification_folders",
     "modality": "real_photo_image_level_class", "task_role": "image_level_classification_only",
     "historical_policy": "review only"},
    {"source_id": "supplement", "family": "Roboflow Parts V2",
     "archive": "car-parts-segmentation.v2i.yolov8.zip", "archive_kind": "zip",
     "annotation_format": "yolo_segmentation", "modality": "real_photo_instance_masks_export",
     "task_role": "supplemental_parts_overlap_contamination_audit", "historical_policy": "quarantined"},
    {"source_id": "backup", "family": "Roboflow CarDD Damage V3",
     "archive": "Car Damage Severity Detection-CarDD.v3i.coco.zip", "archive_kind": "zip",
     "annotation_format": "coco_polygon", "modality": "cardd_derived_export",
     "task_role": "cardd_duplicate_split_annotation_comparison", "historical_policy": "quarantined"},
]

HISTORICAL_RUNS = {
    "baseline": "20261114T215257Z",
    "refinement": "20261114T225711Z",
    "handover": "20261116T175625054244Z",
}

DRIVE_ROOT_CANDIDATES = [
    "/content/drive/MyDrive/SIC_AI_Plus_Group17",
    "/content/drive/Shareddrives/SIC_AI_Plus_Group17",
]


# --------------------------------------------------------------------------- hashing
def sha256_bytes(raw: bytes) -> str:
    return hashlib.sha256(raw).hexdigest()


def sha256_file(path: str | Path, block: int = 8 * 1024 * 1024) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(block), b""):
            h.update(chunk)
    return h.hexdigest()


def utc_run_id(now: datetime | None = None) -> str:
    now = now or datetime.now(timezone.utc)
    return now.strftime("%Y%m%dT%H%M%SZ")


def safe_member(name: str) -> bool:
    """True when a ZIP member path cannot escape the extraction directory."""
    if not name or "\\" in name or ":" in name:
        return False
    p = PurePosixPath(name)
    return not p.is_absolute() and ".." not in p.parts


# --------------------------------------------------------------------------- config
def load_config(path: str | Path) -> dict:
    import yaml
    with open(path, "r", encoding="utf-8") as f:
        cfg = yaml.safe_load(f) or {}
    cfg.setdefault("seed", DEFAULT_SEED)
    cfg.setdefault("damage_classes", DAMAGE_CLASSES)
    cfg.setdefault("parts_classes", PARTS_CLASSES)
    if list(cfg["damage_classes"]) != DAMAGE_CLASSES:
        raise ValueError("damage_classes order differs from the canonical order")
    if list(cfg["parts_classes"]) != PARTS_CLASSES:
        raise ValueError("parts_classes order differs from the historical baseline order")
    return cfg


def resolve_project_root(explicit: str | None = None) -> Path:
    candidates = [explicit] if explicit else []
    candidates += [os.environ.get("SIC17_PROJECT_ROOT", "")] + DRIVE_ROOT_CANDIDATES
    for c in candidates:
        if c and Path(c).is_dir():
            return Path(c)
    raise FileNotFoundError(
        "Project root not found. Mount Google Drive in Colab or set SIC17_PROJECT_ROOT."
    )


# --------------------------------------------------------------------------- run context
RUN_SUBFOLDERS = [
    "Source_Inventory", "Quality_Assurance", "Review_Queues", "EDA/Figures", "EDA/Tables",
    "Processed_Datasets", "Independent_Test_Data", "Technical_Documentation", "Execution_Logs",
]


@dataclass
class RunContext:
    """Owns one run folder. All writes are confined to it and never overwrite."""

    run_dir: Path
    run_id: str
    seed: int = DEFAULT_SEED
    written: list = field(default_factory=list)
    # When True, an existing output is moved to Execution_Logs/Superseded/<UTC>/ before it is
    # rewritten (used for stages that are rerun after review rounds). Nothing is ever deleted.
    allow_replace: bool = False

    @classmethod
    def create(cls, handover_root: str | Path, run_id: str | None = None, seed: int = DEFAULT_SEED):
        run_id = run_id or utc_run_id()
        run_dir = Path(handover_root) / "Data_Engineering_Runs" / run_id
        if run_dir.exists() and any(run_dir.iterdir()):
            raise FileExistsError(f"Run folder already populated: {run_dir}")
        for sub in RUN_SUBFOLDERS:
            (run_dir / sub).mkdir(parents=True, exist_ok=True)
        ctx = cls(run_dir=run_dir, run_id=run_id, seed=seed)
        ctx.log(f"Run {run_id} created at <handover_root>/Data_Engineering_Runs/{run_id}")
        return ctx

    @classmethod
    def open_existing(cls, handover_root: str | Path, run_id: str, seed: int = DEFAULT_SEED):
        """Continue a run started by an earlier notebook. Existing files stay immutable."""
        run_dir = Path(handover_root) / "Data_Engineering_Runs" / run_id
        if not run_dir.is_dir():
            raise FileNotFoundError(run_dir)
        ctx = cls(run_dir=run_dir, run_id=run_id, seed=seed)
        ctx.log(f"Run {run_id} resumed")
        return ctx

    def exists(self, rel: str) -> bool:
        return (self.run_dir / rel).exists()

    def read_csv(self, rel: str):
        import pandas as pd
        return pd.read_csv(self.run_dir / rel, dtype=str, keep_default_na=False)

    # path guard ------------------------------------------------------------
    def path(self, rel: str) -> Path:
        p = (self.run_dir / rel).resolve()
        if self.run_dir.resolve() not in p.parents and p != self.run_dir.resolve():
            raise PermissionError(f"Write outside run folder refused: {rel}")
        if p.exists():
            if not self.allow_replace:
                raise FileExistsError(f"Refusing to overwrite existing output: {rel}")
            self.supersede(rel)
        p.parent.mkdir(parents=True, exist_ok=True)
        return p

    def supersede(self, rel: str) -> None:
        """Move an earlier output (file or folder) aside so a rerun can rewrite it."""
        src = self.run_dir / rel
        if not src.exists():
            return
        stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ")
        dest = self.run_dir / "Execution_Logs" / "Superseded" / stamp / rel
        dest.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(str(src), str(dest))
        self.log(f"Superseded {rel} -> Execution_Logs/Superseded/{stamp}/{rel}")

    def _commit(self, tmp: Path, final: Path):
        os.replace(tmp, final)
        self.written.append(str(final.relative_to(self.run_dir)).replace("\\", "/"))

    def write_text(self, rel: str, text: str) -> Path:
        p = self.path(rel)
        tmp = p.with_name(p.name + ".tmp")
        tmp.write_text(text, encoding="utf-8", newline="\n")  # LF on every platform
        self._commit(tmp, p)
        return p

    def write_json(self, rel: str, data) -> Path:
        return self.write_text(rel, json.dumps(data, indent=2, default=str, ensure_ascii=False))

    def write_csv(self, rel: str, rows: list[dict] | "pd.DataFrame", columns: list[str] | None = None) -> Path:
        try:
            import pandas as pd
            if isinstance(rows, pd.DataFrame):
                buf = io.StringIO()
                rows.to_csv(buf, index=False, lineterminator="\n")
                return self.write_text(rel, buf.getvalue())
        except ImportError:
            pass
        rows = list(rows)
        cols = columns or (list(rows[0].keys()) if rows else [])
        buf = io.StringIO()
        w = csv.DictWriter(buf, fieldnames=cols, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow(r)
        return self.write_text(rel, buf.getvalue())

    def save_figure(self, fig, name: str, dpi: int = 130) -> Path:
        p = self.path(f"EDA/Figures/{name}")
        fig.savefig(p, dpi=dpi, bbox_inches="tight")
        self.written.append(str(p.relative_to(self.run_dir)).replace("\\", "/"))
        return p

    def log(self, message: str):
        log_path = self.run_dir / "Execution_Logs" / "Execution_Log.txt"
        log_path.parent.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now(timezone.utc).isoformat(timespec="seconds")
        with open(log_path, "a", encoding="utf-8") as f:
            f.write(f"{stamp} | {message}\n")
        print(message)


# --------------------------------------------------------------------------- environment
def environment_manifest(work_dir: str | Path = ".") -> dict:
    pkgs = {}
    for name in ["numpy", "pandas", "PIL", "yaml", "shapely", "matplotlib"]:
        try:
            mod = __import__(name)
            pkgs[name] = getattr(mod, "__version__", "unknown")
        except ImportError:
            pkgs[name] = "not_installed"
    usage = shutil.disk_usage(str(work_dir))
    return {
        "python": sys.version.split()[0],
        "platform": platform.platform(),
        "in_colab": "google.colab" in sys.modules or Path("/content").is_dir(),
        "packages": pkgs,
        "disk_free_gb": round(usage.free / 1e9, 2),
        "disk_total_gb": round(usage.total / 1e9, 2),
        "cpu_count": os.cpu_count(),
        "seed": DEFAULT_SEED,
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
    }


def require_free_space(path: str | Path, needed_bytes: int, margin: float = 1.25) -> None:
    free = shutil.disk_usage(str(path)).free
    if free < needed_bytes * margin:
        raise OSError(
            f"Insufficient disk space: need {needed_bytes * margin / 1e9:.2f} GB, free {free / 1e9:.2f} GB"
        )


# --------------------------------------------------------------------------- drive inventory
def classify_artifact(rel_path: str) -> str:
    p = rel_path.replace("\\", "/")
    low = p.lower()
    if low.startswith("01_raw_dataset_references/"):
        return "source_archive" if low.endswith(".zip") or "/cardd_release/" in low else "source_metadata"
    if low.endswith(".ipynb"):
        return "notebook"
    if low.endswith(".zip"):
        return "generated_dataset_archive"
    if any(low.endswith(e) for e in IMAGE_EXTENSIONS):
        return "image_file"
    return "metadata_or_report"


def drive_file_inventory(root: str | Path, hash_max_bytes: int = 50 * 1024 * 1024) -> list[dict]:
    """Walk the project tree. Files above ``hash_max_bytes`` get size-only rows;
    archives are hashed separately in Stage 01 to keep preflight fast."""
    root = Path(root)
    rows = []
    for dirpath, _dirs, files in os.walk(root):
        for fn in files:
            fp = Path(dirpath) / fn
            rel = str(fp.relative_to(root)).replace("\\", "/")
            st = fp.stat()
            rows.append({
                "relative_path": rel,
                "size_bytes": st.st_size,
                "modified_utc": datetime.fromtimestamp(st.st_mtime, timezone.utc).isoformat(timespec="seconds"),
                "artifact_class": classify_artifact(rel),
                "sha256": sha256_file(fp) if st.st_size <= hash_max_bytes else "",
                "hash_status": "hashed" if st.st_size <= hash_max_bytes else "deferred_to_stage01",
            })
    return rows


# --------------------------------------------------------------------------- notebook audit
def notebook_execution_audit(nb_path: str | Path) -> dict:
    """Classify a saved notebook as executed / partial / unexecuted / failed.

    Syntax validity is not evidence of execution. A cell counts as executed only
    when it has an execution count; any saved error output marks the cell failed.
    """
    nb = json.loads(Path(nb_path).read_text(encoding="utf-8"))
    code = [c for c in nb.get("cells", []) if c.get("cell_type") == "code" and "".join(c.get("source", [])).strip()]
    executed = [c for c in code if c.get("execution_count") is not None]
    failed = [c for c in code if any(o.get("output_type") == "error" for o in c.get("outputs", []))]
    if not code:
        status = "empty"
    elif failed:
        status = "failed_cells_present"
    elif len(executed) == len(code):
        status = "fully_executed"
    elif executed:
        status = "partially_executed"
    else:
        status = "unexecuted"
    return {
        "notebook": Path(nb_path).name,
        "code_cells": len(code),
        "executed_cells": len(executed),
        "failed_cells": len(failed),
        "unexecuted_cells": len(code) - len(executed),
        "status": status,
    }


# --------------------------------------------------------------------------- zip inventory
def zip_inventory(zip_path: str | Path, crc_test: bool = True) -> dict:
    """Inspect a ZIP without extracting it. Returns summary plus member rows."""
    zip_path = Path(zip_path)
    members = []
    summary = {"archive": zip_path.name, "size_bytes": zip_path.stat().st_size,
               "unsafe_members": 0, "duplicate_members": 0, "nested_archives": 0,
               "crc_status": "not_tested", "image_members": 0, "annotation_members": 0, "other_members": 0}
    with zipfile.ZipFile(zip_path) as z:
        names = [i.filename for i in z.infolist() if not i.is_dir()]
        summary["duplicate_members"] = len(names) - len(set(names))
        for info in z.infolist():
            if info.is_dir():
                continue
            ext = PurePosixPath(info.filename).suffix.lower()
            kind = ("image" if ext in IMAGE_EXTENSIONS else
                    "annotation" if ext in ANNOTATION_EXTENSIONS else
                    "nested_archive" if ext == ".zip" else "other")
            ok = safe_member(info.filename)
            summary["unsafe_members"] += int(not ok)
            summary["nested_archives"] += int(kind == "nested_archive")
            key = {"image": "image_members", "annotation": "annotation_members"}.get(kind, "other_members")
            summary[key] += 1
            members.append({"member": info.filename, "kind": kind, "size_bytes": info.file_size,
                            "compressed_bytes": info.compress_size, "crc32": f"{info.CRC:08x}", "safe_path": ok})
        if crc_test:
            bad = z.testzip()
            summary["crc_status"] = "pass" if bad is None else f"fail:{bad}"
    summary["member_count"] = len(members)
    return {"summary": summary, "members": members}


def split_from_path(member: str) -> str:
    aliases = {"train": "train", "training": "train", "train2017": "train",
               "val": "val", "valid": "val", "validation": "val", "val2017": "val",
               "test": "test", "testing": "test", "test2017": "test"}
    found = {aliases[p.lower()] for p in PurePosixPath(member).parts[:-1] if p.lower() in aliases}
    return found.pop() if len(found) == 1 else ("conflicting" if found else "unknown")


# --------------------------------------------------------------------------- reuse decisions
def reuse_decision(stage: str, evidence_path: Path | None, expected_sha256: str = "",
                   scope_changed: bool = False, reason_if_new: str = "") -> dict:
    """Decide reuse / recompute / new / blocked for one stage."""
    if evidence_path is None:
        return {"stage": stage, "decision": "new", "reason": reason_if_new or "no prior evidence", "input_reference": ""}
    if not Path(evidence_path).exists():
        return {"stage": stage, "decision": "blocked", "reason": "referenced evidence missing", "input_reference": str(evidence_path)}
    if expected_sha256 and sha256_file(evidence_path) != expected_sha256:
        return {"stage": stage, "decision": "recompute", "reason": "evidence hash mismatch", "input_reference": str(evidence_path)}
    if scope_changed:
        return {"stage": stage, "decision": "recompute", "reason": "scope changed to sedan-only", "input_reference": str(evidence_path)}
    return {"stage": stage, "decision": "reuse", "reason": "hash verified", "input_reference": str(evidence_path)}


def write_rows_csv(path: str | Path, rows: Iterable[dict], columns: list[str]) -> None:
    """Plain CSV writer for contexts without a RunContext (tests, scripts)."""
    with open(path, "w", encoding="utf-8", newline="") as f:
        w = csv.DictWriter(f, fieldnames=columns, extrasaction="ignore", lineterminator="\n")
        w.writeheader()
        for r in rows:
            w.writerow(r)
