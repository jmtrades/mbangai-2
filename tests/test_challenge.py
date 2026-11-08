"""Package 29: challenge lifecycle manifest (operator_ai/challenge.py). Offline, CONTROLLED evidence only: sqlite files in tmp_path stand in
for the shared store; payment readbacks are labelled fakes; no provider, send, charge or spend happens anywhere."""
import datetime as dt, threading, time
import pytest
from operator_ai import challenge as C, booking_state as BS, db, refund_triage as RT

# --------------------------------------------------------------------------------------- contrasting members (DEMO fixtures)
ADVANCED_PAID = {"currency": "USD", "offer_price": 10000, "promo_budget": 250000, "cash_reserve": 400000, "prep_weeks_available": 8,
                 "team_roles": ["host", "tech", "support", "content", "ads", "sales"], "audience_size": 20000, "cost_per_registration": 30,
                 "audience_stage": "advanced", "sales_education_heavy": True}
BEGINNER_SMALL = {"currency": "USD", "offer_price": 1500, "promo_budget": 2000, "cash_reserve": 1500, "prep_weeks_available": 3,
                  "team_roles": ["host"], "audience_size": 400, "audience_stage": "beginner"}
PAID_PLAN = {"format": "three_day", "pricing": "paid", "ad_budget": 200000, "target_registrations": 5000}

def test_fit_gate_refuses_unsuitable_member_with_reasons_and_proceeds_for_resourced_one():
    r = C.fit_gate(BEGINNER_SMALL, PAID_PLAN)
    assert r["decision"] == "refuse" and r["state"] == "refused" and r["spend_approved"] is False
    txt = " ".join(r["reasons"])
    for frag in ("under 3,000", "200,000", "commit USD 2,000", "Missing people for", "3 weeks"):
        assert frag in txt, frag
    assert r["alternatives"] and not any("challenge" in a.lower() and "run" in a.lower() for a in r["alternatives"])
    ok = C.fit_gate(ADVANCED_PAID, PAID_PLAN)
    assert ok["decision"] == "proceed", ok
    # the plan, not the source, sets the need: a measured cost per registration that underfunds the target is refused
    under = C.fit_gate(dict(ADVANCED_PAID, cost_per_registration=60), PAID_PLAN)
    assert under["decision"] == "refuse" and "per registration" in " ".join(under["reasons"])
    # unknown facts are asked, never guessed
    unk = C.fit_gate({"offer_price": 10000}, PAID_PLAN)
    assert unk["decision"] == "needs_input" and any("burn window" in m for m in unk["missing"])

def test_manifest_refused_member_gets_no_downstream_plan():
    m = C.build_manifest(BEGINNER_SMALL, PAID_PLAN)
    assert m["overall"] == "refused" and m["spend_approved"] is False
    assert all(m["stages"][k]["state"] == "not_started" for k in m["stages"] if k != "fit")

def test_free_challenge_without_ads_needs_reachable_audience():
    free_plan = {"format": "two_day", "pricing": "free", "ad_budget": 0, "target_registrations": 3000}
    m = dict(ADVANCED_PAID, offer_price=4000, audience_size=1000)
    r = C.fit_gate(m, free_plan)
    assert r["decision"] == "refuse" and "audience of 1,000" in " ".join(r["reasons"])
    assert C.fit_gate(dict(m, audience_size=12000), free_plan)["decision"] == "proceed"
    # 3K-5K band only as a two-day format
    assert C.fit_gate(dict(m, audience_size=12000), dict(free_plan, format="extended"))["decision"] == "refuse"

def test_topic_validation_requires_mini_outcome_and_evidence_and_refuses_banned_topics():
    assert C.validate_topic({"name": "Crypto trading 3-day sprint", "mini_outcome": "x", "main_offer_link": "y"})["state"] == "refused"
    assert C.validate_topic({"name": "Guaranteed income in 5 days"})["state"] == "refused"
    r = C.validate_topic({"name": "First acquisition deal", "mini_outcome": "a scored shortlist of 10 businesses"})
    assert r["state"] == "needs_input" and any("demand evidence" in x for x in r["missing"])
    ok = C.validate_topic({"name": "First acquisition deal", "mini_outcome": "a scored shortlist of 10 businesses",
                           "main_offer_link": "the programme takes the shortlist to close", "demand_evidence": [{"count": 140, "source": "member survey 2026-09"}]})
    assert ok["state"] == "ready_for_review"

