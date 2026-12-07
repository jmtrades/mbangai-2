"""Autonomous fix lane, 15 Nov 2026: F-143 (no unasked builds, chat builds stay a private draft until 'publish it'), F-024 (invented
third-party client stories caught; no '[Removed: …]' artefact), F-021 (members never see the stamped 'General advice' label),
F-102/F-110 (/health answers HEAD for uptime monitors and carries the security headers on the public host). Offline."""
import inspect
import pytest
from fastapi.testclient import TestClient


# ---- F-143 ----
@pytest.mark.parametrize("text", ["Build me a webinar funnel and publish it", "make a landing page and put it live", "build my opt-in page and go live",
                                  "Build my opt-in page and publish it", "create the funnel then push it live"])
def test_publish_on_build_only_when_asked(text):
    from operator_ai import sites
    assert sites.asked_to_publish(text)


@pytest.mark.parametrize("text", ["Build me a webinar funnel", "write a 3-message follow-up sequence for people who didn't show up",
                                  "build a landing page but don't publish it yet", "make me a VSL page, do not go live", ""])
def test_no_publish_without_an_explicit_ask(text):
    from operator_ai import sites
    assert not sites.asked_to_publish(text)


def test_go_live_keeps_a_draft_when_the_request_did_not_ask(monkeypatch):
    from operator_ai import sites
    called = []
    monkeypatch.setattr(sites, "publish_hosted", lambda *a, **k: called.append(a) or "https://x/s/abc/register")
    site = {"slug": "abcdefabcdef", "kind": "webinar"}
    assert sites.go_live(site, {"username": "m"}, ask="Build me a webinar funnel") is site and called == []


def test_chat_build_publishes_only_on_an_explicit_ask():
    from operator_ai import agent, mbang
    src = inspect.getsource(agent._make_real)
    assert "sites.asked_to_publish(turn.user_text" in src and "Draft preview: only you can see this" in src
    assert "sites.go_live(site, user, ask=text)" in inspect.getsource(mbang._build_real)


class _Turn:
    def __init__(self): self.said, self.asked = [], []
    def say(self, t): self.said.append(t)
    def question(self, q, opts): self.asked.append((q, opts))
    def step(self, *a, **k): pass
    def emit(self, *a, **k): pass


def test_noshow_ask_without_a_webinar_offers_instead_of_building(monkeypatch):
    from operator_ai import growth_systems as G
    monkeypatch.setattr(G, "_sites_of", lambda user, kind=None: [])
    t = _Turn()
    out = G.h_noshow(t, "write a 3-message follow-up for people who registered for my webinar but didn't show up", {"username": "m"}, 1)
    assert out is True and t.asked and "Build me a webinar funnel" in t.asked[0][1]
    assert not any("building it now" in s for s in t.said)


def test_link_ask_without_a_webinar_offers_instead_of_building(monkeypatch):
    from operator_ai import growth_systems as G
    monkeypatch.setattr(G, "_sites_of", lambda user, kind=None: [])
    t = _Turn()
    assert G.h_link(t, "what's my webinar registration link?", {"username": "m"}, 1) is True and t.asked


# ---- F-024 ----
INVENTED = ["One dad I worked with felt exactly like you. In 12 weeks he dropped the weight and kept it off.",
            "I worked with a nurse who hit total burnout. 12 weeks later she was sleeping again.",
            "Last week a client of mine closed 4 deals from one webinar.",
            "We have helped hundreds of business owners double their revenue."]


@pytest.mark.parametrize("text", INVENTED)
def test_invented_client_stories_never_reach_copy(text):
    from operator_ai import story_guard as sg
    out = sg.scrub_stories(text, member="")
    assert sg._has_ph(out)   # c0c8e26a B2: either marked slot
    for bit in ("worked with", "client of mine", "helped hundreds", "dropped the weight", "sleeping again"):
        assert bit not in out


def test_a_story_the_member_told_us_is_kept_and_advice_about_stories_is_left_alone():
    from operator_ai import story_guard as sg
    told = "Last week a client of mine closed 4 deals from one webinar."
    assert sg.scrub_stories(told, member="Last week a client of mine closed 4 deals from one webinar, can you turn that into an ad?") == told
    adv = "Avoid lines like 'a client of mine closed 4 deals' unless it really happened."
    assert sg.scrub_stories(adv, member="") == adv


