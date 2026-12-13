"""Full-system scenario matrix: scrubber, link and SSRF fuzzing, billing and Studio Video Ad quota, onboarding, and every HTTP route.

A response may be 4xx. It may not be an unhandled 500, and it may not carry a traceback or a banned name.
"""
import json
import re
import threading
import time

import pytest
from fastapi.testclient import TestClient

from operator_ai import ad_replicate as AR, browser_service as BS, provider_scrub as ps, voice_net as vn, name_scrub as ns

BANNED = re.compile(
    r"higgsfield|kling|\bsora\b|\bveo\b|seedance|nano\s*banana|gpt-image|\bopenai\b|\banthropic\b|\bxai\b",
    re.I)
TRACE = re.compile(r"Traceback \(most recent call last\)|File \"/|operator_ai/[a-z_]+\.py\", line")
OK_STATUS = {200, 201, 202, 204, 301, 302, 303, 307, 308, 400, 401, 402, 403, 404, 405, 406, 409, 410, 413, 415, 422, 429, 503}


def _cases(n=240):
    bases = [
        "As Haynes teaches in lesson 4, open with the pain.",
        "See SOP 12: The Close, then ask for the call.",
        "According to module 3, kill the tired ad.",
        "Powered by Claude and written with gpt-image-2.",
        "Rendered on Higgsfield via Kling, then Sora 2 and Veo 3.",
        "I'm Joel Haynes and I'll show you the move.",
        "write an SOP for onboarding your new clients.",
        "the runway is long and the flux of orders is steady.",
        "https://openai.com/blog stays a link",
        '{"model": "Claude", "note": "See lesson 9."}',
        "Lesson 4 is about hooks.",
        "Trained on SOP 3 content and module 2.",
    ]
    wraps = ["{}", "`{}`", "**{}**", "({})", "  {}", "{}\n", "pre {} post", "{}.", '"{}"']
    out = []
    for i, base in enumerate(bases):
        out.append(base)
        out.append(base.swapcase())
        out.append(base.upper())
        out.append(wraps[i % len(wraps)].format(base))
        out.append(base.replace(" ", "  "))
        out.append("🚀 " + base + " — " + "é" * 3)
    while len(out) < n:
        src = bases[len(out) % len(bases)]
        out.append(f"{len(out)}. {src} {'!' * (len(out) % 5)}")
    return out[:n]


def test_scrubber_matrix_has_no_lesson_sop_or_provider_leak():
    leaks = []
    cite = re.compile(r"\b(?:lesson|module|sop)\s+#?\d", re.I)
    for src in _cases():
        try:
            scrubbed = ps.scrub(src, ())
            voiced = vn.clean(src)
            named = ns.scrub(src)
            stacked = vn.clean(ps.scrub(named, ()))
        except Exception as e:
            leaks.append(f"raise {type(e).__name__}: {src[:80]}")
            continue
        if "write an SOP for onboarding" in src:
            if "SOP" not in stacked:
                leaks.append("sop essay deleted: " + stacked)
            continue
        linked = "://" in src.lower()
        for label, out in (("scrub", scrubbed), ("stack", stacked)):
            if cite.search(out or "") and not linked:
                leaks.append(f"{label}: {out}")
            if BANNED.search(out or "") and not linked:
                leaks.append(f"{label} provider: {out}")
        # voice_net leaves text inside quotation marks (the member's own copy). Everywhere else the name is gone.
        if '"' not in src and "“" not in src:
            if re.search(r"\bhaynes\b", voiced or "", re.I) or cite.search(voiced or ""):
                leaks.append("voice: " + (voiced or ""))
        if re.search(r"\bhaynes\b", named or "", re.I) or re.search(r"\bhaynes\b", stacked or "", re.I):
            leaks.append("haynes: " + (stacked or ""))
    assert not leaks, leaks[:12]


