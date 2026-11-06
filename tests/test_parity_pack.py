"""methodgap-v1 parity pack: digest, grade, spar, capacity, offer ladder, simplify, strategist (deterministic, in-house)."""
import re, pytest
from operator_ai import agent, agent_methodlab as ML, parity_pack as PP, ad_compliance as AC
from tests.test_method_lab import FakeTurn, BANNED

U = {"username": "pp-test", "role": "student"}
CHAT = """Sam: Morning all, quick update on the clinic campaign.
Jo: The cost per lead went up again this week, it's at 24 now.
Sam: We decided to pause the old video and test three new hooks instead.
Jo: Can you send the new scripts by Friday?
Sam: I'll send the scripts by Friday and Priya will book the shoot.
Priya: What time does the studio open on Monday?
Jo: Also the landing page loads slowly on mobile, we need to fix that.
Sam: Agreed, let's go with the lighter page template."""

@pytest.fixture
def saved(monkeypatch, tmp_path):
    out = []
    monkeypatch.setattr(ML, "_save", lambda turn, user, title, md, meta, request=None: out.append((title, md, meta)) or 1)
    monkeypatch.setattr(PP, "_sfile", lambda user: tmp_path / (re.sub(r"\W", "_", user or "anon") + ".json"))
    return out

ROUTES = {
    "digest": ["summarise this group chat: Sam: hi", "give me the weekly summary of our group chat", "summarise this call transcript and pull out action items"],
    "grade": ["grade this assignment", "mark my students' answers", "score this quiz"],
    "spar": ["pressure-test my offer: coaching for everyone", "play devil's advocate on my plan", "poke holes in this idea", "challenge my assumptions"],
    "capacity": ["how many closers do I need with 80 booked calls a week", "how full should my closers be?", "should I hire another closer"],
    "offer_ladder": ["build a value ladder for my coaching programme", "what low-ticket offer should I add", "what upsells should I sell"],
    "simplify": ["simplify this email: we utilise synergy", "rewrite this in plain English", "what's the reading level of my page"],
    "strategist": ["walk me through my ad launch step by step", "be my webinar strategist", "guide me through building my offer step by step"],
}

@pytest.mark.parametrize("tool,texts", list(ROUTES.items()))
def test_routes(tool, texts, saved):
    for t in texts:
        r = ML.strong(t, 0, U) or ML.fast(t, 0, U)
        assert r and r[0]["calls"][0]["tool"] == tool, (t, r)

def test_registered_and_documented():
    agent._register_plus()
    for k in ("digest", "grade", "spar", "capacity", "offer_ladder", "simplify", "strategist"):
        assert agent.TOOLS[k].__module__ == ML.__name__ and f"- {k}:" in ML.TOOL_DOC

def test_digest_core():
    r = PP.digest(CHAT)
    assert len(r["decisions"]) == 2 and any(a["owner"] == "Sam" and a["due"] == "Friday" for a in r["actions"])
    assert [q["question"] for q in r["open_questions"]] == ["What time does the studio open on Monday?"]
    said = {m for _, m in PP._lines(CHAT)}
    assert all(any(s in m for m in said) for s in r["short"] + r["long"])   # extractive: nothing invented
    with pytest.raises(ValueError): PP.digest("hi")

def test_grade_core():
    r = PP.grade({"q1": "b", "q2": "c", "q3": "A hook grabs attention in the first seconds so people keep watching"}, {"q1": "B", "q2": "a"},
                 {"q3": {"points": ["grab attention", "first seconds", "stop the scroll"], "min_words": 8}})
    assert r["rows"][0]["ok"] and not r["rows"][1]["ok"] and "Missing: stop the scroll" in r["rows"][2]["feedback"]
    assert 40 < r["score"] < 70 and not r["passed"]
    g = ML._grade_parse("grade this\nAnswers:\nQ1: b\nQ2: written answer here\nKey:\nQ1: b\nRubric:\nQ2: point one; point two\npass mark 60%")
    assert g["answers"]["q1"] == "b" and g["key"]["q1"] == "b" and g["rubric"]["q2"]["points"] == ["point one", "point two"] and g["pass_mark"] == 60

