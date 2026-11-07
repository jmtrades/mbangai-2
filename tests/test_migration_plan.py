"""Package 61: faithful cross-platform funnel/CRM migration as DATA (plan / dry run / approved action list).

CONTROLLED tests on a DEMO fixture (fictional HubSpot-shaped inventory from the mock adapter). They prove the plan logic
fails closed and accounts for every item; they are NOT proof against a live HubSpot or GoHighLevel account. No network."""
import copy, time
import pytest

from operator_ai import migration as M
from operator_ai.adapters import capabilities, mock

T0 = 1_800_000_000.0   # fixed "now" so expiry tests are deterministic


def _setup(now=T0, **plan_kw):
    plan = M.demo_plan(now=now, **plan_kw)
    snap = M.demo_snapshot(now=now)
    return plan, snap


def _approve(plan, snap, now=T0, **over):
    rep = M.dry_run(plan, snap, now=now)
    assert rep["ok"], rep["blocked"]
    kw = dict(approved_by="ramsey", role="owner", builder_clearance=True, authority="junior:ops-lead", backup_verified=True, rollback_acknowledged=True, now=now)
    kw.update(over)
    return M.approval_record(plan, rep, **kw)


# ------------------------------------------------------------------------------------------------ fixture + adapters
def test_demo_fixture_and_adapters_are_labelled_controlled_not_live_proof():
    _, snap = _setup()
    assert snap["label"] == "DEMO" and snap["controlled"] is True and "not live HubSpot proof" in snap["evidence"]
    assert all(("example.com" in (i.get("email") or "example.com")) for i in snap["items"] if i["kind"] == "contact")
    caps = capabilities("hubspot")
    assert caps["mock"] is True and caps["live"] is False and caps["migration_proof"] is False and caps["mode"] == "DEMO"
    assert capabilities("crm")["mock"] is True
    assert mock("hubspot").capabilities is caps or mock("hubspot").capabilities == caps
    rep = M.dry_run(*_setup())
    assert rep["fixture"] == {"label": "DEMO", "controlled": True, "evidence": snap["evidence"]}


def test_export_inventory_is_read_only_and_demo_shaped():
    hs = mock("hubspot")
    c = hs.upsert_contact("zed@example.com", firstname="Zed", lastname="Q")
    before = hs.get_contact(c["id"])
    inv = hs.export_inventory()
    assert inv["label"] == "DEMO" and inv["controlled"] and any(i["id"] == c["id"] and i["kind"] == "contact" for i in inv["items"])
    assert dict(hs.get_contact(c["id"])) == dict(before)      # reading the inventory changed nothing


# ------------------------------------------------------------------------------------------------ dry run accounting
def test_dry_run_accounts_for_every_item_with_counts_hash_versions_rights_dependencies():
    plan, snap = _setup()
    rep = M.dry_run(plan, snap, now=T0)
    assert rep["ok"] and rep["status"] == "ok" and rep["no_silent_loss"] is True
    c = rep["counts"]
    assert c["total"] == len(snap["items"]) == c["mapped"] + c["unsupported"] + c["skipped"] == len(rep["items"])
    assert c["by_kind"]["contact"] >= 3 and c["by_kind"]["workflow"] == 1
    assert rep["source_hash"] == M.snapshot_hash(snap) and len(rep["source_hash"]) == 64
    assert rep["target_versions"]["dest_api_version"] == M.GHL_API_VERSION and rep["target_versions"]["plan"] == M.VERSION
    assert rep["target_versions"]["dest_location_id"] == "loc_DEMO_ghl" and rep["target_versions"]["mapping_version"] == M.mapping_version(plan)
    assert rep["rights"] == {**rep["rights"], "source_access": "read_only", "source_edits": 0, "destination_writes_in_dry_run": 0,
                             "outgoing_actions_in_dry_run": 0, "requires": ["builder_credentials"], "licence_ref": "builder://licence/DEMO-readonly-export"}
    deps = {(d["kind"], d["id"], d["depends_on"]["kind"], d["depends_on"]["id"]) for d in rep["dependencies"]}
    assert ("page", "hs_DEMO_p1", "media", "hs_DEMO_m1") in deps and ("event", "hs_DEMO_ev1", "calendar", "hs_DEMO_cal1") in deps
    assert ("workflow", "hs_DEMO_wf1", "message_template", "hs_DEMO_tpl1") in deps
    assert rep["diff"]["create"] == c["mapped"] and rep["diff"]["update"] == 0          # empty destination: everything is a create
    # every mapped item carries a payload; unsupported/skipped ones carry a reason
    for it in rep["items"]:
        assert it["disposition"] in ("mapped", "unsupported", "skipped")
        assert (it["disposition"] == "mapped") == ("payload" in it) or it["disposition"] != "mapped"
        if it["disposition"] != "mapped": assert it["reason"]