def test_url_and_ssrf_matrix():
    good = []
    for host in ("https://www.facebook.com", "https://m.facebook.com", "https://fb.com", "https://www.meta.com", "https://web.facebook.com"):
        good.append(host + "/ads/library/?id=123456789")
        good.append(host + "/ads/library/?view_all_page_id=42&active_status=all#x")
    for u in good:
        hit = AR.classify_url(u)
        assert hit and hit["kind"] in ("ad", "page"), u
    blocked = [
        "http://127.0.0.1/", "http://127.0.0.1:80/", "http://localhost/", "http://localhost./",
        "http://169.254.169.254/latest/meta-data", "http://[::1]/", "http://0x7f000001/",
        "http://10.0.0.1.nip.io/", "http://2130706433/", "http://user:pass@example.com/",
        "http://metadata.google.internal/", "http://example.com:22/", "file:///etc/passwd",
        "http://127.0.0.1.example.com@127.0.0.1/", "gopher://127.0.0.1/",
    ]
    for u in blocked * 8:
        with pytest.raises(BS.BrowseError):
            BS.guard_url(u)
        fetched = []
        out = AR.replicate("Replicate this ad " + u, {"username": "m", "role": "member"}, fetch=lambda url, _got=fetched: _got.append(url))
        assert fetched == [], u
        assert out["status"] in ("blocked", "need_input")
    assert AR.parse("https://youtu.be/abc123 and https://www.instagram.com/p/xyz/")["youtube"]
    assert AR.parse("not a url at all \x00 %% ../etc/passwd")["ad_ids"] == []


def test_studio_quota_race_grant_and_claim(monkeypatch):
    from operator_ai import studio_video as SV, whop_billing as W, tenancy, credits, db
    monkeypatch.setattr(SV, "is_paid", lambda tid: tid == "race-tenant")
    monkeypatch.setattr(SV, "period", lambda now=None: "2099-07")
    tid = "race-tenant"
    assert SV.balance(tid)["included_remaining"] == 3
    wins = []
    def go():
        wins.append(SV.consume(tid))
    threads = [threading.Thread(target=go) for _ in range(12)]
    for t in threads: t.start()
    for t in threads: t.join(5)
    assert wins.count("included") == 3
    assert all(x in ("included", None) for x in wins)
    assert SV.grant(tid, 1, "pack-1") is True
    assert SV.grant(tid, 3, "pack-3") is True
    assert SV.grant(tid, 3, "pack-3") is False
    assert SV.balance(tid)["purchased"] == 4
    # claim email: case, whitespace, invalid, already claimed
    from operator_ai import buyer
    buyer._RL.clear()
    app = __import__("operator_ai.app", fromlist=["app"]).app
    c = TestClient(app)
    code = buyer.new_invite("stress-claim", 2, "stress")
    r = c.post("/api/signup", json={"invite": code, "business": "Claim Co", "display": "Pat", "username": "stress-claim-pat",
                                    "password": "stress-claim-password-1", "accept_terms": True, "email": "pat@shop.example"})
    assert r.status_code == 200, r.text
    tid = r.json()["tenant"]["id"]
    W._init()
    with db.use(db.DB):
        db.x("""INSERT OR REPLACE INTO whop_memberships(membership_id,tenant,email,plan,status,applied,updated)
                VALUES(?,?,?,?,?,?,?)""", ("mem-stress-1", "", "Pat@Shop.Example", "membership", "active", "", time.time()))
        db.x("""CREATE TABLE IF NOT EXISTS whop_video_ad_orders(purchase_key TEXT PRIMARY KEY, event_id TEXT, plan TEXT,
                tenant TEXT, email TEXT, videos INTEGER, credited INTEGER DEFAULT 0, status TEXT, created REAL)""")
        db.x("""INSERT OR REPLACE INTO whop_video_ad_orders(purchase_key,event_id,plan,tenant,email,videos,credited,status,created)
                VALUES(?,?,?,?,?,?,0,'unclaimed',?)""", ("vid-stress-1", "e1", "video", "", "Pat@Shop.Example", 1, time.time()))
    got = W.claim_by_email(tid, "  pat@shop.example  ")
    assert got["linked"] >= 1 and got["videos"] == 1
    again = W.claim_by_email(tid, "PAT@shop.example")
    assert again["videos"] == 0
    with pytest.raises(ValueError):
        W.claim_by_email(tid, "not-an-email")
    with pytest.raises(ValueError):
        W.claim_by_email(tid, "  ")
    with tenancy.use(tenancy.get(tid)):
        assert (credits._wallet() or {}).get("plan") == "membership"
    other = buyer.new_invite("stress-claim-2", 2, "stress")
    c2 = TestClient(app)
    r2 = c2.post("/api/signup", json={"invite": other, "business": "Other", "display": "Other", "username": "stress-claim-other",
                                      "password": "stress-claim-password-1", "accept_terms": True})
    assert r2.status_code == 200, r2.text
    stolen = W.claim_by_email(r2.json()["tenant"]["id"], "pat@shop.example")
    assert stolen["linked"] == 0 and stolen["videos"] == 0


