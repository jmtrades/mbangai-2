"""Release checks for creator memory, webinar teaching formats and motion direction. Offline."""
import json
from operator_ai import (agent, api_agent, client_memory as CM, creative_jobs as jobs, design_system as DS,
                         inhouse_ad as I, llm, member_context as MC, member_memory, member_method, tenancy,
                         voice_style, webinarrun as W, workers)
from tests.exec_fakes import OWNER, tenant


def test_client_research_preserves_edits_and_uses_summaries(monkeypatch):
    with tenancy.use(tenant()):
        workers.init()
        c, _ = CM.add(OWNER, "Northside", research=False)
        key = c["id"]
        def search(q):
            if not CM.get(OWNER, key)["profile"].get("offer"):
                CM.set_field(OWNER, key, "offer", "Small group piano lessons")
                CM.add_note(OWNER, key, "Remember the practice room")
            return [{"url": "https://northside.example", "title": "Northside", "snippet": "Lessons for adults"}]
        monkeypatch.setattr(CM, "SYNC", True)
        monkeypatch.setattr(CM, "SEARCH", search)
        monkeypatch.setattr(CM, "FETCH", lambda url: {"url": url, "title": "Northside", "text": "Music for adults. Book a call."})
        CM.start_research(OWNER, key)
        assert CM.get(OWNER, key)["research_status"] == "done"
        got = MC._client(OWNER, key)
        assert got["facts"]["offer"] == "Small group piano lessons"
        assert got["notes"] == ["Remember the practice room"]
        assert "summary" not in str(got["facts"]) and "confidence" not in str(got["facts"])
        assert "avatar" in got["unverified"] and "offer" not in got["unverified"]
        assert "ads" not in got["facts"]


def test_clients_have_independent_creator_briefs_and_thread_selection(monkeypatch):
    with tenancy.use(tenant()):
        workers.init()
        monkeypatch.setattr(W.sites, "_signup_name", lambda: "Parent Agency", raising=False)
        monkeypatch.setattr(member_memory, "list_", lambda *a, **k: [{"kind": "fact", "text": "I started Parent Agency"}])
        tid = agent.new_thread(OWNER, test=True)
        themes = []
        for name, offer, tone, mechanism in (("After Hours", "Piano practice", "warm", "Chord changes by touch"),
                                               ("Edit Room", "Video editing", "direct", "Match cuts on motion")):
            c, _ = CM.add(OWNER, name, research=False)
            for k, v in dict(offer=offer, tone=tone, mechanism=mechanism, objections="Limited time").items():
                CM.set_field(OWNER, c["id"], k, v)
            agent.set_for(tid, OWNER, c["id"])
            assert api_agent.thread_get(tid, OWNER)["for_client"] == c["id"]
            token = MC.FOR_CLIENT.set(c["id"])
            try:
                assert W.V._brand(OWNER, {}) == name
                public, private = W.persona(OWNER)
                assert not private.get("story") and public["mechanism"] == mechanism
                assert MC.get(OWNER, "ad")["voice"]["tone"] == tone
                assert W._profile_field(OWNER, "objections") == "Limited time"
                theme = DS.for_member(OWNER["username"])
                assert theme == DS.for_member(OWNER["username"])
                themes.append(theme)
            finally:
                MC.FOR_CLIENT.reset(token)
        assert themes[0] != themes[1]
        CM.remove(OWNER, c["id"])
        assert api_agent.thread_get(tid, OWNER)["for_client"] is None


def test_method_order_json_and_exercise(monkeypatch):
    monkeypatch.setattr(llm, "budget_zero", lambda: False)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(voice_style, "programme", lambda: True)
    monkeypatch.setattr(member_method, "notes_meta", lambda *a, **k: [
        {"_origin": "library_ads", "text": "Tactical note"}, {"_origin": "programme", "text": "Course note"}])
    seen = []
    def chat(system, data, **kw):
        seen.append(json.loads(data))
        return {"title": "Where a new subscriber stops"}, None
    monkeypatch.setattr(llm, "chat", chat)
    for topic in ("Piano practice", "Churn audit", "Choose a studio light for portraits"):
        W.ai_web({"topic": topic, "offer": "a"*8000, "who": "People", "result": "r"*2000}, "Demo",
                 {"objections": "Concern", "story": "b"*7000})
    assert all(x["method_notes"] == ["Course note", "Tactical note"] and x["objections"] == "Concern" for x in seen)
    assert len({x["exercise"] for x in seen}) == 3
    assert all(len(x["offer"]) <= 320 for x in seen)