def test_source_snapshot_is_never_edited_by_dry_run_or_apply():
    plan, snap = _setup()
    frozen = copy.deepcopy(snap); h = M.snapshot_hash(snap)
    rep = M.dry_run(plan, snap, now=T0)
    out = M.apply(plan, snap, _approve(plan, snap), now=T0)
    assert out["ok"] and snap == frozen and M.snapshot_hash(snap) == h and rep["rights"]["source_edits"] == 0


def test_imported_workflows_messages_pixels_publication_disabled_by_default():
    plan, snap = _setup()
    rep = M.dry_run(plan, snap, now=T0)
    classes = {(d["kind"], d["class"]) for d in rep["disabled_by_default"]}
    assert {("workflow", "workflows"), ("message_template", "messages"), ("pixel", "pixels"), ("page", "publication"), ("domain", "publication"), ("redirect", "publication")} <= classes
    assert all(d["enabled"] is False for d in rep["disabled_by_default"])
    by = {(i["kind"], i["id"]): i for i in rep["items"]}
    assert by[("workflow", "hs_DEMO_wf1")]["payload"]["enabled"] is False
    assert all(t["enabled"] is False for t in by[("workflow", "hs_DEMO_wf1")]["payload"]["triggers"])
    assert by[("pixel", "hs_DEMO_px1")]["payload"]["enabled"] is False and by[("page", "hs_DEMO_p1")]["payload"]["published"] is False
    # enabling any class needs an independent review record; without one the plan is invalid
    bad = copy.deepcopy(plan); bad["imported_defaults"]["workflows_enabled"] = True
    assert any("review record for 'workflows'" in e for e in M.validate_plan(bad))
    ok = copy.deepcopy(bad); ok["reviews"]["workflows"] = {"reviewed_by": "independent-reviewer", "at": "2026-11-07T00:00:00Z"}
    assert not [e for e in M.validate_plan(ok) if "workflows" in e]


# ------------------------------------------------------------------------------------------------ fail-closed checks
def test_tenant_and_location_mismatch_refused():
    plan, snap = _setup()
    other = dict(snap, tenant_id="t_other")
    rep = M.dry_run(plan, other, now=T0)
    assert rep["ok"] is False and rep["status"] == "refused" and any("tenant mismatch" in b for b in rep["blocked"])
    assert rep["items"] == [] and rep["counts"]["total"] == len(snap["items"])          # nothing mapped, nothing hidden
    rep2 = M.dry_run(plan, snap, target_snapshot={"location_id": "loc_SOMEONE_ELSE", "items": []}, now=T0)
    assert rep2["ok"] is False and any("destination location mismatch" in b for b in rep2["blocked"])
    acct = dict(snap, source_account_id="hs_OTHER")
    assert any("source account mismatch" in b for b in M.dry_run(plan, acct, now=T0)["blocked"])
    # a valid approval for the right plan still cannot apply to a mismatched snapshot
    apr = _approve(plan, snap)
    out = M.apply(plan, other, apr, now=T0)
    assert out["ok"] is False and out["actions"] == []