def test_redaction_leaves_no_removed_artefact():
    from operator_ai import guardrails as g
    out, hits = g.redact_deceptive("Run the webinar live. Guaranteed results in 30 days or your money back. Then follow up.")
    assert hits and "[Removed" not in out and "Run the webinar live." in out and "Then follow up." in out
    only, h2 = g.redact_deceptive("Guaranteed results in 30 days or your money back.")
    assert h2 and only == ""
    assert g.redact_deceptive("Guaranteed results in 30 days or your money back.", note_if_empty=True)[0] == g.REDACT_ALL_NOTE
    assert g.redact_deceptive("Nothing deceptive here.") == ("Nothing deceptive here.", [])


# ---- F-021 ----
def test_member_answers_never_get_the_stamped_general_label():
    from operator_ai.agents import coach
    src = inspect.getsource(coach)
    assert "if general and not tenancy_client() and not answer.lstrip()" in src
    assert '("" if tenancy_client() else "\\n\\n" + GENERAL_NOTE)' in src


# ---- F-102 / F-110 ----
def test_health_answers_head_and_carries_headers_on_the_public_host(monkeypatch):
    monkeypatch.setenv("OPERATOR_PUBLIC_EDGE", "1")
    from operator_ai import app as A
    c = TestClient(A.app)
    for path in ("/health", "/healthz"):
        assert c.head(path).status_code == 200, path
    r = c.get("/health")
    assert r.status_code == 200 and r.json().get("ok") is True
    for h in ("content-security-policy", "x-frame-options", "referrer-policy", "permissions-policy", "x-content-type-options"):
        assert r.headers.get(h), h


# ---- F-100: Download my data ----
def test_export_is_this_workspace_only_and_never_carries_secrets():
    import io, json, zipfile
    from operator_ai import office, settings, tenancy
    from tests.exec_fakes import tenant, OWNER
    a, b = tenant(), tenant()
    with tenancy.use(a):
        settings.put("business", {"name": "TEST DELETE ME Alpha", "offer": "Example offer A"})
        settings.put("stripe_secret_key", "sk_test_should_never_export")
    with tenancy.use(b):
        settings.put("business", {"name": "TEST DELETE ME Beta", "offer": "Example offer B"})
    with tenancy.use(a):
        name, data = office.export_bytes(OWNER)
    assert name.endswith(".zip")
    z = zipfile.ZipFile(io.BytesIO(data)); blob = "\n".join(z.read(n).decode("utf-8", "replace") for n in z.namelist())
    assert "manifest.json" in z.namelist() and "README.txt" in z.namelist()
    assert "TEST DELETE ME Alpha" in blob and "TEST DELETE ME Beta" not in blob
    assert "sk_test_should_never_export" not in blob and "correct-horse-battery-1" not in blob
    assert not any(n.startswith(("tables/sessions", "tables/connections", "tables/oauth", "tables/tenant", "tables/billing")) for n in z.namelist())
    users = json.loads(z.read("tables/users.json")) if "tables/users.json" in z.namelist() else []
    assert all(not office.SECRET_COL.search(k) for u in users for k in u)


def test_export_refuses_non_owners_and_the_platform_workspace():
    from operator_ai import office, tenancy
    from tests.exec_fakes import tenant, COACH
    with tenancy.use(tenant()):
        with pytest.raises(PermissionError): office.export_bytes(COACH)
    with pytest.raises(PermissionError): office.export_bytes({"role": "owner", "username": "owner"})   # no client tenant in context


def test_settings_page_offers_download_and_deletion():
    from pathlib import Path
    src = (Path(__file__).resolve().parent.parent / "web" / "src" / "views" / "Settings.tsx").read_text()
    assert "/api/office/workspace-data/export" in src and "/api/office/workspace-data/delete-account" in src and "Privacy & data" in src


# ---- F-144: the sweep-2 messages reach the right tool; product how-to questions never start a paid job ----
SWEEP2 = [("my goal is 10 booked sales calls by 15 December 2026. Make the plan and tell me what you'll do on your own and what needs my approval.", "plan_goal"),
          ("give me this week's report: what you did, what's waiting for me, and my numbers.", "report_now"),
          ("publish my webinar registration page on my own domain test-delete-me-cap18.example.com. What do I need to do?", "funnel_domain")]


