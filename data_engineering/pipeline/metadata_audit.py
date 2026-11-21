"""Metadata-level execution of the stages that do not need archive bytes.

AI Plus Group 17 - Data Engineering.

Inputs are saved historical manifests (copied read-only from Drive) and a Drive
listing. Outputs go to a new UTC run folder. Stages that need image bytes or human
review are recorded as NOT_EXECUTED or PENDING with the exact next action.

Usage:
    python metadata_audit.py --inputs <folder with manifests> --handover <07_Dataset_Handover folder>
"""
from __future__ import annotations

import argparse
import json
from pathlib import Path

import numpy as np
import pandas as pd

import data_pipeline as dp
import dataset_export as de
import dataset_validation as dv

MPL_STYLE = {"axes.spines.top": False, "axes.spines.right": False, "axes.grid": True, "grid.alpha": 0.3,
             "font.size": 10, "axes.titlesize": 11}
COLORS = {"train": "#1f4e79", "val": "#2a9d8f", "test": "#e9c46a"}


def load_inputs(inp: Path) -> dict:
    read = lambda n: pd.read_csv(inp / n, dtype=str, keep_default_na=False)  # noqa: E731
    return {
        "damage": read("Damage_Baseline_split_provenance.csv"),
        "parts": read("Parts_Baseline_split_provenance.csv"),
        "selection": read("selection_manifest.csv"),
        "mechanical": read("mechanical_audit.csv"),
        "listing": json.loads((inp / "drive_listing.json").read_text(encoding="utf-8")),
        "notebook": inp / "current_notebook.ipynb",
    }


# ------------------------------------------------------------------------- shared builders
SPLIT_PROVENANCE_COLUMNS = ["task", "id", "split", "group", "byte_sha256", "pixel_sha256", "label_sha256",
                            "width", "height", "instances", "image", "label"]
REVIEW_QUEUE_COLUMNS = ["task", "id", "split", "group", "image_sha256", "label_sha256", "image", "label",
                        "triage_lane", "scope_status", "review_issues", "review_priority"]


def build_split_provenance(damage: pd.DataFrame, parts: pd.DataFrame) -> pd.DataFrame:
    """Damage and parts split provenance in one table (input order preserved)."""
    return pd.concat([damage.assign(task="damage"), parts.assign(task="parts")])[SPLIT_PROVENANCE_COLUMNS]


def build_metadata_review_queue(split_manifest: pd.DataFrame) -> pd.DataFrame:
    """Sedan review queue for the metadata run: every record unscored, test first."""
    queue = split_manifest.rename(columns={"byte_sha256": "image_sha256"})
    queue = queue.assign(scope_status="unscored", review_issues="no_human_review", triage_lane="see_historical_screening",
                         review_priority=queue.split.map({"test": 0, "val": 1, "train": 2}))
    queue = queue.sort_values(["review_priority", "task", "id"])
    return queue[REVIEW_QUEUE_COLUMNS]


