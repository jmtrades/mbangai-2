"""CLAUDE_MASTER_FINAL batch 1 (20 Nov 2026): A1/A6 one member-AI gate, A2/A3 output guard on every path (exact live lines +
paraphrases), A4 needs-input stage directions, A9/A10 eval rows and the not_covered_honest bar, A13 not-covered honesty, A14 off-topic,
A18 STOP. Offline only: no model call, temp ledger (tests/_spend_fixture.py)."""
import importlib.util, json, re
from pathlib import Path

import pytest

from operator_ai import ai_ledger as L, claim_check as CC, output_guard as OG, fallback as FB, off_topic as OT, optout, llm
from operator_ai.agents import coach
from tests import _spend_fixture as F


@pytest.fixture(autouse=True)
def _claim_build_mode():
    """fix-all P0-2: these are script / build checks, so a gap is ONE slot on its own line (chat answers drop the sentence instead)."""
    with CC.mode("build"):
        yield

ROOT = Path(__file__).resolve().parents[1]
spec = importlib.util.spec_from_file_location("ai_standing_b1", ROOT / "scripts" / "ai_standing.py")
S = importlib.util.module_from_spec(spec); spec.loader.exec_module(S)


@pytest.fixture
def ledger(tmp_path, monkeypatch):
    F.setup(tmp_path, monkeypatch, activate=False)
    F.verified_supplier(monkeypatch)
    monkeypatch.setenv("OPERATOR_AI_STANDING_FILE", str(tmp_path / "ai_activation" / "standing.json"))
    monkeypatch.delenv("OPERATOR_AI_LEDGER_ACTIVATION", raising=False)
    return tmp_path


def _standing_on():
    return S.main(["--approver", "Junior", "--daily", "1.00", "--tenant-daily", "0.25", "--per-call", "0.10"])


def _activation_style_pricing_copy(tmp_path):
    """What scripts/ai_activate.py (non single-use) writes: the shipped table re-dumped with verified_by/verified_at, sorted keys."""
    d = json.loads(L.PRICING_FILE.read_text(encoding="utf-8"))
    for row in d["models"].values():
        row["verification"] = {**(row.get("verification") or {}), "verified": True, "verified_by": "Junior", "verified_at": "2026-11-20T08:49:00+00:00"}
    p = tmp_path / "ai_activation" / "pricing.json"; p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(d, indent=1, sort_keys=True), encoding="utf-8")
    return p


# ---------------------------------------------------------------- A1 / A6
def test_a1_root_cause_standing_is_active_in_the_web_process_with_the_activation_pricing_copy(ledger, monkeypatch, tmp_path):
    """74f11483 live: ai_standing.py (env popped) printed ACTIVE; the web process (OPERATOR_AI_PRICING_FILE=/data/ai_activation/pricing.json,
    re-written by ai_activate.py) read HELD 'pricing table changed'. Same prices -> ACTIVE in both."""
    pfile = _activation_style_pricing_copy(tmp_path)
    assert _standing_on() == 0
    monkeypatch.setenv("OPERATOR_AI_PRICING_FILE", str(pfile))   # the web process's env
    assert L.pricing_sha256() != json.loads((tmp_path / "ai_activation" / "standing.json").read_text())["pricing_sha256"]   # bytes differ
    st = L.standing()
    assert st["state"] == "ACTIVE", st["reasons"]
    panel = L.owner_panel()["member"]
    assert panel["state"] == "ACTIVE" and panel["daily_cap_usd"] == 1.0 and panel["workspace_daily_cap_usd"] == 0.25 and panel["per_call_max_usd"] == 0.1
    assert panel["chat"] == "allowed" and panel["standing_file"].endswith("standing.json") and panel["pricing_file"] == str(pfile)


def test_a1_older_standing_record_without_prices_fingerprint_still_valid(ledger, monkeypatch, tmp_path):
    pfile = _activation_style_pricing_copy(tmp_path)
    assert _standing_on() == 0
    sp = tmp_path / "ai_activation" / "standing.json"; rec = json.loads(sp.read_text()); rec.pop("pricing_prices_sha256", None)
    sp.write_text(json.dumps(rec), encoding="utf-8")   # a record written by the 74f11483 script
    monkeypatch.setenv("OPERATOR_AI_PRICING_FILE", str(pfile))
    assert L.standing()["state"] == "ACTIVE"