# --------------------------------------------------------------------------------------- pricing
PHASES = [{"tier": "general", "name": "early", "price": 49, "start": "2026-01-05", "end": "2026-02-02"},
          {"tier": "general", "name": "extended", "price": 79, "start": "2026-02-02", "end": "2026-02-16"},
          {"tier": "general", "name": "final", "price": 149, "start": "2026-02-16", "end": "2026-02-23"},
          {"tier": "vip", "name": "vip", "price": 299, "start": "2026-01-05", "end": "2026-02-23"}]

def test_paid_free_hybrid_schedules_differ():
    paid = C.price_schedule({"pricing": "paid", "phases": PHASES}, "2026-02-24")
    assert paid["state"] == "ready_for_review" and set(paid["schedule"]) == {"general", "vip"}
    free = C.price_schedule({"pricing": "free", "promo_start": "2026-02-01"}, "2026-02-24")
    assert free["state"] == "ready_for_review" and free["schedule"]["general"][0]["price"] == "USD 0"
    assert any("10-15%" in f for f in free["flags"])
    assert C.price_schedule({"pricing": "free", "phases": PHASES}, "2026-02-24")["state"] == "refused"
    hyb = [dict(p, price=0) if p["tier"] == "general" else p for p in PHASES]
    assert C.price_schedule({"pricing": "hybrid", "phases": hyb}, "2026-02-24")["state"] == "ready_for_review"
    assert C.price_schedule({"pricing": "hybrid", "phases": PHASES}, "2026-02-24")["state"] == "refused"

def test_prices_only_go_up_and_no_countdown_reset_or_per_visitor_timer():
    down = [dict(PHASES[0]), dict(PHASES[1], price=39)]
    assert C.price_schedule({"pricing": "paid", "phases": down}, "2026-02-24")["state"] == "refused"
    assert C.price_schedule({"pricing": "paid", "phases": PHASES, "per_visitor_timer": True}, "2026-02-24")["state"] == "refused"
    plan = {"pricing": "paid", "phases": PHASES}
    after = C.extend_phase(plan, "general", "early", "2026-02-09", "the venue partner delayed the workbook", now="2026-02-03")
    assert after["ok"] is False and "countdown reset" in after["refused"]
    silent = C.extend_phase(plan, "general", "early", "2026-02-09", "", now="2026-01-20")
    assert silent["ok"] is False
    ok = C.extend_phase(plan, "general", "early", "2026-02-09", "the payment page was down for two days", now="2026-01-20")
    assert ok["ok"] and ok["announcement"]["outgoing"] is True and ok["announcement"]["approval_required"] is True
    ext = next(p for p in ok["plan"]["phases"] if p["name"] == "extended")
    assert ext["start"] == "2026-02-09" and ok["plan"]["extensions"][0]["reason"]
    assert C.copy_violations("Timer resets every visit, grab it now") == ["countdown_reset"]

# --------------------------------------------------------------------------------------- ledger: payment -> access
def _ledger(tmp_path, name="c.db"):
    return C.ChallengeLedger(tmp_path / name, "evt1", offer={"price_minor": 1_000_000, "currency": "usd"})

def _pay(L, pid, person, product="ticket_general", amount=4900, kind="full", ok=True):
    rb = {"id": pid, "status": "succeeded" if ok else "pending", "amount_minor": amount, "currency": "usd", "label": "DEMO readback"}
    return L.record_payment(pid, person, product, amount, "usd", rb, kind=kind)

def test_unverified_payment_never_grants_access(tmp_path):
    L = _ledger(tmp_path); L.register("ann", "Europe/London")
    _pay(L, "pi_1", "ann", ok=False)
    assert L.process_payment("pi_1", "w1")["state"] == "unverified"
    L.record_payment("pi_2", "ann", "ticket_general", 4900, "usd", {"id": "pi_2", "status": "succeeded", "amount_minor": 100, "currency": "usd"})
    assert L.process_payment("pi_2", "w1")["state"] == "unverified"
    assert L.process_payment("pi_nope", "w1")["state"] == "unknown_payment"
    assert L.can_enter("ann", "general") == (False, "no active ticket")

