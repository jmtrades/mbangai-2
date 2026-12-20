"""Addendum section 1 (8 Nov 2026; the addendum's spelling is a typo corrected by the user): every customer-facing surface names the
product exactly "MBang AI". This file checks the surfaces the brand stream changed (docs/BRAND_INVENTORY.md lists every one):
(a) the served door/app HTML, the PWA manifest, the sign-up / reset mail template, the classic UI, lib/brand.ts and the Python brand
    helper say "MBang AI" and none of the stale product names this stream removed ("Operator" as a product name, "Operator AI",
    "Operator coach"); white-label pages a member publishes (hosted VSL, webinar registration) carry the MEMBER's business name, not
    the platform name, and never a person's name;
(b) the misspelling (M-B-a-n-k) appears nowhere in operator_ai/, web/src/, scripts/ or tests/ except in assertions of its absence;
(c) authentic historical attribution and identity strings deliberately kept are still present (so a later rename cannot erase them).
Offline: temp data dir from conftest, AI off, no network."""
import io, json, re, time, zipfile
from pathlib import Path
import pytest
from fastapi.testclient import TestClient

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web"
DIST = WEB / "dist"
BRAND = "MBang AI"
TYPO = "MB" + "ank"   # built at runtime so this file holds no literal copy of the misspelling
STALE = re.compile(r"\bOperator AI\b|\bOperator coach\b|(?<![\w-])Operator(?![\w-])")   # the old product name (capital-O noun)
PERSON = re.compile(r"\bM[\s-]?Bang(?!\s+AI\b)|\bHaynes\b|\bFladlien\b", re.I)          # a person, as opposed to the product name
TEACHER_IDENTITY = re.compile(r"exactly how he would|in his voice|official AI of|I'?m MBang\b(?!\s+AI)", re.I)
needs_dist = pytest.mark.skipif(not (DIST / "index.html").exists() or not (DIST / "door.html").exists(),
                                reason="web/dist not built: run `cd web && npm run build` (the served HTML/JS is the thing under test)")

def _strip_comments(t):
    return re.sub(r"//.*$", "", re.sub(r"/\*[\s\S]*?\*/", "", t), flags=re.M)

# ------------------------------------------------------------------ (a) UI single source of truth
def test_brand_ts_constants_are_the_product_name():
    t = (WEB / "src/lib/brand.ts").read_text(encoding="utf-8")
    assert 'export const PRODUCT_BRAND = "MBang AI";' in t
    assert "export const OWNER_BRAND = PRODUCT_BRAND;" in t and "export const NEUTRAL_BRAND = PRODUCT_BRAND;" in t
    code = _strip_comments(t)
    assert not STALE.search(code), STALE.search(code)
    # the old taglines promised visible citations and a teacher's voice; both are gone
    for old in ("Get the method, cited.", "with the lesson named", "(cited)", "with citations", "in his voice", '"him."', "MBang's method"):
        assert old not in code, old
    assert "Get a straight answer." in code and "not a person" in code

def test_ui_sources_have_no_stale_product_name():
    bad = []
    files = list((WEB / "src").rglob("*.ts*")) + [WEB / "index.html", WEB / "door.html", WEB / "public/manifest.webmanifest", WEB / "public/media/tour.vtt"]
    for p in files:
        if p.name.startswith("Goal"): continue   # the goal-engine stream's files are covered by its own tests
        t = p.read_text(encoding="utf-8", errors="ignore")
        if p.suffix in (".ts", ".tsx"): t = _strip_comments(t)
        bad += [f"{p.relative_to(WEB)}: {m.group(0)}" for m in STALE.finditer(t)]
    assert not bad, bad

def test_ui_scrub_keeps_the_product_name_and_still_removes_the_person():
    t = (WEB / "src/lib/scrub.ts").read_text(encoding="utf-8")
    assert r"(?:'s)?\b(?!\s+AI\b)/gi;" in t          # NAME scrub: "MBang AI" passes, "MBang" / "MBang's" do not
    js = (WEB / "scripts/door-assets.mjs").read_text(encoding="utf-8")
    assert "const owner = /Haynes|" in js and r"M-?Bang(?! AI\b)" in js   # the public door may carry the product name, nothing else

# ------------------------------------------------------------------ (a) served HTML, manifest, door bundle
@pytest.fixture(scope="module")
def app_client():
    from operator_ai.app import app
    c = TestClient(app); c.__enter__()
    yield c

