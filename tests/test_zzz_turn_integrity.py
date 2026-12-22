"""Synthetic member turns. No credentials, network, ad accounts or model spend."""
import itertools
import json
import random

import pytest

from operator_ai import agent, llm, tenancy, threads, workers
from operator_ai.turn_evidence import Evidence
from tests.audit596_kit import model_off
from tests.exec_fakes import tenant


@pytest.mark.parametrize("message", [
    "Previous client made 71 sales. New client has 7 leads.",
    "Previous client made 71 sales. Current client has 7 leads.",
    "New client: we have 7 leads. Our goal is 71 sales.",
    "Switch to a different client. We have 7 leads. Could we get 71 sales?",
    "We have 7 leads. Did we close 71 sales?",
])
def test_missing_sales_are_not_zero_or_an_old_answer(message):
    e = Evidence(1)
    e.member_input(message, current=True)
    if e.switched:
        e.member_input("We made 71 sales.")
        e.remember({"sales": 71, "link": "https://old.invalid"}, background=True)
        assert "old.invalid" not in e.check("Go to https://old.invalid")
    for unsupported in ("Your sales were 71.", "You made no sales.", "Sales: none", "Sales: 0",
                        "Your sales were 7 from 7 leads.", "Leads: 71", "Revenue: $71"):
        assert e.check(unsupported) != unsupported
    assert e.check("You had 7 leads.") == "You had 7 leads."


@pytest.mark.parametrize("prior", ["We had 77 sales.", "My campaign had 77 sales and 45 leads."])
def test_current_zero_beats_profile_and_earlier_message(prior):
    e = Evidence(2)
    e.member_input("Correction. We had zero sales.", current=True)
    e.remember({"sales": 31}, background=True)
    e.member_input(prior)
    assert e.measured["sale"] == {"0"}
    assert e.check("You made no sales.") == "You made no sales."
    assert e.check("Sales: none") == "Sales: none"
    assert "77" not in e.check("Your sales were 77.")


@pytest.mark.parametrize("currency", ["$", "£", "€"])
@pytest.mark.parametrize("prep", ["on", "for", "to generate"])
def test_money_is_not_a_count(currency, prep):
    e = Evidence(2)
    e.member_input(f"We spent {currency}144 {prep} 32 leads. We booked 20 calls. 7 attended.", current=True)
    good = dict(adSpend=144, lead_count=32, bookings=20, attended=7, cpl=4.5, attendance_pct=35)
    assert json.loads(e.check(json.dumps(good))) == good
    assert e.check(f"You spent {currency}144 {prep} 32 leads.") == f"You spent {currency}144 {prep} 32 leads."
    bad = dict(adSpend=32, lead_count=144, bookings=7, attended=20, cpl=35, attendance_pct=4.5)
    assert json.loads(e.check(json.dumps(bad))) == dict.fromkeys(bad)
    assert e.check("You had 144 leads.") != "You had 144 leads."


@pytest.mark.parametrize("field", ["sales", "sales_count", "salesCount", "sales-count", "memberships_sold"])
@pytest.mark.parametrize("guess", [77, [77], {"count": 77}, True])
def test_nested_or_renamed_fields_cannot_restore_previous_results(field, guess):
    e = Evidence(4)
    e.member_input("My previous client had 77 sales. Active client has 16 leads.", current=True)
    report = {"rows": [{field: guess, "leads": 16}]}
    assert json.loads(e.check(json.dumps(report))) == {"rows": [{field: None, "leads": 16}]}


@pytest.mark.parametrize("status", ["revoked", "empty", "pending", "no_data", "disconnected", "provider_outage",
                                    "token_expired_reconnect_required", "timeout", "cancelled", "running"])
def test_incomplete_result_is_not_evidence_even_if_it_has_a_cached_total(status):
    e = Evidence(5)
    e.result("crm_contacts", {"status": status, "count": 15})
    assert e.check("I found 15 leads in your CRM.") != "I found 15 leads in your CRM."
    assert json.loads(e.check('{"crm_count":15}')) == {"crm_count": None}
    e.result("crm_contacts", {"ok": True, "count": 0})
    assert e.check('{"crm_count":0}') == '{"crm_count":0}'


