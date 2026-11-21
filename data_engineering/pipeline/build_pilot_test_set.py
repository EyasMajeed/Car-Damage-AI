"""Real-world pilot test set: about 20 photos from a source neither model trains or tests on.

AI Plus Group 17 - Data Engineering.

Source: HITL "Car parts and car damages" (review-only, never used for training). 441 of its photos carry both part
and damage polygons (its two sub-folders are named the other way round: "Car damages dataset" holds part labels,
"Car parts dataset" holds damage labels; photos are paired by pixel hash).

Rules (fixed before selection, applied by code, seed 17):
  * damage labels limited to classes the damage model knows: Dent -> dent, Scratch -> scratch, Cracked -> crack.
    A photo with any other damage label (Broken part, Paint chip, Flaking, Corrosion, Missing part) is skipped,
    because those regions would be unlabeled for the model and distort mAP. A 'Cracked' region lying at least half
    on glass becomes glass_shatter, at least half on a head- or tail-light becomes lamp_broken (CarDD definitions),
    decided by the source's own part polygons.
  * part labels mapped to the 13 parts classes; HITL classes without a model class (fender, roof, windows ...) ignored.
  * at least 3 mapped part classes, image width at least 500 px.
  * excluded when near-identical (perceptual hash distance <= 10 bits) to any CarDD, Roboflow CarDD copy or
    Carparts-Seg photo, i.e. anything the models could have seen. Also no two pilot photos near-identical.
  * random draw, stratified so dent, scratch and crack each appear where the pool allows.

Output (new UTC folder, nothing overwritten): 04_Independent_Test_Data/Pilot_RealWorld_Test_<UTC>/
Usage: python build_pilot_test_set.py [--n 20]
"""
from __future__ import annotations

import argparse
import ast
import hashlib
import io
import json
import os
import random
import zipfile
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
import pandas as pd
from PIL import Image, ImageDraw

ROOT = Path(os.environ.get("SIC17_PROJECT_ROOT") or Path(__file__).resolve().parents[2])  # project data folder
RUN = ROOT / "07_Dataset_Handover/Data_Engineering_Runs/20261118T050112Z"
HITL_ZIP = ROOT / "01_Raw_Dataset_References/Car parts and car damages dataset.zip"
DAMAGE_NAMES = ["dent", "scratch", "crack", "glass_shatter", "lamp_broken", "tire_flat"]
PARTS_NAMES = ["rear_bumper", "rear_door", "rear_windshield", "taillight", "front_bumper", "front_door", "windshield",
               "headlight", "hood", "mirror", "tailgate", "trunk", "wheel"]
DAMAGE_MAP = {"Dent": "dent", "Scratch": "scratch", "Cracked": "crack"}
DAMAGE_SKIP = {"Broken part", "Paint chip", "Flaking", "Corrosion", "Missing part"}
PARTS_MAP = {"Back-bumper": "rear_bumper", "Back-door": "rear_door", "Back-windshield": "rear_windshield",
             "Tail-light": "taillight", "Front-bumper": "front_bumper", "Front-door": "front_door",
             "Windshield": "windshield", "Headlight": "headlight", "Hood": "hood", "Mirror": "mirror",
             "Trunk": "trunk", "Front-wheel": "wheel", "Back-wheel": "wheel"}
NEAR_DUP_BITS = 10
SEED = 17
DAMAGE_DIR, PARTS_DIR = "Car parts dataset", "Car damages dataset"  # swapped names in the source


def popcount64(x: np.ndarray) -> np.ndarray:
    x = x - ((x >> np.uint64(1)) & np.uint64(0x5555555555555555))
    x = (x & np.uint64(0x3333333333333333)) + ((x >> np.uint64(2)) & np.uint64(0x3333333333333333))
    x = (x + (x >> np.uint64(4))) & np.uint64(0x0F0F0F0F0F0F0F0F)
    return ((x * np.uint64(0x0101010101010101)) >> np.uint64(56)).astype(np.int64)


def load_ann(z, member_img):
    ann = member_img.replace("/img/", "/ann/") + ".json"
    d = json.loads(z.read(ann))
    objs = []
    for o in d["objects"]:
        pts = o["points"]
        pts = ast.literal_eval(pts) if isinstance(pts, str) else pts
        objs.append((o["classTitle"], pts.get("exterior", []), bool(pts.get("interior"))))
    return d["size"], objs


GLASS_PARTS = {"Windshield", "Back-windshield", "Front-window", "Back-window"}
LAMP_PARTS = {"Headlight", "Tail-light"}
OVERLAP_RULE = 0.5


