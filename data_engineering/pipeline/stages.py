"""Stage implementations used by the master notebook.

AI Plus Group 17 - Data Engineering.

Every stage reads sources read-only, writes only through a ``RunContext`` and returns
a small status dict that feeds the quality-gate table. Stages that need human input
(sedan review) never fabricate it: they report PENDING and export nothing uncertified.
"""
from __future__ import annotations

import io
import json
import os
import zipfile
from collections import Counter, defaultdict
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path, PurePosixPath

import numpy as np
import pandas as pd

import annotation_utils as au
import data_pipeline as dp
import dataset_export as de
import dataset_validation as dv

RAW_DIR = "01_Raw_Dataset_References"
REVIEW_STORE = "07_Dataset_Handover/Sedan_Review_Decisions/Sedan_Review_Decisions.csv"
SAUDI_DIR = "04_Independent_Test_Data"


# =========================================================================== source access
class Source:
    """Uniform read-only access to a ZIP archive or an extracted folder."""

    def __init__(self, path: Path):
        self.path = Path(path)
        self.is_zip = self.path.suffix.lower() == ".zip"
        self._z = zipfile.ZipFile(self.path) if self.is_zip else None
        if self.is_zip:
            self.members = [i.filename for i in self._z.infolist() if not i.is_dir()]
            bad = [m for m in self.members if not dp.safe_member(m)]
            if bad:
                raise ValueError(f"Unsafe members in {self.path.name}: {bad[:3]}")
        else:
            self.members = sorted(str(p.relative_to(self.path)).replace("\\", "/")
                                  for p in self.path.rglob("*") if p.is_file())
        self.member_set = set(self.members)

    def read(self, member: str) -> bytes:
        if member not in self.member_set:
            raise KeyError(member)
        return self._z.read(member) if self.is_zip else (self.path / member).read_bytes()

    def close(self):
        if self._z:
            self._z.close()


def open_sources(root: Path) -> dict[str, Source]:
    out = {}
    for s in dp.SOURCE_FAMILIES:
        p = root / RAW_DIR / s["archive"]
        if p.exists():
            out[s["source_id"]] = Source(p)
    return out


# =========================================================================== stage 00
def stage00_preflight(ctx: dp.RunContext, root: Path, notebooks: list[Path]) -> dict:
    env = dp.environment_manifest(root)
    ctx.write_json("Execution_Logs/Environment_Manifest.json", env)
    inv = dp.drive_file_inventory(root)
    ctx.write_csv("Source_Inventory/Drive_File_Inventory.csv", inv)
    nb_rows = [dp.notebook_execution_audit(p) for p in notebooks if p.exists()]
    ctx.write_csv("Source_Inventory/Notebook_Execution_Audit.csv", nb_rows)
    present = {s["source_id"]: (root / RAW_DIR / s["archive"]).exists() for s in dp.SOURCE_FAMILIES}
    pre = {"run_id": ctx.run_id, "project_root": str(root), "sources_present": present,
           "historical_runs": dp.HISTORICAL_RUNS, "files_inventoried": len(inv),
           "notebooks_audited": nb_rows, "seed": ctx.seed}
    ctx.write_json("Source_Inventory/Project_Preflight.json", pre)
    ctx.log(f"Stage 00: {sum(present.values())}/8 sources present; {len(inv)} files inventoried")
    return pre


