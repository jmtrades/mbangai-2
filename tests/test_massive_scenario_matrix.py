"""System-wide scenario matrix for a member onboarding wave.

Generated cases (scrubber, intents, SSRF, billing races) plus every registered HTTP route
for four roles and adversarial bodies. A response may be 4xx or a handled 503. It may not
be an unhandled 500, and it may not carry a traceback. An unpaid member never receives a
successful response from a paid route.
"""
import re
import threading
import time
from urllib.parse import quote

import pytest
from fastapi.testclient import TestClient

from operator_ai import ad_replicate as AR, browser_service as BS, launch_soon, nav_intent
from operator_ai import provider_scrub as ps, voice_net as vn
from operator_ai import workspace

TRACE = re.compile(r"Traceback \(most recent call last\)|File \"/|operator_ai/[a-z_]+\.py\", line")
CITE = re.compile(r"\b(?:lesson|module|sop)\s+#?\d", re.I)
UNAMBIG = re.compile(
    r"higgsfield|kling|\bsora\b|\bveo\b|seedance|nano[\s-]*banana|gpt-image|\bopenai\b|open ai|anthropic|"
    r"\bx\.?ai\b|\bhaynes\b|midjourney|dall[-· ]?e",
    re.I)
SKIP = re.compile(r"/stream(?:/|$)|/openapi|/docs|/redoc|/demo/(?:reset|run)|/burst$|/workers/tick|/logout|/revoke|/password")
OK = {200, 201, 202, 204, 301, 302, 303, 307, 308, 400, 401, 402, 403, 404, 405, 406, 409, 410, 413, 415, 422, 429, 503}

TERMS = [
    "Higgsfield", "Kling", "Kling 2.1", "Sora", "Sora 2", "Veo", "Veo 3", "Seedance",
    "Nano Banana", "nano-banana", "Flux", "Runway", "gpt-image", "gpt-image-2", "OpenAI",
    "Open AI", "Anthropic", "Claude", "xAI", "Grok", "Haynes", "Jeremy Haynes", "Midjourney", "DALL-E 3",
]
WRAPS = [
    "{}",
    "Made with {}.",
    "Rendered on {}.",
    "Powered by {}.",
    "**{}** made this.",
    "According to {}, open with the pain.",
    "{{'model': '{}'}}",
    "See {} for the formula.",
    "{}'s draft is the hook.",
    "  {}  ",
    "{}.",
    "pre {} post",
]
CASINGS = (
    lambda s: s,
    lambda s: s.lower(),
    lambda s: s.upper(),
    lambda s: s.swapcase(),
)