def test_partial_slides_and_event_switch():
    slide = {"title": "Try this change", "say": "Keep your thumb on C.", "bullets": ["Find C", "Move two fingers"]}
    raw = {"slides": [None, {}, "bad", 4, slide, slide, {"title": "Test", "say": "Check your wrist."}],
           "story": "I won the award", "pillars": [{"t": 94, "b": None}]}
    a = {"who": "adult beginners", "offer": "piano practice", "result": "play a chord"}
    merged = W._merge_ai(W.rules_web(a, "Studio"), raw, a)
    assert "I won the award" not in str(merged)
    assert not merged["slides"][5] and merged["slides"][6]["say"] == "Check your wrist."
    deck = W.slides_for(a, {"brand": "Studio", "web": merged})
    assert deck[4]["bullets"] == slide["bullets"] and deck[4]["layout"] == "steps"
    assert 'data-layout="steps"' in W._slide_html(deck[4], 4, 9)
    b = {**a, "offer": "churn audit"}
    assert W.slides_for(b, {"brand": "Lab", "web": W.rules_web(b, "Lab")})[4]["layout"] == "compare"
    merged["ads"] = [{"angle": "pain", "hook": "Join live"}, {"angle": "method", "hook": "Find C by touch"}]
    ads = W._registration_ads(a, {"brand": "Studio", "web": merged}, W.promises({"mode": "recording"}))
    assert "Join live" not in str(ads) and "Find C by touch" in str(ads)


def test_motion_uses_brief_and_retains_cta():
    piano = {"offer": "After Hours Piano", "headline": "Play your first chord", "cta": "Reserve a place",
             "hook_lines": ["one", "two", "three", "four", "five", "six"], "private": "never include me"}
    cut = {"offer": "Video editing", "eyebrow": "For wedding filmmakers"}
    assert "instrument" in jobs.motion_brief(piano)
    assert "raised glass" in jobs.motion_brief(cut)
    assert "never include me" not in jobs.motion_brief(piano)
    assert jobs.motion_brief({}) == ""
    html, cues = I._video_html({**I.norm_copy(piano), "_palette": {"accent": "#aaffee"}})
    assert "figure keys" in html and "#aaffee36" in html
    assert cues[-1][2] == piano["cta"] and cues[-1][1] == 12
    assert "figure timeline" in I._video_html(I.norm_copy(cut))[0]


def test_no_charge_for_unusable_model_json(monkeypatch):
    monkeypatch.setattr(W, "ai_web", lambda *a, **k: {"slides": [None], "title": []})
    with tenancy.use(tenant()):
        workers.init()
        w = W.build(OWNER, {"topic": "How to choose a lens", "who": "filmmakers", "when": "2031-01-10T19:00"})
        assert w["source"] == "template" and w["credits"] == 0


def test_client_coaching_does_not_inherit_agency_terms():
    from operator_ai import settings
    from operator_ai.agents import coach
    with tenancy.use(tenant()):
        workers.init()
        settings.put("business", {"price": "9000", "goal": "Recruit setters"}, by="test")
        c, _ = CM.add(OWNER, "After Hours Piano", research=False)
        CM.set_field(OWNER, c["id"], "mechanism", "Chord changes by touch")
        token = MC.FOR_CLIENT.set(c["id"])
        student = coach._STUDENT.set(OWNER["username"])
        try:
            context = coach._client_business("What should I teach?")
            assert "Chord changes by touch" in context
            assert "9000" not in context and "Recruit setters" not in context
            assert coach._member_memory([{"role": "student", "text": "SAVED BUSINESS INFO: Parent Agency"}]) == ""
        finally:
            MC.FOR_CLIENT.reset(token)
            coach._STUDENT.reset(student)


def test_explicit_reset_beats_a_stale_worker_cache():
    with tenancy.use(tenant()):
        workers.init()
        c, _ = CM.add(OWNER, "Studio", research=False)
        agent.set_for(389, OWNER, c["id"])
        agent._for_store(389, None)
        assert agent.for_client(389, OWNER) is None


def test_webinar_registration_card_keeps_its_own_palette_on_coloured_heroes():
    from operator_ai import funnel_design as FD
    for mode in DS.MODES:
        for backdrop in ("band", "accent"):
            tokens = DS.generate({"offer": "Piano workshop"}, "Keys", lock={"mode": mode, "backdrop": backdrop})
            css = FD.css(tokens)
            selector = f"body.b-{backdrop} .hero2 .wr-card"
            assert selector in css
            scope = css.split(selector, 1)[1].split("{", 1)[1].split("}", 1)[0]
            for var, key in (("ink", "ink"), ("muted", "muted"), ("acc", "accent"), ("acc-ink", "on_accent")):
                assert f"--{var}:{tokens[key]}" in scope
            assert DS.contrast(tokens["ink"], tokens["card"]) >= 4.5


