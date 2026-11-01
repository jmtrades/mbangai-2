"""Office layer (office.py, api_office.py, tools_builder.py): Today/plan/feed/pulse, finished-file exports, usage forecast, playbooks,
per-tool approval rules, pipeline, honest finance, workspace wipe/delete (flagged) and 'build me a tool'. Fresh buyer workspaces, zero network."""
import io, time, zipfile
import pytest
from fastapi.testclient import TestClient
from operator_ai import db, tenancy, exec_hub as hub, office
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_agent import turn, kinds

O = "/api/office"

def test_today_is_honest_on_an_empty_workspace(app):
    c, _ = owner(app)
    j = c.get(O + "/today").json()
    assert j["caught_up"] is True and j["waiting"] == [] and isinstance(j["feed"], list)
    ids = [s["id"] for s in j["suggestions"]]
    assert ids and len(set(ids)) == len(ids)
    p = c.get(O + "/pulse").json()
    assert p["tiles"] and all("£" not in str(t.get("value")) or t.get("value") in ("£0", "£0.00") for t in p["tiles"])
    assert c.post(O + "/plan-day").json()["items"]                       # never an empty plan: one growth action at least
    sid = ids[0]
    assert c.post(f"{O}/suggestions/{sid}/dismiss").status_code == 200
    assert sid not in [s["id"] for s in c.get(O + "/suggestions").json()["suggestions"]]
    assert c.post(O + "/suggestions/not-hex!/dismiss").status_code in (400, 404, 422)
    assert TestClient(app).get(O + "/today").status_code == 401

def test_pipeline_crud_and_exports(app):
    c, _ = owner(app)
    assert c.post(O + "/deals", json={"name": ""}).status_code == 400
    d = c.post(O + "/deals", json={"name": "=HYPERLINK(\"x\")", "value": 2500, "stage": "lead", "email": "a@b.co"}).json()
    r = c.patch(f"{O}/deals/{d['id']}", json={"stage": "proposal"}); assert r.status_code == 200 and r.json()["stage"] == "proposal"
    assert c.patch(f"{O}/deals/{d['id']}", json={"stage": "nonsense"}).status_code == 400
    j = c.get(O + "/deals").json(); assert j["deals"][0]["id"] == d["id"]
    pdf = c.get(O + "/export/pipeline.pdf"); assert pdf.status_code == 200 and pdf.content[:4] == b"%PDF" and "attachment" in pdf.headers["content-disposition"]
    x = c.get(O + "/export/pipeline.xlsx"); assert zipfile.ZipFile(io.BytesIO(x.content)).namelist()
    csv = c.get(O + "/export/pipeline.csv").text; assert "'=HYPERLINK" in csv               # formula injection neutralised
    for n in ("pulse.pdf", "usage.xlsx", "usage.csv", "pulse.csv"): assert c.get(f"{O}/export/{n}").status_code == 200, n
    assert c.get(O + "/export/ads.pdf").status_code == 404                                 # no analysis yet: honest, nothing invented
    assert c.get(O + "/export/evil.exe").status_code in (404, 422)
    assert c.delete(f"{O}/deals/{d['id']}").status_code == 200 and c.get(O + "/deals").json()["deals"] == []

def test_usage_forecast_and_policy(app):
    c, _ = owner(app)
    u = c.get(O + "/usage?days=30").json()
    assert "by_feature" in u and "forecast" in u and u["policy"]
    assert u["charged"] and u["policy"]["topups_expire"] is False and "never expire" in u["policy"]["text"]

def test_playbooks_view_delete_and_secret_refusal(app):
    c, _ = owner(app)
    assert c.post(O + "/playbooks", json={"name": "Keys", "prompt": "use my api key sk_live_abcdefghijklmnop1234"}).status_code == 400
    p = c.post(O + "/playbooks", json={"name": "Weekly ads check", "prompt": "Audit my ads and tell me what to cut"}).json()
    assert [x["id"] for x in c.get(O + "/playbooks").json()["playbooks"]] == [p["id"]]
    assert c.post(f"{O}/playbooks/{p['id']}/run").json()["prompt"].startswith("Audit my ads")
    assert c.delete(f"{O}/playbooks/{p['id']}").status_code == 200 and c.get(O + "/playbooks").json()["playbooks"] == []