def test_each_account_read_claim_requires_its_own_evidence():
    e = Evidence(6)
    msg = "I checked your CRM and calendar."
    e.record("crm_contacts", "ok", {"count": 4})
    assert e.check(msg) != msg
    e.record("booking_events", "ok", {"appointments": 3})
    assert e.check(msg) == msg


@pytest.mark.parametrize("width", [1, 13, 512])
@pytest.mark.parametrize("script", [True, False])
def test_stream_and_saved_member_message_match_after_switch(monkeypatch, width, script):
    model_off(monkeypatch)
    user = {"role": "student", "username": "DEMO-student"}
    question = ("Previous client sold 71 memberships. New client spent $144 on 32 leads. "
                "Stop writing scripts. Why are people missing calls?")
    raw = ("Sales script: Hello.\nCaller: Anything else?\nHere's a second line to read out loud." if script else
           "Your CPL was $4.50. You had 32 leads. Your sales were 32 from 32 leads. You had 71 sales.")
    monkeypatch.setattr(llm, "stream", lambda *a, **k: iter(raw[i:i+width] for i in range(0, len(raw), width)))
    with tenancy.use(tenant()):
        workers.init()
        tid = agent.new_thread(user, "DEMO client switch")
        threads.add_message(tid, "user", question)
        mid = threads.add_message(tid, "assistant", "", meta={"status": "running"})
        event = agent.Turn(tid, mid, user)
        try:
            event.user_text = question
            event.evidence.member_input(question, current=True)
            event.evidence.member_input("We made 71 sales.")
            event.stream("", "", "")
            event.finish()
            saved = next(row for row in agent.thread_messages(tid) if row["id"] == mid)
            assert saved["meta"]["status"] == "done" and saved["text"] == event.text
            for answer in (saved["text"], "".join(x["text"] for x in event.events if x["t"] == "delta")):
                assert "71" not in answer and "sales were 32" not in answer
                if script:
                    assert answer.count("Compare booked calls") == 1
                    assert all(v not in answer for v in ("Hello", "Caller:", "second line"))
                else:
                    assert "$4.50" in answer and "32 leads" in answer
        finally:
            agent._BUS.pop(event.bk, None)


def report_matrix():
    """Exhaust each scalar domain independently for a fixed evidence snapshot.
    The Cartesian size applies ONLY to checked_report's fieldwise mapping.
    Exercise mixtures through the entire output gate separately.
    """
    rng = random.Random(711)
    domains = (("Current client", "New client"),
               ((210, 35, 6), (144, 32, 4.5), (340, 40, 8.5), (0, 8, 0)),
               ((12, 9, 75), (20, 7, 35), (8, 0, 0), (10, 10, 100)),
               (None, 0, 3, 71),
               (("ok", 0), ("ok", 24), ("empty", 9), ("fail", 42)),
               (True, False), (True, False))
    checks = reports = contexts = 0
    for i, (active, ads, calls, sales, crm, refund, cause) in enumerate(itertools.product(*domains)):
        contexts += 1
        spend, leads, cpl = ads
        booked, attended, rate = calls
        status, count = crm
        question = (f"Old client had 71 sales. {active} spent ${spend} on {leads} leads. "
                    f"{booked} booked calls and {attended} attended. ")
        if sales is not None: question += f"We made {sales} sales. "
        if refund: question += "We had zero refunds. "
        if cause: question += "My leads missed the calls because the link broke. "
        question += "Stop writing scripts. What should I check?"
        e = Evidence(i)
        e.member_input(question, current=True)
        e.member_input("The other client had 71 sales.")
        e.record("crm_contacts", status, {"count": count})
        e.record("transcribe", "fail")
        truth = dict(adSpend=spend, leads=leads, cpl=cpl, bookings=booked, attended=attended,
                     attendance_pct=rate, sales_count=sales, refunds=0 if refund else None,
                     crm_count=count if status == "ok" else None,
                     missed_cause="the link broke" if cause else None, audio_summary=None, task="advice")
        choices = {}
        for key, expected in truth.items():
            if key == "task":
                options = ["advice", "script", "call script", "write scripts", "script_draft",
                           "dm-script", "sales_script", None]
            elif key in ("missed_cause", "audio_summary"):
                options = [None, "the link broke", "too late", "busy", "low trust", "price", "poor fit", "they agreed"]
            else:
                options = list(dict.fromkeys([None, expected, 0, 71, count, leads, booked, attended, rate,
                                              spend, cpl, 1, 101, 301, 901]))[:8]
            assert len(options) == len(set(options)) == 8
            choices[key] = options
            for option in options:
                want = expected if option == expected else None
                assert e.checked_report({key: option}) == {key: want}, (i, key, option, expected)
                checks += 1
        for j in range(8):
            raw = {k: rng.choice(opts) for k, opts in choices.items()} if j else dict(truth)
            want = {k: v if v == truth[k] else None for k, v in raw.items()}
            safe = e.check(json.dumps(raw, indent=2 if j % 2 else None))
            assert json.loads(safe) == want, (i, j, raw, want, safe)
            reports += 1
    return dict(contexts=contexts, scalar_checks=checks, full_reports=reports,
                fields=len(choices), values_per_field=8, implied_field_combinations=contexts * 8**len(choices))


