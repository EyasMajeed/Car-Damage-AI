"""Regression tests for the data engineering package. Fixtures are small artificial
images and labels built inside a temporary folder; they are never exported as data."""
import io
import json
import sys
import zipfile
from pathlib import Path

import numpy as np
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import annotation_utils as au  # noqa: E402
import data_pipeline as dp  # noqa: E402
import dataset_export as de  # noqa: E402
import dataset_validation as dv  # noqa: E402


def jpeg_bytes(w=320, h=240, color=(120, 60, 30), seed=0, exif_orientation=None):
    rng = np.random.default_rng(seed)
    arr = np.clip(np.full((h, w, 3), color) + rng.normal(0, 25, (h, w, 3)), 0, 255).astype(np.uint8)
    im = Image.fromarray(arr)
    buf = io.BytesIO()
    if exif_orientation:
        ex = Image.Exif()
        ex[274] = exif_orientation
        im.save(buf, "JPEG", exif=ex)
    else:
        im.save(buf, "JPEG", quality=92)
    return buf.getvalue()


# ----------------------------------------------------------------- data_pipeline
def test_class_orders_are_canonical():
    assert dp.DAMAGE_CLASSES == ["dent", "scratch", "crack", "glass_shatter", "lamp_broken", "tire_flat"]
    assert len(dp.PARTS_CLASSES) == 13 and dp.PARTS_CLASSES[10:12] == ["tailgate", "trunk"]
    assert len(dp.SOURCE_FAMILIES) == 8


def test_run_context_refuses_overwrite_and_escape(tmp_path):
    ctx = dp.RunContext.create(tmp_path, run_id="20260101T000000Z")
    ctx.write_csv("Quality_Assurance/a.csv", [{"x": 1}])
    with pytest.raises(FileExistsError):
        ctx.write_csv("Quality_Assurance/a.csv", [{"x": 2}])
    with pytest.raises(PermissionError):
        ctx.write_text("../outside.txt", "no")
    with pytest.raises(FileExistsError):
        dp.RunContext.create(tmp_path, run_id="20260101T000000Z")


def test_rerun_supersedes_instead_of_deleting(tmp_path):
    ctx = dp.RunContext.create(tmp_path, run_id="20260101T000000Z")
    ctx.write_text("Review_Queues/q.csv", "v1")
    ctx.allow_replace = True
    ctx.write_text("Review_Queues/q.csv", "v2")
    assert (ctx.run_dir / "Review_Queues/q.csv").read_text() == "v2"
    old = list((ctx.run_dir / "Execution_Logs/Superseded").rglob("q.csv"))
    assert len(old) == 1 and old[0].read_text() == "v1"


def test_safe_member_and_split_from_path():
    assert dp.safe_member("images/train/a.jpg")
    assert not dp.safe_member("../a.jpg") and not dp.safe_member("/abs.jpg") and not dp.safe_member("c:\\x")
    assert dp.split_from_path("ds/valid/images/a.jpg") == "val"
    assert dp.split_from_path("ds/images/a.jpg") == "unknown"
    assert dp.split_from_path("train/test/a.jpg") == "conflicting"


def test_zip_inventory_counts_and_crc(tmp_path):
    zp = tmp_path / "src.zip"
    with zipfile.ZipFile(zp, "w") as z:
        z.writestr("train/images/a.jpg", jpeg_bytes())
        z.writestr("train/labels/a.txt", "0 0.1 0.1 0.5 0.1 0.5 0.5\n")
        z.writestr("nested.zip", b"PK")
    inv = dp.zip_inventory(zp)
    s = inv["summary"]
    assert s["image_members"] == 1 and s["annotation_members"] == 1 and s["nested_archives"] == 1
    assert s["crc_status"] == "pass" and s["unsafe_members"] == 0


def test_notebook_audit_distinguishes_states(tmp_path):
    nb = {"cells": [{"cell_type": "code", "source": ["x=1"], "execution_count": 1, "outputs": []},
                    {"cell_type": "code", "source": ["y=2"], "execution_count": None, "outputs": []}]}
    p = tmp_path / "n.ipynb"
    p.write_text(json.dumps(nb))
    assert dp.notebook_execution_audit(p)["status"] == "partially_executed"


