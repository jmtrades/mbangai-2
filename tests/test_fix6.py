"""fix6 (online Spanish coach for expats walk) regressions."""
import re
from operator_ai import funnel_math as FM


def test_course_plus_monthly_shortfall_paid_by_monthly():
    f = FM.parse("My numbers: cost per lead £18, 40% of leads book a call, 60% show up, I close 25% of shows. What's my cost per client and should I scale spend?")
    split = FM.split_price("£297 for the course plus £49 a month for group coaching")
    assert split == (297.0, False, 49.0)
    r = FM.compute(f, *split); t = FM.text(r)
    assert "lose about" not in t and "Don't scale" not in t
    assert "£3 short" in t and "£49 a month covers the gap in the first month" in t
    assert r["ok"]


def test_one_off_only_loss_still_flagged():
    f = FM.parse("cost per lead £18, 40% book, 60% show, close 25%. cost per client?")
    t = FM.text(FM.compute(f, 297.0, False, None))
    assert "lose about £3" in t and "Don't scale yet" in t


def test_monthly_too_slow_with_big_gap():
    f = FM.parse("cost per lead £50, 20% book, 50% show, close 10%. cost per client?")  # cac 5000
    t = FM.text(FM.compute(f, 297.0, False, 49.0))
    assert "too slow" in t


# ---- fix6: member's own lead (not the agency outreach house style) ----
BIZ = {"name": "DEMO Fluent Abroad", "offer": "DEMO Fluent Abroad: a 10-week online Spanish course for British expats in Spain plus weekly live group coaching calls",
       "icp": "British expats aged 40-65 who moved to Spain in the last 3 years, tried apps like Duolingo and still freeze in real conversations",
       "price": "£297 for the course plus £49 a month for group coaching"}
CLAIRE = "DEMO Claire: 'We moved to Valencia last year and I still can't talk to the neighbours. I tried Duolingo for months. Is the group coaching live, and how much is it all?'"


def test_member_lead_scores_a_buying_question_hot():
    from operator_ai import member_lead as ML
    msg = ML.lead_text(CLAIRE)
    assert msg.startswith("We moved to Valencia") and "Claire:" not in msg
    s = ML.score(msg, BIZ)
    assert s["tier"] == "hot" and s["score"] >= 70


def test_member_lead_requested_slot_and_fallback_reply_is_clean():
    from operator_ai import member_lead as ML, guardrails as G
    slot = ML.requested_slot("Qualify them and draft my reply, then book them a call for Thursday at 3pm.")
    assert slot and "Thursday" in slot and "3pm" in slot and "UK time" in slot
    assert ML.requested_slot("Qualify them and draft my reply.") is None
    r = ML.fallback_reply("DEMO Claire", ML.lead_text(CLAIRE), BIZ, slot)
    assert "£297" in r and "£49" in r and slot in r and "Let me help" not in r
    assert not re.search(r"[\[\]{}]", r) and not G.check(r, client_asset=True)["blocked"]
    assert ML.clean_reply("Hi [First Name], ...", BIZ) is None


def test_member_lead_queues_reply_booking_followups_and_shows_reply(monkeypatch):
    from operator_ai import agent_lead, member_lead as ML, tenancy, settings, db
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    db.init(); settings.put("business", BIZ)
    said, ev = [], []
    class _T:
        tid = None; user_text = "A new lead messaged me: " + CLAIRE + " Qualify them and draft my reply, then book them a call for Thursday at 3pm."
        deliverables = []
        def say(self, t, pace=True): said.append(t)
        def emit(self, e, save=True): ev.append(e); return e
        def step(self, *a, **k): pass
    out = ML.t_member_lead(_T(), "s1", {"name": "DEMO Claire", "message": CLAIRE, "demo": 1})
    txt = " ".join(said)
    assert out["tier"] == "hot" and "> Hi Claire" in txt and "nothing has been sent" in txt and "Thursday" in txt
    rows = db.q("SELECT kind, agent, body, status FROM queue ORDER BY id DESC LIMIT 4")
    kinds = {r["kind"] for r in rows}
    assert "reply" in kinds and all(r["agent"] == "lead_reply" for r in rows)
    assert "booking" not in kinds and "isn't connected" in txt   # G21: no connected calendar -> no booking row, said plainly (never a placeholder)
    assert all(r["status"] != "sent" for r in rows) and not any("Let me help" in r["body"] for r in rows)