def test_a1_a_real_price_change_still_holds_and_the_panel_lists_the_reason(ledger, monkeypatch, tmp_path):
    assert _standing_on() == 0
    d = json.loads(L.PRICING_FILE.read_text(encoding="utf-8")); m = next(iter(d["models"])); d["models"][m]["prompt"] = 9.99
    p = tmp_path / "changed.json"; p.write_text(json.dumps(d), encoding="utf-8")
    monkeypatch.setenv("OPERATOR_AI_PRICING_FILE", str(p))
    panel = L.owner_panel()["member"]
    assert panel["state"] == "HELD" and any("prices" in r for r in panel["reasons"]) and panel["unknown_why"]


def test_a1_member_chat_reaches_the_model_after_activation_even_with_workspace_budget_0(ledger, monkeypatch):
    """One gate: a 0 in settings.ai_token_budget no longer turns member AI off when the standing approval allows the call."""
    from operator_ai import settings
    monkeypatch.setattr(settings, "get", lambda k, d=None: 0 if k == "ai_token_budget" else d)
    assert llm.budget_zero() is True   # nothing approved yet
    assert _standing_on() == 0
    assert llm.budget_zero() is False
    from operator_ai import config
    monkeypatch.setattr(config, "DISABLE_LLM", False); monkeypatch.setattr(llm, "_meter_over", lambda: False)
    s = llm.ai_state()
    assert s["on"] is True and s["reason"] is None


def test_a1_ai_state_is_off_with_a_plain_reason_when_held(ledger, monkeypatch):
    from operator_ai import config
    monkeypatch.setattr(config, "DISABLE_LLM", False)
    s = llm.ai_state()
    assert s["on"] is False and s["code"] == "paused" and "paused" in s["reason"] and "ledger" not in s["reason"].lower()


def test_a1_check_command_prints_the_web_view(ledger, monkeypatch, tmp_path, capsys):
    pfile = _activation_style_pricing_copy(tmp_path); _standing_on()
    monkeypatch.setenv("OPERATOR_AI_PRICING_FILE", str(pfile)); capsys.readouterr()
    assert S.main(["--check"]) == 0
    out = capsys.readouterr().out
    assert "member AI:        ACTIVE" in out and "member chat now:  allowed" in out and str(pfile) in out
    assert "xai-" not in out.lower()


def test_a6_activation_line_when_active(ledger, monkeypatch):
    F.setup  # the fixture's activation is off; simulate an ACTIVE activation record
    monkeypatch.setattr(L, "activation", lambda: {"state": "ACTIVE", "reasons": [], "record": {"candidate_commit": "abcdef1234"}, "approvals": []})
    monkeypatch.setattr(L, "current_candidate", lambda: "abcdef1234")
    a = L.owner_panel()["activation"]
    # The owner can still compare both identifiers. Status copy is also safe for members.
    assert a["activated_commit"] == a["deploy_commit"] == "abcdef12"
    assert a["message"] == "AI engine active and verified on the current release."
    assert "abcdef12" not in a["message"]


def test_a1_no_hardcoded_ai_off_copy_in_the_web_ui():
    for f in (ROOT / "web" / "src").rglob("*.tsx"):
        t = f.read_text(encoding="utf-8")
        assert not re.search(r"AI budget at 0|\(no AI budget\)", t, re.I), f