# =========================================================================== stage 01
def stage01_inventory(ctx: dp.RunContext, root: Path, hash_archives: bool = True, crc_test: bool = True) -> pd.DataFrame:
    register, members_all, formats = [], [], []
    for s in dp.SOURCE_FAMILIES:
        p = root / RAW_DIR / s["archive"]
        row = dict(s, canonical_path=f"{RAW_DIR}/{s['archive']}", present=p.exists())
        if not p.exists():
            register.append(row)
            continue
        if p.is_file():
            info = dp.zip_inventory(p, crc_test=crc_test)
            row.update(info["summary"])
            row["archive_sha256"] = dp.sha256_file(p) if hash_archives else ""
            for m in info["members"]:
                m.update(source_id=s["source_id"], split=dp.split_from_path(m["member"]))
            members_all += info["members"]
        else:
            files = [f for f in p.rglob("*") if f.is_file()]
            row.update(size_bytes=sum(f.stat().st_size for f in files), member_count=len(files), crc_status="folder")
            for f in files:
                rel = str(f.relative_to(p)).replace("\\", "/")
                ext = f.suffix.lower()
                kind = "image" if ext in dp.IMAGE_EXTENSIONS else "annotation" if ext in dp.ANNOTATION_EXTENSIONS else "other"
                members_all.append({"source_id": s["source_id"], "member": rel, "kind": kind,
                                    "size_bytes": f.stat().st_size, "split": dp.split_from_path(rel)})
        register.append(row)
        ctx.log(f"Stage 01: {s['family']}: {row.get('member_count')} members")
    mem = pd.DataFrame(members_all)
    if not mem.empty:
        mem["auxiliary_hint"] = mem.member.str.lower().str.contains(r"mask|edge|_sod|/sod|preview|thumb|gt/|label_img", regex=True)
        mem["unique_stem"] = mem.member.map(lambda m: PurePosixPath(m).stem)
        fmt = mem.assign(ext=mem.member.map(lambda m: PurePosixPath(m).suffix.lower())).groupby(
            ["source_id", "kind", "ext"]).size().reset_index(name="files")
        formats = fmt
    ctx.write_csv("Source_Inventory/Dataset_Source_Register.csv", pd.DataFrame(register))
    ctx.write_csv("Source_Inventory/Raw_Dataset_Inventory.csv", mem)
    ctx.write_csv("Source_Inventory/Annotation_Format_Inventory.csv", pd.DataFrame(formats))
    schema = pd.DataFrame([{k: s[k] for k in ("source_id", "family", "annotation_format", "modality", "task_role")}
                           for s in dp.SOURCE_FAMILIES])
    ctx.write_csv("Source_Inventory/Dataset_Schema_Comparison.csv", schema)
    return mem


# =========================================================================== stage 02
def _audit_member(src: Source, source_id: str, member: str) -> dict:
    try:
        raw = src.read(member)
    except Exception as e:
        return {"source_id": source_id, "member": member, "decoded": False, "issues": f"read_failed:{type(e).__name__}"}
    info = dv.decode_image(raw, member)
    row = {k: v for k, v in info.items() if k != "issues"}
    row.update(source_id=source_id, member=member, issues=";".join(info["issues"]))
    if info["decoded"]:
        row.update(dv.quality_metrics(raw))
        row["phash"] = dv.phash(raw)
        row["dhash"] = dv.dhash(raw)
    return row


def stage02_integrity(ctx: dp.RunContext, sources: dict[str, Source], inventory: pd.DataFrame,
                      workers: int = 8, limit_per_source: int | None = None) -> pd.DataFrame:
    """Decode every image member (or a declared sample). A sample run is recorded as such."""
    rows = []
    for sid, src in sources.items():
        imgs = inventory[(inventory.source_id == sid) & (inventory.kind == "image")].member.tolist()
        if limit_per_source:
            imgs = imgs[:limit_per_source]
        with ThreadPoolExecutor(workers) as ex:
            rows += list(ex.map(lambda m: _audit_member(src, sid, m), imgs))
        ctx.log(f"Stage 02: {sid}: decoded {len(imgs)} image members")
    df = pd.DataFrame(rows)
    df["coverage"] = "sample" if limit_per_source else "full"
    ctx.write_csv("Quality_Assurance/Image_Integrity_Results.csv",
                  df[[c for c in ["source_id", "member", "decoded", "format", "mode", "width", "height", "exif_orientation",
                                  "size_bytes", "byte_sha256", "pixel_sha256", "phash", "dhash", "issues", "coverage"] if c in df]])
    qcols = [c for c in ["source_id", "member", "laplacian_variance", "dark_fraction", "bright_fraction",
                         "mean_saturation", "quantized_unique_colors", "flags"] if c in df]
    ctx.write_csv("Quality_Assurance/Image_Quality_Flags.csv", df[qcols])
    ok = df[df.decoded == True]  # noqa: E712
    dims = ok.assign(aspect=ok.width / ok.height).groupby("source_id").agg(
        images=("member", "count"), unique_bytes=("byte_sha256", "nunique"), unique_pixels=("pixel_sha256", "nunique"),
        width_median=("width", "median"), height_median=("height", "median"),
        aspect_min=("aspect", "min"), aspect_max=("aspect", "max")).reset_index()
    ctx.write_csv("Quality_Assurance/Image_Dimension_Summary.csv", dims)
    return df