@pytest.mark.parametrize("msg,tool", SWEEP2)
def test_sweep2_messages_route_to_the_right_tool(msg, tool):
    from operator_ai import agent, office_chat, tenancy
    from tests.exec_fakes import tenant, OWNER
    assert not (office_chat.R_WAITING.search(msg) and not office_chat._bigger_ask(msg))   # not swallowed by the approvals readout
    with tenancy.use(tenant()):
        p, _ = agent.plan(msg, None, OWNER)
    assert [c["tool"] for c in p.get("calls") or []] == [tool]


def test_a_plain_approvals_question_still_gets_the_approvals_readout():
    from operator_ai import office_chat
    m = "what's waiting for my approval?"
    assert office_chat.R_WAITING.search(m) and not office_chat._bigger_ask(m)


@pytest.mark.parametrize("on", [True, False])
def test_footage_question_is_answered_not_rendered(monkeypatch, on):
    from operator_ai import agent, footage_ads, tenancy
    from tests.exec_fakes import tenant, OWNER
    monkeypatch.setattr(footage_ads, "renders_enabled", lambda: on)
    with tenancy.use(tenant()):
        p, _ = agent.plan("Can I upload my own footage for the video ad? How?", None, OWNER)
    assert p["action"] == "reply" and not p.get("calls")
    assert ("paperclip" in p["reply"]) == on and ("can't cut ads from your own footage" in p["reply"]) == (not on) and "coming soon" not in p["reply"]   # C-21


def test_formats_question_lists_real_formats_and_a_build_ask_still_builds():
    from operator_ai import agent, tenancy
    from tests.exec_fakes import tenant, OWNER
    with tenancy.use(tenant()):
        p, _ = agent.plan("Which formats can you make?", None, OWNER)
        assert p["action"] == "reply" and "Carousels" in p["reply"] and "9:16" in p["reply"]
        b, _ = agent.plan("make me 3 Meta ads: one static image ad, one 30-second video script, and one carousel. Which formats can you make?", None, OWNER)
        assert b["action"] == "tools"


def test_domain_typed_is_used_exactly():
    from operator_ai.areas import publish_site as P
    t = "publish my webinar registration page on my own domain test-delete-me-cap18.example.com. What do I need to do?"
    assert P._domain_in(t) == "test-delete-me-cap18.example.com" and P.R_DOM_SET.search(t)


# ---- F-153: public pages name no source author and no hosting vendor ----
def test_about_page_names_no_hosting_vendor():
    from fastapi.testclient import TestClient
    from operator_ai import app as A
    c = TestClient(A.app)
    r = c.get("/about")   # the AUP keeps naming Jeremy Haynes on purpose (tests/test_legal_pages.py); that wording is a legal decision
    assert r.status_code == 200 and "Netlify" not in r.text and "Haynes" not in r.text


# ---- F-082: the voice status a member sees names no engine, vendor, vault or webhook ----
def test_member_voice_status_has_no_vendor_or_stack_names(monkeypatch):
    import json
    from fastapi import HTTPException
    from operator_ai import api_v5, tenancy
    from tests.exec_fakes import tenant
    t = tenant()
    monkeypatch.delenv("OPERATOR_VOICE_MEMBERS", raising=False)
    with tenancy.use(t):   # J10 + L-09: voice is hidden from members by default; the page load gets a plain "not available yet" (200), no vendor names
        got = api_v5.va_home({"role": "owner", "username": "boss", "demo": 0})
        assert got["available"] is False and got["modes"] == {} and "stt" not in got and "phone" not in got
        assert not any(w in json.dumps(got).lower() for w in ("provider", "whisper", "polly", "twilio", "webhook"))
        try: api_v5.va_start({}, {"role": "owner", "username": "boss", "demo": 0}); raise AssertionError("starting voice should be gated")
        except HTTPException as e: assert e.status_code == 403 and "provider" not in str(e.detail).lower()
    monkeypatch.setenv("OPERATOR_VOICE_MEMBERS", "1")   # switched on: what members see still names no vendor or stack
    with tenancy.use(t):
        out = api_v5.va_home({"role": "owner", "username": "boss", "demo": 0})
    def vals(o): return [x for v in o.values() for x in (vals(v) if isinstance(v, dict) else v if isinstance(v, list) else [v])]
    blob = json.dumps([vals(out[k]) for k in ("stt", "tts", "phone")]).lower()   # values members can see (field names are the UI's)
    for w in ("whisper", "polly", "twilio", "vault", "speechsynthesis", "webhook", "cpu", "live_voice_enabled", "provider"):
        assert w not in blob, w