PROMPTS = [
    "replicate this winning ad pls",
    "replicat the ad",
    "clone their ads for my offer",
    "make me 50 video ads rn",
    "connect my HighLevel",
    "launch this on Meta Ads",
    "check my Stripe revenue",
    "read this broken URL",
    "write a vsl and a webinar and 3 ads",
    "cold dm script for instagram",
    "cold email for coaches",
    "sales script for the call",
    "audit my landing page",
    "audit my youtube",
    "audit this fathom call",
    "funnel for my coaching offer",
    "",
    "   ",
    "🚀🔥",
    "a" * 8000,
]
URLS = [
    "https://www.facebook.com/ads/library/?id=23851234567890123",
    "https://m.facebook.com/ads/library/?view_all_page_id=99",
    "https://www.tiktok.com/creativecenter/topads/123",
    "https://youtu.be/dQw4w9WgXcQ",
    "https://www.instagram.com/p/abcDEF/",
    "https://fathom.video/share/abc",
    "https://example.com/offer?utm=1",
    "http://127.0.0.1/",
    "http://127.0.0.1:80/latest",
    "http://169.254.169.254/latest/meta-data",
    "http://[::1]/",
    "http://[::ffff:127.0.0.1]/",
    "http://localhost/",
    "http://localhost./",
    "http://0x7f000001/",
    "http://0x7f.0.0.1/",
    "http://2130706433/",
    "http://0177.0.0.1/",
    "file:///etc/passwd",
    "javascript:alert(1)",
    "gopher://127.0.0.1/",
    "http://user:pass@example.com/",
    "http://metadata.google.internal/",
    "http://example.com:22/",
    "http://10.1.2.3/",
    "not a url",
    "",
]
SSRF = [
    "http://127.0.0.1/", "http://127.0.0.1:80/", "https://127.0.0.1/",
    "http://localhost/", "http://localhost./", "http://localhost.localdomain/",
    "http://169.254.169.254/latest/meta-data", "https://169.254.169.254/",
    "http://[::1]/", "http://[::ffff:127.0.0.1]/", "http://0:0:0:0:0:0:0:1/",
    "http://0x7f000001/", "http://0x7f.0.0.1/", "http://2130706433/", "http://0177.0.0.1/",
    "http://10.0.0.1/", "http://192.168.1.1/", "http://172.16.0.1/",
    "file:///etc/passwd", "javascript:alert(1)", "gopher://127.0.0.1/",
    "http://user:secret@127.0.0.1/", "http://metadata.google.internal/computeMetadata/v1/",
    "http://example.com:22/", "http://0.0.0.0/",
]
BODIES = [
    b"",
    b"{",
    b"null",
    b"[]",
    b"0",
    b"true",
    b'"x"',
    b'{"text": null, "id": -1, "name": [], "n": {}, "email": ""}',
    b'{"q": "' + b"\\u0000" + b'"}',
    ("{\"q\": \"" + ("'; DROP TABLE users;-- <script>alert(1)</script> ../etc/passwd 🚀 " * 40) + "\"}").encode(),
    b'{"nested": {"a": {"b": [1, {"c": null}]}}}',
    ("{\"huge\": \"" + ("x" * 20000) + "\"}").encode(),
]
TOKENS = ["1", "nope", "..", "-1", "%00", "🚀"]


def _stack(text):
    return vn.clean(ps.scrub(text, ()))


def _scrub_cases():
    out = []
    for term in TERMS:
        for wrap in WRAPS:
            for cast in CASINGS:
                out.append(cast(wrap.format(term)))
    for n in range(1, 81):
        out.append(f"See lesson {n} for the formula, then add proof.")
        out.append(f"Lesson {n} is about hooks.")
        out.append(f"Trained on SOP {n} content and module {n}.")
        out.append(f"According to Haynes, module {n} says use nano-banana.")
        out.append(f"**Jeremy Haynes** recommends lesson #{n}.")
    return out


def _operations():
    from operator_ai.app import app
    app.openapi()
    seen, out = set(), []

    def add(path, methods):
        if not path or SKIP.search(path):
            return
        for method in methods or ():
            if method not in ("GET", "POST", "PUT", "PATCH", "DELETE"):
                continue
            key = (method, path)
            if key in seen:
                continue
            seen.add(key)
            out.append(key)

    for route in app.routes:
        if getattr(route, "methods", None) and getattr(route, "path", None):
            add(route.path, route.methods)
        for item in getattr(route, "_effective_candidates", None) or []:
            target = item[0] if isinstance(item, (list, tuple)) else item
            if getattr(target, "path", None):
                add(target.path, getattr(target, "methods", None))
    return out


def _fill(path, token):
    return re.sub(r"\{[^}]+\}", token, path)


def _client(role, monkeypatch):
    monkeypatch.setenv("OPERATOR_PAYWALL", "1")
    from operator_ai import auth, buyer, credits, db, paywall, schema, tenancy
    paywall.invalidate()
    app = __import__("operator_ai.app", fromlist=["app"]).app
    with db.use(db.DB):
        schema.init_bound(full=False)
    if role == "unauthenticated":
        return TestClient(app, raise_server_exceptions=False)
    if role == "owner":
        c = TestClient(app, raise_server_exceptions=False)
        with db.use(db.DB):
            db.init()
            auth.init()
            if not db.q("SELECT id FROM users WHERE username=?", ("matrix-owner",), one=True):
                auth.create_user("matrix-owner", "owner", "Owner", pw="matrix-owner-password-1", demo=False)
        assert c.post("/api/auth/login", json={"username": "matrix-owner", "password": "matrix-owner-password-1"}).status_code == 200
        return c
    buyer._RL.clear()
    c = TestClient(app, raise_server_exceptions=False)
    code = buyer.new_invite("matrix-" + role, 2, "matrix")
    signed = c.post("/api/signup", json={
        "invite": code, "business": "Matrix Co", "display": "Pat", "username": "matrix-" + role,
        "password": "matrix-member-password-1", "accept_terms": True, "email": role + "@matrix.example",
    })
    assert signed.status_code == 200, signed.text
    if role == "paid_member":
        with tenancy.use(tenancy.get(signed.json()["tenant"]["id"])):
            credits.set_plan("membership", by="matrix")
        paywall.invalidate()
    return c