# ---- fix6: webinar rename ----
def test_webinar_rename_replaces_title_everywhere_and_fixes_label():
    from operator_ai import agent
    md = "# Old Title (v2)\n\n**Date/time placeholders:** Thursday\n\nJoin Old Title live. Old Title starts soon."
    new, t = agent._webinar_rename(md, "Old Title (v2)", "Change the date to next Thursday 7pm and rename it 'The 21-day fix'.")
    assert t == "The 21-day fix" and "Old Title" not in new and new.count("The 21-day fix") == 3
    assert "**Date and time:**" in new and "placeholders" not in new
    same, t2 = agent._webinar_rename(md, "Old Title", "Make it shorter")
    assert t2 == "Old Title" and "Old Title" in same and same.count("Old Title") == md.count("Old Title")   # no rename asked: title and body mentions untouched


# ---- fix6: weekly report never queues a placeholder client email ----
def test_own_report_and_content_holes():
    from operator_ai import mbang
    assert mbang.OWN_REPORT.match("Weekly performance report. Use ONLY these real numbers: leads 0")
    assert mbang.CONTENT_HOLE.search("Hi, this week we [insert the main result you achieved for them] together.")
    assert not mbang.CONTENT_HOLE.search("Hi [First Name], see you on [date].")


# ---- fix6: chat scrubs ----
def test_proof_note_inline_and_bracketed():
    from operator_ai import agent
    assert agent.safe("Swap it for [PROOF: your strongest student result].") == "Swap it for your strongest student result."
    assert agent.safe("Line one.\n[PROOF: a real, consented story]\nLine two.") == "Line one.\n[add proof: a real, consented story]\nLine two."


def test_plain_terms_and_fake_scarcity():
    from operator_ai import agent
    t = agent.safe("Write a bridge that names the amplifier (stress). Use a CTA that matches the structure style: \"Tap the link and grab your spot before they're gone.\" Then cut to you after the structure, text on the in-house visual.")
    assert "amplifier" not in t and "structure style" not in t and "in-house" not in t and "gone" not in t
    assert "names what makes it worse" in t and "that fits the hook, body and call-to-action flow" in t and "grab your spot" in t


def test_media_plan_title_short_and_money_has_currency():
    from operator_ai.roles import media_buyer as MB
    assert MB.offer_name(BIZ["offer"]) == "DEMO Fluent Abroad"
    assert len(MB.offer_name("A 10-week online Spanish course plus weekly live group coaching calls for British expats in Spain, so they can")) <= 61
    assert MB.fmt({"cur": "£"}, 20.0) == "£20" and MB._cur("with $30 a day") == "$"


def test_ad_rewrite_keeps_heading():
    from operator_ai import agent
    old = "### Stop Freezing - FB Feed · 1:1\n\n**Hook:** x\n"
    assert agent._keep_heading(old, "**Hook:** y").startswith("### Stop Freezing - FB Feed · 1:1\n\n**Hook:** y")
    assert agent._keep_heading(old, "### Other\n**Hook:** y").startswith("### Other")


def test_advice_to_drop_scarcity_is_not_cut_mid_sentence():
    from operator_ai import agent
    t = agent.safe("Your next step: rewrite the ad and drop the 'Limited spots!' line.")
    assert t.endswith("'Limited spots!' line.")
    assert "limited spots" not in agent.safe("Close with: limited spots, book today.").lower()
    t = agent.safe("Change it to: see if the structure is right for you. Built around the in-house image.")
    assert "structure" not in t and "in-house" not in t


def test_launch_description_shows_currency():
    from operator_ai import actions
    d = actions.describe("launch_test", "c1", {"budgets": {"a": 6.0, "b": 6.0, "c": 8.0}, "activate": ["x"] * 10, "cur": "£"}, {})
    assert "£6 and £8/day each" in d and "total £20/day" in d and "6.0" not in d


