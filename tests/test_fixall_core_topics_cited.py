"""Fix-all 81b79317 P0-3: a member asking about a core topic (VSL, webinar, offer, ads, DMs) got "The programme doesn't cover this"
on top of an answer built from the programme's method notes, and was charged a full coach answer for it. Now:

- an answer that rests on the programme's notes (course index) is never labelled not-covered: covered != "no", charge coach_answer;
- a genuinely uncovered topic (TikTok Shop, eval n01) keeps the honest line and costs 0 credits, with a labelled "No charge" row;
- OPERATOR_PROGRAMME_RETRIEVAL defaults ON (Junior, 14 Nov 2026): programme members' answers are grounded in the course index and
  cited by NEUTRAL lesson titles only (no Haynes, Jeremy, MBang module names, Kajabi, Wistia, Skool or provider names).

Everything is offline: the model and the course index are fixtures (the real knowledge store is never read)."""
import re, uuid
from types import SimpleNamespace as NS
import pytest
from operator_ai import tenancy, db, credits, llm, usage, config, index, retrieval, layers, member_method, mbang_method
from operator_ai.agents import coach

PW = "correct-horse-battery-1"
TX = config.TRANSCRIPTS_DIR.as_posix().rstrip("/")

# topic -> (question, [(lesson title, passage)], model answer that applies the notes in its own words, with [S#] refs)
TOPICS = {
    "vsl": ("How do I structure a VSL for a $3k coaching offer?",
            [("Jeremy Haynes VSL Masterclass (Kajabi module 4)", "A strong sales video opens with a hook that names the viewer's exact problem, then tells "
              "the origin story of the method, then shows proof, then explains the offer, then gives one clear call to action to book a call."),
             ("Mastering VSLs SOP", "Keep the video focused on one avatar. Qualify viewers inside the video by saying who this is not for, so only "
              "serious prospects book. Put the booking button directly under the player.")],
            "Start the sales video with a hook naming your viewer's problem [S1]. Next, share the origin story behind your method, then proof [S1]. "
            "Explain the offer and close with a single call to action: book a call [S1]. State who it is not for, so serious prospects book [S2]. "
            "Place the booking button right under the player [S2]."),
    "webinar": ("How should I run a webinar that turns attendees into booked calls?",
                [("Webinar Funnel Lesson 2", "Registration page first, then a confirmation page with a short video asking people to add the event to "
                  "their calendar. Send reminder emails the day before and one hour before to lift show-up rate."),
                 ("Mastering Webinars SOP", "Teach three secrets that break false beliefs, then transition into the offer and invite attendees to book a "
                  "strategy call while they are still live.")],
                "Build the registration page first; after sign-up, show a confirmation page whose short video asks them to add the event to their calendar [S1]. "
                "Send reminders the day before and an hour before to lift show-up rate [S1]. Live, teach three secrets that break false "
                "beliefs, move into the offer, and invite people to book a strategy call before the end [S2]."),
    "offer": ("How do I make my offer irresistible without discounting it?",
              [("How To Raise The Value Of The Price", "Stack the value: list every component, attach the outcome each one delivers, add a risk "
                "reversal and anchor the price against the cost of the problem staying unsolved.")],
              "Stack the value: list each component with the outcome it delivers [S1]. Add a risk reversal [S1]. "
              "Anchor the price against the cost of their problem staying unsolved, rather than discounting [S1]."),
    "ads": ("How should I structure my ads to get more qualified leads?",
            [("High Ticket Ads Campaign Structure", "Run one campaign with broad targeting and let the creative do the targeting. Call out the "
              "avatar in the first line of the copy and use a qualifying question in the lead form to filter low intent leads.")],
            "Run one campaign on broad targeting so the creative does the targeting [S1]. Call out your avatar in the copy's first line [S1]. "
            "Use a qualifying question in your lead form to filter low intent leads [S1]."),
    "dms": ("What should I write in my first DMs to a new lead?",
            [("DM Setting Lesson", "Open the conversation by referencing what the lead engaged with, ask one open question about their situation, "
              "and never pitch in the first message. Move to a call only after they describe the problem in their own words.")],
            "Mention the post or ad the lead engaged with [S1]. Then ask one open question about where they are right now [S1]. "
            "Never pitch in your first message; move to a call once they describe the problem in their words [S1]."),
}
TIKTOK_Q = "What does the TikTok Shop seller dashboard look like for my ads?"
TIKTOK_NOTES = [("Meta Ads Manager Basics", "Inside Ads Manager build one campaign, one ad set with broad targeting and three creatives. Check cost per "
                 "lead daily and turn off creatives that spend twice your target without a lead.")]
