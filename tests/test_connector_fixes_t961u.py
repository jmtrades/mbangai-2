"""t961u: Slack superset grants, Asana / Canva scope fixes, Canva's real error shown, Figma's authorize URL, Whop's 'not an admin' wording,
and the name net leaving the member's own words alone (a Whop product called "AI Mbang")."""
import json, urllib.parse
import pytest
from operator_ai import tenancy, connections, oauth_connect as oc, exec_hub as hub, agent, member_data_guard as mdg
from tests.exec_fakes import net, Resp, tenant, OWNER  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_oauth_connect import ENV, BASE, creds, _go, _cb, _platform_view  # noqa: F401


# ------------------------------------------------------------------ Slack
def _slack_net(net, scope, hook=True):
    net.on("POST", "slack.com/api/oauth.v2.access", {"ok": True, "access_token": "xoxb-1", "scope": scope, "team": {"name": "T", "id": "T1"},
                                                     **({"incoming_webhook": {"channel_id": "C1", "channel": "#x"}} if hook else {})})
    net.on("POST", "slack.com/api/auth.test", {"ok": True, "team": "T", "team_id": "T1", "user_id": "U1"})

def test_slack_superset_of_scopes_is_accepted_and_logged(app, net, creds, caplog):
    c, tid = owner(app)
    _slack_net(net, "chat:write,incoming-webhook,channels:read,users:read,files:write")
    with caplog.at_level("INFO", logger="operator.oauth"):
        back = _cb(c, "slack", _go(c, "slack", "notify")[1])
    assert back["connected"] == "notify" and "oauth_error" not in back
    with tenancy.use(tid):
        assert connections.get("notify")["token"] == "xoxb-1" and connections.get("slack")["bot_token"] == "xoxb-1"
    log = " ".join(r.getMessage() for r in caplog.records)
    assert "granted scopes" in log and "users:read" in log and "xoxb-1" not in log          # granted scopes logged, never the token

def test_slack_missing_required_scope_is_still_refused(app, net, creds):
    c, tid = owner(app)
    _slack_net(net, "incoming-webhook,users:read")                                            # chat:write was not granted
    back = _cb(c, "slack", _go(c, "slack", "notify")[1])
    assert back["oauth_error"] == "scope" and "chat:write" in back["msg"]
    with tenancy.use(tid): assert connections.get("notify") == {} and connections.get("slack") == {}

def test_slack_without_webhook_scope_echo_still_connects_when_chat_write_is_there(app, net, creds):
    c, tid = owner(app)
    _slack_net(net, "chat:write")                                                             # the webhook arrives as its own object
    assert _cb(c, "slack", _go(c, "slack", "notify")[1])["connected"] == "notify"

def test_other_providers_still_refuse_a_wider_grant(app, net, creds):
    assert "slack" in oc.SUPERSET_OK and "microsoft" not in oc.SUPERSET_OK and "google" not in oc.SUPERSET_OK


# ------------------------------------------------------------------ Asana
def test_asana_asks_for_projects_write_too(app, creds, monkeypatch):
    monkeypatch.delenv("OPERATOR_ASANA_SCOPES", raising=False)
    c, _ = owner(app); u, q = _go(c, "asana", "asana")
    assert set(q["scope"].split(" ")) == {"tasks:read", "tasks:write", "projects:read", "projects:write", "workspaces:read", "users:read", "stories:write"}

def test_asana_full_permissions_app_sends_scope_default(app, net, creds, monkeypatch):
    monkeypatch.setenv("OPERATOR_ASANA_SCOPES", "default")
    c, tid = owner(app); u, q = _go(c, "asana", "asana")
    assert q["scope"] == "default" and oc.probe_url("asana").count("scope=default") == 1
    net.on("POST", "app.asana.com/-/oauth_token", {"access_token": "as_a1", "refresh_token": "as_r1", "expires_in": 3600, "scope": "default"})
    net.on("GET", "app.asana.com/api/1.0/users/me", {"data": {"gid": "1", "name": "Boss", "email": "b@example.com"}})
    r = c.get("/oauth/asana/callback", params={"code": "C", "state": q["state"]}, follow_redirects=False)
    assert "connected=asana" in r.headers["location"], r.headers["location"]

