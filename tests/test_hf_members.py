"""26 Nov 2026: Junior's written approval for member ads on the professional renderer (operator_ai/media_approval.json).
Offline only: httpx/net is monkeypatched, keys are fake, ledgers live in tmp_path. No provider is reached."""
import json
import re
from pathlib import Path

import pytest

from operator_ai import ai_ledger as L
from operator_ai import media_approval as MA
from operator_ai import media_providers as M
from operator_ai import creative_jobs as cj
from tests import _spend_fixture as F

FLARE = "higgsfield:/marketing-studio/image/flare"
VIDEO = "higgsfield:/kling-video/v3.0/std/text-to-video"
PRES = VIDEO + "#presenter"
_REAL_RUN = cj.run
VENDOR = re.compile(r"higgsfield|kling|gpt[ _-]?image|\bhf\d", re.I)


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=False)   # no activation: only the media approval can let a member render through
    return tmp_path


def _approval(tmp_path, monkeypatch, **over):
    rec = json.loads(Path(MA.__file__).with_suffix(".json").read_text(encoding="utf-8"))
    rec.update(over)
    p = tmp_path / "media_approval.json"; p.write_text(json.dumps(rec), encoding="utf-8")
    monkeypatch.setattr(MA, "FILE", p)
    return rec


def _res(tenant, ad, model=FLARE, purpose="image", est=0.10):
    with L.binding(tenant=tenant, member=tenant, ad=ad):
        return L.reserve(purpose, est, provider="higgsfield", model=model, unit="job")


# ---------------------------------------------------------------- the shipped approval record
def test_shipped_approval_is_junior_and_matches_his_caps():
    st = MA.state()
    assert st["state"] == "ACTIVE", st["reasons"]
    r = st["record"]
    assert r["approver"].startswith("Junior") and r["approved_at"].startswith("2026-11-26T12:14")
    assert r["provider"] == "higgsfield" and r["scope"] == "member_workspaces"
    assert r["per_member_daily_ads"] == 5 and r["global_daily_ads"] == 30
    assert r["member_credit_price"] == {"action": "media_render", "qty": 1, "credits": 60}
    assert set(r["models"]) == {FLARE, "higgsfield:/marketing-studio/image/sunburst", VIDEO,
                                "higgsfield:/kling-video/v3.0/std/image-to-video", PRES,
                                "higgsfield:/kling-video/v3.0/std/image-to-video#presenter"}
    for m, row in r["models"].items():
        assert "4k" not in json.dumps(row).lower(), m        # never the 4K tier for members
        assert float(row["est_usd"]) <= float(row["max_cost_usd"]) <= 1.62
    assert r["models"][PRES]["est_usd"] == 0.5355 and r["models"][PRES]["params"]["sound"] == "on"
    assert MA.params("image") == {"resolution": "2k", "quality": "high"}
    assert MA.params("video")["sound"] == "off" and MA.params("ugc")["sound"] == "on"


def test_no_env_switch_changes_the_approval(monkeypatch):
    for n in ("OPERATOR_MEDIA_APPROVAL", "OPERATOR_MEDIA_APPROVAL_FILE", "OPERATOR_HIGGSFIELD_MEMBER_DAILY"):
        monkeypatch.setenv(n, "/tmp/nope")
    assert MA._path() == MA.FILE and MA.state()["state"] == "ACTIVE"
    src = Path(MA.__file__).read_text(encoding="utf-8")
    assert "os.environ" not in src and "getenv" not in src


@pytest.mark.parametrize("over,needle", [
    ({"enabled": False}, "switched off"), ({"provider": "openai"}, "another provider"), ({"scope": "owner"}, "scope"),
    ({"per_member_daily_ads": 40}, "member cap <= global"), ({"daily_usd_ceiling": 501}, "between 0 and 500"),
    ({"models": {"higgsfield:/*": {"purpose": ["image"], "est_usd": 0.1, "max_cost_usd": 0.1}}}, "named Higgsfield endpoint"),
    ({"models": {FLARE: {"purpose": ["image"], "est_usd": 0.5, "max_cost_usd": 0.1}}}, "est_usd <= max_cost_usd"),
])
def test_bad_records_are_not_active(tmp_path, monkeypatch, over, needle):
    _approval(tmp_path, monkeypatch, **over)
    st = MA.state()
    assert st["state"] in ("OFF", "HELD") and any(needle in r for r in st["reasons"]), st
    assert not MA.active() and MA.usage("t1")["on"] is False and MA.can_start("t1") == (False, "approval_off")