# =========================================================================== stage 03
def sniff_json(raw: bytes) -> str:
    try:
        d = json.loads(raw)
    except Exception:
        return "invalid_json"
    if isinstance(d, dict) and {"images", "annotations"} <= set(d):
        return "coco"
    if isinstance(d, dict) and ("_via_img_metadata" in d or any(isinstance(v, dict) and "regions" in v for v in list(d.values())[:5])):
        return "via"
    return "unrecognized_json"


def _image_index(src: Source) -> dict[str, list[str]]:
    idx = defaultdict(list)
    for m in src.members:
        if PurePosixPath(m).suffix.lower() in dp.IMAGE_EXTENSIONS:
            idx[PurePosixPath(m).name].append(m)
            idx[PurePosixPath(m).stem].append(m)
    return idx


def parse_source(sid: str, src: Source, dims: dict[tuple[str, str], tuple[int, int]]) -> tuple[list, list, list]:
    """Return (image_records, category_rows, unparsed_rows) using format sniffing.
    Formats that are not recognized are reported, never guessed."""
    records, cats, unparsed = [], [], []
    img_idx = _image_index(src)
    jsons = [m for m in src.members if m.lower().endswith(".json")]
    for m in jsons:
        raw = src.read(m)
        kind = sniff_json(raw)
        split = dp.split_from_path(m)
        if kind == "coco":
            recs, c = au.read_coco(raw, sid, split)
            for r in recs:
                hits = img_idx.get(PurePosixPath(r.image_ref).name, [])
                r.image_ref = hits[0] if len(hits) == 1 else r.image_ref
                if len(hits) != 1:
                    r.issues.append("image_not_found" if not hits else "ambiguous_image_match")
                r.issues.append(f"annotation_file:{m}")
            records += recs
            cats += [dict(x, annotation_file=m) for x in c]
        elif kind == "via":
            recs = au.read_via(raw, sid, split=split)
            for r in recs:
                hits = img_idx.get(PurePosixPath(r.image_ref).name, [])
                r.image_ref = hits[0] if len(hits) == 1 else r.image_ref
                if len(hits) != 1:
                    r.issues.append("image_not_found" if not hits else "ambiguous_image_match")
                if r.image_ref in dict.fromkeys(hits) and (sid, r.image_ref) in dims:
                    r.width, r.height = r.width or dims[(sid, r.image_ref)][0], r.height or dims[(sid, r.image_ref)][1]
                for inst in r.instances:  # re-validate bounds once dimensions are known
                    if inst.polygons_px and r.width:
                        inst.issues = au.validate_polygon(inst.polygons_px[0], r.width, r.height)
            records += recs
        else:
            unparsed.append({"source_id": sid, "member": m, "reason": kind})
    yamls = [m for m in src.members if PurePosixPath(m).name in ("data.yaml", "data.yml")]
    names = au.read_yolo_names(src.read(yamls[0])) if yamls else None
    labels = [m for m in src.members if m.lower().endswith(".txt") and "/labels/" in f"/{m}"]
    if labels and names is None:
        unparsed += [{"source_id": sid, "member": m, "reason": "yolo_labels_without_data_yaml"} for m in labels[:1]]
    elif labels:
        cats += [{"source_id": sid, "source_category_id": k, "source_class": v, "annotation_file": yamls[0]} for k, v in names.items()]
        for lm in labels:
            stem = PurePosixPath(lm).stem
            cand = [x for x in img_idx.get(stem, []) if PurePosixPath(x).parent.as_posix().replace("images", "labels")
                    == PurePosixPath(lm).parent.as_posix()]
            if len(cand) != 1:
                unparsed.append({"source_id": sid, "member": lm, "reason": "orphan_label" if not cand else "ambiguous_image"})
                continue
            w, h = dims.get((sid, cand[0]), (None, None))
            if not w:
                unparsed.append({"source_id": sid, "member": lm, "reason": "image_not_decoded"})
                continue
            records.append(au.read_yolo_label(src.read(lm), names, w, h, cand[0], sid, dp.split_from_path(lm)))
        labelled = {r.image_ref for r in records}
        for stem, ms in img_idx.items():
            for x in ms:
                if "/images/" in f"/{x}" and x not in labelled and PurePosixPath(x).stem == stem:
                    unparsed.append({"source_id": sid, "member": x, "reason": "image_without_label"})
    if sid == "severity":
        records += au.read_classification_members(src.members, sid)
    return records, cats, unparsed


