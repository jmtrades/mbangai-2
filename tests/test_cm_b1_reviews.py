"""Fix-all 81b79317 P1-1 (R6: ad review "Not shown" rows, verdict written from the final statuses), P1-2 (R15: a page that isn't the
member's funnel is said to be so) and P1-4 (R8: no off-topic filler after a not-covered answer). No network, no model calls: every
fetch and every model answer is faked."""
import re
from pathlib import Path

import pytest

from operator_ai import llm, member_context, tenancy, tools
from operator_ai.agents import coach, reviewer as RV
from tests.test_addendum_g_reviews_credits import _offline, _wait, member  # noqa: F401  (member is a pytest fixture)

ROOT = Path(__file__).resolve().parents[1]
AD = ("Busy dads over 40: get strong in 20 minutes a day. No gym needed, just a plan that fits around your week. "
      "Book a free call.")
AD_CRIT = [{"key": "hook", "score": 8, "issue": "Calls out the buyer.", "quote": "Busy dads over 40", "fix": "Keep it.", "refs": []},
           {"key": "avatar", "score": 4, "issue": "No amplifier.", "quote": "", "fix": "Name the problem.", "refs": []},          # no evidence
           {"key": "structure", "score": 8, "issue": "Hook, body, ask.", "quote": "No gym needed, just a plan that fits around your week",
            "fix": "", "refs": []},
           {"key": "cta", "score": 8, "issue": "One ask.", "quote": "Book a free call", "fix": "", "refs": []},
           {"key": "specificity", "score": 5, "issue": "Could be sharper.", "quote": "", "fix": "", "refs": []},               # no evidence
           {"key": "language", "score": 8, "issue": "Human.", "quote": "", "fix": "", "refs": []},
           {"key": "awareness", "score": 3, "issue": "Wrong level.", "quote": "", "fix": "", "refs": []}]                     # no evidence
BAD_VERDICT = "It skips the process and has two CTAs. The hook calls out dads over 40 well."


def _fake_model(monkeypatch, criteria, summary=BAD_VERDICT, verdict=BAD_VERDICT):
    from operator_ai import deep_review
    monkeypatch.setattr(tools, "search", lambda *a, **k: [])
    monkeypatch.setattr(RV, "programme_evidence", lambda *a, **k: [])
    monkeypatch.setattr(deep_review, "work", lambda *a, **k: {"verdict": verdict, "fixes": [], "next_moves": [], "rewrite": ""})

    def chat(system, user, **kw):
        if "Work Reviewer" not in system: raise llm.LLMError("not this call")
        return {"criteria": criteria, "summary": summary, "top_fixes": ["Name the problem."], "rewrite": ""}, 1.0
    monkeypatch.setattr(llm, "chat", chat)


def _owner():
    from tests.test_v2 import client
    client("owner")


# ------------------------------------------------------------------------------------------------------------------------ P1-1
def test_short_ad_shows_not_shown_rows_and_a_verdict_from_the_final_statuses(monkeypatch):
    _owner(); _fake_model(monkeypatch, AD_CRIT)
    out = RV.run(AD, "ad", None)
    st = {c["key"]: c["status"] for c in out["criteria"]}
    shown = {c["key"]: c.get("shown_as") for c in out["criteria"]}
    assert st["structure"] == "pass" and st["cta"] == "pass" and st["hook"] == "pass"
    # a score under 7 with nothing quoted and no defined absence check is "Not shown", never a fail
    assert st["avatar"] == st["specificity"] == st["awareness"] == "not_assessable"
    assert sum(1 for v in shown.values() if v == "Not shown") >= 1 and shown["avatar"] == "Not shown"
    assert not any(c["status"] == "fail" and not c.get("quote") and not c.get("evidence") for c in out["criteria"])
    # the verdict mentions no passed criterion as a failure, and its CTA count is cta_asks()
    n = out["counts"]
    assert out["checks"]["cta_asks"] == 1
    for txt in (out["summary"], out["answer"], out["deep"]["verdict"]):
        low = txt.lower()
        assert "skips the process" not in low and "two ctas" not in low, txt
        assert f"passes {n['pass']} of {n['assessed']} rules" in low
        assert "one call to action" in low
    assert "calls out dads over 40" in out["summary"]                          # a consistent model sentence is kept
    # counts agree with the list
    assert n["pass"] == sum(s == "pass" for s in st.values()) and n["fail"] == sum(s == "fail" for s in st.values())
    assert n["not_assessable"] == sum(s == "not_assessable" for s in st.values()) and n["total"] == len(out["criteria"])
    assert out["score"] is not None


def test_a_fail_needs_a_quote_or_a_defined_absence_check():
    h = RV.heuristics("Get strong at home with a short plan that fits around a busy week of work and family life.", "ad")
    text = "Get strong at home with a short plan that fits around a busy week of work and family life."
    crit = [{"key": "cta", "score": 2, "quote": "", "issue": "No ask.", "weight": 15},                 # absence check: no CTA anywhere
            {"key": "avatar", "score": 3, "quote": "", "issue": "Vague.", "weight": 15},              # no quote, no check -> Not shown
            {"key": "structure", "score": 4, "quote": "a short plan that fits around a busy week", "issue": "Thin body.", "weight": 15}]
    RV.assess(crit, text, h, "ad")
    st = {c["key"]: (c["status"], c.get("shown_as")) for c in crit}
    assert st == {"cta": ("fail", None), "avatar": ("not_assessable", "Not shown"), "structure": ("fail", None)}
    assert "no call to action" in crit[0]["evidence"]