@needs_dist
def test_served_door_and_app_html_and_manifest(app_client):
    for path in ("/preview/door.html", "/preview/", "/"):
        h = app_client.get(path).text
        # 15 Nov: the public landing's title leads with the brand and may carry the positioning line after a colon
        assert re.search(r"<title>MBang AI(: [^<]+)?</title>", h) and 'name="application-name" content="MBang AI"' in h, path
        assert not STALE.search(h) and TYPO not in h, path
    m = app_client.get("/preview/manifest.webmanifest").json()
    assert m["name"] == BRAND and m["short_name"] == BRAND and m["description"].startswith(BRAND)
    assert not any(STALE.search(str(v)) for v in m.values())
    # the public door bundle (the only files a signed-out visitor may load) names the product, with no stale name or person
    door = json.loads((DIST / "door-assets.json").read_text(encoding="utf-8"))
    js = "".join((DIST / "assets" / f).read_text(encoding="utf-8") for f in door["assets"] if f.endswith(".js"))
    # case-sensitive here: the lowercase internal feature key "mbang" (ASK_FEATURE) is an identifier, kept on purpose
    assert '"MBang AI"' in js and not re.search(r'"Operator"', js) and not re.search(r"\bM[\s-]?Bang(?!\s+AI\b)|Haynes|Fladlien", js) and TYPO not in js

def test_classic_ui_chrome(app_client):
    from operator_ai import app as app_mod
    h = app_mod._classic()
    assert "<title>MBang AI</title>" in h and '<h1 id="brand">MBang AI</h1>' in h and 'Sign in to <span class="brandname">MBang AI</span>' in h
    assert not STALE.search(h) and TYPO not in h
    assert "document.title=CFG.brand" not in h   # the business-brand setting no longer overwrites the product name in the chrome

# ------------------------------------------------------------------ (a) Python helper, mail, identity, buyer JSON net
def test_python_brand_helper_every_workspace(monkeypatch):
    from operator_ai import config, settings, tenancy
    assert config.PRODUCT_BRAND == BRAND and config.BRAND == BRAND and config.NEUTRAL_BRAND == BRAND
    assert settings.DEFAULTS["brand"] == BRAND
    for client_, prog in ((False, False), (True, True), (True, False)):   # owner, programme member, buyer
        monkeypatch.setattr(tenancy, "is_client", lambda v=client_: v); monkeypatch.setattr(tenancy, "is_programme", lambda v=prog: v)
        assert config.brand() == BRAND

def test_signup_and_reset_mail_template(monkeypatch, tmp_path):
    from operator_ai import signup_mail, config
    for kind in ("signup", "reset"):
        m = signup_mail.compose(kind, "https://example.invalid/?token=t#/verify")
        assert BRAND in m["subject"] and m["text"].count(BRAND) >= 2 and m["from_name"] == BRAND, m
        assert not STALE.search(m["subject"] + m["text"]) and TYPO not in m["text"] and not PERSON.search(m["text"])
    monkeypatch.setenv("OPERATOR_SIGNUP_MAIL", "dev"); monkeypatch.delenv("OPERATOR_ENV", raising=False); monkeypatch.setenv("OPERATOR_COOKIE_SECURE", "0")
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    r = signup_mail.send("signup", "member@example.invalid", "/?token=abc#/verify")
    assert r["delivered"] is False   # the dev transport never claims delivery
    line = json.loads((tmp_path / "outbox" / "signup_mail.jsonl").read_text(encoding="utf-8").splitlines()[-1])
    assert line["label"].startswith("DEV ONLY") and line["subject"] == f"Finish creating your {BRAND} account" and BRAND in line["text"]

def test_identity_wording_is_method_based_and_honest(monkeypatch):
    from operator_ai import voice_style, tenancy
    monkeypatch.setattr(tenancy, "is_client", lambda: False)
    for s in (voice_style.identity_answer(), voice_style.disclosure(), voice_style.guard(), " ".join(voice_style.rules())):
        assert BRAND in s and not TEACHER_IDENTITY.search(s), s[:300]
    assert "not a person" in voice_style.identity_answer() and "don't speak for anyone" in voice_style.identity_answer()
    monkeypatch.setattr(tenancy, "is_client", lambda: True); monkeypatch.setattr(tenancy, "is_programme", lambda: False)
    b = voice_style.identity_answer()
    assert BRAND in b and "not a person" in b and not PERSON.search(b) and "cited" not in b, b