def stage03_annotations(ctx: dp.RunContext, sources: dict[str, Source], integrity: pd.DataFrame) -> dict:
    ok = integrity[integrity.decoded == True]  # noqa: E712
    dims = {(r.source_id, r.member): (int(r.width), int(r.height)) for r in ok.itertuples()}
    hashes = {(r.source_id, r.member): r.byte_sha256 for r in ok.itertuples()}
    inst_rows, excl_rows, cat_rows, unparsed_rows, image_rows = [], [], [], [], []
    for sid, src in sources.items():
        recs, cats, unparsed = parse_source(sid, src, dims)
        cat_rows += cats
        unparsed_rows += unparsed
        for r in recs:
            image_rows.append({"source_id": sid, "image_member": r.image_ref, "source_image_id": r.source_image_id,
                               "source_split": r.source_split, "annotation_format": r.annotation_format,
                               "width": r.width, "height": r.height, "byte_sha256": hashes.get((sid, r.image_ref), ""),
                               "instances": len(r.instances), "issues": ";".join(r.issues)})
            for i in r.instances:
                area = au.polygon_area(i.polygons_px[0]) if i.polygons_px else None
                row = {"source_id": sid, "image_member": r.image_ref, "instance_id": i.instance_id,
                       "source_class": i.source_class, "source_category_id": i.source_category_id, "kind": i.kind,
                       "parts": len(i.polygons_px), "area_px": area,
                       "area_norm": (area / (r.width * r.height)) if area and r.width and r.height else None,
                       "vertices": int(sum(len(p) for p in i.polygons_px)), "issues": ";".join(sorted(set(i.issues)))}
                inst_rows.append(row)
                if i.issues:
                    excl_rows.append({k: row[k] for k in ("source_id", "image_member", "instance_id", "source_class", "kind", "issues")})
        ctx.log(f"Stage 03: {sid}: {len(recs)} annotated images, {len(unparsed)} unparsed/orphan items")
    inst = pd.DataFrame(inst_rows)
    ctx.write_csv("Quality_Assurance/Annotation_Validation.csv", pd.DataFrame(image_rows))
    ctx.write_csv("Quality_Assurance/Annotation_Instances.csv", inst)
    ctx.write_csv("Quality_Assurance/Annotation_Exclusions.csv", pd.DataFrame(excl_rows + [dict(r, instance_id="", kind="file") for r in unparsed_rows]))
    task_of = {"cardd": "damage", "backup": "damage", "vehide": "damage", "primary": "parts", "supplement": "parts",
               "hitl": "parts", "syndcar": "parts", "severity": "classification"}
    cw = [au.crosswalk_row(c["source_id"], c["source_class"], str(c["source_category_id"]), task_of.get(c["source_id"], ""))
          for c in {(c["source_id"], c["source_class"]): c for c in cat_rows}.values()]
    if not inst.empty:
        seen = {(c["source_id"], c["source_class"]) for c in cw}
        for (sid, cls), _ in inst.groupby(["source_id", "source_class"]):
            if (sid, cls) not in seen:
                cw.append(au.crosswalk_row(sid, cls, cls, task_of.get(sid, "")))
    ctx.write_csv("Quality_Assurance/Class_Taxonomy_Crosswalk.csv", pd.DataFrame(cw))
    if not inst.empty:
        geo = inst.groupby(["source_id", "source_class", "kind"]).agg(
            instances=("instance_id", "count"), photos=("image_member", "nunique"),
            area_norm_median=("area_norm", "median"), area_norm_p05=("area_norm", lambda s: s.quantile(0.05)),
            small_lt_0p1pct=("area_norm", lambda s: int((s < 0.001).sum())),
            invalid=("issues", lambda s: int((s != "").sum()))).reset_index()
        ctx.write_csv("Quality_Assurance/Mask_Geometry_Summary.csv", geo)
    return {"images": pd.DataFrame(image_rows), "instances": inst, "crosswalk": pd.DataFrame(cw)}


