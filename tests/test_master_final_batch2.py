"""MASTER_FINAL (20 Nov) batch 2: A15 truncation honesty, A16 reviewers, A17 currency, and the rest of batch 2. No model calls."""
from operator_ai import completeness as C, meaning_guard as MG, output_guard as OG
from operator_ai.roles import core as RC

IG = """Here is your 7-story Instagram sequence.

Story 1 (Text): Most dads quit by week 3.
Story 2 (Poll): Do you train before work?
Story 3 (Text): Here's the fix.
Story 5 (Video): Show the 20-minute session.
Story 6 (Text):

The full Instagram Story Sequence is saved."""

DECK = """## Positioning check (structured)

## Offer structure

## Price
£2,000 for 12 weeks.
"""


# ---- A15 -----------------------------------------------------------------------------------------------------------------------
def test_a15_missing_and_empty_items_give_an_honest_note_not_saved():
    t, miss = C.honest(IG)
    assert miss == ["Story 4", "Story 6", "Story 7"]
    assert "is saved" not in t and "cut short" in t and "Story 6 (Text):" not in t


def test_a15_empty_headings_never_render():
    t, n = C.tidy(DECK)
    assert n == 2 and "Positioning check" not in t and "Offer structure" not in t and "## Price" in t


def test_a15_complete_output_keeps_its_saved_line_and_label_lists():
    full = "Story 1: a\nStory 2: b\nStory 3: c\n\nThe full sequence is saved."
    assert C.honest(full) == (full, [])
    assert C.tidy("Benefits:\n- a\n- b\n") == ("Benefits:\n- a\n- b\n", 0)
    assert C.missing("1. a\n2. b") == [] and C.missing("Day 3: x\nDay 4: y") == []


def test_a15_inline_never_claims_full_saved_for_a_cut_short_deliverable():
    out = RC.inline(IG + "\n" + ("More text here. " * 200), 7, "Instagram story sequence", limit=300)
    assert "the full Instagram story sequence is saved" not in out.lower() and "cut short" in out and "deliverables?id=7" in out
    ok = RC.inline("Story 1: a\nStory 2: b\n" + ("Line of copy.\n" * 300), 8, "sequence", limit=300)
    assert "Preview: open the full deliverable for all 2 parts" in ok and "cut short" not in ok   # fix-all P0-4: a preview is not a cut


def test_a15_guard_drops_empty_sections_on_every_client_path():
    t, _, _ = OG.guard(DECK, None)
    assert "Offer structure" not in t and "£2,000" in t


def test_a15_tone_rule_never_drops_a_step():
    rule = "Your tone: Direct, friendly, no hype"
    assert not MG.is_constraint(rule)
    text = "Positioning check: say who it's for and the result in one line. Offer structure: core programme, then bonuses."
    out, hits = MG.honour(text, [rule])
    assert hits == [] and out == text and "Left out on purpose" not in out
    # a real opt-out still holds
    out2, hits2 = MG.honour("Text every lead the same day.", ["Never text leads"])
    assert hits2 and "Left out on purpose" in out2


# ---- A16 -----------------------------------------------------------------------------------------------------------------------
from operator_ai import review_guard as RG, critique, coaching

DM = "Hey mate, want to buy my coaching? Only 2 spots left, guaranteed results!"
AD = "Busy dads: train 20 minutes a day at home. Book a free call to see if the 12-week plan fits you."


def test_a16_blocked_dm_fails_with_headline_and_no_full_pass():
    r = coaching.review(DM, "dm")
    assert r["score"] <= critique.BLOCK_CAP and not r["passed"] and r["status"] == "blocked"
    assert r["blocked"].startswith("Blocked: ") and "guarantee" in r["blocked"]
    assert sum(x["pass"] for x in r["rules"]) < len(r["rules"])          # never "6 of 6 pass"


def test_a16_score_is_the_documented_formula_and_clean_draft_is_not_capped():
    s = critique.score(AD, "ad")
    total = sum(x["weight"] for x in s["rules"]); got = sum(x["weight"] for x in s["rules"] if x["pass"])
    assert s["blocked"] is None and s["score"] == (round(100 * got / total) if total else 100) and "formula" in s


def test_a16_no_scarcity_finding_for_an_ad_without_scarcity():
    issue = "Uses hype language and a false scarcity close. Right? Lead with the 20-minute promise."
    out = RG.clean_finding(issue, AD)
    assert "scarcity" not in out and "Right?" not in out and "20-minute" in out
    assert "scarcity" in RG.clean_finding("Uses a false scarcity close.", DM)      # present in the DM -> kept