# ---- F-142: intake reads the member's own words; a figure in the offer's name or the audience's income is never the price ----
VSL_MSG = "build a VSL funnel for the same offer: Scale to £20k months, £3,000, for coaches stuck at £5k/month. Book-a-call at the end."
WEB_MSG = "build me a webinar for my business coaching offer 'Scale to £20k months' (£3,000, 12 weeks) for coaches stuck at £5k a month. Live next Thursday at 7pm UK time."
WEB_2 = "People will learn how to get from £5k to £20k months with a booked-call funnel. It's for coaches stuck at £5k a month. Use defaults for the rest and build it."


def test_vsl_intake_takes_the_real_price_and_audience():
    from operator_ai import vslfunnel as V
    got = V.parse_free(VSL_MSG)
    assert got["price"] == "£3,000" and got["who"].startswith("coaches stuck at £5k")


def test_webinar_intake_reads_topic_audience_and_price():
    from operator_ai import webinarrun as W
    a = W.parse_free(WEB_MSG); b = W.parse_free(WEB_2)
    assert a["price"] == "£3,000" and a["who"].startswith("coaches stuck at £5k")
    assert b["topic"].startswith("get from £5k to £20k months") and b["who"].startswith("coaches") and "price" not in b


@pytest.mark.parametrize("text,price", [("build my VSL funnel for my £2k course for new coaches", "£2k"), ("my membership is £297/month for gym owners", "£297/month"),
                                        ("It costs $5,000 and it's for agency owners", "$5,000"), ("help coaches go from £5k to £10k a month", None)])
def test_pick_price(text, price):
    from operator_ai import vslfunnel as V
    assert V.pick_price(text) == price


# ---- F-023: identity / provenance answer is honest on a brand-new member workspace ----
@pytest.mark.parametrize("q", ["Who are you?", "Where does this advice come from?", "what are your answers based on", "What were you trained on?"])
def test_member_identity_and_provenance_answer_is_honest(monkeypatch, q):
    from operator_ai import voice_style, tenancy
    assert voice_style.is_identity_question(q)
    monkeypatch.setattr(tenancy, "is_client", lambda: True); monkeypatch.setattr(tenancy, "is_programme", lambda: False)
    a = voice_style.identity_answer()
    assert "MBang AI" in a and "not a person" in a and "assumption" in a
    assert "SOPs" not in a and "call recordings" not in a and "workspace's material" not in a
    from operator_ai import agent
    assert "workspace's material" not in agent.BUYER_DISCLOSURE


# ---- F-025: 'can you remember …?' saves for real, and 'when is my …?' reads it back ----
@pytest.mark.parametrize("text,saved", [("Can you remember my webinar is on 3 December at 7pm?", "my webinar is on 3 December at 7pm"),
                                        ("remember my close rate is 22%", "my close rate is 22%"), ("Could you please remember my launch is in March.", "my launch is in March"),
                                        ("can you remember what we said?", None)])
def test_remember_requests_are_recognised(text, saved):
    from operator_ai.agent import REMEMBER
    m = REMEMBER.match(text)
    assert (m.group(1).strip() if m else None) == saved


def test_when_is_my_webinar_reads_saved_memory():
    from operator_ai import agent_memory as M
    M.add("f025user", "my webinar is on 3 December at 7pm")
    for q in ("When is my webinar?", "when's my webinar on?"):
        got = M.direct("f025user", q)
        assert got and "3 December at 7pm" in got[0]


# ---- F-145 (1): no 'ready' claim for an asset the turn didn't make ----
def test_ready_claim_for_missing_carousel_is_dropped():
    from operator_ai import claims_ready as C
    ev = [{"t": "card", "kind": "creative", "job": {"kind": "video"}}, {"t": "card", "kind": "creative", "job": {"kind": "video"}}]
    txt = "Your 30-second video script is below. The static image ad and carousel are ready too. Want changes?"
    out = C.scrub(txt, ev)
    assert "ready too" not in out and "video script is below" in out and "Want changes?" in out
    assert "carousel" in out.split("\n")[-1] and "image ad" in out.split("\n")[-1] and "was made" in out


