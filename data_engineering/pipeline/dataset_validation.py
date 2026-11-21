"""Image integrity, quality flags, duplicate grouping, leakage, sedan review gates
and the professional naming check.

AI Plus Group 17 - Data Engineering.
"""
from __future__ import annotations

import io
import re
from collections import defaultdict
from pathlib import Path, PurePosixPath

import numpy as np

from data_pipeline import SPLITS, sha256_bytes

EXT_FORMATS = {".jpg": "JPEG", ".jpeg": "JPEG", ".png": "PNG", ".webp": "WEBP", ".bmp": "BMP",
               ".tif": "TIFF", ".tiff": "TIFF"}


# --------------------------------------------------------------------------- image integrity
def decode_image(raw: bytes, name: str = "", min_side: int = 160) -> dict:
    """Strict decode. Pixel hash is taken on the stored pixel grid (no EXIF transpose),
    so that it is comparable to the annotation coordinate frame."""
    from PIL import Image, ImageFile
    ImageFile.LOAD_TRUNCATED_IMAGES = False
    out = {"name": name, "byte_sha256": sha256_bytes(raw), "size_bytes": len(raw), "decoded": False,
           "format": "", "mode": "", "width": None, "height": None, "exif_orientation": 1,
           "pixel_sha256": "", "issues": []}
    if not raw:
        out["issues"].append("zero_byte_file")
        return out
    try:
        with Image.open(io.BytesIO(raw)) as im:
            out["format"] = im.format or ""
            im.load()
            out["mode"] = im.mode
            out["width"], out["height"] = im.size
            try:
                out["exif_orientation"] = int(im.getexif().get(274, 1) or 1)
            except Exception:
                out["exif_orientation"] = 1
            rgb = im.convert("RGB")
            out["pixel_sha256"] = sha256_bytes(np.asarray(rgb).tobytes() + f"{im.size}".encode())
            out["decoded"] = True
    except Exception as e:  # truncated / corrupt / unsupported
        out["issues"].append("decode_failed:" + type(e).__name__)
        return out
    ext = PurePosixPath(name).suffix.lower()
    if ext in EXT_FORMATS and out["format"] and EXT_FORMATS[ext] != out["format"]:
        out["issues"].append(f"extension_content_mismatch:{ext}->{out['format']}")
    if out["exif_orientation"] not in (1,):
        out["issues"].append(f"exif_orientation_{out['exif_orientation']}_needs_coordinated_transform")
    if min(out["width"], out["height"]) < min_side:
        out["issues"].append("suspiciously_small")
    return out


def quality_metrics(raw: bytes, max_side: int = 512) -> dict:
    """Diagnostic flags only; none of these proves an image unusable."""
    from PIL import Image
    with Image.open(io.BytesIO(raw)) as im:
        im = im.convert("RGB")
        im.thumbnail((max_side, max_side))
        rgb = np.asarray(im, dtype=np.float32)
    gray = rgb @ np.array([0.299, 0.587, 0.114], dtype=np.float32)
    lap = (-4 * gray[1:-1, 1:-1] + gray[:-2, 1:-1] + gray[2:, 1:-1] + gray[1:-1, :-2] + gray[1:-1, 2:])
    mx, mn = rgb.max(axis=2), rgb.min(axis=2)
    sat = np.where(mx > 0, (mx - mn) / np.maximum(mx, 1e-6), 0)
    q = np.round(rgb / 32).astype(np.int16)
    unique_colors = len(np.unique(q.reshape(-1, 3), axis=0))
    metrics = {
        "laplacian_variance": float(lap.var()),
        "dark_fraction": float((gray < 16).mean()),
        "bright_fraction": float((gray > 239).mean()),
        "mean_saturation": float(sat.mean()),
        "quantized_unique_colors": int(unique_colors),
    }
    flags = []
    if metrics["laplacian_variance"] < 50:
        flags.append("possible_blur")
    if metrics["dark_fraction"] > 0.5:
        flags.append("mostly_dark")
    if metrics["bright_fraction"] > 0.5:
        flags.append("mostly_bright")
    if unique_colors <= 8:
        flags.append("mask_like_or_synthetic_flat")
    if metrics["mean_saturation"] < 0.02 and unique_colors <= 16:
        flags.append("grayscale_mask_or_edge_map")
    metrics["flags"] = ";".join(flags)
    return metrics