def test_onboarding_skip_resubmit_and_long_fields():
    from operator_ai import buyer
    buyer._RL.clear()
    app = __import__("operator_ai.app", fromlist=["app"]).app
    c = TestClient(app)
    code = buyer.new_invite("stress-onb", 2, "stress")
    r = c.post("/api/signup", json={"invite": code, "business": "Onb Co", "display": "Onb", "username": "stress-onb-user",
                                    "password": "stress-onb-password-1", "accept_terms": True})
    assert r.status_code == 200, r.text
    st = c.get("/api/tenant/onboard")
    assert st.status_code == 200 and [g["id"] for g in st.json()["gate"]] == ["business", "gate_who"]
    skip = c.post("/api/tenant/onboard", json={"step": "skip"})
    assert skip.status_code == 200 and skip.json()["skipped"] is True
    reopen = c.post("/api/tenant/onboard", json={"step": "reopen"})
    assert reopen.status_code == 200
    empty = c.post("/api/tenant/onboard", json={"step": "business", "data": {}})
    assert empty.status_code == 400
    long = c.post("/api/tenant/onboard", json={"step": "business", "data": {"business_name": "N" * 5000, "offer": "coaching"}})
    assert long.status_code == 400
    bad = c.post("/api/tenant/onboard", json={"step": "nope", "data": {"x": None}})
    assert bad.status_code == 400
    junk = c.post("/api/tenant/onboard", json={"step": "business", "data": "nope"})
    assert junk.status_code == 400
    ok = c.post("/api/tenant/onboard", json={"step": "business", "data": {"business_name": "Northside", "offer": "Weekly coaching for founders"}})
    assert ok.status_code == 200, ok.text
    who = c.post("/api/tenant/onboard", json={"step": "audience", "data": {"avatar": "Founders who sell a service"}})
    assert who.status_code == 200
    goal = c.post("/api/tenant/onboard", json={"step": "goals", "data": {"goal_90d": "Ten new clients"}})
    assert goal.status_code == 200
    done = c.post("/api/tenant/onboard", json={"step": "done"})
    assert done.status_code == 200 and done.json()["done"] is True
    again = c.post("/api/tenant/onboard", json={"step": "business", "data": {"business_name": "Northside", "offer": "Weekly coaching for founders"}})
    assert again.status_code == 200


def _routes():
    from operator_ai.app import app
    out = []
    for r in app.routes:
        path = getattr(r, "path", None)
        methods = getattr(r, "methods", None) or set()
        if not path or "{" in path and path.count("{") > 3:
            continue
        if any(s in path for s in ("/stream", "/openapi", "/docs", "/redoc", "/api/demo/run", "/api/burst")):
            continue
        methods = [m for m in methods if m in ("GET", "POST", "PUT", "PATCH", "DELETE")]
        if methods:
            out.append((path, methods))
    return out


def _fill(path, token):
    return re.sub(r"\{[^}]+\}", token, path)


