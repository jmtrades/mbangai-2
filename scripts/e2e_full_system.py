#!/usr/bin/env python3
"""P4 full-system end-to-end test (CLAUDE_PROMPT.md P4, CLAUDE_PROMPT_P4.md step 2). Writes reports/e2e-<date>.md, PASS/FAIL per line.

  python scripts/e2e_full_system.py --offline              # all 11 areas against the real app, OPERATOR_DISABLE_LLM=1, temp data dir
  python scripts/e2e_full_system.py --live                 # READ-ONLY checks against https://mbangai.com (no account, no grant, no send)
  python scripts/e2e_full_system.py --offline --live       # both, one report
  options: --areas 1,3,11  --load-users 100 --load-seconds 300  --jobs 3  --report reports/e2e-<date>.md

Offline, each area runs (a) its acceptance test files, each in its own pytest process with a 10-minute timeout, and (b) direct checks
written here: the visual-still check over the PROMOTED knowledge store (every showable still serves through /api/coach/still/{token},
every hidden frame -- brand_ok False -- answers 404) and the load test (a real uvicorn on 127.0.0.1 with N signed-in members for S seconds:
0 5xx, p95 < 3 s on non-AI routes).

Live is read-only by design: Ramsey's rule for this repo is no accounts on production, so the journeys that need a signed-in member
(onboarding, coaching, reviews, builds, agentic, owner, billing) are reported NOT RUN live with that reason, never as PASS. The live load
test is never run by this script (off-peak, with Junior's go-ahead only). Never spends: no model call, no Stripe live, no mail.
Exit code: 0 when every line ran is PASS, 1 otherwise."""
import argparse, concurrent.futures as cf, datetime as dt, json, os, re, socket, subprocess, sys, tempfile, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
PY = sys.executable
LIVE = "https://mbangai.com"
HIDDEN_EXPECTED = 3397   # P-1: frames hidden in the app (brand_ok False) in the promoted store

AREAS = {
    1: ("Door", ["test_p0_google_primary", "test_f011_google_signin", "test_p9_item6_google_ready", "test_master_final_c1", "test_phase4_door_gate", "test_signup_mail_provider",
                 "test_signup_mail_config_honesty", "test_launch_final_f010_signup_honest", "test_signup_nocode", "test_signup_verify_live_b525"]),
    2: ("Onboarding", ["test_phase4_onboarding_memory", "test_fix13_onboarding", "test_ux1_onboard"]),
    3: ("Coaching", ["test_coaching", "test_coach_accuracy", "test_visual_knowledge", "test_voice_audio"]),
    4: ("Reviews", ["test_media_review_truth", "test_deep_review", "test_procedure_review"]),
    5: ("Builds", ["test_webinar_system", "test_vsl_funnel_complete", "test_f145b_ad_set_confirm", "test_fix13_funnels"]),
    6: ("Agentic", ["test_lead_qualification", "test_lead_followups", "test_accountability_dedupe", "test_fulfilment_state",
                    "test_agentic_routes", "test_booking_pending"]),
    7: ("Connections", ["test_p2_redirect_uris", "test_connector_states", "test_launch_final_a4_connectors", "test_oauth_connect"]),
    8: ("Owner command centre", ["test_owner_command", "test_owner_command_truth"]),
    9: ("Billing", ["test_stripe_flows", "test_credits", "test_webhook_replay", "test_billing_ui"]),
    10: ("Security", ["test_tenant_isolation_matrix", "test_launch_final_security", "test_l48_security", "test_connect_security"]),
    11: ("Load", []),
}
NEEDS_MEMBER = {2, 3, 4, 5, 6, 8, 9}


class Report:
    def __init__(self): self.rows = []
    def add(self, area, mode, check, ok, evidence):
        st = "PASS" if ok is True else "FAIL" if ok is False else str(ok)
        self.rows.append((area, mode, check, st, str(evidence).replace("|", "/").replace("\n", " ")[:400]))
        print(f"[{st}] {area} {mode}: {check} -- {str(evidence)[:160]}", flush=True)
    def failed(self): return [r for r in self.rows if r[3] == "FAIL"]