def test_spar_core():
    r = PP.spar("I'll build an app for everyone, it will definitely go viral and there's no competition")
    issues = {f["issue"] for f in r["flags"]}
    assert {"Audience too broad", "Assumes no competition", "Certainty without evidence", "Build before demand"} <= issues
    assert r["kill_criteria"] and r["test_48h"] and "approve" in r["test_48h"]
    calm = PP.spar("12-week programme for dental clinic owners at £3,000, sold through Meta ads and a webinar, target 10 calls a week")
    assert not calm["flags"] and not calm["missing"]

def test_capacity_core():
    assert PP.closer_capacity(70, 2)["status"] == "over capacity"
    assert PP.closer_capacity(27, 1)["status"] == "fatigue risk"
    assert PP.closer_capacity(42, 2)["status"] == "healthy"
    assert PP.closer_capacity(10, 2)["status"] == "under-used"
    assert ML._cap_parse("60 booked calls a week, 2 closers, 70% show rate")[:2] == (60.0, 2.0)

def test_ladder_and_simplify_core():
    r = PP.offer_ladder("12-week growth programme", "£3,000", "clinics")
    assert [t["tier"] for t in r["tiers"]] == ["Entry (DIY)", "Core (done with you)", "Premium (done for you)"] and r["tiers"][0]["price"] == "suggested £30-£150 (1-5% of your core price)"
    md = PP.ladder_markdown(r); assert AC.check(md)["score"] >= 85 and not re.search(r"\bguarantee[sd]?\b(?! )|\bmake \$", md)
    s = PP.simplify("In order to leverage our robust methodology, we utilize a holistic framework that facilitates growth, and it was designed by experts with a lot of care over years.")
    assert s["grade_after"] < s["grade_before"] and "utilize" not in s["text"] and "leverage" not in s["text"] and "helps" in s["text"]

def test_strategist_enforces_checklist(saved):
    t = FakeTurn("walk me through my ad launch step by step"); r = ML.t_strategist(t, "s", {}, U)
    assert r["needs"] and r["step"] == 1 and "step 1 of 7" in t.text
    assert ML.fast("idk", 0, U)[0]["calls"][0]["tool"] == "strategist"          # active flow captures the reply
    t = FakeTurn("idk"); r = ML.t_strategist(t, "s", {}, U); assert r["refused"] and r["step"] == 1
    for a in ["Dental implant consults at £2,500", "Private clinic owners losing patients to chains", "booking page at clinic.example/book",
              "Booked call, firing in events manager", "none yet", "£40 a day for 5 days"]:
        r = ML.t_strategist(FakeTurn(a), "s", {}, U); assert r["needs"] and not r["refused"], a
    t = FakeTurn("3 videos"); r = ML.t_strategist(t, "s", {}, U)
    assert r["done"] and saved and "approve" in saved[-1][1] and PP.strat_state(U["username"]) is None
    assert not ML.fast("idk", 0, U)                                              # flow over -> no capture

def test_strategist_stop(saved):
    ML.t_strategist(FakeTurn("be my webinar strategist"), "s", {}, U)
    assert ML.fast("write 50 hooks for my offer", 0, U)[0]["calls"][0]["tool"] == "hooks"   # explicit tool still wins
    r = ML.t_strategist(FakeTurn("stop strategist"), "s", {}, U); assert r["stopped"] and PP.strat_state(U["username"]) is None

@pytest.mark.parametrize("tool,text", [
    ("digest", "summarise this group chat:\n" + CHAT),
    ("grade", "grade this assignment\nAnswers:\nQ1: b\nQ2: A hook grabs attention in the first seconds of the ad so people keep watching it\nKey:\nQ1: b\nRubric:\nQ2: grab attention; first seconds"),
    ("spar", "pressure-test my idea: I'll sell a course to everyone and it will definitely go viral"),
    ("capacity", "how many closers do I need? 60 booked calls a week, 2 closers, 70% show rate"),
    ("offer_ladder", "build a value ladder for my 12-week coaching programme at £3,000"),
    ("simplify", "simplify this: In order to leverage our robust methodology we utilize a holistic framework for clinics."),
])
def test_tools_member_safe(saved, tool, text):
    t = FakeTurn(text); r = ML.TOOLS[tool][0](t, "s1", {}, U)
    assert r["final"] and not r.get("needs"), (tool, t.said)
    title, md, meta = saved[-1]
    assert md and not BANNED.search(md + title) and not re.search(r"\{[a-z_]+\}", md)

