"""Overlay rendering, contact sheets and the sedan review widget.

AI Plus Group 17 - Data Engineering.

The widget records one human decision at a time through ``stages.append_review``.
It never pre-fills a decision: every field starts empty and must be set by the reviewer.
"""
from __future__ import annotations

import io
from datetime import datetime, timezone

import numpy as np

PALETTE = [(230, 57, 70), (42, 157, 143), (233, 196, 106), (38, 70, 83), (244, 162, 97), (138, 177, 125),
           (69, 123, 157), (231, 111, 81), (168, 218, 220), (29, 53, 87), (255, 183, 3), (2, 48, 71), (142, 202, 230)]


def draw_overlay(image_bytes: bytes, label_text: str, class_names: list[str], max_side: int = 900):
    """Render YOLO polygon rows over the stored pixel grid (no EXIF transpose, matching
    the annotation frame). Returns a PIL image."""
    from PIL import Image, ImageDraw
    im = Image.open(io.BytesIO(image_bytes)).convert("RGB")
    w, h = im.size
    over = Image.new("RGBA", im.size, (0, 0, 0, 0))
    d = ImageDraw.Draw(over)
    for line in label_text.splitlines():
        t = line.split()
        if len(t) < 7:
            continue
        cid = int(t[0])
        pts = np.asarray([float(v) for v in t[1:]]).reshape(-1, 2) * [w, h]
        col = PALETTE[cid % len(PALETTE)]
        d.polygon([tuple(p) for p in pts], fill=col + (70,), outline=col + (255,))
        name = class_names[cid] if 0 <= cid < len(class_names) else f"id{cid}"
        d.text(tuple(pts[0]), name, fill=(255, 255, 255, 255))
    out = Image.alpha_composite(im.convert("RGBA"), over).convert("RGB")
    out.thumbnail((max_side, max_side))
    return out


def contact_sheet(images: list, captions: list[str], cols: int = 4, cell: int = 300):
    from PIL import Image, ImageDraw
    rows = max(1, int(np.ceil(len(images) / cols)))
    sheet = Image.new("RGB", (cols * cell, rows * (cell + 18)), (255, 255, 255))
    d = ImageDraw.Draw(sheet)
    for i, (im, cap) in enumerate(zip(images, captions)):
        im = im.copy()
        im.thumbnail((cell, cell))
        x, y = (i % cols) * cell, (i // cols) * (cell + 18)
        sheet.paste(im, (x + (cell - im.width) // 2, y))
        d.text((x + 4, y + cell + 2), cap[:48], fill=(20, 20, 20))
    return sheet


def review_widget(queue, read_member, class_names_by_task: dict, project_root, reviewer: str, batch_size: int = 8):
    """Interactive review of queue rows with scope_status != verified_sedan.

    queue columns: task, id, image_sha256, archive, image_member, label_member.
    ``read_member(archive, member) -> bytes``."""
    import ipywidgets as W
    from IPython.display import clear_output, display

    import stages

    if not reviewer.strip():
        raise ValueError("Set REVIEWER_NAME before reviewing")
    todo = queue[queue.scope_status != "verified_sedan"].reset_index(drop=True)
    state = {"i": 0}
    out = W.Output()
    body = W.Dropdown(options=[""] + sorted(["sedan", "suv", "hatchback", "coupe", "wagon", "pickup", "van",
                                             "non_vehicle", "unidentifiable"]), description="Body type")
    ident = W.Dropdown(options=["", "full_vehicle_visible", "linked_same_vehicle_record", "not_identifiable"],
                       description="Identity")
    mask_ok, labels_ok, orient_ok = (W.Checkbox(description=t) for t in ("mask correct", "labels complete", "orientation ok"))
    decision = W.Dropdown(options=["", "retain", "exclude", "needs_correction", "unresolved"], description="Decision")
    reason = W.Text(description="Reason")
    save = W.Button(description="Save and next", button_style="primary")
    skip = W.Button(description="Skip")
    status = W.HTML()

    def show():
        with out:
            clear_output(wait=True)
            if state["i"] >= len(todo):
                print("Queue complete for this session.")
                return
            r = todo.iloc[state["i"]]
            img = read_member(r.archive, r.image_member)
            lab = read_member(r.archive, r.label_member).decode("utf-8") if r.label_member else ""
            display(draw_overlay(img, lab, class_names_by_task.get(r.task, [])))
            print(f"{state['i'] + 1}/{len(todo)}  task={r.task}  id={r.id}  split={r.split}")
        for wdg in (body, ident, decision):
            wdg.value = ""
        for wdg in (mask_ok, labels_ok, orient_ok):
            wdg.value = False
        reason.value = ""

    def on_save(_):
        r = todo.iloc[state["i"]]
        row = {"task": r.task, "id": r.id, "image_sha256": r.image_sha256, "label_sha256": r.get("label_sha256", ""),
               "decision": decision.value, "body_type": body.value, "identity_evidence": ident.value,
               "mask_correct": str(mask_ok.value).lower(), "labels_complete": str(labels_ok.value).lower(),
               "orientation_ok": str(orient_ok.value).lower(), "reviewer": reviewer, "reason": reason.value,
               "reviewed_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        try:
            stages.append_review(project_root, row)
            status.value = f"Saved {r.id}"
            state["i"] += 1
            show()
        except ValueError as e:
            status.value = f"<b>Not saved:</b> {e}"

    def on_skip(_):
        state["i"] += 1
        show()

    save.on_click(on_save)
    skip.on_click(on_skip)
    display(W.VBox([out, W.HBox([body, ident]), W.HBox([mask_ok, labels_ok, orient_ok]),
                    W.HBox([decision, reason]), W.HBox([save, skip]), status]))
    show()