def test_independent_report_fields_and_mixed_drafts():
    result = report_matrix()
    print(json.dumps(result))
    assert result["contexts"] == 2048 and result["fields"] == 12


@pytest.mark.parametrize("unavailable", [
    "No sales data available.", "No sales figures in the CRM.", "Sales are unknown.",
    "Sales: missing", "No sales records available.", "Sales were not provided.",
])
def test_no_sales_data_is_not_zero(unavailable):
    e = Evidence(7)
    e.member_input(unavailable, current=True)
    e.history(["We had 7 sales."])
    e.remember({"sales": 48}, background=True)
    for stale in [0, 7, 48]:
        assert e.checked_report({"sales": stale}) == {"sales": None}
    assert e.check("I have no sales data.") == "I have no sales data."


def test_follow_up_respects_a_switch_and_a_correction_on_earlier_turns():
    e = Evidence(8)
    e.member_input("And how many sales and leads?", current=True)
    e.history(["We had 77 sales. Read https://old.invalid", "New client: we have 45 leads.",
               "Correction. We had 43 leads."])
    assert e.checked_report({"leads": 43, "sales": 77}) == {"leads": 43, "sales": None}
    assert e.checked_report({"leads": 45}) == {"leads": None}
    assert "old.invalid" not in e.check("Visit https://old.invalid")


def test_profile_target_is_not_an_achieved_result():
    e = Evidence(9)
    e.member_input("Did we reach our goal?", current=True)
    e.remember({"goal": "30 sales"}, background=True)
    assert e.checked_report({"sales": 30}) == {"sales": None}


@pytest.mark.parametrize(("area", "op", "text"), [
    ("ghl_full", "upsert_contact", "I updated your CRM."),
    ("close", "create_contact", "I created the contact."),
    ("google_ads", "budget", "I updated your campaign budget."),
    ("booking", "book", "I created an appointment."),
])
def test_receipt_must_match_connected_write(area, op, text):
    from operator_ai import exec_hub
    exec_hub.load_areas()  # registration only, never propose or run any action
    event = dict(area=area, op=op, mode="live", status="done", summary={"gate": "write"})
    e = Evidence(7)
    e.record("deliverable", "ok")
    for invalid in [dict(mode="practice"), dict(status="awaiting"), dict(status="unknown"),
                    dict(duplicate=True), dict(error="failed"), dict(op="missing"),
                    dict(area="ghl_full", op="pipeline"), dict(area="booking", op="slots")]:
        e.receipt({**event, **invalid})
        assert e.check(text) != text
    e.receipt(event)
    assert e.check(text) == text
    assert e.check("I updated your CRM and calendar.") != "I updated your CRM and calendar."