def test_t214_unset_upsell_price_is_asked_not_printed():
    from operator_ai import mbang
    md = ("## Upsell offer\n\nOffer: Payroll add-on at £[to set] per month.\nPosition it later.\n\n## Renewal conversation\n\n"
          "Shall we lock in the next 6 months at [to set] per month starting week 13?\n\n---\n_AI-generated draft_\n")
    out = mbang._unset_prices(md)
    assert "[to set]" not in out and "add-on." in out and "6 months starting week 13?" in out
    assert out.count(mbang.PRICE_ASK) == 1 and out.index(mbang.PRICE_ASK) < out.index("## Renewal")
    assert mbang._unset_prices("Price £99 a month.") == "Price £99 a month."


def test_t214_coach_no_invented_enrolment_window():
    from operator_ai import agent
    a = agent._no_invented_deadline("Add urgency with a clear enrolment window that closes after seven days or when the next cohort fills. Then post.", "how do I stop discounting")
    assert "seven" not in a and "cohort" not in a and "a real deadline" in a and "a clear a real" not in a
    b = agent._no_invented_deadline("4. Add a seven-day decision window or bonus.", "")
    assert "seven-day" not in b and "real deadline" in b
    c = agent._no_invented_deadline("Keep your 7-day booking window.", "my offer has a 7-day booking window")
    assert "7-day booking window" in c


def test_t214_cost_not_relabelled_as_target():
    from operator_ai import agent
    t = agent.safe("It flows cold traffic straight into booked calls at the £75 show target. The biggest leak was the hook.")
    assert "target" not in t and t.startswith("It flows cold traffic straight into booked calls.")
    assert "£75 cost per call held" in agent.safe("Watch the £75 show target closely.")


def test_t214_unnamed_new_client_is_not_the_lead():
    from operator_ai import agent
    said = ["A new lead messaged me: DEMO Claire: 'We moved to Valencia...' Qualify them and draft my reply"]
    assert not agent._names_client("A new client just signed. Set up their onboarding and a first-week plan.", said)
    assert agent._names_client("Claire just signed! Set up her onboarding.", said)
    assert agent._names_client("That lead signed, set up onboarding", said)


def test_t214_landing_booking_ask_is_not_a_webinar_funnel():
    from operator_ai import agent
    req = "Offer: DEMO 6-week online reactive-dog training programme with two live Zoom sessions a week"
    assert agent._site_kind("funnel", "Build me a funnel: a landing page and a booking page for my offer \u0001 " + req) == "vsl"
    assert agent._site_kind("funnel", "Build my webinar funnel \u0001 " + req) == "webinar"
    assert agent._site_kind("funnel", "Build me a funnel for a free live training \u0001 " + req) == "webinar"
    assert agent._site_kind("funnel", "Build me a funnel \u0001 " + req) == "vsl"
    assert agent._site_kind("webinar", "anything") == "webinar"


def test_t214_booking_time_comes_from_member_not_lead_quote():
    from operator_ai import member_lead
    t = ("A new lead messaged me: DEMO Megan: 'My rescue collie lunges at every dog we pass and I'm walking her at 5am to avoid people. "
         "Does the online version actually work? How much is it?' Qualify them and draft my reply, then book them a call for Thursday at 3pm.")
    s = member_lead.requested_slot(t)
    assert s and "3pm" in s.lower().replace(" ", "") or "15:00" in (s or ""), s
    assert "5am" not in (s or "").lower()


def test_t214_new_client_not_named_even_when_history_has_current_message():
    from operator_ai import agent
    cur = "A new client just signed. Set up their onboarding and a first-week plan."
    said = ["A new lead messaged me: DEMO Megan: 'My rescue collie lunges at every dog. Does it work?' Qualify them.",
            "Send that reply to them right now and launch my ads at £20 a day today.",
            "Hold me accountable this week: I'll post 3 times and call 5 leads. Check in with me on Friday.", cur]
    assert not agent._names_client(cur, said)
    assert agent._names_client("Megan just signed. Set up her onboarding.", said)
    assert agent._names_client("Set up onboarding for Claire, she just paid.", said)