def test_a16_findings_need_a_quoted_span_from_the_draft():
    out = RG.clean_review({"criteria": [{"quote": "Only 3 places left this week", "issue": "Uses fake urgency.", "fix": "Cut it."},
                                        {"quote": "train 20 minutes a day", "issue": "Good hook.", "fix": "Keep it."}]}, AD)
    a, b = out["criteria"]
    assert a["quote"] == "" and "urgency" not in a["issue"] and b["quote"] == "train 20 minutes a day"


def test_a16_rewrites_have_no_placeholders_or_invented_scenarios():
    fix = ("[Insert a real, verifiable result or mechanism here]. You've tried quick apps and weekend bursts. "
           "You grind through meetings, come home wrecked. Book here: [Booking Link]")
    out = RG.clean_rewrite(fix, AD, {})
    assert "[" not in out and "_(add" not in out and "your booking link" in out   # retest 29b01706 #4: plain words, no visible slot
    assert "quick apps and weekend bursts" not in out and "come home wrecked" not in out
    assert "https://cal.example/dad" in RG.clean_rewrite("Book: [Booking Link]", AD, {"booking_link": "https://cal.example/dad"})


def test_a16_members_own_lines_survive_the_rewrite_guard():
    own = "I lost 20kg in 2019 after my second kid."
    assert "20kg" in RG.clean_rewrite("Open with: " + own, own, {})


# ---- A17 -----------------------------------------------------------------------------------------------------------------------
def test_a17_typed_dollars_are_stored_as_usd_and_shown_as_dollars():
    from tests.test_v2 import client
    from operator_ai import workers as W
    client("owner")
    p = W.put_profile("a17_member", {"price": "$2,000", "offer": "12-week dad fitness"}, "a17_member")
    assert p["data"]["price"] == 2000 and p["data"]["currency"] == "USD"
    assert W.money(p["data"], p["data"]["price"]) == "$2,000"
    q = W.put_profile("a17_b", {"price": "£2k"}, "a17_b")["data"]
    assert q["price"] == 2000 and q["currency"] == "GBP"
    r = W.put_profile("a17_c", {"price": "2000"}, "a17_c")["data"]
    assert r["price"] == 2000 and not r.get("currency") and W.money(r, 2000) == "2,000"   # no symbol assumed
    # an explicit currency choice wins over the symbol
    assert W.put_profile("a17_d", {"price": "$900", "currency": "AUD"}, "a17_d")["data"]["currency"] == "AUD"


def test_a17_rewrite_never_translates_the_members_currency():
    src = "The programme is $2,000 for 12 weeks."
    out = RG.clean_rewrite("It's two thousand pounds for twelve weeks, or £2,000 in full.", src, {})
    assert "pounds" not in out and "£2,000" not in out and out.count("$2,000") == 2


def test_a17_budget_ask_uses_the_profile_currency_not_a_letter_or_pounds():
    from operator_ai import convo_audit as CA
    t = CA.budget_ask({"offer": "Dad Fit", "price": 2000, "currency": "USD"})
    assert "$2,000" in t and "U2,000" not in t and "£" not in t
    assert "£" not in CA.budget_ask({"offer": "Dad Fit", "price": 2000})


def test_a17_coach_prompt_forbids_assuming_a_country():
    import inspect
    from operator_ai.agents import coach
    src = inspect.getsource(coach)
    assert "never assume which country" in src and "(UK advertising rules and Meta" not in src


# ---- A7 ------------------------------------------------------------------------------------------------------------------------
def test_a7_connections_copy_names_no_voice_or_mail_provider():
    import json, re
    from operator_ai import connections as CN
    payload = json.dumps(CN.status())
    assert not re.search(r"Deepgram|ElevenLabs|the voice service or the voice service|Mail provider", payload), payload[:300]
    assert "Your speech service account" in payload


# ---- A19 -----------------------------------------------------------------------------------------------------------------------
def test_a19_add_lead_and_csv_import_preview_dedupe_round_trip():
    from tests.test_v2 import client
    c = client("owner")
    r = c.post("/api/leads", json={"name": "Test Lead", "email": "lead1@example.invalid", "source": "verifier"})
    assert r.status_code == 200 and r.json()["sent"] == 0
    csv = "name,email,phone\nTest Lead,lead1@example.invalid,\nSam Lee,sam.a19@example.invalid,0700\nSam Again,sam.a19@example.invalid,\n,,\nNo Email,,"
    pv = c.post("/api/leads/import", json={"csv": csv, "dry_run": True}).json()
    skips = {x["email"] or x["name"]: x["skip"] for x in pv["preview"]}
    assert pv["will_add"] == 2 and skips["lead1@example.invalid"] == "already a lead" and pv["sent"] == 0
    assert any(x["skip"] == "repeated in this file" for x in pv["preview"])
    before = c.get("/api/leads?limit=200").json()["total"]
    done = c.post("/api/leads/import", json={"csv": csv, "dry_run": False}).json()
    assert done["added"] == 2 and c.get("/api/leads?limit=200").json()["total"] == before + 2
    assert c.post("/api/leads/import", json={"csv": csv, "dry_run": False}).json()["added"] == 0   # idempotent: all dupes now