# ----------------------------------------------------------------- annotation_utils
def test_polygon_validation_cases():
    assert au.validate_polygon([[0, 0], [10, 0], [10, 10]], 20, 20) == []
    assert "fewer_than_three_distinct_vertices" in au.validate_polygon([[0, 0], [0, 0], [1, 1]])
    assert "self_intersection" in au.validate_polygon([[0, 0], [10, 10], [10, 0], [0, 10]], 20, 20)
    assert "normalized_out_of_range" in au.validate_polygon([0, 0, 1.2, 0, 1, 1], normalized=True)
    assert "non_finite_coordinate" in au.validate_polygon([0, 0, np.nan, 0, 1, 1])
    assert "outside_image_bounds" in au.validate_polygon([[0, 0], [50, 0], [50, 50]], 20, 20)


def test_coco_reader_keeps_multipart_crowd_and_boxes_separate():
    coco = {"images": [{"id": 1, "file_name": "a.jpg", "width": 100, "height": 100}],
            "categories": [{"id": 3, "name": "dent"}],
            "annotations": [
                {"id": 10, "image_id": 1, "category_id": 3, "segmentation": [[1, 1, 20, 1, 20, 20]], "bbox": [1, 1, 19, 19]},
                {"id": 11, "image_id": 1, "category_id": 3, "segmentation": [[1, 1, 5, 1, 5, 5], [50, 50, 60, 50, 60, 60]]},
                {"id": 12, "image_id": 1, "category_id": 3, "segmentation": {"counts": "x", "size": [100, 100]}, "iscrowd": 1},
                {"id": 13, "image_id": 1, "category_id": 3, "bbox": [0, 0, 5, 5]},
                {"id": 14, "image_id": 1, "category_id": 99, "segmentation": [[1, 1, 9, 1, 9, 9]]}]}
    recs, cats = au.read_coco(json.dumps(coco), "cardd", "train")
    kinds = [i.kind for i in recs[0].instances]
    assert kinds == ["polygon", "multipolygon", "rle", "bbox", "polygon"]
    assert "crowd_annotation" in recs[0].instances[2].issues
    assert "unknown_category_id" in recs[0].instances[4].issues
    rows, excl = au.to_yolo_rows(recs[0].instances, {"dent": 0}, 100, 100, {"dent": "dent"})
    assert len(rows) == 1  # only the single valid polygon of a known class
    reasons = {e["reason"].split(":")[0] for e in excl}
    assert {"multipart_instance_needs_review", "not_a_mask", "invalid_geometry"} <= reasons or "unmapped_class" in reasons


def test_yolo_reader_flags_boxes_and_bad_ids():
    rec = au.read_yolo_label("0 0.5 0.5 0.2 0.2\n7 0.1 0.1 0.4 0.1 0.4 0.4\n1 0.1 0.1 0.4 0.1 0.4 0.4\n",
                             {0: "dent", 1: "scratch"}, 100, 100, "a.jpg")
    assert rec.instances[0].kind == "bbox" and "bbox_row_not_mask" in rec.instances[0].issues
    assert "class_id_out_of_range" in rec.instances[1].issues
    assert rec.instances[2].issues == []


def test_via_reader_and_vehide_crosswalk_keep_native():
    via = {"x": {"filename": "v.jpg", "regions": [
        {"shape_attributes": {"name": "polygon", "all_points_x": [1, 30, 30], "all_points_y": [1, 1, 30]},
         "region_attributes": {"class": "mop_lom"}}]}}
    recs = au.read_via(json.dumps(via))
    assert recs[0].instances[0].source_class == "mop_lom"
    row = au.crosswalk_row("vehide", "rach", "rach", "damage")
    assert row["native_class"] == "torn_component" and row["canonical_class"] == ""


def test_parts_crosswalk_flags_side_collapse_and_trunk():
    r = au.crosswalk_row("hitl", "front_left_door", "5", "parts")
    assert r["canonical_class"] == "front_door" and r["side_collapsed"]
    assert au.crosswalk_row("primary", "tailgate", "10", "parts")["requires_review"]