def test_client_drafts_and_followup_questions_only_use_the_selected_brief(monkeypatch):
    from operator_ai import member_journey as journey
    with tenancy.use(tenant()):
        workers.init()
        c, _ = CM.add(OWNER, "Ali", research=False)
        CM.add_note(OWNER, c["id"], "Prefer an evening workshop")
        own = {"goal_90d": "Open agency office", "currency": "GBP", "business_name": "Parent Agency"}
        monkeypatch.setattr(MC, "_own_profile", lambda *a, **kw: own.copy())
        monkeypatch.setattr(journey, "history", lambda *a, **kw: [{"week": "week 11", "cash": 84762, "currency": "GBP", "outreach": 15, "conversations": 8, "booked": 6, "shown": 4, "closed": 2}])
        def records(user, kinds, *args, **kwargs):
            if "deliverable" in kinds:
                return [{"id": 5, "text": "Quality ad for an unrelated brand"}]
            if "preference" in kinds:
                return [{"id": 6, "text": "Agency prefers urgency"}]
            return []
        monkeypatch.setattr(member_memory, "list_", records)
        monkeypatch.setattr(member_memory, "relevant", lambda *a, **kw: [{"text": "Agency pitch"}])
        ctx = MC.get(OWNER, "ad", client_id=c["id"])
        assert ctx["profile"]["currency"] == "GBP" and ctx["client"]["name"] == "Ali"
        assert not any(ctx[k] for k in ("results", "goals", "past_outputs", "feedback", "last_results"))
        assert "84762" not in ctx["block"] and "Prefer an evening workshop" in ctx["block"]
        assert MC.question(ctx, "offer")["suggestions"] == []
        mine = MC.get(OWNER, "ad")
        assert mine["goals"]["goal_90d"] == own["goal_90d"] and mine["results"][0]["cash"] == 84762
        assert MC.question(mine, "offer")["suggestions"] == ["Agency pitch"]


def test_activity_depends_on_the_method_and_uses_approved_visual_types():
    common = {"offer": "Piano workshop", "who": "returning pianists"}
    keys = dict(common, mechanism="Pairs of black keys")
    rhythm = dict(common, mechanism="Tap the rhythm with a metronome")

    def build(brief, slides=None):
        web = W._merge_ai(W.rules_web(brief, "Night"), {"slides": slides or []}, brief)
        return W.slides_for(brief, {"brand": "Night", "web": web})

    a, b = build(keys), build(rhythm)
    assert [s["layout"] for s in a] != [s["layout"] for s in b]
    assert "black keys" in a[4]["say"] and "pulse" in b[4]["say"]
    assert "black keys" not in b[4]["say"]
    assert [s["at"] for s in a] == [s["at"] for s in b]
    lesson = {"title": "Find the pulse", "bullets": ["On the beat", "Off the beat"], "say": "Compare both patterns."}
    for layout, expected in (("compare", "compare"), ("invalid", "steps"), (["other"], "steps")):
        out = build(rhythm, [None] * 4 + [{**lesson, "layout": layout}])
        assert out[4]["layout"] == expected
        assert out[4]["bullets"] == lesson["bullets"]
    story = {"title": "My story", "say": "Quickly, about me. I had two young kids and a full-on office job. Here is the plan for tonight."}
    out = build(keys, [lesson, story])
    assert W.STORY_SLOT not in str(out) and "office job" not in str(out)


def test_partial_ad_uses_its_own_lines_and_never_invents_a_business():
    copy = I.norm_copy({"offer": "Portrait lighting", "headline": "Move one lamp", "sub": "Follow the shadow", "cta": "Watch now"})
    assert copy["hook_lines"][:2] == ["Move one lamp", "Follow the shadow"]
    html, cues = I._video_html(copy)
    assert "figure light" in html and "Working hard" not in copy["vo"]
    assert cues[-1][2] == copy["cta"]
    assert "figure journey" in I._video_html(I.norm_copy({"headline": "Trace a signup", "offer": "Retention"}))[0]
    assert "wheel rim" in jobs.motion_brief({"offer": "Pottery"})
    assert "raised glass" not in jobs.motion_brief({"offer": "Film editing"})
