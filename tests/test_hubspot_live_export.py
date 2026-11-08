"""Read-only HubSpot export against a fake HubSpot at the network boundary, then through the real migration dry run.
CONTROLLED: no network and no HubSpot account. Fictional records only. It proves the export code, not a live account or an import."""
import json
import httpx, pytest
from operator_ai import connections, migration as M, settings, tenancy
from operator_ai.adapters import capabilities, hubspot_live as HL
from operator_ai.live import net
from tests.exec_fakes import tenant

PORTAL = "99123"


def _contact(i, optout="false", **p):
    return {"id": str(i), "properties": {"email": f"c{i}@shop.example", "firstname": f"C{i}", "lastname": "Demo", "lifecyclestage": "lead", "hs_email_optout": optout, **p}}


class FakeHubSpot:
    def __init__(self):
        self.requests, self.fail = [], {}
        self.contacts = [_contact(1), _contact(2, optout="true"), _contact(3, optout=None, budget_band="high")]
        self.deals = [{"id": "50", "properties": {"dealname": "Demo deal", "amount": "3000.5", "deal_currency_code": "GBP", "dealstage": "closedwon", "pipeline": "default"},
                       "associations": {"contacts": {"results": [{"id": "1", "type": "deal_to_contact"}]}}},
                      {"id": "51", "properties": {"dealname": "No contact", "amount": None, "dealstage": "closedwon"}}]
    def _page(self, rows, req):
        after, limit = int(req.url.params.get("after") or 0), int(req.url.params["limit"])
        out = {"results": rows[after:after + limit]}
        if after + limit < len(rows): out["paging"] = {"next": {"after": str(after + limit)}}
        return httpx.Response(200, json=out)
    def __call__(self, req):
        self.requests.append(req)
        assert req.url.host == "api.hubapi.com" and req.headers["authorization"] == "Bearer pat-DEMO"
        path = req.url.path
        if path in self.fail: return httpx.Response(self.fail[path], text="secret detail pat-DEMO c1@shop.example")
        if path == "/account-info/v3/details": return httpx.Response(200, json={"portalId": int(PORTAL)})
        if path == "/crm/v3/properties/contacts":
            return httpx.Response(200, json={"results": [{"name": "budget_band", "type": "string", "hubspotDefined": False}, {"name": "firstname", "type": "string", "hubspotDefined": True}]})
        if path == "/crm/v3/pipelines/deals":
            return httpx.Response(200, json={"results": [{"label": "Sales", "stages": [{"id": "closedwon", "label": "Closed won"}, {"id": "qualifiedtobuy", "label": "Qualified"}]},
                                                         {"label": "Other", "stages": [{"id": "closedwon", "label": "Closed won"}]}]})
        if path == "/crm/v3/objects/contacts": return self._page(self.contacts, req)
        if path == "/crm/v3/objects/deals": return self._page(self.deals, req)
        if path == "/marketing/v3/forms":
            return httpx.Response(200, json={"results": [{"id": "f1", "name": "Sign up", "fieldGroups": [{"fields": [{"name": "email", "fieldType": "email", "required": True}, {"name": "cv", "fieldType": "file"}]}]}]})
        return httpx.Response(404, json={})


@pytest.fixture
def hs():
    f = FakeHubSpot(); net.set_transport(httpx.MockTransport(f))
    t = tenant(practice=False)
    with tenancy.use(t):
        connections.save("hubspot", {"token": "pat-DEMO"}, "test")
        settings.put("live_hubspot_enabled", True, "test")
        yield f, t
    net.set_transport(None)


def _plan(t, portal=PORTAL):
    return M.new_plan(t, "hubspot", portal, "loc_DEMO", licence_ref="builder://licence/DEMO", stage_map={"closedwon": "stg_won", "lead": "stg_new", "customer": "stg_won"},
                      calendar={"source_tz": "Europe/London", "dest_tz": "Europe/London"}, currency={"dest": "GBP"}, label="fake HubSpot export test")


def test_it_only_ever_sends_get(hs):
    f, t = hs
    HL.export(t, PORTAL)
    assert f.requests and {r.method for r in f.requests} == {"GET"}


def test_the_switch_and_the_token_are_both_required_before_any_call():
    f = FakeHubSpot(); net.set_transport(httpx.MockTransport(f))
    t = tenant(practice=False)
    try:
        with tenancy.use(t):
            with pytest.raises(HL.NotLive, match="live_hubspot_enabled"): HL.export(t, PORTAL)
            settings.put("live_hubspot_enabled", True, "test")
            with pytest.raises(HL.NotLive, match="token"): HL.export(t, PORTAL)
        assert f.requests == []
    finally: net.set_transport(None)


def test_the_live_switch_cannot_be_set_over_http():
    assert "live_hubspot_enabled" in settings.BOX_ONLY and settings.DEFAULTS["live_hubspot_enabled"] is False


def test_another_account_is_refused_before_any_record_is_read(hs):
    f, t = hs
    with pytest.raises(HL.ExportError, match="isn't the one"): HL.export(t, "11111")
    assert [r.url.path for r in f.requests] == ["/account-info/v3/details"]


