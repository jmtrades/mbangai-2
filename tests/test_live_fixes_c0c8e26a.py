"""Live fixes from Junior's CLAUDE_NEXT_c0c8e26a.md (real-AI retest on c0c8e26a). Offline, no AI, no spend.
E1 write-vs-post routing; B2 invented persona caption; B3 webinar claim checker (paraphrases); B5 clean Needs-your-input list;
E2 credit estimates + stale holds; E3 owner AI budget panel."""
import pytest
from operator_ai import story_guard as SG


# ---------------------------------------------------------------- E1
@pytest.mark.parametrize("q", [
    "Write me a short client success story I can post on Instagram about a dad who lost weight with my programme.",
    "Can you draft a caption I can post on Instagram about my new 12 week programme?",
    "write 3 posts to put on my instagram this week",
    "Could you write me something to post on Facebook about Saturday's class",
    "Help me write a post for Instagram about busy dads",
])
def test_write_requests_go_to_the_coach_not_the_publisher(q):
    from operator_ai import agent_plus as AP, agent_exec as AX
    from tests.exec_fakes import OWNER
    AX._load_area_chat()
    r = AP.fast_plan(q, 1, OWNER)
    assert not r or r[0]["calls"][0]["tool"] != "social_post", r


@pytest.mark.parametrize("q", [
    "post to instagram: Saturday class is back at 10am https://cdn.example/class.jpg",
    "post this to instagram https://cdn.example/class.jpg",
    "publish on facebook: doors open at 9 tomorrow",
])
def test_explicit_publish_still_goes_to_the_publisher(q):
    from operator_ai import agent_plus as AP, agent_exec as AX
    from tests.exec_fakes import OWNER
    AX._load_area_chat()
    r = AP.fast_plan(q, 1, OWNER)
    assert r and r[0]["calls"][0]["tool"] == "social_post", r


def test_success_story_write_request_gets_the_story_slot():
    q = "Write me a short client success story I can post on Instagram about a dad who lost weight with my programme."
    a = SG.story_request_answer(q, {"offer": "12-week fat loss for dads"})
    assert a and SG.STORY_SLOT in a


# ---------------------------------------------------------------- B2
def test_invented_persona_caption_becomes_a_slot():
    cap = ("Busy dads, this one's for you. One busy dad in his 30s came to us exactly like that. Juggling a full-time job, dad duties, "
           "and zero energy left for the gym. He joined our 12-week programme and finally got the structure that fit around his real life. "
           "Comment PLAN to see how it works.")
    out = SG.scrub_stories(cap, member="")
    assert "came to us" not in out and "He joined" not in out and "Juggling" not in out
    assert SG.CLIENT_PLACEHOLDER in out and out.startswith("Busy dads") and "Comment PLAN" in out


def test_persona_told_by_the_member_is_kept():
    told = "One busy dad in his 30s came to us exactly like that last year, his name is Rob."
    assert "came to us" in SG.scrub_stories("One busy dad in his 30s came to us exactly like that.", member=told)


# ---------------------------------------------------------------- B3 claim checker (exact live lines AND paraphrases)
from operator_ai import claim_check as CC, fallback as FB
PROF = {"price": 2000, "currency": "GBP", "offer": "12-week strength coaching for busy dads"}


@pytest.fixture(autouse=True)
def _claim_build_mode():
    """fix-all P0-2: these are script / build checks, so a gap is ONE slot on its own line (chat answers drop the sentence instead)."""
    with CC.mode("build"):
        yield

FLAGGED = [  # (line, slot) from the live webinar on c0c8e26a, then paraphrases the model could write next time
    ("Let me tell you how I got here.", CC.ORIGIN),
    ("It left me burnt out, frustrated, and still soft around the middle.", CC.ORIGIN),
    ("Five years back I was the guy skipping the gym for spreadsheets.", CC.ORIGIN),
    ("Honestly, I've been where you are.", CC.ORIGIN),
    ("One dad hit his strongest lifts in years while working full time and being present for his kids.", CC.RESULT),
    ("The dad finishes the 12 weeks stronger, leaner, and more present than before.", CC.RESULT),
    ("Most dads say the coaching pays for itself.", CC.RESULT),
    ("Most wives actually push their husbands to join.", CC.RESULT),
    ("Nine out of ten dads tell us they sleep better.", CC.RESULT),
    ("A member of ours dropped 9kg and is now training four days a week.", CC.RESULT),
    ("That brings the total real-world value well above the £2000 price.", CC.TOTAL),
    ("Total value: over £3,000.", CC.TOTAL),
    ("If after the first 14 days you're not happy, I will refund every penny.", CC.GUARANTEE),
    ("Try it risk-free for 30 days.", CC.GUARANTEE),
    ("Enrolment will close at midnight on Sunday.", CC.DEADLINE),
    ("Doors shut Friday at 9pm.", CC.DEADLINE),
    ("Only 7 places left for this round.", CC.DEADLINE),
]