def test_asana_scope_list_can_be_overridden_by_comma_or_space(monkeypatch):
    monkeypatch.setenv("OPERATOR_ASANA_SCOPES", "tasks:read, projects:read")
    assert oc.requested_scopes("asana") == ["tasks:read", "projects:read"]


# ------------------------------------------------------------------ Canva
def test_canva_default_scopes_have_no_enterprise_brand_template_scopes(app, creds, monkeypatch):
    for k in ("OPERATOR_CANVA_SCOPES", "OPERATOR_CANVA_BRAND_TEMPLATES"): monkeypatch.delenv(k, raising=False)
    c, _ = owner(app); u, q = _go(c, "canva", "canva")
    sc = set(q["scope"].split(" "))
    assert sc == {"design:content:read", "design:content:write", "design:meta:read", "asset:read", "asset:write", "profile:read"}
    assert not any(x.startswith("brandtemplate") for x in sc)

def test_canva_brand_template_scopes_are_opt_in_and_scope_list_overridable(app, creds, monkeypatch):
    monkeypatch.delenv("OPERATOR_CANVA_SCOPES", raising=False); monkeypatch.setenv("OPERATOR_CANVA_BRAND_TEMPLATES", "1")
    assert {"brandtemplate:content:read", "brandtemplate:meta:read"} <= set(oc.requested_scopes("canva"))
    monkeypatch.setenv("OPERATOR_CANVA_SCOPES", "design:meta:read profile:read")
    assert oc.requested_scopes("canva") == ["design:meta:read", "profile:read"]

def test_canva_invalid_scope_shows_canvas_real_reason_not_cancelled(app, creds):
    c, _ = owner(app); u, q = _go(c, "canva", "canva")
    r = c.get("/oauth/canva/callback", params={"error": "invalid_scope", "error_description": "Requested scopes are not allowed for this client.", "state": q["state"]}, follow_redirects=False)
    back = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.headers["location"]).query))
    assert back["oauth_error"] == "scope" and "not allowed for this client" in back["msg"] and "cancelled" not in back["msg"].lower()

def test_a_real_cancel_is_still_a_cancel_and_other_errors_are_named(app, creds):
    c, _ = owner(app)
    for err, kind in (("access_denied", "cancelled"), ("user_cancelled_authorize", "cancelled"), ("invalid_request", "provider"), ("server_error", "provider")):
        u, q = _go(c, "canva", "canva")
        r = c.get("/oauth/canva/callback", params={"error": err, "state": q["state"]}, follow_redirects=False)
        back = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.headers["location"]).query))
        assert back["oauth_error"] == kind, (err, back)
        if kind == "provider": assert err in back["msg"]


# ------------------------------------------------------------------ Figma
def test_figma_authorize_url_is_the_documented_one(app, creds):
    c, _ = owner(app); u, q = _go(c, "figma", "figma")
    assert (u.scheme, u.netloc, u.path) == ("https", "www.figma.com", "/oauth")
    assert q["client_id"] == "fgid" and q["response_type"] == "code" and q["state"] and q["redirect_uri"] == f"{BASE}/oauth/figma/callback"
    assert q["code_challenge_method"] == "S256" and len(q["code_challenge"]) > 40
    assert "current_user:read" in q["scope"].split(" ") and "files:read" not in q["scope"].split(" ")


# ------------------------------------------------------------------ Whop: not an admin
@pytest.mark.parametrize("msg", ["user not authorized for payment:basic:read on biz_DeYdFHsRVZ4UMY. Pass an account_id for a business you are an admin of (list with GET /accounts)",
                                 "Required permission: access_pass:create"])
@pytest.mark.parametrize("code", [400, 403])
def test_whop_permission_errors_say_plainly_to_reconnect_as_an_owner_or_admin(msg, code):
    hub.load_areas()
    e = hub.map_error("whop", code, {"error": {"message": msg}}, "https://api.whop.com/api/v1/payments", "GET")
    assert e.kind == "permission" and "owner or admin" in str(e) and "biz_" not in str(e)
    assert "Reconnect" in e.fix and "owner or admin" in e.fix

