"""t945 (c): Calendly cancel (tap: Calendly emails the guest) / no-show (no tap), chat access to Typeform forms, Whop products and
membership cancels, Pinterest/LinkedIn campaign budgets (spend: always a tap), and PayPal's own-account permission message.
CONTROLLED: every provider is a fake (tests/exec_fakes.FakeNet); not proven against real accounts."""
import pytest
from operator_ai import tenancy, exec_hub as hub, oauth_connect as oc, llm
from tests.exec_fakes import net, tenant, OWNER, Resp  # noqa: F401
from tests.test_agent_exec import T

pytestmark = pytest.mark.setup_runs_now
CAL = "https://api.calendly.com"
EV = CAL + "/scheduled_events/EV1"


@pytest.fixture(autouse=True)
def nollm(monkeypatch): monkeypatch.setattr(llm, "available", lambda: False)


def _cal(): return tenant("calendly", {"token": "cal_secret"}, live=True, area="calendly")


def _calendly_routes(net):
    net.on("GET", "/users/me", {"resource": {"uri": CAL + "/users/U1", "name": "Sam"}})
    net.on("GET", "/scheduled_events/EV1/invitees", {"collection": [{"uri": EV + "/invitees/I1", "email": "lee@example.com"}]},
           {"collection": [{"uri": EV + "/invitees/I1", "email": "lee@example.com", "no_show": {"uri": CAL + "/invitee_no_shows/NS1"}}]})   # Phase H: the read-back after the mark shows the no-show
    net.on("GET", "/scheduled_events/EV1", {"resource": {"uri": EV, "status": "canceled"}})   # Phase H: the read-back after a cancel (registered before the broader list route)
    net.on("GET", "/scheduled_events", {"collection": [{"uri": EV, "status": "active", "name": "Strategy Call", "start_time": "2026-12-08T10:00:00Z"}]})


def test_calendly_gates():
    hub.load_areas()
    assert hub.effective_gate("calendly", "cancel_booking") == "send" and hub.effective_gate("calendly", "mark_no_show") is None


def test_calendly_no_show_runs_now_cancel_waits(net):
    _calendly_routes(net); net.on("POST", "/invitee_no_shows", {"resource": {}}); net.on("POST", "/cancellation", {"resource": {}})
    with tenancy.use(_cal()):
        n = hub.propose("calendly", "mark_no_show", {"email": "Lee@example.com"}, OWNER)
        c = hub.propose("calendly", "cancel_booking", {"email": "lee@example.com", "reason": "ill"}, OWNER)
        assert n["status"] == "done" and c["status"] == "awaiting"
        assert n["result"]["confirmed"] is True   # Phase H: read back from Calendly before "done"
        assert not any(x["url"].endswith("/cancellation") for x in net.calls)
        d = hub.decide(c["id"], "approved", OWNER)
    posts = [x for x in net.calls if x["method"] == "POST"]
    assert posts[0]["json"] == {"invitee": EV + "/invitees/I1"}
    assert d["status"] == "done" and posts[-1]["url"] == EV + "/cancellation" and posts[-1]["json"] == {"reason": "ill"}
    assert d["result"]["confirmed"] is True and net.calls[-1]["method"] == "GET" and net.calls[-1]["url"] == EV
    assert "cal_secret" not in str(d)


@pytest.mark.parametrize("text,tool,area", [
    ("cancel lee@example.com's Calendly booking because I'm ill", "calendly_booking", None),
    ("mark lee@example.com as a no-show in Calendly", "calendly_booking", None),
    ("Create a Typeform called \"Apply\": name, email, phone", "area_do", "typeform"),
    ("Create a Whop product called \"VIP Coaching\"", "area_do", "whop"),
    ("cancel sam@example.com's Whop membership", "area_do", "whop"),
    ("set the budget on my Pinterest ads campaign \"Spring\" to $30", "area_do", "pinterest_ads"),
    ("change my LinkedIn ads budget for \"Leads Q1\" to $50 a day", "area_do", "linkedin_ads"),
])
def test_chat_routes(text, tool, area):
    from operator_ai import agent_plus as AP
    r = AP.fast_plan(text, 1, OWNER)
    c = r[0]["calls"][0] if r else {}
    assert c.get("tool") == tool and (area is None or c.get("area") == area), (text, r)


def _area_do(text, aid):
    from operator_ai import agent_exec as X
    hub.load_areas(); ts = T(text); r = X.TOOLS["area_do"](ts, 1, {"area": aid}, OWNER); return ts, r


def test_typeform_form_built_from_chat(net):
    net.on("POST", "api.typeform.com/forms", {"id": "abcd1234", "_links": {"display": "https://x.typeform.com/to/abcd1234"}})
    with tenancy.use(tenant("typeform", {"token": "tf"}, live=True, area="typeform")):
        ts, r = _area_do('Create a Typeform called "Apply": name, email, phone', "typeform")
    body = [x for x in net.calls if x["method"] == "POST"][0]["json"]
    assert body == {"title": "Apply", "fields": [{"title": "name", "type": "short_text"}, {"title": "email", "type": "email"}, {"title": "phone", "type": "phone_number"}]}