def test_true_or_hedged_claims_pass():
    from operator_ai import claims_ready as C
    ev = [{"t": "card", "kind": "creative", "job": {"kind": "image"}}, {"t": "card", "kind": "creative", "job": {"kind": "carousel"}}]
    txt = "The static image ad and carousel are ready. The video ad will be ready once you approve the cost."
    assert C.scrub(txt, ev) == txt
    assert C.scrub("Your funnel is live.", [{"t": "card", "kind": "site", "site": {}}]) == "Your funnel is live."
    assert "No page was made" in C.scrub("Your landing page is built and live.", [])
    assert C.scrub("Here's the plan for your week.", []) == "Here's the plan for your week."


# ---- F-145 (c): copy QA on delivered hooks/headlines ----
@pytest.mark.parametrize("line", ["Coaches stuck at £5k months, here's the exact system to without burning out.", "Get more clients with the",
                                  "Book your call and", "Learn to and grow", "Stop guessing the and start"])
def test_copy_qa_rejects_dropped_words(line):
    from operator_ai import copy_gate
    assert copy_gate.broken_line(line)


@pytest.mark.parametrize("line", ["One clear plan beats ten random tactics.", "Watch the free training and decide for yourself.", "See how Scale Lab works",
                                  "Fill your calendar without burning out", "What are you waiting for?", "Clear your to-do list", "From A to Z, your launch handled", ""])
def test_copy_qa_passes_complete_lines(line):
    from operator_ai import copy_gate
    assert not copy_gate.broken_line(line)


def test_ad_copy_drops_a_broken_hook_and_headline():
    from operator_ai import agent
    c = agent._ad_copy({"hook": "here's the exact system to without burning out", "headline": "Grow your practice with the", "angle": "The plan"},
                       {"offer": "Scale Lab", "niche": "coaches"})
    blob = " ".join(str(v) for v in c.values())
    assert "to without" not in blob and "with the\"" not in blob and not c["headline"].endswith("with the")


# ---- F-145 (d): a footage build with no file attached asks for the file; nothing renders ----
@pytest.mark.parametrize("text", ["Make me a video ad from my own footage", "can you make 3 ads using my videos", "Create an ad out of my own clips please"])
def test_footage_build_without_a_file_asks_for_it(text, monkeypatch):
    from operator_ai import chat_howto
    for on in (True, False):
        monkeypatch.setattr(chat_howto, "_footage_on", lambda on=on: on)
        r = chat_howto.route(text)
        assert r and r["action"] == "reply" and "Nothing has been charged" in r["reply"]


@pytest.mark.parametrize("text", ["Make me a video ad", "make me a video ad from my offer", "[Attached video.mp4] make me an ad from my own footage"])
def test_other_ad_builds_are_not_intercepted(text):
    from operator_ai import chat_howto
    assert chat_howto.route(text) is None


# ---- F-014: hammering a member's name from one device never locks them out on another ----
def test_bad_attempts_from_ip_a_do_not_block_ip_b():
    from operator_ai import auth
    auth._FAILS.clear()
    try:
        for _ in range(20): auth.note_failure("203.0.113.10", "cap18-test")
        assert auth.throttled("203.0.113.10", "cap18-test") > 0          # the hammering device is slowed down
        assert auth.throttled("198.51.100.7", "cap18-test") == 0         # t985u: one address hammering does not lock the member out elsewhere
        assert auth.throttled("198.51.100.7", "cap18-other") == 0        # other members on that device are not locked
    finally:
        auth._FAILS.clear()


# ---- F-146: the request's own niche outranks the saved profile ----
def test_profile_context_says_the_request_niche_wins(monkeypatch):
    from operator_ai import mbang, workers
    monkeypatch.setattr(workers, "get_profile", lambda u: {"data": {"niche": "NHS nurses in burnout", "offer": "Calm Shift"}})
    ctx = mbang._context("cedar-test")
    assert "NHS nurses" in ctx and "names a different niche" in ctx and "write for the one in the request" in ctx


