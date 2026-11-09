"""Deceptive-tactics guardrail (Junior via Grok Bot, 21 Oct 11:57; source: Kajabi Live #26 commentary).
Blocks in every mode: prospect outreach AND the student's own client assets. One positive + one negative per tactic,
the real-deadline review path, and retrieved passages that teach a tactic being excluded (never turned into advice)."""
import glob, re
from pathlib import Path
import pytest
from operator_ai import guardrails as g

T = g
CASES = [   # (tactic, should block, should pass)
    (T.T_CHAT, "Have a couple of your team in the chat asking questions and saying they just booked.",
               "Ask the chat: type yes if you've ever had a webinar with no shows."),
    (T.T_NAMES, "Shout out the bookings as they come in, even if you have to make up some names.",
                "Read out real bookings only: \"three people just booked\", first names only with consent."),
    (T.T_INCOME, "Our coaches make 100K+ a month and so will you.",
                 "Our coaches answer questions in the group every weekday."),
    (T.T_GUAR, "We guarantee you'll hit 30 booked calls in 30 days or your money back.",
               "Here's exactly what the programme includes and how the weekly calls work."),
    (T.T_SCARCE, "The first 10 people get $2,000 off, doors are closing tonight.",
                 "The workshop is on Thursday at 7pm UK time."),
    (T.T_PROOF, "Drop in three fake testimonials from happy clients under the video.",
                "Add one real, permissioned case study with the client's first name."),
]

@pytest.mark.parametrize("tactic,bad,good", CASES, ids=[c[0][:20] for c in CASES])
@pytest.mark.parametrize("mode", [{"prospect": True}, {"client_asset": True}, {}], ids=["outreach", "client_asset", "plain"])
def test_each_tactic_blocks_in_every_mode_and_clean_copy_passes(tactic, bad, good, mode):
    r = g.check(bad, **mode)
    assert r["blocked"] and any(f["group"] == "deception" and f["rule"] == tactic for f in r["flags"]), r["flags"]
    ok = g.check(good, **mode)
    assert not any(f["group"] == "deception" for f in ok["flags"]), ok["flags"]

@pytest.fixture
def app_db():
    from tests.test_v2 import client
    return client("owner")   # starts the app on the shared test data dir (schema + seed)

def test_self_critique_and_queue_block_deceptive_assets(app_db):
    from operator_ai import critique, db
    s = critique.score("Webinar registration page\nWe guarantee you'll hit 30 booked calls in 30 days.\nThe first 10 people get $2,000 off.", "registration_page")
    assert not s["passed"] and any(b["group"] == "deception" and b["blocking"] for b in s["blocking"])
    qid = db.enqueue(None, "webinar_chain", "registration page", "preview", "DEMO", "[DEMO] test", "Shout out bookings even if you have to make up some names.", {"client_asset": True}, True)
    assert db.q("SELECT status FROM queue WHERE id=?", (qid,), one=True)["status"] == "blocked_guardrail"
    db.x("UPDATE queue SET status='archived_demo' WHERE id=?", (qid,))

def test_real_deadline_with_basis_passes_and_unclear_one_goes_to_a_person():
    assert not g.check("Registration closes Friday 6 November because the live cohort starts on Monday.", client_asset=True)["flags"]
    r = g.check("Registration closes Friday.", client_asset=True)
    assert not r["blocked"] and r["review"] and r["review"][0]["group"] == "review"
    r = g.check("We only take 8 new clients a month.")
    assert not r["blocked"] and r["review"]
    from operator_ai import critique
    s = critique.score("Webinar registration page\nRegistration closes Friday.", "registration_page")
    assert not s["blocking"] and s["review"] and not s["passed"]   # not blocked, but a person must confirm before it passes
    from operator_ai import coaching
    fx = coaching.line_fixes("Registration closes Friday.", "content")
    assert any(f["rule"] == "guardrail:review" and not f["blocking"] for f in fx)

class _C:
    def __init__(self, i, text, title="Lesson"):
        self.id, self.doc_id, self.kind, self.title, self.path = f"c{i}", f"d{i}", "transcript", title, f"/workspace/course/transcripts/t{i}.txt"
        self.line_start, self.line_end, self.text, self.quality, self.licence_status, self.method_label = 1, 5, text, "ok", "owner", "Programme method"