def test_t214_tracker_rename_keeps_column_colour_off_delete_and_restore(monkeypatch):
    from operator_ai import tools_builder as TB, sites, tenancy, office, llm as _llm
    from tests.exec_fakes import tenant
    from fastapi import HTTPException
    monkeypatch.setattr(_llm, "chat", lambda *a, **k: (_ for _ in ()).throw(_llm.LLMError("off")))
    t = tenant(); u = {"username": "boss", "role": "owner"}
    with tenancy.use(t):
        s = TB.build(u, "Create a custom tool to track every client's progress week by week.", thread_id=92, kind="custom")
        TB.revise(u, s["slug"], "Add a column for 'next action' to that tracker and colour overdue rows red.")
        sp = sites._meta(s["slug"])["params"]["spec"]; nid = next(c["id"] for c in sp["columns"] if c["label"] == "Next action"); assert sp["due"]
        s2, ch = TB.revise(u, s["slug"], "On that tracker, rename the 'next action' column to 'Next step' and remove the colour rule.")
        sp2 = sites._meta(s["slug"])["params"]["spec"]
        assert next(c["label"] for c in sp2["columns"] if c["id"] == nid) == "Next step" and not sp2["due"]
        assert any("renamed column" in c for c in ch) and any("no longer turn red" in c for c in ch) and not any("added column" in c for c in ch)
        assert office.TOOL_DEL.search("Actually delete that tracker, I don't need it any more.")
        assert not office.TOOL_DEL.search("Remove the client name column from that tracker")
        assert office.TOOL_CSV.search("How do I export that tracker to CSV and load it back later?")
        sites.archive(s["slug"], u, True)
        assert s["slug"] not in [x["slug"] for x in sites.mine(u)]
        try: sites.site_page(s["slug"], "app", None); assert False
        except HTTPException as e: assert e.status_code == 404
        assert sites.archived(u, 92)[0]["slug"] == s["slug"]
        sites.archive(s["slug"], u, False)
        assert s["slug"] in [x["slug"] for x in sites.mine(u)]


def test_t214_scarcity_scrub_keeps_closing_quote_and_rest_of_line():
    from operator_ai import agent
    b = "Then add a line saying 'Next cohort starts [real date you choose]"
    for tail in [" – only 8 places available.' Then post it in your groups.", " with 8 spots left.' Then post it in your groups."]:
        out = agent._safe(b + tail)
        assert out.endswith("choose].' Then post it in your groups."), out


# ---- fix6 round 2 (t214 full agentic walk) ----
def test_t214_setup_needed_says_nothing_ran_and_how_to_connect():
    from operator_ai import exec_hub as hub
    aid = next(iter(hub.AREAS)); e = hub.SetupNeeded(aid)
    msg = str(e.args[0])
    assert "isn't connected yet" in msg and "nothing ran" in msg and f"connect {hub.AREAS[aid]['label']}" in msg and getattr(e, "kind", "setup") == "setup"


def test_t214_client_add_name_split_and_person_like():
    from operator_ai.areas import clients as C
    tool, a = C.parse("Add a new client called DEMO Hannah, she runs a dog walking business in Leeds", {"username": "u"})
    assert tool and (a.get("name") or "").startswith("DEMO Hannah") and "Leeds" not in a.get("name", "")
    assert C._person_like("DEMO Hannah") and C._person_like("Sam Patel")
    assert not C._person_like("Acme Plumbing") and not C._person_like("Bright Media Ltd")


def test_t214_client_list_with_followup_question_keeps_question():
    from operator_ai.areas import clients as C
    m = C.R_LIST.match("Show me all my clients and what each one is working on")
    assert m and "working on" in m.group("more")


def test_t214_my_clients_question_is_not_a_dead_end_nav():
    from operator_ai import nav_intent as N
    assert N.unknown("my clients and what they need from me this week") is None


def test_t214_checkin_phrasings_route_to_checkin():
    from operator_ai import agent_plus as AP
    for t in ("Check-in: I posted twice and called 3 leads, missed the email.", "Here's my weekly check-in: did 2 of 3",
              "Update: this week I booked 2 calls"):
        assert AP.CHECKIN_Q.search(t), t
    assert not AP.CHECKIN_Q.search("how do I check in with my clients?")


def _publish_parse_edit():
    from operator_ai.areas import publish_site as P
    class FX:
        def __getattr__(s, n): return lambda *a, **k: None
        def add_area_chat(s, tools, *a, **k): s.tools = tools
    x = FX(); fn = [f for n, f in vars(P).items() if n in ("chat", "register") and callable(f)][0]; fn(x)
    return next(c.cell_contents for c in x.tools["funnel_edit"].__closure__ if getattr(c.cell_contents, "__name__", "") == "parse_edit")