def _mask(polys, size):
    m = Image.new("1", (size["width"], size["height"]), 0)
    d = ImageDraw.Draw(m)
    for ext in polys:
        if len(ext) >= 3:
            d.polygon([tuple(p) for p in ext], fill=1)
    return np.array(m, dtype=bool)


def resolve_damage(dobj, pobj, size):
    """Map HITL damage labels to the damage model's classes. CarDD separates glass shatter and broken lamps from
    body cracks, HITL does not: a 'Cracked' region lying at least half on glass (windshield / windows) becomes
    glass_shatter, at least half on a head- or tail-light becomes lamp_broken, otherwise crack. The source's own part
    polygons decide; without part polygons 'Cracked' stays crack."""
    glass = _mask([e for c, e, _ in pobj if c in GLASS_PARTS], size) if pobj else None
    lamp = _mask([e for c, e, _ in pobj if c in LAMP_PARTS], size) if pobj else None
    out = []
    for cls, ext, hole in dobj:
        if cls not in DAMAGE_MAP:
            continue
        name = DAMAGE_MAP[cls]
        if cls == "Cracked" and pobj and len(ext) >= 3:
            m = _mask([ext], size)
            area = max(1, int(m.sum()))
            if (m & glass).sum() / area >= OVERLAP_RULE:
                name = "glass_shatter"
            elif (m & lamp).sum() / area >= OVERLAP_RULE:
                name = "lamp_broken"
        out.append((name, ext, hole))
    return out


def yolo_lines(objs, size, mapping, names):
    w, h = size["width"], size["height"]
    out, holes = [], 0
    for cls, ext, has_hole in objs:
        if cls not in mapping or len(ext) < 3:
            continue
        holes += has_hole
        xy = []
        for x, y in ext:
            xy += [min(max(x / w, 0.0), 1.0), min(max(y / h, 0.0), 1.0)]
        out.append(f"{names.index(mapping[cls])} " + " ".join(f"{v:.6f}" for v in xy))
    return out, holes


def overlay(img: Image.Image, objs, mapping, color, max_side=420):
    im = img.convert("RGB").copy()
    d = ImageDraw.Draw(im, "RGBA")
    for cls, ext, _ in objs:
        if cls in mapping and len(ext) >= 3:
            d.polygon([tuple(p) for p in ext], fill=color + (70,), outline=color + (255,))
            d.text(tuple(ext[0]), mapping[cls], fill=(255, 255, 255, 255))
    im.thumbnail((max_side, max_side))
    return im