def test_opt_out_is_kept_and_not_opted_out_is_never_consent(hs):
    f, t = hs
    snap = HL.export(t, PORTAL)
    c = {i["id"]: i for i in snap["items"] if i["kind"] == "contact"}
    assert c["1"]["opt_out"] is False and "consent" not in c["1"]
    assert c["2"]["opt_out"] is True and c["2"]["consent"] == {"marketing": "withdrawn"}
    assert c["3"]["opt_out"] is None and c["3"]["opt_out_unknown"] is True and "consent" not in c["3"] and c["3"]["budget_band"] == "high"
    rep = M.dry_run(_plan(t), snap)
    assert rep["ok"], rep["blocked"]
    pay = {i["id"]: i.get("payload") for i in rep["items"] if i["kind"] == "contact"}
    assert pay["2"]["dnd"] is True and pay["2"]["marketing_consent"] == "withdrawn"
    assert pay["1"]["marketing_consent"] == "none" and pay["3"]["marketing_consent"] == "none"     # never opted in by the import
    assert rep["suppressed_contacts"] == ["2"]


def test_the_snapshot_goes_through_the_real_dry_run_and_accounts_for_everything(hs):
    f, t = hs
    snap = HL.export(t, PORTAL)
    assert snap["label"] == "LIVE_READ_ONLY" and snap["controlled"] is False and snap["source_account_id"] == PORTAL and snap["truncated"] == []
    rep = M.dry_run(_plan(t), snap)
    assert rep["ok"] and rep["no_silent_loss"] is True and rep["counts"]["total"] == len(snap["items"]) and rep["rights"]["destination_writes_in_dry_run"] == 0
    assert rep["fixture"]["label"] == "LIVE_READ_ONLY"
    assert any(i["id"] == "51" and i["disposition"] == "skipped" for i in rep["items"])                 # the deal with no contact is reported, not dropped
    assert [x for x in rep["unsupported_form_fields"] if "cv" in json.dumps(x)]                          # a file field is reported, not silently lost
    assert "pat-DEMO" not in json.dumps(snap)


def test_kinds_it_did_not_read_are_named_and_reach_the_dry_run(hs):
    f, t = hs
    snap = HL.export(t, PORTAL)
    assert {"workflow", "page", "contact_subscriptions"} <= {x["kind"] for x in snap["not_exported"]}
    rep = M.dry_run(_plan(t), snap)
    assert {"workflow", "page"} <= {x["kind"] for x in rep["not_exported"]} and any("workflow" in w for w in rep["warnings"])


def test_paging_reads_every_row_and_a_cut_export_is_refused_by_the_dry_run(hs):
    f, t = hs
    f.contacts = [_contact(i) for i in range(1, 251)]
    snap = HL.export(t, PORTAL)
    assert sum(i["kind"] == "contact" for i in snap["items"]) == 250 and snap["truncated"] == []
    cut = HL.export(t, PORTAL, max_rows=100)
    assert sum(i["kind"] == "contact" for i in cut["items"]) == 100 and cut["truncated"] == ["contact"]
    rep = M.dry_run(_plan(t), cut)
    assert rep["ok"] is False and any("cut short" in b for b in rep["blocked"])


@pytest.mark.parametrize("path", ["/crm/v3/objects/contacts", "/crm/v3/objects/deals", "/marketing/v3/forms"])
@pytest.mark.parametrize("status", [401, 403])
def test_a_missing_scope_stops_the_export_and_repeats_no_response_body(hs, path, status):
    f, t = hs; f.fail[path] = status
    with pytest.raises(HL.ExportError) as e: HL.export(t, PORTAL)
    assert str(status) in str(e.value) and "pat-DEMO" not in str(e.value) and "c1@shop" not in str(e.value)


def test_the_demo_mock_stays_labelled_as_a_mock():
    caps = capabilities("hubspot")
    assert caps["mock"] is True and caps["live_export"] is False and HL.CAPABILITIES["live_import"] is False and HL.CAPABILITIES["migration_proof"] is False


def test_the_dry_run_route_can_use_the_export_and_refuses_when_it_is_off(hs):
    from operator_ai import ops_features as F
    f, t = hs; owner = {"username": "boss", "role": "owner"}
    rec = F.mig_create(owner, {"source_platform": "hubspot", "source_account_id": PORTAL, "dest_location_id": "loc_DEMO", "licence_ref": "builder://licence/DEMO",
                               "stage_map": {"closedwon": "stg_won", "lead": "stg_new", "customer": "stg_won"}, "calendar": {"source_tz": "Europe/London", "dest_tz": "Europe/London"}, "currency": {"dest": "GBP"}})
    rep = F.mig_dry_run(owner, rec["id"], {"source": "hubspot_live"})
    assert rep["ok"], rep["blocked"]
    assert all(r.method == "GET" for r in f.requests)
    settings.put("live_hubspot_enabled", False, "test")
    with pytest.raises(HL.NotLive): F.mig_dry_run(owner, rec["id"], {"source": "hubspot_live"})