# --------------------------------------------------------------------------- perceptual hashes
def _dct_matrix(n: int) -> np.ndarray:
    k = np.arange(n)
    m = np.cos(np.pi * (2 * k[None, :] + 1) * k[:, None] / (2 * n))
    m[0] *= 1 / np.sqrt(2)
    return m * np.sqrt(2 / n)


_DCT32 = _dct_matrix(32)


def phash(raw_or_image, hash_size: int = 8) -> str:
    """64-bit DCT perceptual hash as 16 hex chars (same construction as common pHash)."""
    from PIL import Image
    im = Image.open(io.BytesIO(raw_or_image)) if isinstance(raw_or_image, (bytes, bytearray)) else raw_or_image
    g = np.asarray(im.convert("L").resize((32, 32), Image.LANCZOS), dtype=np.float64)
    d = _DCT32 @ g @ _DCT32.T
    low = d[:hash_size, :hash_size]
    med = np.median(low.reshape(-1)[1:])
    bits = (low > med).reshape(-1)
    return f"{int(''.join('1' if b else '0' for b in bits), 2):016x}"


def dhash(raw_or_image, hash_size: int = 8) -> str:
    from PIL import Image
    im = Image.open(io.BytesIO(raw_or_image)) if isinstance(raw_or_image, (bytes, bytearray)) else raw_or_image
    g = np.asarray(im.convert("L").resize((hash_size + 1, hash_size), Image.LANCZOS), dtype=np.float64)
    bits = (g[:, 1:] > g[:, :-1]).reshape(-1)
    return f"{int(''.join('1' if b else '0' for b in bits), 2):016x}"


def hamming(a: str, b: str) -> int:
    return bin(int(a, 16) ^ int(b, 16)).count("1")


def near_duplicate_pairs(items: list[tuple[str, str]], max_distance: int = 6) -> list[tuple[str, str, int]]:
    """Exact all-pairs pHash search (vectorized, chunked). ``items`` = [(key, phash_hex)].
    ~40k hashes take well under a minute on Colab. Results are review candidates only."""
    if len(items) < 2:
        return []
    keys = [k for k, _ in items]
    h = np.array([int(x, 16) for _, x in items], dtype=np.uint64)
    bytes_view = h.view(np.uint8).reshape(-1, 8)
    table = np.array([bin(i).count("1") for i in range(256)], dtype=np.uint8)
    out = []
    chunk = 256  # 256 x 40k x 8 bytes ~ 80 MB per block
    for start in range(0, len(h), chunk):
        block = bytes_view[start:start + chunk]
        x = np.bitwise_xor(block[:, None, :], bytes_view[None, :, :])
        dist = table[x].sum(axis=2, dtype=np.uint16)
        ii, jj = np.nonzero(dist <= max_distance)
        for i, j in zip(ii + start, jj):
            if i < j and keys[i] != keys[j]:
                a, b = sorted((keys[i], keys[j]))
                out.append((a, b, int(dist[i - start, j])))
    return sorted(set(out))


# --------------------------------------------------------------------------- grouping
class UnionFind:
    def __init__(self):
        self.parent = {}

    def find(self, x):
        self.parent.setdefault(x, x)
        while self.parent[x] != x:
            self.parent[x] = self.parent[self.parent[x]]
            x = self.parent[x]
        return x

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.parent[max(ra, rb)] = min(ra, rb)

    def components(self) -> dict:
        comp = defaultdict(list)
        for x in list(self.parent):
            comp[self.find(x)].append(x)
        return comp


def duplicate_components(records: list[dict], confirmed_pairs: list[tuple[str, str]] = ()) -> dict[str, str]:
    """Group records that share byte SHA-256, pixel SHA-256, a known vehicle/incident
    group, or a human-confirmed pair. Perceptual candidates are NOT merged here.

    ``records`` need keys: key, byte_sha256, pixel_sha256 and optionally group.
    Returns key -> component id (deterministic: smallest member key)."""
    uf = UnionFind()
    for r in records:
        uf.find(r["key"])
        for field in ("byte_sha256", "pixel_sha256", "group"):
            v = r.get(field)
            if v:
                uf.union(r["key"], f"{field}:{v}")
    for a, b in confirmed_pairs:
        uf.union(a, b)
    out = {}
    keys = {r["key"] for r in records}
    for root, members in uf.components().items():
        real = sorted(m for m in members if m in keys)
        if real:
            cid = "dup_" + sha256_bytes(real[0].encode())[:16]
            for m in real:
                out[m] = cid
    return out


