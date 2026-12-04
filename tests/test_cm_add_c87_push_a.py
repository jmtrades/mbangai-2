"""Addendum c87a9f85, first push: P0-9 ledger text + price/rule mismatches, P0-5 lead search quality and no browser charge, P0-3 lesson
titles on core-topic answers, P0-7 provenance for real report figures, P0-4 first-call chunking, E-12 dead code. No network, no AI."""
import ast
import pathlib

from operator_ai import credits, guardrails, prospect_finder as pf, completeness as C, agent_web, agent_loop, member_method
from operator_ai.agents import coach

ROOT = pathlib.Path(__file__).resolve().parents[1]


# ---------------------------------------------------------------- P0-9
LIVE_ROWS = ["6 browser_minute browser session", "settled at 70 of 420 held 1 min, closed",
             'AI chat: "find me fitness coaches" (thread 5, message 24)', "released: action didn't run"]


def test_p09_member_detail_drops_internal_text():
    for raw in LIVE_ROWS:
        d = credits.member_detail(raw)
        for bad in ("browser_minute", "settled at", " held", "closed", "thread 5", "message 24", "released:"):
            assert bad not in d, (raw, d)
    assert credits.member_detail("settled at 70 of 420 held 1 min, closed") == "Unused credits from this action given back"
    assert credits.member_detail('AI chat: "find me fitness coaches" (thread 5, message 24)') == 'AI chat: "find me fitness coaches"'
    assert credits.member_detail("Coach answer: how do I price my offer") == "Coach answer: how do I price my offer"


def test_p09_rules_payload_matches_pricing(monkeypatch):
    from operator_ai import usage
    monkeypatch.setattr(credits, "_v2", lambda: True)
    monkeypatch.setattr(credits, "_rollover_pct", lambda plan: 50)
    paid, free = credits._rules("growth"), credits._rules("free")
    assert paid["answer_max"] == usage.answer_cap()
    # next-da246 F-07 (agreed spec): the one sentence from price_book.rollover_text, split paid / free
    assert paid["rollover_pct"] == 50 and "half" in paid["rollover_text"] and "roll over once" in paid["rollover_text"]
    assert free["rollover_pct"] == 0 and free["rollover_text"] == "Free credits don't roll over."


def test_p09_public_pricing_and_credits_page_say_the_same_rule():
    pp = (ROOT / "operator_ai" / "public_pages.py").read_text(encoding="utf-8")
    assert "price_book.rollover_text(True)" in pp   # next-da246 F-07: one source
    # v6 (copy brief t914ua0): /pricing no longer describes a free plan, so it drops the free rollover sentence
    assert "price_book.rollover_text(False)" not in pp
    tsx = (ROOT / "web" / "src" / "views" / "Credits.tsx").read_text(encoding="utf-8")
    assert "doesn't carry over" not in tsx.replace("d.rollover_text", "")   # the page reads the rule, it doesn't hardcode one
    assert "up to {fmt(d.answer_max" in tsx and "d.actions" in tsx   # coach "up to N" and the price book (Image 140), not old rates


# ---------------------------------------------------------------- P0-5
def test_p05_live_junk_is_not_a_prospect():
    junk = [{"url": "https://www.colorado.edu/recreation/fitness", "title": "Fitness Coaches | Campus Recreation"},
            {"url": "https://www.crunch.com/", "title": "Crunch Fitness - Personal Training"},
            {"url": "https://dictionary.cambridge.org/dictionary/english/coach", "title": "COACH | meaning in the Cambridge English Dictionary"},
            {"url": "https://example.io/x", "title": "No relevant data found"}]
    for c in junk: assert pf.not_a_person(c), c
    assert not pf.not_a_person({"url": "https://janefit.co", "title": "Jane | Online fitness coach for busy mums", "snippet": "Book a call"})


def test_p05_find_drops_junk_before_scoring():
    hits = [{"url": "https://www.crunch.com/", "title": "Crunch Fitness", "snippet": "fitness coaches and trainers"},
            {"url": "https://janefit.co/", "title": "Jane | Online fitness coach for busy mums", "snippet": "1:1 coaching programme. Book a call"}]
    rep = {}
    rows = pf.find({"niche": "fitness coaches"}, ["website"], limit=5, enrich_pages=False, search=lambda q, n: hits, report=rep)
    assert [r["url"] for r in rows] == ["https://janefit.co/"]
    assert any(x["source_limitation"] == "not_a_person" for x in rep["refused"])