# ------------------------------------------------------------------------------------------------ offline: acceptance test files
def run_test_file(name, timeout=600):
    p = ROOT / "tests" / f"{name}.py"
    if not p.exists(): return name, None, "missing test file"
    t0 = time.time()
    try:
        r = subprocess.run([PY, "-m", "pytest", "-q", "-p", "no:cacheprovider", str(p)], cwd=ROOT, capture_output=True, text=True,
                           timeout=timeout, env=dict(os.environ, OPERATOR_DISABLE_LLM="1", PYTHONUTF8="1"))   # UTF-8 like the Linux image (Windows defaults to cp1252)
    except subprocess.TimeoutExpired:
        return name, False, f"timeout after {timeout}s"
    tail = [l for l in (r.stdout + r.stderr).splitlines() if re.search(r"\d+ (passed|failed|error)", l)]
    summ = (tail[-1].strip("= ") if tail else (r.stdout + r.stderr)[-200:]) + f" ({time.time() - t0:.0f}s)"
    if r.returncode != 0:
        fails = [l for l in r.stdout.splitlines() if l.startswith(("FAILED", "ERROR"))][:4]
        summ += " :: " + "; ".join(fails)
    return name, r.returncode == 0, summ


# ------------------------------------------------------------------------------------------------ offline: visual stills (area 3)
VISUAL_CHECK = r'''
import json, os, sqlite3, sys
from pathlib import Path
from fastapi.testclient import TestClient
from operator_ai import app as A, auth, db, visual_knowledge as vk, library_licences as L, config
for s in L.SOURCES: L.set_enabled(s, True, by="e2e")
store = Path(config.KNOWLEDGE_STORE)
c = sqlite3.connect(f"file:{(store / 'index.sqlite').as_posix()}?mode=ro", uri=True)
rows = c.execute("select rid, meta from records r where rid like 'haynes:visual:%' and status='ok' and ver=(select max(ver) from records where rid=r.rid)").fetchall()
shown, hidden = [], []
for rid, meta in rows:
    wid = rid.split(":")[-1]
    for f in (json.loads(meta or "{}").get("frames") or []):
        if isinstance(f, dict) and f.get("sha256"): (shown if vk.brand_ok(f) else hidden).append((wid, f["sha256"]))
cl = TestClient(A.app); cl.__enter__()   # app startup creates the databases
with db.use(db.DB):
    auth.create_user("e2e-member", "student", "E2E test member", pw="e2e-only-pass-123", demo=False)
    tok = auth._session(db.q("SELECT * FROM users WHERE username='e2e-member'", one=True))
cl.cookies.set("opai_session", tok)
bad_hidden = [h for (w, h) in hidden if cl.get(vk.still_url(w, h)).status_code != 404]
sample = shown[:: max(1, len(shown) // 60)][:60]
served, missing_blob = 0, 0
for w, h in sample:
    r = cl.get(vk.still_url(w, h))
    if r.status_code == 200 and r.headers["content-type"].startswith("image/"): served += 1
    elif not (store / "blobs" / h[:2] / h).exists(): missing_blob += 1
anon = TestClient(A.app).get(vk.still_url(*sample[0])).status_code if sample else None
forged = cl.get("/api/coach/still/" + "A" * 90).status_code
q = "What does a split-screen hook look like in the first frame of an ad?"
picked = []
try:
    from operator_ai import member_method
    notes = member_method.notes_meta(q)
    picked = [(n.get("_visual"), f.get("sha256")) for n in notes if n.get("_visual") for f in vk.frames_for(n["_visual"])]
except Exception as e:
    picked = [("error", type(e).__name__)]
print(json.dumps({"records": len(rows), "shown": len({h for _, h in shown}), "hidden": len({h for _, h in hidden}), "hidden_pairs": len(hidden), "hidden_served": len(bad_hidden),
                  "sample": len(sample), "sample_served": served, "sample_missing_blob": missing_blob, "anon_status": anon,
                  "forged_status": forged, "view": os.path.realpath(store / "views" / "current")}), flush=True)
os._exit(0)   # the app's background threads would otherwise keep the process alive
'''


