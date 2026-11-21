"""Fast keyboard sedan review in the browser. AI Plus Group 17 - Data Engineering.

One key per photo. Every decision is a human key press, saved through ``stages.append_review`` with the same
validation as the notebook widget (append-only store; the latest row per record wins). Nothing is pre-filled
and no automatic screening result is shown to the reviewer; screening lanes only set the order.

Order: test, then val, then train; inside a split, records of the same vehicle group stay together.

Run (from the project folder):
    .venv\\Scripts\\python.exe 03_Notebooks_and_Scripts\\Data_Engineering_Package\\sedan_review_app.py --reviewer "Name"
Options: --part 1 --of 4  (split the queue between four reviewers by vehicle group), --port 8765,
         --queue <Sedan_Review_Queue.csv> (default: newest run that has one).
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import sys
import threading
import webbrowser
import zipfile
from datetime import datetime, timezone
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, urlparse

import pandas as pd

sys.path.insert(0, str(Path(__file__).resolve().parent))
import data_pipeline as dp  # noqa: E402
import dataset_validation as dv  # noqa: E402
import review_tools as rt  # noqa: E402
import stages  # noqa: E402

SPLIT_ORDER = {"test": 0, "val": 1, "train": 2}
CLASSES = {"damage": dp.DAMAGE_CLASSES, "parts": dp.PARTS_CLASSES}

# key -> (label shown, decision, body_type, identity_evidence, checks_ok)
KEYS = {
    "1": ("Sedan, whole car visible, masks + labels + orientation all correct", "retain", "sedan", "full_vehicle_visible", True),
    "2": ("Sedan, but masks / labels / orientation need correction", "needs_correction", "sedan", "full_vehicle_visible", False),
    "3": ("Cannot tell the body type (close-up, partial view)", "unresolved", "unidentifiable", "not_identifiable", False),
    "4": ("SUV / crossover", "exclude", "suv", "full_vehicle_visible", False),
    "5": ("Hatchback", "exclude", "hatchback", "full_vehicle_visible", False),
    "6": ("Wagon", "exclude", "wagon", "full_vehicle_visible", False),
    "7": ("Coupe / convertible", "exclude", "coupe", "full_vehicle_visible", False),
    "8": ("Pickup", "exclude", "pickup", "full_vehicle_visible", False),
    "9": ("Van / minivan", "exclude", "van", "full_vehicle_visible", False),
    "0": ("Not a vehicle photo", "exclude", "non_vehicle", "not_identifiable", False),
    "l": ("Sedan via a linked photo of the SAME vehicle (shown below), annotations correct", "retain", "sedan",
          "linked_same_vehicle_record", True),
}


QUEUE_COLUMNS = {"task", "id", "split", "group", "image_sha256", "archive", "image_member", "label_member"}

# Arabic labels shown under the English ones (the saved reason stays in English).
SESSION_TOKEN = datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%f")  # new value each start, so cached images never mix

KEYS_AR = {
    "1": "سيدان، السيارة كاملة ظاهرة، وكل الأقنعة والتسميات والاتجاه صحيحة",
    "2": "سيدان، لكن الأقنعة أو التسميات أو الاتجاه تحتاج تصحيح",
    "3": "لا يمكن معرفة نوع الهيكل (صورة قريبة أو جزء من السيارة)",
    "4": "SUV / كروس أوفر",
    "5": "هاتشباك",
    "6": "ستيشن واغن",
    "7": "كوبيه / مكشوفة",
    "8": "بيك أب",
    "9": "فان / ميني فان",
    "0": "ليست صورة مركبة",
    "l": "سيدان من خلال صورة أخرى لنفس السيارة (معروضة بالأسفل)، والتسميات صحيحة",
}
LINK_REFUSED = ("No photo of this vehicle group has been verified as a sedan with the whole car visible"
                " | لا توجد صورة لهذه السيارة تم تأكيدها كسيدان بعد")


def newest_queue(root: Path) -> Path | None:
    """Newest Stage 04 queue that carries image locations (metadata-only runs do not)."""
    runs = sorted((root / "07_Dataset_Handover/Data_Engineering_Runs").glob("*/Review_Queues/Sedan_Review_Queue.csv"))
    for p in reversed(runs):
        if QUEUE_COLUMNS <= set(pd.read_csv(p, nrows=0).columns):
            return p
    return None


def queue_from_history(root: Path) -> pd.DataFrame:
    """The Stage 04 candidate queue built from the same historical inputs as the notebook (read-only).
    Decisions are keyed by task, id and image hash, so they apply unchanged when Stage 04 runs."""
    import yaml
    h = yaml.safe_load(open(root / "00_Data_Engineering_Workspace/pipeline_config.yaml", encoding="utf-8"))["historical_inputs"]
    read = lambda rel: pd.read_csv(root / rel, dtype=str, keep_default_na=False)  # noqa: E731
    cand = pd.concat([read(h["damage_split_provenance"]).assign(task="damage", archive=h["damage_candidate_zip"]),
                      read(h["parts_split_provenance"]).assign(task="parts", archive=h["parts_candidate_zip"])],
                     ignore_index=True)
    cand = cand.rename(columns={"byte_sha256": "image_sha256", "image": "image_member", "label": "label_member"})
    triage = read(h["body_type_screening"])
    triage = triage[triage.error.eq("")].drop_duplicates("byte_sha256")[["byte_sha256", "lane"]]
    cand = cand.merge(triage.rename(columns={"byte_sha256": "image_sha256", "lane": "triage_lane"}), on="image_sha256", how="left")
    lane_order = {"likely_sedan": 0, "ambiguous": 1, "unscored": 2, "likely_out_of_scope": 3}  # same as Stage 04
    cand["review_priority"] = cand.triage_lane.fillna("unscored").map(lane_order).fillna(2).astype(int)
    return cand


def newest_suggestions(root: Path) -> dict:
    """Pre-selected body-type suggestions from the newest suggester run, keyed like the review store.
    Only rows the suggester marked `preselect` (cross-validated precision above target) are returned."""
    runs = sorted((root / "07_Dataset_Handover/Sedan_Review_AI_Suggestions").glob("*/Body_Type_Suggestions.csv"))
    if not runs:
        return {}
    s = pd.read_csv(runs[-1], dtype=str, keep_default_na=False)
    s = s[s.preselect.str.lower().eq("true") & s.suggested_key.isin(KEYS)]
    return {(r.task, r.id, r.image_sha256): {"key": r.suggested_key, "confidence": float(r.confidence),
                                             "source": runs[-1].parent.name} for r in s.itertuples()}


AI_KEY_ORDER = {"3": 0, "4": 1, "8": 2, "9": 3, "1": 4}  # similar photos come in runs; unsure ones last


def group_part(group: str, rid: str, n: int) -> int:
    key = group or rid
    return int(hashlib.sha256(key.encode("utf-8")).hexdigest(), 16) % n + 1


class Review:
    def __init__(self, root: Path, queue_csv, reviewer: str, part: int = 1, of: int = 1, store: Path | None = None):
        self.root, self.reviewer = Path(root), reviewer.strip()
        if not self.reviewer:
            raise ValueError("A reviewer name is required")
        if store is not None:  # testing only: redirect the append-only store
            import os
            stages.REVIEW_STORE = os.path.relpath(Path(store).resolve(), self.root.resolve())
        q = queue_csv.copy() if isinstance(queue_csv, pd.DataFrame) else pd.read_csv(queue_csv, dtype=str, keep_default_na=False)
        missing = QUEUE_COLUMNS - set(q.columns)
        if missing:
            raise ValueError(f"Queue is missing columns {sorted(missing)}")
        q["part"] = [group_part(g, i, of) for g, i in zip(q.group, q.id)]
        q = q[q.part == part].copy()
        q["split_order"] = q.split.map(SPLIT_ORDER).fillna(3)
        q["prio"] = pd.to_numeric(q["review_priority"], errors="coerce").fillna(2) if "review_priority" in q else 2
        self.suggest = newest_suggestions(self.root)
        sk = [self.suggest.get((t, i, h), {}).get("key") for t, i, h in zip(q.task, q.id, q.image_sha256)]
        q["ai_order"] = [AI_KEY_ORDER.get(k, 9) if k else 10 for k in sk]
        self.q = q.sort_values(["split_order", "ai_order", "prio", "group", "task", "id"]).reset_index(drop=True)
        self.q["n"] = range(len(self.q))
        self.part, self.of = part, of
        self.lock = threading.Lock()
        self._zips: dict[str, zipfile.ZipFile] = {}
        self.history: list[int] = []
        self.refresh()

    # -- store
    def refresh(self):
        store = stages.load_review_store(self.root)
        self.latest = {}
        for r in store.to_dict("records"):
            self.latest[(r["task"], r["id"], r["image_sha256"])] = r

    def review_of(self, r) -> dict | None:
        return self.latest.get((r.task, r.id, r.image_sha256))

    def status_of(self, r) -> str:
        return dv.scope_status(self.review_of(r))

    def read(self, archive: str, member: str) -> bytes:
        with self.lock:
            z = self._zips.get(archive) or self._zips.setdefault(archive, zipfile.ZipFile(self.root / archive))
            return z.read(member)

    # -- queue
    def next_index(self, after: int = -1) -> int | None:
        for r in self.q.itertuples():
            if r.n > after and self.review_of(r) is None:
                return r.n
        for r in self.q.itertuples():  # wrap around to anything still unreviewed
            if self.review_of(r) is None:
                return r.n
        return None

    def group_mates(self, r) -> list:
        if not r.group:
            return []
        g = self.q[(self.q.group == r.group) & (self.q.n != r.n)]
        return list(g.itertuples())

    def linked_sedan_evidence(self, r) -> str | None:
        for m in self.group_mates(r):
            rv = self.review_of(m)
            if rv and dv.scope_status(rv) == "verified_sedan" and rv.get("identity_evidence") == "full_vehicle_visible":
                return m.id
        return None

    def stats(self) -> dict:
        out = {"reviewer": self.reviewer, "part": f"{self.part}/{self.of}", "total": len(self.q), "splits": {}}
        done = 0
        for split, g in self.q.groupby("split"):
            d = sum(self.review_of(r) is not None for r in g.itertuples())
            done += d
            out["splits"][split] = {"done": d, "total": len(g)}
        out["done"] = done
        st = [self.status_of(r) for r in self.q.itertuples()]
        out["status"] = {s: st.count(s) for s in dv.SCOPE_STATUSES}
        return out

    def item(self, n: int) -> dict:
        r = self.q.iloc[n]
        rv = self.review_of(r)
        mates = self.group_mates(r)
        return {"n": int(n), "task": r.task, "id": r.id, "split": r.split, "group": r.group,
                "existing": {k: rv.get(k) for k in ("decision", "body_type", "identity_evidence", "reviewer")} if rv else None,
                "linked_evidence": self.linked_sedan_evidence(r),
                "suggestion": self.suggest.get((r.task, r.id, r.image_sha256)),
                "ai_available": bool(self.suggest),
                "mates": [{"n": int(m.n), "id": m.id, "task": m.task, "status": self.status_of(m)} for m in mates[:8]]}

    def image(self, n: int, side: int = 1100) -> bytes:
        r = self.q.iloc[n]
        img = self.read(r.archive, r.image_member)
        lab = self.read(r.archive, r.label_member).decode("utf-8") if r.label_member else ""
        im = rt.draw_overlay(img, lab, CLASSES.get(r.task, []), max_side=side)
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88)
        return buf.getvalue()

    def raw_image(self, n: int, side: int = 1100) -> bytes:
        from PIL import Image
        r = self.q.iloc[n]
        im = Image.open(io.BytesIO(self.read(r.archive, r.image_member))).convert("RGB")
        im.thumbnail((side, side))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=88)
        return buf.getvalue()

    def decide(self, n: int, key: str, note: str = "") -> dict:
        if key not in KEYS:
            raise ValueError(f"Unknown key {key!r}")
        label, decision, body, ident, ok = KEYS[key]
        r = self.q.iloc[n]
        reason = label
        if key == "l":
            ev = self.linked_sedan_evidence(r)
            if not ev:
                raise ValueError(LINK_REFUSED)
            reason = f"{label}; evidence record {ev}"
        sg = self.suggest.get((r.task, r.id, r.image_sha256))
        if sg:  # transparency: the person saw a pre-selected suggestion before deciding
            agree = "accepted" if sg["key"] == key else "overridden"
            reason = f"{reason}; assisted review: suggestion key {sg['key']} at {sg['confidence']:.2f} {agree}"
        if note:
            reason = f"{reason}; note: {note}"
        row = {"task": r.task, "id": r.id, "image_sha256": r.image_sha256, "label_sha256": r.get("label_sha256", ""),
               "decision": decision, "body_type": body, "identity_evidence": ident,
               "mask_correct": str(ok).lower(), "labels_complete": str(ok).lower(), "orientation_ok": str(ok).lower(),
               "reviewer": self.reviewer, "reason": reason,
               "reviewed_at_utc": datetime.now(timezone.utc).isoformat(timespec="seconds")}
        with self.lock:
            stages.append_review(self.root, row)
            self.latest[(r.task, r.id, r.image_sha256)] = row
            self.history.append(n)
        return {"saved": r.id, "status": dv.scope_status(row)}


PAGE = r"""<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Sedan Review | مراجعة السيدان</title><style>
:root{--bg:#f6f7f9;--fg:#15181d;--muted:#5d6672;--card:#fff;--line:#d9dde3;--accent:#1f6feb;--ok:#1a7f37;--warn:#9a6700;--bad:#cf222e}
@media (prefers-color-scheme:dark){:root{--bg:#0f1115;--fg:#e6e8eb;--muted:#9aa3ad;--card:#181b21;--line:#2b3038;--accent:#4c8dff;--ok:#3fb950;--warn:#d29922;--bad:#f85149}}
*{box-sizing:border-box}body{margin:0;background:var(--bg);color:var(--fg);font:14px/1.45 system-ui,"Segoe UI",Tahoma,sans-serif}
.ar{direction:rtl;unicode-bidi:isolate;text-align:right;font-family:"Segoe UI",Tahoma,"Noto Naskh Arabic",sans-serif;color:var(--muted);font-size:13px}
header{display:flex;gap:16px;align-items:center;padding:10px 16px;border-bottom:1px solid var(--line);background:var(--card);flex-wrap:wrap}
header b{font-size:15px}.bar{flex:1;min-width:200px;height:8px;background:var(--line);border-radius:4px;overflow:hidden}.bar i{display:block;height:100%;background:var(--ok)}
main{display:grid;grid-template-columns:minmax(0,1fr) 380px;gap:16px;padding:16px}@media (max-width:900px){main{grid-template-columns:1fr}}
.view{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:8px;text-align:center}
.view img{max-width:100%;max-height:74vh}.meta{color:var(--muted);margin:6px 0}
aside{background:var(--card);border:1px solid var(--line);border-radius:8px;padding:12px}
.k{display:grid;grid-template-columns:auto 1fr;gap:2px 8px;align-items:start;padding:6px;border-radius:6px;cursor:pointer}.k:hover{background:var(--bg)}
.k kbd{grid-row:span 2}.k .ar{grid-column:2}
kbd{min-width:22px;text-align:center;border:1px solid var(--line);border-bottom-width:2px;border-radius:4px;padding:0 5px;font:600 13px ui-monospace,monospace;background:var(--bg);display:inline-block}
.k.off{opacity:.35;cursor:not-allowed}.msg{min-height:20px;margin:8px 0;font-weight:600}.ok{color:var(--ok)}.bad{color:var(--bad)}.warn{color:var(--warn)}
.mates{display:flex;gap:6px;flex-wrap:wrap;margin-top:8px;justify-content:center}.mates figure{margin:0;width:96px;font-size:11px;color:var(--muted)}.mates img{width:96px;height:72px;object-fit:cover;border-radius:4px;border:2px solid var(--line)}
.mates .verified_sedan img{border-color:var(--ok)}.mates .verified_other_body img{border-color:var(--bad)}
.k.sug{outline:2px solid var(--accent);background:var(--bg)}
.ai{margin:6px 0 8px;padding:8px 10px;border-radius:6px;border:1px dashed var(--accent)}.ai.unsure{border-color:var(--warn)}
small{color:var(--muted)}h3{margin:12px 0 4px;font-size:13px}.ctl{display:flex;gap:14px;justify-content:center;flex-wrap:wrap}
</style></head><body>
<header><div><b>Sedan Review</b> <span class="ar">| مراجعة السيدان</span></div><span id="who"></span><div class="bar"><i id="prog" style="width:0"></i></div><span id="count"></span></header>
<main><section class="view"><div class="meta" id="meta">Loading... | جارٍ التحميل...</div><img id="img" alt="photo with annotation overlay">
<div class="ctl meta"><span><kbd>M</kbd> masks <span class="ar">الأقنعة</span></span><span><kbd>Space</kbd> skip <span class="ar">تخطي</span></span>
<span><kbd>Z</kbd> back <span class="ar">رجوع</span></span><span><kbd>N</kbd> note <span class="ar">ملاحظة</span></span></div>
<div id="matesBox"></div></section>
<aside><div class="msg" id="msg"></div><div class="ai" id="ai" hidden></div><div id="keys"></div>
<h3>Rules <span class="ar">| القواعد</span></h3>
<small>Press <kbd>1</kbd> only when the whole car is visible and is a sedan <b>and</b> every mask, label and orientation is correct.
Close-ups where the body type cannot be seen are <kbd>3</kbd>. Use <kbd>L</kbd> only when another photo of the same vehicle (green below) shows a sedan.
A new decision on the same photo replaces the earlier one.</small>
<div class="ar" style="margin-top:6px">اضغط <kbd>1</kbd> فقط إذا كانت السيارة كاملة ظاهرة ونوعها سيدان، <b>وكل</b> الأقنعة والتسميات والاتجاه صحيحة.
الصور القريبة التي لا يظهر فيها نوع الهيكل اختر لها <kbd>3</kbd>. استخدم <kbd>L</kbd> فقط إذا كانت صورة أخرى لنفس السيارة (بإطار أخضر بالأسفل) تُظهر أنها سيدان.
القرار الجديد على نفس الصورة يستبدل القرار السابق.</div>
<h3>Progress by split <span class="ar">| التقدم حسب التقسيم</span></h3><div id="splits"></div></aside></main>
<script>
const KEYS=__KEYS__,KEYS_AR=__KEYS_AR__,KEY_ORDER=__KEY_ORDER__;let cur=null,masks=true,note='';
const SPLIT_AR={test:'اختبار',val:'تحقق',train:'تدريب'},STATUS_AR={verified_sedan:'سيدان مؤكدة',verified_other_body:'نوع آخر مؤكد',ambiguous:'غير محسوم',unscored:'لم تُراجع'};
const $=id=>document.getElementById(id),V='__TOKEN__';
const imgUrl=n=>(masks?'/api/image?n=':'/api/raw?n=')+n+'&v='+V;
function keysHtml(){ $('keys').innerHTML=KEY_ORDER.map(k=>`<div class="k" data-k="${k}" id="key_${k}"><kbd>${k.toUpperCase()}</kbd><span>${KEYS[k]}</span><span class="ar">${KEYS_AR[k]||''}</span></div>`).join('');
 document.querySelectorAll('.k').forEach(e=>e.onclick=()=>decide(e.dataset.k)); }
async function j(u,o){const r=await fetch(u,o);const t=await r.json();if(!r.ok)throw new Error(t.error||r.statusText);return t}
async function stats(){const s=await j('/api/stats');$('who').innerHTML=`Reviewer <span class="ar">المراجع</span>: ${s.reviewer} | part <span class="ar">الجزء</span> ${s.part}`;
 $('count').innerHTML=`${s.done} / ${s.total} reviewed <span class="ar">تمت مراجعتها</span> | sedans <span class="ar">سيدان</span> ${s.status.verified_sedan}`;$('prog').style.width=(100*s.done/Math.max(1,s.total))+'%';
 $('splits').innerHTML=['test','val','train'].filter(x=>s.splits[x]).map(x=>`<div>${x} (<span class="ar">${SPLIT_AR[x]}</span>): ${s.splits[x].done} / ${s.splits[x].total}</div>`).join('')}
async function show(n){ if(n===null||n===undefined){$('meta').innerHTML='Queue complete for this part. Thank you. <div class="ar">اكتملت مراجعة هذا الجزء. شكراً لك.</div>';$('img').removeAttribute('src');$('matesBox').innerHTML='';cur=null;stats();return}
 cur=await j('/api/item?n='+n);note='';
 $('meta').innerHTML=`<b>${cur.split}</b> <span class="ar">${SPLIT_AR[cur.split]||''}</span> | ${cur.task} | ${cur.id}`+(cur.existing?` | <span class="warn">already decided <span class="ar">تم الحكم سابقاً</span>: ${cur.existing.decision} / ${cur.existing.body_type} (${cur.existing.reviewer})</span>`:'');
 shownAt=0;$('img').src=imgUrl(n);
 for(let k=1;k<=3;k++){new Image().src=imgUrl(n+k)}  // preload the next photos while this one is reviewed
 $('key_l').classList.toggle('off',!cur.linked_evidence);
 document.querySelectorAll('.k.sug').forEach(e=>e.classList.remove('sug'));const ai=$('ai'),sg=cur.suggestion;
 if(sg){$('key_'+sg.key).classList.add('sug');ai.className='ai';ai.hidden=false;
  ai.innerHTML=`AI suggests <kbd>${sg.key.toUpperCase()}</kbd> ${KEYS[sg.key]} (${Math.round(100*sg.confidence)}%). Press <kbd>Enter</kbd> to accept, or another key if it is wrong.`
   +(sg.key==='1'?' <b>Check the masks first.</b>':'')
   +`<div class="ar">اقتراح الذكاء الاصطناعي <kbd>${sg.key.toUpperCase()}</kbd> ${KEYS_AR[sg.key]||''}. اضغط <kbd>Enter</kbd> للموافقة، أو مفتاحاً آخر إذا كان خطأ.`
   +(sg.key==='1'?' <b>تأكد من الأقنعة أولاً.</b>':'')+'</div>'}
 else if(cur.ai_available){ai.className='ai unsure';ai.hidden=false;
  ai.innerHTML='AI is not sure about this photo. Choose yourself.<div class="ar">الذكاء الاصطناعي غير متأكد من هذه الصورة. اختر بنفسك.</div>'}
 else ai.hidden=true;
 $('matesBox').innerHTML=cur.mates.length?`<h3>Other photos of the same vehicle group <span class="ar">| صور أخرى لنفس السيارة</span></h3><div class="mates">`+cur.mates.map(m=>`<figure class="${m.status}"><img loading="lazy" src="/api/raw?side=200&n=${m.n}&v=${V}"><figcaption>${m.task} ${m.status.replace('_',' ')}<div class="ar">${STATUS_AR[m.status]||''}</div></figcaption></figure>`).join('')+'</div>':'';
 stats(); }
async function next(after){const r=await j('/api/next?after='+after);show(r.n)}
async function decide(k){ if(!cur)return; try{const r=await j('/api/decide',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({n:cur.n,key:k,note})});
 $('msg').className='msg ok';$('msg').innerHTML=`Saved ${r.saved}: ${r.status.replace('_',' ')}<div class="ar">تم الحفظ: ${STATUS_AR[r.status]||''}</div>`;next(cur.n)}
 catch(e){$('msg').className='msg bad';$('msg').textContent=e.message}}
let shownAt=0;$('img').onload=()=>{shownAt=performance.now()};
document.addEventListener('keydown',async e=>{ if(e.target.tagName==='INPUT'||e.repeat)return;const k=e.key.toLowerCase();
 if(KEYS[k]){e.preventDefault();decide(k)}
 else if(k==='enter'){e.preventDefault();  // only after the photo has been visible briefly
  if(cur&&cur.suggestion&&shownAt&&performance.now()-shownAt>=400)decide(cur.suggestion.key)} else if(k===' '){e.preventDefault();if(cur)next(cur.n)}
 else if(k==='m'){masks=!masks;if(cur)show(cur.n)} else if(k==='z'){const r=await j('/api/back');if(r.n!==null)show(r.n)}
 else if(k==='n'){const t=prompt('Note for this photo / ملاحظة لهذه الصورة:',note);if(t!==null)note=t.trim()}});
keysHtml();next(-1);
</script></body></html>"""


def make_handler(app: Review):
    class H(BaseHTTPRequestHandler):
        def log_message(self, *a):
            pass

        def send(self, code, body, ctype, cache=False):
            self.send_response(code)
            self.send_header("Content-Type", ctype)
            # Images are fixed for one server session (URLs carry a session token), so the browser may keep
            # preloaded ones; everything else is always fresh.
            self.send_header("Cache-Control", "private, max-age=3600" if cache else "no-store")
            self.end_headers()
            self.wfile.write(body)

        def js(self, obj, code=200):
            self.send(code, json.dumps(obj).encode("utf-8"), "application/json")

        def do_GET(self):
            u = urlparse(self.path)
            p = {k: v[0] for k, v in parse_qs(u.query).items()}
            try:
                if u.path == "/":
                    keys = {k: v[0] for k, v in KEYS.items()}
                    page = (PAGE.replace("__KEYS__", json.dumps(keys)).replace("__KEYS_AR__", json.dumps(KEYS_AR, ensure_ascii=False))
                            .replace("__KEY_ORDER__", json.dumps(list(KEYS))).replace("__TOKEN__", SESSION_TOKEN))
                    self.send(200, page.encode("utf-8"), "text/html; charset=utf-8")
                elif u.path == "/api/stats":
                    self.js(app.stats())
                elif u.path == "/api/next":
                    self.js({"n": app.next_index(int(p.get("after", -1)))})
                elif u.path == "/api/back":
                    self.js({"n": app.history.pop() if app.history else None})
                elif u.path == "/api/item":
                    self.js(app.item(int(p["n"])))
                elif u.path == "/api/image":
                    self.send(200, app.image(int(p["n"])), "image/jpeg", cache=True)
                elif u.path == "/api/raw":
                    self.send(200, app.raw_image(int(p["n"]), int(p.get("side", 1100))), "image/jpeg", cache=True)
                else:
                    self.js({"error": "not found"}, 404)
            except Exception as e:  # noqa: BLE001
                self.js({"error": str(e)}, 400)

        def do_POST(self):
            try:
                body = json.loads(self.rfile.read(int(self.headers.get("Content-Length", 0))) or b"{}")
                if urlparse(self.path).path != "/api/decide":
                    return self.js({"error": "not found"}, 404)
                self.js(app.decide(int(body["n"]), str(body["key"]).lower(), str(body.get("note", ""))[:300]))
            except Exception as e:  # noqa: BLE001
                self.js({"error": str(e)}, 400)
    return H


def main(argv=None):
    here = Path(__file__).resolve()
    ap = argparse.ArgumentParser(description="Fast keyboard sedan review")
    ap.add_argument("--reviewer", required=True)
    ap.add_argument("--root", default=str(here.parents[2]))
    ap.add_argument("--queue", default="")
    ap.add_argument("--part", type=int, default=1)
    ap.add_argument("--of", type=int, default=1)
    ap.add_argument("--port", type=int, default=8765)
    ap.add_argument("--store", default="", help=argparse.SUPPRESS)
    ap.add_argument("--no-browser", action="store_true")
    a = ap.parse_args(argv)
    if not 1 <= a.part <= a.of:
        ap.error("--part must be between 1 and --of")
    root = Path(a.root)
    queue = Path(a.queue) if a.queue else newest_queue(root)
    if queue is None:
        queue_src = queue_from_history(root)
        queue = "built from the historical inputs (same candidates and order as Stage 04)"
    else:
        queue_src = queue
    app = Review(root, queue_src, a.reviewer, a.part, a.of, Path(a.store) if a.store else None)
    srv = ThreadingHTTPServer(("127.0.0.1", a.port), make_handler(app))
    url = f"http://127.0.0.1:{a.port}/"
    s = app.stats()
    print(f"Queue: {queue}\nReviewer: {app.reviewer} | part {a.part}/{a.of} | {s['done']}/{s['total']} reviewed")
    print(f"Open {url}  (press Ctrl+C here to stop; every decision is already saved)")
    if not a.no_browser:
        webbrowser.open(url)
    try:
        srv.serve_forever()
    except KeyboardInterrupt:
        print("Stopped.")


if __name__ == "__main__":
    main()