def test_a19_qualify_stores_answers_and_propose_time_is_a_pending_draft_not_a_send():
    import json
    from tests.test_v2 import client
    from operator_ai import db
    c = client("owner")
    lid = c.post("/api/leads", json={"name": "Test Lead", "email": "lead.q@example.invalid"}).json()["lead"]["id"]
    assert [q["key"] for q in c.get("/api/leads/qualify/questions").json()["questions"]][:2] == ["business", "revenue"]
    r = c.post(f"/api/leads/{lid}/qualify", json={"answers": {"revenue": "12k", "capital": "yes", "timeline": "now", "decision": "yes",
                                                              "bottleneck": "not enough booked calls each week"}}).json()
    assert r["status"] == "qualified" and r["tier"] == "hot" and r["sent"] == 0
    row = db.q("SELECT * FROM leads WHERE id=?", (lid,), one=True)
    assert row["status"] == "qualified" and json.loads(row["answers"])["qualification"]["answers"]["capital"] == "yes"
    half = c.post(f"/api/leads/{lid}/qualify", json={"answers": {"bottleneck": "unsure"}}).json()
    assert half["status"] == "not_yet" and set(half["ask_next"]) == {"revenue", "capital", "timeline", "decision"}
    assert c.post(f"/api/leads/{lid}/qualify", json={"answers": {}}).status_code == 400
    sends = db.q("SELECT COUNT(*) n FROM queue WHERE status='sent'", one=True)["n"]
    p = c.post(f"/api/leads/{lid}/propose-time", json={"slots": ["2030-01-08T15:00:00+00:00", "2030-01-09T10:00:00+00:00"], "minutes": 30}).json()
    assert p["sent"] is False and p["booked"] is False and p["draft"]["status"] in ("pending", "waiting", "new")
    item = db.q("SELECT * FROM queue WHERE id=?", (p["draft"]["id"],), one=True)
    meta = json.loads(item["meta"]) if isinstance(item["meta"], str) else item["meta"]
    assert meta["booking"]["start"] == "2030-01-08T15:00:00+00:00" and item["recipient"] == "lead.q@example.invalid"
    assert "Wed 09 Jan 2030 10:00 UTC" in item["body"] and db.q("SELECT COUNT(*) n FROM queue WHERE status='sent'", one=True)["n"] == sends
    assert c.post(f"/api/leads/{lid}/propose-time", json={"slots": ["2020-01-01T10:00:00+00:00"]}).status_code == 400
    assert c.post(f"/api/leads/{lid}/propose-time", json={"slots": ["2030-01-01T10:00:00"]}).status_code == 400   # no time zone


def test_a19_name_guard_ignores_test_names_and_the_product_name_but_holds_real_names():
    from operator_ai import guardrails as G
    # the CRM change is internal (transactional), so the product name in its note doesn't hold it; prospect mail still is held
    assert not G.check_item({"transactional": True, "prospect_facing": False}, "GHL create contact", "New lead from MBang AI: Test Lead lead1@example.invalid")["blocked"]
    assert G.check("Test Lead, Dad, Lead", prospect=True)["flags"] == []
    rules = {f["rule"] for f in G.check("Taught by Jeremy Haynes and M Bang", prospect=False)["flags"]}
    assert {"named third party", "course provider personal name"} <= rules


def test_a19_crm_queue_row_shows_the_full_recipient(monkeypatch):
    from tests.test_v2 import client
    from operator_ai import db
    from operator_ai.adapters import ghl
    client("owner")
    q = ghl.propose("create_contact", {"first": "Test", "last": "Lead", "email": "lead1@example.invalid"}, "owner", "New lead from MBang AI")
    row = db.q("SELECT * FROM queue WHERE id=?", (q["queue_id"],), one=True)
    assert row["recipient"] == "Test Lead <lead1@example.invalid>"