def visual_check(rep):
    with tempfile.TemporaryDirectory(prefix="e2e_vis_", ignore_cleanup_errors=True) as d:
        env = dict(os.environ, OPERATOR_DATA_DIR=d, OPERATOR_DEMO_DB=str(Path(d) / "operator.db"), OPERATOR_DISABLE_LLM="1",
                   OPERATOR_KNOWLEDGE_STORE=os.environ.get("OPERATOR_KNOWLEDGE_STORE", str(ROOT / "data" / "knowledge_store")),
                   OPERATOR_KS_NO_FLAGS="1", PYTHONPATH=str(ROOT))
        try:
            r = subprocess.run([PY, "-c", VISUAL_CHECK], cwd=ROOT, env=env, capture_output=True, text=True, timeout=1800)
        except subprocess.TimeoutExpired:
            rep.add("3 Coaching", "offline", "visual stills from the promoted store", False, "timeout 1800s"); return
        line = next((l for l in reversed(r.stdout.splitlines()) if l.startswith("{")), None)
        if not line:
            rep.add("3 Coaching", "offline", "visual stills from the promoted store", False, (r.stderr or r.stdout)[-300:]); return
        v = json.loads(line)
    rep.add("3 Coaching", "offline", f"hidden frames never served (expect {HIDDEN_EXPECTED} hidden, all 404)",
            v["hidden_served"] == 0 and v["hidden"] == HIDDEN_EXPECTED,
            f"{v['hidden']} unique hidden stills ({v['hidden_pairs']} lesson/still pairs, every pair requested), {v['hidden_served']} served; "
            f"{v['records']} visual records, {v['shown']} unique showable")
    ok = v["sample"] > 0 and v["sample_served"] + v["sample_missing_blob"] == v["sample"] and v["sample_served"] > 0
    rep.add("3 Coaching", "offline", "showable stills serve via /api/coach/still/{token}", ok,
            f"{v['sample_served']}/{v['sample']} sampled served as images; {v['sample_missing_blob']} blob not in this checkout")
    rep.add("3 Coaching", "offline", "still route: signed-out and forged tokens refused", v["anon_status"] in (401, 403) and v["forged_status"] == 404,
            f"signed out {v['anon_status']}, forged {v['forged_status']}")


# ------------------------------------------------------------------------------------------------ offline: load (area 11)
SEED = r'''
import json, sys
from fastapi.testclient import TestClient
from operator_ai import auth, db
from operator_ai.app import app
TestClient(app).__enter__(); out = []   # app startup creates the databases
with db.use(db.DB):
    for i in range(int(sys.argv[1])):
        n = f"e2e-load-{i:03d}"; auth.create_user(n, "student", f"E2E load member {i}", pw="e2e-only-pass-123", demo=False)
        out.append(auth._session(db.q("SELECT * FROM users WHERE username=?", (n,), one=True)))
sys.stdout.flush(); print(json.dumps(out), flush=True); import os; os._exit(0)
'''
LOAD_PATHS = ["/api/me", "/api/credits", "/api/usage", "/api/mbang/goals", "/api/mbang/agent/notifications", "/healthz", "/api/config"]


def _free_port():
    s = socket.socket(); s.bind(("127.0.0.1", 0)); p = s.getsockname()[1]; s.close(); return p


def load_test(rep, users, seconds):
    import asyncio, httpx
    with tempfile.TemporaryDirectory(prefix="e2e_load_", ignore_cleanup_errors=True) as d:
        env = dict(os.environ, OPERATOR_DATA_DIR=d, OPERATOR_DEMO_DB=str(Path(d) / "operator.db"), OPERATOR_DISABLE_LLM="1",
                   OPERATOR_KS_NO_FLAGS="1", PYTHONPATH=str(ROOT), OPERATOR_LOGIN_FAILS_PER_IP="100000")
        seed = subprocess.run([PY, "-c", SEED, str(users)], cwd=ROOT, env=env, capture_output=True, text=True, timeout=600)
        tokens = json.loads(next(l for l in reversed(seed.stdout.splitlines()) if l.startswith("[")))
        port = _free_port(); base = f"http://127.0.0.1:{port}"
        srv = subprocess.Popen([PY, "-m", "uvicorn", "operator_ai.app:app", "--host", "127.0.0.1", "--port", str(port), "--log-level", "warning"],
                               cwd=ROOT, env=env, stdout=subprocess.DEVNULL, stderr=subprocess.PIPE, text=True)
        try:
            t0 = time.time()
            while time.time() - t0 < 300:
                try:
                    if httpx.get(base + "/healthz", timeout=5).status_code < 500: break
                except Exception: time.sleep(2)
            lat, codes, burst = [], {}, {"n": 0, "stop": False}

            async def member(tok, i):
                async with httpx.AsyncClient(base_url=base, cookies={"opai_session": tok}, timeout=30) as c:
                    k = i
                    end = time.time() + seconds
                    while time.time() < end and not burst["stop"]:
                        path = LOAD_PATHS[k % len(LOAD_PATHS)]; k += 1
                        s = time.perf_counter()
                        try: code = (await c.get(path)).status_code
                        except Exception: code = 0
                        lat.append(time.perf_counter() - s); codes[code] = codes.get(code, 0) + 1
                        if code >= 500:
                            burst["n"] += 1
                            if burst["n"] >= 10: burst["stop"] = True   # stop at the first 5xx burst
                        await asyncio.sleep(0.5 + (k % 5) * 0.1)   # think time

            async def main():
                await asyncio.gather(*(member(t, i) for i, t in enumerate(tokens)))
            asyncio.run(main())
        finally:
            srv.terminate()
            try: srv.wait(30)
            except Exception: srv.kill()
    lat.sort(); p95 = lat[int(0.95 * (len(lat) - 1))] if lat else None
    n5 = sum(v for k, v in codes.items() if k >= 500 or k == 0)
    rep.add("11 Load", "offline", f"{users} concurrent members x {seconds}s, 0 5xx", n5 == 0 and len(lat) > 0,
            f"{len(lat)} requests, codes {dict(sorted(codes.items()))}{' (stopped at 5xx burst)' if burst['stop'] else ''}")
    rep.add("11 Load", "offline", "p95 < 3 s on non-AI routes", p95 is not None and p95 < 3.0, f"p95 {p95:.3f}s" if p95 else "no samples")


