import io
import os
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))  # so `import main` works

from api import routes  # noqa: E402
from main import app  # noqa: E402
from services import ai_service  # noqa: E402


@pytest.fixture
def client(tmp_path, monkeypatch):
    monkeypatch.setattr(routes, "STORAGE_DIR", tmp_path)  # keep test images out of the real temp folder
    return TestClient(app)


def make_image(fmt="JPEG"):
    buf = io.BytesIO()
    Image.new("RGB", (400, 300), "gray").save(buf, format=fmt)
    return buf.getvalue()


def upload(client, data, name="car.jpg", content_type="image/jpeg"):
    return client.post("/api/analyze", files={"file": (name, data, content_type)})


def test_health(client):
    r = client.get("/health")
    assert r.status_code == 200
    assert r.json() == {"status": "ok"}


def test_analyze_and_get_image(client):
    r = upload(client, make_image())
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "completed"
    assert body["image_url"] == f"/api/results/{body['id']}/image"
    assert isinstance(body["processing_ms"], int)
    for d in body["damages"]:
        assert {"type", "part", "confidence", "area_percent", "needs_inspection"} <= set(d)
        assert d["confidence"] >= 0.25
    assert "costs" in body and "total_min_sar" in body

    img = client.get(body["image_url"])
    assert img.status_code == 200
    assert img.headers["content-type"] == "image/jpeg"


def test_analyze_accepts_png(client):
    r = upload(client, make_image("PNG"), "car.png", "image/png")
    assert r.status_code == 200


def test_wrong_file_type(client):
    r = upload(client, b"hello", "notes.txt", "text/plain")
    assert r.status_code == 415
    assert r.json()["error"]["code"] == "invalid_file_type"


def test_file_too_large(client, monkeypatch):
    monkeypatch.setattr(routes, "MAX_UPLOAD_MB", 0.001)  # ~1 KB limit
    r = upload(client, make_image())
    assert r.status_code == 413
    assert r.json()["error"]["code"] == "file_too_large"


def test_unreadable_image(client):
    r = upload(client, b"this is not an image")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == "unreadable_image"


def test_unknown_result_image(client):
    assert client.get("/api/results/not-a-uuid/image").status_code == 404
    assert client.get("/api/results/6f1c2d0e-3b1a-4c55-9d7e-0a1b2c3d4e5f/image").status_code == 404


def test_confidence_rule():
    raw = [
        {"type": "dent", "part": "hood", "confidence": 0.20, "area_percent": 1, "box": [0, 0, 1, 1]},
        {"type": "scratch", "part": "hood", "confidence": 0.30, "area_percent": 1, "box": [0, 0, 1, 1]},
        {"type": "crack", "part": "hood", "confidence": 0.80, "area_percent": 1, "box": [0, 0, 1, 1]},
    ]
    kept = ai_service.apply_confidence_rule(raw)
    assert [d["type"] for d in kept] == ["scratch", "crack"]  # 0.20 dropped
    assert [d["needs_inspection"] for d in kept] == [True, False]


def test_warning_when_nothing_detected(client, monkeypatch):
    monkeypatch.setattr(ai_service, "run_inference", lambda image: [])
    body = upload(client, make_image()).json()
    assert body["damages"] == []
    assert body["warnings"] and "clearer" in body["warnings"][0]


def test_old_files_are_deleted(client, tmp_path):
    body = upload(client, make_image()).json()
    assert any(tmp_path.iterdir())
    old = time.time() - 11 * 60  # 11 minutes ago
    for f in tmp_path.iterdir():
        os.utime(f, (old, old))
    routes.cleanup_expired_files()
    assert not any(tmp_path.iterdir())
    assert client.get(body["image_url"]).status_code == 404


def fake_detection(damage_id, part_id, part, kind, percent, conf=0.9):
    return {"damage_id": damage_id, "part_id": part_id, "type": kind, "part": part,
            "confidence": conf, "area_percent": 1.0, "unique_affected_percent": percent,
            "affected_part_percent": percent, "box": [0, 0, 1, 1], "polygon": [], "part_polygon": []}


def test_each_part_is_priced_once():
    damages = ai_service.apply_confidence_rule([
        fake_detection(1, 1, "front_bumper", "dent", 12),
        fake_detection(2, 1, "front_bumper", "scratch", 12),
        fake_detection(3, 2, "hood", "scratch", 10),
    ])
    costs = ai_service.estimate_costs(damages)
    assert sorted(c["part"] for c in costs) == ["front_bumper", "hood"]
    bumper = next(c for c in costs if c["part"] == "front_bumper")
    assert bumper["damage_ids"] == [1, 2]
    assert ai_service.cost_totals(costs) == (sum(c["min_sar"] for c in costs), sum(c["max_sar"] for c in costs))


def test_unknown_part_is_not_priced():
    damages = ai_service.apply_confidence_rule([fake_detection(1, None, "unknown", "dent", None)])
    assert ai_service.estimate_costs(damages) == []
    assert ai_service.cost_totals([]) == (None, None)


def test_costs_in_api_response(client, monkeypatch):
    monkeypatch.setattr(ai_service, "run_inference",
                        lambda image: [fake_detection(1, 1, "front_bumper", "dent", 12)])
    body = upload(client, make_image()).json()
    assert body["costs"][0]["part"] == "front_bumper"
    assert body["costs"][0]["severity"] == "minor"
    assert body["total_min_sar"] == body["costs"][0]["min_sar"]
