"""Fix-all P0-4 (81b79317): a multi-part build with an explicit count ('7-part story sequence') ends with exactly N parts of that kind;
completeness is computed once on the saved deliverable (meta.missing) and every later layer (chat preview, wrap-up, charge) reads it,
so a reply carries at most one cut-short notice, naming exactly what is missing. Mocked LLM; no network."""
from operator_ai import mbang, db, llm, usage, completeness as C, output_guard as OG
from operator_ai.roles import core as RC
from tests.test_parity_v3 import client

ASK = "Write me a 7-part story sequence for Instagram to sell my 12-week dad fitness coaching"


def _owner():
    client("owner")   # app + demo database ready
    u = db.q("SELECT username, role FROM users WHERE role='owner' ORDER BY id LIMIT 1", one=True)
    return {"username": u["username"], "role": "owner", "name": "Owner"}


def _llm(monkeypatch, finishes, label="Story"):
    calls = {"main": 0, "cont": 0}
    def fake(system, user, **k):
        if system == mbang.PARTS_SYS:
            calls["cont"] += 1
            secs = [{"heading": f"Story {i}: beat {i}", "body": f"Show the morning routine, beat {i}. Reply with a question sticker."} for i in (5, 6, 7)]
            return ({"sections": secs if finishes else []}, 0.01)
        calls["main"] += 1
        return ({"title": "Instagram story sequence", "summary": "A seven-story sequence that walks a busy dad from problem to call.",
                 "sections": [{"heading": f"{label} {i}: beat {i}", "body": f"Open on the 6am kitchen, beat {i}. Poll: do you train before work?"} for i in (1, 2, 3, 4)],
                 "best_practice": "", "next_steps": ["Post Story 1 on Monday"]}, 0.01)
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", fake)
    monkeypatch.setenv("OPERATOR_VOICE_GATE", "0"); monkeypatch.setenv("OPERATOR_FULL_BUILD", "0")
    return calls


def _build(monkeypatch, finishes, label="Story"):
    user = _owner(); calls = _llm(monkeypatch, finishes, label)
    out = mbang.ask(ASK, user, skills=["content"], build_real=False)
    out = out.get("output", out) if isinstance(out, dict) else out
    did = out["deliverables"][0]["id"]
    return mbang.deliverable(did), did, calls, out


def _charge(monkeypatch, final_text):
    """The turn's charge exactly as Turn.finish decides it: half only when the reply carries the (single) notice."""
    from operator_ai import credits
    got = {}
    monkeypatch.setattr(credits, "cost", lambda kind, qty=1: qty / 100.0)
    monkeypatch.setattr(credits, "debit", lambda kind, qty=1, detail="": got.update(qty=qty, detail=detail) or qty / 100.0)
    monkeypatch.setattr(usage, "answer_cap", lambda: 10_000)
    box = {"tokens": 2800, "calls": 2, "ref": "r1", "credits": 0, "what": "build", "label": None, "cap": None, "closed": False}
    if C.has_notice(final_text): box["cut_short"] = True; box["missing"] = C.notice_parts(final_text)
    usage.settle_now(box)
    return got, box


def _reply(d, did):
    """The member-visible final turn text: opener + inline preview (+ the one close), each piece through the per-segment output guard."""
    sh = RC.inline(d["markdown"], did, "story sequence", limit=600)
    final = C.close(sh) if C.has_notice(sh) else sh + "\n\nIt's saved in your deliverables if you want to edit it later."
    text = "Writing your story sequence now.\n\n" + final
    return "\n\n".join(OG.guard(p)[0] for p in text.split("\n\n"))


def test_continuation_fills_the_missing_parts_exactly_seven_no_notice_full_charge(monkeypatch):
    d, did, calls, out = _build(monkeypatch, finishes=True)
    md = d["markdown"]
    assert C._seen(md)["story"] == set(range(1, 8)), md
    assert md.count("## Story ") == 7 and C.CUT_MARK not in md
    assert d["meta"]["missing"] == [] and out["deliverables"][0]["missing"] == []
    assert calls["cont"] == 1 and md.index("## Story 4") < md.index("## Story 5") < md.index("## Next steps")
    text = _reply(d, did)
    assert text.count("This was cut short") == 0 and "Preview: open the full deliverable for all 7 parts" in text
    got, box = _charge(monkeypatch, text)
    assert got["qty"] == 2800 and "cut short" not in got["detail"] and not box.get("cut_short")