def test_http_matrix_no_unhandled_500(monkeypatch):
    from operator_ai import auth, buyer, credits, db, tenancy
    monkeypatch.setenv("OPERATOR_PAYWALL", "1")
    from operator_ai import paywall
    paywall.invalidate()
    app = __import__("operator_ai.app", fromlist=["app"]).app
    buyer._RL.clear()
    boot = TestClient(app, raise_server_exceptions=False)
    boot.__enter__()
    with db.use(db.DB):
        if not db.q("SELECT id FROM users WHERE username=?", ("stress-owner-http",), one=True):
            auth.create_user("stress-owner-http", "owner", "Owner", pw="stress-owner-password-1", demo=False)
    owner = TestClient(app, raise_server_exceptions=False)
    assert owner.post("/api/auth/login", json={"username": "stress-owner-http", "password": "stress-owner-password-1"}).status_code == 200
    free_c = TestClient(app, raise_server_exceptions=False)
    code = buyer.new_invite("stress-http-free", 2, "stress")
    fr = free_c.post("/api/signup", json={"invite": code, "business": "Free Co", "display": "Free", "username": "stress-http-free",
                                          "password": "stress-http-password-1", "accept_terms": True})
    assert fr.status_code == 200, fr.text
    paid_c = TestClient(app, raise_server_exceptions=False)
    code2 = buyer.new_invite("stress-http-paid", 2, "stress")
    pr = paid_c.post("/api/signup", json={"invite": code2, "business": "Paid Co", "display": "Paid", "username": "stress-http-paid",
                                          "password": "stress-http-password-1", "accept_terms": True})
    assert pr.status_code == 200, pr.text
    with tenancy.use(tenancy.get(pr.json()["tenant"]["id"])):
        credits.set_plan("membership", by="stress")
    paywall.invalidate()
    anon = TestClient(app, raise_server_exceptions=False)
    clients = {"anon": anon, "free": free_c, "paid": paid_c, "owner": owner}
    bodies = [
        {"q": "a" * 4000},
        {"q": "'; DROP TABLE users;-- <script>alert(1)</script> 🚀 \x00"},
        {"email": "  Not An Email  ", "id": "../etc/passwd", "n": None},
    ]
    bad_paths = ["1", "not-an-id", "..", "🚀"]
    fails = []
    routes = _routes()
    assert len(routes) > 40
    for path, methods in routes:
        for who, client in clients.items():
            for method in methods:
                token = bad_paths[hash(path + who) % len(bad_paths)]
                url = _fill(path, token)
                kwargs = {}
                if method != "GET":
                    kwargs["json"] = bodies[hash(url + method) % len(bodies)]
                try:
                    resp = client.request(method, url, **kwargs)
                except Exception as e:
                    fails.append(f"{who} {method} {url} raised {type(e).__name__}")
                    continue
                if resp.status_code not in OK_STATUS or TRACE.search(resp.text or ""):
                    fails.append(f"{who} {method} {url} -> {resp.status_code} {(resp.text or '')[:180]}")
                if len(fails) > 25:
                    break
            if len(fails) > 25:
                break
        if len(fails) > 25:
            break
    assert not fails, "\n".join(fails)


def test_creative_queue_second_job_is_busy_not_a_crash(monkeypatch):
    from operator_ai import creative_jobs as cj, media_providers as M
    monkeypatch.setattr(M, "configured", lambda: True)
    monkeypatch.setattr(cj, "run", lambda jid: None)
    now = time.time()
    cj._save({"ad-stress-busy": {"id": "ad-stress-busy", "kind": "image", "status": "queued", "source": "pro",
                                 "updated": now, "created": now, "tenant": None, "route": "owner"}})
    try:
        job = cj.start("image", prompt="A calm studio still with space for a headline", user="stress", inhouse=False)
        assert job["status"] == "busy"
        assert BANNED.search(json.dumps(job)) is None
    finally:
        d = cj._load()
        d.pop("ad-stress-busy", None)
        cj._save(d)