def draw_metadata_figures(save, damage: pd.DataFrame, parts: pd.DataFrame, integrity: dict,
                          ers: pd.DataFrame, by_src: pd.DataFrame, vs: pd.DataFrame) -> None:
    """The six metadata-level EDA figures. ``save(fig, name, caption)`` persists each one."""
    import matplotlib.pyplot as plt
    plt.rcParams.update(MPL_STYLE)
    frames = {"damage": damage, "parts": parts}
    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
    for ax, task in zip(axes, ("damage", "parts")):
        c = integrity[task]["split_counts"]
        inst = integrity[task]["instances_by_split"]
        x = np.arange(3)
        ax.bar(x - 0.2, [c[s] for s in dp.SPLITS], 0.4, label="photos", color="#1f4e79")
        ax.bar(x + 0.2, [inst[s] for s in dp.SPLITS], 0.4, label="mask instances", color="#2a9d8f")
        ax.set_xticks(x, dp.SPLITS)
        ax.set_title(f"Historical {task} candidate (mixed vehicles)")
        ax.set_ylabel("count")
        for i, s in enumerate(dp.SPLITS):
            ax.text(i - 0.2, c[s], f"{c[s]:,}", ha="center", va="bottom", fontsize=8)
            ax.text(i + 0.2, inst[s], f"{inst[s]:,}", ha="center", va="bottom", fontsize=8)
        ax.legend(frameon=False, fontsize=8)
    save(fig, "Historical_Baseline_Photos_and_Instances_by_Split.png",
         "Unique photos and mask instances per split in the historical baselines (run 20261116T175625054244Z). Not sedan-only.")

    fig, axes = plt.subplots(1, 2, figsize=(10, 3.6))
    for ax, task in zip(axes, ("damage", "parts")):
        df = frames[task]
        ax.hist(df.instances.astype(int), bins=range(1, int(df.instances.astype(int).max()) + 2), color="#1f4e79", edgecolor="white")
        ax.set_title(f"Masks per photo - {task}")
        ax.set_xlabel("mask instances in photo")
        ax.set_ylabel("photos")
    save(fig, "Historical_Masks_per_Photo.png", "Distribution of mask instances per photo (unit: photos).")

    fig, axes = plt.subplots(1, 2, figsize=(10, 3.8))
    for ax, task in zip(axes, ("damage", "parts")):
        df = frames[task]
        w, h = df.width.astype(int), df.height.astype(int)
        ax.scatter(w, h, s=4, alpha=0.3, color="#1f4e79")
        ax.set_xlabel("width (px)")
        ax.set_ylabel("height (px)")
        ax.set_title(f"Image dimensions - {task} (n={len(df):,})")
    save(fig, "Historical_Image_Dimensions.png", "Stored pixel dimensions of each baseline photo (unit: photos).")

    top = ers.groupby("reason_code").records.sum().sort_values().tail(15)
    fig, ax = plt.subplots(figsize=(8, 5))
    ax.barh(top.index, top.values, color="#2a9d8f")
    ax.set_xlabel("records carrying reason (a record can carry several)")
    ax.set_title("Historical exclusion and review reasons (all sources)")
    save(fig, "Historical_Exclusion_Reasons.png", "Reason codes from selection_manifest.csv (run 20261114T215257Z). Counts are records per reason; reasons overlap.")

    fig, ax = plt.subplots(figsize=(8, 3.8))
    bs = by_src.sort_values("records")
    ax.barh(bs.source, bs.records, color="#c9d6e3", label="source records")
    ax.barh(bs.source, bs.selected, color="#1f4e79", label="selected as historical candidate")
    ax.set_xlabel("records")
    ax.set_title("Historical candidate selection by source (mixed vehicles)")
    ax.legend(frameon=False, fontsize=8)
    save(fig, "Historical_Selection_by_Source.png", "Records per source versus records selected into historical candidates.")

    fig, ax = plt.subplots(figsize=(9, 3.8))
    t = vs.set_index("task")[["triage_likely_sedan", "triage_ambiguous", "triage_likely_out_of_scope", "triage_unscored"]]
    left = np.zeros(len(t))
    for col, color in zip(t.columns, ["#2a9d8f", "#e9c46a", "#e76f51", "#c9d6e3"]):
        ax.barh(t.index, t[col], left=left, color=color, label=col.replace("triage_", "").replace("_", " "))
        left += t[col].values
    ax.set_xlabel("candidate configuration records")
    ax.set_title("Automated body-type triage lanes (ordering only; 0 human-verified sedans)")
    ax.legend(frameon=False, fontsize=8, ncol=4, loc="upper center", bbox_to_anchor=(0.5, -0.18))
    save(fig, "Sedan_Triage_Lanes_and_Verification_Status.png",
         "Image-text screening lanes from the historical run. Lanes order review; they are not sedan labels.")


RESTORE_FILES = [
    "Quality_Assurance/Split_Provenance.csv",
    "Review_Queues/Sedan_Review_Queue.csv",
    "EDA/Figures/Historical_Baseline_Photos_and_Instances_by_Split.png",
    "EDA/Figures/Historical_Masks_per_Photo.png",
    "EDA/Figures/Historical_Image_Dimensions.png",
    "EDA/Figures/Historical_Exclusion_Reasons.png",
    "EDA/Figures/Historical_Selection_by_Source.png",
    "EDA/Figures/Sedan_Triage_Lanes_and_Verification_Status.png",
]