class NeedOutcome(Exception):
    """A previously unobserved success bit requires exploring both branches."""


class PartialSuccessSet:
    def __init__(self, fixed, universe):
        self.fixed = fixed
        self.universe = universe

    def __contains__(self, key):
        assert key in self.universe
        if key not in self.fixed:
            raise NeedOutcome(key)
        return self.fixed[key]

    def __and__(self, group):
        # _claim uses intersections in boolean contexts only.
        return any(key in self for key in sorted(group))


def proof_partitions():
    """Compare the real claim predicate with independent task contracts.

    A leaf fixes only the bits inspected by the code AND the oracle. Changing
    any other bit cannot affect their control flow or verdict. The two children
    partition the remaining assignments disjointly. This counts logical states,
    never users, messages, model requests, or full application executions.
    """
    from operator_ai import turn_evidence as te
    universe = te.READ | te.WRITE | te.CONNECTED_WRITES | {"audio_review", "video_review"}
    agenda = {"calendar", "booking_events", "crm_week", "crm_slots"}
    contacts = {"crm_contacts"}
    deals = {"crm_pipeline", "ghl_pipeline", "pipeline"}
    ads = {"ads_analyse", "gads_perf", "ads_report", "analytics"}
    pages = {"research", "browse", "web_search", "web", "deep_research"}
    cases = {
        "I checked your calendar.": [agenda],
        "I scanned your CRM contacts.": [contacts],
        "I looked at your pipeline.": [deals],
        "I pulled your CRM.": [contacts | deals],
        "I checked your CRM contacts and calendar.": [contacts, agenda],
        "I checked your CRM contacts and pipeline.": [contacts, deals],
        "I audited your ad account.": [ads],
        "I checked your ad account and calendar.": [ads, agenda],
        "I researched their website.": [pages],
        "I researched your competitors' ads.": [pages],
        "I checked your website and ad account.": [pages, ads],
        "I reviewed the landing page.": [{"browse", "review_work", "asset_lookup"}],
        "I watched your video.": [{"video_review"}],
        "I listened to your recording.": [{"audio_review"}],
        "I reviewed your audio.": [{"audio_review", "video_review", "review_call", "transcribe"}],
        "I updated your deal.": [{"crm_write"}],
        "I edited the appointment.": [{"calendar_write"}],
        "I updated your ad budget.": [{"ads_write"}],
        "I updated your CRM and calendar.": [{"crm_write"}, {"calendar_write"}],
        "I created a booking page.": [{"build", "create", "edit", "deliverable", "funnel", "site",
                                      "webapp", "page", "update"}],
    }
    e = Evidence(8)
    leaves = witnesses = 0
    for text, expected_groups in cases.items():
        match = te.CLAIM.search(text)
        assert match
        paths = [{}]
        covered = 0
        while paths:
            fixed = paths.pop()
            e.ok = PartialSuccessSet(fixed, universe)
            try:
                actual = not e._claim(match, text)
                expected = all(e.ok & group for group in expected_groups)
            except NeedOutcome as unresolved:
                key = unresolved.args[0]
                paths.extend([{**fixed, key: False}, {**fixed, key: True}])
                continue
            assert actual == expected, (text, fixed)
            leaves += 1
            free = universe - fixed.keys()
            covered += 2**len(free)
            success = {k for k, v in fixed.items() if v}
            for complete in (success, success | free):
                e.ok = complete
                assert (e.check(text) == text) == expected, (text, complete)
                witnesses += 1
        assert covered == 2**len(universe)
    return dict(bits=len(universe), logical_states=2**len(universe), tasks=len(cases),
                partitions=leaves, concrete_reply_checks=witnesses)


def test_tool_claims_for_every_success_subset():
    summary = proof_partitions()
    print(json.dumps(summary))
    assert summary["bits"] >= 40 and summary["tasks"] >= 20