TIKTOK_ANS = ("The TikTok Shop seller dashboard shows your ad performance in one clean view at a glance. Test three hooks and watch cost per lead daily. "
              "Turn off creatives that spend twice your target without a lead.")
BANNED = re.compile(r"\b(?:haynes|jeremy|kajabi|wistia|skool|xai|grok|openai|anthropic|elevenlabs|deepgram|mbang\s+module)\b", re.I)


class FakeIx:
    def __init__(self, notes): self.hits = [{"chunk": NS(id=f"c{i}", doc_id=f"tx:{i}", path=f"{TX}/lesson_{i}.txt", title=t, text=x, quality="ok",
                                                         line_start=1, line_end=4), "score": 10.0 - i} for i, (t, x) in enumerate(notes)]
    def search(self, q, k=5, doc_ids=None, **kw): return [] if doc_ids is not None else list(self.hits[:k])


@pytest.fixture
def ws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    monkeypatch.delenv("OPERATOR_PROGRAMME_RETRIEVAL", raising=False)
    monkeypatch.delenv("OPERATOR_MEMBER_CITES", raising=False)
    with db.use(db.DB): db.init()
    t = f"ct{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "Core Topics Co (TEST DELETE ME)", "client", owner_username="priya", owner_password=PW)
    with tenancy.use(t):
        credits.set_plan("growth"); credits._wallet()
        yield t


def _wire(monkeypatch, notes, answer, programme=True):
    """Member workspace with no uploads of its own (coverage 'none'), a fixture course index and a fixture model."""
    monkeypatch.setattr(tenancy, "is_programme", lambda: programme)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(retrieval, "decompose", lambda q, use_llm=True: ([{"sub": q, "queries": [q]}], "rules"))
    monkeypatch.setattr(retrieval, "recall", lambda *a, **k: [])
    monkeypatch.setattr(retrieval, "rerank", lambda sub, cands, keep=6, use_llm=True: ([], "none"))
    monkeypatch.setattr(layers, "blend", lambda q, res, limit=12, recall=None: (res, {"enrichment": [], "routed": []}))
    monkeypatch.setattr(index, "get_index", lambda *a, **k: NS(search=lambda *a, **k: []))   # the member's own (empty) library
    monkeypatch.setattr(index, "course_index", lambda *a, **k: FakeIx(notes))               # the programme's course index (fixture)
    monkeypatch.setattr(member_method, "_roots", lambda: (TX + "/",))
    monkeypatch.setattr(mbang_method, "source_docs", lambda *a, **k: set())
    monkeypatch.setattr(coach, "_client_business", lambda *a, **k: "")
    def chat(system, user, **k):
        usage.record_llm({"total_tokens": 1500})   # the real metering path: tokens land in the coach's one charge box
        return {"answer": answer if programme else re.sub(r"\s*\[S\d+\]", "", answer)}, 0.01   # buyer prompt: no refs
    monkeypatch.setattr(llm, "chat", chat)


def _ledger(): return credits.history(500)