def test_secret_like_values_rejected_references_accepted():
    plan, snap = _setup()
    assert M.validate_plan(plan) == []
    bad = copy.deepcopy(plan); bad["secret_refs"]["ghl_private_token"] = "pit-0a1b2c3d-4e5f-6789-abcd-ef0123456789"
    errs = M.validate_plan(bad)
    assert errs and any("ghl_private_token" in e for e in errs)
    bad2 = copy.deepcopy(plan); bad2["tracking"]["note"] = "use sk_live_51HabcdefGHIJKLMNOPqrstuv"
    assert any("looks like a key/token" in e for e in M.validate_plan(bad2))
    bad3 = copy.deepcopy(plan); bad3["binding"]["api_key"] = "plain-value-not-a-ref"
    assert any("vault:// reference" in e for e in M.validate_plan(bad3))
    assert M.dry_run(bad, snap, now=T0)["ok"] is False
    assert M.looks_like_secret("vault://t_demo/ghl/private_token") is False
    assert M.looks_like_secret("eyJhbGciOiJIUzI1NiJ9.eyJzdWIiOiIxMjM0NTY3ODkwIn0.sig") is True


def test_duplicate_ids_fail_closed():
    plan, snap = _setup()
    dup = dict(snap, items=snap["items"] + [dict(snap["items"][0])])
    rep = M.dry_run(plan, dup, now=T0)
    assert rep["ok"] is False and any("duplicate source ids" in b for b in rep["blocked"])


def test_missing_media_is_reported_and_dependent_page_skipped_with_reason():
    plan, snap = _setup()
    s = copy.deepcopy(snap)
    for it in s["items"]:
        if it["kind"] == "media": it["available"] = False
    rep = M.dry_run(plan, s, now=T0)
    assert rep["ok"] and rep["no_silent_loss"]
    by = {(i["kind"], i["id"]): i for i in rep["items"]}
    assert by[("media", "hs_DEMO_m1")]["disposition"] == "unsupported" and "missing at source" in by[("media", "hs_DEMO_m1")]["reason"]
    assert by[("page", "hs_DEMO_p1")]["disposition"] == "skipped" and "hs_DEMO_m1" in by[("page", "hs_DEMO_p1")]["reason"]
    assert rep["counts"]["unsupported"] >= 1 and rep["counts"]["skipped"] >= 1


def test_unsupported_form_field_blocks_form_unless_partial_allowed_and_is_listed():
    plan, snap = _setup()
    s = copy.deepcopy(snap)
    form = next(i for i in s["items"] if i["kind"] == "form")
    form["fields"].append({"name": "contract", "type": "file_upload"})
    rep = M.dry_run(plan, s, now=T0)
    by = {(i["kind"], i["id"]): i for i in rep["items"]}
    assert by[("form", "hs_DEMO_form1")]["disposition"] == "unsupported" and "contract:file_upload" in by[("form", "hs_DEMO_form1")]["reason"]
    assert rep["unsupported_form_fields"] == [{"form": "hs_DEMO_form1", "field": "contract", "type": "file_upload", "reason": "form field type 'file_upload' has no destination equivalent"}]
    assert by[("page", "hs_DEMO_p1")]["disposition"] == "skipped"            # the page embeds that form
    assert by[("workflow", "hs_DEMO_wf1")]["disposition"] == "mapped"          # the workflow does not depend on the form being imported
    partial = copy.deepcopy(plan); partial["form_rules"]["allow_partial_forms"] = True
    rep2 = M.dry_run(partial, s, now=T0)
    f2 = next(i for i in rep2["items"] if i["kind"] == "form")
    assert f2["disposition"] == "mapped" and f2["payload"]["dropped_fields"] == ["contract"] and rep2["unsupported_form_fields"]