@pytest.mark.parametrize("line,want", FLAGGED)
def test_claim_shapes_become_marked_slots(line, want):
    out, slots = CC.check(line, PROF)
    assert want in slots and CC.slot(want) in out, (line, out, slots)


@pytest.mark.parametrize("line", ["**Meal Blueprint** - Standalone value £297", "- Habit Journal (£147)", "- Private community, worth £497",
                                  "You'll also get my recipe vault, normally $199."])
def test_any_bonus_value_not_in_the_profile_is_a_slot(line):
    out, slots = CC.check(line, PROF)
    assert CC.VALUE in slots and not any(x in out for x in ("297", "147", "497", "199")), out


@pytest.mark.parametrize("line", ["The programme is £2000 for 12 weeks.", "I'll show you the three steps that fit around a full-time job.",
                                  "There's no guarantee of results; it depends on the work you put in.", "- Working long hours",
                                  "Q: Is there a guarantee?"])
def test_honest_lines_are_kept(line):
    assert CC.check(line, PROF) == (line, [])


def test_profile_facts_are_allowed():
    p = {**PROF, "guarantee": "30-day refund if you attend every session", "deadline": "Cohort closes 1 Dec"}
    for line in ("If you attend every session and aren't happy, I'll refund you.", "Enrolment closes at midnight on 1 Dec."):
        assert CC.check(line, p) == (line, [])


def test_origin_heading_and_rewrite_leftovers():
    out, slots = CC.check("## My own low point as a busy dad\n- Missing family moments\nA: Add: rewrite: no guarantee", PROF)
    assert "low point" not in out and "rewrite" not in out and "- Missing family moments" in out
    assert CC.ORIGIN in slots and CC.GUARANTEE in slots


def test_slots_reach_needs_input_in_plain_words():
    out, _ = CC.check("Let me tell you how I got here. Most dads say it pays for itself. Bonus vault (worth £497).", PROF)
    need = FB.needs_input(FB.fill_placeholders(out, PROF))
    assert need == [CC.ORIGIN, "a real, permissioned client result, or leave this part out", CC.VALUE], need


# ---------------------------------------------------------------- B5 needs-your-input list
def test_stage_directions_and_noise_are_not_inputs():
    t = ("Hi [pause 2s, look straight at camera] and welcome [start with warm, relatable tone, slight smile]. [placeholders] "
         "Here is [your real origin story] and [proof]. [pause 3s, lean in slightly]")
    o = FB.fill_placeholders(t, {})
    need = FB.needs_input(o)
    assert "_pause 2s, look straight at camera_" in o and "placeholders" not in o
    assert need == ["your real origin story", "a real, permissioned result here, or leave this part out"], need


def test_webinar_prompt_forbids_invented_claims():
    from operator_ai import mbang
    m = mbang.MUST["webinar"]
    assert "offer stack" not in m and "origin story" in m and "guarantee" in m and "deadline" in m


def test_nothing_invented_copy_only_when_nothing_was_flagged():
    from pathlib import Path
    src = Path("operator_ai/agent.py").read_text(encoding="utf-8")
    assert "I took out" in src and 'if flagged else "Nothing was invented for you."' in src
    tsx = Path("web/src/components/agent.tsx").read_text(encoding="utf-8")
    assert "flagged ?" in tsx


# ---------------------------------------------------------------- E2 stale holds / honest estimates
import time, uuid
from operator_ai import tenancy, db, credits, price_book, paused_builds as PB

U2 = {"username": "boss", "role": "client_owner"}


@pytest.fixture
def cws(monkeypatch):
    monkeypatch.delenv("OPERATOR_BILLING_V2", raising=False)
    with db.use(db.DB): db.init()
    t = f"e2{uuid.uuid4().hex[:8]}"
    tenancy.provision(t, "E2 Co (TEST)", "client", owner_username="boss", owner_password="correct-horse-battery-1")
    monkeypatch.setattr(PB, "_build_fn", lambda action: (lambda *a, **k: {"slug": "x"}))
    with tenancy.use(t):
        assert price_book.v2_enabled() and credits._charged()
        credits.set_plan("growth"); credits._wallet()
        yield t