def restore_large_artifacts(run_dir, damage_provenance, parts_provenance) -> pd.DataFrame:
    """Rebuild the large files of a metadata run that were not copied to Drive.

    Inputs: the run folder (with its small tables) and the two historical split-provenance
    CSVs. Only missing files are written; existing files are never touched. Each rebuilt file
    is compared with the SHA-256 recorded in Technical_Documentation/Output_File_Index.csv."""
    import io
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt

    run_dir = Path(run_dir)
    read = lambda p: pd.read_csv(p, dtype=str, keep_default_na=False)  # noqa: E731
    damage, parts = read(damage_provenance), read(parts_provenance)
    index = pd.read_csv(run_dir / "Technical_Documentation/Output_File_Index.csv", dtype=str, keep_default_na=False)
    expected = dict(zip(index.relative_path, index.sha256))
    built = {}

    def to_bytes(df):
        buf = io.StringIO()
        df.to_csv(buf, index=False, lineterminator="\n")
        return buf.getvalue().encode("utf-8")

    split_manifest = build_split_provenance(damage, parts)
    built["Quality_Assurance/Split_Provenance.csv"] = to_bytes(split_manifest)
    built["Review_Queues/Sedan_Review_Queue.csv"] = to_bytes(build_metadata_review_queue(split_manifest))

    integrity = json.loads((run_dir / "Quality_Assurance/Split_Integrity.json").read_text(encoding="utf-8"))
    ers = pd.read_csv(run_dir / "EDA/Tables/Historical_Exclusion_Reasons.csv")
    by_src = pd.read_csv(run_dir / "EDA/Tables/Historical_Selection_By_Source.csv")
    vs = pd.read_csv(run_dir / "EDA/Tables/Sedan_Triage_Lanes.csv")

    def save(fig, name, caption):
        buf = io.BytesIO()
        fig.savefig(buf, dpi=130, bbox_inches="tight", format="png")
        plt.close(fig)
        built[f"EDA/Figures/{name}"] = buf.getvalue()

    draw_metadata_figures(save, damage, parts, integrity, ers, by_src, vs)
    rows = []
    for rel in RESTORE_FILES:
        target = run_dir / rel
        data = built[rel]
        sha = dp.sha256_bytes(data)
        if target.exists():
            status = "already_present"
            sha = dp.sha256_file(target)
        else:
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_bytes(data)
            status = "restored"
        rows.append({"file": rel, "status": status, "size_bytes": target.stat().st_size, "sha256": sha,
                     "matches_index": sha == expected.get(rel)})
    return pd.DataFrame(rows)