def test_never_finishes_one_notice_naming_the_same_parts_everywhere_half_charge(monkeypatch):
    d, did, calls, out = _build(monkeypatch, finishes=False)
    miss = ["Story 5", "Story 6", "Story 7"]
    md = d["markdown"]
    assert calls["cont"] == 1   # an empty continuation stops the loop (no wasted second call)
    assert d["meta"]["missing"] == miss and out["deliverables"][0]["missing"] == miss
    assert md.count(C.CUT_MARK) == 1 and C.notice_parts(md) == miss                   # deliverable
    assert md.rstrip().endswith("nothing has been sent._")                               # the notice sits above the AI footer
    text = _reply(d, did)
    assert text.count("This was cut short") == 1 and C.notice_parts(text) == miss       # chat (preview trimmed, still one notice)
    assert "is saved" not in text and C.INCOMPLETE_CLOSE in text
    got, box = _charge(monkeypatch, text)
    assert got["qty"] == 1400 and "half price" in got["detail"] and all(m in got["detail"] for m in miss) and box["missing"] == miss   # ledger: half


def test_the_part_kind_is_locked_to_the_request(monkeypatch):
    d, did, calls, out = _build(monkeypatch, finishes=True, label="Day")
    md = d["markdown"]
    assert C._seen(md).get("story") == set(range(1, 8)) and "## Day " not in md and d["meta"]["missing"] == []


def test_requested_count_and_kind():
    assert C.requested(ASK) == (7, "story")
    assert C.requested("give me 10 hooks for my offer") == (10, "hook")
    assert C.requested("write 5 emails for my launch") == (5, "email")
    assert C.requested("an onboarding plan for my 12-week programme") is None
    assert "Story 1" in C.lock_line((7, "story")) and "Story 7" in C.lock_line((7, "story"))


def test_layers_never_stack_notices():
    cut = "Here is your 7-story sequence.\n\nStory 1: a\nStory 2: b\nStory 3: c\n"
    t1, m1 = C.honest(cut); t2, m2 = C.honest(t1); t3, m3 = C.honest(t2 + "\n\n" + C.INCOMPLETE_CLOSE)
    assert m1 == m2 == m3 == ["Story 4", "Story 5", "Story 6", "Story 7"]
    assert t3.count(C.CUT_MARK) == 1 and C.INCOMPLETE_CLOSE not in t3
    g = OG.guard(cut)[0]
    assert C.CUT_MARK not in g   # the per-segment guard never adds a notice (it runs on previews and stream pieces)
    mixed = "A 7-story sequence\n\nStory 1: a\nDay 2: train\nStory 2: b\nStory 3: c\nWeek 1: x\n"
    assert C.missing(mixed) == ["Story 4", "Story 5", "Story 6", "Story 7"]   # one kind, one list
    md, miss = C.finalize(t3, "a 7-story sequence")
    assert md.count(C.CUT_MARK) == 1 and miss == ["Story 4", "Story 5", "Story 6", "Story 7"]


def test_preview_is_not_a_cut():
    full = "\n".join(f"Story {i}: " + "Line of copy. " * 20 for i in range(1, 8))
    out = RC.inline(full, 999999, "story sequence", limit=300, miss=[])
    assert C.CUT_MARK not in out and "Preview: open the full deliverable for all 7 parts" in out


def test_dangling_fragments_are_removed():
    t = C.hygiene("Story 3: Hold the plank.\nsoft belly):\nStory 4 (Poll):\n- keep this: yes")
    assert "soft belly):" not in t and "Story 3: Hold the plank." in t and "Story 4 (Poll):" in t and "- keep this: yes" in t
    md, _ = C.finalize("Story 1: a\nStory 2: b\nsoft belly):\n", "")
    assert "soft belly" not in md