# =========================================================================== stage 04
def load_review_store(root: Path) -> pd.DataFrame:
    p = root / REVIEW_STORE
    if not p.exists():
        return pd.DataFrame(columns=dv.REVIEW_COLUMNS)
    return pd.read_csv(p, dtype=str, keep_default_na=False)


def append_review(root: Path, row: dict) -> None:
    """Append-only persistence for one human decision. Earlier rows are never edited;
    the latest valid row per (task, id, image_sha256) wins."""
    issues = dv.validate_review_row(row)
    if issues:
        raise ValueError(f"Review row rejected: {issues}")
    p = root / REVIEW_STORE
    p.parent.mkdir(parents=True, exist_ok=True)
    new = not p.exists()
    with open(p, "a", encoding="utf-8", newline="") as f:
        import csv
        w = csv.DictWriter(f, fieldnames=dv.REVIEW_COLUMNS, extrasaction="ignore", lineterminator="\n")
        if new:
            w.writeheader()
        w.writerow(row)


def stage04_sedan_scope(ctx: dp.RunContext, candidates: pd.DataFrame, reviews: pd.DataFrame,
                        triage: pd.DataFrame | None = None) -> pd.DataFrame:
    """candidates: task, id, split, group, image_sha256 (+ label_sha256). Triage lanes are
    attached for ordering only."""
    q = candidates.copy()
    if triage is not None and not triage.empty:
        t = triage.drop_duplicates("byte_sha256")[["byte_sha256", "lane", "body_type"]].rename(
            columns={"byte_sha256": "image_sha256", "lane": "triage_lane", "body_type": "triage_body_type"})
        q = q.merge(t, on="image_sha256", how="left")
    q["triage_lane"] = q.get("triage_lane", pd.Series(index=q.index, dtype=str)).fillna("unscored")
    latest = {}
    if not reviews.empty:
        for r in reviews.to_dict("records"):
            latest[(r["task"], r["id"], r["image_sha256"])] = r
    status, review_issue = [], []
    for r in q.itertuples():
        rv = latest.get((r.task, r.id, r.image_sha256))
        status.append(dv.scope_status(rv))
        review_issue.append(";".join(dv.validate_review_row(rv, r.image_sha256)) if rv else "no_human_review")
    q["scope_status"] = status
    q["review_issues"] = review_issue
    lane_order = {"likely_sedan": 0, "ambiguous": 1, "unscored": 2, "likely_out_of_scope": 3}
    q["review_priority"] = q.triage_lane.map(lane_order).fillna(2).astype(int)
    q = q.sort_values(["review_priority", "task", "split", "id"]).reset_index(drop=True)
    ctx.write_csv("Review_Queues/Sedan_Review_Queue.csv", q)
    sel = q[q.scope_status == "verified_sedan"]
    ctx.write_csv("Review_Queues/Sedan_Selection_Manifest.csv", sel)
    ctx.write_csv("Review_Queues/Vehicle_Scope_Distribution.csv",
                  q.groupby(["task", "scope_status"]).size().unstack(fill_value=0).reindex(columns=list(dv.SCOPE_STATUSES), fill_value=0).reset_index())
    ctx.write_csv("Review_Queues/Retained_Images_By_Source.csv",
                  q.groupby("task").agg(candidates=("id", "count"), verified_sedan=("scope_status", lambda s: int((s == "verified_sedan").sum()))).reset_index())
    ctx.log(f"Stage 04: {len(q)} candidates; {len(sel)} verified sedan records")
    return q