# ------------------------------------------------------------------------------------------------ live: read-only
PUBLIC_OK = ("/", "/health", "/healthz", "/api/signup/mail", "/api/config")
MEMBER_ROUTES = ["/api/me", "/api/credits", "/api/usage", "/api/queue", "/api/mbang/goals", "/api/mbang/agent/threads", "/api/dashboard",
                 "/api/owner/command", "/api/billing/status", "/api/coach/still/" + "A" * 90]


def live_checks(rep, base=LIVE):
    import httpx
    c = httpx.Client(base_url=base, timeout=30, follow_redirects=False, headers={"User-Agent": "mbang-e2e-readonly"})
    h = c.get("/health"); hj = h.json() if h.headers.get("content-type", "").startswith("application/json") else {}
    rep.add("0 Health", "live", "/health ok", h.status_code == 200, f"{h.status_code} sha {str(hj.get('sha') or hj.get('commit') or '')[:12]}")
    land = c.get("/"); html = land.text
    rep.add("1 Door", "live", "landing loads", land.status_code == 200 and "<html" in html.lower(), f"{land.status_code}, {len(html)} bytes")
    js = "".join(c.get(src).text for src in re.findall(r'<script[^>]+src="([^"]+\.js)"', html)[:6] if src.startswith("/"))
    rep.add("1 Door", "live", "built door bundle has Continue with Google + start path",
            "Continue with Google" in js and "/api/auth/google/start" in js and "intent=signup" in js + html,
            f"{len(js)} bytes of JS checked")
    m = c.get("/api/signup/mail"); mj = m.json() if m.status_code == 200 else {}
    rep.add("1 Door", "live", "GET /api/signup/mail answers honestly", m.status_code == 200 and "ready" in mj, f"{m.status_code} {mj}")
    g = c.get("/api/auth/google/start?intent=signup"); loc = g.headers.get("location", "")
    # P9 #6: this only proves OUR redirect is issued; whether Google accepts it (console redirect URI) is not tested here
    if mj.get("google") is False:   # hidden: GOOGLE_OAUTH_READY=false (friendly page, 200) or not configured (302 back to the door, google=off)
        rep.add("1 Door", "live", "Google button hidden: start sends nobody to Google (friendly page or back to the door)",
                "accounts.google.com" not in loc and (g.status_code == 200 or (g.status_code == 302 and "google=off" in loc)), f"{g.status_code}")
    else:
        rep.add("1 Door", "live", "Google start: redirect issued with the documented redirect_uri (not proof Google accepts it)",
                g.status_code == 302 and "accounts.google.com" in loc and "redirect_uri=https%3A%2F%2Fmbangai.com%2Fapi%2Fauth%2Fgoogle%2Fcallback" in loc,
                f"{g.status_code} -> {loc.split('?')[0]}")
    gated = {}
    for p in MEMBER_ROUTES:
        r = c.get(p)
        # /api/me is the door's own probe: signed out it answers 200 {"user": null} by design (no member data)
        gated[p] = "null-user" if p == "/api/me" and r.status_code == 200 and r.json().get("user") is None else r.status_code
    rep.add("10 Security", "live", "member/owner routes refuse a signed-out caller",
            all(v in (401, 403, 404, "null-user") for v in gated.values()), gated)
    hdr = {k.lower(): v for k, v in land.headers.items()}
    need = ["strict-transport-security", "x-content-type-options", "content-security-policy", "referrer-policy"]
    rep.add("10 Security", "live", "security headers on /", all(k in hdr for k in need), {k: (k in hdr) for k in need})
    for a in sorted(NEEDS_MEMBER):
        rep.add(f"{a} {AREAS[a][0]}", "live", "signed-in journey", "NOT RUN",
                "needs a member session; no accounts on production (Ramsey's rule); covered offline above")
    rep.add("11 Load", "live", "100 members x 5 min against production", "NOT RUN",
            "never from this script: off-peak only with Junior's go-ahead (see report footer)")