def sheet(tiles, cols, path, title):
    tw = max(t.width for t in tiles)
    th = max(t.height for t in tiles) + 18
    rows = (len(tiles) + cols - 1) // cols
    s = Image.new("RGB", (cols * tw, rows * th + 30), (252, 252, 251))
    d = ImageDraw.Draw(s)
    d.text((8, 8), title, fill=(11, 11, 11))
    for i, (t, cap) in enumerate(tiles_with_caps(tiles)):
        x, y = (i % cols) * tw, 30 + (i // cols) * th
        s.paste(t, (x, y))
        d.text((x + 4, y + t.height + 2), cap, fill=(82, 81, 78))
    s.save(path, quality=90)


def tiles_with_caps(tiles):
    return [(t, getattr(t, "caption", "")) for t in tiles]


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--n", type=int, default=20)
    a = ap.parse_args(argv)

    ii = pd.read_csv(RUN / "Quality_Assurance/Image_Integrity_Results.csv",
                     usecols=["source_id", "member", "decoded", "width", "height", "byte_sha256", "pixel_sha256", "phash"],
                     low_memory=False)
    ii = ii[ii.decoded.astype(str).eq("True")]
    seen = ii[ii.source_id.isin(["cardd", "backup", "primary"])]
    seen_ph = np.array([int(p, 16) for p in seen.phash.dropna()], dtype=np.uint64)
    print("photos the models could have seen (CarDD, Roboflow CarDD copy, Carparts-Seg):", len(seen_ph))

    h = ii[ii.source_id.eq("hitl") & ii.member.str.contains("/img/")].copy()
    h["sub"] = h.member.str.split("/").str[0]
    dmg = h[h["sub"] == DAMAGE_DIR].drop_duplicates("pixel_sha256").set_index("pixel_sha256")
    prt = h[h["sub"] == PARTS_DIR].drop_duplicates("pixel_sha256").set_index("pixel_sha256")
    both = sorted(set(dmg.index) & set(prt.index))
    print("HITL photos with both damage and part labels:", len(both))

    z = zipfile.ZipFile(HITL_ZIP)
    reasons: dict[str, int] = {}

    def skip(why):
        reasons[why] = reasons.get(why, 0) + 1

    def check(px, rd, rp):
        """Eligibility per task for one photo; rd / rp are the damage / parts rows (None when absent)."""
        row = rd if rd is not None else rp
        if float(row.width) < 500:
            skip("width under 500 px")
            return None
        dmin = int(popcount64(seen_ph ^ np.uint64(int(row.phash, 16))).min())
        if dmin <= NEAR_DUP_BITS:
            skip("near-identical to a training-source photo")
            return None
        rec = {"pixel_sha256": px, "damage_member": rd.member if rd is not None else "",
               "parts_member": rp.member if rp is not None else "", "image_member": row.member, "phash": row.phash,
               "min_hash_distance_to_training_sources": dmin, "width": int(row.width), "height": int(row.height),
               "damage_ok": False, "parts_ok": False, "damage_classes": [], "part_classes": []}
        pobj = load_ann(z, rp.member)[1] if rp is not None else []
        if rd is not None:
            size, dobj = load_ann(z, rd.member)
            dcls = {c for c, _, _ in dobj}
            if dcls & DAMAGE_SKIP:
                skip("damage class the model does not know")
            elif not dcls & set(DAMAGE_MAP):
                skip("no mappable damage")
            else:
                rec["damage_ok"] = True
                rec["damage_classes"] = sorted({n for n, _, _ in resolve_damage(dobj, pobj, size)})
        if rp is not None:
            pcls = {PARTS_MAP[c] for c, _, _ in pobj if c in PARTS_MAP}
            if len(pcls) < 3:
                skip("fewer than 3 part classes")
            else:
                rec["parts_ok"] = True
                rec["part_classes"] = sorted(pcls)
        return rec

    recs = []
    for px in sorted(set(dmg.index) | set(prt.index)):
        r = check(px, dmg.loc[px] if px in dmg.index else None, prt.loc[px] if px in prt.index else None)
        if r and (r["damage_ok"] or r["parts_ok"]):
            recs.append(r)
    shared = [r for r in recs if r["damage_ok"] and r["parts_ok"]]
    dmg_only = [r for r in recs if r["damage_ok"] and not r["parts_ok"]]
    prt_only = [r for r in recs if r["parts_ok"] and not r["damage_ok"]]
    pool = recs
    print(f"eligible: {len(shared)} with both label types, {len(dmg_only)} damage only, {len(prt_only)} parts only | skipped:", reasons)

    rng = random.Random(SEED)
    for lst in (shared, dmg_only, prt_only):
        rng.shuffle(lst)
    used_ph: list = []

    def ok(p):
        ph = np.uint64(int(p["phash"], 16))
        return all(int(popcount64(np.array([ph ^ q], dtype=np.uint64))[0]) > NEAR_DUP_BITS for q in used_ph)

    def take(p, out):
        out.append(p)
        used_ph.append(np.uint64(int(p["phash"], 16)))

    chosen: list = []
    for p in shared:  # photos with both label types come first: they also test damage-to-part matching
        if len(chosen) < a.n and ok(p):
            take(p, chosen)
    n_shared = len(chosen)
    # fill each task to n from its own pool, rarest damage class first for the damage side
    dmg_fill = sorted(dmg_only, key=lambda p: ("crack" not in p["damage_classes"], "dent" not in p["damage_classes"]))
    for p in dmg_fill:
        if sum(c["damage_ok"] for c in chosen) >= a.n:
            break
        if ok(p):
            take(p, chosen)
    for p in prt_only:
        if sum(c["parts_ok"] for c in chosen) >= a.n:
            break
        if ok(p):
            take(p, chosen)
    print(f"chosen: {len(chosen)} photos ({n_shared} with both, damage set {sum(c['damage_ok'] for c in chosen)}, "
          f"parts set {sum(c['parts_ok'] for c in chosen)})")

    stamp = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    od = ROOT / "04_Independent_Test_Data" / f"Pilot_RealWorld_Test_{stamp}"
    for task in ("Damage", "Parts"):
        (od / task / "images/test").mkdir(parents=True)
        (od / task / "labels/test").mkdir(parents=True)
    rows, dt, pt = [], [], []
    for i, p in enumerate(chosen, 1):
        raw = z.read(p["image_member"])
        ext = Path(p["image_member"]).suffix.lower()
        stem = f"pilot_{i:02d}_{p['pixel_sha256'][:12]}"
        img = Image.open(io.BytesIO(raw))
        dl, pl, holes = [], [], 0
        if p["damage_ok"]:
            size, dobj = load_ann(z, p["damage_member"])
            pobj_d = load_ann(z, p["parts_member"])[1] if p["parts_member"] else []
            res = resolve_damage(dobj, pobj_d, size)
            ident = {n: n for n in DAMAGE_NAMES}
            dl, dh = yolo_lines(res, size, ident, DAMAGE_NAMES)
            holes += dh
            (od / "Damage/images/test" / f"{stem}{ext}").write_bytes(raw)
            (od / "Damage/labels/test" / f"{stem}.txt").write_text("\n".join(dl) + "\n", encoding="utf-8")
            t1 = overlay(img, res, ident, (227, 73, 72))
            t1.caption = f"{i:02d}  " + ", ".join(p["damage_classes"])
            dt.append(t1)
        if p["parts_ok"]:
            size, pobj = load_ann(z, p["parts_member"])
            pl, ph_ = yolo_lines(pobj, size, PARTS_MAP, PARTS_NAMES)
            holes += ph_
            (od / "Parts/images/test" / f"{stem}{ext}").write_bytes(raw)
            (od / "Parts/labels/test" / f"{stem}.txt").write_text("\n".join(pl) + "\n", encoding="utf-8")
            t2 = overlay(img, pobj, PARTS_MAP, (42, 120, 214))
            t2.caption = f"{i:02d}  {len(p['part_classes'])} part classes"
            pt.append(t2)
        rows.append({"file_stem": stem, "in_damage_set": p["damage_ok"], "in_parts_set": p["parts_ok"],
                     "image_sha256": hashlib.sha256(raw).hexdigest(), "pixel_sha256": p["pixel_sha256"],
                     "source": "hitl", "source_damage_member": p["damage_member"], "source_parts_member": p["parts_member"],
                     "width": p["width"], "height": p["height"], "damage_classes": ";".join(p["damage_classes"]),
                     "damage_instances": len(dl), "part_classes": ";".join(p["part_classes"]), "part_instances": len(pl),
                     "polygons_with_holes_dropped_interior": holes,
                     "min_hash_distance_to_training_sources": p["min_hash_distance_to_training_sources"]})
    man = pd.DataFrame(rows)
    man.to_csv(od / "Pilot_Test_Manifest.csv", index=False)
    for task, names in (("Damage", DAMAGE_NAMES), ("Parts", PARTS_NAMES)):
        y = "path: .\ntrain: images/test\nval: images/test\ntest: images/test\n" + f"nc: {len(names)}\nnames:\n" + \
            "".join(f"  {k}: {v}\n" for k, v in enumerate(names))
        (od / task / "data.yaml").write_text(y, encoding="utf-8")
    sheet(dt, 5, od / "Contact_Sheet_Damage.jpg", "Pilot test set: damage labels (red)")
    sheet(pt, 5, od / "Contact_Sheet_Parts.jpg", "Pilot test set: part labels (blue)")
    dcount = {c: int(sum(c in r.split(";") for r in man.damage_classes)) for c in DAMAGE_NAMES}
    pcount = {c: int(sum(c in r.split(";") for r in man.part_classes)) for c in PARTS_NAMES}
    summary = {"created_utc": stamp, "label": "AI Plus Group 17 - Data Engineering", "photos": len(man), "seed": SEED,
               "source": "HITL Car parts and car damages (never used for training or testing)",
               "damage_set_photos": int(man.in_damage_set.sum()), "parts_set_photos": int(man.in_parts_set.sum()),
               "photos_in_both_sets": int((man.in_damage_set & man.in_parts_set).sum()),
               "eligible_pool": {"both": len(shared), "damage_only": len(dmg_only), "parts_only": len(prt_only)},
               "skipped_by_rule": reasons,
               "photos_per_damage_class": dcount, "photos_per_part_class": pcount,
               "damage_instances": int(man.damage_instances.sum()), "part_instances": int(man.part_instances.sum()),
               "min_hash_distance_to_training_sources_over_set": int(man.min_hash_distance_to_training_sources.min()),
               "near_duplicate_threshold_bits": NEAR_DUP_BITS,
               "classes_not_covered": [c for c, v in dcount.items() if v == 0] + [c for c, v in pcount.items() if v == 0],
               "human_check": "pending: a person should confirm the contact sheets before results are reported"}
    (od / "Pilot_Test_Summary.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps(summary, indent=1))
    print("written:", od)


if __name__ == "__main__":
    main()