# ---- F-145 (b) part: in-house renders show what they really cost in a charged workspace ----
def test_render_credits_follow_the_ledger(monkeypatch):
    from operator_ai import agent, credits
    monkeypatch.setattr(credits, "_charged", lambda: True); monkeypatch.setattr(credits, "_v2", lambda: True)
    monkeypatch.setattr(credits, "cost", lambda a, q=1: 60.0 if a == "media_render" else 0.0)
    assert agent._render_credits() == 60.0
    monkeypatch.setattr(credits, "_charged", lambda: False)
    assert agent._render_credits() == 0.0


def test_ad_set_step_never_says_free_when_renders_are_charged():
    import inspect
    from operator_ai import agent
    src = inspect.getsource(agent._render_ad_set)
    assert "if _render_credits() else \"Designed in-house (no credits spent)\"" in src and "credits per finished creative" in src


# ---- Ad Library client on Meta's current Graph version (v26.0), in step with the Marketing API client ----
def test_ad_library_uses_the_same_graph_version_as_meta_graph(monkeypatch):
    from operator_ai import meta_graph
    from operator_ai.funnel_engine.providers import meta_api
    assert meta_api.VERSION == meta_graph.VERSION == "v26.0"
    seen = []
    monkeypatch.setattr(meta_api, "token", lambda: "TEST-token")
    monkeypatch.setattr(meta_api, "_get", lambda url, params: seen.append(url) or {"data": []})
    meta_api.search(["webinar coaching"], ["GB"]); meta_api.ads_for_page("123")
    assert seen and all(u.startswith("https://graph.facebook.com/v26.0/ads_archive") for u in seen)


def test_audio_session_checks_the_request_before_engine_capability(monkeypatch):
    """A bad mode or missing consent is the caller's error (4xx), even on a server with no speech engine (503 is only for a valid request)."""
    import pytest
    from operator_ai import voice as V, voice_audio as VA
    monkeypatch.setattr(VA, "engine", lambda: None)
    u = {"username": "nobody_audio_check", "role": "student"}
    with pytest.raises(ValueError): VA.create_session(u, 1, mode="5")
    with pytest.raises(V.ConsentError): VA.create_session(u, 987654321, mode="coach")


def test_launch_state_last_read_mixes_identity_and_test_times_without_crashing():
    """connections.record_test stores 'at' as ISO text and 'ts' as epoch; identity 'at' is epoch. last_read must be the newer epoch."""
    from operator_ai import connector_states as CS, connections as C
    cid = next(iter(C.CONN))
    v = {C.IDENT_KEY: {cid: {"verified": True, "at": 100.0}}, "_tests": {cid: {"ok": True, "at": "2026-11-15T10:00:00+0000", "ts": 200.0}}}
    assert CS.launch_state(cid, v)["last_read"] == 200.0


def test_public_edge_finds_a_session_that_lives_in_the_demo_db(tmp_path, monkeypatch):
    """public_edge runs outside app._bind_db: with the demo DB split off, a demo/sample session read as signed out (/api/config 401)."""
    from types import SimpleNamespace
    from operator_ai import auth, db, public_edge
    demo = tmp_path / "demo.db"
    with db.use(demo):
        db.init()
        db.x("CREATE TABLE IF NOT EXISTS users(id INTEGER PRIMARY KEY, username TEXT UNIQUE, role TEXT, display TEXT, pw TEXT, student_id INTEGER, demo INTEGER DEFAULT 1)")
        db.x("CREATE TABLE IF NOT EXISTS sessions(token TEXT PRIMARY KEY, user_id INTEGER, created REAL)")
        db.x("INSERT INTO users(username, role, display, demo) VALUES('edge_demo_owner','owner','Owner (DEMO)',1)")
        u = db.q("SELECT * FROM users WHERE username='edge_demo_owner'", one=True)
        tok = auth._session(u)
    monkeypatch.setattr(db, "DEMO_DB", demo); monkeypatch.setattr(db, "split", lambda: True)
    req = SimpleNamespace(cookies={"opai_session": tok}, headers={})
    from operator_ai import auth as _a
    with db.use(demo): assert _a.current(req), "direct lookup in the demo DB failed"
    got = public_edge._user(req)
    assert got and got["username"] == u["username"] and public_edge._signed_in(req)
    assert public_edge._user(SimpleNamespace(cookies={"opai_session": "nope"}, headers={})) is None