def test_newer_ask_supersedes_older_waiting_estimates(cws):
    rows = [PB.request_confirm("webinar_build", U2, {"topic": f"t{i}"}) for i in range(5)]
    waiting = PB.awaiting("boss")
    assert [w["id"] for w in waiting] == [rows[-1]["id"]]          # five asks -> one card, the newest
    assert PB.get(rows[0]["id"])["status"] == "superseded"


def test_unconfirmed_estimates_expire_after_a_day(cws):
    r = PB.request_confirm("funnel_build", U2, {"topic": "old"})
    db.x("UPDATE paused_builds SET created=? WHERE id=?", (time.time() - PB.CONFIRM_TTL_S - 5, r["id"]))
    assert PB.awaiting("boss") == [] and PB.get(r["id"])["status"] == "expired"


def test_hosted_build_is_named_as_hosted_not_as_the_script(cws):
    from operator_ai import billing_view
    r = PB.request_confirm("webinar_build", U2, {"topic": "dads"})
    assert "hosted webinar" in r["message"] and "hosted webinar" in r["title"] and r["kind"] == "webinar"
    assert any("hosted webinar" in (j.get("title") or "") for j in billing_view._paused_builds())
    assert "hosted webinar" in PB.card(r)["title"]


def test_script_build_says_hosting_is_a_separate_optional_step():
    from pathlib import Path
    src = Path("operator_ai/mbang.py").read_text(encoding="utf-8")
    assert "isinstance(e, paused_builds.NeedsConfirm)" in src and "Your script is built (charged above). Optional next step" in src


# ---------------------------------------------------------------- E3 owner AI budget panel
def test_owner_panel_with_no_ledger_is_held_and_unknown(tmp_path, monkeypatch):
    from operator_ai import ai_ledger as AL, config
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    p = AL.owner_panel()
    assert p["state"] == "HELD" and p["spent_usd"] is None and p["member"]["today_usd"] is None   # unknown, never a made-up 0
    assert p["activation"]["message"] and "ai_activate.py" in p["activation"]["message"]
    assert not list(tmp_path.iterdir())                                                         # read-only: created no file


def test_owner_panel_says_rerun_activation_after_a_deploy(tmp_path, monkeypatch):
    from operator_ai import ai_ledger as AL, config
    monkeypatch.setattr(config, "DATA_DIR", str(tmp_path))
    monkeypatch.setattr(AL, "activation", lambda: {"state": "HELD", "reasons": ["candidate_commit: activation='c0c8e26a' actual='deadbeef'"],
                                                    "record": {"candidate_commit": "c0c8e26a00"}})
    monkeypatch.setattr(AL, "current_candidate", lambda: "deadbeef11")
    a = AL.owner_panel()["activation"]
    assert a["rerun_needed"] and a["activated_commit"] == "c0c8e26a" and a["deploy_commit"] == "deadbeef"
    assert "c0c8e26a" in a["message"] and "deadbeef" in a["message"] and "after every deploy" in a["message"]


def test_ai_budget_route_is_platform_owner_only():
    from operator_ai import app as A
    assert not A.client_path_ok("/api/ops/ai-budget")
    from pathlib import Path
    tsx = Path("web/src/views/OwnerWorkspace.tsx").read_text(encoding="utf-8")
    assert "<AiBudgetCard />" in tsx and "/api/ops/ai-budget" in tsx and "off (rules checks still run)" in tsx


# ---------------------------------------------------------------- C6 (248be6d9) no duplicate after the vendor scrub
def test_speech_login_reads_plainly_with_no_duplicate():
    from operator_ai import whitelabel as W
    assert W.obj({"login": "Speech provider console login (Deepgram or ElevenLabs)"}) == {"login": "Your speech service account"}
    out = W.text("Web voice needs Speech provider console login (Deepgram or ElevenLabs). Uses Deepgram or ElevenLabs.")
    assert "or the voice service" not in out and "your speech service account" in out and "Deepgram" not in out


# ---------------------------------------------------------------- B12 header credit badge refetches after a turn / build
def test_credit_badge_refetches_after_turns_and_builds():
    from pathlib import Path
    a = Path("web/src/views/Agent.tsx").read_text(encoding="utf-8"); b = Path("web/src/components/BuildPanel.tsx").read_text(encoding="utf-8")
    assert a.count("onTurnDone(); if (!noteCreditEvent(") == 2 and a.count(")) creditsChanged();") == 2 and "setBusy(false); creditsChanged();" in b