# =========================================================================== stage 05
def stage05_duplicates(ctx: dp.RunContext, rows: pd.DataFrame, confirmed_pairs=(), phash_distance: int = 6) -> pd.DataFrame:
    """rows: key, id, source_id, split, byte_sha256, pixel_sha256, group(optional), phash(optional)."""
    recs = rows.to_dict("records")
    comp = dv.duplicate_components(recs, confirmed_pairs)
    rows = rows.assign(component=rows.key.map(comp))
    pairs = []
    for f in ("byte_sha256", "pixel_sha256"):
        for v, g in rows[rows[f].astype(bool)].groupby(f):
            if len(g) > 1:
                k = sorted(g.key)
                pairs += [{"identity_field": f, "identity_value": v, "key_a": k[0], "key_b": x} for x in k[1:]]
    ctx.write_csv("Quality_Assurance/Duplicate_Image_Pairs.csv", pd.DataFrame(pairs, columns=["identity_field", "identity_value", "key_a", "key_b"]))
    if "phash" in rows and rows.phash.astype(bool).any():
        items = [(r.key, r.phash) for r in rows.itertuples() if r.phash]
        near = dv.near_duplicate_pairs(items, phash_distance)
        same = {(a, b) for a, b in zip(rows.key, rows.component)}
        cmap = dict(zip(rows.key, rows.component))
        near_rows = [{"key_a": a, "key_b": b, "phash_distance": d, "already_same_component": cmap[a] == cmap[b],
                      "review_decision": "", "reviewer": ""} for a, b, d in near if cmap.get(a) != cmap.get(b)]
        ctx.write_csv("Review_Queues/Perceptual_Match_Queue.csv", pd.DataFrame(near_rows, columns=["key_a", "key_b", "phash_distance", "already_same_component", "review_decision", "reviewer"]))
    cs = rows.groupby("component").agg(sources=("source_id", lambda s: ";".join(sorted(set(s)))),
                                       n_sources=("source_id", "nunique"), members=("key", "count")).reset_index()
    ctx.write_csv("Quality_Assurance/Duplicate_Components.csv", rows[["key", "id", "source_id", "split", "component"]])
    ctx.write_csv("Quality_Assurance/Cross_Source_Overlap.csv", cs[cs.n_sources > 1])
    leaks = dv.split_leakage(rows.to_dict("records"), identity_fields=("byte_sha256", "pixel_sha256", "group", "component"))
    ctx.write_csv("Quality_Assurance/Cross_Split_Leakage.csv", pd.DataFrame(leaks, columns=["identity_field", "identity_value", "splits", "records"]))
    ctx.log(f"Stage 05: {rows.component.nunique()} components; {len(leaks)} cross-split identity values")
    return rows