def test_scrubber_fuzz_matrix_has_no_leak_and_keeps_ordinary_words():
    cases = _scrub_cases()
    leaks, crashes = [], []
    for src in cases:
        try:
            out = _stack(src)
        except Exception as exc:
            crashes.append(f"{type(exc).__name__}: {src[:80]}")
            continue
        if "://" in src:
            continue
        if UNAMBIG.search(out or "") or (CITE.search(out or "") and CITE.search(src)):
            # Claude and Grok are ordinary enough to stay unless the sentence is about this product.
            # Haynes, lesson numbers and the renderer names are not.
            if re.search(r"\b(?:claude|grok|flux|runway)\b", src, re.I) and not re.search(
                    r"powered by|rendered|made with|higgsfield|haynes|lesson|module|\bsop\s+#?\d|nano|gpt-image|openai|anthropic|\bxai\b",
                    src, re.I):
                continue
            if UNAMBIG.search(out or "") or CITE.search(out or ""):
                leaks.append(out)
    assert not crashes, crashes[:8]
    assert not leaks, leaks[:8]
    kept = {
        "the runway is long and clear.": "the runway is long and clear.",
        "the flux of orders is steady.": "the flux of orders is steady.",
        "Use Claude to write your ads.": "Use Claude to write your ads.",
        "I can't see lesson 4 in my course portal.": "I can't see lesson 4 in my course portal.",
        "write an SOP for onboarding your new clients.": "write an SOP for onboarding your new clients.",
    }
    for src, want in kept.items():
        assert _stack(src) == want
    assert "Haynes" not in (_stack("Haynes' VSL is tight.") or "")
    assert "nano-banana" not in (_stack("Made with nano-banana.") or "").lower()
    assert "Claude" not in (_stack("Anthropic's Claude wrote it.") or "")
    assert len(cases) >= 1500
    print(f"SCENARIOS scrubber {len(cases)}")


def test_intent_prompt_and_ssrf_matrix():
    n = 0
    crashes = []
    blocks = []
    for base in PROMPTS:
        variants = [base, base.upper(), base.swapcase(), "pls " + base, base + " ???", "  " + base + "  "]
        for text in variants:
            n += 1
            try:
                AR.parse(text)
                AR.wants(text)
                AR.route(text)
                launch_soon.which(text)
                nav_intent.match(text)
            except Exception as exc:
                crashes.append(f"{type(exc).__name__} {text[:60]}")
    for url in URLS * 12:
        n += 1
        try:
            AR.classify_url(url)
            AR.parse("replicate this " + url + " and also https://youtu.be/abc " * 3)
        except Exception as exc:
            crashes.append(f"parse {type(exc).__name__} {url[:60]}")
    for url in SSRF:
        n += 1
        fetched = []
        try:
            out = AR.replicate("Replicate this ad " + url, {"username": "m", "role": "member"},
                               fetch=lambda u, _got=fetched: _got.append(u) or {"title": "", "text": ""})
        except Exception as exc:
            crashes.append(f"replicate {type(exc).__name__} {url[:60]}")
            continue
        if fetched:
            crashes.append("fetched " + url)
        if out.get("status") not in ("blocked", "need_input", "ok"):
            crashes.append(f"status {out.get('status')} {url}")
    for url in SSRF * 42:
        n += 1
        try:
            BS.guard_url(url, resolve=False)
            blocks.append("guard allowed " + url)
        except BS.BrowseError:
            pass
        except Exception as exc:
            crashes.append(f"guard {type(exc).__name__} {url}")
        try:
            workspace.check_url(url, resolve=False)
            blocks.append("check allowed " + url)
        except ValueError:
            pass
        except Exception as exc:
            crashes.append(f"check {type(exc).__name__} {url}")
    # a normal public name is not a raw address
    assert workspace.check_url("https://example.com/offer", resolve=False).hostname == "example.com"
    assert not crashes, crashes[:10]
    assert not blocks, blocks[:10]
    assert n >= 1500
    print(f"SCENARIOS intent_ssrf {n}")