def test_ask_when_missing(saved):
    for tool, text in [("digest", "summarise this group chat"), ("grade", "grade this assignment"), ("spar", "pressure-test it"),
                       ("capacity", "how many closers do I need"), ("offer_ladder", "build a value ladder"), ("simplify", "simplify this")]:
        t = FakeTurn(text); r = ML.TOOLS[tool][0](t, "s", {}, U)
        assert r.get("needs") and t.said and not saved, tool


def test_comment_dm_core_and_tool(saved):
    r = PP.comment_dm("free ad checklist", "check-list!", "clinic owners")
    assert r["keyword"] == "CHECKLIST" and len(r["dm_steps"]) == 3 and '"Checklist"' in r["post_cta"]
    md = PP.comment_dm_markdown(r); assert "[LINK]" in md and "approval" in md and AC.check(PP.comment_dm_public(r))["score"] >= 85
    assert PP.comment_dm("webinar on hiring")["keyword"] == "HIRING"
    with pytest.raises(ValueError): PP.comment_dm("")
    t = FakeTurn("set up a comment-to-DM flow for my free ad checklist, keyword CHECKLIST"); out = ML.t_comment_dm(t, "s", {}, U)
    assert out["tool"] == "comment_dm" and "CHECKLIST" in t.said[-1]
    assert ML.fast("build a comment automation for my webinar", 0, U)[0]["calls"][0]["tool"] == "comment_dm"


# ---- Tier C v1 fixes (methodgap)
def test_simplify_rewrite_guard_and_counts():
    src = "We leverage synergistic frameworks to catalyse growth for 40 clinics, enabling owners to focus on patients."
    r = PP.simplify(src)
    md = PP.simplify_markdown(r)
    assert "Counted from the text" not in md and r["sentences_before"] and "Flesch" not in md and "That means owners can focus" in r["text"]
    assert PP.simplify(src, rewrite="We use proven systems to help 40 clinics grow, so owners can focus on patients.")["rewritten"]
    assert not PP.simplify(src, rewrite="We helped 400 clinics grow 3x.").get("rewritten")          # new numbers rejected
    assert not PP.simplify(src, rewrite="Dr Patel uses proven systems to help 40 clinics grow so owners focus.").get("rewritten")  # new name rejected

def test_ladder_service_variant():
    r = PP.offer_ladder("Complete Roof Restoration Package", "£2,850", "", "roofing company")
    assert r["kind"] == "service" and "assessment" in r["tiers"][0]["what"] and "live calls" not in PP.ladder_markdown(r)
    assert PP.offer_ladder("12-week growth programme", "£3,000")["kind"] == "education"
    assert "Suggested tiers" in PP.ladder_markdown(r)

def test_digest_ack_and_dup():
    chat = "Lisa: Should we run a giveaway in May? I vote yes\nTom: Yes from me too, let's do it.\nLisa: Sara, can you draft the post by Friday?\nSara: Sure, on it."
    r = PP.digest(chat)
    assert not any("let's do it" in i["text"].lower() for i in r.get("ideas", [])) if r.get("ideas") and isinstance(r["ideas"][0], dict) else not any("let's do it" in str(i).lower() for i in r.get("ideas", []))
    assert sum(1 for a in r["actions"] if a["owner"] == "Sara") == 1

def test_digest_tierc_v2_kickoff_social_tailq():
    chat = ("Alex: Hey team, let's align on the Q3 campaign for the new client.\nSam: We should run a LinkedIn lead form test for the new client.\n"
            "Sam: On it next week 😅 One question though - should we include video content in the strategy?\nPriya: We should do a team lunch there soon.\n"
            "Mike: Ok, let's finalize the content calendar by Wed.")
    r = PP.digest(chat)
    ideas = " ".join(i["idea"] for i in r["ideas"]); acts = [a["task"] for a in r["actions"]]
    assert "align on the Q3" not in ideas and "lunch" not in ideas and "LinkedIn lead form" in ideas
    assert any(t.startswith("On it next week") and "question" not in t for t in acts)
    assert any("content calendar" in t for t in acts)

def test_digest_conditional_commit_not_action():
    r = PP.digest("Jordan: I can handle the landing page if we decide to run the webinar.\nAmy: We should test a webinar for the spring launch.\nAmy: Let's talk about budget next.")
    assert not any("landing page" in a["task"] for a in r["actions"])

