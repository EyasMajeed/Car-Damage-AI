"""Body-type suggestions for the human sedan review (assistance only, never a decision).

AI Plus Group 17 - Data Engineering.

An image-text embedding model (CLIP ViT-B/32, LAION-2B weights) turns every queue photo into a vector. A small
logistic-regression classifier is trained on the human decisions already in the review store and predicts which review
key a person would press. Five-fold cross-validation on those human decisions measures the accuracy; for each key the
smallest confidence threshold whose cross-validated precision reaches the target is stored, and a suggestion is only
pre-selected in the review tool above that threshold. Keys with too few human examples are never pre-selected.

Outputs (new UTC folder, nothing overwritten):
  07_Dataset_Handover/Sedan_Review_AI_Suggestions/<UTC>/Body_Type_Suggestions.csv
  07_Dataset_Handover/Sedan_Review_AI_Suggestions/<UTC>/Suggester_Validation.json
  07_Dataset_Handover/Sedan_Review_AI_Suggestions/<UTC>/Suggester_Validation_Per_Key.csv
Embedding cache (reused by later runs): 00_Data_Engineering_Workspace/Embedding_Cache/

A suggestion is not a review decision: `verified_sedan` still comes only from a person pressing a key in the review tool.
Usage:  python body_type_suggester.py [--root PROJECT_ROOT]
"""
from __future__ import annotations

import argparse
import io
import json
import os
import sys
import time
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import sedan_review_app as app  # noqa: E402
import stages  # noqa: E402

MODEL_ID = "laion/CLIP-ViT-B-32-laion2B-s34B-b79K"
EMBED_TAG = "clip_vit_b32_laion2b"
MIN_EXAMPLES = 15            # keys with fewer human examples are never pre-selected
PRECISION_TARGET = {"1": 0.97}  # sedan: stricter, a wrong sedan costs most
DEFAULT_PRECISION = 0.95
MIN_SUPPORT_AT_THRESHOLD = 10
SUGGESTIONS_DIR = "07_Dataset_Handover/Sedan_Review_AI_Suggestions"
PROMPTS = {  # zero-shot text anchors, appended as extra features
    "sedan": "a photo of a sedan car", "suv": "a photo of an SUV", "pickup": "a photo of a pickup truck",
    "van": "a photo of a van", "hatchback": "a photo of a hatchback car", "coupe": "a photo of a coupe sports car",
    "wagon": "a photo of a station wagon", "closeup": "a close-up photo of a damaged part of a car",
    "nonvehicle": "a photo that does not show a car",
}


def key_of_review(rv: dict) -> str | None:
    """Map a stored human decision back to the key that produced it."""
    for k, (_, decision, body, ident, _) in app.KEYS.items():
        if rv["decision"] == decision and rv["body_type"] == body and rv["identity_evidence"] == ident:
            return k
    return None


def embed(root: Path, q: pd.DataFrame, cache_path: Path, batch: int = 32) -> dict[str, np.ndarray]:
    import torch
    from PIL import Image
    from transformers import CLIPModel, CLIPProcessor

    cache: dict[str, np.ndarray] = {}
    if cache_path.exists():
        z = np.load(cache_path)
        cache = {k: z[k] for k in z.files}
    todo = q[~q.image_sha256.isin(cache)].drop_duplicates("image_sha256")
    print(f"embeddings: {len(cache)} cached, {len(todo)} to compute", flush=True)
    model = CLIPModel.from_pretrained(MODEL_ID).eval()
    proc = CLIPProcessor.from_pretrained(MODEL_ID)
    torch.set_num_threads(max(1, (os.cpu_count() or 2) - 1))
    with torch.no_grad():
        t = proc(text=list(PROMPTS.values()), return_tensors="pt", padding=True)
        text = model.get_text_features(**t)
        text = (text / text.norm(dim=-1, keepdim=True)).numpy()
    zips: dict[str, zipfile.ZipFile] = {}
    rows = list(todo.itertuples())
    t0 = time.time()
    for i in range(0, len(rows), batch):
        chunk = rows[i:i + batch]
        ims = []
        for r in chunk:
            z = zips.get(r.archive) or zips.setdefault(r.archive, zipfile.ZipFile(root / r.archive))
            im = Image.open(io.BytesIO(z.read(r.image_member))).convert("RGB")
            im.thumbnail((448, 448))
            ims.append(im)
        with torch.no_grad():
            f = model.get_image_features(**proc(images=ims, return_tensors="pt"))
            f = (f / f.norm(dim=-1, keepdim=True)).numpy()
        for r, v in zip(chunk, f):
            cache[r.image_sha256] = v.astype(np.float32)
        done = i + len(chunk)
        if done % (batch * 10) == 0 or done == len(rows):
            rate = done / max(1e-6, time.time() - t0)
            print(f"  {done}/{len(rows)} photos, {rate:.1f}/s, about {(len(rows) - done) / max(rate, 1e-6) / 60:.1f} min left",
                  flush=True)
            cache_path.parent.mkdir(parents=True, exist_ok=True)
            np.savez(cache_path, **cache)
    cache["__text__"] = text
    return cache