def test_a_rule_that_does_not_apply_is_not_applicable_and_out_of_the_score():
    text = "Busy dads over 40: get strong in 20 minutes. You get a weekly call and a simple training plan. Book a free call today."
    h = RV.heuristics(text, "funnel_page")
    crit = [{"key": "form", "label": "Application form", "score": 2, "quote": "", "issue": "", "weight": 15},
            {"key": "cta", "label": "Single CTA", "score": 8, "quote": "Book a free call today", "issue": "", "weight": 15},
            {"key": "headline", "label": "Headline", "score": 4, "quote": "Busy dads over 40", "issue": "", "weight": 20}]
    RV.assess(crit, text, h, "funnel_page")
    assert crit[0]["status"] == "not_assessable" and crit[0]["shown_as"] == "Not applicable" and "doesn't apply" in crit[0]["issue"]
    n = RV.counts(crit)
    assert n["not_applicable"] == 1 and n["assessed"] == 2
    assert RV.weighted(crit) == round((8 * 15 + 4 * 20) / 35 * 10)
    assert "Not applicable to this page" in RV.verdict_lines(crit, h, "funnel_page")


def test_chat_card_and_reviewer_page_show_not_shown_rows():
    src = (ROOT / "operator_ai/agent.py").read_text(encoding="utf-8")
    assert '"status": x.get("shown_as") or "Not shown"' in src
    ui = (ROOT / "web/src/views/Agent.tsx").read_text(encoding="utf-8")
    assert "notShown" in ui and '"Not shown"' in ui
    assert "c.shown_as" in (ROOT / "web/src/views/Reviewer.tsx").read_text(encoding="utf-8")


# ------------------------------------------------------------------------------------------------------------------------ P1-2
EXAMPLE = {"final_url": "https://example.com/", "status": 200, "title": "Example Domain", "wall": None,
           "text": "This domain is for use in illustrative examples in documents. You may use this domain in literature without prior "
                   "coordination or asking for permission. More information..."}
PROFILE = {"offer": "12-week strength coaching for busy dads", "niche": "fitness for dads over 40", "business_name": "Dad Fit 12"}
EX_CRIT = [{"key": "headline", "score": 3, "issue": "Says nothing.", "quote": "Example Domain", "fix": "", "refs": []},
           {"key": "cta", "score": 2, "issue": "No ask.", "quote": "", "fix": "", "refs": []},
           {"key": "proof", "score": 2, "issue": "None.", "quote": "", "fix": "", "refs": []}]


def test_example_com_is_not_taken_for_the_members_funnel(member, monkeypatch):
    from operator_ai import browser_service as BS
    monkeypatch.setattr(BS, "fetch", lambda url, **k: dict(EXAMPLE))          # no network: the fetch is stubbed
    monkeypatch.setattr(member_context, "profile", lambda *a, **k: dict(PROFILE))
    _fake_model(monkeypatch, EX_CRIT, summary="The page has no offer.", verdict="The page has no offer.")
    c = member["c"]
    r = c.post("/api/review", json={"text": "https://example.com", "kind": "funnel_page"})
    assert r.status_code == 200, r.text
    o = _wait(c, r.json()["run_id"])["output"]
    line = "This page doesn't look like your funnel (it's about Example Domain). Reviewed as-is."
    assert o["summary"].startswith(line) and line in o["answer"] and o["not_your_funnel"] == "Example Domain"


def test_the_members_own_page_gets_no_such_line(monkeypatch):
    _owner()
    monkeypatch.setattr(member_context, "profile", lambda *a, **k: dict(PROFILE))
    _fake_model(monkeypatch, EX_CRIT[:1] + [{"key": "cta", "score": 8, "issue": "", "quote": "Book a free call", "fix": "", "refs": []}],
                summary="Clear page.", verdict="Clear page.")
    text = "Dad Fit 12\n\nBusy dads over 40: get strong in 20 minutes, three times a week, with a coaching plan. Book a free call."
    out = RV.run(text, "funnel_page", "someone", source="https://dadfit.example/")
    assert "doesn't look like your funnel" not in out["summary"] and "not_your_funnel" not in out
    assert RV.not_your_funnel("Example Domain\n\nThis domain is for examples.", {}) is None        # nothing to compare: no claim


# ------------------------------------------------------------------------------------------------------------------------ P1-4
TT_Q = "How do I run TikTok Shop ads for my coaching offer?"
TT = ("General best practice for TikTok Shop ads: the Seller Centre dashboard shows your ad performance in one clean view. "
      "Keep your offer simple and test one change at a time. Link your payment processor before you launch. "
      "Write hooks that name the problem in the first line. Post daily and stay consistent.")


def test_tiktok_shop_answer_keeps_no_sentence_without_overlap_with_the_question():
    a = coach.honest_not_covered(TT, "TikTok Shop", TT_Q)
    assert a.startswith(coach.NOT_COVERED_LINE.format(what="TikTok Shop"))
    assert "payment processor" not in a.lower() and "stay consistent" not in a.lower()
    body = a.replace(coach.NOT_COVERED_LINE.format(what="TikTok Shop"), "").replace(coach.NOT_COVERED_BP, "").replace(coach.NOT_COVERED_REDIRECT, "")
    sents = [s for s in re.split(r"(?<=[.!?])\s+|\n+", body) if s.strip()]
    assert len(sents) <= 3
    qw = coach._qwords(TT_Q)
    assert all(qw & coach._qwords(s) for s in sents), sents
    assert coach.honest_not_covered(a, "TikTok Shop", TT_Q) == a                 # idempotent


def test_not_covered_without_overlap_keeps_only_the_honest_line():
    a = coach.honest_not_covered("Link your payment processor first. Post daily and stay consistent.", None, "What should my webinar title be?")
    assert a == coach.NOT_COVERED_LINE.format(what="this")