def test_approval_rules_block_and_always_ask(app, monkeypatch):
    c, tid = owner(app)
    assert c.put(O + "/rules/stripe_pay", json={"rule": "nope"}).status_code == 400
    assert c.put(O + "/rules/stripe_pay", json={"rule": "block"}).status_code == 200
    rv = {r["id"]: r for r in c.get(O + "/rules").json()["rules"]}; assert rv["stripe_pay"]["rule"] == "block" and not any(r["standing"] for r in rv.values())   # fresh workspace: no standing permission anywhere
    user = {"username": "x", "role": "owner"}
    with tenancy.use(tid):
        with pytest.raises(hub.ExError) as e: hub.propose("stripe_pay", "payments", {}, user)
        assert e.value.kind == "rule"
    assert c.put(O + "/rules/stripe_pay", json={"rule": "always_ask"}).status_code == 200
    monkeypatch.setattr(hub, "mode", lambda aid: "practice")
    with tenancy.use(tid):
        a = hub.propose("stripe_pay", "payments", {}, user)
        assert a["status"] == "awaiting"                                                  # a read that normally runs now waits for the tap
        assert db.q("SELECT 1 FROM audit WHERE action='tool_rule_set'", one=True)

def test_finance_is_honest_without_stripe(app):
    c, _ = owner(app)
    f = c.get(O + "/finance").json()
    assert f["status"] == "not_connected" and not f.get("revenue_30d")

def test_wipe_is_flagged_guarded_and_works(app, monkeypatch):
    c, tid = owner(app)
    c.post(O + "/deals", json={"name": "Keep me?", "value": 10})
    monkeypatch.delenv("OPERATOR_VIKTOR_WIPE", raising=False)
    assert c.post(O + "/workspace-data/wipe", json={"confirm": "WIPE MY WORKSPACE"}).status_code == 403
    monkeypatch.setenv("OPERATOR_VIKTOR_WIPE", "1")
    assert c.post(O + "/workspace-data/wipe", json={"confirm": "wipe it"}).status_code == 400
    r = c.post(O + "/workspace-data/wipe", json={"confirm": "WIPE MY WORKSPACE"}); assert r.status_code == 200, r.text
    assert c.get(O + "/deals").json()["deals"] == []
    assert c.get(O + "/today").status_code == 200                                       # still signed in: users/sessions kept
    with db.use(db.DB):
        with pytest.raises(PermissionError): office._guard_client()                        # the owner workspace can never be wiped

def test_delete_request_without_flag_files_only(app, monkeypatch):
    c, tid = owner(app)
    monkeypatch.delenv("OPERATOR_VIKTOR_WIPE", raising=False)
    assert c.post(O + "/workspace-data/delete-account", json={"confirm": "delete"}).status_code == 400
    r = c.post(O + "/workspace-data/delete-account", json={"confirm": "DELETE MY ACCOUNT"}); assert r.status_code == 200, r.text
    assert r.json()["code"].startswith("WD") and tenancy.get(tid)["status"] == "active"

def test_chat_pulse_plan_export_playbook_and_tool(app):
    c, _ = owner(app)
    tid, m = turn(c, "my business pulse"); assert "card:pulse" in kinds(m) and "card:files" in kinds(m)
    tid, m = turn(c, "plan my day", tid); assert "card:dayplan" in kinds(m)
    tid, m = turn(c, "export my usage as a pdf", tid); assert "card:files" in kinds(m)
    tid, m = turn(c, "save this as a playbook called Usage file", tid); assert "card:playbook" in kinds(m)
    assert c.get(O + "/playbooks").json()["playbooks"][0]["prompt"] == "export my usage as a pdf"
    tid, m = turn(c, "run my usage file playbook", tid); assert "card:files" in kinds(m)
    tid, m = turn(c, "build me an ROI calculator for my coaching offer at £3000", tid)
    site = next(e["site"] for e in m["meta"]["events"] if e.get("kind") == "site")
    pg = c.get(f"/s/{site['slug']}/app"); assert pg.status_code == 200
    csp = pg.headers["content-security-policy"]; assert "sandbox" in csp and "connect-src 'none'" in csp
    assert "3000" in pg.text and "MBang" not in pg.text and "not a prediction" in pg.text.lower()

def test_quiz_tool_collects_entries(app):
    c, _ = owner(app)
    tid, m = turn(c, "make me a lead quiz for my fitness coaching")
    site = next(e["site"] for e in m["meta"]["events"] if e.get("kind") == "site")
    assert "/s/" + site["slug"] + "/submit" in c.get(f"/s/{site['slug']}/app").text
    r = TestClient(app).post(f"/s/{site['slug']}/submit?page=app", data={"name": "Ann", "email": "ann@example.com", "score": "7"}, follow_redirects=False)
    assert r.status_code in (302, 303) and r.headers["location"].endswith("/thanks")
    assert c.get(f"/s/{site['slug']}/thanks").status_code == 200