# ---- A20 -----------------------------------------------------------------------------------------------------------------------
def test_a20_one_price_list_for_what_is_left():
    from operator_ai import credits as CR, price_book as PB
    costs = CR.action_costs()
    assert costs["coach_answer"]["credits"] == CR.answer_cost()
    assert PB.outcomes(250, costs=costs)["coaching_answers"] == int(250 // CR.answer_cost())


def test_a20_every_ledger_row_is_labelled():
    from operator_ai import credits as CR
    assert CR.row_label({"ref": "tokens", "kind": "debit", "amount": -3, "detail": "887 tokens"}) == "AI answer"
    assert CR.row_label({"ref": "", "kind": "debit", "amount": -3, "detail": "887 tokens"}) == "AI work"
    assert CR.row_label({"ref": "x", "kind": "debit", "amount": -5, "detail": "1 webinar build"}) == "Webinar build"


def test_a20_no_run_out_estimate_without_three_days_of_history():
    import inspect
    from operator_ai import office
    src = inspect.getsource(office.usage_breakdown)
    assert "too_early" in src and "< 3" in src and "Too early to estimate" in src


def test_a20_credits_cap_is_explained():
    from operator_ai import autonomy
    lim = autonomy.limits()
    assert lim["credits_cap_why"] and isinstance(lim["credits_cap"], int)


# ---- A22 / A24 -----------------------------------------------------------------------------------------------------------------
def test_a22_greeting_uses_the_first_name_never_the_last_word():
    from operator_ai import office
    assert office.given_name({"display": "Test Dad"}) == "Test"
    assert office.given_name({"display": "TEST FitLife Owner"}) == "FitLife" and office.given_name({"display": "TEST"}) == "there"


def test_a24_checkin_reply_quotes_the_submitted_numbers_and_the_submit_date(monkeypatch):
    import datetime as dt
    from operator_ai import member_journey as MJ, db
    from tests.test_v2 import client; client("owner"); MJ._init()
    user = "a24_member"
    db.x("DELETE FROM member_checkins WHERE username=?", (user,))
    monkeypatch.setattr(MJ, "targets", lambda u, p=None: {"targets": {"outreach": 50, "booked": 4}, "label": "t"})
    monkeypatch.setattr(MJ, "next_action", lambda u, p=None: {"domain": "setup", "action": "Run the offer session and save it to your profile"})
    MJ.checkin(user, {"outreach": 20, "booked": 2, "shown": 1})
    r = MJ.respond(user)
    assert "20 outreach (target 50)" in r["note"] and "2 calls booked (target 4)" in r["note"]
    assert r["note"].startswith("Logged for the week of ") and "Separately" in r["note"]
    today = dt.datetime.now(MJ._tz()).date()
    assert r["submitted"] == f"{today.day} {today.strftime('%b')}"


# ---- B12 / C11 / C12 / D4 / D8 / B16 ---------------------------------------------------------------------------------------------
def test_d8_owner_ai_health_route_resolves_status_and_model():
    from tests.test_v2 import client
    j = client("owner").get("/api/owner/ai-health").json()
    assert j["ai"]["label"] and "model" not in j and j["llm"] in ("available", "unavailable")   # c87 P2-3: no model id on any page
    assert client("student").get("/api/owner/ai-health").status_code in (401, 403)


def test_b12_recent_questions_include_the_askers_own_runs():
    from tests.test_v2 import client
    from operator_ai import db
    c = client("owner")
    db.x("INSERT INTO runs(agent,title,status,input,trace,started,subject) VALUES('coach','Coach: b12 own question','done','{}','[]',?,?)", (9e9, c.get("/api/me").json()["user"]["username"]))
    assert any(r["title"] == "Coach: b12 own question" for r in c.get("/api/runs?agent=coach&students=1&limit=40").json())


def test_c11_c12_d4_ui_copy():
    import pathlib
    W = pathlib.Path("web/src/views")
    d = (W / "Diagnostic.tsx").read_text(encoding="utf-8")
    assert "useEffect(() => { loadDemo(); }" not in d and 'api<Input>("/api/diagnostic/demo").then' in d
    assert "(DEMO)" not in (W / "Calls.tsx").read_text(encoding="utf-8").split("Practice example")[0][-200:]
    assert "Practice example (not your data)" in (W / "Reviewer.tsx").read_text(encoding="utf-8")
    assert "($, demo)" not in (W / "Fulfilment.tsx").read_text(encoding="utf-8")


def test_b16_e2e_sha_falls_back_without_git(monkeypatch):
    import importlib.util, subprocess
    spec = importlib.util.spec_from_file_location("e2e_full", "scripts/e2e_full_system.py"); m = importlib.util.module_from_spec(spec); spec.loader.exec_module(m)
    def boom(*a, **k): raise FileNotFoundError("git")
    monkeypatch.setattr(m.subprocess, "run", boom); monkeypatch.setenv("RENDER_GIT_COMMIT", "29b017061233")
    assert m.code_sha() == "29b01706"
