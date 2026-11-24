"""LAUNCH_TODAY L-07 (NEW-21 / LB-13 / LB-02 / LP2-09): members never see internal labels or provider names.

On 062cbe0b a member saw "Hybrid recall: BM25 + local embeddings, RRF fusion", "owner switch live_web_read_enabled is OFF",
"SSRF-guarded", "flag": "OPERATOR_VIKTOR_WIPE", "uncollected 7: balance empty", "MOCK Instagram delivery only", llm_concurrency and the
live_*_enabled flags in /api/settings, and "xAI credits are used up" on a static page.

A member workspace (buyer tenant) calls every GET route the app serves (generated from the app's routers, path params filled) and the
member CSV export; none of the bodies may carry a rule-6 name. The static pages and the member web views are scanned too.
CONTROLLED: TestClient, no network, no AI."""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from tests._routes import all_routes

PW = "surface-test-password-1"
SKIP_PREFIX = ("/s/", "/api/auth/", "/api/signup", "/api/join", "/preview", "/docs", "/redoc", "/openapi.json", "/api/live/export",
               "/api/owner/", "/mcp")
# rule 6 of LAUNCH_TODAY + the L-07 list. Word-bounded so "mock-up" / "Mockingbird" don't count; MOCK is upper-case on purpose.
BAD = re.compile(r"\bMOCK\b|\bOPERATOR_[A-Z_]{3,}|\buncollected\b|\blive_[a-z_]+_enabled\b|\bllm_concurrency\b|\bBM25\b|\bRRF\b|\bSSRF\b"
                 r"|\bxAI\b|\bHaynes\b|\bKajabi\b|\bap\.j\.[a-z_]|Traceback \(most recent call last\)|File \"[^\"]+\.py\", line \d+")


@pytest.fixture(scope="module")
def member():
    from operator_ai import buyer
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    buyer._RL.clear(); code = buyer.new_invite("l07", 7, "test")
    c = TestClient(app, raise_server_exceptions=False); c.__enter__()
    r = c.post("/api/signup", json={"invite": code, "business": "QA TEST Surface Gym", "display": "QA TEST", "username": "qa-l07",
                                    "password": PW, "accept_terms": True})
    assert r.status_code == 200, r.text
    return {"app": app, "c": c, "tid": r.json()["tenant"]["id"]}


def _fill(path, tid):
    def rep(m):
        name = m.group(1).split(":")[0].lower()
        if name in ("tid", "tenant"): return tid
        if name in ("path", "page", "name", "f", "file", "fname", "slug"): return "x"
        return "1"
    return re.sub(r"\{([^}]+)\}", rep, path)


def _gets(app):
    out = set()
    for r in all_routes(app):
        if "GET" in (getattr(r, "methods", None) or ()) and r.path.startswith("/api/") and not r.path.startswith(SKIP_PREFIX):
            out.add(r.path)
    return sorted(out)


def test_L07_every_member_get_route_is_clean(member):
    c = member["c"]; bad = []; n = 0
    for p in _gets(member["app"]):
        url = _fill(p, member["tid"])
        try: r = c.get(url, follow_redirects=False)   # an /api/* redirect into the web app (e.g. an OAuth callback) is not an API body
        except Exception: continue
        n += 1
        for m in BAD.finditer(r.text):
            bad.append((url, r.status_code, r.text[max(0, m.start() - 50):m.end() + 30]))
    assert n > 120, n
    assert not bad, "\n".join(map(str, bad[:60]))


def test_L07_member_config_and_settings_carry_no_model_state(member):
    c = member["c"]
    cfg = c.get("/api/config").json()
    assert "llm" not in cfg and "llm_concurrency" not in str(cfg), cfg
    s = c.get("/api/settings")
    if s.status_code == 200:
        assert not any(k == "llm_concurrency" or re.fullmatch(r"live_\w+_enabled", k) for k in s.json()), s.json()


def test_L07_ledger_wording_for_an_empty_balance():
    from operator_ai import credit_lots
    src = Path(credit_lots.__file__).read_text(encoding="utf-8")
    assert "Not charged: balance was empty" in src


def test_L07_plan_steps_are_plain_words():
    from operator_ai.agents import coach
    src = Path(coach.__file__).read_text(encoding="utf-8")
    plan = re.search(r"r\.plan\(\[(.*?)\]\)", src, re.S).group(1)     # the step list members see (comments may name the method)
    for w in ("BM25", "RRF", "Hybrid recall", "Rerank", "embeddings", "citation"):
        assert w not in plan, w


ROOT = Path(__file__).resolve().parents[1]
MEMBER_VIEWS = ["Workspace.tsx", "Credits.tsx", "Autopilot.tsx", "Office.tsx"]


def test_L07_static_pages_and_member_views_name_no_provider():
    bad = []
    for p in list((ROOT / "operator_ai").rglob("*.html")) + list((ROOT / "web").glob("*.html")) + list((ROOT / "web" / "public").rglob("*.html")):
        t = p.read_text(encoding="utf-8", errors="ignore")
        for m in re.finditer(r"\bxAI\b|\bGrok\b|\bOPERATOR_[A-Z_]{3,}|\bMOCK\b", t):
            bad.append((str(p.relative_to(ROOT)), t[max(0, m.start() - 40):m.end() + 20]))
    for v in MEMBER_VIEWS:
        p = ROOT / "web" / "src" / "views" / v
        if p.exists():
            t = p.read_text(encoding="utf-8")
            for m in re.finditer(r"live_[a-z_]+_enabled|\bSSRF\b|\bMOCK\b|\bDEMO page\b", t):
                bad.append((v, t[max(0, m.start() - 40):m.end() + 20]))
    con = ROOT / "web" / "src" / "views" / "Console.tsx"
    if con.exists(): assert "Claude, Cursor" not in con.read_text(encoding="utf-8")
    assert not bad, bad
