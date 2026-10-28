"""Scorecard + key GETs through the PUBLIC URL as owner-live (password from the 600 file, never printed). Counts/status only.
Usage: .venv/bin/python scripts/public_scorecard.py https://<public-url>  -> qa/public_scorecard.json"""
import json, sys, time, pathlib, collections, httpx
ROOT = pathlib.Path(__file__).resolve().parents[1]; BASE = sys.argv[1].rstrip("/")
c = httpx.Client(base_url=BASE, headers={"ngrok-skip-browser-warning": "1"}, timeout=120)
r = c.post("/api/auth/login", json={"username": "owner-live", "password": (ROOT / "data/live_owner_password.txt").read_text().strip()})
assert r.status_code == 200, r.status_code
t = time.time(); sc = c.get("/api/owner/scorecard"); el = round(time.time() - t, 2)
d = sc.json(); rows = d.get("rows", d if isinstance(d, list) else [])
cnt = collections.Counter(x["status"] for x in rows)
out = {"status": sc.status_code, "seconds": el, "counts": cnt, "rows": [{k: x.get(k) for k in ("row", "feature", "status", "how")} for x in rows],
       "other": {k: v for k, v in d.items() if k != "rows"} if isinstance(d, dict) else {}}
json.dump(out, open(ROOT / "qa/public_scorecard.json", "w"), indent=1, default=str)
print(sc.status_code, el, dict(cnt))
for x in rows:
    if x["status"] not in ("REAL_OK",): print(f'  {x["row"]:>3} {x["status"]:<16} {x["feature"][:50]} | {str(x.get("how"))[:110]}')