def test_whop_cancel_waits_for_tap(net):
    net.on("GET", "/memberships", {"data": [{"id": "mem_1", "status": "active", "product": {"title": "VIP"}, "user": {"email": "sam@example.com"}}]})
    with tenancy.use(tenant("whop", {"token": "wt", "company_id": "biz_abc12345"}, live=True, area="whop")):
        ts, r = _area_do("cancel sam@example.com's Whop membership", "whop")
        from operator_ai import db
        row = db.q("SELECT op, status, payload FROM ex_actions WHERE area='whop' AND op='cancel_membership'", one=True)
    assert row and row["status"] == "awaiting" and '"membership_id": "mem_1"' in row["payload"] and '"at_period_end": true' in row["payload"]
    assert not [x for x in net.calls if x["method"] != "GET"]
    assert any("waiting" in str(e.get("label", "")).lower() for e in ts.events if e.get("t") == "step") or any("Approve" in s for s in ts.said), ts.said


def test_ads_budget_is_spend_and_waits(net):
    net.on("GET", "/campaigns", {"items": [{"id": "626736533506", "name": "Spring", "status": "ACTIVE", "daily_spend_cap": 10_000_000}]})
    with tenancy.use(tenant("pinterest_ads", {"token": "pt", "ad_account_id": "549755885175"}, live=True, area="pinterest_ads")):
        ts, r = _area_do('set the budget on my Pinterest ads campaign "Spring" to $30', "pinterest_ads")
        from operator_ai import db
        row = db.q("SELECT status, payload FROM ex_actions WHERE area='pinterest_ads' AND op='set_daily_cap'", one=True)
    assert row and row["status"] == "awaiting" and '"daily_cap": 30.0' in row["payload"] and '"was": 10.0' in row["payload"]
    assert hub.effective_gate("pinterest_ads", "set_daily_cap") == "spend"
    assert not [x for x in net.calls if x["method"] == "PATCH"], net.calls
    assert any("Approve" in s for s in ts.said), ts.said


@pytest.fixture
def ppkeys(monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {})
    monkeypatch.setenv("OPERATOR_PAYPAL_CLIENT_ID", "ppid"); monkeypatch.setenv("OPERATOR_PAYPAL_CLIENT_SECRET", "ppsec")
    monkeypatch.delenv("OPERATOR_PAYPAL_MODE", raising=False)


def _pp(): return tenant("paypal_pay", {"token": "pp_user", "merchant_id": "ABCDEFGH1234", "email": "shop@example.com"}, live=True, area="paypal_pay")


def test_paypal_without_onboarding_says_so(net, ppkeys):
    net.on("POST", "/v1/oauth2/token", {"access_token": "platform_tok"})
    net.on("POST", "/v2/checkout/orders", Resp(403, {"name": "NOT_AUTHORIZED", "message": "Authorization failed due to insufficient permissions."}))
    with tenancy.use(_pp()):
        a = hub.propose("paypal_pay", "create_order", {"amount": 10, "currency": "GBP"}, OWNER)
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "failed" and "permission" in d["error"]["message"] and "Press Connect" in d["error"]["fix"]
    assert "platform_tok" not in str(d) and "ppsec" not in str(d)


def test_paypal_sandbox_merchant_never_asserted_on_live(net, ppkeys, monkeypatch):
    with tenancy.use(_pp()):
        oc._meta("paypal_pay", provider="paypal", mode="sandbox")
        monkeypatch.setenv("OPERATOR_PAYPAL_MODE", "live")
        a = hub.propose("paypal_pay", "create_order", {"amount": 10, "currency": "GBP"}, OWNER)
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "failed" and "sandbox mode" in d["error"]["message"] and not net.calls


@pytest.mark.parametrize("text", ["add sam@example.invalid to my Kit welcome sequence", "list my Kit sequences"])
def test_kit_sequence_named(text):
    from operator_ai import agent_integrations as AI
    assert AI.named_area(text) == "kit"


def test_not_connected_action_says_it_will_do_it(net):
    with tenancy.use(tenant(practice=False)):
        ts, r = _area_do("pause my Klaviyo welcome flow", "klaviyo")
    assert "I'll do that for you" in ts.said[-1] and not net.calls


def test_kit_sequence_goes_to_sequence_op(net):
    net.on("GET", "api.kit.com/v4/sequences", {"sequences": [{"id": 40, "name": "Welcome", "hold": False}]})
    with tenancy.use(tenant("kit", {"token": "kt"}, live=True, area="kit")):
        ts, r = _area_do("add sam@example.invalid to my Kit welcome sequence", "kit")
        from operator_ai import db
        row = db.q("SELECT status, payload FROM ex_actions WHERE area='kit' AND op='add_to_sequence'", one=True)
    assert row and row["status"] == "awaiting" and '"sequence_id": 40' in row["payload"]
    assert not [x for x in net.calls if x["method"] == "POST"]


@pytest.mark.parametrize("text,aid", [('Create a Whop product called "VIP Coaching"', "whop"), ("add sam@example.invalid to my Kit welcome sequence", "kit")])
def test_not_connected_sentence_has_no_placeholder(net, text, aid):
    with tenancy.use(tenant(practice=False)):
        ts, r = _area_do(text, aid)
    assert "none" not in ts.said[-1].lower().replace("nothing", "")
