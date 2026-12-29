"""CLAUDE_MASTER_FINAL batch 3 platform items: B17 (restore drill + integrity), C10 (mobile overflow), C15/J8 (HSTS flag),
D9/J10 (voice tabs, provider-neutral adapter, hidden from members), J1 (price book estimates + first-week view), J2 (legal config),
J3 (paid gate), J6 (provider keys from env only), J9 (programme default + wave dry run).
Everything runs on temp dirs and DEMO/TEST workspaces: no network, no paid call, never the live knowledge store."""
import json, os, re, shutil, time, uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web" / "src"


# ====================================================================== C15 / J8: HSTS includeSubDomains behind a flag
def test_hsts_default_is_plain_and_never_preload(monkeypatch):
    # 29 Nov release: includeSubDomains is OFF by default (plain HSTS on mbangai.com). The env name is the on switch
    # (1/true/on/yes); if the code constant is turned on later, the env name becomes the off switch (0/false/off/no).
    from operator_ai import public_edge as E, public_proxy as P
    monkeypatch.delenv("OPERATOR_HSTS_INCLUDE_SUBDOMAINS", raising=False)
    assert E.HSTS_INCLUDE_SUBDOMAINS is False
    assert E.hsts() == "max-age=31536000"
    assert dict(P.SEC)[b"strict-transport-security"] == b"max-age=31536000"
    for v in ("0", "false", "off", "no", " OFF ", "", "anything-else"):
        monkeypatch.setenv("OPERATOR_HSTS_INCLUDE_SUBDOMAINS", v); assert E.hsts() == "max-age=31536000"
    for v in ("1", "true", "on", "yes", " ON "):
        monkeypatch.setenv("OPERATOR_HSTS_INCLUDE_SUBDOMAINS", v); assert E.hsts() == "max-age=31536000; includeSubDomains"
    monkeypatch.setattr(E, "HSTS_INCLUDE_SUBDOMAINS", True)
    monkeypatch.delenv("OPERATOR_HSTS_INCLUDE_SUBDOMAINS", raising=False); assert E.hsts() == "max-age=31536000; includeSubDomains"
    monkeypatch.setenv("OPERATOR_HSTS_INCLUDE_SUBDOMAINS", "0"); assert E.hsts() == "max-age=31536000"
    src = (ROOT / "operator_ai" / "public_edge.py").read_text(encoding="utf-8") + (ROOT / "operator_ai" / "public_proxy.py").read_text(encoding="utf-8")
    assert "preload" not in re.sub(r"#.*|\"\"\"[\s\S]*?\"\"\"", "", src).replace("`preload` is never", "")


def test_hsts_header_on_https_answer_follows_the_flag(monkeypatch):
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    c = TestClient(app)
    monkeypatch.delenv("OPERATOR_HSTS_INCLUDE_SUBDOMAINS", raising=False)
    for path in ("/api/health", "/", "/pricing", "/no-such-page-p010"):   # every HTTPS answer carries plain HSTS by default
        h = c.get(path, headers={"x-forwarded-proto": "https"}).headers.get("strict-transport-security")
        assert h == "max-age=31536000" and "preload" not in h, path
    monkeypatch.setenv("OPERATOR_HSTS_INCLUDE_SUBDOMAINS", "1")
    h = c.get("/api/health", headers={"x-forwarded-proto": "https"}).headers.get("strict-transport-security")
    assert h == "max-age=31536000; includeSubDomains"