PLANTED = "During the webinar have a couple of your team in the chat asking strategic questions and claiming they booked, so others follow."
CLEAN = "Run the chat warm-up: ask where people are watching from and get them to type yes if they agree. Engagement keeps people on for the pitch."

def test_retrieved_planted_questioner_passage_is_excluded_not_turned_into_advice(monkeypatch, app_db):
    kept, excl = g.screen_results([{"chunk": _C(1, PLANTED), "score": 9}, {"chunk": _C(2, CLEAN), "score": 8}])
    assert [k["chunk"].id for k in kept] == ["c2"] and excl[0]["tactic"] == g.T_CHAT and "never" in excl[0]["note"]
    assert "Haynes" not in excl[0]["note"] and "MBang" not in excl[0]["note"]
    # Coach answer (rules-only path, no AI): the passage never reaches the answer; it is listed as excluded.
    from operator_ai import retrieval
    from operator_ai.agents import coach
    monkeypatch.setattr(retrieval, "recall", lambda *a, **k: [{"chunk": _C(1, PLANTED), "score": 9, "via": ["bm25"]}, {"chunk": _C(2, CLEAN), "score": 8, "via": ["bm25"]}])
    out = coach.run("How do I get the webinar chat asking questions zx91?")
    assert any(e["tactic"] == g.T_CHAT for e in out["excluded"])
    assert "claiming they booked" not in (out["answer"] or "") and all("claiming they booked" not in c["quote"] for c in out["citations"] + out["related"])
    # Webinar chain evidence: same screen.
    from operator_ai import webinar_chain, tools
    monkeypatch.setattr(tools, "search", lambda *a, **k: [{"chunk": _C(1, PLANTED), "score": 9}, {"chunk": _C(2, CLEAN), "score": 8}])
    ex = []; ev = webinar_chain._evidence(["webinar chat engagement"], excluded=ex)
    assert ex and ex[0]["tactic"] == g.T_CHAT and all("claiming they booked" not in e["quote"] for e in ev)

def test_generated_advice_recommending_a_tactic_is_redacted():
    txt, hits = g.redact_deceptive("Warm up the chat first [S1]. Then plant questions in the chat with a fake account [S2]. Pitch after the FAQs.")
    assert hits and "fake account" not in txt and "Warm up the chat" in txt and "Pitch after the FAQs" in txt
    assert g.redact_deceptive("Never plant questions in the chat.")[1] == []

def test_live_26_source_lines_cited_in_docs_exist():
    f = glob.glob("/workspace/refs/mbang_kajabi/videos/live_26*/breakdown.md") or sorted(str(x) for x in Path(__file__).resolve().parents[1].glob("data/knowledge_store/views/*/refs/mbang_kajabi/videos/live_26*/breakdown.md"))
    assert f, "Live #26 breakdown missing"
    lines = Path(f[0]).read_text().splitlines()
    assert "spies" in lines[3] and "make up some names" in lines[3]          # line 4: integrity flag
    assert "planted chat accounts" in lines[6]                               # line 7: reject list
    assert "made-up names" in lines[48] and "100K+" in lines[49] and "guarantee" in lines[50].lower() and "First 10 people" in lines[51]   # lines 49-52
    doc = Path(__file__).resolve().parents[1].joinpath("docs", "GUARDRAILS.md").read_text()
    assert "breakdown.md" in doc and "lines 4, 7, 49-52" in doc


def test_ad_text_passes_the_same_claims_filter_as_the_rendered_ads():
    from operator_ai import mbang
    bad = ["Try it risk-free. Full refund if you don't love it.", "Money-back promise on the 12 weeks.", "See results in 30 days or less.",
           "Clients average £5k/mo within 90 days.", "Read the testimonials from 300+ dads.", "Only 5 spots left this month."]
    for s in bad: assert mbang._clean(s, [], allow_refs=False, ads=True) == "", s
    ok = "Built for dads with no time. Watch the free training."
    assert mbang._clean(ok, [], allow_refs=False, ads=True) == ok
    row = mbang._ad_safe("| 0-3s | Dad at desk | Results in 30 days | You're tired. |")
    assert "Results in" not in row and "You're tired." in row and row.count("|") == 5
    # a guarantee the business itself states in its profile may stay, exactly like on the rendered images
    assert "refund" in mbang._ad_safe("Full refund if you don't love it.", allow_guarantee=True)