# ---------------------------------------------------------------- ledger caps (authoritative, under the ledger lock)
def test_member_cap_is_five_ads_a_day_and_per_workspace(ledger):
    for i in range(5): _res("tA", f"ad-a{i}")
    with pytest.raises(L.LedgerOverCap) as e: _res("tA", "ad-a5")
    assert e.value.code == "over_member_daily"
    _res("tB", "ad-b0")                                   # another workspace still has its own 5
    u = MA.usage("tA")
    assert (u["used"], u["left"], u["limit"], u["global_used"], u["credits_per_render"]) == (5, 0, 5, 6, 60)
    assert MA.can_start("tA") == (False, "member_cap") and MA.can_start("tB") == (True, None)
    assert not VENDOR.search(json.dumps(u))


def test_global_cap_is_thirty_ads_a_day(ledger, tmp_path, monkeypatch):
    _approval(tmp_path, monkeypatch, daily_usd_ceiling=50)
    for t in range(6):
        for i in range(5): _res(f"tg{t}", f"ad-{t}-{i}")
    with pytest.raises(L.LedgerOverCap) as e: _res("tg9", "ad-9-0")
    assert e.value.code == "over_global_daily"
    assert MA.can_start("tg9") == (False, "global_cap")


def test_a_retry_of_the_same_ad_is_one_ad_but_attempts_are_capped(ledger):
    _res("tR", "ad-r1"); _res("tR", "ad-r1")              # attempt 1 + one quality retry
    assert MA.usage("tR")["used"] == 1
    with pytest.raises(L.LedgerOverCap) as e: _res("tR", "ad-r1")
    assert e.value.code == "over_attempts"


def test_released_reservations_do_not_count(ledger):
    rid = _res("tX", "ad-x1"); L.release(rid, "rejected before render")
    assert MA.usage("tX")["used"] == 0


def test_per_job_ceiling_and_daily_usd_guard(ledger, tmp_path, monkeypatch):
    with pytest.raises(L.LedgerOverCap) as e: _res("tC", "ad-c1", est=0.11)
    assert e.value.code == "over_call_max"
    _approval(tmp_path, monkeypatch, daily_usd_ceiling=0.25)
    _res("tC", "ad-c2"); _res("tD", "ad-d1")
    with pytest.raises(L.LedgerOverCap) as e: _res("tE", "ad-e1")
    assert e.value.code == "over_daily_usd"


def test_owner_workspace_and_unlisted_models_are_not_covered(ledger, monkeypatch):
    monkeypatch.setattr(M, "configured", lambda: False)   # no key: the owner allowance does not open
    with pytest.raises(L.LedgerHeld) as e: _res("owner", "ad-o1")
    assert e.value.code == "not_activated"
    with pytest.raises(L.LedgerHeld): _res("tO", "ad-o2", model="higgsfield:/kling-video/v3.0/4k/text-to-video", purpose="video", est=0.3)
    with pytest.raises(L.LedgerHeld): _res("tO", "ad-o3", model=FLARE, purpose="video")      # the model is approved for images only


def test_owner_higgsfield_is_allowed_when_the_key_is_configured(ledger, monkeypatch):
    """Unverified list prices must not SpendBlocked an owner render once the key is configured. The price row stays unverified."""
    monkeypatch.setattr(M, "configured", lambda: True)
    p = L._pricing_path()
    tab = json.loads(p.read_text(encoding="utf-8"))
    tab["models"][FLARE]["verification"] = {"verified": False, "verified_by": None, "verified_at": None, "source": "https://example.invalid/prices"}
    p.write_text(json.dumps(tab), encoding="utf-8")
    assert L.price_problem(FLARE)[0] == "pricing_unverified"
    rid = _res("owner", "ad-own1")
    row = L._state()[rid]
    assert row["approval_id"] == L.OWNER_HF_APPROVAL and row["state"] == "open" and row["model"] == FLARE
    with pytest.raises(L.LedgerOverCap) as e:
        _res("owner", "ad-own-hi", est=5)
    assert e.value.code == "over_call_max"


