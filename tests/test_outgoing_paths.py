"""Launch rule regression: nothing outgoing (send / post / book / ad account / money) ever runs without the owner's tap.

1. Every executor op is either on the reviewed INTERNAL allowlist below or carries a gate. A new op with no gate fails here until reviewed.
2. Every gated op, proposed by the owner, lands in 'awaiting' with a pending queue card, and its run() is never called.
3. Standing (automatic) permission is off and can't be switched on for any area; Meta's auto-optimise cap is locked.
4. The direct senders outside the executor are reachable only from their approval hooks (source scan).
5. Automation settings: outward kinds are LOCKED to approval and can't be set to auto.
"""
import pathlib, re
import pytest
from operator_ai import tenancy, exec_hub as hub, db, automation, meta_ads
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401

# Reviewed: ungated ops only read, or write inside the workspace / the owner's own store, and never message a person or touch spend.
INTERNAL_OK = {
    ("community_live", "probe"),   # GET-only read of what the bot may do in the connected group; posting is the separate gated op
    ("google_ads", "perf"), ("tiktok_ads", "perf"), ("email_send", "suppressions"), ("social_meta", "inbox"), ("social_meta", "insights"),
    ("ghl_full", "upsert_contact"), ("ghl_full", "pipeline"), ("ghl_full", "opportunity"), ("ghl_full", "contacts"), ("ghl_full", "slots"),
    ("booking", "slots"), ("booking", "events"), ("calendly", "event_types"), ("calendly", "link"), ("calendly", "find_booking"),   # find_booking: authenticated read-only GET readback that confirms a booking; sends/changes nothing   # booking.events (K-9): GET events.list read of the connected calendar; times and titles only
    ("stripe_pay", "payment_link"), ("stripe_pay", "balance"),
    ("email_send", "replies"), ("email_send", "suppress"), ("stripe_pay", "payments"),   # inbox read; local do-not-email list (only stops sends); read
    ("sheets", "report"), ("social_schedule", "queue"), ("social_schedule", "cancel"), ("social_schedule", "list"), ("ads_fix", "audit"),
    # Connector read-backs (reviewed P8): list/find/query/status only. Notion databases/query, Dropbox files/list_folder and TikTok
    # video/list + publish/status/fetch are provider read APIs that happen to use POST; none creates, sends or spends anything.
    # Chat reads of the member's own Notion / Airtable (8 Dec 2026): Notion /v1/search is a read API that uses POST; Airtable
    # meta/bases/{id}/tables and the records list are GETs. Titles, links and row values only; nothing is created, sent or spent.
    ("notion", "search"), ("airtable", "list_tables"), ("airtable", "list_records"),
    ("notion", "read_page"),   # 8 Dec: /v1/search (a read that uses POST) then GET blocks/{id}/children: the text of one shared page, nothing written
    ("notion", "query_database"), ("airtable", "list_bases"), ("clickup", "list_workspaces"),
    ("clickup", "list_lists"),   # GET-only: workspace -> space -> lists, names and ids, nothing created
    ("asana", "list_workspaces"), ("dropbox", "list_folder"),
    ("monday", "list_boards"), ("mailchimp", "list_audiences"), ("klaviyo", "list_lists"), ("typeform", "list_forms"), ("typeform", "read_responses"),
    ("kit", "list_tags"), ("close", "find_leads"), ("salesforce", "query"), ("pipedrive", "find"), ("keap", "find_contacts"), ("activecampaign", "find_contact"),
    ("clickfunnels", "list_contacts"), ("community_discord", "list_channels"), ("pinterest", "list_boards"), ("pinterest_ads", "list_campaigns"),
    ("linkedin_ads", "list_campaigns"), ("whop", "list_memberships"), ("canva", "list_brand_templates"), ("canva", "job_status"), ("vimeo", "list_videos"),
    ("tiktok_content", "list_videos"), ("tiktok_content", "post_status"), ("figma", "get_file"), ("figma", "export_nodes"),
    # K-8 / K-9 (round on 0811935b): GET-only reads for chat and the weekly report; titles/times, payment amounts and deal values only
    ("microsoft_calendar", "events"), ("square_pay", "payments"), ("pipedrive", "deals"), ("pipedrive", "pipelines"),
    # t945: GET-only lists for the email tools (tags, automations, flows, sequences); every change is a separate op
    ("mailchimp", "list_tags"), ("mailchimp", "list_automations"), ("klaviyo", "list_flows"), ("kit", "list_sequences"), ("sheets", "list_files"), ("notify", "list_channels"),
    # t947u: Whop GET-only reads on the pinned API: the member's own business list, product titles, payment counts and totals (no customer data)
    ("whop", "list_businesses"), ("whop", "list_products"), ("whop", "payments"),
}
OUTWARD_NAMES = re.compile(r"send|sequence|reply|message|post|publish|domain|book|invite|enroll|tag|launch|budget|scale|pause|duplicate|invoice|refund|charge|hook_test|resume")

