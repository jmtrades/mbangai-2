#!/usr/bin/env python3
"""Quality-gate one downloaded Higgsfield file. Exit 0 = pass, 1 = fail (JSON printed either way).
Usage: .venv/bin/python scripts/creative_gate.py FILE image|video [ASPECT] [--status completed]"""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_ai.creative_gate import check
a = sys.argv[1:]; st = a[a.index("--status") + 1] if "--status" in a else None
pos = [x for x in a if not x.startswith("--") and x != st]
r = check(pos[0], pos[1], pos[2] if len(pos) > 2 else None, st); print(json.dumps(r, indent=1)); sys.exit(0 if r["ok"] else 1)