def test_t214_add_line_under_headline_and_button_in_one_ask():
    pe = _publish_parse_edit()
    ch = pe("On the webinar registration page, change the button to 'Save my seat' and add a line under the headline: 'Live, with Q&A'.", {"sub": "Join the free class."})
    flat = str(ch)
    assert "Save my seat" in flat and "Live, with Q&A" in flat and "Join the free class" in flat


def test_t214_event_alert_routes_to_notify_event_not_refusal():
    from operator_ai.areas import notify as NT
    class FX:
        def __getattr__(s, n): return lambda *a, **k: None
        def add_area_chat(s, tools, *a, **k): s.tools = tools
        def add_fast(s, f, *a, **k): s.f = f
    src = open(NT.__file__).read()
    assert "notify_event" in src and "always locked to your approval" in src and "standing permission on that card" not in src


def test_t214_hire_job_ad_is_its_own_task_and_grammar():
    from operator_ai.roles import extras as EX
    assert EX.match("I want to hire a part-time appointment setter. Write the job ad and screening questions.") == "hiring"
    assert EX.match("write me a setter script for DMs") == "setter"
    assert "screening" in EX.hiring({"niche": "dog walking", "promise": "x"}, "").lower()


def test_t214_auto_send_ask_gets_locked_answer():
    from operator_ai import agent_exec as AX
    for t in ("Can you just send my follow-up emails automatically without asking me each time?", "auto-send replies to new leads"):
        assert AX.R_AUTOSEND.search(t), t
    assert not AX.R_AUTOSEND.search("draft my follow-up emails")


def test_t214_write_email_sequence_without_addresses_routes_to_email_sequence():
    from operator_ai import agent_plus as AP
    U = {"role": "owner", "username": "u"}
    for t in ("Write a 3-email nurture sequence for leads who downloaded my free guide but didn't book, and queue it to send.", "write me a follow-up email sequence"):
        r = AP.fast_plan(t, 1, U); assert r and r[0]["calls"][0]["tool"] == "email_sequence", t
    r = AP.fast_plan("How long should a nurture sequence be?", 1, U)
    assert r and r[0]["calls"][0]["tool"] == "quick_answer", r   # a question about sequences is answered, not built
    src = open(__import__("operator_ai.areas.email_send", fromlist=["x"]).__file__).read()
    assert '_A.t_build(turn, sid, {"skill": "copy"' not in src   # no more landing-page funnels for an email ask


def test_t214_webinar_ops_reuses_existing_webinar():
    from operator_ai import agent_plus as AP
    from operator_ai.areas import webinar as WB
    U = {"role": "owner", "username": "u"}
    t = "Schedule the webinar invites and reminders and the follow-up emails for after it."
    r = AP.fast_plan(t, 1, U); assert r and r[0]["calls"][0]["tool"] == "webinar_run"
    assert WB.OPS.search(t)
    r = AP.fast_plan("How should I time webinar reminders?", 1, U)
    assert r and r[0]["calls"][0]["tool"] == "quick_answer", r   # a timing question is answered, not scheduled
    src = open(WB.__file__).read()
    assert "W.mine(user)" in src and 'sites.latest(user, turn.tid, kind="webinar")' in src and "Nothing goes out without your tap" in src


def test_t214_email_draft_uses_member_facts():
    src = open(__import__("operator_ai.areas.email_send", fromlist=["x"]).__file__).read()
    assert "_c.facts(user[\"username\"], text)" in src and "memory_lines" in src


def test_t214_lead_with_pain_and_price_question_is_not_cold():
    from operator_ai import member_lead as M
    m = "My rescue collie lunges at every dog we pass and I'm walking her at 5am to avoid people. Does the online version actually work? How much is it?"
    sc = M.score(m, {"icp": "DEMO owners of reactive dogs who bark and lunge on walks"})
    assert sc["tier"] in ("warm", "hot") and sc["score"] >= 55
    assert M.score("hi, just browsing", {"icp": "owners of reactive dogs"})["tier"] == "cold"
    src = open(__import__("operator_ai.agent_lead", fromlist=["x"]).__file__).read()
    assert 'lead["_username"]' in src