def _ops():
    hub.load_areas()
    for aid, a in hub.AREAS.items():
        for op, o in a["ops"].items(): yield aid, op, o

def test_every_ungated_op_is_reviewed_internal():
    bad = [(aid, op) for aid, op, o in _ops() if not o.get("gate") and (aid, op) not in INTERNAL_OK]
    risky = [(aid, op) for aid, op, o in _ops() if not o.get("gate") and OUTWARD_NAMES.search(op) and (aid, op) not in {("stripe_pay", "payment_link"), ("calendly", "link"),
                                                                                                       ("calendly", "find_booking"),   # GET-only readback (areas/calendly.run_find)
                                                                                                       ("tiktok_content", "post_status"),   # publish/status/fetch read-back; never posts
                                                                                                       ("kit", "list_tags"), ("mailchimp", "list_tags"), ("kit", "list_sequences")}]   # GET /tags list; tagging a subscriber is a separate op
    assert not bad, f"ungated ops need review (gate them or add to INTERNAL_OK with a reason): {bad}"
    assert not risky, f"outward-sounding ops without a gate: {risky}"

def test_ad_account_and_crm_trigger_ops_are_gated():
    g = {(aid, op): o.get("gate") for aid, op, o in _ops()}
    for k in [("google_ads", "pause"), ("tiktok_ads", "pause"), ("ads_fix", "pause"), ("ghl_full", "tag"), ("google_ads", "launch"), ("google_ads", "budget"),
              ("tiktok_ads", "launch"), ("tiktok_ads", "budget"), ("email_send", "send"), ("notify", "send"), ("booking", "book"), ("stripe_pay", "invoice"),
              ("publish_site", "publish"), ("webinar", "invite"), ("webinar", "reminders"), ("webinar", "followup"), ("webinar", "zoom_create"), ("webinar", "youtube_live"), ("social_meta", "post"), ("social_meta", "reply"), ("ghl_full", "message"), ("ghl_full", "book")]:
        if k in g: assert g[k] in hub.GATES, k

def test_every_gated_op_waits_and_never_runs(net, monkeypatch):
    ran = []
    t = tenant()
    with tenancy.use(t):
        for aid, op, o in list(_ops()):
            if not o.get("gate"): continue
            if aid == "ghl_full" and hub.ghl_class(op, {"probe": f"{aid}.{op}"}) != "person": continue   # sandbox run S9: an internal CRM change runs straight away in PRACTICE (it reaches nobody); person-reaching ops still wait
            monkeypatch.setitem(o, "run", lambda *a, _k=(aid, op), **k: ran.append(_k) or {})
            monkeypatch.setitem(o, "describe", lambda p, _k=(aid, op): f"{_k[0]}.{_k[1]} test")
            monkeypatch.setitem(o, "money", lambda p: 0)
            if "validate" in o: monkeypatch.setitem(o, "validate", lambda p: p)
            a = hub.propose(aid, op, {"probe": f"{aid}.{op}"}, OWNER)
            if a["status"] == "failed" and a["mode"] == "setup": continue          # not connected in a real workspace: nothing can run either
            if a["status"] == "failed" and str((a.get("error") or {}).get("kind", "")).startswith("spend_guard:"): continue   # hardening2: an ad write with no clear amount is refused at proposal (fail closed)
            assert a["status"] == "awaiting" and not a["auto"], (aid, op, a["status"])
            q = db.q("SELECT status FROM queue WHERE id=(SELECT qid FROM ex_actions WHERE id=?)", (a["id"],), one=True)
            assert q and q["status"] == "pending", (aid, op)
    assert ran == [] and net.calls == []

def test_standing_permission_is_locked_everywhere():
    for aid in hub.AREAS:
        s = hub.standing(aid); assert s["on"] is False and s["locked"]
        with pytest.raises(PermissionError): hub.set_standing(aid, True, OWNER, daily_cap=100)
    with tenancy.use(tenant()):
        assert meta_ads.AUTO_LOCKED and meta_ads.auto_cap() == 0
        with pytest.raises(PermissionError): meta_ads.set_auto_cap(50, "boss")

