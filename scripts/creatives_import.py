#!/usr/bin/env python3
"""Mark a queued creative job done after the box-side runner downloaded the file.
Usage: .venv/bin/python scripts/creatives_import.py JOB_ID FILE_PATH --model M --title T [--higgsfield-job HID] [--credits C]
Copies the file into DATA_DIR/creatives/files/. Use JOB_ID 'new' to register a creative that was not queued from the app."""
import shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_ai import creatives as C
a = sys.argv[1:]; jid, src = a[0], Path(a[1])
opt = lambda k, d="": a[a.index(k) + 1] if k in a else d
C.FILES.mkdir(parents=True, exist_ok=True); shutil.copy2(src, C.FILES / src.name)
kind = "video" if src.suffix.lower() in (".mp4", ".mov", ".webm") else "image"
if jid == "new": jid = C.queue([opt("--title", src.stem)], kind)[0]
C.mark(jid, status="done", file=src.name, model=opt("--model"), title=opt("--title", src.stem), higgsfield_job=opt("--higgsfield-job"), credits=opt("--credits"), finished=time.time())
print("imported", jid, src.name)