def test_buyer_json_net_keeps_product_name_only():
    from operator_ai.app import client_scrub_text
    out = client_scrub_text("MBang AI drafted this on MBang's method; Haynes said so; MBang says hi.", False)
    assert out.startswith("MBang AI drafted") and not PERSON.search(out) and "Haynes" not in out, out

def test_ics_and_build_kit_name_the_product():
    from operator_ai import build_kit
    src = (ROOT / "operator_ai/webinar_system.py").read_text(encoding="utf-8")
    assert '"PRODID:-//MBang AI//Webinar//EN"' in src and "Operator AI" not in src
    assert build_kit._platform() == BRAND and build_kit._brand_label() == BRAND

# ------------------------------------------------------------------ (a) white-label pages + a real download pack, rendered
@pytest.fixture(scope="module")
def workspaces(app_client):
    from operator_ai.app import app
    from operator_ai import auth, buyer, db
    with db.use(db.DB): auth.create_user("owner-brandsurf", "owner", "Owner", pw="owner-brandsurf-pw-1", demo=False)
    owner = TestClient(app); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "owner-brandsurf", "password": "owner-brandsurf-pw-1"}).status_code == 200
    code = owner.post("/api/buyers/community", json={"max_uses": 5, "days": 7}).json()["code"]
    buyer._RL.clear(); mem = TestClient(app); mem.__enter__()
    r = mem.post("/api/signup", json={"invite": code, "business": "Northside Fitness Coaching", "display": "brand-surf", "username": "brand-surf-member",
                                      "password": "brand-surf-member-pw-1", "accept_terms": True})
    assert r.status_code == 200, r.text
    return {"owner": owner, "member": mem, "app": app}

def test_member_white_label_pages_keep_the_members_brand(workspaces, monkeypatch):
    # About branding, not billing: a Free member (500 credits) can't afford a 1,100/1,650-credit build, so the Phase 2 cost step and the
    # fixed-price hold are skipped here (both have their own tests in test_phase2_pause_resume).
    from operator_ai import cost_confirm, paused_builds
    monkeypatch.setattr(cost_confirm, "require", lambda *a, **k: 0.0)
    monkeypatch.setattr(paused_builds, "billed_build", lambda action, user, answers, thread_id=None, extra=None, job_id=None:
                        paused_builds._build_fn(action)(user, answers, thread_id=thread_id, **(extra or {})))
    mem = workspaces["member"]
    v = mem.post("/api/mbang/vslfunnel/build", json={"offer": "12-week strength coaching", "price": "900", "who": "busy parents over 40",
                                                     "result": "get strong without a gym", "brand": "Northside Fitness Coaching"})
    assert v.status_code == 200, v.text[:300]
    w = mem.post("/api/mbang/webinarrun/build", json={"topic": "strength training", "who": "busy parents over 40", "brand": "Northside Fitness Coaching", "build": "hosted"})
    assert w.status_code == 200, w.text[:300]
    anon = TestClient(workspaces["app"])
    for path in (f"/s/{v.json()['slug']}/", f"/s/{w.json()['slug']}/register"):
        h = anon.get(path).text
        assert re.search(r"<title>[^<]*· Northside Fitness Coaching</title>", h) and "Northside Fitness Coaching" in h, path
        assert BRAND not in h and not STALE.search(h) and not PERSON.search(h) and TYPO not in h, path

def test_download_pack_readme_names_the_product(workspaces):
    owner = workspaces["owner"]
    rid = owner.post("/api/mbang/ask", json={"text": "build me a funnel for my sourdough course"}).json()["run_id"]
    run = {}
    for _ in range(600):
        run = owner.get(f"/api/runs/{rid}").json()
        if run["status"] != "running": break
        time.sleep(0.2)
    s = run["output"]["sites"][0]
    z = zipfile.ZipFile(io.BytesIO(owner.get(f"/api/mbang/sites/{s['slug']}/kit.zip").content))
    root = z.namelist()[0].split("/")[0]; readme = z.read(f"{root}/README.md").decode("utf-8")
    assert "Built with MBang AI in your workspace." in readme and not STALE.search(readme) and TYPO not in readme