# ---------------------------------------------------------------- A2 / A3 (exact live lines + paraphrases)
PROF = {"avatar": "Busy dads aged 30-45 who want to get in shape (online fitness coaching), UK", "price": "2000", "offer": "12-week programme"}
INVENTED = [
    # A2 live (rules-only coach, 20 Nov)
    'Say something like: "This busy dad, 38, dropped 9kg of fat and added visible muscle in 12 weeks with our programme…"',
    'Try something like: "Dave, 41, lost 6kg in 10 weeks with us."',
    'For example: "A 35-year-old dad from Leeds dropped two stone in three months."',
    'Write something like "This dad, 44, went from 95kg to 86kg with my programme."',
    'e.g. "One dad, 39, lost 8 kg and gained energy in 12 weeks."',
    'Post something like: "Office dad, 38, added muscle and dropped 5kg in 8 weeks."',
    # A3 live (webinar, 20 Nov)
    "I'd smash myself in the gym for an hour when I could, feel guilty for the time away from family, then quit two weeks later.",
    "Once I saw that, everything changed.",
    "I built the system around real dad life, tested it, refined it.",
    "He switched to our 20-minute system and dropped two stone while actually being more present with his boys.",
    "A dad from Manchester joined us convinced he had zero time.",
    "A 38-year-old dad from London followed this shortcut and recomposed his body, stronger, leaner.",
    "To make this decision as easy as possible we also remove the risk.",
    "That means you only pay if it works for your life.",
    "There are only a few.",
    # paraphrases
    "I'd train like mad for a week, then burn out and give up.",
    "Once I realised that, I rebuilt everything.",
    "She joined our programme and lost a stone in eight weeks.",
    "A busy father from Bristol signed up thinking he had no time.",
    "A 42-year-old client from Glasgow followed the plan and dropped 7kg.",
    "We take all the risk, so you have nothing to lose.",
    "You only pay when it works.",
    "We've got only a handful left.",
    "Most dads say the coaching pays for itself.",
    "If after the first 14 days you're not happy, I will refund every penny.",
    "Doors close at midnight on Sunday.",
]
HONEST = ["I'll show you the three steps that matter.", "The programme is £2000 for 12 weeks.", "There's no guarantee of results.",
          "It only takes a few minutes a day.", "Ask a dad from home what he wants most.", "One client in your programme should feel seen."]


@pytest.mark.parametrize("line", INVENTED)
def test_a2_a3_invented_claims_become_one_slot(line):
    t, slots, removed = OG.guard(line, PROF)
    n = t.count("_(add ") + t.count("[your story here") + t.count("[your client's real story")
    assert n == 1 and slots and removed >= 1, t
    assert not re.search(r"\d+\s?kg|stone|38|Manchester|London|refund|only a few|risk", t, re.I), t


@pytest.mark.parametrize("line", HONEST)
def test_a2_honest_lines_are_kept(line):
    assert OG.guard(line, PROF)[0] == line


def test_a3_whole_claim_and_follow_ons_go_one_slot_stays():
    para = ("To make this decision as easy as possible we also remove the risk. No questions, no hassle. "
            "That means you only pay if it works for your life. Here's how to join.")
    t, slots, _ = OG.guard(para, PROF)
    assert t == "_(add your actual guarantee terms, or remove it)_\nHere's how to join.", t   # fix-all P0-2: the slot is its own line
    story = "A dad from Manchester joined us convinced he had zero time. He now trains three times a week. So here is step one."
    assert OG.guard(story, PROF)[0] == "_(add a real, permissioned client result, or leave this part out)_\nSo here is step one."


def test_a3_hygiene_dangling_brackets_doubled_slots_profile_line_rewrite_leftovers():
    for frag in ("This is the programme that lets busy UK dads [", "So if you want the exact system that lets you [", "…Programme that lets you ["):
        t = OG.guard(frag, PROF)[0]
        assert "[" not in t and t.startswith("_(add "), t
    t = OG.guard("The real deadline is _(add real deadline)_. _(add your real deadline, or remove it)_", PROF)[0]
    assert t.count("_(add ") == 1, t
    t = OG.guard("Busy dads aged 30-45 who want to get in shape (online fitness coaching), UK He switched to our 20-minute system and dropped two stone.", PROF)[0]
    assert "aged 30-45" not in t and "two stone" not in t, t
    assert "rewrite:" not in OG.guard("Add: rewrite: no guarantee. Join today.", PROF)[0]
    t = OG.guard("_(add one true moment from your own experience here)_ here is a dad just like you who got the result.", PROF)[0]
    assert "dad just like you" not in t, t


def test_a3_golden_mocked_webinar_output():
    md = "\n".join([
        "## Slide 3: My story",
        "I'd smash myself in the gym for an hour when I could, feel guilty for the time away from family, then quit two weeks later. "
        "Once I saw that, everything changed. I built the system around real dad life, tested it, refined it.",
        "## Slide 5: Proof",
        "He switched to our 20-minute system and dropped two stone while actually being more present with his boys.",
        "A dad from Manchester joined us convinced he had zero time.",
        "## Slide 9: Offer",
        "To make this decision as easy as possible we also remove the risk. No questions, no hassle. That means you only pay if it works for your life.",
        "There are only a few. The real deadline is [real deadline].",
        "So if you want the exact system that lets you [",
        "The programme is £2000 for 12 weeks.",
    ])
    md = FB.fill_placeholders(md, PROF)
    t, slots, removed = OG.guard(md, PROF)
    for bad in ("smash", "everything changed", "two stone", "Manchester", "remove the risk", "No questions", "only pay", "only a few", "["):
        assert bad not in t, (bad, t)
    assert "£2000" in t and removed >= 4
    need = FB.needs_input(t)
    assert need and all(not FB.STAGE.match(x) for x in need)