def test_p05_lead_asks_route_to_lead_search_not_research(monkeypatch):
    from operator_ai import agent
    u = {"role": "owner"}
    for t in ("Find me fitness coaches doing $20k/mo", "search for fitness coaches doing $20k/mo"):
        plan = agent_web.fast(t, 1, u)
        assert plan and plan[0]["calls"][0]["tool"] == "prospect_find", t
    assert agent_web.fast("get me 5 leads", 1, u) is None          # platform owner: the agent.py find_leads + outreach path stays
    monkeypatch.setattr(agent, "client", lambda: True)              # a member workspace: a bare leads ask is the lead search too
    assert agent_web.fast("get me 5 leads", 1, u)[0]["calls"][0]["tool"] == "prospect_find"
    assert agent_web.fast("how do I find leads?", 1, u) is None
    assert "prospect_find" not in agent_loop.FALLBACK            # a failed lead search never falls back to browsing
    assert set(agent_loop.BROWSER_TOOLS) >= {"research", "browse"} and "prospect_find" in agent_loop.LEAD_TOOLS


# ---------------------------------------------------------------- P0-3
def test_p03_related_lessons_line_is_neutral():
    ev = [{"title": "Jeremy Haynes VSL structure (Kajabi module 4).txt"}, {"title": "VSL hooks that hold attention"}, {"title": "x"}]
    line = coach.related_lessons_line(ev)
    assert line.startswith("_Related lessons: ") and "VSL structure" in line and "VSL hooks" in line
    for bad in ("Jeremy", "Haynes", "Kajabi", ".txt", "module 4"): assert bad not in line
    assert coach._has_lesson_line("Answer.\n\n" + line) and not coach._has_lesson_line("Plain answer.")
    assert member_method.neutral_title("Haynes webinar") == "webinar"


# ---------------------------------------------------------------- P0-7
def test_p07_unsourced_report_figure_is_held():
    meta = {"report": True, "prospect_facing": False, "provenance": [{"name": "New leads", "value": 3}]}
    g = guardrails._check_item(meta, "Weekly report", "New leads: 3. Revenue this week: $12,400.")
    assert g["blocked"] and any(f["rule"] == guardrails.UNSOURCED_FIGURE and "$12,400" in f["match"] for f in g["flags"])
    assert guardrails.PLAIN_RULE[guardrails.UNSOURCED_FIGURE] == "a figure in this report has no source"
    ok = guardrails._check_item({**meta, "provenance": [{"name": "Revenue", "value": "$12,400"}, {"name": "New leads", "value": 3}]},
                                "Weekly report", "New leads: 3. Revenue this week: $12,400.")
    assert not any(f["rule"] == guardrails.UNSOURCED_FIGURE for f in ok["flags"])


def test_p07_weekly_report_queue_item_carries_provenance():
    src = (ROOT / "operator_ai" / "weekly_report.py").read_text(encoding="utf-8")
    assert '"report": True, "provenance": rep["numbers"]' in src


# ---------------------------------------------------------------- P0-4
def test_p04_first_call_writes_the_first_chunk_only():
    line = C.lock_line((7, "story"), first=4)
    assert "only storys 1 to 4" in line.lower() or "only storys 1 to 4" in line.lower().replace("stories", "storys")
    assert "Story 5" not in line and "'Story 4: ...'" in line
    assert C.lock_line((3, "email"), first=4).startswith("The request asks for exactly 3 emails: write all 3")


# ---------------------------------------------------------------- E-12
def test_e12_api_meta_base_has_no_dead_code():
    tree = ast.parse((ROOT / "operator_ai" / "api_meta.py").read_text(encoding="utf-8"))
    fn = next(n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == "_base")
    assert isinstance(fn.body[-1], ast.Return) and not any(isinstance(n, ast.Name) and n.id == "root" for n in ast.walk(fn))
    assert "ruff" in (ROOT / "requirements-dev.txt").read_text(encoding="utf-8")
