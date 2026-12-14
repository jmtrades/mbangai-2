"""Live retest after PR #17. Each test names the failure a signed-in member still hit."""
import os
os.environ.setdefault("OPERATOR_DISABLE_LLM", "1")

from operator_ai import deep_research as DR, full_build, goal_engine as GE, member_face as MF
from operator_ai import client_memory as CM, tenancy
from operator_ai.areas import clients as clients_area
from tests.exec_fakes import OWNER, tenant


def test_a_question_that_asks_for_the_work_is_still_a_goal():
    q = "can you get me more clients?"
    assert GE.advice_not_goal(q) is False
    assert GE.advice_not_goal("What should I change first this week?") is True
    built = GE.route_chat(q, 1, OWNER)
    assert built and built[0]["calls"][0]["tool"] == "goal_engine_intake"
    assert GE.route_chat("how do I get 10 booked calls a month?", 1, OWNER) is None


def test_demo_prefix_stays_in_the_name_the_member_gave():
    raw = "Add new DEMO Zorblax Fictional Coaching Test Co"
    assert DR.parse_target(raw)["name"].startswith("DEMO Zorblax")
    tool, args = clients_area.parse(raw, OWNER)
    assert tool == "client_add" and args["name"].startswith("DEMO Zorblax")
    assert "Fictional" in args["name"]


def test_unrelated_people_are_not_research_sources():
    target = {"name": "DEMO Zorblax Fictional Coaching", "domain": "", "query": "DEMO Zorblax Fictional Coaching"}
    assert DR.source_on_target({"url": "https://www.linkedin.com/in/someone-else", "title": "Someone Else", "snippet": "Coach"}, target) is False
    assert DR.source_on_target({"url": "https://x.com/randomperson", "title": "Random Person", "snippet": "posts"}, target) is False
    assert DR.source_on_target({"url": "https://x.com/zorblax", "title": "Zorblax", "snippet": "coaching"}, target) is True


def test_a_saved_dossier_marks_research_done():
    with tenancy.use(tenant()):
        row, _ = CM.add(OWNER, "DEMO Zorblax Fictional Coaching", None, research=False)
        assert row["research_status"] in (None, "none")
        got = CM.attach_dossier(OWNER, row["id"], "They coach founders.", [{"n": 1, "url": "https://example.com/z", "title": "Zorblax"}])
        assert got["research_status"] == "done"


def test_webinar_offer_is_the_members_and_the_deck_is_built(tmp_path, monkeypatch):
    spine = full_build.pin_webinar_offer({"offer_name": "Apex Mindset System"}, "offer: 12-week coaching", "build my webinar")
    assert spine["offer_name"] == "12-week coaching"
    invented = full_build.pin_webinar_offer({"offer_name": "Apex Mindset System"}, "", "build my webinar")
    assert invented["offer_name"] == "[your offer]"
    monkeypatch.setattr(full_build, "FILES", tmp_path)
    title, slides = full_build.rules_webinar_slides(offer="12-week coaching", who="founders", topic="their first clients")
    deck = full_build.deck_files(slides, title, "retest-deck", footer="Edit in your own words")
    assert deck.get("html") == "deck.html" and (tmp_path / "retest-deck" / "deck.html").is_file()
    assert len(slides) >= 20
    assert any("12-week coaching" in str(s) for s in slides)


def test_workspace_owner_is_filtered_and_ordinary_lesson_stays():
    assert "lesson" in MF.scrub("the lesson I learned from my own clients").lower()
    gone = MF.scrub("See lesson 4 and module 2 and the SOP.")
    assert "lesson" not in gone.lower() and "module" not in gone.lower() and "sop" not in gone.lower()
    with tenancy.use(tenant()):
        assert MF.for_member({"role": "owner", "username": "vip"}) is True
        assert "gohighlevel" not in MF.scrub_if_member("Built in GoHighLevel.", {"role": "owner"}).lower()
    assert MF.for_member({"role": "owner", "username": "platform"}) is False


def test_goals_short_path_and_double_slash_home():
    from fastapi.testclient import TestClient
    from operator_ai.app import app
    c = TestClient(app, raise_server_exceptions=False)
    r = c.get("/api/goals")
    assert r.status_code != 404
    assert "Not available in your workspace" not in r.text
    home = c.get("//")
    assert home.status_code != 404


def test_render_opens_the_port_before_the_index_and_checks_ready(monkeypatch):
    from operator_ai import app as A
    monkeypatch.setenv("OPERATOR_ENV", "production")
    monkeypatch.setenv("RENDER", "true")
    monkeypatch.delenv("OPERATOR_INDEX_BACKGROUND", raising=False)
    assert A.index_in_background() is True
    text = open("render.yaml", encoding="utf-8").read()
    assert "healthCheckPath: /ready" in text