# =========================================================================== stage 07
def stage07_split_integrity(ctx: dp.RunContext, task: str, rows: pd.DataFrame) -> dict:
    """Preserve original splits; hold out conflicting groups instead of moving them."""
    leaks = dv.split_leakage(rows.to_dict("records"), identity_fields=tuple(f for f in ("byte_sha256", "pixel_sha256", "group", "component") if f in rows))
    conflict_ids = set()
    for l in leaks:
        conflict_ids |= set(l["records"].split(";"))
    clean = rows[~rows.id.isin(conflict_ids)]
    held = rows[rows.id.isin(conflict_ids)]
    counts = clean.split.value_counts().reindex(list(dp.SPLITS), fill_value=0)
    result = {"task": task, "records_in": len(rows), "records_clean": len(clean), "held_for_conflict": len(held),
              "split_counts": counts.to_dict(), "split_ratio": {k: round(v / max(len(clean), 1), 4) for k, v in counts.items()},
              "leaking_identity_values": len(leaks), "leakage_free_after_holdout": not dv.split_leakage(clean.to_dict("records"))}
    return {"summary": result, "clean": clean, "held": held, "leaks": leaks}


# =========================================================================== stage 11
SAUDI_FIELDS = ["photo_id", "relative_path", "vehicle_group", "incident_group", "city", "capture_date", "body_type",
                "damage_status", "view", "privacy_masked", "independent_split", "annotation_status", "reviewer", "notes"]


def stage11_saudi(ctx: dp.RunContext, saudi_dir: Path, archived_hashes: set[str]) -> dict:
    photos = [p for p in saudi_dir.rglob("*") if p.is_file() and p.suffix.lower() in dp.IMAGE_EXTENSIONS] if saudi_dir.exists() else []
    rows, overlap = [], []
    for i, p in enumerate(sorted(photos)):
        raw = p.read_bytes()
        info = dv.decode_image(raw, p.name)
        h = info["byte_sha256"]
        rows.append({"photo_id": f"SA{i + 1:04d}", "relative_path": str(p.relative_to(saudi_dir)).replace("\\", "/"),
                     **{f: "" for f in SAUDI_FIELDS[2:]}, "annotation_status": "not_started", "byte_sha256": h,
                     "decoded": info["decoded"]})
        overlap.append({"photo_id": rows[-1]["photo_id"], "byte_sha256": h, "matches_archived_source": h in archived_hashes})
    ctx.write_csv("Independent_Test_Data/Saudi_Test_Manifest.csv", rows, columns=SAUDI_FIELDS + ["byte_sha256", "decoded"])
    ctx.write_csv("Independent_Test_Data/Saudi_Holdout_Overlap_Check.csv", overlap, columns=["photo_id", "byte_sha256", "matches_archived_source"])
    return {"photos_present": len(rows), "overlaps": sum(o["matches_archived_source"] for o in overlap)}


# =========================================================================== stage 13
def dataset_card(name: str, run_id: str, class_names: list[str], manifest: pd.DataFrame, balanced: bool) -> str:
    base = manifest[~manifest.is_repeat.astype(bool)]
    per_split = base.groupby("split").agg(photos=("source_photo_id", "nunique"), instances=("instances", "sum"))
    per_split = per_split.reindex(list(dp.SPLITS), fill_value=0)
    lines = [f"# {name}", "", f"AI Plus Group 17 - Data Engineering | run `{run_id}`", "",
             "Scope: sedans only. Every record passed a recorded human sedan review (body type, identity evidence, "
             "mask correctness, label completeness, orientation) and the technical checks of this run.", "",
             "| split | unique photos | mask instances |", "|---|---:|---:|"]
    lines += [f"| {s} | {int(r.photos)} | {int(r.instances)} |" for s, r in per_split.iterrows()]
    lines += ["", "Class order (`data.yaml`): " + ", ".join(f"{i}={c}" for i, c in enumerate(class_names)), ""]
    if balanced:
        rep = manifest[manifest.is_repeat.astype(bool)]
        lines += [f"Training repeats: {len(rep)} extra exposures of {rep.source_photo_id.nunique()} training photos. "
                  "Repeats are not independent photos. Validation and test are identical to the baseline export.", ""]
    lines += ["Labels are YOLO polygon rows `class_id x1 y1 ... xn yn`, normalized to the stored pixel grid of each "
              "unchanged source image. Normalized mask area is a proxy for visible surface damage, not a physical measurement.",
              "", "Source-use permissions must be confirmed before sharing outside the project team."]
    return "\n".join(lines) + "\n"