# ------------------------------------------------------------------------------------------------ semantics
def test_withdrawn_consent_suppressed_and_opt_out_cannot_be_reset_by_import():
    plan, snap = _setup()
    rep = M.dry_run(plan, snap, now=T0)
    by = {(i["kind"], i["id"]): i for i in rep["items"]}
    maya = by[("contact", "hs_DEMO_c3")]["payload"]
    assert maya["dnd"] is True and maya["marketing_consent"] == "withdrawn" and "hs_DEMO_c3" in rep["suppressed_contacts"]
    # destination already opted out, source says subscribed: the union keeps the opt-out
    target = {"location_id": "loc_DEMO_ghl", "items": [{"kind": "contact", "id": "hs_DEMO_c1", "dnd": True, "externalId": "hubspot:hs_DEMO_c1"}]}
    rep2 = M.dry_run(plan, snap, target_snapshot=target, now=T0)
    ava = next(i for i in rep2["items"] if i["kind"] == "contact" and i["id"] == "hs_DEMO_c1")["payload"]
    assert ava["dnd"] is True and "destination already opted out" in ava["dnd_reason"]
    # a plan that tries to write the opt-out field is invalid
    bad = copy.deepcopy(plan); bad["field_map"]["subscribed"] = "dnd"
    assert any("never written by an import" in e for e in M.validate_plan(bad))
    # the form without an explicit consent box never lands people as opted-in
    assert by[("form", "hs_DEMO_form1")]["payload"]["consent_default"] == "none"


def test_purchased_is_not_form_submitted():
    plan, snap = _setup()
    rep = M.dry_run(plan, snap, now=T0)
    by = {(i["kind"], i["id"]): i for i in rep["items"]}
    ava = by[("contact", "hs_DEMO_c1")]["payload"]       # submitted the form, lifecycle lead, deal only at appointment stage
    leo = by[("contact", "hs_DEMO_c2")]["payload"]       # has a closedwon deal
    assert "form:hs_DEMO_form1" in ava["tags"] and ava["pipelineStageId"] == "stg_new" and ava["pipelineStageId"] != "stg_won"
    assert leo["pipelineStageId"] == "stg_won"
    # lifecycle 'customer' with NO won deal is not treated as purchased, and says so
    s = copy.deepcopy(snap)
    for it in s["items"]:
        if it["kind"] == "deal" and it["id"] == "hs_DEMO_d1": it["stage"] = "contractsent"
    rep2 = M.dry_run(plan, s, now=T0)
    leo2 = next(i for i in rep2["items"] if i["kind"] == "contact" and i["id"] == "hs_DEMO_c2")["payload"]
    assert leo2["pipelineStageId"] == "stg_new" and any("without purchase evidence" in w for w in rep2["warnings"])


def test_currency_timezone_and_stage_mapping():
    plan, snap = _setup()
    s = copy.deepcopy(snap)
    for it in s["items"]:
        if it["kind"] == "deal" and it["id"] == "hs_DEMO_d1": it["currency"] = "USD"
    rep = M.dry_run(plan, s, now=T0)
    by = {(i["kind"], i["id"]): i for i in rep["items"]}
    d1 = by[("deal", "hs_DEMO_d1")]["payload"]
    assert d1["currency"] == "USD" and d1["monetaryValue"] == 3000 and any("no FX conversion" in w for w in rep["warnings"])
    strict = copy.deepcopy(plan); strict["currency"]["policy"] = "require_match"
    assert next(i for i in M.dry_run(strict, s, now=T0)["items"] if i["kind"] == "deal" and i["id"] == "hs_DEMO_d1")["disposition"] == "unsupported"
    fx = copy.deepcopy(plan); fx["currency"]["fx_conversion"] = "ecb_daily"
    assert any("no invented FX" in e for e in M.validate_plan(fx))
    ev = by[("event", "hs_DEMO_ev1")]["payload"]
    assert ev["start_utc"] == "2026-11-20T15:00:00Z" and ev["same_instant"] is True
    assert ev["start_local_source"].startswith("2026-11-20T10:00:00") and ev["start_local_dest"].startswith("2026-11-20T15:00:00")   # NY 10:00 == London 15:00 (both standard time)
    assert by[("calendar", "hs_DEMO_cal1")]["payload"]["timezone"] == "Europe/London" and by[("calendar", "hs_DEMO_cal1")]["payload"]["source_timezone"] == "America/New_York"
    badtz = copy.deepcopy(plan); badtz["calendar"]["dest_tz"] = "Mars/Olympus"
    assert any("IANA timezone" in e for e in M.validate_plan(badtz))
    assert by[("pipeline_stage", "closedwon")]["payload"]["dest_stage_id"] == "stg_won" and by[("deal", "hs_DEMO_d2")]["payload"]["pipelineStageId"] == "stg_booked"
    nomap = copy.deepcopy(plan); del nomap["stage_map"]["appointmentscheduled"]
    r3 = M.dry_run(nomap, s, now=T0)
    assert next(i for i in r3["items"] if i["kind"] == "deal" and i["id"] == "hs_DEMO_d2")["disposition"] == "unsupported" and r3["no_silent_loss"]