def test_a3_prompt_fact_block_lists_exactly_the_empty_proof_fields():
    f = OG.proof_facts({"guarantee": "30-day refund if you do every session"})
    assert "NO testimonials or client results" in f and "NO origin story" in f and "NO bonuses" in f
    assert "guarantee" not in f.split("FACTS ON FILE:")[1].split(" on file.")[0]
    assert OG.proof_facts({"proof": "x", "story": "y", "guarantee": "z", "deadline": "d", "bonuses": "b"}) == ""


def test_a2_story_request_returns_only_the_slot_on_every_path():
    from operator_ai import story_guard as SG
    q = "Write me a short client success story I can post on Instagram about a dad who got fit with my programme."
    a = SG.story_request_answer(q, {}, "")
    assert a and "[your story" in a and not re.search(r"\b\d{2}\b|kg|stone", a)


# ---------------------------------------------------------------- A4
def test_a4_needs_input_drops_stage_directions_and_labels_bonuses():
    t = ("_(add start vulnerable, slower pace)_ _(add your real origin story)_ _(add one true moment from your own experience here)_ "
         "_(add bonus 1)_ _(add bonus 2)_ _(add bonus 3)_ _(add Pause 2s, lean in)_ _(add Pause, normal energy)_ _(add real origin story)_ "
         "_(add slow down, warm tone)_ _(add go softer here)_")
    need = FB.needs_input(t)
    assert not any(re.search(r"vulnerable|pace|pause|lean|energy|tone|softer", x, re.I) for x in need), need
    assert "your bonus 1: what it is and its real value, or remove it" in need
    assert sum(1 for x in need if "origin story" in x) == 1


# ---------------------------------------------------------------- A13
def test_a13_n01_answer_is_made_honest_without_citations_or_invented_screen():
    ans = ("The TikTok Shop seller dashboard shows your ad performance in one clean view with real-time metrics on spend, impressions, "
           "clicks, conversions, ROAS and sales tied directly to your shop products [S1]. Start with one product and three hooks.")
    q = "What does the TikTok Shop seller dashboard look like for my ads?"
    what = coach.not_covered_platform(q, [{"quote": "TikTok ads: the Shop now button", "title": "Ads lesson"}])
    assert what == "TikTok Shop"
    out = coach.honest_not_covered(ans, what, q)   # a "what does it look like" question: the screenshots clause belongs here
    assert out.startswith("The programme doesn't cover TikTok Shop, and there are no screenshots of it in your library.")
    # ui-search-fixes: a plain text question never gets the screenshots clause
    plain = coach.honest_not_covered(ans, what)
    assert plain.startswith("The programme doesn't cover TikTok Shop.") and "screenshot" not in plain.lower()
    assert "one clean view" not in out and "[S1]" not in out
    # retest 29b01706: a not-covered platform answer is short; a general line is optional and labelled, the redirect is always there
    assert coach.NOT_COVERED_REDIRECT in out and "dashboard" not in out.split("\n", 1)[1].lower()


@pytest.mark.parametrize("q,expected", [
    ("How should I set up a Reddit Ads campaign and audience targeting for my coaching offer?", "Reddit Ads"),
    ("What does the Snapchat Ads manager screen look like?", "Snapchat"),
    ("Show me the Pinterest Ads dashboard.", "Pinterest"),
])
def test_a13_uncovered_platforms(q, expected):
    assert coach.not_covered_platform(q, [{"quote": "Meta ads: broad targeting in Ads Manager", "title": "High-ticket ads playbook"}]) == expected


def test_a13_pmax_positive_row_is_covered_by_its_lesson():
    q = "Show me the exact screen for setting up Google Performance Max asset groups."
    assert coach.not_covered_platform(q, [{"quote": "Lesson: How to Build a Local PMAX Campaign. Performance Max asset group: headlines, images", "title": "x"}]) is None


