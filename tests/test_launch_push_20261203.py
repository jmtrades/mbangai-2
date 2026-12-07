"""launch-push (3 Dec 2026, Junior t886u: launch in 5 hours). Offline, no keys, no network.

1  Running code is OFF by default (security report A11: build_runner is an audit hook + rlimits in the web container, not a VM).
2  /pricing quotes the one membership: $297 a month or $2,497 a year (Junior t887u); no £ plan table; honest that card payments aren't open yet.
3  Terms carry membership renewal and cancelling; /dpa exists (it was a 404) with the same placeholders and draft banner as every legal page.
4  Stripe Connect (the card that said "Connect with ramsey elkhatib") is Coming soon for members until MBang's own Connect app is confirmed.
5  Chat requests for Coming soon capabilities (acting on websites, calls, sending texts) get one honest answer: nothing opened, dialled or sent.
6  No supplier name in the "what can you do" answer."""
import pytest
from fastapi.testclient import TestClient

from operator_ai import build_runner, connector_states as cs, launch_soon as LS, member_features as MF, price_book, system_builder as S

MEMBER = {"username": "m1", "role": "student"}


# ------------------------------------------------------------------ 1. code run off by default
def test_code_run_is_off_by_default_and_runs_nothing(monkeypatch):
    monkeypatch.delenv("OPERATOR_CODE_RUN", raising=False)
    ran = []
    monkeypatch.setattr(build_runner, "run", lambda *a, **k: ran.append(1) or {"ok": True, "files": [], "stdout": ""})
    r = S.build(MEMBER, "Run this:\n```python\nprint(2+2)\n```", "code")
    assert r["status"] == "coming_soon" and "Coming soon" in r["text"] and not r["files"] and not ran
    assert "nothing was run" in r["text"]
    assert MF.coming_soon("build.code_run") and "build.code_sandboxed" not in MF.PROVEN


def test_code_run_needs_the_owner_opt_in_and_a_network_namespace(monkeypatch):
    monkeypatch.setenv("OPERATOR_CODE_RUN", "1")
    monkeypatch.setattr(build_runner, "netns_ok", lambda: False)
    assert S.code_run_on() is False                       # opted in, but this host can't cut the network: still off
    monkeypatch.setattr(build_runner, "netns_ok", lambda: True)
    assert S.code_run_on() is True
    monkeypatch.setenv("OPERATOR_CODE_RUN", "0")
    assert S.code_run_on() is False


def test_web_app_answer_points_to_the_builder_and_labels_publishing_beta():
    assert "calculation" not in S.WEBAPP_BETA and "/api/mbang/webapps/studio" in S.WEBAPP_BETA and "Beta" in S.WEBAPP_BETA


# ------------------------------------------------------------------ 2. pricing
@pytest.fixture
def c():
    from operator_ai.app import app
    return TestClient(app)


def test_pricing_page_quotes_297_a_month_and_2497_a_year(c):
    t = c.get("/pricing").text
    assert "$297 a month" in t and "$2,497 a year (save $1,067)" in t
    assert "4,970" not in t and "two months free" not in t
    assert "£" not in t and "Starter" not in t and "Agency" not in t
    assert "Card payments open shortly" in t and "nothing is charged" in t
    assert "renew automatically" in t and "cancel any time" in t
    assert "Coming soon" in t                                   # unproven features are not part of what is paid for
    m = price_book.MEMBERSHIP
    assert (m["monthly"], m["yearly"], m["currency"]) == (297, 2497, "usd") and m["yearly_confirmed"] is True


# ------------------------------------------------------------------ 3. legal
def test_terms_cover_membership_renewal_and_cancelling(c):
    t = c.get("/terms").text
    assert "Membership, renewal and cancelling" in t and "$297 a month, or $2,497 a year" in t
    assert "renews automatically" in t and "Cancel any time in Billing" in t
    assert "cite programme material" not in t                  # members are not told which lesson advice came from


def test_dpa_page_exists_with_placeholders_not_an_invented_entity(c, monkeypatch):
    for k in ("OPERATOR_LEGAL_ENTITY", "OPERATOR_LEGAL_ADDRESS"): monkeypatch.delenv(k, raising=False)
    r = c.get("/dpa")
    assert r.status_code == 200
    t = r.text
    assert "Data Processing Agreement" in t and "processor" in t and "/subprocessors" in t
    assert "Draft: pending legal review" in t                    # same banner as every legal page until Junior gives the details
    assert "Ltd" not in t and "Limited" not in t                 # nothing invented


# ------------------------------------------------------------------ 4. Stripe Connect card
def test_stripe_connect_is_coming_soon_for_members_until_confirmed(monkeypatch):
    monkeypatch.delenv("OPERATOR_PROVIDERS_READY", raising=False)
    assert cs.start_blocked("stripe") is True and MF.coming_soon("connect.stripe")
    monkeypatch.setenv("OPERATOR_PROVIDERS_READY", "stripe")
    assert cs.start_blocked("stripe") is False