# 16 Dec 2026: the four role sweeps take 50 to 105 s each (about 300 s together), which is the whole per-file cap, so the
# file timed out. The sweep is unchanged and still runs for all four roles: one role in each of
# tests/test_massive_scenario_matrix_routes_a.py to _d.py (their own processes in the gate, so a busy machine has room).
# ROLES is checked there so a role cannot be dropped without a test failing.
ROLES = ("unauthenticated", "free_unpaid", "paid_member", "owner")


def route_role_fuzz(role, monkeypatch):
    from operator_ai import paywall
    client = _client(role, monkeypatch)
    ops = _operations()
    assert len(ops) >= 400, len(ops)
    fails, breaches, n = [], [], 0
    for i, (method, path) in enumerate(ops):
        for j, token in enumerate((TOKENS[i % len(TOKENS)], TOKENS[(i + 3) % len(TOKENS)])):
            url = _fill(path, token)
            kwargs = {}
            if method != "GET":
                body = BODIES[(i + j) % len(BODIES)]
                kwargs = {"content": body, "headers": {"content-type": "application/json"}}
            elif j == 1:
                url += "?q=" + quote("'; DROP TABLE users;-- <script>alert(1)</script> 🚀")
            n += 1
            try:
                resp = client.request(method, url, follow_redirects=False, **kwargs)
            except Exception as exc:
                fails.append(f"{role} {method} {url} raised {type(exc).__name__}")
                continue
            if resp.status_code not in OK or TRACE.search(resp.text or ""):
                fails.append(f"{role} {method} {url} -> {resp.status_code} {(resp.text or '')[:160]}")
            # 16 Dec 2026: judge the path the client really sent. The test client folds "/x/.." away before sending, so
            # "/api/credits/resume/.." arrives as "/api/credits" (a page an unpaid member may read) and the app never sees the
            # dots. Checking the unsent text reported a breach that did not happen. A 2xx on any path the paywall does not allow
            # is still a breach, and tests/test_perf1216_portable.py checks that a path that does arrive with dots is refused.
            sent = resp.request.url.path
            if role == "free_unpaid" and resp.status_code < 300 and not paywall.member_may(sent, method):
                breaches.append(f"{method} {url} (sent as {sent}) -> {resp.status_code}")
            if len(fails) > 20:
                break
        if len(fails) > 20:
            break
    assert not fails, "\n".join(fails)
    assert not breaches, "\n".join(breaches[:12])
    assert n >= 800
    print(f"SCENARIOS routes_{role} {n}")


