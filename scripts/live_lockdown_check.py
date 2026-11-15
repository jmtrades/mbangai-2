"""Launch v2 CP-01 live check (anonymous requests only: no sign-in, no account creation, no form submissions).

    python scripts/live_lockdown_check.py [https://mbangai.com]

Checks: no demo sign-in route, /api/config needs auth, probe bodies are short, docs are hidden, the leftover draft and the
§15 cleanup URLs are not served to a stranger, and a logged-out crawl of the public routes finds no unexpected 5xx.
Exit code 1 on any GAP."""
import json, sys, urllib.request, urllib.error

BASE = (sys.argv[1] if len(sys.argv) > 1 else "https://mbangai.com").rstrip("/")
GAPS = []


def get(path, method="GET", body=None, accept="application/json"):
    req = urllib.request.Request(BASE + path, method=method, data=(json.dumps(body).encode() if body is not None else None),
                                 headers={"Accept": accept, "Content-Type": "application/json", "User-Agent": "mbang-lockdown-check"})
    try:
        with urllib.request.urlopen(req, timeout=30) as r: return r.status, r.read().decode("utf-8", "ignore"), dict(r.headers)
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode("utf-8", "ignore"), dict(e.headers)
    except Exception as e:
        return 0, str(e), {}


def check(name, ok, detail=""):
    print(("OK   " if ok else "GAP  ") + name + (f"  [{detail}]" if detail and not ok else ""))
    if not ok: GAPS.append(name)


s, b, h = get("/api/auth/demo", "POST", {"role": "owner"})
check("L1 POST /api/auth/demo is gone", s in (403, 404, 405, 410) and "set-cookie" not in {k.lower() for k in h}, f"{s}")
s, b, _ = get("/api/config"); check("L5 /api/config needs sign-in", s == 401, f"{s}")
s, b, _ = get("/api/source?doc=sop:ad_scaling&start=1&end=100000"); check("F-140 /api/source (course library) needs sign-in", s == 401 and len(b) < 400, f"{s} {len(b)} bytes")
for p in ("/health", "/healthz", "/ready", "/readyz", "/api/health"):
    s, b, _ = get(p)
    try: keys = set(json.loads(b))
    except Exception: keys = {"<not json>"}
    check(f"L6 {p} short body", s in (200, 503) and keys <= {"ok", "ready", "sha"}, f"{s} {sorted(keys)}")
for p in ("/docs", "/redoc", "/openapi.json"):
    s, _, _ = get(p); check(f"docs hidden {p}", s == 404, f"{s}")
for p in ("/s/e67e00667ee5", "/s/78de02c28b76", "/p/kb9b9fd762025/", "/p/k9df3fce2a45d/"):
    s, _, _ = get(p, accept="text/html"); check(f"draft/leftover not public {p}", s in (401, 403, 404, 410), f"{s}")
for p in ("/w/1e2e0020be6118/room", "/w/f65b29b2ac7527/room"):
    s, _, _ = get(p, accept="text/html"); check(f"webinar room not public {p}", s in (401, 403, 404, 410), f"{s}")
s, b, _ = get("/", accept="text/html")
check("home page has no demo sign-in", s == 200 and "Try the demo" not in b and "Pitch demo" not in b and "/api/auth/demo" not in b, f"{s}")
for p in ("/", "/login", "/signup", "/pricing", "/terms", "/privacy", "/robots.txt", "/sitemap.xml", "/nope-404-check", "/api/me", "/api/runs"):
    s, _, _ = get(p, accept="text/html")
    check(f"crawl {p} no 5xx", 0 < s < 500, f"{s}")
print(f"\n{len(GAPS)} GAP(s)")
sys.exit(1 if GAPS else 0)