def test_stripe_card_shows_coming_soon_to_a_member(monkeypatch):
    monkeypatch.delenv("OPERATOR_PROVIDERS_READY", raising=False)
    from operator_ai import connections
    info = connections.connect_info("stripe_pay", ("stripe", "stripe_pay"), member=True)
    assert info["available"] is False and info.get("status_text") == "Coming soon"
    assert "ramsey" not in str(info).lower()


# ------------------------------------------------------------------ 5. chat asks for Coming soon capabilities
@pytest.mark.parametrize("text,key", [
    ("Can you call my leads tomorrow?", "voice.calls"),
    ("call these 5 prospects", "voice.calls"),
    ("start a voice call", "voice.calls"),
    ("Text my leads that the webinar starts at 7", "send.sms_whatsapp"),
    ("send an SMS to all my leads about the offer", "send.sms_whatsapp"),
])
def test_requests_for_coming_soon_capabilities_get_the_honest_answer(text, key):
    assert LS.which(text) == key
    r = LS.route(text)
    # t990u: calls with the AI avatar now work, so the voice.calls answer no longer says "Coming soon"; it says outbound calling isn't connected
    assert r["action"] == "reply" and r["reply"] == LS.ANSWERS[key]
    assert ("isn't connected yet" in r["reply"]) if key == "voice.calls" else ("Coming soon" in r["reply"])
    assert MF.coming_soon(key)

# Junior t888u (12:11 UK): acting on websites moved from Coming soon to a live Beta web task (agentpc/web_agent.py, tests/test_web_agent.py)
@pytest.mark.parametrize("text", [
    "Can you go on calendly.com and book me a slot for Friday?", "Go to https://example.com/apply and fill in the application for me",
    "please fill out the contact form on their website for me", "can you log in to my Shopify account and change the price",
    "I want you to open amazon.co.uk and order paper",
])
def test_requests_to_act_on_websites_go_to_the_beta_web_task_not_coming_soon(text):
    from operator_ai.agentpc import web_agent as WA
    assert LS.route(text) is None and WA.wants(text) and MF.beta("browser.actions") and not MF.coming_soon("browser.actions")


@pytest.mark.parametrize("text", [
    "How do I call my leads?", "Should I call my leads or text them?", "Write a script for when I call my leads",
    "Use my website https://acme.com to build a funnel with a book a call button", "Draft an Instagram post about my offer",
    "What's on https://example.com/pricing?", "Open https://example.com and tell me what they sell",
    "call me Junior from now on", "Review my sales call https://fathom.video/x", "Write an SMS for my leads",
    "Write 3 texts I can send my leads", "Research acme.com and their offer", "Send my leads an email about the webinar",
    "Write an email asking them to book a call with me", "Build me a landing page", "Make a VSL funnel with a book a call page",
    "How do I get more people to book a call with me?", "schedule my posts for next week",
    # real approval-gated flows keep these: exec booking, the booking-request page, the social publisher
    "book a call with jane smith tomorrow at 3pm", "Make me a booking page", "post this to instagram https://cdn.example/class.jpg",
    "Book Jane Smith in for an initial assessment on Friday at 10am",
])
def test_ordinary_asks_and_coaching_questions_are_not_caught(text):
    from operator_ai.agentpc import web_agent as WA
    assert LS.which(text) is None and LS.route(text) is None and not WA.wants(text)


def test_use_my_computer_is_coming_soon_only_where_the_computer_is_off(monkeypatch):
    from operator_ai.agentpc import chat as PC
    monkeypatch.setattr(PC, "enabled_for", lambda u: False)
    assert LS.which("use my computer to sign up for this", MEMBER) == "browser.actions"
    monkeypatch.setattr(PC, "enabled_for", lambda u: True)
    assert LS.which("use your computer to make me a spreadsheet", MEMBER) is None


def test_every_coming_soon_answer_says_nothing_happened_and_offers_what_works():
    for k, a in LS.ANSWERS.items():
        if k == "voice.calls": assert "isn't connected yet" in a and "Coming soon" not in a; assert "nothing was" in a.lower() and a.rstrip().endswith("?"); continue   # t990u
        assert "Coming soon" in a and "nothing was" in a.lower() and a.rstrip().endswith("?"), k


def test_the_chat_planner_answers_before_any_tool_runs(monkeypatch):
    from operator_ai import agent
    monkeypatch.setattr(agent, "client", lambda: None)
    out = agent.plan("Can you call my leads tomorrow?", None, MEMBER)
    p = out[0] if isinstance(out, tuple) else out
    assert p["action"] == "reply" and p["reply"] == LS.ANSWERS["voice.calls"]


# ------------------------------------------------------------------ 6. no supplier names
def test_what_can_you_do_names_no_supplier(monkeypatch):
    from operator_ai import agent
    monkeypatch.setattr(agent, "client", lambda: None)
    assert "Higgsfield" not in agent._can_do(False) and "Higgsfield" not in agent._can_do(True)