def test_old_links_and_bookings_remain_correct():
    plan, snap = _setup()
    rep = M.dry_run(plan, snap, now=T0)
    urls = {l["url"]: l for l in rep["old_links"]}
    assert urls["https://meetings.example.com/DEMO/strategy"]["stays_valid"] and urls["https://meetings.example.com/DEMO/strategy/ev1"]["stays_valid"]
    assert urls["https://demo.example.com/old"]["stays_valid"] and urls["https://demo.example.com/go/webinar"]["stays_valid"]
    by = {(i["kind"], i["id"]): i for i in rep["items"]}
    assert by[("redirect", "hs_DEMO_r1")]["payload"]["enabled"] is False and by[("domain", "hs_DEMO_dom1")]["payload"]["enabled"] is False
    assert by[("event", "hs_DEMO_ev1")]["payload"]["rebook"] is False and by[("calendar", "hs_DEMO_cal1")]["payload"]["source_booking_url_stays_valid"] is True
    bad = copy.deepcopy(plan); bad["calendar"]["keep_existing_bookings"] = False
    assert any("old bookings remain valid" in e for e in M.validate_plan(bad))
    bad2 = copy.deepcopy(plan); bad2["links"]["redirects_enabled"] = True
    assert any("redirects_enabled without review" in e for e in M.validate_plan(bad2))


# ------------------------------------------------------------------------------------------------ apply gates
def test_apply_refuses_without_approval_expired_revoked_or_drifted():
    plan, snap = _setup()
    assert plan["requires"] == ["builder_credentials"]
    for bad in (None, {}, {"approved": True}):
        out = M.apply(plan, snap, bad, now=T0)
        assert out["ok"] is False and out["actions"] == [] and "no explicit approval record" in out["reasons"] and out["network"] == "none"
    apr = _approve(plan, snap)
    assert M.apply(plan, snap, apr, now=T0)["ok"] is True
    late = M.apply(plan, snap, apr, now=T0 + 25 * 3600)
    assert late["ok"] is False and any("expired" in r for r in late["reasons"])
    rev = M.revoke_approval(apr, by="ramsey", reason="client paused", now=T0 + 60)
    out = M.apply(plan, snap, rev, now=T0 + 120)
    assert out["ok"] is False and any("revoked" in r for r in out["reasons"])
    drift = copy.deepcopy(snap); drift["items"][0]["lastname"] = "Changed"
    out = M.apply(plan, drift, apr, now=T0)
    assert out["ok"] is False and any("source hash drift" in r for r in out["reasons"])
    changed = copy.deepcopy(plan); changed["stage_map"]["closedlost"] = "stg_nurture"
    assert any("mappings changed" in r for r in M.apply(changed, snap, apr, now=T0)["reasons"])
    for gate, msg in (("builder_clearance", "Builder clearance"), ("backup_verified", "backup/restore not verified"), ("rollback_acknowledged", "rollback plan")):
        a = _approve(plan, snap, **{gate: False})
        assert any(msg in r for r in M.apply(plan, snap, a, now=T0)["reasons"])
    assert any("authority" in r for r in M.apply(plan, snap, _approve(plan, snap, authority=""), now=T0)["reasons"])