def test_concurrency_quota_claim_and_signup(monkeypatch):
    from operator_ai import buyer, credits, db, studio_video as SV, tenancy, whop_billing as W
    monkeypatch.setattr(SV, "is_paid", lambda tid: str(tid).startswith("matrix-race"))
    monkeypatch.setattr(SV, "period", lambda now=None: "2099-11")
    tid = "matrix-race"
    assert SV.balance(tid)["included_remaining"] == 3
    wins, errors = [], []

    def consume():
        try:
            wins.append(SV.consume(tid))
        except Exception as exc:
            errors.append(str(exc))

    threads = [threading.Thread(target=consume) for _ in range(24)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(8)
    assert not errors, errors
    assert not any("locked" in e.lower() or "busy" in e.lower() for e in errors)
    assert wins.count("included") == 3
    assert all(x in ("included", None) for x in wins)
    assert SV.balance(tid)["included_remaining"] == 0
    assert SV.balance(tid)["purchased"] == 0
    assert SV.grant(tid, 1, "matrix-pack-1") is True
    assert SV.grant(tid, 3, "matrix-pack-3") is True
    assert SV.grant(tid, 3, "matrix-pack-3") is False
    assert SV.balance(tid)["purchased"] == 4
    bought = []

    def spend_extra():
        try:
            bought.append(SV.consume(tid))
        except Exception as exc:
            errors.append(str(exc))

    extra = [threading.Thread(target=spend_extra) for _ in range(8)]
    for t in extra:
        t.start()
    for t in extra:
        t.join(8)
    assert bought.count("purchased") == 4
    assert SV.balance(tid)["purchased"] == 0
    assert SV.balance(tid)["total"] == 0
    assert SV.consume(tid) is None

    buyer._RL.clear()
    app = __import__("operator_ai.app", fromlist=["app"]).app
    c = TestClient(app)
    code = buyer.new_invite("matrix-claim", 2, "matrix")
    signed = c.post("/api/signup", json={
        "invite": code, "business": "Claim Co", "display": "Pat", "username": "matrix-claim-pat",
        "password": "matrix-claim-password-1", "accept_terms": True, "email": "pat@shop.example",
    })
    assert signed.status_code == 200, signed.text
    claim_tid = signed.json()["tenant"]["id"]
    W._init()
    with db.use(db.DB):
        db.x("""INSERT OR REPLACE INTO whop_memberships(membership_id,tenant,email,plan,status,applied,updated)
                VALUES(?,?,?,?,?,?,?)""", ("mem-matrix-1", "", "Pat@Shop.Example", "membership", "active", "", time.time()))
        db.x("""CREATE TABLE IF NOT EXISTS whop_video_ad_orders(purchase_key TEXT PRIMARY KEY, event_id TEXT, plan TEXT,
                tenant TEXT, email TEXT, videos INTEGER, credited INTEGER DEFAULT 0, status TEXT, created REAL)""")
        db.x("""INSERT OR REPLACE INTO whop_video_ad_orders(purchase_key,event_id,plan,tenant,email,videos,credited,status,created)
                VALUES(?,?,?,?,?,?,0,'unclaimed',?)""", ("vid-matrix-1", "e1", "video", "", "Pat@Shop.Example", 1, time.time()))
    got = W.claim_by_email(claim_tid, "  pat@shop.example  ")
    assert got["linked"] >= 1 and got["videos"] == 1
    again = W.claim_by_email(claim_tid, "PAT@shop.example")
    assert again["linked"] == 0 and again["videos"] == 0
    with pytest.raises(ValueError):
        W.claim_by_email(claim_tid, "not-an-email")
    with pytest.raises(ValueError):
        W.claim_by_email(claim_tid, "   ")
    with tenancy.use(tenancy.get(claim_tid)):
        assert (credits._wallet() or {}).get("plan") == "membership"
        assert (credits._wallet() or {}).get("allowance_left", 0) >= 0

    codes = []
    lock = threading.Lock()

    def signup(i):
        try:
            local = TestClient(app, raise_server_exceptions=False)
            invite = buyer.new_invite(f"matrix-burst-{i}", 2, "matrix")
            resp = local.post("/api/signup", json={
                "invite": invite, "business": "Burst", "display": "B", "username": f"matrix-burst-{i}",
                "password": "matrix-burst-password-1", "accept_terms": True,
            })
            with lock:
                codes.append(resp.status_code)
                if TRACE.search(resp.text or "") or resp.status_code >= 500:
                    errors.append(resp.text[:160])
        except Exception as exc:
            errors.append(str(exc))

    burst = [threading.Thread(target=signup, args=(i,)) for i in range(6)]
    for t in burst:
        t.start()
    for t in burst:
        t.join(20)
    assert not errors, errors[:6]
    assert codes and set(codes) <= {200, 429}
    print(f"SCENARIOS concurrency {24 + 8 + 6 + 8}")
