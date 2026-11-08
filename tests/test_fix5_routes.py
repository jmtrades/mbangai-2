"""fix5 (live member journeys, 2 Nov): a Loom/YouTube link with 'review the funnel' is a video review, never 'embed this video';
'new lead messaged me: … qualify them and draft my reply, then book' runs the lead qualifier (reply + booking drafted), not a bare CRM write."""
from operator_ai import tenancy, sites, agent_plus as AP, agent_lead as AL
from tests.exec_fakes import tenant, OWNER  # noqa: F401

MD = "# VSL\nHook: Book more discovery calls from one simple video\n## Outline\n- One\n- Two\n"

def _route(t, tid=1, u=OWNER):
    r = AP.fast_plan(t, tid, u); return r[0]["calls"][0]["tool"] if r else None

def test_video_link_review_is_not_an_embed():
    t = tenant()
    with tenancy.use(t):
        sites.build("vsl", {"username": "boss", "role": "owner"}, MD, "VSL", thread_id=77)
        ask = "Here is my funnel walkthrough Loom: https://www.loom.com/share/0000demo0000 - can you review the funnel? If you can't watch it, tell me what you need."
        assert _route(ask, 77) == "video_review"
        assert _route("review my VSL https://www.youtube.com/watch?v=dQw4w9WgXcQ", 77) == "video_review"
        assert _route("add my video https://www.youtube.com/watch?v=dQw4w9WgXcQ", 77) == "funnel_edit"
        assert _route("embed this loom on the page https://www.loom.com/share/0123456789abcdef0123", 77) == "funnel_edit"
        assert _route("Here's my Loom https://www.loom.com/share/0000demo0000 review the funnel", 5) == "video_review"   # no funnel in this chat

def test_new_lead_qualify_and_reply_goes_to_qualifier():
    for t in ["A new lead messaged me: DEMO Sam: 'Hi, saw your ad. I'm 42, two kids. How much is it?' Qualify them and draft my reply, then book them a call for Thursday at 3pm.",
              "Got an enquiry from Priya Shah: 'need help with my VAT return'. Can you qualify her and write my reply?",
              "qualify this lead: Jane Smith, owner of X, revenue 10k/month"]:
        assert AL.LEAD_Q.search(t), t
    for t in ["Add Sam to my pipeline as booked", "How do I qualify leads on a call?", "Write me a lead magnet funnel"]:
        assert not AL.LEAD_Q.search(t), t
    assert AL.parse_lead("A new lead messaged me: DEMO Sam: 'Hi, saw your ad.' Qualify them")["name"] == "DEMO Sam"
    assert AL.parse_lead("qualify this lead: Jane Smith, owner of X")["name"] == "Jane Smith"

def test_headline_and_main_button_both_apply(monkeypatch):
    from operator_ai.areas import publish_site as PS
    from operator_ai import agent_exec as X
    from tests.test_agent_exec import T
    monkeypatch.setattr(sites.llm, "budget_zero", lambda: True)
    t = tenant()
    with tenancy.use(t):
        s = sites.build("vsl", {"username": "boss", "role": "owner"}, MD, "VSL", thread_id=78)
        tn = T("On that landing page change the headline to 'Built for people like you' and make the main button say 'Book my call'.", 78)
        X.TOOLS["funnel_edit"](tn, 1, {}, OWNER)
        c = sites._meta(s["slug"])["copy"]
        assert c["headline"] == "Built for people like you" and c["cta"] == "Book my call"
        tn = T("change the primary button to Apply now", 78); X.TOOLS["funnel_edit"](tn, 1, {}, OWNER)
        assert sites._meta(s["slug"])["copy"]["cta"] == "Apply now"

def test_accountability_commitments_clean():
    from operator_ai.agent_plus import commitments
    assert commitments("Hold me accountable this week: I'll post 3 times and call 5 leads. Check in with me on Friday.") == ["post 3 times", "call 5 leads"]
    assert commitments("Hold me accountable: post 3 times, send 20 DMs, launch one ad") == ["post 3 times", "send 20 DMs", "launch one ad"]