def run(inp: Path, handover: Path, run_id: str | None = None) -> dp.RunContext:
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    plt.rcParams.update(MPL_STYLE)

    d = load_inputs(inp)
    ctx = dp.RunContext.create(handover, run_id=run_id)
    ctx.log("Execution mode: metadata-level run on saved historical manifests (no archive bytes available)")
    listing = d["listing"]
    gates = []

    # ---------------------------------------------------------------- Stage 00
    env = dp.environment_manifest(handover)
    env["execution_scope"] = "metadata_only_local"
    ctx.write_json("Execution_Logs/Environment_Manifest.json", env)
    inv = pd.DataFrame(listing["files"]).rename(columns={"path": "relative_path", "size": "size_bytes", "mime": "mime_type",
                                                         "id": "drive_file_id", "modified": "modified_utc"})
    inv["artifact_class"] = inv.relative_path.map(dp.classify_artifact)
    inv.loc[inv.mime_type == "folder", "artifact_class"] = "source_folder"
    inv["sha256"] = ""
    inv["hash_status"] = "drive_metadata_only_bytes_not_accessed"
    for name, key in [("Damage_Baseline_split_provenance.csv", "damage"), ("Parts_Baseline_split_provenance.csv", "parts"),
                      ("selection_manifest.csv", "selection"), ("mechanical_audit.csv", "mechanical"),
                      ("current_notebook.ipynb", "nb")]:
        hit = inv.relative_path.str.endswith(name.replace("current_notebook.ipynb", "AI_Plus_Group_17_Data_Engineering.ipynb"))
        inv.loc[hit, "sha256"] = dp.sha256_file(inp / name)
        inv.loc[hit, "hash_status"] = "hashed_from_downloaded_copy"
    ctx.write_csv("Source_Inventory/Drive_File_Inventory.csv", inv)
    nb = dp.notebook_execution_audit(d["notebook"])
    nb["notebook"] = "AI_Plus_Group_17_Data_Engineering.ipynb"
    ctx.write_csv("Source_Inventory/Notebook_Execution_Audit.csv", [nb])
    plan = [
        ("00 Preflight", "new", "Drive listing and downloaded manifests", "metadata executed; byte-level Drive mount pending"),
        ("01 Raw inventory", "blocked", "01_Raw_Dataset_References (8.99 GB of ZIPs)", "member listing, CRC and SHA-256 need Colab Drive mount"),
        ("02 Image integrity", "reuse_partial", "historical split provenance (byte/pixel SHA-256, dims)", "baseline records reused; full decode of all sources pending in Colab"),
        ("03 Annotation QA", "blocked", "source annotation files inside archives", "needs archive bytes"),
        ("04 Sedan scope", "new", "split provenance + Sedan_Finalization_v1 counts", "queue built; human review required (0 decisions on Drive)"),
        ("05 Duplicates/leakage", "reuse_verified", "split provenance hashes + groups", "exact/group leakage re-verified; pHash pass pending in Colab"),
        ("06 Selection", "reuse", "06_Reports_and_Licenses/.../selection_manifest.csv", "historical decisions summarized; sedan filter pending review"),
        ("07 Splits", "reuse_verified", "historical split provenance", "original splits preserved and re-checked"),
        ("08 Preprocessing", "new", "pipeline_config.yaml", "config and transform code delivered; applied at export time"),
        ("09 Balancing", "blocked", "verified sedan train records", "no verified records"),
        ("10 EDA", "new", "metadata tables", "metadata EDA executed; mask-level EDA pending"),
        ("11 Saudi holdout", "new", "04_Independent_Test_Data", "0 photographs present"),
        ("12 Association contract", "new", "schema definition", "schema, artificial example and tests delivered"),
        ("13 YOLO export", "blocked", "verified sedan records", "no verified records; no sedan archive created"),
        ("14 Documentation", "new", "this run", "reports, handover guide and naming check"),
    ]
    ctx.write_csv("Source_Inventory/Stage_Execution_Plan.csv",
                  [{"stage": a, "decision": b, "input_reference": c, "reason": e} for a, b, c, e in plan])
    ctx.write_json("Source_Inventory/Project_Preflight.json", {
        "run_id": ctx.run_id, "drive_project_folder_id": listing["project_folder_id"],
        "byte_level_archive_access": False,
        "byte_level_note": "Drive connector exposes metadata and files <= 10 MB; raw archives (0.01-3.2 GB) require a Colab Drive mount.",
        "historical_runs": dp.HISTORICAL_RUNS, "files_listed": len(inv), "existing_notebook_audit": nb,
        "workspace_files_found": {"START_HERE.md": False, "pipeline_config.yaml": False, "Dataset_Source_Register.csv": False},
        "seed": ctx.seed})
    gates.append(dv.gate_row(1, "PENDING", "Source_Inventory/Drive_File_Inventory.csv",
                             "8/8 archives located by Drive metadata; member listing and SHA-256 not computed",
                             "Run Stage 01 of SIC_Group17_Data_Engineering_Master.ipynb in Colab with Drive mounted"))

    # ---------------------------------------------------------------- source register
    reg = []
    sizes = {r["path"].split("/", 1)[-1]: r for r in listing["files"]}
    for s in dp.SOURCE_FAMILIES:
        meta = sizes.get(s["archive"], {})
        reg.append(dict(s, canonical_path=f"01_Raw_Dataset_References/{s['archive']}", present=bool(meta),
                        drive_file_id=meta.get("id", ""), size_bytes=meta.get("size") or "", archive_sha256="",
                        sha256_status="pending_byte_access"))
    reg_df = pd.DataFrame(reg)
    ctx.write_csv("Source_Inventory/Dataset_Source_Register.csv", reg_df)

    # ---------------------------------------------------------------- historical selection (Stage 06 reuse)
    sel = d["selection"]
    sel["instances_n"] = pd.to_numeric(sel.instances, errors="coerce")
    reasons = sel.assign(reason=sel.reasons.str.split(";")).explode("reason")
    reasons = reasons[reasons.reason != ""]
    reasons["reason_code"] = reasons.reason.str.replace(r":.*", "", regex=True)
    ers = reasons.groupby(["source", "reason_code"]).id.nunique().reset_index(name="records")
    ctx.write_csv("Quality_Assurance/Exclusion_Reason_Summary.csv", ers.sort_values(["source", "records"], ascending=[True, False]))
    by_src = sel.groupby("source").agg(records=("id", "count"), selected=("selected", lambda s: int((s == "True").sum())),
                                       groups=("group", "nunique")).reset_index()
    ctx.write_csv("Quality_Assurance/Historical_Selection_By_Source.csv", by_src)
    multi = sel.groupby("group").split.agg(lambda s: ";".join(sorted(set(s)))).reset_index(name="splits")
    multi = multi[multi.splits.str.contains(";")]
    multi_src = sel[sel.group.isin(multi.group)].groupby("source").group.nunique().reset_index(name="groups_spanning_splits")
    ctx.write_csv("Quality_Assurance/Raw_Group_Split_Conflicts_By_Source.csv", multi_src)

    # ---------------------------------------------------------------- Stage 05/07 on baselines
    integrity = {}
    dims_rows = []
    for task, df in (("damage", d["damage"]), ("parts", d["parts"])):
        df["instances_n"] = df.instances.astype(int)
        df["width_n"], df["height_n"] = df.width.astype(int), df.height.astype(int)
        rows = df.rename(columns={"byte_sha256": "byte_sha256"}).to_dict("records")
        leaks = dv.split_leakage(rows, identity_fields=("byte_sha256", "pixel_sha256", "group"))
        comp = dv.duplicate_components([{"key": r["id"], **r} for r in rows])
        counts = df.split.value_counts().reindex(list(dp.SPLITS), fill_value=0)
        integrity[task] = {
            "records": len(df), "unique_byte_sha256": int(df.byte_sha256.nunique()),
            "unique_pixel_sha256": int(df.pixel_sha256.nunique()), "groups": int(df.group.nunique()),
            "duplicate_components": len(set(comp.values())),
            "split_counts": counts.to_dict(),
            "split_ratio": {k: round(v / len(df), 4) for k, v in counts.items()},
            "instances_by_split": df.groupby("split").instances_n.sum().reindex(list(dp.SPLITS), fill_value=0).to_dict(),
            "instances_total": int(df.instances_n.sum()),
            "cross_split_identity_values": len(leaks), "passed_flag_true": int((df.passed == "True").sum()),
            "class_support_by_split": "pending: requires label files inside candidate archive",
        }
        for s, g in df.groupby("split"):
            dims_rows.append({"task": task, "split": s, "photos": len(g), "instances": int(g.instances_n.sum()),
                              "masks_per_photo_mean": round(g.instances_n.mean(), 3),
                              "masks_per_photo_max": int(g.instances_n.max()),
                              "width_median": int(g.width_n.median()), "height_median": int(g.height_n.median()),
                              "landscape": int((g.width_n > g.height_n).sum()), "portrait": int((g.width_n < g.height_n).sum()),
                              "square": int((g.width_n == g.height_n).sum())})
    cross = dv.cross_task_overlap(d["damage"].to_dict("records"), d["parts"].to_dict("records"), "pixel_sha256")
    cross += dv.cross_task_overlap(d["damage"].to_dict("records"), d["parts"].to_dict("records"), "byte_sha256")
    integrity["damage_vs_parts_overlap"] = {"pixel_sha256": sum(c["identity_field"] == "pixel_sha256" for c in cross),
                                            "byte_sha256": sum(c["identity_field"] == "byte_sha256" for c in cross),
                                            "group": len(set(d["damage"].group) & set(d["parts"].group))}
    integrity["scope_note"] = "Historical mixed-vehicle candidates; not a sedan-only result."
    ctx.write_json("Quality_Assurance/Split_Integrity.json", integrity)
    leak_rows = []
    for task, df in (("damage", d["damage"]), ("parts", d["parts"])):
        for l in dv.split_leakage(df.to_dict("records"), identity_fields=("byte_sha256", "pixel_sha256", "group")):
            leak_rows.append(dict(l, task=task))
    ctx.write_csv("Quality_Assurance/Cross_Split_Leakage.csv", leak_rows,
                  columns=["task", "identity_field", "identity_value", "splits", "records"])
    ctx.write_csv("Quality_Assurance/Cross_Task_Overlap.csv", cross,
                  columns=["identity_field", "identity_value", "task_a_id", "task_a_split", "task_b_id", "task_b_split", "evaluation_conflict"])
    dims = pd.DataFrame(dims_rows)
    ctx.write_csv("EDA/Tables/Baseline_Photos_Instances_By_Split.csv", dims)
    split_manifest = build_split_provenance(d["damage"], d["parts"])
    ctx.write_csv("Quality_Assurance/Split_Provenance.csv", split_manifest)
    gates.append(dv.gate_row(2, "PENDING", "Quality_Assurance/Split_Integrity.json",
                             "Baseline records carry decoded pixel hashes from the historical run; other sources not re-decoded",
                             "Run Stage 02 of SIC_Group17_Data_Engineering_Master.ipynb (full mode) in Colab"))
    gates.append(dv.gate_row(3, "NOT_EXECUTED", "", "No retained sedan records yet; label files not accessed",
                             "Stage 03 in Colab, then re-check after sedan review"))
    gates.append(dv.gate_row(4, "PENDING", "Technical_Documentation/Class_Taxonomy_Crosswalk_Reference.csv",
                             "Canonical orders fixed; per-source category tables need annotation files",
                             "Stage 03 writes Class_Taxonomy_Crosswalk.csv from source categories"))
    gates.append(dv.gate_row(6, "PASS" if not leak_rows else "FAIL", "Quality_Assurance/Split_Integrity.json",
                             "Exact byte, pixel and group identities checked on historical baselines; pHash near-duplicate pass pending",
                             "Run Stage 05 perceptual pass in Colab"))
    gates.append(dv.gate_row(7, "PASS" if not leak_rows and not cross else "FAIL", "Quality_Assurance/Cross_Split_Leakage.csv",
                             f"{len(leak_rows)} cross-split identities; {len(cross)} damage/parts overlaps (exact). Residual vehicle-identity risk remains for close-ups",
                             "Repeat on sedan subset after review"))

    # ---------------------------------------------------------------- Stage 04 queue
    ctx.write_csv("Review_Queues/Sedan_Review_Queue.csv", build_metadata_review_queue(split_manifest))
    ctx.write_csv("Review_Queues/Sedan_Selection_Manifest.csv", [], columns=["task", "id", "split", "group", "image_sha256", "scope_status"])
    ctx.write_csv("Review_Queues/Sedan_Review_Decisions_Template.csv", [], columns=dv.REVIEW_COLUMNS)
    vs = []
    for task, lanes in listing["triage_lanes"].items():
        n = sum(lanes.values())
        vs.append({"task": task, "candidates": n, "verified_sedan": 0, "verified_other_body": 0, "ambiguous": 0, "unscored": n,
                   "triage_likely_sedan": lanes["likely_sedan"], "triage_ambiguous": lanes["ambiguous"],
                   "triage_likely_out_of_scope": lanes["likely_out_of_scope"], "triage_unscored": lanes["unscored"]})
    vs = pd.DataFrame(vs)
    ctx.write_csv("Review_Queues/Vehicle_Scope_Distribution.csv", vs)
    ctx.write_csv("Review_Queues/Retained_Images_By_Source.csv",
                  vs[["task", "candidates", "verified_sedan"]].assign(retained_for_export=0))
    gates.append(dv.gate_row(5, "PENDING", "Review_Queues/Sedan_Review_Queue.csv",
                             "0 human sedan decisions exist on Drive (Sedan_Finalization_v1 shows 0 retained of 20,499)",
                             "Reviewers record decisions in Sedan_Review_Decisions.csv via the Stage 04 review widget in SIC_Group17_Data_Engineering_Master.ipynb"))

    # ---------------------------------------------------------------- Stage 08 / 09 / 13 status
    gates.append(dv.gate_row(8, "NOT_EXECUTED", "", "No verified training records to balance", "Run Stage 09 after review"))
    gates.append(dv.gate_row(9, "NOT_EXECUTED", "", "No exports", "Checked automatically by dataset_export.evaluation_partitions_identical"))
    gates.append(dv.gate_row(10, "NOT_EXECUTED", "", "No sedan exports exist", "Stage 13 re-opens each ZIP via validate_yolo_zip"))
    ctx.write_json("Processed_Datasets/Dataset_Export_Validation.json", {
        "Damage_Sedan_Baseline": "not_created_no_verified_records",
        "Damage_Sedan_Balanced_Train": "not_created_no_verified_records",
        "Parts_Sedan_Baseline": "not_created_no_verified_records",
        "reason": "Sedan scope requires per-record human verification; none recorded.",
        "historical_candidates": "Mixed-vehicle archives from 20261114T215257Z remain private and are not relabelled as sedan-only."})
    ctx.write_csv("Processed_Datasets/Export_Issues.csv", [
        {"dataset": n, "issue": "no verified sedan records", "next_action": "complete Stage 04 review, then rerun the master notebook from Stage 04"}
        for n in ("Damage_Sedan_Baseline", "Damage_Sedan_Balanced_Train", "Parts_Sedan_Baseline")])

    # ---------------------------------------------------------------- Stage 11 Saudi
    saudi_photos = [f for f in listing["files"] if f["path"].startswith("04_Independent_Test_Data/")
                    and Path(f["path"]).suffix.lower() in dp.IMAGE_EXTENSIONS]
    from stages import SAUDI_FIELDS
    ctx.write_csv("Independent_Test_Data/Saudi_Test_Manifest.csv", [], columns=SAUDI_FIELDS + ["byte_sha256", "decoded"])
    ctx.write_csv("Independent_Test_Data/Saudi_Collection_Status.csv", [
        {"item": "damaged_sedan_photos", "requirement_range": "100-200", "earlier_working_allocation": 90, "collected": len(saudi_photos),
         "planning_note": "Workstream requirement (100-200) exceeds the earlier allocation (90); decision needed"},
        {"item": "clean_sedan_photos", "requirement_range": "separate clean negative group", "earlier_working_allocation": 30,
         "collected": 0, "planning_note": "Keep separate from damaged set; target size to be confirmed"}])
    ctx.write_csv("Independent_Test_Data/Saudi_Holdout_Overlap_Check.csv", [], columns=["photo_id", "byte_sha256", "matches_archived_source"])
    gates.append(dv.gate_row(12, "PASS", "Independent_Test_Data/Saudi_Collection_Status.csv",
                             "Inventory counts actual photo files (0) rather than target rows", "Collect photos, rerun Stage 11"))

    # ---------------------------------------------------------------- Stage 12 association contract
    ctx.write_json("Technical_Documentation/Damage_Part_Association_Schema.json", de.ASSOCIATION_SCHEMA)
    sq = lambda x0, y0, x1, y1: [np.array([[x0, y0], [x1, y0], [x1, y1], [x0, y1]])]  # noqa: E731
    example = de.associate_masks("ARTIFICIAL_EXAMPLE_001", 200, 100,
                                 [{"instance_id": "ART_D1", "class": "dent", "polygons_px": sq(40, 20, 80, 60)},
                                  {"instance_id": "ART_D2", "class": "scratch", "polygons_px": sq(150, 80, 160, 90)}],
                                 [{"instance_id": "ART_P1", "class": "front_door", "polygons_px": sq(0, 0, 60, 100)},
                                  {"instance_id": "ART_P2", "class": "front_bumper", "polygons_px": sq(60, 0, 140, 100)}])
    doc = {"schema_version": "1.0", "note": "Artificial values for interface testing only; not observed data.", "records": example}
    assert de.validate_association(doc) == []
    ctx.write_json("Technical_Documentation/Damage_Part_Association_Example.json", doc)
    ctx.write_csv("Review_Queues/Association_Review_Queue.csv", [], columns=de.ASSOCIATION_FIELDS + ["review_decision", "reviewer"])

    # ---------------------------------------------------------------- crosswalk reference
    import annotation_utils as au
    cw = [au.crosswalk_row("vehide", k, k, "damage") for k in au.VEHIDE_NATIVE]
    cw += [au.crosswalk_row("reference", k, k, "parts") for k in list(au.PART_ALIASES) + list(au.SIDE_COLLAPSING)]
    cw += [au.crosswalk_row("reference", k, k, "damage") for k in au.DAMAGE_ALIASES]
    ctx.write_csv("Technical_Documentation/Class_Taxonomy_Crosswalk_Reference.csv", pd.DataFrame(cw))

    # ---------------------------------------------------------------- Stage 10 EDA (metadata level)
    figs = []

    def save(fig, name, caption):
        ctx.save_figure(fig, name)
        plt.close(fig)
        figs.append({"figure": f"EDA/Figures/{name}", "caption": caption})

    draw_metadata_figures(save, d["damage"], d["parts"], integrity, ers, by_src, vs)

    ctx.write_csv("EDA/Tables/Historical_Exclusion_Reasons.csv", ers)
    ctx.write_csv("EDA/Tables/Historical_Selection_By_Source.csv", by_src)
    ctx.write_csv("EDA/Tables/Sedan_Triage_Lanes.csv", vs)
    ctx.write_csv("EDA/Tables/Figure_Index.csv", figs)
    mech = d["mechanical"]
    ctx.write_csv("EDA/Tables/Historical_Mechanical_Audit_Coverage.csv",
                  mech.groupby(["task", "status"]).size().reset_index(name="records_checked"))
    gates.append(dv.gate_row(13, "PASS", "EDA/Tables/Figure_Index.csv",
                             "Every figure is drawn from a saved table in this run; units stated on axes", ""))

    # ---------------------------------------------------------------- gates placeholder (11, 14 set by finalize)
    ctx.write_csv("Quality_Assurance/_gates_partial.csv", gates)
    return ctx


