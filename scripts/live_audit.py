"""Real-data audit (21 Oct 21:07 order, Phase 1 B). Signs in as the real non-demo owner (password read from
data/live_owner_password.txt, never printed) and calls each route Junior uses. For every response it records the HTTP status, the
size, and whether it contains DEMO markers ("(DEMO)", ".demo@example.invalid", "act_DEMO", "_DEMO_", "demo": true/1).
Output: data/audit/live_audit.json. The output and stdout carry counts only, never row contents."""
import http.cookiejar, json, re, sys, urllib.request, urllib.error
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; BASE = "http://127.0.0.1:8850"
MARK = re.compile(r"\(DEMO\)|\.demo@example\.invalid|act_DEMO|_DEMO_|DEMO \||\"demo\":\s*(?:true|1)\b|fixture", re.I)

OPENER = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(http.cookiejar.CookieJar()))
def call(tok, method, path, body=None):
    req = urllib.request.Request(BASE + path, method=method, data=None if body is None else json.dumps(body).encode(),
                                 headers={"Content-Type": "application/json", **({"Authorization": f"Bearer {tok}"} if tok else {})})
    try:
        with OPENER.open(req, timeout=120) as r: txt = r.read().decode("utf-8", "ignore"); code = r.status
    except urllib.error.HTTPError as e: txt = e.read().decode("utf-8", "ignore"); code = e.code
    return code, txt

def _cleanup_run(rid):
    import sqlite3, time
    c = sqlite3.connect(ROOT / "data" / "operator.db")
    for _ in range(120):
        r = c.execute("SELECT status FROM runs WHERE id=?", (rid,)).fetchone()
        if r and r[0] in ("done", "error"): break
        time.sleep(1)
    time.sleep(1)
    with c:
        c.execute("DELETE FROM runs WHERE id=? AND agent='coach'", (rid,))
        c.execute("DELETE FROM audit WHERE target=?", (f"run:{rid}",))
    c.close()

def main():
    pw = (ROOT / "data" / "live_owner_password.txt").read_text().strip()
    code, txt = call(None, "POST", "/api/auth/login", {"username": "owner-live", "password": pw}); tok = json.loads(txt).get("token") if code == 200 else sys.exit(f"login failed {code}")
    me = json.loads(call(tok, "GET", "/api/me")[1])
    gets = ["/api/me", "/api/dashboard", "/api/students", "/api/leads", "/api/clients", "/api/queue", "/api/actions", "/api/runs",
            "/api/projects", "/api/threads", "/api/profile", "/api/memories", "/api/skills", "/api/workers", "/api/connectors",
            "/api/integrations", "/api/mcp/tokens", "/api/channels/status", "/api/owner/personality", "/api/owner/kb", "/api/owner/queries",
            "/api/owner/members", "/api/owner/alerts", "/api/calls", "/api/minis", "/api/accountability/summary", "/api/ads/account",
            "/api/kb", "/api/corpus", "/api/settings", "/api/live/summary", "/api/live/prospects", "/api/live/diagnostic",
            "/api/live/lead-rescue", "/api/live/setter-audit", "/api/live/skool", "/api/live/logins", "/api/diagnostic/demo", "/api/coaching/demo",
            "/api/connectors/meta_ads/campaigns", "/api/connectors/ghl/pipeline", "/api/evals", "/api/audit", "/api/handover"]
    # plus every other parameter-free GET the app exposes (owner endpoints), so nothing new slips past the 0-marker target
    try:
        spec = json.loads(call(tok, "GET", "/openapi.json")[1])
        gets += sorted(p for p, ops in spec.get("paths", {}).items() if "get" in ops and "{" not in p and p.startswith("/api/") and p not in gets
                       and not p.startswith(("/api/auth/", "/api/live/export")) and "stream" not in p)
    except Exception: pass
    mu = me.get("user", me); out = {"user": {"role": mu.get("role"), "demo": mu.get("demo"), "features": len(me.get("features", []))}, "routes": {}}
    for p in gets:
        code, txt = call(tok, "GET", p)
        out["routes"][p] = dict(code=code, bytes=len(txt), demo_markers=len(MARK.findall(txt)))
    posts = {"/api/coach": {"question": "How do I raise my webinar show-up rate?"},
             "/api/guardrail/check": {"text": "We guarantee results"},
             "/api/search?q=webinar": None}
    for p, b in posts.items():
        code, txt = call(tok, "POST" if b is not None else "GET", p, b)
        out["routes"][p] = dict(code=code, bytes=len(txt), demo_markers=len(MARK.findall(txt)), cited=txt.count('"licence"') + txt.count('"cite'))
        if p == "/api/coach":   # the audit's own coach run is not a real query: remove it so Recent queries stays real-only
            try:
                rid = json.loads(txt).get("run_id")
                if rid: _cleanup_run(int(rid))   # waits for the background run to finish first
            except Exception: pass
    (ROOT / "data" / "audit").mkdir(parents=True, exist_ok=True)
    (ROOT / "data" / "audit" / "live_audit.json").write_text(json.dumps(out, indent=1))
    out["total_markers"] = sum(r["demo_markers"] for r in out["routes"].values()); out["routes_checked"] = len(out["routes"])
    out["with_markers"] = sorted(p for p, r in out["routes"].items() if r["demo_markers"])
    (ROOT / "data" / "audit" / "live_audit.json").write_text(json.dumps(out, indent=1))
    for p, r in out["routes"].items(): print(f"{r['code']} {r['bytes']:>8} demo={r['demo_markers']:<4} {p}")
    print(out["user"])

if __name__ == "__main__": main()