def test_concurrent_workers_grant_exactly_once(tmp_path):
    L = _ledger(tmp_path); L.register("ben", "America/New_York"); _pay(L, "pi_c", "ben")
    results, barrier = [], threading.Barrier(8)
    def work(i):
        W = C.ChallengeLedger(tmp_path / "c.db", "evt1")      # each worker its own connection to the shared file
        barrier.wait(); results.append(W.process_payment("pi_c", f"w{i}"))
    ts = [threading.Thread(target=work, args=(i,)) for i in range(8)]
    [t.start() for t in ts]; [t.join() for t in ts]
    assert sum(r["granted"] for r in results) == 1
    assert len(L.grants_for("pi_c")) == 1 and len(L.entitlements("ben")) == 1
    assert {r["state"] for r in results} <= {"granted", "already_granted", "claimed_by_other"}

def test_worker_crash_after_claim_is_recovered_once_after_lease(tmp_path):
    L = _ledger(tmp_path); L.register("cat", "Europe/London"); _pay(L, "pi_x", "cat")
    def boom(): raise RuntimeError("worker died")
    with pytest.raises(RuntimeError): L.process_payment("pi_x", "w1", now=1000.0, lease_s=30, _crash=boom)
    assert L.entitlements("cat") == []
    assert L.process_payment("pi_x", "w2", now=1010.0)["state"] == "claimed_by_other"       # lease still held
    assert L.process_payment("pi_x", "w2", now=1031.0)["state"] == "granted"                # lease expired: re-claimed
    assert L.process_payment("pi_x", "w1", now=1032.0)["state"] == "already_granted"        # the crashed worker comes back
    assert len(L.grants_for("pi_x")) == 1

# --------------------------------------------------------------------------------------- rooms
def test_room_access_rules_and_removal_on_refund(tmp_path):
    L = _ledger(tmp_path)
    for p in ("gen", "vip", "buyer", "nobody"): L.register(p, "Europe/London")
    _pay(L, "t1", "gen"); _pay(L, "t2", "vip", "ticket_vip", 29900); _pay(L, "t3", "buyer")
    _pay(L, "m3", "buyer", "main_offer", 200_000, kind="deposit")
    for pid in ("t1", "t2", "t3", "m3"): assert L.process_payment(pid, "w")["granted"]
    assert L.can_enter("gen", "general")[0] and not L.can_enter("gen", "vip")[0]
    assert L.can_enter("vip", "vip")[0] and not L.can_enter("vip", "buyer")[0]
    assert L.can_enter("buyer", "buyer")[0] and not L.can_enter("buyer", "premium")[0]
    assert L.can_enter("nobody", "general") == (False, "no active ticket")
    assert L.can_enter("stranger", "general") == (False, "not registered")
    link = L.room_link("buyer", "buyer"); assert link and L.verify_link(link, "buyer")[0]
    assert L.verify_link(link, "gen") == (False, "not this person's link")
    assert L.room_link("gen", "buyer") is None
    r = L.revoke("buyer", "refunded", ["main_offer"])
    assert r["removed_from_rooms"] == ["buyer"] and L.can_enter("buyer", "general")[0]
    assert L.verify_link(link, "buyer") == (False, "main_offer refunded")       # an old link stops working
    r2 = L.revoke("vip", "cancelled", ["ticket_vip"])
    assert set(r2["removed_from_rooms"]) == {"general", "vip"} and L.roster("vip") == []
    L.revoke("gen", "revoked")
    assert L.roster("general") == ["buyer"]