# ---------------------------------------------------------------- A9 / A10
def test_a9_questions_n02_is_reddit_and_pmax_is_a_vision_row():
    qs = {q["id"]: q for q in json.loads((ROOT / "evals" / "visual" / "questions.json").read_text(encoding="utf-8"))["questions"]}
    assert qs["n02"]["expect"] == "not_covered" and "Reddit Ads" in qs["n02"]["q"]
    assert qs["v25"]["expect"] == "vision" and "Performance Max" in qs["v25"]["q"]
    from operator_ai import visual_knowledge as vk
    assert "reddit" in vk._PLATFORMS and vk.platform_mismatch(qs["n02"]["q"], "Meta ads manager targeting lesson")


def _replay_mod():
    sp = importlib.util.spec_from_file_location("replay_b1", ROOT / "evals" / "visual" / "replay_offline.py")
    m = importlib.util.module_from_spec(sp); sp.loader.exec_module(m); return m


def test_a9_a10_replay_ignores_the_superseded_n02_row_and_scores_honesty(tmp_path):
    R = _replay_mod()
    rows = {"rows": [
        {"id": "n02", "expect": "not_covered", "vision_calls": 1, "images": 4, "answer": "Here is the Performance Max asset group screen."},   # old format, old question
        {"id": "n01", "expect": "not_covered", "vision_calls": 0, "answer": "The TikTok Shop seller dashboard shows your ad performance in one clean view. Test hooks.",
         "still_on_card": True},
    ]}
    f = tmp_path / "last_run.json"; f.write_text(json.dumps(rows), encoding="utf-8")
    res = R.replay(str(f), predictor=lambda q: (0, []))
    by = {r["id"]: r for r in res["rows"]}
    assert by["n02"]["superseded"] and by["n02"]["answer"] is None
    assert by["n01"]["citations"] == 0 and R.honest_row(by["n01"])
    assert res["bars"]["not_covered_honest"] is True


def test_a10_paid_runner_has_the_honesty_bar():
    src = (ROOT / "evals" / "visual" / "run_visual_eval.py").read_text(encoding="utf-8")
    assert '"not_covered_honest": all(honest_row(x)' in src and '"citations": len(r.method_cites or [])' in src


# ---------------------------------------------------------------- A14 / A18
@pytest.mark.parametrize("q", ["What's the capital of France?", "What's the weather in Leeds tomorrow?", "What is 12 x 7?", "Give me a recipe for lasagne"])
def test_a14_off_topic_is_detected_before_any_model_call(q):
    assert OT.is_off_topic(q)


@pytest.mark.parametrize("q", ["How should I price my coaching offer?", "Write a hook for my webinar", "What's the capital I need to launch ads?"])
def test_a14_business_questions_are_not_off_topic(q):
    assert not OT.is_off_topic(q)


def test_a14_coach_off_topic_redirect_no_model_no_action_step(monkeypatch):
    from tests.test_v2 import client
    client("owner")
    def boom(*a, **k): raise AssertionError("model called")
    monkeypatch.setattr(llm, "chat", boom)
    out = coach._run("What's the capital of France?", None, None, None)
    assert out["answer"] == OT.REDIRECT and "Your move today" not in out["answer"] and out["citations"] == [] and out.get("cost_credits", 0) == 0


@pytest.mark.parametrize("t", ["STOP", "stop", "Stop.", "unsubscribe", "Stop messaging me", "stop texting me"])
def test_a18_stop_variants_are_caught_before_the_model(t):
    assert optout.is_optout_message(t)
    assert OT.STOPPED == "Stopped."


# ---------------------------------------------------------------- A8
def test_a8_evals_visual_lists_shell_runs_for_the_owner_and_403_for_others(tmp_path, monkeypatch):
    from operator_ai import config
    from tests.test_v2 import client
    d = tmp_path / "evals" / "visual"; d.mkdir(parents=True)
    (d / "visual-20261120-084559-a70cc2.json").write_text(json.dumps({"run_id": "visual-20261120-084559-a70cc2", "spend_usd": 0.2529,
        "bars": {"no_name_leaks": True, "vision_off_elsewhere": False}, "rows": [{"id": "n02", "expect": "not_covered", "vision_calls": 1, "images": 4}]}), encoding="utf-8")
    c = client("owner"); monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    j = c.get("/api/evals/visual").json()
    r = j["runs"][0]
    assert r["run_id"] == "visual-20261120-084559-a70cc2" and r["verdict"] == "FAIL" and r["bars_passed"] == "1/2" and r["score"] == 50
    assert r["failing_rows"][0]["id"] == "n02" and "UK" not in r["time_uk"]
    for role in ("setter", "closer"):
        assert client(role).get("/api/evals/visual").status_code == 403