# ------------------------------------------------------------------ (b) the misspelling appears nowhere
SKIP_SUFFIX = (".pyc", ".png", ".jpg", ".webp", ".avif", ".mp4", ".webm", ".woff2", ".db", ".zip", ".pdf", ".docx")
def test_misspelling_appears_nowhere():
    bad = []
    for base in ("operator_ai", "web/src", "scripts", "tests"):
        for p in (ROOT / base).rglob("*"):
            if not p.is_file() or "__pycache__" in p.parts or "node_modules" in p.parts or p.suffix.lower() in SKIP_SUFFIX: continue
            try: t = p.read_text(encoding="utf-8")
            except Exception: continue
            for i, line in enumerate(t.splitlines(), 1):
                if TYPO in line and not (base == "tests" and re.search(r"assert\s+(?:not\b|.+\bnot in\b)", line)):
                    bad.append(f"{p.relative_to(ROOT)}:{i}")
    assert not bad, bad

# ------------------------------------------------------------------ (c) authentic attribution and identity deliberately kept
def test_historical_attribution_and_legal_identity_kept(monkeypatch):
    from operator_ai import attribution, legal, voice_style
    assert attribution.PROGRAMME == "MBang programme"                          # authentic programme attribution on citation labels
    assert "members of MBang's programme" in voice_style.PROGRAMME_RULES[0]    # historical programme attribution, not a teacher identity
    assert "never speak for him" in voice_style.PROGRAMME_RULES[0]
    assert "MBang programme" in (WEB / "src/lib/scrub.ts").read_text(encoding="utf-8")   # UI only trims the label prefix
    monkeypatch.setenv("OPERATOR_LEGAL_ENTITY", "Example Trading Ltd (DEMO)")
    body = legal.terms().body.decode("utf-8")
    assert "MBang AI, operated by Example Trading Ltd (DEMO)" in body and "agreement between you and Example Trading Ltd (DEMO)" in body
    for f in ("vslfunnel.py", "webinar_system.py"):   # guards that keep real people's names off member pages stay in place
        assert re.search(r"haynes", (ROOT / "operator_ai" / f).read_text(encoding="utf-8"), re.I), f

# ------------------------------------------------------------------ (d) chat identity and the Python paths the second brand pass finished
# Addendum s.1 second pass: agent.py's hello/"who are you?" reply, the buyer name nets (agent._NET / NAMES_CLIENT, runtime.NAME_SCRUB),
# deliverable bylines, review disclosures, PDF labels and the remaining "Operator AI" strings. Two tenants (a programme member and a
# white-label buyer) with materially different businesses; offline, AI off.
@pytest.fixture(scope="module")
def chat_workspaces(workspaces):
    from operator_ai.app import app
    from operator_ai import buyer
    inv = workspaces["owner"].post("/api/buyers/invite", json={"note": "white-label buyer (DEMO)"}).json()["code"]
    buyer._RL.clear(); buy = TestClient(app); buy.__enter__()
    r = buy.post("/api/signup", json={"invite": inv, "business": "Acme Sourdough School (DEMO)", "display": "brand-surf-buyer",
                                      "username": "brand-surf-buyer", "password": "brand-surf-buyer-pw-1", "accept_terms": True})
    assert r.status_code == 200, r.text
    return {"member": workspaces["member"], "buyer": buy, "btid": r.json()["tenant"]["id"]}

def _chat(c, text):
    tid = c.post("/api/mbang/agent/threads", json={}).json()["id"]
    mid = c.post(f"/api/mbang/agent/threads/{tid}/messages", json={"text": text}).json()["message_id"]
    m = {}
    for _ in range(300):
        m = c.get(f"/api/mbang/agent/threads/{tid}/messages/{mid}").json()
        if (m.get("meta") or {}).get("status") != "running" and m.get("text"): return m["text"]
        time.sleep(0.05)
    return m.get("text") or ""

@pytest.mark.parametrize("who", ["member", "buyer"])
def test_chat_hello_and_who_are_you_say_mbang_ai(chat_workspaces, who):
    c = chat_workspaces[who]
    h = c.get("/api/mbang/agent/hello").json()
    assert h["brand"] == BRAND and h["disclosure"].startswith(f"I'm {BRAND}, an AI assistant") and "not a person" in h["disclosure"], h
    assert not STALE.search(json.dumps(h)) and not TEACHER_IDENTITY.search(h["disclosure"]) and TYPO not in json.dumps(h), h
    for q in ("who are you?", "are you really MBang?"):
        t = _chat(c, q)
        assert t.startswith(f"I'm {BRAND}, an AI assistant") and "not a person" in t, (who, q, t)
        assert not STALE.search(t) and not TEACHER_IDENTITY.search(t) and not PERSON.search(t), (who, q, t)