# --------------------------------------------------------------------------------------- offers
def test_deposit_is_collected_plus_receivable_not_settled(tmp_path):
    # exact money (brief: no binary floats): Decimal amounts + integer minor units; was a float-valued dict
    from decimal import Decimal
    sp = C.deposit_split(10000, 2000)
    assert {k: sp[k] for k in ("price", "collected", "receivable", "settled")} == {"price": Decimal("10000"), "collected": Decimal("2000"), "receivable": Decimal("8000"), "settled": False}
    assert all(isinstance(sp[k], Decimal) for k in ("price", "collected", "receivable")) and (sp["collected_minor"], sp["receivable_minor"]) == (200000, 800000)
    assert C.deposit_split("0.30", "0.10")["receivable"] == Decimal("0.20")   # 0.3 - 0.1 is exactly 0.2, not 0.19999999999999998
    L = _ledger(tmp_path); L.register("dee", "Europe/London")
    _pay(L, "d1", "dee", "main_offer", 200_000, kind="deposit"); L.process_payment("d1", "w")
    pos = L.offer_position()
    assert pos["collected_minor"] == 200_000 and pos["receivable_minor"] == 800_000 and pos["settled_in_full"] == []
    _pay(L, "b1", "dee", "main_offer", 800_000, kind="balance")
    assert L.process_payment("b1", "w")["state"] == "balance_applied"
    pos = L.offer_position()
    assert pos["collected_minor"] == 1_000_000 and pos["receivable_minor"] == 0 and pos["settled_in_full"] == ["dee"]
    assert len(L.entitlements("dee")) == 1

def test_offer_stack_rules():
    base = {"main": {"name": "Acquisition Programme", "price": 10000, "terms": "14-day refund window. Never auto-renews."}}
    assert C.offer_stack(dict(base, deposit={"amount": 2000, "balance_terms": "balance on a call within 7 days"}))["deposit_split"]["receivable"] == 8000
    assert C.offer_stack(dict(base, deposit={"amount": 12000, "balance_terms": "x"}))["state"] == "refused"
    assert C.offer_stack(dict(base, downsell={"price": 3000, "audience": "everyone"}))["state"] == "refused"
    assert C.offer_stack({"main": {"name": "X", "price": 5000}})["state"] == "needs_input"
    s = C.offer_stack({"main": dict(base["main"], summary="Acquisition Programme.")})
    assert "14-day" in s["main"]["summary"] and "Never" in s["main"]["summary"]       # meaning_guard puts dropped terms back
    assert s["checkout_draft"]["approval_required"] is True

# --------------------------------------------------------------------------------------- reminders: DST, timezone, reschedule, buyers
def test_dst_gap_and_ambiguous_times_are_asked_not_guessed():
    gap = C.resolve_sessions([{"day": 1, "local": "2026-03-29T01:30", "tz": "Europe/London"}])
    assert gap["state"] == "needs_input" and gap["asks"][0]["choices"]
    amb = C.resolve_sessions([{"day": 1, "local": "2026-10-25T01:30", "tz": "Europe/London"}])
    assert amb["state"] == "needs_input"
    ok = C.resolve_sessions([{"day": 1, "local": "2026-10-25T01:30", "tz": "Europe/London", "fold": 1}])
    assert ok["sessions"][0]["start_utc"] == "2026-10-25T01:30:00Z"

def test_reminders_are_drafts_recipient_tz_dst_safe_and_skip_past_due(tmp_path):
    L = _ledger(tmp_path)
    L.register("uk", "Europe/London"); L.register("ny", "America/New_York")
    _pay(L, "a", "uk"); _pay(L, "b", "ny"); L.process_payment("a", "w"); L.process_payment("b", "w")
    # day 1 at 18:00 London on Sun 29 Mar 2026 (BST starts that morning): the 24h reminder crosses the change
    sessions = [{"day": 1, "local": "2026-03-29T18:00", "tz": "Europe/London", "minutes": 120, "mode": "live"}]
    q = L.queue_reminders(sessions, (1440, 60), now="2026-03-27T00:00Z")
    assert q["queued"] == 4 and q["skipped_past_due"] == 0
    rem = L.reminders("draft")
    assert {r["send_at"] for r in rem} == {"2026-03-28T17:00:00Z", "2026-03-29T16:00:00Z"}    # absolute 24h / 60 min before 17:00Z
    ny = next(r for r in rem if r["person"] == "ny")
    assert "13:00 EDT" in ny["body"] and "live" in ny["body"]
    due = L.due_drafts("2026-03-29T16:30Z")
    assert len(due) == 4 and all(d["outgoing"] and d["approval_required"] and d["status"] == "draft" for d in due)
    # queued late: past-due ones are skipped, never caught up as a blast
    L2 = _ledger(tmp_path, "late.db"); L2.register("uk", "Europe/London"); _pay(L2, "a", "uk"); L2.process_payment("a", "w")
    late = L2.queue_reminders(sessions, (1440, 60), now="2026-03-29T00:00Z")
    assert late == {"queued": 1, "skipped_past_due": 1, "version": 1, "state": "ready_for_review"}