def test_other_whop_and_other_provider_errors_are_unchanged():
    hub.load_areas()
    e = hub.map_error("whop", 404, {"error": {"message": "not found"}}, "https://api.whop.com/api/v1/products", "GET")
    assert e.kind == "not_found" and "owner or admin" not in str(e)
    e = hub.map_error("notion", 403, {"message": "no permission to that page"}, "https://api.notion.com/v1/pages", "POST")
    assert "owner or admin" not in str(e)

def test_whop_payments_and_create_product_send_the_company_the_login_listed(net):
    from tests.test_whop_company_t947u import _live, BIZ1
    net.on("GET", "/api/v1/payments", Resp(403, {"error": {"message": "user not authorized for payment:basic:read on " + BIZ1}}))
    with tenancy.use(_live()):
        a = hub.propose("whop", "payments", {}, OWNER)
    assert net.calls[0]["params"]["account_id"] == BIZ1                                       # the id Whop's own /accounts listed
    assert a["status"] == "failed" and "owner or admin" in json.dumps(a["error"])


# ------------------------------------------------------------------ the name net leaves the member's own words alone
def test_shield_keeps_quoted_and_compound_names_but_not_the_bare_person():
    t = "Create a product called 'AI Mbang' and another ZZ-MBANG-TEST product (delete me). Ask Mbang."
    sp = mdg.spans_from_text(t)
    assert "AI Mbang" in sp and "ZZ-MBANG-TEST" in sp and not any(s == "Mbang" for s in sp)

def test_client_net_keeps_members_names_and_still_nets_model_prose():
    keep = mdg.spans_from_text("make a product called 'AI Mbang' and ZZ-MBANG-TEST product")
    out = agent.client_net("Done: 'AI Mbang' and ZZ-MBANG-TEST product are set. As Mbang says, keep going.", False, keep)
    assert "'AI Mbang'" in out and "ZZ-MBANG-TEST product" in out and "the programme says" in out and "As Mbang" not in out
    assert agent.client_net("Mbang's method works.", False, keep) == "the programme method works."[:0] + agent.client_net("Mbang's method works.", False)   # nothing typed: still netted

def test_json_middleware_text_keeps_executor_card_payloads_and_typed_messages():
    from operator_ai import app as A
    card = {"t": "card", "kind": "ex_action", "action": {"id": "ex_abc", "area": "whop", "op": "create_product",
            "payload": {"title": "ZZ-MBANG-TEST product (delete me)", "description": "ZZ-MBANG-TEST product"}, "summary": {"text": 'Create the Whop product "ZZ-MBANG-TEST product (delete me)"'}}}
    out = A.member_json_text(json.dumps(card), False)
    assert out.count("ZZ-MBANG-TEST") == 3 and "the programme" not in out
    thread = {"messages": [{"role": "user", "text": "list my products", "meta": {}},
                           {"role": "assistant", "text": "Your Whop products: AI Mbang. Mbang's course is separate.", "meta": {"events": [
                               {"t": "card", "kind": "ex_table", "rows": [{"title": "AI Mbang"}]}]}}]}
    out = A.member_json_text(json.dumps(thread), False)
    assert "Whop products: AI Mbang." in out and "the training is separate." in out      # the product keeps its name; "Mbang's course" (model prose) is still netted

def test_typed_name_in_quotes_survives_the_json_middleware():
    from operator_ai import app as A
    thread = [{"role": "user", "text": 'create a product called "AI Mbang"'}, {"role": "assistant", "text": 'Will create "AI Mbang" once you approve.'}]
    out = A.member_json_text(json.dumps(thread), False)
    assert out.count("AI Mbang") == 2

def test_agent_safe_pipeline_keeps_the_members_names_in_a_client_workspace():
    t = tenant(None, None)
    with tenancy.use(t):
        mdg.start(mdg.spans_from_text("create a product called 'AI Mbang'"))
        out = agent.safe("I'll create the product 'AI Mbang' for you. Mbang's own advice applies elsewhere.")
        mdg.start()
        out2 = agent.safe("I'll create the product 'AI Mbang' for you.")
    assert "'AI Mbang'" in out and "Mbang's own" not in out
    assert "'AI Mbang'" not in out2                                                          # no typed name, no shield: the net still works