def test_digest_tierc_regressions_seo_chat():
    r = PP.digest("Sam: Decision: we'll allocate 60% budget to link building.\nJordan: Also, should we run a webinar? I can handle the landing page if we decide.\nAlex: Let's do it.\n"
                  "Sam: And Lisa, can you check the competitor backlinks?\nJordan: Who owns the email sequence for the webinar promo?\nAlex: I'll take that, due next Monday.")
    acts = {a["owner"]: a for a in r["actions"]}
    assert acts["Lisa"]["task"] == "Check the competitor backlinks"
    assert acts["Alex"]["task"].startswith("Own the email sequence") and acts["Alex"]["due"] == "next Monday"
    assert any("agreed by Alex" in d["what"] for d in r["decisions"]) and not r["open_questions"]
    assert not any("landing page" in a["task"] for a in r["actions"])

def test_digest_tierc_regressions_merge_third_person_and_decisions():
    r = PP.digest("Liam: Action item - I'll draft the ad copy by Wednesday. Emma can you handle the webinar landing page?\nEmma: Sure, I'll get the page ready by Friday.\n"
                  "Sarah: I can line up a guest speaker by next Monday.\nLiam: Also action - Sarah will research email tools by end of this week.\n"
                  "Sarah: One more decision - budget cap at $1200 for the ads.\nEmma: Yes! Decision made - we'll allocate 40% of budget to IG ads.\nMike: I'll own the calendar, due in 10 days.\nSarah: Let's touch base next Monday.")
    em = [a for a in r["actions"] if a["owner"] == "Emma"]
    assert len(em) == 1 and em[0]["task"] == "Handle the webinar landing page" and em[0]["due"] == "Friday"
    sa = [a for a in r["actions"] if a["owner"] == "Sarah"]
    assert any("guest speaker" in a["task"] for a in sa) and any(a["task"].startswith("Research email tools") and a["due"] == "end of this week" for a in sa)
    dec = " | ".join(d["what"] for d in r["decisions"])
    assert "budget cap at $1200" in dec and "Decision made" in dec and "Next check-in: next Monday" in dec
    assert any(a["due"] == "in 10 days" for a in r["actions"])

def test_digest_tierc_regressions_proposal_and_trivial_question():
    r = PP.digest("Emma: We could also do a local radio ad. What do you think?\nSarah: Radio might be too expensive.\nSarah: Also, we need to decide on a promo offer. 20% off whitening?\nEmma: Sounds good.")
    assert not r["open_questions"] and any("20% off whitening" in d["what"] and "agreed by Emma" in d["what"] for d in r["decisions"])
    assert not any("decide on a promo" in a["task"] for a in r["actions"])

def test_digest_tierc_v5_faithful_patterns():
    """Regressions from Tier C v5 digest.j_faithful misses (judge_pass 85% → 90%)."""
    # No "Ideas?" / "Sound good?" / "any chance?" as decisions; keep labelled Decision made
    r = PP.digest("Sarah: Ideas for social media?\nPriya: Agreed.\nSarah: Decision - we'll focus on Insta Reels this month.\nPriya: Tom, any chance?\nTom: Sure, I'll edit. Due by next Friday?\nSarah: Perfect.")
    assert not any("Ideas" in d["what"] for d in r["decisions"])
    assert not any("any chance" in d["what"].lower() for d in r["decisions"])
    assert any("Insta Reels" in d["what"] for d in r["decisions"])
    # Offer after need-to-decide
    r = PP.digest("Sarah: Also, we need to decide on a promo offer. 20% off whitening?\nEmma: Sounds good.")
    assert any("20% off whitening" in d["what"] and "agreed by Emma" in d["what"] for d in r["decisions"])
    # let's decide on promo with ACK
    r = PP.digest("Sarah: Yeah, let's decide on the promo - 20% off whitening for new patients?\nMike: Agreed. I'll handle designing the flyer.")
    assert any("20% off" in d["what"] for d in r["decisions"])
    # assistant ask is not a team action
    r = PP.digest("Tom: Hey assistant, can you pull together the key points from this chat for me?\nAlex: Decision time - we're going with a 60/40 split.")
    assert not any("assistant" in a["task"].lower() or a["owner"].lower() == "assistant" for a in r["actions"])
    assert any("60/40" in d["what"] for d in r["decisions"])
    # Quick question without a clean non-social ACK stays a question
    r = PP.digest("Sarah: Quick question - should we partner with any influencer in this space?\nAlex: The new coffee shop near office is pretty good btw.\nMike: Haha yeah, their lattes are strong.")
    assert not any("influencer" in d["what"] for d in r["decisions"])