# --------------------------------------------------------------------------- leakage
def split_leakage(rows: list[dict], identity_fields=("byte_sha256", "pixel_sha256", "group", "component")) -> list[dict]:
    """Return one row per identity value present in more than one split."""
    found = []
    for f in identity_fields:
        where = defaultdict(set)
        ids = defaultdict(list)
        for r in rows:
            v = r.get(f)
            if v:
                where[v].add(r["split"])
                ids[v].append(r.get("id", r.get("key", "")))
        for v, splits in where.items():
            if len(splits & set(SPLITS)) > 1:
                found.append({"identity_field": f, "identity_value": v, "splits": ";".join(sorted(splits)),
                              "records": ";".join(sorted(map(str, ids[v])))[:2000]})
    return found


def assert_no_leakage(rows: list[dict], **kw) -> None:
    leaks = split_leakage(rows, **kw)
    if leaks:
        raise AssertionError(f"Verified train/val/test leakage: {len(leaks)} identity values span splits")


def cross_task_overlap(a_rows: list[dict], b_rows: list[dict], field: str = "pixel_sha256") -> list[dict]:
    b_index = defaultdict(list)
    for r in b_rows:
        if r.get(field):
            b_index[r[field]].append(r)
    out = []
    for r in a_rows:
        for s in b_index.get(r.get(field), []):
            out.append({"identity_field": field, "identity_value": r[field], "task_a_id": r.get("id"),
                        "task_a_split": r.get("split"), "task_b_id": s.get("id"), "task_b_split": s.get("split"),
                        "evaluation_conflict": (r.get("split") in ("val", "test")) != (s.get("split") in ("val", "test"))
                        or r.get("split") != s.get("split")})
    return out


# --------------------------------------------------------------------------- sedan review
SCOPE_STATUSES = ("verified_sedan", "verified_other_body", "ambiguous", "unscored")
REVIEW_DECISIONS = {"retain", "exclude", "needs_correction", "unresolved"}
BODY_TYPES = {"sedan", "suv", "hatchback", "coupe", "wagon", "pickup", "van", "non_vehicle", "unidentifiable"}
REVIEW_COLUMNS = ["task", "id", "image_sha256", "label_sha256", "decision", "body_type", "identity_evidence",
                  "mask_correct", "labels_complete", "orientation_ok", "reviewer", "reason", "reviewed_at_utc"]


def validate_review_row(r: dict, expected_sha: str | None = None) -> list[str]:
    issues = []
    if r.get("decision") not in REVIEW_DECISIONS:
        issues.append("invalid_decision")
    if r.get("body_type") not in BODY_TYPES:
        issues.append("invalid_body_type")
    if not str(r.get("reviewer", "")).strip():
        issues.append("missing_reviewer")
    if not str(r.get("reviewed_at_utc", "")).strip():
        issues.append("missing_review_time")
    if expected_sha and r.get("image_sha256") != expected_sha:
        issues.append("image_hash_mismatch")
    if r.get("decision") == "retain":
        if r.get("body_type") != "sedan":
            issues.append("retained_non_sedan")
        if r.get("identity_evidence") not in ("full_vehicle_visible", "linked_same_vehicle_record"):
            issues.append("retained_without_identity_evidence")
        for k in ("mask_correct", "labels_complete", "orientation_ok"):
            if str(r.get(k, "")).lower() != "true":
                issues.append(f"retained_without_{k}")
    return issues


def scope_status(review: dict | None) -> str:
    """Only a valid human review can produce verified_* states."""
    if not review:
        return "unscored"
    if validate_review_row(review) and review.get("decision") == "retain":
        return "ambiguous"
    bt = review.get("body_type")
    if review.get("decision") == "retain" and bt == "sedan":
        return "verified_sedan"
    if bt in BODY_TYPES - {"sedan", "unidentifiable"} and review.get("reviewer"):
        return "verified_other_body"
    return "ambiguous"