def thresholds(y: np.ndarray, proba: np.ndarray, classes: list[str]) -> tuple[dict, list[dict]]:
    pred = np.array(classes)[proba.argmax(1)]
    conf = proba.max(1)
    out, rows = {}, []
    for c in classes:
        n_true = int((y == c).sum())
        target = PRECISION_TARGET.get(c, DEFAULT_PRECISION)
        best = None
        if n_true >= MIN_EXAMPLES:
            for t in np.arange(0.50, 0.995, 0.01):
                sel = (pred == c) & (conf >= t)
                if sel.sum() < MIN_SUPPORT_AT_THRESHOLD:
                    break
                prec = (y[sel] == c).mean()
                if prec >= target:
                    best = (round(float(t), 2), float(prec), int(sel.sum()), float(sel.sum() / max(1, n_true)))
                    break
        if best:
            out[c] = best[0]
        rows.append({"key": c, "label": app.KEYS[c][0], "human_examples": n_true, "precision_target": target,
                     "threshold": best[0] if best else "", "cv_precision_at_threshold": round(best[1], 4) if best else "",
                     "preselected_cv": best[2] if best else 0,
                     "coverage_of_key": round(best[3], 4) if best else 0,
                     "preselect": bool(best)})
    return out, rows


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--root", default=str(Path(__file__).resolve().parents[2]))
    a = ap.parse_args(argv)
    root = Path(a.root)
    os.environ.setdefault("HF_HUB_DISABLE_TELEMETRY", "1")
    from sklearn.linear_model import LogisticRegression
    from sklearn.metrics import accuracy_score, classification_report
    from sklearn.model_selection import StratifiedKFold, cross_val_predict

    qp = app.newest_queue(root)
    q = pd.read_csv(qp, dtype=str, keep_default_na=False) if qp is not None else app.queue_from_history(root)
    q = q.fillna("")
    cache = embed(root, q, root / "00_Data_Engineering_Workspace/Embedding_Cache" / f"{EMBED_TAG}.npz")
    text = cache.pop("__text__")
    X_img = np.stack([cache[s] for s in q.image_sha256])
    X = np.hstack([X_img, X_img @ text.T * 10.0])  # embedding + scaled zero-shot similarities

    store = stages.load_review_store(root)
    latest = {}
    for r in store.to_dict("records"):
        latest[(r["task"], r["id"], r["image_sha256"])] = r
    keys = [key_of_review(latest[k]) if k in latest else None for k in zip(q.task, q.id, q.image_sha256)]
    q["human_key"] = [k or "" for k in keys]
    lab = q.human_key.ne("").to_numpy()
    counts = q.loc[lab, "human_key"].value_counts()
    trainable = [k for k in counts.index if counts[k] >= 5]  # cross-validation needs a few of each
    tr = lab & q.human_key.isin(trainable).to_numpy()
    y = q.loc[tr, "human_key"].to_numpy()
    print("human examples per key:", counts.to_dict(), flush=True)

    clf = LogisticRegression(max_iter=3000, C=2.0, class_weight="balanced")
    cv = StratifiedKFold(n_splits=5, shuffle=True, random_state=17)
    proba_cv = cross_val_predict(clf, X[tr], y, cv=cv, method="predict_proba")
    classes = sorted(set(y))
    acc = accuracy_score(y, np.array(classes)[proba_cv.argmax(1)])
    thr, per_key = thresholds(y, proba_cv, classes)
    clf.fit(X[tr], y)
    proba = clf.predict_proba(X)
    proba[np.where(tr)[0]] = proba_cv  # reviewed photos keep their honest out-of-fold prediction

    top = np.array(clf.classes_)[proba.argmax(1)]
    conf = proba.max(1)
    pre = np.array([c in thr and p >= thr[c] for c, p in zip(top, conf)])
    out = q[["task", "id", "split", "image_sha256"]].copy()
    out["suggested_key"] = top
    out["suggested_label"] = [app.KEYS[k][0] for k in top]
    out["confidence"] = conf.round(4)
    out["preselect"] = pre
    out["human_key_at_training"] = q.human_key
    for i, c in enumerate(clf.classes_):
        out[f"p_key_{c}"] = proba[:, i].round(4)

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    od = root / SUGGESTIONS_DIR / stamp
    od.mkdir(parents=True, exist_ok=False)
    out.to_csv(od / "Body_Type_Suggestions.csv", index=False)
    pd.DataFrame(per_key).to_csv(od / "Suggester_Validation_Per_Key.csv", index=False)
    unrev = ~lab
    # Machine labels for photos no person has reviewed. Kept apart from the review store on purpose:
    # they are never review decisions and never make a photo verified_sedan.
    ml = out[unrev].drop(columns=["human_key_at_training"]).copy()
    ml.insert(0, "label_status", "machine_suggestion_not_human_verified")
    ml["meets_precision_threshold"] = ml.pop("preselect")
    ml.to_csv(od / "Unreviewed_Photos_Machine_Labels_NOT_Human_Verified.csv", index=False)
    report = classification_report(y, np.array(classes)[proba_cv.argmax(1)], output_dict=True, zero_division=0)
    summary = {
        "created_utc": stamp, "label": "AI Plus Group 17 - Data Engineering",
        "purpose": "assistance for the human sedan review; suggestions are never review decisions",
        "embedding_model": MODEL_ID, "classifier": "logistic regression, class-balanced, C=2.0",
        "training": {"human_decisions_used": int(tr.sum()), "per_key": {k: int(counts[k]) for k in counts.index},
                     "keys_not_trained_too_few_examples": [k for k in counts.index if k not in trainable]},
        "cross_validation": {"folds": 5, "accuracy_top1": round(float(acc), 4),
                             "per_key": {k: {m: round(v, 4) for m, v in report[k].items()} for k in classes}},
        "preselect_thresholds": thr,
        "unreviewed_photos": int(unrev.sum()),
        "unreviewed_preselected": int((pre & unrev).sum()),
        "unreviewed_preselected_by_key": out[pre & unrev].suggested_key.value_counts().to_dict(),
        "queue": str(qp.relative_to(root)) if qp is not None else "built from historical inputs",
    }
    (od / "Suggester_Validation.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("cross_validation", "preselect_thresholds", "unreviewed_photos",
                                              "unreviewed_preselected", "unreviewed_preselected_by_key")}, indent=1))
    print("written:", od)


if __name__ == "__main__":
    main()