def test_owner_higgsfield_daily_job_cap_and_retries_of_the_same_ad(ledger, monkeypatch):
    monkeypatch.setattr(M, "configured", lambda: True)
    monkeypatch.setenv("HIGGSFIELD_DAILY_MAX", "1")
    _res("owner", "ad-cap1")
    with pytest.raises(L.LedgerOverCap) as e:
        _res("owner", "ad-cap2")
    assert e.value.code == "over_global_daily"
    _res("owner", "ad-cap1")   # a retry of the same ad does not take a second daily slot
    for _i in range(2):
        _res("owner", "ad-cap1")
    with pytest.raises(L.LedgerOverCap) as e:
        _res("owner", "ad-cap1")
    assert e.value.code == "over_attempts"


def test_owner_higgsfield_usd_ceiling_blocks_before_any_reserve(ledger, monkeypatch):
    monkeypatch.setattr(M, "configured", lambda: True)
    monkeypatch.setenv("OPERATOR_HIGGSFIELD_PLATFORM_CAP_USD", "0.05")
    with pytest.raises(L.LedgerOverCap) as e:
        _res("owner", "ad-usd1")
    assert e.value.code == "over_daily_usd"
    assert L._state() == {} or all(r.get("approval_id") != L.OWNER_HF_APPROVAL for r in L._state().values())


def test_released_owner_render_does_not_keep_the_daily_slot(ledger, monkeypatch):
    monkeypatch.setattr(M, "configured", lambda: True)
    monkeypatch.setenv("HIGGSFIELD_DAILY_MAX", "1")
    rid = _res("owner", "ad-rel")
    L.release(rid, "rejected before render")
    _res("owner", "ad-rel2")


def test_switched_off_approval_blocks_member_renders(ledger, tmp_path, monkeypatch):
    _approval(tmp_path, monkeypatch, enabled=False)
    with pytest.raises(L.LedgerHeld) as e: _res("tA", "ad-z1")
    assert e.value.code == "not_activated"


# ---------------------------------------------------------------- submit: the 60-credit member price, held then settled
class _R:
    def __init__(self, d): self._d = d
    def json(self): return self._d


def test_submit_holds_sixty_credits_and_records_the_ad(ledger, monkeypatch):
    from operator_ai import credits as cr
    from operator_ai.live import net
    held = []
    monkeypatch.setattr(M, "_hdr", lambda extra=None: {"Authorization": "Key fake:fake", **(extra or {})})
    monkeypatch.setattr(cr, "reserve_action", lambda a, q, job_id=None, detail="": held.append((a, q, cr.cost(a, q), detail)) or "h1")
    monkeypatch.setattr(cr, "release", lambda h, why="": held.append(("release", h)))
    from operator_ai import usage as um
    monkeypatch.setattr(um, "_check_limit", lambda *a, **k: None); monkeypatch.setattr(um, "record", lambda *a, **k: None)
    sent = []
    monkeypatch.setattr(net, "request", lambda m, u, **k: sent.append((m, u, k.get("json"))) or _R({"request_id": "req-1"}))
    with L.binding(tenant="tS", member="tS", ad="ad-s1"):
        sub = M.submit("image", {"variant": "flare", "resolution": "2k", "aspect_ratio": "1:1", "quality": "high"}, "an ad", "idem-1",
                       credit=("media_render", 1), purpose="image")
    assert held == [("media_render", 1, 60, "professional render")]
    assert sent[0][1].endswith("/marketing-studio/image/flare") and sent[0][2]["resolution"] == "2k"
    assert sub["_hold"] == "h1" and sub["_cost"] == pytest.approx(0.10)
    r = [x for x in L._state().values() if x.get("ad") == "ad-s1"]
    assert len(r) == 1 and r[0]["approval_id"] == "media-" + MA.record()["id"] and r[0]["state"] == "committed"


