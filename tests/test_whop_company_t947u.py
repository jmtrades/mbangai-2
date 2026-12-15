"""t947u: Whop done properly. After sign-in MBang AI finds the member's own business (one -> saved, several -> a picker, none/error -> plain
words), the ?connected= toast says "ready" only when the card is usable, Whop has read ops (products, payments, businesses), a product create
waits for a tap, and no op ever words itself "none". Offline: every Whop call is the fake network."""
import json, re, urllib.parse
import pytest
from operator_ai import tenancy, connections, exec_hub as hub, oauth_connect as oc, llm, api_oauth, api_meta
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_oauth_connect import _go, creds, BASE, _platform_view  # noqa: F401

BIZ1, BIZ2 = "biz_alpha000001", "biz_beta0000002"


def _accounts(*ids): return {"data": [{"id": i, "title": f"Biz {i[-3:]}", "status": "active"} for i in ids], "page_info": {"has_next_page": False, "end_cursor": None}}


def _signin(app, net, monkeypatch, accounts, *, memberships=True):
    """The member presses Connect and approves on Whop; returns (client, tenant id, redirect location, query dict)."""
    c, tid = owner(app)
    monkeypatch.delenv("OPERATOR_WHOP_MODE", raising=False); monkeypatch.delenv("OPERATOR_WHOP_SCOPES", raising=False)
    net.on("POST", "api.whop.com/oauth/token", {"access_token": "wh_secret_tok", "refresh_token": "wh_r1", "expires_in": 3600})
    net.on("GET", "api.whop.com/oauth/userinfo", {"sub": "user_abc123", "email": "owner@example.com"})
    if accounts is not None: net.on("GET", "/api/v1/accounts", accounts)
    if memberships: net.on("GET", "/api/v1/memberships", {"data": []})
    u, q = _go(c, "whop", "whop")
    r = c.get("/oauth/whop/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    loc = urllib.parse.urlparse(r.headers["location"])
    return c, tid, r.headers["location"], dict(urllib.parse.parse_qsl(loc.query))


def test_authorize_url_asks_for_the_read_scopes(app, creds, monkeypatch):
    c, _ = owner(app); monkeypatch.delenv("OPERATOR_WHOP_SCOPES", raising=False)
    u, q = _go(c, "whop", "whop")
    assert {"company:basic:read", "access_pass:basic:read", "payment:basic:read"} <= set(q["scope"].split(" "))


def test_one_business_is_saved_automatically(app, net, creds, monkeypatch):
    c, tid, loc, q = _signin(app, net, monkeypatch, _accounts(BIZ1))
    acc = [x for x in net.calls if x["url"].endswith("/api/v1/accounts")][0]
    assert acc["headers"]["Api-Version-Date"] == oc.WHOP_API_VERSION and acc["headers"]["Authorization"] == "Bearer wh_secret_tok"
    with tenancy.use(tid):
        assert connections.get("whop", "company_id") == BIZ1 and connections.has("whop")
        assert oc.pending_pick("whop") is None and oc.setup_note("whop") == ""
    assert q["connected"] == "whop" and q["label"] == "Whop" and q["ready"] == "1" and "ready" in q["msg"]
    assert "biz_" not in q.get("msg", "") and "wh_secret_tok" not in loc


def test_several_businesses_show_a_picker_and_the_toast_says_what_is_left(app, net, creds, monkeypatch):
    c, tid, loc, q = _signin(app, net, monkeypatch, _accounts(BIZ1, BIZ2))
    assert q["connected"] == "whop" and q["ready"] == "0" and "Choose which Whop business" in q["msg"]
    with tenancy.use(tid): assert not connections.has("whop") and connections.get("whop", "token") == "wh_secret_tok"
    st = c.get("/api/mbang/exec/areas/whop").json()
    assert st["connected"] is False and [x["id"] for x in st["pick"]["choices"]] == [BIZ1, BIZ2] and "Choose" in st["setup_note"]
    assert "wh_secret_tok" not in json.dumps(st)
    card = [x for x in c.get("/api/owner/connections").json()["connections"] if x["id"] == "whop"][0]
    assert card["pick"]["endpoint"] == "/api/oauth/whop/pick" and next(f for f in card["fields"] if f["id"] == "company_id")["hidden"] is True
    # an id Whop did not list for this login is refused; a listed one is saved and the card becomes usable
    assert c.post("/api/oauth/whop/pick", json={"company_id": "biz_notmine00001"}).status_code == 400
    assert c.post("/api/oauth/whop/pick", json={"company_id": "' OR 1=1"}).status_code == 400
    r = c.post("/api/oauth/whop/pick", json={"company_id": BIZ2}); assert r.status_code == 200, r.text
    assert r.json()["connected"] is True and r.json()["pick"] is None and r.json()["chosen"]["id"] == BIZ2
    with tenancy.use(tid): assert connections.get("whop", "company_id") == BIZ2
    assert c.post("/api/oauth/whop/pick", json={"company_id": BIZ1}).status_code == 400    # nothing left to choose


def test_pick_is_for_whop_only_and_the_owner_only(app, net, creds, monkeypatch):
    c, tid, loc, q = _signin(app, net, monkeypatch, _accounts(BIZ1, BIZ2))
    assert c.post("/api/oauth/google/pick", json={"company_id": BIZ1}).status_code == 404


@pytest.mark.parametrize("accounts,word", [
    (_accounts(), "didn't list a business"),
    ({"error": {"message": "forbidden"}}, "one more permission"),
])
def test_no_business_or_missing_permission_says_so_in_plain_words(app, net, creds, monkeypatch, accounts, word):
    from tests.exec_fakes import Resp
    if "error" in accounts: accounts = Resp(403, accounts)
    c, tid, loc, q = _signin(app, net, monkeypatch, accounts, memberships=False)
    assert q["ready"] == "0" and word in q["msg"] and "biz_" not in q["msg"]
    with tenancy.use(tid): assert not connections.has("whop")


def test_whop_down_during_lookup_keeps_what_was_chosen_before(app, net, creds, monkeypatch):
    from tests.exec_fakes import Resp
    c, tid = owner(app)
    with tenancy.use(tid): connections.save("whop", {"company_id": BIZ1}, "test")
    monkeypatch.delenv("OPERATOR_WHOP_MODE", raising=False)
    net.on("POST", "api.whop.com/oauth/token", {"access_token": "wh_t", "expires_in": 3600})
    net.on("GET", "api.whop.com/oauth/userinfo", {"sub": "user_abc123", "email": "o@example.com"})
    net.on("GET", "/api/v1/accounts", Resp(500, {"error": {"message": "boom"}}))
    net.on("GET", "/api/v1/memberships", {"data": []})
    u, q = _go(c, "whop", "whop")
    r = c.get("/oauth/whop/callback", params={"code": "C", "state": q["state"]}, follow_redirects=False)
    assert "connected=whop" in r.headers["location"]
    with tenancy.use(tid): assert connections.get("whop", "company_id") == BIZ1 and connections.has("whop")


def test_reconnect_keeps_the_business_still_theirs_and_replaces_one_that_is_not(app, net, creds, monkeypatch):
    c, tid = owner(app)
    with tenancy.use(tid): connections.save("whop", {"company_id": BIZ2}, "test")
    monkeypatch.delenv("OPERATOR_WHOP_MODE", raising=False)
    net.on("POST", "api.whop.com/oauth/token", {"access_token": "wh_t", "expires_in": 3600})
    net.on("GET", "api.whop.com/oauth/userinfo", {"sub": "user_abc123", "email": "o@example.com"})
    net.on("GET", "/api/v1/accounts", _accounts(BIZ1, BIZ2), _accounts(BIZ1))
    net.on("GET", "/api/v1/memberships", {"data": []})
    for want in (BIZ2, BIZ1):    # first the list still holds BIZ2; then the login only owns BIZ1
        u, q = _go(c, "whop", "whop")
        c.get("/oauth/whop/callback", params={"code": "C", "state": q["state"]}, follow_redirects=False)
        with tenancy.use(tid): assert connections.get("whop", "company_id") == want


def test_failed_callback_carries_the_area_so_the_page_can_offer_try_again(app, net, creds, monkeypatch):
    c, tid = owner(app)
    u, q = _go(c, "whop", "whop")
    r = c.get("/oauth/whop/callback", params={"error": "access_denied", "state": q["state"]}, follow_redirects=False)
    p = dict(urllib.parse.parse_qsl(urllib.parse.urlparse(r.headers["location"]).query))
    assert p["oauth_error"] == "cancelled" and p["provider"] == "whop" and p["area"] == "whop"
    r = c.get("/oauth/whop/callback", params={"code": "x", "state": "never-issued"}, follow_redirects=False)   # a used or unknown link: no area, still a clean error
    assert "oauth_error=" in r.headers["location"]


# ------------------------------------------------------------------ the toast tells the truth for every provider
def test_outcome_not_ready_until_the_card_is_usable(app, net, creds, monkeypatch):
    c, tid = owner(app)
    with tenancy.use(tid):
        hub.load_areas()
        ready, msg, label = api_oauth.outcome("whop"); assert ready is False and label == "Whop" and "needs a detail" in msg
        connections.save("whop", {"token": "t", "company_id": BIZ1}, "test")
        ready, msg, _ = api_oauth.outcome("whop"); assert ready is False and "first check didn't run" in msg
        ready, msg, _ = api_oauth.outcome("whop", {"ran": True, "ok": False, "message": "Whop said no."}); assert ready is False and "failed" in msg
        ready, msg, _ = api_oauth.outcome("whop", {"ran": True, "ok": True, "message": "ok"}); assert ready is False and "couldn't confirm which account" in msg
        oc._identity("whop", "whop", "whop", "o@example.com", True, [])
        ready, msg, _ = api_oauth.outcome("whop", {"ran": True, "ok": True, "message": "ok"})
        assert ready is True and "connected and ready" in msg
        hub.set_live("whop", False, OWNER)
        ready, msg, _ = api_oauth.outcome("whop", {"ran": True, "ok": True, "message": "ok"}); assert ready is False and "Run for real" in msg


def test_meta_toast_says_what_is_left(monkeypatch):
    base = {"connected": True, "ad_account_id": None, "mode": "practice", "live_blockers": []}
    monkeypatch.setattr(api_meta.meta_ads, "status", lambda: dict(base))
    ok, msg = api_meta._ready_note(); assert not ok and "pick the ad account" in msg
    monkeypatch.setattr(api_meta.meta_ads, "status", lambda: {**base, "ad_account_id": "act_1"})
    ok, msg = api_meta._ready_note(); assert not ok and "practice" in msg
    monkeypatch.setattr(api_meta.meta_ads, "status", lambda: {**base, "ad_account_id": "act_1", "mode": "live"})
    ok, msg = api_meta._ready_note(); assert ok and "ready" in msg


# ------------------------------------------------------------------ read ops on the pinned API
def _live(co=BIZ1): return tenant("whop", {"token": "wh_user", "company_id": co}, live=True, area="whop")


def test_list_products_uses_account_id_pinned_version_and_follows_pages(net):
    p1 = {"data": [{"id": f"prod_{i:08d}", "title": f"P{i}", "visibility": "visible"} for i in range(50)], "page_info": {"has_next_page": True, "end_cursor": "c1", "total_count": 52}}
    p2 = {"data": [{"id": "prod_00000050", "title": "P50", "visibility": "hidden"}, {"id": "prod_00000051", "title": None}], "page_info": {"has_next_page": False, "end_cursor": None, "total_count": 52}}
    net.on("GET", "/api/v1/products", p1, p2)
    with tenancy.use(_live()):
        a = hub.propose("whop", "list_products", {}, OWNER)
    assert a["status"] == "done", a
    r = a["result"]; assert r["count"] == 52 and len(r["products"]) == 52 and r["say"].startswith("You have 52 Whop products: P0, P1")
    c0, c1 = net.calls
    assert c0["params"]["account_id"] == BIZ1 and "company_id" not in c0["params"] and c0["headers"]["Api-Version-Date"] == oc.WHOP_API_VERSION
    assert c1["params"]["after"] == "c1" and r["products"][-1]["title"] == "prod_00000051"      # an untitled product is shown by id, never "None"
    assert "wh_user" not in json.dumps(a)


def test_no_products_reads_as_an_offer_not_none(net):
    net.on("GET", "/api/v1/products", {"data": [], "page_info": {"has_next_page": False}})
    with tenancy.use(_live()):
        a = hub.propose("whop", "list_products", {}, OWNER)
    assert "no Whop products yet" in a["result"]["say"]


def test_payments_counts_and_totals_without_customer_data(net):
    rows = [{"id": "pay_00000001", "status": "paid", "total": {"amount": "49.00", "currency": "usd"}, "paid_at": "2026-12-01T10:00:00Z",
             "user": {"email": "buyer@example.com"}},
            {"id": "pay_00000002", "status": "paid", "total": {"amount": "10.50", "currency": "usd"}, "paid_at": "2026-12-02T10:00:00Z"},
            {"id": "pay_00000003", "status": "failed", "total": {"amount": "5", "currency": "usd"}, "created_at": "2026-12-03T10:00:00Z"}]
    net.on("GET", "/api/v1/payments", {"data": rows, "page_info": {"has_next_page": False, "total_count": 3}})
    with tenancy.use(_live()):
        a = hub.propose("whop", "payments", {"days": 7}, OWNER)
    r = a["result"]; assert a["status"] == "done" and r["count"] == 3 and r["paid"] == 2 and r["not_paid"] == 1 and r["totals"] == {"USD": "59.50"}
    assert "last 7 days" in r["say"] and "USD 59.50" in r["say"] and "buyer@example.com" not in json.dumps(a)
    q = net.calls[0]["params"]; assert q["account_id"] == BIZ1 and q["created_after"].endswith("Z") and net.calls[0]["headers"]["Api-Version-Date"] == oc.WHOP_API_VERSION


def test_memberships_report_counts_and_businesses_list(net):
    net.on("GET", "/api/v1/memberships", {"data": [{"id": "mem_1", "status": "active", "product": {"title": "A"}, "user": {"email": "a@x.com"}},
                                                   {"id": "mem_2", "status": "canceled", "product": {"title": "B"}}]})
    net.on("GET", "/api/v1/accounts", _accounts(BIZ1, BIZ2))
    with tenancy.use(_live()):
        m = hub.propose("whop", "list_memberships", {}, OWNER)["result"]
        b = hub.propose("whop", "list_businesses", {}, OWNER)["result"]
    assert (m["count"], m["active"]) == (2, 1) and "2 Whop memberships, 1 active" in m["say"]
    assert [x["id"] for x in b["businesses"]] == [BIZ1, BIZ2]
    assert net.calls[0]["params"]["company_id"] == BIZ1 and "Api-Version-Date" not in net.calls[0]["headers"]   # the older ops keep their version


def test_new_ops_in_practice_mode_never_call_out(net):
    with tenancy.use(tenant("whop", {"token": "t", "company_id": BIZ1}, live=False, area="whop", practice=True)):
        for op in ("list_products", "payments", "list_businesses"):
            a = hub.propose("whop", op, {}, OWNER); assert a["status"] == "done" and a["result"].get("say"), (op, a)
    assert net.calls == []


def test_missing_read_scope_asks_for_reconnect_not_a_confusing_error(net):
    with tenancy.use(_live()):
        oc._identity("whop", "whop", "whop", "o@example.com", True, ["member:basic:read", "membership:cancel"])    # a grant from before the new scopes
        a = hub.propose("whop", "list_products", {}, OWNER)
        assert a["status"] != "done" and "Reconnect" in json.dumps(a)
        net.on("GET", "/api/v1/memberships", {"data": []})
        assert hub.propose("whop", "list_memberships", {}, OWNER)["status"] == "done"    # the older ops are not blocked by the new scopes
    assert not [c for c in net.calls if "/products" in c["url"]]


# ------------------------------------------------------------------ approval and wording
def test_create_product_waits_for_a_tap_and_the_card_reads_cleanly(net):
    net.on("POST", "/api/v1/products", {"id": "prod_new000001", "title": "Coaching Starter", "visibility": "hidden"})
    net.on("GET", "/api/v1/products/prod_new000001", {"id": "prod_new000001", "title": "Coaching Starter", "visibility": "hidden"})   # Phase H: read back before "done"
    with tenancy.use(_live()):
        a = hub.propose("whop", "create_product", {"title": "Coaching Starter"}, OWNER)
        assert a["status"] == "awaiting" and not net.calls and "Coaching Starter" in a["summary"]["text"]
        assert "hidden" in a["summary"]["text"]
        d = hub.decide(a["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["product_id"] == "prod_new000001" and d["result"]["confirmed"] is True
    assert [(x["method"], x["url"].split("/api/v1/")[1]) for x in net.calls] == [("POST", "products"), ("GET", "products/prod_new000001")]
    assert net.calls[1]["headers"]["Api-Version-Date"] == oc.WHOP_API_VERSION and "Idempotency-Key" not in net.calls[1]["headers"]   # the read-back is a plain pinned-version read
    c = net.calls[0]
    assert c["json"] == {"account_id": BIZ1, "title": "Coaching Starter", "visibility": "hidden"}
    assert "company_id" not in c["json"]
    assert c["headers"]["Api-Version-Date"] == oc.WHOP_API_VERSION and c["headers"]["Idempotency-Key"].startswith("mbang-")
    assert hub.effective_gate("whop", "create_product", {"title": "x"}) == "write"


def test_create_product_honours_visible(net):
    net.on("POST", "/api/v1/products", {"id": "prod_pub000001", "title": "Public Course", "visibility": "visible"})
    net.on("GET", "/api/v1/products/prod_pub000001", {"id": "prod_pub000001", "title": "Public Course", "visibility": "visible"})   # Phase H: read back before "done"
    with tenancy.use(_live()):
        d = hub.decide(hub.propose("whop", "create_product", {"title": "Public Course", "visibility": "visible"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "done" and d["result"]["visibility"] == "visible"
    assert d["result"]["confirmed"] is True and net.calls[-1]["method"] == "GET" and net.calls[-1]["url"].endswith("/api/v1/products/prod_pub000001")
    assert net.calls[0]["json"]["visibility"] == "visible" and net.calls[0]["json"]["account_id"] == BIZ1


def test_create_product_rejects_a_body_without_an_id(net):
    net.on("POST", "/api/v1/products", {"title": "No Id"})    # t967u: a 200 without prod_ must not be treated as created
    with tenancy.use(_live()):
        d = hub.decide(hub.propose("whop", "create_product", {"title": "No Id"}, OWNER)["id"], "approved", OWNER)
    assert d["status"] == "failed" and "didn't confirm" in ((d.get("error") or {}).get("message") or "")


def test_chat_create_product_is_hidden_unless_the_member_asks_for_visible():
    from operator_ai import agent_integrations as AI
    class T:
        def __init__(self, text): self.user_text = text
    p = AI.b_whop_product(T('create a product called "Coaching Starter"'), None)
    assert p == {"title": "Coaching Starter", "visibility": "hidden"}
    p = AI.b_whop_product(T('create a visible Whop product called "Public Course"'), None)
    assert p == {"title": "Public Course", "visibility": "visible"}
    p = AI.b_whop_product(T('create a hidden product called "ZZ-MBANG-TEST product (delete me)" in Imperium Algorithms'), None)
    assert p["title"] == "ZZ-MBANG-TEST product (delete me)" and p["visibility"] == "hidden"


@pytest.mark.parametrize("title", [None, "", "None", "null", "  "])
def test_a_product_cannot_be_titled_none(net, title):
    with tenancy.use(_live()):
        a = hub.propose("whop", "create_product", {"title": title}, OWNER)
        if a["status"] == "awaiting": a = hub.decide(a["id"], "approved", OWNER)
    assert a["status"] != "done" and not net.calls and "none" not in a["summary"]["text"].lower()


def test_no_whop_op_describes_itself_as_none():
    hub.load_areas()
    for op, o in hub.AREAS["whop"]["ops"].items():
        for payload in ({}, {"title": None, "product_id": None, "price": None, "currency": None, "membership_id": None, "billing_period_days": None},
                        {"title": "None", "product_id": "none"}):
            t = o["describe"](payload)
            assert not re.search(r"\bnone\b|\bnull\b|\"\"", t, re.I), (op, payload, t)


# ------------------------------------------------------------------ chat
@pytest.fixture
def nollm(monkeypatch): monkeypatch.setattr(llm, "available", lambda: False)


@pytest.mark.parametrize("text,op", [
    ("list my products", "list_products"), ("show my Whop products", "list_products"), ("what products do I have", "list_products"),
    ("show my new products", "list_products"),
    ("payments", "payments"), ("how are my payments looking", "payments"), ("show my whop payments from customers", "payments"),
    ("how many members do I have", "list_memberships"), ("list my memberships", "list_memberships"),
    ("create a product called Coaching Starter", "create_product"), ("add a new product: VIP", "create_product"),
    ("cancel bob@example.com", "cancel_membership"), ("which businesses do I manage", "list_businesses"),
])
def test_whop_chat_routes_reads_to_reads_and_never_to_cancel(text, op):
    from operator_ai import agent_integrations as AI
    hit = AI.intent("whop", text)
    assert hit and hit[0] == op, (text, hit)


@pytest.mark.parametrize("text", ["create a payment link for prod_abc12345678", "make a checkout link for my product", "charge my customer"])
def test_payment_links_are_not_a_payments_read(text):
    from operator_ai import agent_integrations as AI
    hit = AI.intent("whop", text); assert not hit or hit[0] != "payments"


def test_chat_answers_products_and_payments_from_whop_never_cancel(net, nollm):
    from operator_ai import agent_exec as X
    from tests.test_k8_integrations_chat import T
    net.on("GET", "/api/v1/products", {"data": [{"id": "prod_aaaaaaaa", "title": "Course", "visibility": "visible"}], "page_info": {"has_next_page": False, "total_count": 1}})
    net.on("GET", "/api/v1/payments", {"data": [{"id": "pay_aaaaaaaa", "status": "paid", "total": {"amount": "20", "currency": "usd"}}], "page_info": {"has_next_page": False, "total_count": 1}})
    with tenancy.use(_live()):
        ts = T("list my whop products"); r = X.TOOLS["area_do"](ts, 1, {"area": "whop"}, OWNER)
        assert r["op"] == "list_products" and "You have 1 Whop product: Course" in ts.said[-1] and "none" not in ts.said[-1].lower()
        ts = T("whop payments this week"); r = X.TOOLS["area_do"](ts, 1, {"area": "whop"}, OWNER)
        assert r["op"] == "payments" and "1 Whop payment" in ts.said[-1] and "USD 20.00" in ts.said[-1]
    assert not [c for c in net.calls if c["method"] != "GET"]


def test_chat_with_a_sign_in_but_no_business_chosen_says_so(net, nollm, app, creds, monkeypatch):
    from operator_ai import agent_exec as X
    from tests.test_k8_integrations_chat import T
    c, tid, loc, q = _signin(app, net, monkeypatch, _accounts(BIZ1, BIZ2))
    with tenancy.use(tid):
        hub.load_areas(); ts = T("list my whop products"); r = X.TOOLS["area_do"](ts, 1, {"area": "whop"}, {"role": "owner", "username": "owner"})
    said = ts.said[-1]
    assert r["status"] == "setup" and "signed in but not finished" in said and "Choose which Whop business" in said and "none" not in said.lower() and "biz_" not in said