def test_automation_outward_kinds_locked():
    for k in automation.LOCKED:
        assert automation.mode(k) == "approval"
        with pytest.raises(PermissionError): automation.set_mode(k, "auto", "boss")
    for t in ("email_send", "notify_send", "social_post", "booking_book", "stripe_invoice", "meta_launch", "meta_pause", "gads_pause", "tt_pause", "gads_run"):
        assert automation.TOOL_KIND[t] in automation.LOCKED, t

SRC = pathlib.Path(__file__).resolve().parents[1] / "operator_ai"
def _callers(pattern):
    rx = re.compile(pattern); out = set()
    for f in SRC.rglob("*.py"):
        for i, line in enumerate(f.read_text(errors="ignore").splitlines()):
            if rx.search(line) and not line.lstrip().startswith(("def ", "#")): out.add(f.relative_to(SRC).as_posix())
    return out

def test_direct_senders_only_called_from_approval_hooks():
    assert _callers(r"channels_ext\.deliver\(") <= {"app.py"}                     # /api/queue/{id}/decide, status approved only
    assert _callers(r"twilio\.send_sms\(") <= {"channels_ext.py"}                 # inside deliver()
    assert _callers(r"\.create_event\(") <= {"chain.py", "adapters/ghl.py", "calendar_port.py"}   # chain.execute_booking (queue approval) / local mock / the calendar port
    cp = (SRC / "calendar_port.py").read_text()   # the port: the Google adapter (the only one that invites anyone) checks the approved item first
    g = cp.index("class GoogleCalendarAdapter"); gb = cp.index("def book(", g)
    assert cp.index("require_approved(approval)", gb) < cp.index(".create_event(", gb) < cp.index("class GHLCalendarAdapter")
    assert cp.count(".create_event(") == 2 and 'send_updates="none"' in cp[cp.index(".create_event("):cp.index(".create_event(") + 300]   # the other caller is the Demo calendar: nobody invited
    assert _callers(r"\bexecute_booking\(") <= {"chain.py"}
    app = (SRC / "app.py").read_text()
    # agentichard-v1: delivery goes through _run_delivery (once() claim + safe_deliver); only an approved item, or the retry route
    # (action_safety.retry_allowed: approved + a saved failure) reaches it
    assert app.count("_run_delivery(r, ") - app.count("def _run_delivery(r, ") == 2 and 'if r["status"] == "approved": _run_delivery(r, ' in app
    k = app.index('"/api/queue/{qid}/retry-delivery"'); assert "retry_allowed(r)" in app[k:k + 1200] and app.index("retry_allowed(r)", k) < app.index("_run_delivery(r, ", k)
    ch = (SRC / "chain.py").read_text(); j = ch.index("def on_queue_decision"); assert 'if decision == "approved": return execute_booking' in ch[j:j + 600]
    # CP-03 (5cd7727a) re-enabled standing auto-run for PRACTICE only (sandbox, nothing leaves the app). The guarantee this test keeps:
    # the only auto path requires standing approval on, practice_only, and practice mode; live/ad writes always wait for the tap.
    ex = (SRC / "exec_hub.py").read_text()
    autos = [ln for ln in ex.splitlines() if "auto = True" in ln and not ln.lstrip().startswith("#")]
    assert len(autos) == 1, autos
    assert 'st.get("on") and st.get("practice_only") and m == "practice"' in autos[0]
    assert 'status = "awaiting"   # no standing permission, no auto path, ever, for ad writes' in ex

def test_timed_senders_only_replay_approved_plans():
    """email/social ticks send rows that only the approved sequence/plan run() writes."""
    em = (SRC / "areas" / "email_send.py").read_text(); so = (SRC / "areas" / "social_schedule.py").read_text()
    assert em.count("INSERT INTO ex_email_seq") == 1 and em.index("INSERT INTO ex_email_seq") > em.index("def run_sequence") > 0
    assert so.count("INSERT INTO ex_social_queue") == 1 and so.index("INSERT INTO ex_social_queue") > so.index("def run_plan")
    g = {(aid, op): o.get("gate") for aid, op, o in _ops()}
    assert g[("email_send", "sequence")] == "send" and g[("social_schedule", "plan")] == "post"

def test_calendly_find_booking_is_get_only():
    """The reviewed exception above holds only while the readback sends nothing: every request in run_find is a GET."""
    import inspect
    from operator_ai.areas import calendly
    src = inspect.getsource(calendly.run_find)
    assert re.findall(r'req\("(\w+)"', src) and set(re.findall(r'req\("(\w+)"', src)) == {"GET"}