def finalize(ctx: dp.RunContext, extra_allow: tuple = ()) -> list[dict]:
    """Checksums, naming check, gates, run summary. Call after documentation is written."""
    gates = pd.read_csv(ctx.run_dir / "Quality_Assurance/_gates_partial.csv", dtype=str, keep_default_na=False).to_dict("records")
    (ctx.run_dir / "Quality_Assurance/_gates_partial.csv").unlink()
    viol = dv.naming_violations(ctx.run_dir, allow=extra_allow)
    ctx.write_csv("Quality_Assurance/Naming_Standard_Check.csv", viol, columns=["path", "location", "match"])
    gates.append(dv.gate_row(14, "PASS" if not viol else "FAIL", "Quality_Assurance/Naming_Standard_Check.csv",
                             f"{len(viol)} violations in generated files", ""))
    files = sorted(p for p in ctx.run_dir.rglob("*") if p.is_file())
    idx = [{"relative_path": str(p.relative_to(ctx.run_dir)).replace("\\", "/"), "size_bytes": p.stat().st_size,
            "sha256": dp.sha256_file(p)} for p in files]
    gates.append(dv.gate_row(11, "PENDING", "Technical_Documentation/Output_File_Index.csv",
                             "Run outputs checksummed; no dataset archives exist to checksum", "Rerun after Stage 13 exports"))
    gates = sorted(gates, key=lambda g: int(g["gate"]))
    ctx.write_csv("Quality_Assurance/Validation_Checklist.csv", gates)
    ctx.write_csv("Technical_Documentation/Output_File_Index.csv", idx)
    ctx.write_json("Technical_Documentation/Reproducibility_Manifest.json", {
        "run_id": ctx.run_id, "seed": ctx.seed, "environment": "Execution_Logs/Environment_Manifest.json",
        "code": ["data_pipeline.py", "annotation_utils.py", "dataset_validation.py", "dataset_export.py", "stages.py", "metadata_audit.py"],
        "inputs": "historical manifests listed in Source_Inventory/Drive_File_Inventory.csv (hash_status column)",
        "command": "python metadata_audit.py --inputs <manifest folder> --handover <07_Dataset_Handover>"})
    return gates


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--inputs", required=True)
    ap.add_argument("--handover", required=True)
    ap.add_argument("--run-id")
    a = ap.parse_args()
    c = run(Path(a.inputs), Path(a.handover), a.run_id)
    print(finalize(c))