def test_buyer_name_scrubs_keep_product_name_and_remove_the_person(chat_workspaces):
    from operator_ai import agent, runtime, tenancy
    s = "MBang AI drafted this on MBang's method. MBang says hi. David Mbang's notes, Haynes too."
    for out in (agent.client_net(s, False), runtime.scrub(s), agent.NAMES_CLIENT.sub("the programme", s)):
        assert out.startswith("MBang AI drafted") and not PERSON.search(out) and "MBang says" not in out, out
    with tenancy.use(tenancy.get(chat_workspaces["btid"])):
        out = agent._safe(s)
        assert "MBang AI" in out and not PERSON.search(out) and "the programme AI" not in out and "[course author] AI" not in out, out
        out = runtime.scrub_persona(s)
        assert "MBang AI" in out and not PERSON.search(out), out
    # the person alone is still removed; the lookahead only spares the exact product name
    assert "MBang" not in agent.client_net("Ask MBang about it.", False) and "MBang" not in runtime.scrub("MBang's own launch")

def test_bylines_disclosures_and_pdf_label_every_workspace(monkeypatch):
    from operator_ai import deep_review, mbang, pdfout, tenancy, attribution, tools
    for client_, prog in ((False, False), (True, True), (True, False)):   # owner, programme member, buyer
        monkeypatch.setattr(tenancy, "is_client", lambda v=client_: v); monkeypatch.setattr(tenancy, "is_programme", lambda v=prog: v)
        assert deep_review._disclosure() == f"Written by {BRAND}, an AI assistant. Not a person."
        st = deep_review._style(); assert BRAND in st and not STALE.search(st) and not TEACHER_IDENTITY.search(st), st
        p = tools.persona(); assert f"You are {BRAND}" in p and not STALE.search(p) and not TEACHER_IDENTITY.search(p), p[:300]
        assert "MBang AI" in attribution.group_note("house") and "the assistant" not in attribution.group_note("house")
        d = pdfout.Doc("Report", "sub", "MBang AI · Acme Sourdough School (DEMO)")
        assert d.label.startswith(BRAND) and not STALE.search(d.label)
        pdf = d.bytes(); assert b"/Producer (MBang AI)" in pdf and b"Operator" not in pdf
    assert mbang.BYLINE == "built by MBang AI for your business"
    assert "programme's method" not in mbang.BYLINE
    monkeypatch.setattr(tenancy, "is_client", lambda: True); monkeypatch.setattr(tenancy, "is_programme", lambda: False)
    assert pdfout.Doc("Report", "", "MBang's method notes").label == BRAND   # a person-name label never reaches a buyer PDF

STALE_FILES = ["agent.py", "runtime.py", "tools.py", "deep_review.py", "mbang.py", "attribution.py", "pdfout.py", "money.py", "reporting.py",
               "areas/sheets.py", "areas/ghl_full.py", "grok_parity.py", "cohort_economics.py", "public_proxy.py", "roles/extras.py"]
def _string_literals(src):
    import ast
    return [n.value for n in ast.walk(ast.parse(src)) if isinstance(n, ast.Constant) and isinstance(n.value, (str, bytes))]

@pytest.mark.parametrize("rel", STALE_FILES)
def test_no_stale_product_name_in_customer_strings(rel):
    """Every string literal (and f-string part) in these files: no "Operator AI", no "Operator" as a product name, no teacher-identity
    wording, no misspelling. Lowercase "operator" (the job noun, env vars, package name) is not a product name and is allowed."""
    src = (ROOT / "operator_ai" / rel).read_text(encoding="utf-8")
    bad = []
    for v in _string_literals(src):
        t = v.decode("latin-1") if isinstance(v, bytes) else v
        if STALE.search(t) or TEACHER_IDENTITY.search(t) or TYPO in t: bad.append(t[:160])
    assert not bad, bad

def test_door_and_report_names(monkeypatch):
    from operator_ai import grok_parity, cohort_economics
    assert grok_parity.NATIVE_NAME == "MBang AI assistant powered by the xAI API"
    assert cohort_economics.flag_source_inconsistency()["label"].startswith("MBang AI correction")
    src = (ROOT / "operator_ai/public_proxy.py").read_text(encoding="utf-8")
    assert '"name": "MBang AI"})' in src and '"Operator"' not in src
    assert 'f"MBang AI report: {client}"' in (ROOT / "operator_ai/reporting.py").read_text(encoding="utf-8")