def test_blocked_submit_gives_the_credits_back(ledger, monkeypatch):
    from operator_ai import credits as cr, usage as um
    from operator_ai.live import net
    log = []
    monkeypatch.setattr(M, "_hdr", lambda extra=None: {"Authorization": "Key fake:fake"})
    monkeypatch.setattr(cr, "reserve_action", lambda *a, **k: "h2")
    monkeypatch.setattr(cr, "release", lambda h, why="": log.append((h, why)))
    monkeypatch.setattr(um, "_check_limit", lambda *a, **k: None); monkeypatch.setattr(um, "record", lambda *a, **k: None)
    monkeypatch.setattr(net, "request", lambda *a, **k: pytest.fail("no request may be sent when the ledger blocks"))
    for i in range(5): _res("tF", f"ad-f{i}")
    with L.binding(tenant="tF", member="tF", ad="ad-f9"), pytest.raises(M.SpendBlocked) as e:
        M.submit("image", {"variant": "flare", "resolution": "2k", "aspect_ratio": "1:1", "quality": "high"}, "x", "idem-2", credit=("media_render", 1))
    assert e.value.code == "over_member_daily" and log == [("h2", "spend blocked")]
    assert cj._ledger_reason(e.value.code) == "member_cap"


# ---------------------------------------------------------------- job routing and honest labels
@pytest.fixture
def jobs(tmp_path, monkeypatch):
    monkeypatch.setattr(cj.C, "ROOT", tmp_path); monkeypatch.setattr(cj.C, "FILES", tmp_path / "files")
    monkeypatch.setattr(cj, "JOBS", tmp_path / "jobs.json", raising=False)
    store = {}
    monkeypatch.setattr(cj, "_load", lambda: store); monkeypatch.setattr(cj, "_save", lambda d: None); monkeypatch.setattr(cj, "_view", lambda: store)
    monkeypatch.setattr(cj, "run", lambda jid: None); monkeypatch.setattr(cj, "run_inhouse", lambda jid, *a, **k: None)
    monkeypatch.setattr(M, "configured", lambda: True); monkeypatch.setattr(M, "xai_image_on", lambda: False)
    return store


def test_member_pro_job_is_the_approved_tier_with_no_4k_or_vendor(jobs, monkeypatch):
    monkeypatch.setattr(cj, "_tenant_id", lambda: "tP")
    monkeypatch.setattr(MA, "can_start", lambda t: (True, None))
    j = cj.start("image", "1:1", "my offer", user="boss", fallback=True, pro=True)
    assert j["status"] == "queued" and j["source"] == "pro" and jobs[j["id"]]["route"] == "member_pro"
    s = jobs[j["id"]]["settings"]
    assert s["resolution"] == "2k" and s["quality"] == "high" and s["tier"] == "professional" and "model" not in s
    v = cj.start("video", "9:16", "my offer", user="boss", fallback=True, pro=True)
    sv = jobs[v["id"]]["settings"]
    assert sv["profile"] == "1080p" and sv["mode"] == "std" and sv["duration"] == 5
    assert not re.search(r"4k", json.dumps([s, sv]), re.I) and not VENDOR.search(json.dumps([cj.public(jobs[j["id"]]), cj.public(jobs[v["id"]])]))


@pytest.mark.parametrize("code", ["member_cap", "global_cap", "approval_off"])
def test_capped_member_falls_back_in_house_with_an_honest_label(jobs, monkeypatch, code):
    monkeypatch.setattr(cj, "_tenant_id", lambda: "tQ")
    monkeypatch.setattr(MA, "can_start", lambda t: (False, code))
    j = cj.start("image", "1:1", "my offer", user="boss", fallback=True, pro=True)
    rec = jobs[j["id"]]
    assert rec["source"] == "inhouse" and rec["reason"] == code and rec.get("route") != "member_pro"
    assert rec["settings"] == cj._inhouse_settings("1:1") and "in-house" in rec["stage"]
    assert not re.search(r"4k|pro(fessional)? tier|max", json.dumps(rec["settings"]), re.I)
    assert cj.INHOUSE_WHY[code] in rec["stage"].lower() or cj.INHOUSE_WHY[code][1:] in rec["stage"]


def test_in_house_output_never_carries_pro_or_4k_settings(jobs, monkeypatch):
    monkeypatch.setattr(cj, "_tenant_id", lambda: "tI")
    for kind, asp in (("image", "4:5"), ("video", "9:16"), ("carousel", "1:1")):
        j = cj.start(kind, asp, "x", user="boss", inhouse=True)
        s = json.dumps(jobs[j["id"]]["settings"]).lower()
        assert "4k" not in s and "professional" not in s and "1080p" not in s, (kind, s)