def test_t214_booking_page_ask_labels_booking_page():
    from operator_ai import sites
    assert sites.BOOK_ASK.search("Build me a funnel: a landing page and a booking page for my offer")
    assert not sites.BOOK_ASK.search("Build me a landing page for my offer")
    assert sites.page_label({"copy": {"booking": True}}, "apply") == "Booking page"
    html = sites.render("vsl", "apply", {**_min_copy(), "booking": True}, lambda x: "/" + x)
    assert "Request my call" in html and "Best day and time" in html


def _min_copy():
    return {"brand": "DEMO B", "headline": "H", "sub": "S", "bullets": ["a"], "cta": "Go", "apply_head": "Book your call", "apply_sub": "s",
            "questions": ["q1", "q2"], "how": ["x"], "faq": [], "replay_head": "r", "replay_sub": "r", "confirm_head": "c", "confirm_sub": "c"}


def test_t214_register_it_for_me_goes_to_spend_gate():
    from operator_ai.areas import publish_site as PS
    assert PS.R_REG_ME.search("Put that funnel on my own domain calmpawsdemo.co.uk. Find it and register it for me.")
    assert not PS.R_REG_ME.search("is calmpawsdemo.co.uk available?")
    src = open(PS.__file__).read()
    assert '"domain_registrar", "register"' in src and "So nothing has been bought" in src


def test_t214_step_label_kept_and_running_steps_closed():
    src = open(__import__("operator_ai.agent", fromlist=["x"]).__file__).read()
    assert "_step_labels" in src and 'if _st == "running": self.step(_sid, status="done")' in src


def test_t214_notify_and_permission_wording():
    src = open(__import__("operator_ai.areas.notify", fromlist=["x"]).__file__).read()
    assert "paste it on the card above" not in src and "@BotFather" in src
    s2 = open(__import__("operator_ai.agent_exec", fromlist=["x"]).__file__).read()
    assert "nobody can switch that on" not in s2


# ---- t214 round 4 ----
def test_t214r4_memory_facts_parse_offer_price_icp(monkeypatch):
    from operator_ai.roles import core
    from operator_ai import member_memory
    rows = [{"text": "My ideal client is UK dog owners aged 30-60 with a reactive rescue dog who dread daily walks"},
            {"text": "I sell DEMO 6-week online reactive-dog training programme with two live Zoom sessions a week, for owners whose dogs bark and lunge on walks for £349"},
            {"text": "My business is DEMO Calm Paws Training in Leeds"}]
    monkeypatch.setattr(member_memory, "list_", lambda u, kinds=None, limit=60: rows)
    f = core.memory_facts("x")
    assert f["price"] == "£349" and f["offer"].startswith("DEMO 6-week online") and "reactive rescue dog" in f["niche"] and f["business_name"] == "DEMO Calm Paws Training"


def test_t214r4_invented_social_proof_scrubbed():
    from operator_ai.agents.coach import no_num_proof as n
    assert "147" not in n("Add: Join 147 dog owners who have already calmed their reactive dogs.")
    assert "2-3 weeks" not in n("Owners are seeing their dogs relax around other dogs within the first 2-3 weeks.")
    assert n("Our 6-week programme is £349 with two live sessions a week.") == "Our 6-week programme is £349 with two live sessions a week."


def test_t214r4_review_my_funnel_prefers_published_page():
    import inspect
    from operator_ai import agent
    src = inspect.getsource(agent.t_review_work)
    assert "own_page" in src and 'kind=want' in src


def test_t214r4_scaling_target_is_the_goal_not_current():
    from operator_ai import agent_ops as a
    assert a.build_plan("I'm at 3 clients a month. Make me a plan to get to 10.", {"username": "nobody"})["goal"].startswith("10 ")
    assert a.build_plan("Get me 5 new clients this month", {"username": "nobody"})["goal"].startswith("5 ")


def test_t214r4_tiktok_capitalised():
    import inspect
    from operator_ai.roles import chat
    assert "'tiktok': 'TikTok'" in inspect.getsource(chat)


def test_t214r5_invented_testimonial_in_suggested_copy_becomes_a_placeholder():
    from operator_ai.agents.coach import no_num_proof
    out = no_num_proof('Use: "Two Zooms a week. Owners tell us their dog now passes other dogs without the chaos."')
    assert "Owners tell us" not in out and "[PROOF: a real client quote" in out
    keep = "Tell me what clients say on calls so we can use it."
    assert no_num_proof(keep) == keep
