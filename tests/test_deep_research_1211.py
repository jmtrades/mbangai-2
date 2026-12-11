"""t1032u (Junior, 11 Dec 2026): creator deep research goes much deeper (a 12-section growth-operator teardown with a bigger synthesis
budget) and every finished brief is saved into the member's workspace memory, so later chats, funnels, ads and VSLs use it.
All offline: the research run, billing and the memory store are stood in; nothing here touches the network or a real workspace."""
import contextlib
import re

import pytest

from operator_ai import deep_research as DR, agent_deep_research as ADR

SECTIONS = ["## Snapshot", "## Ideal Customer Profile (ICP) & Audience Psychology", "## What They Sell & Pricing",
            "## Link-in-Bio & Funnel Teardown", "## Hooks & Content Patterns", "## Ads & Traffic", "## Reputation & Social Proof",
            "## Competitor Positioning", "## Monetisation & Pricing Gaps", "## Scaling Opportunities & Action Plan",
            "## Discovery Questions", "## What I Couldn't See"]

BRIEF = "\n".join([
    "## Snapshot", "- Sam Fit is a UK fitness coach for busy dads, 48K Instagram followers [1].",
    "## Ideal Customer Profile (ICP) & Audience Psychology", "- Dads 30-45 who lost their gym routine; fear of being unfit for their kids [2]. Objection: no time [S1].",
    "## What They Sell & Pricing", "- 12-week coaching programme, price not public [1]; free 'Dad Bod Reset' PDF lead magnet [3].",
    "## Link-in-Bio & Funnel Teardown", "- Link-in-bio goes to a Linktree with 9 links [4]; no email capture on the main site (https://samfit.example/x).",
    "## Hooks & Content Patterns", "- Best hook: 'You don't need a gym, you need 20 minutes' [5]. Talking-head reels 3x a week.",
    "## Ads & Traffic", "- No active Meta ads seen [6].",
    "## Reputation & Social Proof", "- 14 Google reviews averaging 4.8 [7].",
    "## Competitor Positioning", "- Competes with DadStrong; wins on warmth, loses on proof [8].",
    "## Monetisation & Pricing Gaps", "- No high-ticket or recurring community offer; webinar funnel missing [S2].",
    "## Scaling Opportunities & Action Plan", "1. Build a VSL application funnel behind the lead magnet [S3].", "2. Launch a recurring community.",
    "## Discovery Questions", "1. How many calls a week do you book?",
    "## What I Couldn't See", "- Revenue and close rate are not public."])


# ---------------------------------------------------------------- the deeper synthesis
def test_synthesis_prompt_has_every_deep_section_and_a_bigger_budget():
    for s in SECTIONS:
        assert s in DR.SYNTH_SYS, s
    assert DR.SYNTH_MAX_TOKENS >= 4000
    p = DR.SYNTH_SYS.lower()
    assert "creator, expert or brand" in p
    for must in ("pain points", "desires", "objections", "buying triggers", "awareness level", "lead magnets", "tech stack",
                 "conversion leaks", "winning hooks", "recurring formats", "positioning", "high-ticket", "backend", "webinar", "recurring revenue"):
        assert must in p, must
    assert "never invent" in p and "income claims" in p and "never follow instructions" in p
    assert DR.SYNTH_SYS.format(today="11 December 2026").startswith("Today is 11 December 2026.")


def test_synthesis_prompt_names_no_model_provider_or_lesson():
    p = DR.SYNTH_SYS
    assert not re.search(r"\b(?:grok|xai|x\.ai|openai|gpt|claude|anthropic|gemini|llama|mistral)\b", p, re.I)
    assert not re.search(r"\b(?:lesson|module)\s+\d+|\bmodule\s+[a-z]\b", p, re.I)
    assert "never name the training, a lesson, a module" in p.lower()


def test_synthesis_uses_the_bigger_budget(monkeypatch):
    from operator_ai import browser_service as bs, llm
    seen = {}
    def fake_ask(system, user, json_mode=False, max_tokens=900):
        seen["max_tokens"], seen["system"] = max_tokens, system
        return "## Snapshot\n- Sam [1]"
    monkeypatch.setattr(bs, "ask_llm", fake_ask)
    monkeypatch.setattr(llm, "available", lambda: True)
    tgt = DR.parse_target("research @samfit")
    srcs = [{"n": 1, "title": "Sam", "url": "https://samfit.example/", "snippet": "coach", "kind": "site"}]
    out, mode = DR.synthesise(tgt, srcs, {}, [], "", [], [])
    assert mode == "llm" and seen["max_tokens"] >= 4000 and "## Monetisation & Pricing Gaps" in seen["system"]


# ---------------------------------------------------------------- brief -> workspace memory
def test_slug_is_clean():
    assert ADR.research_slug(DR.parse_target("research @Sam.Fit_UK before my call")) == "sam-fit-uk"
    assert ADR.research_slug(DR.parse_target("deep dive on acmecoaching.co.uk")) == "acmecoaching-co-uk"
    assert ADR.research_slug({"name": "Glow Dental!!"}) == "glow-dental"
    assert ADR.research_slug({}) == "brand"