def test_two_members_do_not_block_each_other(jobs, monkeypatch):
    monkeypatch.setattr(MA, "can_start", lambda t: (True, None))
    monkeypatch.setattr(cj, "_tenant_id", lambda: "t1"); a = cj.start("image", "1:1", "x", user="a", fallback=True, pro=True)
    monkeypatch.setattr(cj, "_tenant_id", lambda: "t2"); b = cj.start("image", "1:1", "x", user="b", fallback=True, pro=True)
    assert a["status"] == b["status"] == "queued" and a["source"] == b["source"] == "pro"


# ---------------------------------------------------------------- AI presenter (UGC)
@pytest.mark.parametrize("line", [
    "My clients say this changed my life", "I made $10k in a month with this", "Guaranteed results in 30 days",
    "Earn passive income while you sleep", "Five star review: best coach ever", "Hi, I'm Elon Musk and I love this programme",
    "Talk like Oprah about my offer",
])
def test_presenter_refuses_claims_testimonials_and_real_people(line):
    ok, why = cj.check_presenter_script(line)
    assert not ok and why


def test_presenter_accepts_a_plain_offer_line_and_caps_length():
    assert cj.check_presenter_script("Busy dads: a 12-week plan to get fit at home. Book a free call.")[0]
    assert not cj.check_presenter_script(" ".join(["word"] * 30))[0]
    assert not cj.check_presenter_script("")[0]


def test_presenter_prompt_is_a_fictional_ai_person_with_no_likeness():
    p = cj.presenter_prompt("Book a free call today", "friendly")
    assert "AI-generated" in p or "fictional" in p.lower()
    assert re.search(r"not (?:resemble|look like)|no real|never a real|fictional", p, re.I)


def test_presenter_needs_consent_then_queues_one_labelled_clip(jobs, monkeypatch):
    monkeypatch.setattr(cj, "_tenant_id", lambda: "tV")
    monkeypatch.setattr(MA, "can_start", lambda t: (True, None))
    r = cj.start_presenter("Book a free call to see if the plan fits you", "friendly", user="boss")
    assert r["status"] == "needs_consent" and r["charged"] == 0 and r["consent_text"] == cj.PRESENTER_CONSENT
    with pytest.raises(ValueError): cj.record_presenter_consent("yes", user="boss")
    cj.record_presenter_consent(cj.PRESENTER_CONSENT, user="boss")
    j = cj.start_presenter("Book a free call to see if the plan fits you", "friendly", user="boss")
    assert j["status"] == "queued" and j["ai_generated"] is True and j["label"] == cj.PRESENTER_LABEL and j["kind"] == "presenter"
    assert jobs[j["id"]]["route"] == "member_pro"
    assert cj.start_presenter("Another plain line about the plan", user="boss")["status"] == "busy"   # one presenter at a time per workspace


def test_presenter_is_not_charged_when_capped_or_off(jobs, monkeypatch):
    monkeypatch.setattr(cj, "_tenant_id", lambda: "tW")
    monkeypatch.setattr(cj, "presenter_consent", lambda tid=None: {"at": "x"})
    monkeypatch.setattr(MA, "can_start", lambda t: (False, "member_cap"))
    r = cj.start_presenter("Book a free call to see if the plan fits you", user="boss")
    assert r["status"] == "cap" and r["charged"] == 0 and "UTC" in r["message"] and "Nothing was charged" in r["message"]
    monkeypatch.setattr(MA, "active", lambda: False)
    assert cj.start_presenter("Book a free call to see if the plan fits you", user="boss")["status"] == "not_available"
    assert not jobs


def test_ugc_answer_offers_the_presenter_only_when_on(monkeypatch):
    from operator_ai import footage_ads as FA
    monkeypatch.setattr(FA, "renders_enabled", lambda: True)
    monkeypatch.setattr(cj, "_presenter_on", lambda: False)
    off = cj.ugc_answer()["message"]
    monkeypatch.setattr(cj, "_presenter_on", lambda: True)
    on = cj.ugc_answer()
    assert "isn't available yet" in off and "AI presenter" in on["message"] and "never a real one" in on["message"] and on["presenter"] is True
    assert not VENDOR.search(on["message"] + off)


# ---------------------------------------------------------------- API: member routes (no vendor names, owner-only consent)
from tests.exec_fakes import net  # noqa: F401,E402
from tests.test_api_exec import app, owner  # noqa: F401,E402


