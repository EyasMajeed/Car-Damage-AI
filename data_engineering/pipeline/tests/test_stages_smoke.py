"""End-to-end smoke test of the stage functions on an artificial project tree."""
import json
import sys
import zipfile
from pathlib import Path

import pandas as pd
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_pipeline as dp  # noqa: E402
import dataset_validation as dv  # noqa: E402
import stages  # noqa: E402
from dataset_export import evaluation_partitions_identical  # noqa: E402
from test_pipeline import jpeg_bytes  # noqa: E402


@pytest.fixture()
def project(tmp_path):
    raw = tmp_path / stages.RAW_DIR
    (raw / "CarDD_release" / "annotations").mkdir(parents=True)
    imgs = {}
    for i in range(4):
        imgs[f"img{i}.jpg"] = jpeg_bytes(seed=i)
        (raw / "CarDD_release" / f"img{i}.jpg").write_bytes(imgs[f"img{i}.jpg"])
    coco = {"images": [{"id": i, "file_name": f"img{i}.jpg", "width": 320, "height": 240} for i in range(4)],
            "categories": [{"id": 1, "name": "dent"}, {"id": 2, "name": "scratch"}],
            "annotations": [{"id": 100 + i, "image_id": i, "category_id": 1 + i % 2,
                             "segmentation": [[10, 10, 100, 10, 100, 100]]} for i in range(4)]}
    (raw / "CarDD_release" / "annotations" / "instances_train2017.json").write_text(json.dumps(coco))
    with zipfile.ZipFile(raw / "carparts-seg.zip", "w") as z:
        z.writestr("carparts/data.yaml", "names: [rear_bumper, front_door]\n")
        z.writestr("carparts/train/images/p0.jpg", jpeg_bytes(seed=10))
        z.writestr("carparts/train/labels/p0.txt", "1 0.1 0.1 0.5 0.1 0.5 0.5\n")
        z.writestr("carparts/train/images/dup.jpg", imgs["img0.jpg"])  # exact cross-source duplicate
        z.writestr("carparts/train/labels/dup.txt", "0 0.1 0.1 0.5 0.1 0.5 0.5\n")
    (tmp_path / "04_Independent_Test_Data").mkdir()
    (tmp_path / "07_Dataset_Handover").mkdir()
    return tmp_path


def test_stages_end_to_end(project):
    ctx = dp.RunContext.create(project / "07_Dataset_Handover", run_id="20260101T000000Z")
    pre = stages.stage00_preflight(ctx, project, [])
    assert pre["sources_present"]["cardd"] and pre["sources_present"]["primary"]
    inv = stages.stage01_inventory(ctx, project)
    assert (inv.kind == "image").sum() == 6
    srcs = stages.open_sources(project)
    integ = stages.stage02_integrity(ctx, srcs, inv, workers=2)
    assert integ.decoded.all()
    ann = stages.stage03_annotations(ctx, srcs, integ)
    assert set(ann["images"].source_id) == {"cardd", "primary"}
    assert len(ann["instances"]) == 6
    rows = integ.assign(key=integ.source_id + ":" + integ.member, id=integ.source_id + ":" + integ.member,
                        split=integ.member.map(dp.split_from_path).replace("unknown", "train"))
    rows.loc[rows.key == "primary:carparts/train/images/dup.jpg", "split"] = "test"
    stages.stage05_duplicates(ctx, rows[["key", "id", "source_id", "split", "byte_sha256", "pixel_sha256", "phash"]])
    leaks = pd.read_csv(ctx.run_dir / "Quality_Assurance/Cross_Split_Leakage.csv")
    assert len(leaks) >= 1  # the duplicated photo spans train/test across sources

    cand = pd.DataFrame([{"task": "damage", "id": f"img{i}", "split": ["train", "train", "val", "test"][i],
                          "group": f"g{i}", "image_sha256": dp.sha256_bytes(jpeg_bytes(seed=i))} for i in range(4)])
    q = stages.stage04_sedan_scope(ctx, cand, stages.load_review_store(project))
    assert (q.scope_status == "unscored").all()
    for i in range(4):
        stages.append_review(project, {
            "task": "damage", "id": f"img{i}", "image_sha256": cand.image_sha256[i], "decision": "retain",
            "body_type": "sedan", "identity_evidence": "full_vehicle_visible", "mask_correct": "true",
            "labels_complete": "true", "orientation_ok": "true", "reviewer": "Reviewer A", "reason": "fixture",
            "reviewed_at_utc": "2026-01-01T00:00:00Z"})
    with pytest.raises(ValueError):
        stages.append_review(project, {"task": "damage", "id": "x", "decision": "retain", "body_type": "sedan"})

    ctx2 = dp.RunContext.create(project / "07_Dataset_Handover", run_id="20260101T000001Z")
    q2 = stages.stage04_sedan_scope(ctx2, cand, stages.load_review_store(project))
    assert (q2.scope_status == "verified_sedan").all()
    sel = q2.assign(archive="x", image_member=[f"img{i}.jpg" for i in range(4)],
                    label_member=[f"img{i}.txt" for i in range(4)])
    store = {f"img{i}.jpg": jpeg_bytes(seed=i) for i in range(4)}
    store.update({f"img{i}.txt": f"{i % 2} 0.1 0.1 0.5 0.1 0.5 0.5\n".encode() for i in range(4)})
    reader = lambda a, m: store[m]  # noqa: E731
    base = stages.stage13_export(ctx2, "damage", sel, reader, dp.DAMAGE_CLASSES)
    bal = stages.stage13_export(ctx2, "damage", sel, reader, dp.DAMAGE_CLASSES, balanced=True, max_extra=4)
    assert base["validation"]["issues"] == []
    assert base["status"] == "partial_candidate"  # 4 of 6 classes have no support
    assert evaluation_partitions_identical(base["manifest"], bal["manifest"])
    with pytest.raises(ValueError):
        stages.stage13_export(ctx2, "parts", q.assign(archive="", image_member="", label_member=""), reader, dp.PARTS_CLASSES)

    sa = stages.stage11_saudi(ctx, project / "04_Independent_Test_Data", set(integ.byte_sha256))
    assert sa["photos_present"] == 0
    assert dv.naming_violations(ctx.run_dir) == []
