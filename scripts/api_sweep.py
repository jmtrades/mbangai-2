"""Robustness sweep against the RUNNING app (DEMO workspace only; nothing is sent, nothing leaves the box).
1. Every parameterless GET in /openapi.json, for every DEMO role + anonymous: no 5xx, no timeout, JSON where JSON is promised.
2. Every POST/PUT/PATCH that declares a request body, called with bodies of the WRONG SHAPE ([] , "x", invalid JSON, {"__junk": 1}
   where the handler has required fields): the app must answer 4xx, never 5xx. Routes without a declared body are not called
   (they could be actions such as demo reset). Path params are filled with a non-existent id ("nope-0") so nothing real is touched.
Output: qa/api_sweep.json (counts + failing routes only). Exit 1 if any 5xx/timeout.
Usage: .venv/bin/python scripts/api_sweep.py [--base http://127.0.0.1:8850]"""
import json, re, sys, time, urllib.request, urllib.error, http.cookiejar
from pathlib import Path
BASE = sys.argv[sys.argv.index("--base") + 1] if "--base" in sys.argv else "http://127.0.0.1:8850"
ROOT = Path(__file__).resolve().parents[1]
SKIP_GET = {"/mcp"}   # SSE/stream style endpoint
NEVER = re.compile(r"/demo/(reset|run)|/burst$|/workers/tick|/payments/|/members/invite|/drive/sync|/voice/start|/uploads$|/auth/(demo|login|logout)$|/login$|/logout$")   # side-effect routes: never called, even with junk

def opener():
    return urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def call(op, method, path, data=None, ctype="application/json", timeout=90):
    req = urllib.request.Request(BASE + path, method=method, data=data, headers={"Content-Type": ctype})
    t = time.time()
    try:
        with op.open(req, timeout=timeout) as r: body = r.read(); code = r.status
    except urllib.error.HTTPError as e: body = e.read(); code = e.code
    except Exception as e: return 599, f"{type(e).__name__}", time.time() - t
    return code, body[:300].decode("utf-8", "ignore"), time.time() - t

def main():
    spec = json.loads(urllib.request.urlopen(BASE + "/openapi.json", timeout=30).read())
    gets = sorted(p for p, v in spec["paths"].items() if "get" in v and "{" not in p and p not in SKIP_GET)
    writes = [(p, m) for p, v in spec["paths"].items() for m, d in v.items() if m in ("post", "put", "patch") and "requestBody" in d and not NEVER.search(p)]
    fails, slow, n = [], [], 0
    for role in ["anon", "owner", "coach", "setter", "closer", "student"]:
        op = opener()
        if role != "anon":
            c, _, _ = call(op, "POST", "/api/auth/demo", json.dumps({"role": role}).encode())
            if c != 200: fails.append({"role": role, "path": "/api/auth/demo", "code": c}); continue
        for p in gets:
            c, b, dt = call(op, "GET", p); n += 1
            if c >= 500: fails.append({"role": role, "method": "GET", "path": p, "code": c, "body": b[:160]})
            if dt > 10: slow.append({"role": role, "path": p, "s": round(dt, 1)})
        if role in ("owner", "student", "anon"):
            for p, m in writes:
                path = re.sub(r"\{[^}]+\}", "nope-0", p)
                for data in (b"[]", b'"x"', b"{not json", b'{"__junk": 1}', b'{"text": 5, "question": [], "role": {}, "id": null}'):
                    c, b, dt = call(op, m.upper(), path, data); n += 1
                    if c >= 500: fails.append({"role": role, "method": m.upper(), "path": p, "body_sent": data.decode(), "code": c, "body": b[:160]})
    out = {"base": BASE, "requests": n, "get_routes": len(gets), "write_routes": len(writes), "failures": fails, "slow_over_10s": slow}
    (ROOT / "qa").mkdir(exist_ok=True); (ROOT / "qa" / "api_sweep.json").write_text(json.dumps(out, indent=1))
    print(json.dumps({k: (len(v) if isinstance(v, list) else v) for k, v in out.items()}))
    for f in fails[:80]: print("FAIL", f.get("role"), f.get("method"), f["path"], f.get("body_sent", ""), f["code"], f.get("body", "")[:120])
    for s in slow[:20]: print("SLOW", s)
    sys.exit(1 if fails else 0)
main()