def test_reschedule_supersedes_old_drafts(tmp_path):
    L = _ledger(tmp_path); L.register("uk", "Europe/London"); _pay(L, "a", "uk"); L.process_payment("a", "w")
    s = [{"day": 1, "local": "2026-05-04T18:00", "tz": "Europe/London", "mode": "live"}]
    L.queue_reminders(s, (60,), now="2026-05-01T00:00Z")
    moved = L.reschedule(1, [{"day": 1, "local": "2026-05-06T19:00", "tz": "Europe/London", "mode": "live"}], now="2026-05-02T00:00Z", offsets_min=(60,))
    assert moved["superseded"] == 1 and moved["queued"] == 1
    assert [r["send_at"] for r in L.reminders("draft")] == ["2026-05-06T17:00:00Z"]

def test_buyers_get_no_nonbuyer_reminders_and_removed_people_get_nothing(tmp_path):
    L = _ledger(tmp_path)
    for p in ("buyer", "maybe", "refunded"): L.register(p, "Europe/London")
    for i, p in enumerate(("buyer", "maybe", "refunded")): _pay(L, f"t{i}", p); L.process_payment(f"t{i}", "w")
    fu = [{"day": 3, "send_at": "2026-05-08T10:00Z", "body": "Doors close Friday 17:00 UK for the programme."}]
    L.queue_reminders([{"day": 1, "local": "2026-05-04T18:00", "tz": "Europe/London", "mode": "live"}], (60,), now="2026-05-01T00:00Z", offer_followups=fu)
    assert {r["person"] for r in L.reminders("draft") if r["kind"] == "offer_followup"} == {"buyer", "maybe", "refunded"}
    _pay(L, "m", "buyer", "main_offer", 1_000_000); L.process_payment("m", "w")          # purchase after the drafts were queued
    L.revoke("refunded", "refunded")
    due = L.due_drafts("2026-05-09T00:00Z")
    fol = [d for d in due if d["reminder_kind"] == "offer_followup"]
    assert [d["person"] for d in fol] == ["maybe"]
    assert not any(d["person"] == "refunded" for d in due)
    assert any(r["status"] == "cancelled_post_purchase" for r in L.reminders(person="buyer"))

# --------------------------------------------------------------------------------------- roles, days, resources
def test_roles_owner_supplied_rehearsed_no_planted_or_impersonation():
    good = [{"role": "host", "name": "Priya Shah", "supplied_by": "owner", "consented": True, "rehearsed_on": "2026-02-10"},
            {"role": "tech", "name": "Tom Reed", "supplied_by": "owner", "consented": True, "rehearsed_on": "2026-02-10"},
            {"role": "support", "name": "Lee Ng", "supplied_by": "owner", "consented": True, "rehearsed_on": "2026-02-10"},
            {"role": "sales", "name": "Ola Ade", "supplied_by": "owner", "consented": True, "rehearsed_on": "2026-02-11"}]
    assert C.check_roles(good, {})["state"] == "ready_for_review"
    assert C.check_roles(good + [{"role": "planted attendee", "name": "Sam", "supplied_by": "owner"}], {})["state"] == "refused"
    assert C.check_roles(good + [{"role": "guest", "name": "AI questioner bot", "notes": "ai questioner", "supplied_by": "owner"}], {})["state"] == "refused"
    assert C.check_roles([dict(good[0], name="Dan Martell")] + good[1:], {})["state"] == "refused"
    assert C.check_roles([dict(good[0], name="Jeremy Haynes")] + good[1:], {})["state"] == "refused"
    assert C.check_roles([dict(good[0], supplied_by="generated")] + good[1:], {})["state"] == "needs_input"
    assert C.check_roles([dict(good[0], rehearsed_on=None)] + good[1:], {})["state"] == "blocked"

def _days(n, hw_min=30):
    ds = [{"day": 1, "content": ["framework"], "mini_outcome_delivered": True, "homework": {"task": "score 10 listings", "minutes": hw_min}}]
    ds.append({"day": 2, "content": ["deal maths"], "homework_review": True, "pitch": {"disclosed": True, "qa": True, "returns_to_content": True},
               "fulfils_mini_outcome": n == 2})
    for d in range(3, n + 1):
        ds.append({"day": d, "content": ["advanced"], "repitch": d == n, "fulfils_mini_outcome": d == n,
                   "pitch": {"disclosed": True, "qa": True, "returns_to_content": True} if d == n else None})
    return ds