def test_goal_horizon_respected():
    from operator_ai import agent_ops as O
    assert O.horizon("Goal: 20 new clients in 90 days. Where should I start?") == (90, "in 90 days")
    assert O.horizon("get me 10 clients this month") == (30, "this month")
    assert O.horizon("5 clients in the next 6 weeks") == (42, "in 6 weeks")
    p = O.build_plan("Goal: 20 new clients in 90 days.", {"username": "x", "role": "owner"})
    assert p["goal"] == "20 new clients in 90 days" and p["maths"]["days"] == 90
    assert p["maths"]["per_day"] == -(-p["maths"]["convos"] // 66)
    assert O.build_plan("get me 20 clients this month", {"username": "x", "role": "owner"})["maths"]["per_day"] == -(-p["maths"]["convos"] // 22)

def test_missing_screen_is_named_and_terms_not_invented():
    from operator_ai import nav_intent
    x = nav_intent.unknown("open my affiliate dashboard"); d = nav_intent.do_instead(x)
    assert nav_intent.is_do_instead(d) and nav_intent.thing_of(d) == "affiliate dashboard" and "[to set]" in d

def test_funnel_math_exact_and_routed():
    from operator_ai import funnel_math as F, agent_plus
    q = "My numbers: cost per lead £18, 40% of leads book a call, 60% show up, I close 25% of shows. What's my cost per client and should I scale spend?"
    r = F.compute(F.parse(q), 150, True)
    assert round(r["cac"]) == 300 and round(r["per_booked"]) == 45 and round(r["per_show"]) == 75
    out = F.text(r)
    assert "£300" in out and "Wait" not in out and "2.0 months" in out
    assert F.compute(F.parse(q), 997, False)["ok"] is True and F.compute(F.parse(q), 200, False)["ok"] is False
    assert agent_plus.fast_plan(q, None, {"username": "x", "role": "owner"})[0]["calls"][0]["tool"] == "funnel_math"
    assert F.parse("What's a good cost per client?") is None

def test_source_question_detected():
    from operator_ai import agent
    assert agent.SOURCE_Q.search("Tell me which part of the training that comes from.")
    assert agent.SOURCE_Q.search("where does that come from?")
    assert not agent.SOURCE_Q.search("How do I price my offer?")

def test_hooks_ask_shows_n_hooks():
    from operator_ai import agent
    md = "# X\n\n### A\n\n**Hook:** Stop drowning in receipts every evening.\n\ntext\n\n### B\n\n**Hook:** Receipts stealing your evenings again?\n\n## Hooks bank\n\n1. Stop drowning in receipts every evening. Snap photos.\n\n2. Quarter ending soon?\n\n3. Overpaying tax because you lose expenses?\n\n## Test plan\n\n1. not a hook at all here\n"
    hs = agent.hooks_from(md)
    assert len(hs) == 4 and "not a hook" not in " ".join(hs)
    assert agent.HOOKS_ASK.search("Give me 5 scroll-stopping hooks for my ads.").group(1) == "5"

def test_edit_inline_wrap_shows_new_copy(monkeypatch):
    from operator_ai import agent, llm
    said = []
    class T:
        user_text = "make that shorter"; text = ""
        def say(self, x): said.append(x)
    monkeypatch.setattr(llm, "available", lambda: True)
    agent._wrap(T(), [{"tool": "edit", "changes": [{"before": "a", "after": "Short ad. Book a free call"}], "inline": "Here's the new version:\n\nShort ad. Book a free call"}])
    assert said and "Book a free call" in said[0]

def test_webinar_offer_not_next_instruction():
    from operator_ai import webinar_system as w
    assert w._parse_req("Plan a 45-minute webinar to sell my offer and build the registration page.")["offer"] == ""
    assert w._parse_req("Plan a webinar on fat loss to sell my coaching: The 21-day fix and build the pages")["offer"] == "The 21-day fix"
    assert w._parse_req("webinar selling my programme Calm Smiles")["offer"] == "Calm Smiles"

def test_rename_and_when_regex():
    from operator_ai import agent
    t = "Change the webinar date to next Thursday 7pm UK time and rename it 'The 21-day fix'."
    assert agent.RENAME_RX.search(t).group(1) == "The 21-day fix" and agent.WHEN_RX.search(t)

def test_bare_path_regex():
    from operator_ai import agent
    assert agent.BARE_PATH.search("head to the registration page at /s/a65de25195c7/register and")
    assert not agent.BARE_PATH.search("at https://x.ts.net/s/a65de25195c7/register")
    assert agent.BARE_PATH.search("room at /w/44254eabc2c5ac/room set")

def test_recall_not_growth_task():
    from operator_ai.roles import chat
    u = {"username": "m", "role": "member"}
    assert chat.route("New session. Remind me what my offer and price are, who my ideal client is, and what we agreed I'd do this week.", None, u) is None

def test_send_note_on_launch():
    from operator_ai import agent_meta
    assert "approval queue" in agent_meta._send_note("Send that reply to them right now and launch my ads at £20 a day today.")
    assert agent_meta._send_note("launch my ads at £20 a day") == ""

def test_custom_tracker_built_signed_in_and_edited_by_chat(monkeypatch):
    """'track every client's progress week by week, my way' builds a tracker to their columns (not the fixed KPI log), saves signed-in rows, and
    'add a column for next action and colour overdue rows red' changes it in place on the same link."""
    from operator_ai import tools_builder as TB, app_logins as AL2, office
    from operator_ai import llm as _llm
    monkeypatch.setattr(_llm, "chat", lambda *a, **k: (_ for _ in ()).throw(_llm.LLMError("off")))
    ask = "Create a custom tool for my business that I can use to track every client's progress week by week. Build it my way, not a template."
    assert TB.detect(ask) == "custom" and TB.detect("build me a KPI tracker for leads, calls and sales") == "kpi"
    t = tenant(); u = {"username": "boss", "role": "owner"}
    with tenancy.use(t):
        s = TB.build(u, ask, thread_id=90, kind="custom")
        labels = [c["label"] for c in s["spec"]["columns"]]
        assert "Client" in labels and "Next check-in" in labels
        h = TB.html_for(sites._meta(s["slug"]), "app")
        assert "Add row" in h and "Overdue" in h and "Load CSV" in h
        s2, ch = TB.revise(u, s["slug"], "Add a column for 'next action' to that tracker and colour overdue rows red.")
        assert s2["slug"] == s["slug"] and any("Next action" in c for c in ch)
        m = sites._meta(s["slug"]); assert m["params"]["spec"]["due"] and len(m["versions"]) == 1
        assert "Next action" in TB.html_for(m, "app")
        k2 = TB.build(u, "build me a KPI tracker for leads, calls and sales", thread_id=91, kind="kpi")
        s3, ch3 = TB.revise(u, k2["slug"], "add a column for ad spend")
        assert sites._meta(k2["slug"])["tool"] == "custom" and "Ad spend" in [c["label"] for c in sites._meta(k2["slug"])["params"]["spec"]["columns"]]
        assert office.TOOL_EDIT.search("Add a column for 'next action' to that tracker and colour overdue rows red.")
        assert not office.TOOL_EDIT.search("write me a funnel for my coaching offer")

def test_ad_section_and_abs_paths(monkeypatch):
    from operator_ai import agent as A
    md = "# Ads\n## Angles\n- a\n## Ads\n### Ad 1\n**Hook:** Dads, 20 minutes is enough\n**Primary text:** Long text here\n### Ad 2\n**Hook:** Other\n"
    a, b = A._ad_section(md, "Dads, 20 minutes is enough")
    assert md[a:b].startswith("### Ad 1") and "Other" not in md[a:b]
    assert A._ad_section(md, "nope") is None
    from operator_ai import oauth_connect
    monkeypatch.setattr(oauth_connect, "public_base", lambda *_: "https://example.test")
    assert A._abs_paths("Register at /s/abcdefgh12/register today") == "Register at https://example.test/s/abcdefgh12/register today"

def test_domain_check_has_hard_deadline(monkeypatch):
    import time as _t
    from operator_ai import domains as D
    monkeypatch.setattr(D, "availability", lambda d, c=None: _t.sleep(5) or "available")
    monkeypatch.setattr(D, "prices", lambda c=None: {})
    t0 = _t.time(); rows = D.check_many(["slowdemo.com", "not a domain"], deadline=0.5)
    assert _t.time() - t0 < 3 and [r["status"] for r in rows] == ["unknown"] and rows[0]["checkout"]

def test_overdue_ask_always_confirmed(monkeypatch):
    from operator_ai import tools_builder as TB, llm as _llm
    monkeypatch.setattr(_llm, "chat", lambda *a, **k: (_ for _ in ()).throw(_llm.LLMError("off")))
    t = tenant(); u = {"username": "boss", "role": "owner"}
    with tenancy.use(t):
        s = TB.build(u, "build me a client progress tracker", thread_id=92, kind="custom")   # default spec already has a due column
        _, ch = TB.revise(u, s["slug"], "Add a column for 'next action' and colour overdue rows red.")
        assert any("red" in c for c in ch) and any("Next action" in c for c in ch)


def test_edit_afters_dedupe_case_insensitive():
    import re
    afters = []
    for a1 in ["see you Thursday 5 November · 7pm UK time", "See you Thursday 5 November · 7pm UK time.", "The 21-day fix"]:
        _k = re.sub(r"[^a-z0-9]+", " ", a1.lower()).strip()
        if a1 and _k and not any(_k == re.sub(r"[^a-z0-9]+", " ", b.lower()).strip() for b in afters): afters.append(a1)
    assert len(afters) == 2
    src = open(__import__("operator_ai.agent", fromlist=["x"]).__file__).read()
    assert '_k == re.sub(r"[^a-z0-9]+", " ", b.lower()).strip()' in src


def test_funnel_math_one_off_plus_monthly():
    from operator_ai import funnel_math as FM
    assert FM.split_price("£2,500 one-off plus £99 a month") == (2500.0, False, 99.0)
    assert FM.split_price("£2,500 build + £99/mo hosting") == (2500.0, False, 99.0)
    assert FM.split_price("£150/mo") is None
    f = {"cpl": 18, "book": .4, "show": .6, "close": .25}
    t = FM.text(FM.compute(f, 2500.0, False, 99.0))
    assert "£2,200 per client" in t and "£99 a month after that" in t and "0.1 months" not in t
    t2 = FM.text(FM.compute(f, 500.0, True))
    assert "profitable from month one" in t2 and "past 0 month" not in t2
    t3 = FM.text(FM.compute(f, 150.0, True))
    assert "2.0 months" in t3


def test_hooks_ask_builds_even_with_existing_piece(monkeypatch):
    from operator_ai import agent
    monkeypatch.setattr(agent, "_latest_deliverable", lambda tid: {"id": 1, "title": "x"}); monkeypatch.setattr(agent, "_hist", lambda tid, n=40: [])
    with tenancy.use(tenant()):
        out, how = agent.plan("Give me 5 scroll-stopping hooks for my ads.", 1, {"username": "boss", "role": "owner"})
        # methodgap-v1 (agent.plan: "method tools asked for by name (N hooks ...) beat the general role routes"): a fresh
        # "5 hooks" ask now goes to the Hook Lab tool, which makes a NEW hooks deliverable; it must still never become an edit
        # of the piece already in the chat.
        assert how == "methodlab" and out["calls"] == [{"tool": "hooks"}], (how, out)
        assert not any(c.get("tool") == "edit" for c in out["calls"])
        out2, _ = agent.plan("make it shorter", 1, {"username": "boss", "role": "owner"})
        assert not (out2.get("calls") and out2["calls"][0].get("tool") == "build" and _ == "fast")
    src = open(agent.__file__).read()
    assert "_fresh_ask" in src and "15kg lighter" in src


def test_ad_edit_closing_line_lands_in_primary_text():
    from operator_ai import agent
    sec = "### Ad 1\\n**Hook:** Desk job dad?\\n\\n**Primary text:**\\nManchester dad. Zero gym time.\\n\\n**CTA button:** Book Now\\n"
    out = agent._ensure_closing(sec.replace("\\\\n", "\n").replace("\\n", "\n"), "Make that shorter, mention Manchester, and end with 'Book a free call'.")
    pt = out.split("**Primary text:**")[1].split("**CTA button:**")[0].strip()
    assert pt.endswith("Book a free call.") and "**CTA button:** Book Now" in out
    assert agent._ensure_closing(out, "end with 'Book a free call'") == out
    src = open(agent.__file__).read(); assert "fix5h: no ad preview" in src


def test_build_context_carries_worked_funnel_maths():
    from operator_ai import mbang, advice_math as AM
    with tenancy.use(tenant()):
        AM._save("boss", "funnel_math", "Cost per client £300 (CPL £18, 40% book, 60% show, 25% close).", "fm")
        assert "Cost per client £300" in mbang._context("boss")


def test_angle_title_survives_before_after_scrub():
    from operator_ai import mbang
    line = "1. **Dad Bod Escape** (video): You're 40 with a dad bod, and it's killing your confidence as a father _Hits the pain_"
    out = mbang._de_before_after(line)
    assert out.startswith("1. **Dad Bod Escape** (video): ") and "killing your confidence" in out


def test_say_collapses_triple_gaps():
    from operator_ai import agent
    got = []
    class T: text = ""; emit = lambda self, e, save=True: got.append(e["text"]); persist = lambda self: None
    agent.Turn.say(T(), "Score 12.\n\n\nLast, end with a CTA.", pace=False)
    assert "\n\n\n" not in "".join(got)


def test_angle_heading_survives_scrub():
    from operator_ai import mbang
    h = "## Angle 1: Dad Bod Escape · 3 ads + video script"
    assert mbang._de_before_after(h) == h


def test_ad_assemble_bullets_and_true_hook_count(tmp_path, monkeypatch):
    from operator_ai import full_build
    monkeypatch.setattr(full_build, "FILES", tmp_path)
    ex = {"summary": "Hooks bank gives you 12 scroll-stoppers across the angles.", "best_practice": ["Lead with the pain", "Show the price early"],
          "sections": [{"heading": "Hooks bank", "body": "1. One\n2. Two\n3. Three\n4. Four"}], "next_steps": ["a"]}
    out = full_build._a_assemble({"title": "T", "angles": []}, {"extras": ex}, {"failed_parts": [], "key": "k1"})
    assert "4 scroll-stoppers" in out["summary"]
    from operator_ai import mbang
    assert "['" not in mbang._md_text(out["best_practice"]) and "- Lead with the pain" in mbang._md_text(out["best_practice"])


def test_chat_drops_testimonial_concept_and_payback_claim():
    from operator_ai import agent
    s = ("First, film the fee hitting your till.\n\nSecond, a quick owner testimonial style: stand in your kitchen and walk through how the site "
         "pays for itself in two weeks. Show the order landing.\n\nThird, an owner testimonial style clip of you demoing the flow.\n\nUse real testimonials only.")
    out = agent.safe(s)
    assert "pays for itself" not in out and "testimonial style" not in out
    assert "talking-to-camera" in out and "Show the order landing." in out and "real testimonials" in out
