#!/usr/bin/env python3
"""Gate, then register, a downloaded Higgsfield creative. A file that fails the quality gate is NOT imported.
Usage: .venv/bin/python scripts/creatives_import.py JOB_ID FILE_PATH --model M --title T [--aspect A] [--status completed]
                                                    [--higgsfield-job HID] [--credits C]
Exit 0 = gated + imported; exit 1 = failed gate (job marked failed with reasons; retry with the ladder or report failure).
JOB_ID 'new' registers a creative that was not queued from the app."""
import json, shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_ai import creatives as C
from operator_ai.creative_gate import check
a = sys.argv[1:]; jid, src = a[0], Path(a[1])
opt = lambda k, d="": a[a.index(k) + 1] if k in a else d
kind = "video" if src.suffix.lower() in (".mp4", ".mov", ".webm") else "image"
model = opt("--model")
if model and model != C.HIGGSFIELD_QUALITY[kind]["model"]:
    print(json.dumps({"ok": False, "reasons": [f"model {model} is not the locked {kind} model"]})); sys.exit(1)
g = check(src, kind, opt("--aspect") or None, opt("--status") or None)
if jid == "new": jid = C.queue([opt("--title", src.stem)], kind, aspect=opt("--aspect") or None)[0]
if not g["ok"]:
    C.mark(jid, status="failed_gate", gate=g, finished=time.time()); print(json.dumps(g, indent=1)); sys.exit(1)
C.FILES.mkdir(parents=True, exist_ok=True); shutil.copy2(src, C.FILES / src.name)
C.mark(jid, status="done", file=src.name, model=model, title=opt("--title", src.stem), higgsfield_job=opt("--higgsfield-job"),
       credits=opt("--credits"), gate=g, finished=time.time())
print("imported", jid, src.name, json.dumps(g["stats"]))