def test_two_day_vs_extended_and_day_order_rules():
    assert C.day_plan("two_day", _days(2), "advanced")["state"] == "ready_for_review"
    assert C.day_plan("extended", _days(7), "advanced")["state"] == "ready_for_review"
    assert C.day_plan("extended", _days(3), "advanced")["state"] == "refused"          # extended is 5-9 days
    bad = _days(3); bad[2]["fulfils_mini_outcome"] = False
    assert "whether or not anyone buys" in " ".join(C.day_plan("three_day", bad, "advanced")["reasons"])
    bad = _days(3); bad[0]["mini_outcome_delivered"] = False
    assert C.day_plan("three_day", bad, "advanced")["state"] == "refused"
    bad = _days(3); bad[1]["homework_review"] = False
    assert C.day_plan("three_day", bad, "advanced")["state"] == "refused"
    bad = _days(3); bad[0]["pitch"] = {"disclosed": True, "qa": True, "returns_to_content": True}
    assert C.day_plan("three_day", bad, "advanced")["state"] == "refused"
    bad = _days(3); bad[1]["pitch"] = {"disclosed": False, "qa": True, "returns_to_content": True}
    assert C.day_plan("three_day", bad, "advanced")["state"] == "refused"

def test_beginner_and_advanced_get_different_plans():
    b, a = C.stage_adaptation("beginner"), C.stage_adaptation("advanced")
    assert b["worked_example"] and not a["worked_example"] and b["homework_max_minutes"] < a["homework_max_minutes"]
    assert C.day_plan("three_day", _days(3, hw_min=90), "advanced")["state"] == "ready_for_review"
    assert C.day_plan("three_day", _days(3, hw_min=90), "beginner")["state"] == "refused"
    assert C.day_plan("three_day", _days(3), None)["state"] == "needs_input"

def test_resources_must_exist_and_workbook_maths_must_check(tmp_path):
    f1 = tmp_path / "day1.xlsx"; f1.write_bytes(b"DEMO workbook bytes")
    f2 = tmp_path / "day2.docx"; f2.write_bytes(b"DEMO homework sheet")
    res = [{"day": 1, "title": "Workbook", "path": str(f1)}, {"day": 2, "title": "Homework", "path": str(f2)},
           {"day": 3, "title": "Deal checklist", "path": str(tmp_path / "missing.pdf")}]
    wb = {"fields": [{"name": "price", "label": "Asking price"}, {"name": "profit", "label": "Yearly profit"},
                     {"name": "multiple", "label": "Price multiple", "formula": "price / profit"}],
          "examples": [{"name": "ex1", "inputs": {"price": 300000, "profit": 100000}, "expected": {"multiple": 3}}]}
    r = C.check_resources(res, wb, 3)
    assert r["state"] == "blocked" and "missing" in " ".join(r["reasons"])
    f3 = tmp_path / "day3.pdf"; f3.write_bytes(b"%PDF DEMO")
    res[2]["path"] = str(f3)
    ok = C.check_resources(res, wb, 3)
    assert ok["state"] == "ready_for_review" and ok["calculations"][0]["ok"] and len(ok["files"]) == 3
    wrong = dict(wb, examples=[{"name": "ex1", "inputs": {"price": 300000, "profit": 100000}, "expected": {"multiple": 30}}])
    assert C.check_resources(res, wrong, 3)["state"] == "blocked"
    unl = dict(wb, fields=wb["fields"] + [{"name": "notes", "label": ""}])
    assert C.check_resources(res, unl, 3)["state"] == "blocked"
    fill = [dict(res[2], fillable=True)]
    assert "accessible" in " ".join(C.check_resources(res[:2] + fill, None, 3)["reasons"])
    with pytest.raises(ValueError): C.eval_formula("__import__('os')", {})