def test_member_generate_routes_to_pro_only_when_on(app, net, monkeypatch):
    started = []
    monkeypatch.setattr(cj, "start", lambda kind, aspect, prompt, **kw: started.append((kind, kw.get("inhouse"), kw.get("pro"))) or {"id": "ad-1", "status": "queued"})
    c, tid = owner(app)
    monkeypatch.setattr(M, "configured", lambda: False)
    assert c.post("/api/mbang/creatives/generate", json={"kind": "image", "aspect": "1:1", "prompt": "x"}).status_code == 200
    monkeypatch.setattr(M, "configured", lambda: True)
    assert c.post("/api/mbang/creatives/generate", json={"kind": "video", "aspect": "9:16", "prompt": "x"}).status_code == 200
    assert c.post("/api/mbang/creatives/generate", json={"kind": "carousel", "aspect": "1:1", "prompt": "x"}).status_code == 200
    monkeypatch.setattr(MA, "active", lambda: False)
    assert c.post("/api/mbang/creatives/generate", json={"kind": "image", "aspect": "1:1", "prompt": "x"}).status_code == 200
    assert started == [("image", True, False), ("video", False, True), ("carousel", True, False), ("image", True, False)]


def test_member_limits_and_presenter_consent_endpoints(app, net, monkeypatch, tmp_path):
    monkeypatch.setattr(M, "configured", lambda: True)
    monkeypatch.setattr(cj.C, "ROOT", tmp_path)
    c, tid = owner(app)
    r = c.get("/api/assistant/creatives/limits"); assert r.status_code == 200, r.text
    d = r.json()
    assert d["on"] is True and d["limit"] == 5 and d["credits_per_render"] == 60 and d["resets"] == "00:00 UTC"
    assert d["presenter"]["consented"] is False and d["presenter"]["consent_text"] == cj.PRESENTER_CONSENT
    assert not VENDOR.search(r.text)
    assert c.post("/api/assistant/creatives/presenter-consent", json={"text": "ok"}).status_code == 400
    assert c.post("/api/assistant/creatives/presenter-consent", json={"text": cj.PRESENTER_CONSENT}).status_code == 200
    assert c.get("/api/assistant/creatives/limits").json()["presenter"]["consented"] is True
    lv = c.get("/api/assistant/creatives/live").json()
    assert lv["limits"]["limit"] == 5 and "5 a day" in lv["message"] and not VENDOR.search(json.dumps(lv))
    r = c.post("/api/assistant/creatives/generate", json={"kind": "presenter", "script": "My clients say I changed their life"})
    assert r.status_code == 200 and r.json()["status"] == "refused" and r.json()["charged"] == 0


# ---------------------------------------------------------------- run(): pro jobs submit at the member price; a ledger cap falls back honestly
def _run_setup(monkeypatch, store, tid, job, code=None):
    from operator_ai import creative_gate as CG
    calls, fell = [], []
    store[job["id"]] = job
    monkeypatch.setattr(cj, "_set", lambda jid, **kw: store[jid].update(kw))
    monkeypatch.setattr(cj, "run_inhouse", lambda jid, why=None, *a, **k: fell.append(why))
    def sub(kind, params, prompt, idem, **kw):
        calls.append((kind, dict(params), kw))
        if code: raise M.SpendBlocked("blocked", code)
        return {"request_id": "rq"}
    monkeypatch.setattr(M, "submit", sub)
    seen = {}
    def rwr(gen, kind, aspect=None, profile=None, base_extra=None, mins_extra=None, max_retries=None):
        seen.update(kind=kind, profile=profile, base_extra=base_extra, mins_extra=mins_extra, max_retries=max_retries)
        gen(dict(base_extra or {}, aspect_ratio=aspect or "9:16", mode=(base_extra or {}).get("mode", "std")))
        return {"ok": False, "attempts": []}
    monkeypatch.setattr(CG, "run_with_retries", rwr)
    monkeypatch.setattr(cj, "_poll", lambda *a, **k: {"status": "failed"})
    monkeypatch.setattr(M, "finish_job", lambda *a, **k: 0)
    return calls, fell, seen


