"""PR 61, section C: plan() agrees with the chat for every role, and no scrub path leaves a lesson title. Offline."""
import pytest
from operator_ai import agent, export_clean, llm, member_face
from tests.test_chat_media_edits import chat, post  # noqa: F401


@pytest.fixture(autouse=True)
def offline(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda *a, **k: False); monkeypatch.setattr(llm, "_proxied", lambda *a, **k: False)


def _plan(text, role="owner"): return agent.plan(text, None, {"username": f"{role}_demo", "role": role})[0]
def _tools(text, role="owner"): return [c["tool"] for c in _plan(text, role).get("calls") or []]


# ------------------------------------------------------------------ C1
@pytest.mark.parametrize("role", ["owner", "coach", "student", "client"])
@pytest.mark.parametrize("ask", ["pause my ads", "stop my campaigns", "pause my ad sets"])
def test_pausing_live_ads_is_the_same_plan_for_every_role(role, ask):
    assert _tools(ask, role) == ["meta_pause"]


@pytest.mark.parametrize("role", ["owner", "student"])
@pytest.mark.parametrize("ask", ["pause my ads job", "pause autopilot"])
def test_naming_the_job_is_not_the_live_ads(role, ask):
    assert "meta_pause" not in _tools(ask, role) or role == "owner" and ask == "pause my ads job"   # the chat's control step takes these before any plan


@pytest.mark.parametrize("ask", ["pause my ads", "stop my campaigns"])
def test_a_student_is_told_who_can_pause_and_nothing_starts(chat, monkeypatch, ask):  # noqa: F811
    from operator_ai import meta_ads
    seen = []; real_tool, real_turn = agent._call_tool, agent.run_turn
    monkeypatch.setattr(agent, "_call_tool", lambda turn, sid, c, user: seen.append(c["tool"]) or real_tool(turn, sid, c, user))
    monkeypatch.setattr(agent, "run_turn", lambda tid, mid, user, text: real_turn(tid, mid, {**user, "role": "student"}, text))
    monkeypatch.setattr(meta_ads, "request_pause", lambda *a, **k: pytest.fail("a student's message reached the ad account"))
    _, m = post(chat, ask, [])
    assert seen == ["meta_pause"]
    t = m["text"].lower()
    assert "workspace owner" in t and "nothing has changed" in t and "ad set" in t and "ads job" not in t, m["text"]
    assert not any(e.get("t") in ("card", "deliverable") for e in m["meta"]["events"])


def test_pause_my_ads_job_still_pauses_the_job(chat, monkeypatch):  # noqa: F811
    seen = []; real = agent._call_tool
    monkeypatch.setattr(agent, "_call_tool", lambda turn, sid, c, user: seen.append(c["tool"]) or real(turn, sid, c, user))
    post(chat, "pause my ads job", [])
    assert "meta_pause" not in seen and "build" not in seen


# ------------------------------------------------------------------ C2
STAGES = [("set up a pipeline with stages: new lead, booked, showed, closed", ["new lead", "booked", "showed", "closed"]),
          ("set up a pipeline with stages: New Lead -> Booked -> Showed -> Closed Won", ["new lead", "booked", "showed", "closed won"])]


@pytest.mark.parametrize("role", ["owner", "student"])
@pytest.mark.parametrize("ask", [a for a, _ in STAGES] + ["Set up my CRM pipeline"])
def test_a_pipeline_ask_plans_the_pipeline(role, ask):
    assert _plan(ask, role)["action"] != "clarify" and _tools(ask, role) == ["crm_setup"]


@pytest.mark.parametrize("ask", ["what's in my pipeline?", "write me an email about my sales pipeline", "review my pipeline"])
def test_other_pipeline_asks_do_not_set_one_up(ask):
    assert "crm_setup" not in _tools(ask)


@pytest.mark.parametrize("ask, want", STAGES)
def test_the_planned_tool_gives_the_chat_answer(chat, ask, want):  # noqa: F811
    _, m = post(chat, ask, [])

    class T:
        user_text = ask; out = ""
        def step(self, *a, **k): pass
        def emit(self, *a, **k): pass
        def say(self, t, *a, **k): self.out += t
    t = T(); assert agent.TOOLS["crm_setup"](t, "s1", {"tool": "crm_setup"}, {"username": "owner", "role": "owner"})["final"]
    for text in (m["text"].lower(), t.out.lower()):
        at = [text.index(f"| {s} |") for s in want]
        assert at == sorted(at) and "4-stage pipeline, in the order you gave" in text


# ------------------------------------------------------------------ C3
REVIEW = "Score 60/100.\n\n_From your programme: Programme, Webinar Funnels, 03:10_"


@pytest.mark.parametrize("clean", [member_face.scrub, lambda t: member_face.scrub_if_member(t, {"username": "s", "role": "student"}),
                                   lambda t: export_clean.clean(t, {"username": "s", "role": "student"}), lambda t: export_clean.clean(t, {"username": "o", "role": "owner"}),
                                   member_face.presentation], ids=["scrub", "scrub_if_member", "member export", "owner export", "presentation"])
def test_no_path_leaves_the_lesson_title(clean):
    out = clean(REVIEW)
    assert "programme" not in out.lower() and "Webinar Funnels" not in out and "03:10" not in out and "Score 60/100." in out


def test_scrub_keeps_links_and_plain_words():
    assert member_face.scrub("Open /s/6c5d42fb594c to preview it.") == "Open /s/6c5d42fb594c to preview it."
    assert member_face.scrub("Your SOP for onboarding is ready.") == "Your process for onboarding is ready."
    out = member_face.scrub("See https://x.co/a_From_b_lesson_c now.\n\n_Related lesson: https://x.co/l, 01:00_\n\nNext step.")
    assert "https://x.co/a_From_b_lesson_c" in out and "Related" not in out and "x.co/l," not in out and "Next step." in out