# ====================================================================== J6: provider keys from env only on the public host
def test_no_secrets_file_read_on_the_public_host(monkeypatch, tmp_path):
    from operator_ai import config, llm, oauth_connect, media_providers
    f = tmp_path / "secrets.env"; f.write_text("XAI_API_KEY=file-key-not-real\nOPERATOR_HIGGSFIELD_API_KEY=hf-not-real\n")
    monkeypatch.setattr(config, "SECRETS_FILE", f)
    monkeypatch.delenv("XAI_API_KEY", raising=False); monkeypatch.delenv("OPERATOR_HIGGSFIELD_API_KEY", raising=False)
    monkeypatch.delenv("OPERATOR_PUBLIC_EDGE", raising=False); monkeypatch.delenv("OPERATOR_SECRETS_FILE_OFF", raising=False)
    monkeypatch.delenv("OPERATOR_SECRETS_FILE", raising=False)
    monkeypatch.setenv("RENDER", "true")
    assert config.secrets_file_allowed() is False and not config.secrets_file_in_use_on_public_host()
    assert llm._load_key() == "" and "XAI_API_KEY" not in os.environ
    assert oauth_connect._secret_file() == {} and media_providers._secret("OPERATOR_HIGGSFIELD_API_KEY") == ""
    monkeypatch.setenv("OPERATOR_SECRETS_FILE", str(f))   # safe rollout: a file set on purpose on Render keeps working, and is flagged
    assert config.secrets_file_allowed() is True and config.secrets_file_in_use_on_public_host()
    from operator_ai import env_selfcheck
    assert "move" in env_selfcheck.summary()["key_source"]
    monkeypatch.delenv("OPERATOR_SECRETS_FILE")
    monkeypatch.delenv("RENDER")
    monkeypatch.setenv("OPERATOR_SECRETS_FILE_OFF", "1"); assert config.secrets_file_allowed() is False
    monkeypatch.delenv("OPERATOR_SECRETS_FILE_OFF")
    assert config.secrets_file_allowed() is True   # a local dev box may still use its own file outside the repo
    assert media_providers._secret("OPERATOR_HIGGSFIELD_API_KEY") == "hf-not-real"
    monkeypatch.delenv("XAI_API_KEY", raising=False)


def test_health_line_is_present_missing_only_and_rotation_is_documented(monkeypatch):
    from operator_ai import env_selfcheck
    monkeypatch.setenv("RENDER", "true"); monkeypatch.setenv("XAI_API_KEY", "xai-value-must-never-show-123")
    monkeypatch.delenv("OPERATOR_SECRETS_FILE", raising=False)   # t966u: a box that sets a secrets file (this one does) must not change what "environment only" means
    s = env_selfcheck.summary()
    assert s["key_source"] == "environment only"
    blob = json.dumps(s)
    assert "xai-value-must-never-show-123" not in blob
    xai = next(g for g in s["groups"] if g["id"] == "xai")
    assert xai["names"][0] == {"name": "XAI_API_KEY", "present": True, "required": True, "via": None}
    doc = (ROOT / "docs" / "PROVIDER_KEYS.md").read_text(encoding="utf-8")
    assert "XAI_API_KEY" in doc and "No code change" in doc and "re-run activation" in doc and "present / missing only" in doc