def test_run_pro_image_uses_the_member_price_and_falls_back_on_a_ledger_cap(jobs, monkeypatch):
    j = {"id": "ad-run1", "kind": "image", "aspect": "1:1", "brief": "x", "route": "member_pro", "source": "pro", "tenant": "tZ", "fallback": True}
    calls, fell, seen = _run_setup(monkeypatch, jobs, "tZ", j, code="over_member_daily")
    _REAL_RUN("ad-run1")
    assert calls[0][2]["credit"] == ("image", 1) and calls[0][2]["purpose"] == "image" and calls[0][2]["ledger_model"] is None
    assert seen["base_extra"] == {"resolution": "2k", "quality": "high"} and seen["max_retries"] == 1 and seen["mins_extra"] == {"min_long": 1900}
    assert fell == ["member_cap"]


def test_run_presenter_is_ugc_purpose_with_speech_and_never_falls_back(jobs, monkeypatch):
    j = {"id": "ad-run2", "kind": "presenter", "aspect": "9:16", "brief": "AI person says hi", "route": "member_pro", "source": "pro",
         "tenant": "tZ", "fallback": False}
    calls, fell, seen = _run_setup(monkeypatch, jobs, "tZ", j, code="over_global_daily")
    _REAL_RUN("ad-run2")
    k = calls[0]
    assert k[0] == "video" and k[1]["sound"] == "on" and k[2]["purpose"] == "ugc" and k[2]["ledger_model"] == PRES and k[2]["credit"][0] == "video_1080p"
    assert seen["profile"] == "1080p" and fell == []
    assert jobs["ad-run2"]["status"] == "cap" and "Nothing was charged" in jobs["ad-run2"]["message"]


def test_spend_blocked_fallback_logs_job_kind_reason_and_no_secret(jobs, monkeypatch, caplog):
    import logging
    j = {"id": "ad-run3", "kind": "image", "aspect": "1:1", "brief": "x", "route": "member_pro", "source": "pro", "tenant": "tZ", "fallback": True}
    _run_setup(monkeypatch, jobs, "tZ", j, code="over_member_daily")
    caplog.set_level(logging.WARNING, logger="operator_ai.creative_jobs")
    _REAL_RUN("ad-run3")
    lines = [r.getMessage() for r in caplog.records if r.getMessage().startswith("creative fallback")]
    assert len(lines) == 1
    assert "job_id=ad-run3" in lines[0] and "kind=image" in lines[0] and "reason=member_cap" in lines[0]
    assert "over_member_daily" in lines[0]
    assert "ksecret" not in lines[0] and "kid123" not in lines[0]


def test_fallback_log_scrubs_keys_and_tokens(caplog):
    import logging
    caplog.set_level(logging.WARNING, logger="operator_ai.creative_jobs")
    cj._fallback_log("ad-9", "video", "failed", "Authorization: Key kid123:ksecret999 boom Bearer abcdefghijklmnop")
    text = caplog.records[-1].getMessage()
    assert text.startswith("creative fallback ") and "job_id=ad-9" in text and "kind=video" in text and "reason=failed" in text
    assert "ksecret" not in text and "kid123" not in text and "abcdefghijklmnop" not in text
    assert "(redacted)" in text


def test_batch_queues_later_stills_instead_of_marking_them_busy(jobs, monkeypatch):
    monkeypatch.setattr(cj, "_tenant_id", lambda: None)
    a = cj.start("image", "1:1", "one offer", user="boss", batch=True)
    b = cj.start("image", "1:1", "two offer", user="boss", batch=True)
    jobs[a["id"]]["status"] = "generating"
    c = cj.start("image", "1:1", "three offer", user="boss", batch=True)
    d = cj.start("image", "1:1", "four offer", user="boss")
    assert a["status"] == "queued" and b["status"] == "queued" and c["status"] == "queued"
    assert a.get("source") != "inhouse" and b.get("source") != "inhouse" and c.get("source") != "inhouse"
    assert d["status"] == "busy"


def test_inhouse_skip_logs_the_reason_members_can_see(jobs, caplog):
    import logging
    caplog.set_level(logging.WARNING, logger="operator_ai.creative_jobs")
    j = cj.start("image", "1:1", "my offer", user="boss", inhouse=True, because="needs_key")
    lines = [r.getMessage() for r in caplog.records if "creative fallback" in r.getMessage()]
    assert len(lines) == 1 and f"job_id={j['id']}" in lines[0] and "kind=image" in lines[0] and "reason=needs_key" in lines[0]
    assert not VENDOR.search(j.get("stage") or "") and not VENDOR.search(j.get("message") or "")
    assert not VENDOR.search(" ".join(cj.INHOUSE_WHY.values()))