# --------------------------------------------------------------------------------------- replay, disclosure, support
def test_replay_expiry_and_live_vs_recorded(tmp_path):
    L = _ledger(tmp_path); L.register("v", "Europe/London"); L.register("g", "Europe/London")
    _pay(L, "v1", "v", "ticket_vip", 29900); _pay(L, "g1", "g"); L.process_payment("v1", "w"); L.process_payment("g1", "w")
    s = [{"day": 1, "local": "2026-05-04T18:00", "tz": "Europe/London", "minutes": 120, "mode": "recorded"}]
    pol = {"replay_hours": 72}
    assert C.replay_access(L, "v", s, pol, "2026-05-06T00:00Z")[0]
    assert C.replay_access(L, "g", s, pol, "2026-05-06T00:00Z") == (False, "no replay entitlement")
    assert C.replay_access(L, "v", s, pol, "2026-05-08T00:00Z") == (False, "replay expired")
    assert C.replay_access(L, "v", s, {}, "2026-05-06T00:00Z") == (False, "replay window not set by the owner")
    assert C.disclosure_check(s, "Join us live for 3 days")["state"] == "refused"
    assert C.disclosure_check(s, "Day 1 is pre-recorded and shown at 18:00; Q&A is live")["state"] == "ready_for_review"
    assert "Pre-recorded" in C.resolve_sessions(s)["sessions"][0]["disclosure"]

def test_refund_hook_goes_through_refund_triage_and_only_reconciled_removes_access(tmp_path):
    L = _ledger(tmp_path); L.register("cust-9", "Europe/London")
    _pay(L, "ch_9", "cust-9", "ticket_vip", 29900); L.process_payment("ch_9", "w")
    p = C.refund_case_payload("cust-9", "ch_9", "ticket_vip", reason="not for me")
    assert p["scope"] == "customer_event" and p["executed_here"] is False and p["executor_interface"] == RT.EXECUTOR_INTERFACE
    with db.use(tmp_path / "ws.db"):
        db.init()
        RT.bind_charge("customer_event", "ch_9", "cust-9", 29900, "usd", product_ref="ticket_vip")
        case = C.open_refund_case({"username": "boss", "role": "owner"}, p)
    assert case["state"] == "requested"
    assert C.apply_refund_outcome(L, case, "ticket_vip")["removed_from_rooms"] == [] and L.can_enter("cust-9", "vip")[0]
    out = C.apply_refund_outcome(L, dict(case, state="reconciled"), "ticket_vip")
    assert set(out["removed_from_rooms"]) == {"general", "vip"}

# --------------------------------------------------------------------------------------- analysis
def test_cohort_analysis_observed_vs_projection_and_full_cost_roi(tmp_path):
    L = _ledger(tmp_path)
    people = [f"p{i}" for i in range(10)]
    for i, p in enumerate(people):
        L.register(p, "Europe/London"); _pay(L, f"t{i}", p, amount=10000); L.process_payment(f"t{i}", "w")
    _pay(L, "m0", "p0", "main_offer", 200_000, kind="deposit"); L.process_payment("m0", "w")
    _pay(L, "m1", "p1", "main_offer", 1_000_000); L.process_payment("m1", "w")
    _pay(L, "o2", "p2", "oto_templates", 5000); L.process_payment("o2", "w")
    L.revoke("p1", "refunded", ["main_offer"])
    att = [{"person": p, "day": 1, "joined_at": "2026-05-04T17:00Z", "left_at": "2026-05-04T19:00Z"} for p in people]
    att += [{"person": p, "day": 2, "joined_at": "2026-05-05T17:00Z", "left_at": "2026-05-05T19:00Z"} for p in people[:6]]
    att += [{"person": "p0", "day": 2, "joined_at": "2026-05-05T19:30Z", "left_at": "2026-05-05T20:00Z"}]      # rejoin: still one person
    pitch = {"day": 2, "start": "2026-05-05T18:00Z", "end": "2026-05-05T18:50Z"}
    att = [a if not (a["person"] in ("p4", "p5") and a["day"] == 2) else dict(a, left_at="2026-05-05T18:20Z") for a in att]
    r = C.analyse_cohort(att, pitch, L, {"currency": "USD", "ad_cost": 1500, "cogs": 100, "fees": 50, "fixed_opex": 500},
                         projection={"show_rate_pct": 55})
    o = r["observed"]
    assert o["unique_attendance_by_day"] == {1: 10, 2: 6} and o["day_over_day_retention_pct"] == {"1->2": 60.0}
    assert o["pitch_start_count"] == 6 and o["pitch_end_count"] == 4 and o["pitch_retention_pct"] == 66.7
    assert o["main_offer_buyers"] == 2 and o["take_rate_of_pitch_attendees_pct"] == 33.3 and o["refund_rate_pct"] == 50.0
    assert o["oto_take_rate_of_ticket_buyers_pct"] == 10.0
    assert o["cash"] == {"collected_minor": 200_000 + 100_000 + 5000, "receivable_minor": 800_000, "refunded_minor": 1_000_000}
    e = o["economics"]
    assert e["receivables"] == 8000.0 and e["refunds"] == 10000.0 and e["total_costs"] == 2150.0
    assert e["full_cost_roi_pct"] == round(100 * (3050 - 2150) / 2150, 1)
    assert r["projection"]["label"].startswith("projection") and "show_rate_pct" not in o
    empty = C.analyse_cohort([], None, None, None)
    assert empty["observed"]["unique_attendance_by_day"] == "unknown" and empty["observed"]["pitch_retention_pct"] == "unknown"