def stage13_export(ctx: dp.RunContext, task: str, selected: pd.DataFrame, read_member, class_names: list[str],
                   balanced: bool = False, max_extra: int = 1200, repeat_cap: int = 3) -> dict:
    """Export one YOLO dataset from verified records only.

    ``selected`` rows need: id, split, group, archive, image_member, label_member, scope_status.
    ``read_member(archive, member) -> bytes``. Labels must already be canonical YOLO polygons
    in ``class_names`` order (historical candidate archives satisfy this; re-checked on export)."""
    name = {"damage": "Damage_Sedan_Baseline", "parts": "Parts_Sedan_Baseline"}[task]
    if balanced:
        name = "Damage_Sedan_Balanced_Train"
    if ctx.allow_replace:
        for rel in (f"Processed_Datasets/{name}", f"Processed_Datasets/{name}.zip"):
            ctx.supersede(rel)
    if (selected.scope_status != "verified_sedan").any():
        raise ValueError("Export input contains records without verified sedan status")
    if selected.empty:
        ctx.log(f"Stage 13: {name}: no verified sedan records; export not created")
        return {"dataset": name, "status": "not_created_no_verified_records", "files": 0}
    records = []
    for r in selected.itertuples():
        rows = [ln for ln in read_member(r.archive, r.label_member).decode("utf-8").splitlines() if ln.strip()]
        records.append({"id": r.id, "split": r.split, "group": r.group, "image_name": r.image_member,
                        "image_ref": (r.archive, r.image_member), "label_rows": rows})
    plan = None
    if balanced:
        train = [{"id": x["id"], "split": "train", "classes": [class_names[int(l.split()[0])] for l in x["label_rows"]]}
                 for x in records if x["split"] == "train"]
        plan = de.capped_repeat_plan(train, class_names, max_extra=max_extra, repeat_cap=repeat_cap, seed=ctx.seed)
        ctx.write_csv("Processed_Datasets/Training_Sampling_Manifest.csv", plan,
                      columns=["source_photo_id", "extra_exposures", "repeat_index", "exposure_id"])
        ctx.write_csv("Processed_Datasets/Training_Exposure_Summary.csv", de.exposure_summary(train, plan, class_names))
    out_dir = ctx.run_dir / "Processed_Datasets" / name
    res = de.export_yolo_dataset(records, out_dir, class_names, repeat_plan=plan,
                                 read_image=lambda ref: read_member(*ref))
    man = pd.DataFrame(res["manifest"])
    man.to_csv(out_dir / ("training_repeat_manifest.csv" if balanced else "dataset_manifest.csv"), index=False)
    # The card is written before zipping so it ships inside the archive.
    (out_dir / "dataset_card.md").write_text(dataset_card(name, ctx.run_id, class_names, man, balanced), encoding="utf-8")
    zip_path = ctx.run_dir / "Processed_Datasets" / f"{name}.zip"
    zsha = de.zip_directory(out_dir, zip_path)
    val = de.validate_yolo_zip(zip_path, class_names, res["manifest"])
    ctx.log(f"Stage 13: {name}: {len(man)} files, status {val['status']}, sha256 {zsha[:12]}")
    return {"dataset": name, "status": val["status"], "files": len(man), "zip_sha256": zsha, "validation": val,
            "manifest": res["manifest"]}