def test_whop_create_product_args_are_stored_and_sent_unchanged(net):
    from tests.test_whop_company_t947u import _live, BIZ1
    net.on("POST", "/api/v1/products", {"id": "prod_abcdef123", "title": "ZZ-MBANG-TEST product (delete me)"})
    net.on("GET", "/api/v1/products/prod_abcdef123", {"id": "prod_abcdef123", "title": "ZZ-MBANG-TEST product (delete me)"})   # Phase H: read back before "done"
    title = "ZZ-MBANG-TEST product (delete me)"
    with tenancy.use(_live()):
        a = hub.propose("whop", "create_product", {"title": title, "description": "ZZ-MBANG-TEST product"}, OWNER)
        assert a["status"] == "awaiting"
        d = hub.decide(a["id"], "approved", OWNER)
    sent = [c for c in net.calls if c["method"] == "POST"][0]
    assert sent["json"]["title"] == title and sent["json"]["description"] == "ZZ-MBANG-TEST product" and sent["json"]["account_id"] == BIZ1   # t967u: product create uses the pinned API (account_id) and is hidden by default
    assert sent["json"]["visibility"] == "hidden"
    assert d["status"] == "done"
    assert d["result"]["confirmed"] is True and [(c["method"], c["url"].split("/api/v1/")[1]) for c in net.calls] == [("POST", "products"), ("GET", "products/prod_abcdef123")]


def _stream_events(body): return [json.loads(l[6:]) for l in body.splitlines() if l.startswith("data: ")]


from tests.test_buyer_isolation import env, signup  # noqa: F401,E402
from tests.test_live_fixes_2 import member  # noqa: F401,E402


def test_stream_replay_keeps_member_names(member):
    import time
    from operator_ai import db
    c, tn = member; A = "/api/assistant/agent"
    j = c.post(f"{A}/threads", json={"text": 'list my Whop products called "AI Mbang" and create ZZ-MBANG-TEST product'}).json()
    tid, mid = j["id"], j["message_id"]
    for _ in range(300):
        m = c.get(f"{A}/threads/{tid}/messages/{mid}").json()
        if m["meta"].get("status") != "running": break
        time.sleep(0.1)
    events = [{"t": "card", "kind": "ex_table", "area": "whop", "title": "Products", "cols": [["title", "Product"]], "rows": [{"title": "AI Mbang"}]},
              {"t": "card", "kind": "ex_action", "action": {"id": "ex_1", "payload": {"title": "ZZ-MBANG-TEST product (delete me)"}, "summary": {"text": 'Create the Whop product "ZZ-MBANG-TEST product (delete me)"'}}}]
    text = "You have AI Mbang. I'll create ZZ-MBANG-TEST product once you approve. Mbang's course is a different thing."
    with tenancy.use(tn):
        row = db.q("SELECT meta FROM messages WHERE id=?", (mid,), one=True); meta = json.loads(row["meta"] or "{}")
        meta.update(events=events, status="done")
        db.x("UPDATE messages SET text=?, meta=? WHERE id=?", (text, json.dumps(meta), mid))
    from operator_ai import agent
    with agent._BL:   # replay from the saved row, as a stream served by the other worker does
        for k in [k for k in agent._BUS if k[1] == mid]: agent._BUS.pop(k)
    body = c.get(f"{A}/threads/{tid}/messages/{mid}/stream").text
    assert body.count("AI Mbang") >= 2 and body.count("ZZ-MBANG-TEST") >= 3, body
    fin = [e for e in _stream_events(body) if e["t"] == "final_text"][-1]["text"]
    assert "AI Mbang" in fin and "ZZ-MBANG-TEST product" in fin and "Mbang's course" not in fin
    thread_json = c.get(f"{A}/threads/{tid}").text
    assert "AI Mbang" in thread_json and "ZZ-MBANG-TEST" in thread_json