def test_commission_points_vs_relative_and_source_notes():
    c = C.commission_change(20, 10, 10000)
    assert c["points_change"] == -10 and c["relative_change_pct"] == -50.0 and c["amount_change"] == -1000
    notes = {n["id"]: n for n in C.source_notes()}
    assert "$92.47" in notes["aov_vs_revenue"]["text"]
    assert {"front_end_revenue", "early_bird_weeks", "super_early_bird_price", "unlimited_ad_spend", "deposit"} <= set(notes)
    assert notes["unlimited_ad_spend"]["treatment"].startswith("Refused")

def test_copy_rules():
    assert "guarantee" in C.copy_violations("We guarantee you'll make $10k")
    assert "gambling_crypto" in C.copy_violations("Learn crypto in 3 days")
    assert "fake_counter" in C.copy_violations("1,200 people are already watching")
    assert "planted" in C.copy_violations("we planted questions in the chat")
    assert C.copy_violations("Day 1 starts 18:00 UK. Bring your shortlist.") == []

def test_full_manifest_for_resourced_member(tmp_path):
    for i in (1, 2, 3): (tmp_path / f"d{i}.pdf").write_bytes(b"%PDF DEMO")
    roles = [{"role": r, "name": n, "supplied_by": "owner", "consented": True, "rehearsed_on": "2026-02-10"}
             for r, n in (("host", "Priya Shah"), ("tech", "Tom Reed"), ("support", "Lee Ng"), ("sales", "Ola Ade"))]
    plan = dict(PAID_PLAN, event_start="2026-02-24", phases=PHASES, roles=roles, days=_days(3),
                topic={"name": "First deal", "mini_outcome": "a scored shortlist", "main_offer_link": "programme closes it",
                       "demand_evidence": [{"count": 80, "source": "DEMO survey"}]},
                sessions=[{"day": d, "local": f"2026-02-{23 + d}T18:00", "tz": "Europe/London", "mode": "live"} for d in (1, 2, 3)],
                resources=[{"day": i, "title": f"Day {i}", "path": str(tmp_path / f"d{i}.pdf")} for i in (1, 2, 3)],
                offers={"main": {"name": "Programme", "price": 10000, "terms": "14-day refund window."}},
                replay={"replay_hours": 72}, refund_terms="14 days, full refund", public_copy="Three live days")
    m = C.build_manifest(ADVANCED_PAID, plan, ledger=_ledger(tmp_path))
    assert m["overall"] == "ready_for_review", {k: (v["state"], v["reasons"]) for k, v in m["stages"].items() if v["state"] != "ready_for_review"}
    assert m["outgoing"] and m["approval_required"] and m["spend_approved"] is False and m["evidence"] == "CONTROLLED"
    m2 = C.build_manifest(ADVANCED_PAID, dict(plan, resources=plan["resources"][:2] + [{"day": 3, "title": "x", "path": str(tmp_path / "nope.pdf")}]),
                          ledger=_ledger(tmp_path, "b.db"))
    assert m2["overall"] == "blocked" and m2["stages"]["resources"]["state"] == "blocked"