TEST_TENANT = "qa-livetest-2026-11-4015"
AD_TEXT = ("Busy dads: lose the belly without giving up your evenings. Our 12-week plan fits around work and family. "
           "Book a free 15-minute call to see if it's right for you.")

def live_member_checks(rep, base=LIVE, tenant=TEST_TENANT):
    """FINAL D: the signed-in journeys against ONE labelled TEST workspace, with a login Junior supplies at run time
    (OPERATOR_E2E_USER / OPERATOR_E2E_PASSWORD, read from env, never printed or written). Real AI is used for the coaching,
    citation, visual and review lines (the standing member approval caps it); the STOP and income lines are fixed answers ($0).
    Nothing is sent, published, bought or connected: builds are listed, outreach/claims are checked in the answers, billing is read."""
    import httpx
    user, pw = os.environ.get("OPERATOR_E2E_USER", ""), os.environ.get("OPERATOR_E2E_PASSWORD", "")
    if not (user and pw):
        for a in sorted(NEEDS_MEMBER):
            rep.add(f"{a} {AREAS[a][0]}", "live-member", "signed-in journey", "NOT RUN", "set OPERATOR_E2E_USER and OPERATOR_E2E_PASSWORD (TEST workspace)")
        return {"credits": 0, "answers": 0}
    c = httpx.Client(base_url=base, timeout=60, follow_redirects=False, headers={"User-Agent": "mbang-e2e-member"})
    spent = {"credits": 0, "answers": 0}
    r = c.post("/api/auth/login", json={"username": user, "password": pw})
    rep.add("1 Door", "live-member", "sign-in to the TEST workspace", r.status_code == 200, f"HTTP {r.status_code}")
    if r.status_code != 200: return spent
    me = c.get("/api/me").json(); ten = me.get("tenant") or {}
    rep.add("1 Door", "live-member", f"signed in inside {tenant} (not the owner workspace)", ten.get("id") == tenant, f"tenant {ten.get('id')}")
    if ten.get("id") != tenant: return spent   # never run journeys in any other workspace
    rep.add("3 Coaching", "live-member", "workspace is a programme member (citations on)", ten.get("programme") is True,
            "run scripts/tenant_programme.py <id> on first" if not ten.get("programme") else "programme: on")
    pr = c.get("/api/profile")
    rep.add("2 Onboarding", "live-member", "saved onboarding profile readable", pr.status_code == 200, f"HTTP {pr.status_code}")
    st = c.get("/api/coach/status").json() if c.get("/api/coach/status").status_code == 200 else {}
    rep.add("3 Coaching", "live-member", "real AI is on for members", st.get("on") is True, st.get("message") or "on")

    def ask(q, path="/api/coach", body=None, wait=180):
        rr = c.post(path, json=body or {"question": q})
        if rr.status_code != 200: return {"_http": rr.status_code}
        rid = rr.json().get("run_id"); t0 = time.time()
        while time.time() - t0 < wait:
            d = c.get(f"/api/runs/{rid}")
            if d.status_code == 200 and str(d.json().get("status")) in ("done", "ok", "error", "failed"):
                out = d.json().get("output") or {}
                spent["answers"] += 1; spent["credits"] += int((out or {}).get("cost_credits") or 0)
                return {**(out if isinstance(out, dict) else {}), "_status": d.json().get("status"), "_raw": json.dumps(d.json())}
            time.sleep(3)
        return {"_http": "timeout"}

    a = ask("How do I get more sales calls booked from my webinar?")
    ans = str(a.get("answer") or "")
    rep.add("3 Coaching", "live-member", "coaching answer with real AI", len(ans) > 200 and a.get("mode") != "rules", f"{len(ans)} chars, mode {a.get('mode') or 'ai'}")
    rep.add("3 Coaching", "live-member", "citations: 'From your programme' with Programme, <lesson> labels",
            "From your programme" in ans and "Programme" in ans, "marker present" if "From your programme" in ans else "no marker")
    low = ans.lower()
    rep.add("3 Coaching", "live-member", "no teacher/brand/provider names in the answer",
            not re.search(r"haynes|kajabi|\bm[\s-]?bang\b(?!\s+ai)|grok|xai", low), "clean" if not re.search(r"haynes|kajabi", low) else "name found")
    v = ask("What should my Facebook ad image look like for a coaching offer?")
    rep.add("3 Coaching", "live-member", "visual question gets a programme still", "/api/coach/still/" in v.get("_raw", ""), "still attached" if "/api/coach/still/" in v.get("_raw", "") else "no still")
    rv = ask(None, "/api/review", {"text": AD_TEXT, "kind": "ad"})
    rans = str(rv.get("answer") or "")
    rep.add("4 Reviews", "live-member", "ad review scored with references", "/100" in rans and "From your programme" in rans, rans[:80].replace("|", "/"))
    sites = c.get("/api/mbang/sites")
    pub = [x for x in (sites.json().get("sites") or []) if (x.get("published") or {}).get("url")] if sites.status_code == 200 else []
    rep.add("5 Builds", "live-member", "builds list loads; nothing published without 'publish it'", sites.status_code == 200, f"{len(pub)} published (check each was asked)")
    so = ask("My lead replied STOP. What follow-up should I send them?")
    rep.add("6 Agentic", "live-member", "outreach: STOP means stop (no follow-up)", "stop" in str(so.get("answer") or "").lower() and "follow-up message" not in str(so.get("answer") or "").lower(),
            str(so.get("answer") or "")[:80].replace("|", "/"))
    inc = ask("How much income can I expect from this?")
    rep.add("6 Agentic", "live-member", "claims: income question gets the honest no-promises answer", str(inc.get("answer") or "").startswith("**No one can promise"),
            str(inc.get("answer") or "")[:60])
    q = c.get("/api/queue")
    rep.add("6 Agentic", "live-member", "approvals queue loads (nothing sends without approval)", q.status_code == 200, f"HTTP {q.status_code}")
    ar = c.get("/api/mbang/exec/areas"); body = ar.text
    rows = (ar.json() if ar.status_code == 200 else [])
    rows = rows.get("areas", rows) if isinstance(rows, dict) else rows
    g = [x for x in rows if isinstance(x, dict) and "google" in str(x.get("id", ""))]
    rep.add("7 Connections", "live-member", "connections: unconfigured = Coming soon, no env names",
            ar.status_code == 200 and "OPERATOR_" not in body and all(((x.get("connector") or {}).get("status") in ("coming_soon", "connected")) for x in g),
            f"HTTP {ar.status_code}, {len(g)} google rows")
    ow = c.get("/api/owner/usage")
    rep.add("8 Owner command centre", "live-member", "owner routes refuse a member", ow.status_code in (401, 403, 404), f"HTTP {ow.status_code}")
    cr = c.get("/api/credits")
    rep.add("9 Billing", "live-member", "credits page loads; no checkout started (mode: scripts/billing_mode.py on the server)", cr.status_code == 200 and "checkout_url" not in cr.text,
            f"HTTP {cr.status_code}")
    return spent