# ------------------------------------------------------------------ 7. calls say Coming soon on every member entry point
def test_voice_screens_say_coming_soon_when_the_server_has_no_speech_or_phone():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "web" / "src"
    va = (root / "views" / "VoiceAgent.tsx").read_text(encoding="utf-8")
    assert 'data-testid="voice-coming-soon"' in va and "!h.stt.installed" in va and "h.phone.gates.length > 0" in va
    assert 'soon("Phone line", noPhone)' in va and 'href="/video-call"' in va   # t990u
    mc = (root / "components" / "MemberCall.tsx").read_text(encoding="utf-8")
    assert "Voice and video calls are Coming soon" not in mc and 'href="/video-call"' in mc and "No speech engine on this server" not in mc   # t990u: the avatar call works
    menu = (root / "components" / "SimpleMenu.tsx").read_text(encoding="utf-8")
    for label in ("Your computer", "Phone line"): assert f'label: "{label}"' in menu
    assert 'label: "Voice and video calls"' not in menu and "label: VIDEO_CALL.menu" in menu   # t990u: now a working row


def test_landing_labels_unproven_items_coming_soon_and_promises_no_lesson_citations():
    from pathlib import Path
    root = Path(__file__).resolve().parents[1] / "web"
    land = (root / "src" / "door" / "Landing.tsx").read_text(encoding="utf-8")
    assert "Rolling out" not in land and "rolling out" not in land and "Cited lessons" not in land
    for soon in ("Its own computer and browser", "Runs code for you", "Books calls into your calendar"):   # t990u: avatar voice/video calls work for members
        assert f'["{soon}", "R"]' in land, soon
    assert '"Builds web apps with their own database (publishing is Beta)"' in land and "Full web apps with their own database" not in land   # webapps-domains merged
    assert '"Does tasks on websites for you, with your approval (Beta)"' in land and "Fills in forms and books on websites" not in land   # Junior t888u: Beta, live
    assert "$297 a month or $2,497 a year" in land and "50,000 credits included each month" in land and "4,970" not in land
    door = (root / "door.html").read_text(encoding="utf-8")
    assert "booking and reporting" not in door and "run for you" not in door


# ------------------------------------------------------------------ yearly price (Junior t887u, 12:10 UK: "$4000 as yearly")
def test_yearly_saving_is_worked_out_from_the_prices():
    assert price_book.membership_yearly_saving() == 12 * 297 - 2497 == 1067
    assert price_book.membership_price_line() == "$297 a month, or $2,497 a year (save $1,067)"
    assert price_book.membership_price_line({**price_book.MEMBERSHIP, "yearly": 6000}).endswith("(save $0)")
    assert price_book.MEMBERSHIP["included_credits"] == 50000
    assert price_book.membership_credits_line() == "50,000 credits a month included (the same each month on yearly)"


def test_refunds_page_quotes_the_membership_and_yearly_cancelling(c):
    t = c.get("/refunds").text
    assert "id='refund-membership'" in t and "$297 a month, or $2,497 a year (save $1,067)" in t and "4,970" not in t
    assert "the year on yearly" in t and "renews every year" in t
    assert "50,000 credits a month included (the same each month on yearly)" in t


def test_api_credits_membership_carries_the_yearly_price():
    from operator_ai import api_credits
    import inspect
    assert '"yearly": _m["yearly"]' in inspect.getsource(api_credits)
    assert price_book.MEMBERSHIP["yearly"] == 2497 and price_book.MEMBERSHIP["included_credits"] == 50000
    assert '"included_credits": _pbm.membership_included_credits' in inspect.getsource(api_credits)


def test_stripe_test_catalogue_has_the_membership_at_29700_and_249700_usd():
    import importlib.util, pathlib
    sp = pathlib.Path(__file__).resolve().parents[1] / "scripts" / "stripe_bootstrap.py"
    spec = importlib.util.spec_from_file_location("sb_lp", sp); SB = importlib.util.module_from_spec(spec); spec.loader.exec_module(SB)
    products, prices = SB.catalogue()
    assert {"id": "opai_membership", "name": "MBang AI membership", "kind": "membership", "ref": "membership"} in products
    mem = {p["lookup_key"]: (p["unit_amount"], p["currency"], p["interval"]) for p in prices if p["product"] == "opai_membership"}
    assert mem == {"opai_membership_m_usd": (29700, "usd", "month"), "opai_membership_y_usd": (249700, "usd", "year")}
    assert all(p["meta"].get("plan") == "membership" and p["meta"].get("credits") == "50000" for p in prices if p["product"] == "opai_membership")

def test_pricing_and_terms_quote_the_included_credits(c):
    for path in ("/pricing", "/terms"):
        t = c.get(path).text
        assert "50,000 credits a month included (the same each month on yearly)" in t, path


def test_membership_plan_grants_50000_and_maps_from_the_stripe_catalogue():
    from operator_ai import credits
    c = credits.config()
    assert c["plans"]["membership"]["monthly_credits"] == 50000
    assert c["plan_prices"]["opai_membership_m_usd"] == "membership"
    assert c["plan_prices"]["opai_membership_y_usd"] == "membership"
    assert credits._plan_for({"lookup_key": "opai_membership_m_usd", "metadata": {"plan": "membership"}}) == "membership"
    assert credits._plan_for({"lookup_key": "opai_membership_y_usd"}) == "membership"