def test_digest_tierc_v6_decision_made_then_and_no_false_agree():
    """Regressions from Tier C v6: Decision made then; unanswered should-we; let's-decide I-say hedge."""
    r = PP.digest(
        "Alex: Guys, we need to finalize the promo for the new website package\n"
        "Sara: Yeah, let's offer 15% off for bookings in the next 30 days?\n"
        "Mike: Sounds good. I like the 15% idea\n"
        "Alex: Decision made then - 15% off website package until end of June\n"
        "Sara: I'll update the landing page copy today\n"
        "Mike: Action for me - I'll create 3 new IG reels by Thursday\n"
        "Mike: Random - did anyone catch that new romcom on Netflix?\n"
        "Sara: Yeah it was sweet"
    )
    assert any("15%" in d["what"] and "Decision made" in d["what"] for d in r["decisions"])
    md = PP.digest_markdown(r)
    assert "none recorded" not in md.split("**Decisions**")[1].split("**")[0]

    r = PP.digest(
        "Jordan: Decision: we'll build 4 pillar pages + 12 supporting blogs\n"
        "Alex: Sounds good.\n"
        "Jordan: Question for the team - should we include video content in this strategy?\n"
        "Alex: Also, decision made: we'll use Ahrefs for tracking instead of SEMrush this time\n"
        "Sarah: Works for me."
    )
    assert any("Ahrefs" in d["what"] for d in r["decisions"])
    assert not any("video" in d["what"].lower() and "agreed" in d["what"].lower() for d in r["decisions"])
    assert any("video" in q["question"].lower() for q in r["open_questions"])

    r = PP.digest(
        "Emma: Yes, let's decide on the discount - I say 20% to make it attractive.\n"
        "Liam: Agreed on 20%. I'll handle the graphic design for the promo post. Due by Wed.\n"
        "Emma: Anyway, let's lock in the campaign for April.\n"
        "Liam: I'll book the ad budget by Monday."
    )
    assert not any("I say" in d["what"] for d in r["decisions"])
    assert any("20%" in d["what"] or "April" in d["what"] for d in r["decisions"])

def test_digest_tierc_v7_decision_time_and_decision_made_prune():
    r = PP.digest(
        "Alex: Decision time - should we go with the new pricing packages in the ads? I vote yes\n"
        "Sam: Yes from me too, let's lock that in\n"
        "Jordan: Cool, decided. I'll update the website with new packages by Friday"
    )
    assert any("pricing" in d["what"].lower() or "packages" in d["what"].lower() for d in r["decisions"])
    assert not any(d["what"].lower().startswith("cool, decided") for d in r["decisions"])

    r = PP.digest(
        "Sarah: Decision: we'll focus on Insta and run a teeth whitening promo.\n"
        "Sarah: Nice! Let's also decide on the offer discount... 20% off?\n"
        "Mike: Sounds good to me.\n"
        "Sarah: Ok decision made, 20% off whitening."
    )
    assert any("decision made" in d["what"].lower() and "20%" in d["what"] for d in r["decisions"])
    assert not any("let's also decide" in d["what"].lower() for d in r["decisions"])

def test_digest_spring_love_lock_in_and_open_promo():
    r = PP.digest(
        "Priya: Guys, we need to plan our spring marketing push. Thoughts?\n"
        "Alex: I think we should run more Instagram Reels showing behind-the-scenes.\n"
        "Priya: Decision time - we're going with a 'Spring Love' themed campaign this quarter. Cool with everyone?\n"
        "Alex: Yes, let's lock that in.\n"
        "Jordan: I'll handle the new portfolio update. Due by next Friday.\n"
        "Priya: Still waiting. Also, should we offer a mini session promo?\n"
        "Jordan: I can design the promo graphics by Wednesday.\n"
        "[no reply to the mini session promo question]"
    )
    assert len(r["decisions"]) == 1 and "Spring Love" in r["decisions"][0]["what"]
    assert "Alex" in r["decisions"][0]["what"]
    assert not any("plan our spring" in a["task"].lower() for a in r["actions"])
    assert any("mini session" in q["question"].lower() for q in r["open_questions"])

def test_digest_sounds_good_but_is_not_agreement():
    r = PP.digest(
        "Alex: Should we offer 15% off bookings before July?\n"
        "Sam: Sounds good but check the calendar first.\n"
        "Mia: I'll draft the email either way."
    )
    assert not any("agreed by Sam" in d["what"] for d in r["decisions"]), r["decisions"]