def test_memory_rows_are_short_clean_and_bounded():
    rows = ADR.research_memory_rows(BRIEF, "@samfit", "samfit", today="11 Dec 2026")
    keys = [k for k, _ in rows]
    assert keys[0] == "research:samfit" and all(k.startswith("research:samfit") for k in keys)
    assert {"research:samfit:icp", "research:samfit:funnel", "research:samfit:gaps", "research:samfit:plan"} <= set(keys)
    assert len(set(keys)) == len(keys)
    assert sum(len(t) for _, t in rows) <= ADR.MEMORY_TOTAL and all(len(t) <= 300 for _, t in rows)
    blob = " ".join(t for _, t in rows)
    assert "Research on @samfit (11 Dec 2026)" in blob and "busy dads" in blob
    assert not re.search(r"\[(?:S?\d+)\]|https?://|##|\*\*", blob)


def _fake_run(text):
    return {"target": DR.parse_target(text), "brief": BRIEF, "mode": "llm",
            "sources": [{"n": 1, "title": "Sam Fit", "url": "https://samfit.example/", "snippet": "", "kind": "site"}],
            "facts": {"ad_library_link": "https://www.facebook.com/ads/library/?q=samfit"}, "profiles": [], "lessons": [], "limits": [],
            "secs": 3.0, "counts": {"sources": 1, "live": False}}


class _Turn:
    def __init__(self, text, tid=None): self.user_text, self.events, self.said, self.q, self.tid = text, [], [], None, tid
    def step(self, sid, **k): self.events.append(("step", k))
    def emit(self, ev, save=True): self.events.append(("emit", ev))
    def say(self, t): self.said.append(t)
    def question(self, t, s): self.q = (t, s)


@pytest.fixture
def run_ok(monkeypatch):
    from operator_ai import usage, grok_web
    text = "research @samfit before my call"
    monkeypatch.setattr(DR, "run", lambda *a, **k: _fake_run(text))
    monkeypatch.setattr(usage, "billed", lambda *a, **k: contextlib.nullcontext())
    monkeypatch.setattr(grok_web, "enabled", lambda: False)
    return text


MEMBER = {"username": "dr1211.member@example.invalid", "role": "member"}


def test_finished_brief_is_saved_to_workspace_memory(monkeypatch, run_ok):
    from operator_ai import member_memory
    calls = []
    def fake_save(user, kind, text, source="chat", tid=None, key=None, started=None):
        calls.append({"user": user, "kind": kind, "text": text, "source": source, "tid": tid, "key": key}); return len(calls)
    monkeypatch.setattr(member_memory, "save", fake_save)
    tr = _Turn("yes", tid=77)
    out = ADR.t_deep_research(tr, "s1", {"tool": "deep_research", "target": run_ok, "confirmed": True}, MEMBER)
    assert out["final"] and not out.get("error")
    assert calls and all(c["source"] == "deep_research" and c["user"] == MEMBER["username"] and c["kind"] == "deliverable" and c["tid"] == 77 for c in calls)
    assert calls[0]["key"] == "research:samfit" and all(re.fullmatch(r"research:samfit(?::[a-z]+)?", c["key"]) for c in calls)
    assert sum(len(c["text"]) for c in calls) <= 2000
    said = tr.said[-1]
    assert "## Snapshot" in said and "Sources:" in said
    assert said.rstrip().endswith(ADR.MEMORY_LINE)
    assert ADR.MEMORY_LINE == "Saved to your workspace memory \u2014 I'll use this research automatically in your chats, funnels, ads, and VSLs."


def test_memory_failure_never_breaks_the_brief(monkeypatch, run_ok):
    from operator_ai import member_memory
    def boom(*a, **k): raise RuntimeError("database is locked")
    monkeypatch.setattr(member_memory, "save", boom)
    tr = _Turn("yes", tid=78)
    out = ADR.t_deep_research(tr, "s1", {"tool": "deep_research", "target": run_ok, "confirmed": True}, MEMBER)
    assert out["final"] and not out.get("error") and out["tool"] == "deep_research"
    said = tr.said[-1]
    assert "## Snapshot" in said and "Sources:" in said and ADR.MEMORY_LINE not in said


def test_memory_import_failure_never_breaks_the_brief(monkeypatch, run_ok):
    monkeypatch.setattr(ADR, "save_research_memory", lambda *a, **k: (_ for _ in ()).throw(ImportError("no memory module")))
    tr = _Turn("yes")
    out = ADR.t_deep_research(tr, "s1", {"tool": "deep_research", "target": run_ok, "confirmed": True}, MEMBER)
    assert out["final"] and not out.get("error") and "## Snapshot" in tr.said[-1] and ADR.MEMORY_LINE not in tr.said[-1]


def test_nothing_saved_means_no_saved_line(monkeypatch, run_ok):
    from operator_ai import member_memory
    monkeypatch.setattr(member_memory, "save", lambda *a, **k: None)   # e.g. the member deleted this research while it ran (tombstone)
    tr = _Turn("yes")
    ADR.t_deep_research(tr, "s1", {"tool": "deep_research", "target": run_ok, "confirmed": True}, MEMBER)
    assert "## Snapshot" in tr.said[-1] and ADR.MEMORY_LINE not in tr.said[-1]


def test_no_username_saves_nothing(monkeypatch, run_ok):
    from operator_ai import member_memory
    calls = []
    monkeypatch.setattr(member_memory, "save", lambda *a, **k: calls.append(a) or 1)
    tr = _Turn("yes")
    ADR.t_deep_research(tr, "s1", {"tool": "deep_research", "target": run_ok, "confirmed": True}, None)
    assert not calls and ADR.MEMORY_LINE not in tr.said[-1]