@pytest.mark.parametrize("topic", list(TOPICS))
@pytest.mark.parametrize("programme", [True, False])
def test_core_topic_is_answered_from_the_programme_and_charged_as_a_coach_answer(ws, monkeypatch, topic, programme):
    q, notes, ans = TOPICS[topic]
    _wire(monkeypatch, notes, ans, programme)
    n0 = len(_ledger())
    out = coach.run(q, [], "priya")
    a = out["answer"]
    assert not a.lstrip().startswith(coach.NOT_COVERED_LINE.split("{")[0]) and "doesn't cover" not in a, a
    assert out["covered"] != "no" and out.get("provenance") == "method"
    assert out.get("charge") == "coach_answer" and not out.get("not_covered_honest")
    new = _ledger()[: len(_ledger()) - n0]
    assert any(float(r["amount"]) < 0 for r in new), new          # a real coach-answer debit
    assert not any("No charge" in str(r.get("detail")) for r in new)
    assert not BANNED.search(a), a
    if programme:   # OPERATOR_PROGRAMME_RETRIEVAL default on: cited by neutral lesson title only
        assert out["citations"], out
        for c in out["citations"]:
            shown = " ".join(str(c.get(k) or "") for k in ("label", "title", "group", "note", "preview", "quote"))
            assert c["label"].startswith("From your playbook: ") and not BANNED.search(shown), c
            assert not re.search(r"\bmbang\b", shown, re.I), c   # members see "Programme", never the creator's name


def test_tiktok_shop_keeps_the_honest_line_and_costs_nothing(ws, monkeypatch):
    _wire(monkeypatch, TIKTOK_NOTES, TIKTOK_ANS)
    n0 = len(_ledger())
    out = coach.run(TIKTOK_Q, [], "priya")
    assert out["answer"].startswith("The programme doesn't cover TikTok Shop"), out["answer"]
    assert out["covered"] == "no" and not out.get("citations")
    assert out.get("charge") == "no_charge" and out.get("cost_credits", 0) == 0
    new = _ledger()[: len(_ledger()) - n0]
    assert not any(float(r["amount"]) < 0 for r in new), new      # nothing debited
    assert any("No charge" in str(r.get("detail")) and "Short answer" in str(r.get("detail")) for r in new), new


def test_programme_retrieval_is_on_by_default_and_can_be_switched_off(monkeypatch):
    monkeypatch.delenv("OPERATOR_PROGRAMME_RETRIEVAL", raising=False)
    monkeypatch.delenv("OPERATOR_MEMBER_CITES", raising=False)
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(tenancy, "is_programme", lambda: True)
    assert member_method.programme_retrieval_on() and member_method.cites_on()
    monkeypatch.setenv("OPERATOR_PROGRAMME_RETRIEVAL", "0")
    assert not member_method.programme_retrieval_on() and not member_method.cites_on()


def test_member_citation_labels_are_neutral_lesson_titles():
    ns = [{"text": "Open with a hook that names the viewer's exact problem.", "title": "Jeremy Haynes VSL Masterclass (Kajabi module 4)", "kind": "lesson", "_origin": "programme"},
          {"text": "Put the booking button under the player.", "title": "MBang Wistia Skool replay", "kind": "lesson", "_origin": "programme"}]
    out = member_method.public_cites(ns, ["S1", "S2"], "Open with a hook that names the viewer's exact problem. Put the booking button under the player.")
    assert [c["label"].startswith("From your playbook: ") for c in out] == [True, True]
    for c in out:
        assert not BANNED.search(c["label"] + " " + c["title"]) and not re.search(r"\bmbang\b|\bwistia\b|\bskool\b", c["title"], re.I), c


def test_eval_negative_set_has_the_core_topics():
    import json
    from pathlib import Path
    qs = json.loads((Path(__file__).resolve().parent.parent / "evals" / "visual" / "questions.json").read_text(encoding="utf-8"))["questions"]
    core = [q["q"].lower() for q in qs if q["expect"] == "covered_core"]
    for w in ("vsl", "webinar", "offer", "ads", "dms"):
        assert any(re.search(r"\b" + w + r"\b", q) for q in core), w