# --------------------------------------------------------------------------- naming standard
FORBIDDEN_TERMS = [
    r"\bclaude\b", r"\banthropic\b", r"\bchat\s?gpt\b", r"\bopenai\b", r"\bgpt-?\d", r"\bgemini\b",
    # Patterns are written so that this source file does not match itself.
    r"\bcopilot\b", r"\bllm\b", r"\bgenerated\sby\b", r"\bas an ai\b", r"\bai assistant\b", r"\bchatbot\b",
    r"\bchat session\b", r"\bprompt engineering\b",
]
_FORBIDDEN = re.compile("|".join(FORBIDDEN_TERMS), re.IGNORECASE)
TEXT_SUFFIXES = {".md", ".csv", ".json", ".yaml", ".yml", ".py", ".txt", ".ipynb", ".log"}


def naming_violations(root: str | Path, allow: tuple[str, ...] = ()) -> list[dict]:
    """Check every generated file and folder name, and the content of text files.

    ``allow`` lists exact substrings that are permitted because they are source-data
    provenance (for example a pretrained model revision stored in historical evidence)."""
    root = Path(root)
    out = []
    for p in sorted(root.rglob("*")):
        rel = str(p.relative_to(root)).replace("\\", "/")
        m = _FORBIDDEN.search(p.name)
        if m:
            out.append({"path": rel, "location": "name", "match": m.group(0)})
        if p.is_file() and p.suffix.lower() in TEXT_SUFFIXES and p.stat().st_size < 50 * 1024 * 1024:
            text = p.read_text(encoding="utf-8", errors="replace")
            for a in allow:
                text = text.replace(a, "")
            for m in _FORBIDDEN.finditer(text):
                line = text.count("\n", 0, m.start()) + 1
                out.append({"path": rel, "location": f"content:line {line}", "match": m.group(0)})
    return out


def naming_violations_in_zip(zip_path: str | Path) -> list[dict]:
    import zipfile
    out = []
    with zipfile.ZipFile(zip_path) as z:
        for n in z.namelist():
            if _FORBIDDEN.search(n):
                out.append({"path": f"{Path(zip_path).name}:{n}", "location": "name", "match": _FORBIDDEN.search(n).group(0)})
            if PurePosixPath(n).suffix.lower() in TEXT_SUFFIXES:
                text = z.read(n).decode("utf-8", errors="replace")
                for m in _FORBIDDEN.finditer(text):
                    out.append({"path": f"{Path(zip_path).name}:{n}", "location": "content", "match": m.group(0)})
    return out


# --------------------------------------------------------------------------- quality gates
GATES = [
    (1, "Source archive inventory complete; modalities identified"),
    (2, "Image decode and format checks recorded for all required records"),
    (3, "Every retained image paired to an appropriate annotation; valid polygons"),
    (4, "Class IDs, source-to-canonical mappings and class support verified"),
    (5, "Sedan identity and annotation quality evidence recorded per retained image"),
    (6, "Confirmed duplicate groups isolated; held-out identities preserved"),
    (7, "Train/val/test group leakage scan performed; no verified leakage accepted"),
    (8, "Balancing and augmentation limited to training"),
    (9, "Baseline and balanced evaluation partitions identical"),
    (10, "All exported YOLO labels and images re-opened, decoded and geometry checked"),
    (11, "Final archives and manifests checksummed; reproducibility metadata complete"),
    (12, "Independent Saudi inventory uses actual photos, not targets"),
    (13, "Every EDA number traces to data tables; plots count the correct unit"),
    (14, "Generated artifact names, headings and content meet the naming standard"),
]
GATE_RESULTS = {"PASS", "FAIL", "PENDING", "NOT_EXECUTED"}


def gate_row(number: int, result: str, evidence: str, issue: str = "", next_action: str = "") -> dict:
    if result not in GATE_RESULTS:
        raise ValueError(result)
    title = dict(GATES)[number]
    return {"gate": number, "requirement": title, "result": result, "evidence": evidence,
            "issue": issue, "next_action": next_action}