# ====================================================================== J9: programme default off + wave command with dry run
def test_programme_default_off_and_wave_is_dry_run_first(monkeypatch, tmp_path, capsys):
    from operator_ai import tenancy
    monkeypatch.delenv("PROGRAMME_DEFAULT_FOR_NEW_MEMBERS", raising=False)
    assert tenancy.programme_default_for_new() is False
    import importlib.util
    spec = importlib.util.spec_from_file_location("programme_wave", ROOT / "scripts" / "programme_wave.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    f = tmp_path / "wave.txt"; f.write_text("nobody-b3@example.invalid\n")
    assert m.main(["--emails", str(f), "--apply"]) == 2   # applying needs --ok-from-junior
    assert m.main(["--emails", str(f)]) == 0
    out = capsys.readouterr().out
    assert "DRY RUN: nothing changed" in out and "PROGRAMME_DEFAULT_FOR_NEW_MEMBERS = off (unchanged)" in out


# ====================================================================== J3: paid gate
PW = "correct-horse-battery-b3"
IDS = {"opai_pack_1k_usd": "price_pack1k", "opai_pack_1k_gbp": "price_pack1k", "opai_starter_m_usd": "price_st_m", "opai_starter_m_gbp": "price_st_m"}


class _Resp:
    def __init__(self, code, body): self.status_code, self._b, self.content = code, body, json.dumps(body).encode()
    def json(self): return self._b


class _FakeStripe:
    def __init__(self): self.calls = []
    def __call__(self, method, url, data=None, timeout=None, headers=None, **kw):
        self.calls.append(url)
        assert url.startswith("https://api.stripe.com/"), url
        if url.endswith("/customers"): return _Resp(200, {"id": "cus_test_b3"})
        if url.endswith("/checkout/sessions"): return _Resp(200, {"id": "cs_test_" + uuid.uuid4().hex[:6], "url": "https://checkout.stripe.test/s"})
        raise AssertionError("unexpected " + url)


@pytest.fixture
def member(monkeypatch, tmp_path):
    from operator_ai import tenancy, db, credits, price_book
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    monkeypatch.setenv("OPERATOR_STRIPE_PLATFORM_SECRET_KEY", "sk_test_" + "FAKEB3FAKEB30000"); monkeypatch.delenv("OPERATOR_CREDITS_STRIPE_LIVE", raising=False)
    monkeypatch.setattr(price_book, "_path", lambda: tmp_path / "price_book.json"); price_book._cache["m"] = None
    with db.use(db.DB):
        db.init()
        price_book.publish(price_book.draft_from_current("pb-b3-" + uuid.uuid4().hex[:6], plan_prices=IDS), "test", "test ids")
    t = f"b3{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "B3 Co (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        assert credits.stripe_mode() == "test"
        yield t
    price_book._cache["m"] = None


class _Rq:
    headers = {"host": "127.0.0.1"}


def test_paid_closed_by_default_every_buy_is_the_list_and_checkout_unreachable(member, monkeypatch):
    from fastapi import HTTPException
    from operator_ai import api_credits as AC, credits
    import requests
    monkeypatch.delenv("OPERATOR_PAID_PLANS_OPEN", raising=False)
    monkeypatch.setattr(requests, "request", lambda *a, **k: (_ for _ in ()).throw(AssertionError("Stripe reached while closed")))
    assert credits.paid_open() is False and credits.out_button()["label"] == "Join the paid-plan list"
    for fn, body in ((AC.topup, {"pack": "pack_1k"}), (AC.subscribe, {"plan": "starter"})):
        with pytest.raises(HTTPException) as e: fn(_Rq(), body, {"username": "boss"})
        assert e.value.status_code == 403
    assert AC.my_credits({"username": "boss", "role": "owner"})["paid_open"] is False   # LP2-07 (N17): the role is passed explicitly
    assert AC.my_credits({"username": "boss"})["paid_open"] is False                    # and a role-less internal call is not the team view
    assert AC.my_credits({"username": "s1", "role": "setter"}).get("team_view") is True and "paid_open" not in AC.my_credits({"username": "s1", "role": "setter"})


def test_every_page_that_can_start_checkout_is_gated_in_the_ui():
    """Static: every web/src file that calls the checkout routes also branches on paid_open and offers the paid-plan list instead."""
    hits = []
    for f in WEB.rglob("*.tsx"):
        t = f.read_text(encoding="utf-8")
        if "/api/credits/topup" in t or "/api/credits/subscribe" in t:
            hits.append(f.name)
            assert "paid_open" in t and "Join the paid-plan list" in t, f.name
    assert set(hits) >= {"Credits.tsx", "Billing.tsx"}
    door = "".join(p.read_text(encoding="utf-8") for p in (WEB / "door").rglob("*.tsx"))
    assert "/api/credits/topup" not in door and "/api/credits/subscribe" not in door and "checkout" not in door.lower()


def test_paid_open_stripe_test_checkout_works_with_fake_stripe(member, monkeypatch):
    from operator_ai import api_credits as AC, credits
    import requests
    monkeypatch.setenv("OPERATOR_PAID_PLANS_OPEN", "1")
    fake = _FakeStripe(); monkeypatch.setattr(requests, "request", fake)
    credits.set_plan("starter")
    r = AC.topup(_Rq(), {"pack": "pack_1k"}, {"username": "boss"})
    assert r["checkout_url"] == "https://checkout.stripe.test/s" and r["mode"] == "test"
    assert any(u.endswith("/checkout/sessions") for u in fake.calls)


# ====================================================================== J2: legal config fields
LEGAL_KEYS = ("OPERATOR_LEGAL_ENTITY", "OPERATOR_LEGAL_ADDRESS", "OPERATOR_SUPPORT_EMAIL", "OPERATOR_PUBLIC_URL", "OPERATOR_LEGAL_COMPANY_NO",
              "OPERATOR_LEGAL_VAT_NO", "OPERATOR_LEGAL_TRADING_NAME", "OPERATOR_LEGAL_SHOW_DRAFT", "OPERATOR_LEGAL_ICO_NO")


@pytest.fixture
def lc(monkeypatch):
    from fastapi.testclient import TestClient
    from operator_ai import legal
    from operator_ai.app import app
    for k in LEGAL_KEYS: monkeypatch.delenv(k, raising=False)
    monkeypatch.setattr(legal, "_env", lambda k, d="": os.environ.get(k, d))
    return TestClient(app), legal


def test_legal_defaults_keep_on_request_text_and_draft_banner(lc):
    c, legal = lc
    r = legal.readiness()
    assert not r["ready"] and "OPERATOR_LEGAL_TRADING_NAME" in r["missing_env"]
    t = c.get("/terms").text
    assert legal.DRAFT_TEXT in t and "on request" in t and "{TRADING_NAME}" not in t
    b = c.get("/api/legal/business").json()
    assert b == {"draft": True}


def test_legal_fields_fill_footer_terms_pricing_and_banner_goes_when_all_set(lc, monkeypatch):
    c, legal = lc
    vals = {"OPERATOR_LEGAL_ENTITY": "B3 Example Ltd", "OPERATOR_LEGAL_ADDRESS": "1 Test Street, Testtown", "OPERATOR_PUBLIC_URL": "https://app.example.test",
            "OPERATOR_LEGAL_COMPANY_NO": "12345678", "OPERATOR_LEGAL_VAT_NO": "GB123456789"}
    for k, v in vals.items(): monkeypatch.setenv(k, v)
    assert legal.DRAFT_TEXT in c.get("/terms").text   # trading name still missing: the draft banner stays
    monkeypatch.setenv("OPERATOR_LEGAL_TRADING_NAME", "B3 Trading")
    assert legal.readiness()["ready"]
    for p in ("/terms", "/privacy", "/cookies", "/pricing"):
        t = c.get(p).text
        assert legal.DRAFT_TEXT not in t and "trading as B3 Trading" in t and "company number 12345678" in t and "VAT number GB123456789" in t, p
        assert "1 Test Street, Testtown" in t, p
    b = c.get("/api/legal/business").json()
    assert b == {"trading_name": "B3 Trading", "entity": "B3 Example Ltd", "address": "1 Test Street, Testtown", "company_number": "12345678",
                 "vat_number": "GB123456789", "draft": False}
    door = (WEB / "door" / "Door.tsx").read_text(encoding="utf-8")
    assert "/api/legal/business" in door and "business-details" in door


# ====================================================================== C10: mobile overflow
def _open_wrappers(src, pos):
    """The attribute text of every <div ...> still open at `pos` (a small JSX-aware scan: braces in attributes are skipped)."""
    stack = []; i = 0
    tag = re.compile(r"<(/?)div\b")
    while True:
        m = tag.search(src, i)
        if not m or m.start() >= pos: break
        if m.group(1):
            if stack: stack.pop()
            i = m.end(); continue
        j = m.end(); depth = 0
        while j < len(src):
            ch = src[j]
            if ch == "{": depth += 1
            elif ch == "}": depth -= 1
            elif ch == ">" and depth == 0: break
            j += 1
        attrs = src[m.end():j]
        if not attrs.rstrip().endswith("/"): stack.append(attrs)
        i = j + 1
    return stack


# Files other work owns this batch; their tables are covered by the mobile CSS rule in index.css (asserted below).
CSS_COVERED = {"CommandCentre.tsx", "Members.tsx", "OwnerCredits.tsx"}


def test_every_table_sits_in_an_overflow_wrapper():
    bad = []
    for f in sorted(WEB.rglob("*.tsx")):
        t = f.read_text(encoding="utf-8")
        for m in re.finditer(r"<table\b", t):
            if "sr-only" in t[max(0, m.start() - 80):m.start()]: continue   # screen-reader-only data table: 1px, never widens the page
            if "<TableScroll" in t[max(0, m.start() - 200):m.start()]: continue
            if any(re.search(r"overflow-(x-)?auto", a) for a in _open_wrappers(t, m.start())): continue
            if f.name in CSS_COVERED: continue
            bad.append(f"{f.relative_to(WEB)}:{t[:m.start()].count(chr(10)) + 1}")
    assert not bad, "tables without an overflow-x-auto wrapper: " + ", ".join(bad)
    css = (WEB / "index.css").read_text(encoding="utf-8")
    assert re.search(r"@media \(max-width: 640px\)[\s\S]*table:not\(\.sr-only table\) \{ display: block; max-width: 100%; overflow-x: auto; \}", css)
    assert "overflow-wrap: anywhere" in css
    ui = (WEB / "components" / "ui.tsx").read_text(encoding="utf-8"); assert "export function TableScroll" in ui and "overflow-x-auto" in ui


def test_credits_tables_are_wrapped():
    t = (WEB / "views" / "Credits.tsx").read_text(encoding="utf-8")
    wrappers = re.findall(r'<div\b([^>]*)>\s*<table\b', t)
    assert len(wrappers) == 2
    for attrs in wrappers:
        assert "overflow-x-auto" in attrs and "tabIndex={0}" in attrs
        assert 'role="region"' in attrs
    assert {re.search(r'aria-label="([^"]+)"', attrs)[1] for attrs in wrappers} == {"Orders", "Usage history"}


def test_server_pages_wrap_tables_and_long_strings(lc):
    c, legal = lc
    assert "body{overflow-wrap:anywhere}" in legal.CSS and ".tw{overflow-x:auto" in legal.CSS
    for p in ("/cookies", "/pricing"):
        t = c.get(p).text
        for m in re.finditer(r"<table", t): assert t[max(0, m.start() - 20):m.start()].endswith("<div class='tw'>"), p
        assert "name='viewport' content='width=device-width" in t


# ====================================================================== D9 / J10: voice
def test_voice_adapter_is_honest_and_provider_neutral(monkeypatch):
    from operator_ai import voice_provider as VP
    for k in ("OPERATOR_VOICE_PROVIDER", "OPERATOR_VOICE_MEMBERS", "OPERATOR_LIVEKIT_URL", "OPERATOR_LIVEKIT_API_KEY", "OPERATOR_LIVEKIT_API_SECRET"):
        monkeypatch.delenv(k, raising=False)
    s = VP.status()
    assert s["state"] == "not_connected" and s["connected"] is False and "isn't connected" in s["message"] and VP.members_on() is False
    monkeypatch.setenv("OPERATOR_VOICE_PROVIDER", "livekit")
    s = VP.status(); assert s["connected"] is False and s["missing_env"] == ["OPERATOR_LIVEKIT_URL", "OPERATOR_LIVEKIT_API_KEY", "OPERATOR_LIVEKIT_API_SECRET"]
    for k in s["missing_env"]: monkeypatch.setenv(k, "x-not-real")
    s = VP.status(); assert s["connected"] is True and s["state"] == "connected"
    m = VP.status(for_member=True)
    assert "provider" not in m and "missing_env" not in m and "livekit" not in json.dumps(m).lower()
    monkeypatch.setenv("OPERATOR_VOICE_PROVIDER", "something-else"); assert VP.status()["state"] == "unknown_provider"


def test_voice_hidden_from_members_by_default_server_and_ui(monkeypatch):
    from fastapi import HTTPException
    from operator_ai import tenancy, api_v5, voice_provider as VP
    monkeypatch.delenv("OPERATOR_VOICE_MEMBERS", raising=False)
    t = f"b3v{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "B3 Voice (TEST)", "client", owner_username="boss", owner_password=PW)
    u = {"username": "boss", "role": "owner", "demo": 1}
    with tenancy.use(t):
        assert VP.member_blocked() is True
        # L-09 (MASTER_FINAL): the page-load GET answers plainly (200, not available, no modes) instead of a 403 box; start/turn stay refused
        h = api_v5.va_home(u); assert h["available"] is False and h["modes"] == {} and "isn't available yet" in h["message"]
        for call in (lambda: api_v5.va_start({"consent": True}, u), lambda: api_v5.va_turn(1, {"text": "hi"}, u)):
            with pytest.raises(HTTPException) as e: call()
            assert e.value.status_code == 403 and "isn't available yet" in e.value.detail
        monkeypatch.setenv("OPERATOR_VOICE_MEMBERS", "1"); assert VP.member_blocked() is False
    assert VP.member_blocked() is False   # the owner's own workspace is never blocked by the member switch
    app = (WEB / "App.tsx").read_text(encoding="utf-8")
    assert re.search(r'MEMBER_HIDDEN = \[[^\]]*"voice"', app)


def test_voice_mode_choice_is_a_working_select_not_dead_tabs():
    va = (WEB / "views" / "VoiceAgent.tsx").read_text(encoding="utf-8"); au = (WEB / "components" / "VoiceAudio.tsx").read_text(encoding="utf-8")
    mp = (WEB / "components" / "ModePicker.tsx").read_text(encoding="utf-8")
    for t in (va, au):
        assert "<ModePicker modes={modes} value={mode} onChange={setMode} />" in t
        assert '"Appointment setter" : "Student coach"] as [string, string])} />' not in t   # the old pill tabs are gone
    assert "<select" in mp and "onChange={(e) => onChange(e.target.value)}" in mp and "Appointment setter" in mp and "Student coach" in mp
    assert "live-voice" in va and "not connected" in va


# ====================================================================== J1: price book
def test_estimates_and_first_week_come_from_the_price_book(monkeypatch, tmp_path):
    from operator_ai import price_book as P, api_credits as AC, db
    monkeypatch.setattr(P, "_path", lambda: tmp_path / "price_book.json"); P._cache["m"] = None
    try:
        assert P.estimate("webinar_script")["credits"] == 80 and AC.estimates()["webinar_script"]["credits"] == 80
        fw = P.first_week()
        assert fw["total"] == sum(r["credits"] for r in fw["rows"]) and fw["free_monthly"] == 30_000 and fw["welcome"] == 2000
        assert "assumption, not your data" in fw["label"]
        coach = next(r for r in fw["rows"] if r["action"] == "coach_answer"); assert coach["credits"] == 15 * 45
        with db.use(db.DB):
            db.init()
            P.publish(P.draft_from_current("pb-b3-est-" + uuid.uuid4().hex[:6], estimates={"webinar_script": {"credits": 95, "unit": "build", "basis": "test"}}), "test", "b3")
        assert AC.estimates()["webinar_script"]["credits"] == 95   # owner-editable, no deploy
        assert next(r for r in P.first_week()["rows"] if r["action"] == "webinar_script")["credits"] == 95
        cheap = P.first_week(costs={"coach_answer": {"credits": 20}}); assert next(r for r in cheap["rows"] if r["action"] == "coach_answer")["credits"] == 300
    finally:
        P._cache["m"] = None


def test_first_week_owner_route_is_owner_only(monkeypatch):
    from fastapi import HTTPException
    from operator_ai import api_credits as AC, tenancy
    r = AC.owner_first_week({"username": "owner"}); assert r["rows"] and r["total"] > 0
    t = f"b3p{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "B3 Price (TEST)", "client", owner_username="boss", owner_password=PW)
    with tenancy.use(t):
        with pytest.raises(HTTPException) as e: AC.owner_first_week({"username": "boss"})
        assert e.value.status_code == 403
    assert "/api/owner/credits/first-week" in (WEB / "components" / "FirstWeek.tsx").read_text(encoding="utf-8")


# ====================================================================== B17: knowledge store integrity + restore drill
@pytest.fixture
def ks(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_KS_NO_FLAGS", "1")
    src = tmp_path / "src"
    for d, files in {"course/transcripts": {f"t{i}.txt": f"lesson {i} [00:01] you need a clear offer {i}\n" for i in range(6)},
                     "sops": {"sales.txt": "SOP: call the lead within five minutes\n"}, "method": {"mbang_method.json": json.dumps({"frameworks": []})},
                     "kb/owner_public": {"a.txt": "public talk text here for tests\n"}, "refs/mbang_all": {"notes.md": "digest\n"}}.items():
        (src / d).mkdir(parents=True, exist_ok=True)
        for n, t in files.items(): (src / d / n).write_text(t)
    for n, sub in (("COURSE", "course"), ("SOPS", "sops"), ("METHOD", "method"), ("KB", "kb"), ("REFS", "refs")):
        monkeypatch.setenv(f"OPERATOR_KS_{n}_SRC", str(src / sub))
    from operator_ai import knowledge_store as K
    monkeypatch.setattr(K, "HAYNES_SRC", tmp_path / "no_haynes")
    monkeypatch.setenv("OPERATOR_KS_TMP", str(tmp_path / "kstmp")); (tmp_path / "kstmp").mkdir()
    st = K.Store(tmp_path / "store").init()
    K.sync(st)
    return K, st, src, tmp_path


def test_unlogged_complete_pack_from_an_interrupted_run_is_a_warning_then_adopted(ks, monkeypatch):
    K, st, src, tmp = ks
    m = tmp / "mirror"; assert K.mirror(st, m) == 1
    (src / "sops/more.txt").write_text("more SOP text\n"); K.sync(st)
    real = K._log_pack
    def die_before_logging(store, rec):   # the pack and its .sha256 are on the mirror, the run dies before the pack log line
        if "pack" in rec and rec["pack"].startswith("p000002"): raise OSError(5, "killed")
        return real(store, rec)
    monkeypatch.setattr(K, "_log_pack", die_before_logging)
    with pytest.raises(OSError): K.mirror(st, m)
    monkeypatch.setattr(K, "_log_pack", real)
    w = []
    assert K.mirror_check(st, m, warnings=w) == []
    assert any("missing from the primary pack log" in x and "adopts it" in x for x in w)
    K.mirror(st, m)   # adopts p000002 after checking it against the primary ledger, then writes HEAD
    log = [r for r in K.mirror_log(st) if "pack" in r]
    assert [r["pack"][:7] for r in log] == ["p000001", "p000002"] and log[-1].get("recovered") == "interrupted run"
    assert K.mirror_check(st, m, deep=True) == []
    r = K.verify(st, deep=True, write=False)
    assert not any("pack log" in p for p in r["problems"])


def test_foreign_extra_pack_is_a_problem_with_an_actionable_fix(ks):
    K, st, src, tmp = ks
    m = tmp / "mirror"; assert K.mirror(st, m) == 1
    bad = m / "packs" / "p000002-000000001-000000002.tar"; bad.write_bytes(b"x"); Path(str(bad) + ".sha256").write_text("ab  x\n")
    probs = K.mirror_check(st, m)
    msg = next(p for p in probs if "p000002-000000001-000000002.tar" in p)
    assert "not in the primary's pack log" in msg and "does not continue the log" in msg and "Fix:" in msg and "re-run" in msg
    with pytest.raises(RuntimeError): K.mirror(st, m)   # never written over


def test_restore_drill_with_no_packs_fails_honestly(ks):
    K, st, src, tmp = ks
    (tmp / "empty_mirror" / "packs").mkdir(parents=True)
    r = K.restore_drill(tmp / "empty_mirror", store=st, write=False)
    assert r["ok"] is False and any("no complete mirror packs" in p for p in r["problems"])


def test_drill_from_a_store_copy_restores_into_an_isolated_temp_dir(ks):
    K, st, src, tmp = ks
    seed = tmp / "seed"; (seed / "ledger").mkdir(parents=True)
    shutil.copyfile(st.ledger, seed / "ledger" / "ledger.jsonl"); shutil.copytree(st.blobs, seed / "blobs")
    before = sorted(p.name for p in (tmp / "kstmp").iterdir())
    r = K.restore_drill_from_store(seed, store=st, write=True)
    assert r["ok"], r["problems"]
    assert r["effects_replayed"] is False and r["compare"]["root_match"] and r["blobs_restored"] > 0 and r["restored_to"] == "(temp dir, removed)"
    assert sorted(p.name for p in (tmp / "kstmp").iterdir()) == before   # the isolated copy is gone afterwards
    assert json.loads((st.root / "restore_drill.json").read_text())["source"] == "store copy"
    blob = next(p for p in (seed / "blobs").rglob("*") if p.is_file() and len(p.name) == 64); os.chmod(blob, 0o600); blob.write_bytes(b"tampered")
    r2 = K.restore_drill_from_store(seed, store=st, write=False)
    assert r2["ok"] is False and any("does not hash" in p for p in r2["problems"])


def test_drill_auto_without_any_source_is_an_honest_failure(ks, monkeypatch):
    K, st, src, tmp = ks
    monkeypatch.setattr(K, "MIRROR", tmp / "no_mirror"); monkeypatch.setenv("OPERATOR_KS_SEED", str(tmp / "no_seed"))
    r = K.drill_auto(st, write=False)
    assert r["ok"] is False and "no drill source" in r["problems"][0]
    monkeypatch.setenv("OPERATOR_KS_SEED", str(st.root))   # the primary is never its own drill source
    assert K.drill_auto(st, write=False)["ok"] is False


def test_upkeep_runs_store_drill_weekly_retries_failures_and_alerts_owner(monkeypatch, tmp_path):
    from operator_ai import upkeep, config, notifications, db
    ksr = tmp_path / "ks"; (ksr / "ledger").mkdir(parents=True); (ksr / "ledger" / "ledger.jsonl").write_text("")
    monkeypatch.setattr(config, "BACKUP_DIR", tmp_path / "bk", raising=False); monkeypatch.setattr(config, "KNOWLEDGE_STORE", ksr, raising=False)
    st = upkeep._state_file()
    if st.exists(): st.unlink()
    ran = []
    def fake_run(args, timeout, env=None):
        ran.append(args)
        if "restore-drill" in args: (ksr / "restore_drill.json").write_text(json.dumps({"ok": False, "source": None, "problems": ["no drill source"]}))
        return False if "restore-drill" in args else True, "x"
    monkeypatch.setattr(upkeep, "_run", fake_run)
    assert "ks_drill" in upkeep.due()
    r = upkeep.tick(); assert r["ks_drill"]["ok"] is False and "no drill source" in r["ks_drill"]["msg"]
    now = time.time()
    assert "ks_drill" not in upkeep.due(now + 3600)
    assert "ks_drill" in upkeep.due(now + upkeep.RETRY_S + 1)   # a failure retries after 6 h, not a week later
    # >8 days old -> one owner notification a day
    from operator_ai import auth
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    TestClient(app).__enter__()   # app start-up creates the owner tables
    with db.use(db.DB):
        db.init()
        try: auth.create_user("b3-platform-owner", "owner", "Platform owner", pw="b3-owner-password-12345", demo=False)
        except Exception: pass
        owners = [o["username"] for o in db.q("SELECT username FROM users WHERE role='owner' AND demo=0")]
    assert owners
    old = now - 9 * 86400
    os.utime(ksr / "restore_drill.json", (old, old))
    s = upkeep.state(); s.pop("stale_alert", None); st.write_text(json.dumps(s))
    stale = upkeep.stale_alert(now)
    assert any("Knowledge store restore drill is 9.0 days old" in x for x in stale)
    if owners:
        with db.use(db.DB):
            n1 = [x for x in notifications.items(owners[0]) if x["title"] == "Restore drill overdue"]
        assert n1 and "9.0 days old" in n1[-1]["body"]
        upkeep.stale_alert(now + 60)   # deduped within a day
        with db.use(db.DB):
            assert len([x for x in notifications.items(owners[0]) if x["title"] == "Restore drill overdue"]) == len(n1)
    os.utime(ksr / "restore_drill.json", (now, now))
    assert upkeep.stale_alert(now, notify=False) == []


def test_app_state_drill_writes_its_report_when_there_is_no_index_cache(tmp_path):
    """B17 root cause: scripts/restore_drill.py imported shutil inside one branch, so without a cached search index the drill crashed in
    its finally block and wrote NO report; the newest report then just aged past 8 days. Real run on a temp archive, archive-only mode."""
    import sqlite3, subprocess, sys
    data = tmp_path / "data"; data.mkdir(); bk = tmp_path / "bk"
    c = sqlite3.connect(data / "operator.db"); c.execute("create table users(username text)"); c.execute("insert into users values('a')"); c.commit(); c.close()
    env = {**os.environ, "OPERATOR_BACKUP_ALLOW_NO_KS": "1", "OPERATOR_KNOWLEDGE_STORE": str(tmp_path / "no_ks"), "OPERATOR_BACKUP_DIR": str(bk), "PYTHONUTF8": "1"}
    p = subprocess.run([sys.executable, str(ROOT / "scripts/state_backup.py"), "backup", "--data", str(data), "--out", str(bk)], capture_output=True, text=True, env=env, cwd=ROOT)
    assert p.returncode == 0, p.stderr[-400:]
    p = subprocess.run([sys.executable, str(ROOT / "scripts/restore_drill.py"), "--no-boot"], capture_output=True, text=True, env=env, cwd=ROOT)
    assert p.returncode == 0 and "restore drill PASSED" in p.stdout, (p.stdout + p.stderr)[-600:]
    rep = json.loads(sorted(bk.glob("restore_drill_*.json"))[-1].read_text())
    assert rep["ok"] and rep["mode"] == "archive" and rep["scratch"].endswith("(deleted)")


def test_promise_audit_marks_hidden_voice_rolling_out(monkeypatch):
    """J10: while voice is hidden from members, the landing promise counts as Rolling out (no 403); with the switch on it is called."""
    import importlib, sys as _s
    _s.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
    pa = importlib.import_module("promise_audit")
    assert pa.SWITCHED.get("Speak your question") == "OPERATOR_VOICE_MEMBERS"
    monkeypatch.delenv("OPERATOR_VOICE_MEMBERS", raising=False)
    assert not pa._switch_on("OPERATOR_VOICE_MEMBERS")
    monkeypatch.setenv("OPERATOR_VOICE_MEMBERS", "1")
    assert pa._switch_on("OPERATOR_VOICE_MEMBERS")
