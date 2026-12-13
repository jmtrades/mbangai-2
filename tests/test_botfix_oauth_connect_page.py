"""OAuth plan step 1: every OAuth-capable card on the Connections page is one 'Connect with <Provider>' button over the existing flow.
Missing app credentials: member sees 'Coming soon' (no env names), owner sees 'Setup needed: <env names>'. Key-only cards stay a guided form.
Full round trip with a mocked provider (fake network): card -> start -> provider -> callback -> card connected -> disconnect."""
import urllib.parse
from pathlib import Path
from operator_ai import connections, oauth_connect as oc
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_oauth_connect import creds, BASE  # noqa: F401

def _card(c, cid):
    r = c.get("/api/owner/connections"); assert r.status_code == 200, r.text
    return {x["id"]: x for x in r.json()["connections"]}[cid], r.text

def test_member_round_trip_connect_disconnect(app, net, creds):
    c, tid = owner(app)
    net.on("POST", "api.notion.com/v1/oauth/token", {"access_token": "ntn_tok", "bot_id": "B1", "workspace_id": "W1", "workspace_name": "Boss HQ",
                                                     "owner": {"type": "user", "user": {"id": "U1", "person": {"email": "boss@example.com"}}}})
    net.on("GET", "api.notion.com/v1/users/me", {"object": "user", "id": "B1", "type": "bot", "bot": {}})
    card, _ = _card(c, "notion"); k = card["connect"]
    assert k["kind"] == "oauth" and k["available"] and k["button"] == "Connect with Notion" and not card["ready"]
    r = c.post(f"/api/oauth/{k['provider']}/start", json={"area": k["area"]}); assert r.status_code == 200
    q = dict(urllib.parse.parse_qsl(urllib.parse.urlsplit(r.json()["url"]).query))
    r = c.get("/oauth/notion/callback", params={"code": "CODE1", "state": q["state"]}, follow_redirects=False)
    assert r.status_code == 303 and "connected=notion" in r.headers["location"]
    card, body = _card(c, "notion"); assert card["ready"] and card["connect"]["connected"] and "ntn_tok" not in body
    r = c.post(f"/api/oauth/{k['provider']}/disconnect", json={"area": k["area"]}); assert r.status_code == 200
    card, _ = _card(c, "notion"); assert not card["ready"]

def test_missing_credentials_member_coming_soon_owner_setup_needed(app, net, monkeypatch):
    monkeypatch.setattr(oc, "_secret_file", lambda: {}); monkeypatch.setenv("OPERATOR_PUBLIC_URL", BASE)
    for n in ("OPERATOR_NOTION_CLIENT_ID", "OPERATOR_NOTION_CLIENT_SECRET", "NOTION_CLIENT_ID", "NOTION_CLIENT_SECRET"): monkeypatch.delenv(n, raising=False)
    c, tid = owner(app)
    card, body = _card(c, "notion")
    assert card["connect"]["kind"] == "oauth" and not card["connect"]["available"] and card["connect"]["status_text"] == "Coming soon"
    assert "OPERATOR_NOTION" not in body and "missing_env" not in card["connect"]
    st = {x["id"]: x for x in connections.status(for_member=False)}["notion"]["connect"]
    assert st["status_text"] == "Setup needed: Notion app keys not added on the server yet"   # t984u: plain words in the UI
    assert st["missing_env"] == ["OPERATOR_NOTION_CLIENT_ID", "OPERATOR_NOTION_CLIENT_SECRET"]   # the names stay in the data for the owner tooling

def test_key_only_cards_are_guided_forms_and_ui_hides_keys_for_oauth():
    st = {x["id"]: x for x in connections.status(for_member=False)}
    for cid in ("twilio", "telegram", "activecampaign"):
        if cid in st: assert st[cid]["connect"]["kind"] == "key" and st[cid]["connect"]["guided"], cid
    assert st["meta_ads"]["connect"]["kind"] == "oauth" and st["meta_ads"]["connect"]["button"] == "Connect with Meta"
    assert st["email_send"]["connect"].get("alt_key")   # SMTP / SendGrid stay a guided key form beside Connect with Google
    ui = (Path(__file__).resolve().parents[1] / "web" / "src" / "components" / "connections.tsx").read_text(encoding="utf-8")
    assert "{open && !soon && (!oauth || k.alt_key)" in ui and "k.button" in ui and "conn-soon-" in ui and "/oauth/start" in ui and "/disconnect" in ui