# ----------------------------------------------------------------- dataset_validation
def test_decode_detects_corrupt_mismatch_and_exif():
    good = jpeg_bytes()
    assert dv.decode_image(good, "a.jpg")["decoded"]
    assert not dv.decode_image(good[: len(good) // 2], "a.jpg")["decoded"]
    assert "zero_byte_file" in dv.decode_image(b"", "a.jpg")["issues"]
    assert any(i.startswith("extension_content_mismatch") for i in dv.decode_image(good, "a.png")["issues"])
    rot = dv.decode_image(jpeg_bytes(exif_orientation=6), "r.jpg")
    assert rot["exif_orientation"] == 6 and any("exif_orientation_6" in i for i in rot["issues"])


def test_perceptual_hash_matches_reencoded_copy():
    a = jpeg_bytes(seed=1)
    im = Image.open(io.BytesIO(a))
    buf = io.BytesIO()
    im.resize((300, 225)).save(buf, "JPEG", quality=60)
    b = buf.getvalue()
    c = jpeg_bytes(color=(10, 200, 240), seed=9)
    assert dv.hamming(dv.phash(a), dv.phash(b)) <= 6
    pairs = dv.near_duplicate_pairs([("a", dv.phash(a)), ("b", dv.phash(b)), ("c", dv.phash(c))], 6)
    assert ("a", "b") in [(p[0], p[1]) for p in pairs]


def test_quality_flags_mask_like_image():
    arr = np.zeros((100, 100, 3), np.uint8)
    arr[20:60, 20:60] = 255
    buf = io.BytesIO()
    Image.fromarray(arr).save(buf, "PNG")
    assert "mask_like_or_synthetic_flat" in dv.quality_metrics(buf.getvalue())["flags"]


def test_duplicate_components_and_leakage():
    rows = [{"key": "a", "id": "a", "byte_sha256": "h1", "pixel_sha256": "p1", "group": "g1", "split": "train"},
            {"key": "b", "id": "b", "byte_sha256": "h2", "pixel_sha256": "p1", "group": "g2", "split": "test"},
            {"key": "c", "id": "c", "byte_sha256": "h3", "pixel_sha256": "p3", "group": "g3", "split": "val"}]
    comp = dv.duplicate_components(rows)
    assert comp["a"] == comp["b"] != comp["c"]
    for r in rows:
        r["component"] = comp[r["key"]]
    leaks = dv.split_leakage(rows)
    assert {l["identity_field"] for l in leaks} == {"pixel_sha256", "component"}
    with pytest.raises(AssertionError):
        dv.assert_no_leakage(rows)


def test_sedan_gate_requires_complete_human_review():
    assert dv.scope_status(None) == "unscored"
    incomplete = {"decision": "retain", "body_type": "sedan", "reviewer": "", "reviewed_at_utc": ""}
    assert dv.scope_status(incomplete) == "ambiguous"
    full = {"decision": "retain", "body_type": "sedan", "identity_evidence": "full_vehicle_visible",
            "mask_correct": "true", "labels_complete": "true", "orientation_ok": "true",
            "reviewer": "R1", "reviewed_at_utc": "2026-11-18T10:00:00Z", "image_sha256": "x"}
    assert dv.validate_review_row(full, "x") == [] and dv.scope_status(full) == "verified_sedan"
    other = dict(full, decision="exclude", body_type="suv")
    assert dv.scope_status(other) == "verified_other_body"


def test_naming_check_finds_vendor_terms(tmp_path):
    (tmp_path / "ok.md").write_text("# Data card\nNeutral content.")
    bad_word = "gener" + "ated by"
    (tmp_path / "bad.md").write_text(f"Report {bad_word} some tool")
    found = dv.naming_violations(tmp_path)
    assert [f["path"] for f in found] == ["bad.md"]


# ----------------------------------------------------------------- dataset_export
def test_letterbox_and_flip_keep_polygons_aligned():
    m, (nw, nh) = de.letterbox_matrix(1000, 500, 640)
    p = de.apply_matrix(np.array([[0, 0], [1000, 500]]), m)
    assert np.allclose(p, [[0, 160], [640, 480]])
    f = de.apply_matrix(np.array([[10, 5]]), de.hflip_matrix(100))
    assert np.allclose(f, [[90, 5]])
    assert de.flip_class_name("front_left_door") == "front_right_door"
    parts, frac = de.clip_polygon(np.array([[-10, 0], [10, 0], [10, 10], [-10, 10]]), 100, 100)
    assert 0.49 < frac < 0.51 and len(parts) == 1


def test_letterbox_image_matches_matrix():
    im = Image.new("RGB", (200, 100), (255, 0, 0))
    canvas, m = de.letterbox_image(im, 64)
    assert canvas.size == (64, 64)
    x, y = de.apply_matrix(np.array([[100, 50]]), m)[0]
    assert canvas.getpixel((int(x), int(y)))[0] > 200 and canvas.getpixel((32, 2))[0] == 114


def test_balancing_is_train_only_capped_and_deterministic():
    rows = [{"id": f"p{i}", "split": "train", "classes": ["dent"]} for i in range(20)]
    rows += [{"id": "r1", "split": "train", "classes": ["tire_flat"]}, {"id": "r2", "split": "train", "classes": ["crack", "dent"]}]
    plan1 = de.capped_repeat_plan(rows, dp.DAMAGE_CLASSES, max_extra=50, repeat_cap=3)
    plan2 = de.capped_repeat_plan(rows, dp.DAMAGE_CLASSES, max_extra=50, repeat_cap=3)
    assert plan1 == plan2
    per = {}
    for p in plan1:
        per[p["source_photo_id"]] = per.get(p["source_photo_id"], 0) + 1
    assert max(per.values()) <= 3 and "r1" in per
    with pytest.raises(ValueError):
        de.capped_repeat_plan(rows + [{"id": "v", "split": "val", "classes": ["dent"]}], dp.DAMAGE_CLASSES)
    summ = {r["class"]: r for r in de.exposure_summary(rows, plan1, dp.DAMAGE_CLASSES)}
    assert summ["tire_flat"]["unique_train_photos"] == 1 and summ["tire_flat"]["repeat_exposures"] == per["r1"]


def _records():
    recs = []
    for i, split in enumerate(["train", "train", "val", "test"]):
        recs.append({"id": f"img{i}", "split": split, "image_name": f"img{i}.jpg", "image_bytes": jpeg_bytes(seed=i),
                     "label_rows": [f"{i % 2} 0.1 0.1 0.6 0.1 0.6 0.6"], "group": f"g{i}"})
    return recs


def test_export_and_zip_validation_roundtrip(tmp_path):
    names = ["dent", "scratch"]
    recs = _records()
    plan = de.capped_repeat_plan([{"id": r["id"], "split": "train", "classes": [names[int(r["label_rows"][0][0])]]}
                                  for r in recs if r["split"] == "train"], names, max_extra=2, repeat_cap=1)
    base = de.export_yolo_dataset(recs, tmp_path / "base", names)
    bal = de.export_yolo_dataset(recs, tmp_path / "bal", names, repeat_plan=plan)
    assert de.evaluation_partitions_identical(base["manifest"], bal["manifest"])
    de.zip_directory(tmp_path / "base", tmp_path / "base.zip")
    res = de.validate_yolo_zip(tmp_path / "base.zip", names, base["manifest"])
    assert res["issues"] == [] and res["status"] == "pass"
    # wrong class order must fail
    res2 = de.validate_yolo_zip(tmp_path / "base.zip", ["scratch", "dent"], base["manifest"])
    assert "data_yaml_class_order_mismatch" in res2["issues"]


def test_export_rejects_out_of_range_class(tmp_path):
    recs = _records()
    recs[0]["label_rows"] = ["5 0.1 0.1 0.6 0.1 0.6 0.6"]
    with pytest.raises(ValueError):
        de.export_yolo_dataset(recs, tmp_path / "x", ["dent", "scratch"])


def test_association_rows_and_schema():
    damages = [{"instance_id": "d1", "class": "dent", "polygons_px": [np.array([[10, 10], [30, 10], [30, 30], [10, 30]])]},
               {"instance_id": "d2", "class": "scratch", "polygons_px": [np.array([[80, 80], [90, 80], [90, 90]])]}]
    parts = [{"instance_id": "p1", "class": "front_door", "polygons_px": [np.array([[0, 0], [20, 0], [20, 40], [0, 40]])]},
             {"instance_id": "p2", "class": "front_bumper", "polygons_px": [np.array([[20, 0], [60, 0], [60, 40], [20, 40]])]}]
    rows = de.associate_masks("artificial_1", 100, 100, damages, parts)
    d1 = [r for r in rows if r["damage_instance_id"] == "d1"]
    assert len(d1) == 2 and all(r["multiple_links"] for r in d1)
    assert [r for r in rows if r["damage_instance_id"] == "d2"][0]["assignment_status"] == "unassigned"
    assert de.validate_association({"schema_version": "1.0", "records": rows}) == []
    bad = dict(rows[0], intersection_over_damage=1.5)
    assert de.validate_association({"schema_version": "1.0", "records": [bad]})