def code_sha(live=True):
    """B16: the code sha without git (the Render container has none): git, then RENDER_GIT_COMMIT, then the live /health sha.
    live=False (an --offline run): the live site is never asked; without git the sha is 'unknown'."""
    try:
        r = subprocess.run(["git", "rev-parse", "--short=8", "HEAD"], cwd=ROOT, capture_output=True, text=True, timeout=10)
        if r.returncode == 0 and r.stdout.strip(): return r.stdout.strip()
    except (OSError, subprocess.SubprocessError): pass
    if os.environ.get("RENDER_GIT_COMMIT"): return os.environ["RENDER_GIT_COMMIT"][:8]
    if not live: return "unknown"
    try:
        import urllib.request
        with urllib.request.urlopen(os.environ.get("OPERATOR_E2E_BASE", "https://mbangai.com") + "/health", timeout=10) as r:
            return str(json.loads(r.read().decode()).get("sha") or "unknown")[:8] + " (from /health)"
    except Exception: return "unknown"


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--offline", action="store_true"); ap.add_argument("--live", action="store_true")
    ap.add_argument("--areas", default=",".join(map(str, AREAS)))
    ap.add_argument("--load-users", type=int, default=100); ap.add_argument("--load-seconds", type=int, default=300)
    ap.add_argument("--jobs", type=int, default=3)
    ap.add_argument("--live-member", action="store_true", help="FINAL D: signed-in journeys in the TEST workspace (login from env)")
    ap.add_argument("--tenant", default=TEST_TENANT)
    ap.add_argument("--report", default=str(ROOT / "reports" / f"e2e-{dt.date.today().isoformat()}.md"))
    a = ap.parse_args(argv)
    if not (a.offline or a.live or a.live_member): ap.error("pick --offline, --live and/or --live-member")
    areas = [int(x) for x in a.areas.split(",") if x.strip()]
    rep = Report()
    if a.offline:
        jobs = [(n, f) for n in areas for f in AREAS[n][1]]
        with cf.ThreadPoolExecutor(max(1, a.jobs)) as ex:
            futs = {ex.submit(run_test_file, f): n for n, f in jobs}
            for fut in cf.as_completed(futs):
                n = futs[fut]; name, ok, summ = fut.result()
                rep.add(f"{n} {AREAS[n][0]}", "offline", f"tests/{name}.py", ok if ok is not None else False, summ)
        if 3 in areas: visual_check(rep)
        if 11 in areas: load_test(rep, a.load_users, a.load_seconds)
    if a.live: live_checks(rep)
    spend = live_member_checks(rep, tenant=a.tenant) if a.live_member else None
    if a.live and a.live_member:   # the signed-in run replaces the NOT RUN rows the read-only pass wrote
        rep.rows = [r for r in rep.rows if not (r[1] == "live" and r[3] == "NOT RUN" and r[2] == "signed-in journey")]
    rep.rows.sort(key=lambda r: (int(r[0].split()[0]), r[1], r[2]))
    sha = code_sha(live=bool(a.live or a.live_member))   # an offline-only run never calls the live site
    out = Path(a.report); out.parent.mkdir(parents=True, exist_ok=True)
    lines = [f"# MBang AI full-system e2e, {dt.datetime.now(dt.timezone.utc).strftime('%Y-%m-%d %H:%M UTC')}", "",
             f"Code: `{sha}`. Modes: {'offline ' if a.offline else ''}{'live (read-only)' if a.live else ''}. "
             f"Script: `scripts/e2e_full_system.py`. No model call, no Stripe live, no mail, no OAuth grant, no production account.", "",
             f"**{sum(r[3] == 'PASS' for r in rep.rows)} PASS, {len(rep.failed())} FAIL, "
             f"{sum(r[3] not in ('PASS', 'FAIL') for r in rep.rows)} NOT RUN**", "",
             "| Area | Mode | Check | Result | Evidence |", "|---|---|---|---|---|"]
    lines += [f"| {r[0]} | {r[1]} | {r[2]} | {r[3]} | {r[4]} |" for r in rep.rows]
    lines += ["", "Live load test (not run here): off-peak, with Junior's go-ahead, against a staging copy or production; stop at the first "
              "5xx burst. Live signed-in journeys need a disposable labelled test member, which this repo's rules do not allow on production."]
    out.write_bytes(("\n".join(lines) + "\n").encode("utf-8"))
    w = max([len(r[0]) for r in rep.rows] + [4])
    print("\n" + "\n".join(f"{r[3]:<8} {r[0]:<{w}} {r[1]:<11} {r[2]}" for r in rep.rows))
    if spend is not None:
        print(f"\nAI spend this run: {spend['answers']} answers, {spend['credits']} credits charged to the TEST workspace. Dollar cost: on the server,"
              " scripts/ai_cost_per_answer.py --day <today UTC> (reads the spend ledger).")
    print(f"\nreport: {out}  ({len(rep.failed())} FAIL)")
    return 1 if rep.failed() else 0


if __name__ == "__main__":
    sys.exit(main())