def test_apply_yields_ordered_outgoing_action_list_with_disabled_imports_and_rollback():
    plan, snap = _setup()
    apr = _approve(plan, snap)
    out = M.apply(plan, snap, apr, now=T0)
    assert out["ok"] and out["status"] == "action_list" and out["requires"] == ["builder_credentials"] and out["network"].startswith("none")
    acts = out["actions"]
    assert [a["seq"] for a in acts] == list(range(1, len(acts) + 1))
    assert all(a["outgoing"] is True and a["requires"] == ["builder_credentials"] for a in acts)
    assert acts[0]["phase"] == "backup_verify" and acts[0]["non_destructive"] is True
    imports = [a for a in acts if a["phase"] == "import"]
    assert len(imports) == out["dry_run"]["counts"]["mapped"]
    order = [M.APPLY_ORDER[a["kind"]] for a in imports]
    assert order == sorted(order)                                              # dependencies before dependants
    for a in imports:
        if a["kind"] in M.DISABLED_BY_DEFAULT: assert a["enabled"] is False and "independent review" in a["activation"]
        else: assert a["enabled"] is True
        assert a["readback"]["external_id"] == a["external_id"] and a["status"] == "pending" and a["native_id"] is None
    assert acts[-1]["op"] == "source_untouched_check" and acts[-1]["expect_hash"] == apr["source_hash"]
    assert out["rollback"]["plan_steps"][0]["op"] == "disable_imported_automation"
    assert len(out["rollback"]["per_action_inverse"]) == len(imports) and all(i["op"] == "delete_by_external_id" for i in out["rollback"]["per_action_inverse"])
    assert out["suppressed_contacts"] == ["hs_DEMO_c3"]


# ------------------------------------------------------------------------------------------------ resume / cancel (simulated executor)
class FakeDestination:
    """Simulated destination with native ids, keyed by external id so a retry finds the half-applied item instead of duplicating it. DEMO only."""
    def __init__(self): self.rows = {}; self.calls = 0
    def execute(self, action):
        self.calls += 1
        ext = action["external_id"]
        if ext not in self.rows: self.rows[ext] = {"native_id": f"ghl_{len(self.rows)+1:04d}", **action["payload"]}
        return self.rows[ext]["native_id"]
    def readback(self, external_id):
        r = self.rows.get(external_id); return {"externalId": external_id, "native_id": r["native_id"]} if r else None


