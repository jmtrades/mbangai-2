#!/usr/bin/env python3
"""Box-side prospect scan runner. Verifies a candidates JSON (found by web/social search) and writes DATA_DIR/prospects/latest.json + CSV.
Usage: .venv/bin/python scripts/prospect_scan.py CANDIDATES.json [--csv OUT.csv] [--snapshot]
Never logs in, never DMs, never collects emails/phones. Rows are labelled DEMO DATA, public sources, not contacted."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_ai import prospect_scan as P
a = sys.argv[1:]
cands = json.loads(Path(a[0]).read_text())
rows = P.verify(cands)
csvp = a[a.index("--csv") + 1] if "--csv" in a else None
good = P.save(rows, csvp)
if "--snapshot" in a: P.SNAPSHOT.write_text(P.LIVE.read_text())
print(f"verified {len(good)}/{len(rows)}; dropped: " + ", ".join(f"{r['name']} ({r['verified_status']})" for r in rows if not r.get("ok")))