def test_partial_failure_timeout_crash_then_retry_resumes_idempotently_with_native_ids_and_readback():
    plan, snap = _setup()
    apr = _approve(plan, snap)
    dest, journal = FakeDestination(), M.new_journal(plan["plan_id"])
    first = M.apply(plan, snap, apr, journal=journal, now=T0)
    imports = [a for a in first["actions"] if a["phase"] == "import"]
    n = len(imports)
    for i, a in enumerate(imports):
        if i < 4:                                   # succeeded, readback recorded
            nid = dest.execute(a); M.record_result(journal, a["idempotency_key"], "done", native_id=nid, readback=dest.readback(a["external_id"]))
        elif i == 4:                                # executor wrote it but the response timed out: journal only knows "timeout"
            dest.execute(a); M.record_result(journal, a["idempotency_key"], "timeout", error="read timeout after 30s")
        elif i == 5:                                # failed before any write
            M.record_result(journal, a["idempotency_key"], "failed", error="HTTP 500")
        elif i == 6:                                # done but no readback captured (crash right after the write)
            nid = dest.execute(a); M.record_result(journal, a["idempotency_key"], "done", native_id=nid)
        else: break                                 # crash: the rest never ran
    rows_before = dict(dest.rows)
    resumed = M.apply(plan, snap, apr, journal=journal, now=T0 + 600)
    assert resumed["ok"]
    r_imports = [a for a in resumed["actions"] if a["phase"] == "import"]
    assert len(r_imports) == n and [a["idempotency_key"] for a in r_imports] == [a["idempotency_key"] for a in imports]   # same keys every time
    st = [a["status"] for a in r_imports]
    assert st[:4] == ["already_applied"] * 4 and all(a["native_id"] for a in r_imports[:4]) and all(a.get("skip") for a in r_imports[:4])
    assert st[4] == "retry" and r_imports[4]["verify_first"] and r_imports[4]["attempt"] == 2 and "timeout" in r_imports[4]["why"]
    assert st[5] == "retry" and "HTTP 500" in r_imports[5]["why"]
    assert st[6] == "verify_required" and r_imports[6]["verify_first"]
    assert st[7:] == ["pending"] * (n - 7)
    assert resumed["already_applied"] == 4 and resumed["pending_imports"] == n - 4 and resumed["pending"] == n - 4 + 5   # + backup/verify steps
    # executing the resumed list: verify-first actions read back by external id and reuse the native id; nothing is duplicated
    for a in r_imports:
        if a.get("skip"): continue
        if a.get("verify_first"):
            rb = dest.readback(a["external_id"])
            nid = rb["native_id"] if rb else dest.execute(a)
        else: nid = dest.execute(a)
        M.record_result(journal, a["idempotency_key"], "done", native_id=nid, readback=dest.readback(a["external_id"]))
    assert len(dest.rows) == n and len({r["native_id"] for r in dest.rows.values()}) == n
    assert dest.rows[imports[4]["external_id"]]["native_id"] == rows_before[imports[4]["external_id"]]["native_id"]   # timeout item kept its native id
    third = M.apply(plan, snap, apr, journal=journal, now=T0 + 1200)
    assert third["ok"] and third["already_applied"] == n and third["pending_imports"] == 0


def test_cancellation_and_revocation_mid_run_stop_further_actions_and_expose_rollback():
    plan, snap = _setup()
    apr = _approve(plan, snap)
    dest, journal = FakeDestination(), M.new_journal(plan["plan_id"])
    acts = [a for a in M.apply(plan, snap, apr, journal=journal, now=T0)["actions"] if a["phase"] == "import"]
    for a in acts[:3]:
        nid = dest.execute(a); M.record_result(journal, a["idempotency_key"], "done", native_id=nid, readback=dest.readback(a["external_id"]))
    M.cancel_run(journal, "owner cancelled during import", now=T0 + 60)
    out = M.apply(plan, snap, apr, journal=journal, now=T0 + 120)
    assert out["ok"] is False and out["actions"] == [] and any("cancelled" in r for r in out["reasons"])
    assert sorted(out["completed_actions"]) == sorted(a["idempotency_key"] for a in acts[:3]) and out["rollback"][1]["op"] == "delete_created_by_external_id"
    rev = M.revoke_approval(apr, by="builder", reason="client withdrew permission", now=T0 + 60)
    fresh = M.new_journal(plan["plan_id"])
    out2 = M.apply(plan, snap, rev, journal=fresh, now=T0 + 120)
    assert out2["ok"] is False and out2["actions"] == [] and out2["completed_actions"] == [] and out2["rollback"] == []


def test_plan_is_json_safe_data_with_requires_and_backup_rollback_steps():
    import json
    plan, snap = _setup()
    json.dumps(plan); json.dumps(M.dry_run(plan, snap, now=T0)); json.dumps(M.apply(plan, snap, _approve(plan, snap), now=T0))
    assert plan["requires"] == ["builder_credentials"] and plan["binding"]["source_access"] == "read_only"
    assert all(s["non_destructive"] for s in plan["backup"]) and {s["op"] for s in plan["rollback"]} >= {"restore_updated_from_backup", "source_untouched_check"}
    assert plan["imported_defaults"] == {"workflows_enabled": False, "messages_enabled": False, "pixels_enabled": False, "publication_enabled": False}
