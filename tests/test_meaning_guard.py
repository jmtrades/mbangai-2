"""Package 03: the meaning guard. A stylistic / source-pointer clean-up must never delete a negation, opt-out, condition, warning,
number, budget, duration or retention rule. Historical RED (worker288): "Review follow-up, as explained in your SOP, but never contact
people who opted out." was published as "Review follow-up." Every publisher path below is exercised with the real functions and
fabricated (DEMO) evidence lists; no AI call, no network."""
from types import SimpleNamespace as NS
import pytest
from operator_ai import meaning_guard as mg, agent, mbang, tools, voice_style, db, llm, tenancy, member_method
from operator_ai.agents import coach

RED = "Review follow-up, as explained in your SOP, but never contact people who opted out."
RED_CLAUSE = "never contact people who opted out"
EV = [{"ref": "S1", "quote": "review the follow-up sequence; never contact people who opted out", "title": "Follow-up SOP (DEMO)", "kind": "sop",
       "quality": "ok", "file": "sops/demo.txt", "lines": "1-2", "chunk_id": "c1", "doc_id": "demo:1"}]

# ---------------------------------------------------------------- the RED sentence, every publisher
def test_red_sentence_strip_pointers_keeps_the_opt_out_clause():
    out = mg.strip_pointers(RED)
    assert out == "Review follow-up, but never contact people who opted out."
    assert "SOP" not in out and RED_CLAUSE in out

def test_red_sentence_preserve_restores_what_a_cut_removed():
    out, rep = mg.preserve(RED, "Review follow-up.")
    assert out == "Review follow-up, but never contact people who opted out."   # replaced, not doubled
    assert rep["restored"] and not rep["missing"] and not rep["held"]

def test_red_sentence_through_agent_safe():
    with db.use(db.DB):
        assert RED_CLAUSE in agent.safe(RED)
        # the same clause on a line the claim scrub DROPS (income figure): the figure is softened away (chat never shows a fill-in), the opt-out rule survives
        out = agent.safe("Our clients made $40k in 30 days with this, as the lesson says, but never contact people who opted out.")
        assert RED_CLAUSE in out and "$40k" not in out and "[" not in out and "the lesson says" not in out

def test_red_sentence_through_mbang_clean_deliverable_path():
    text = RED.replace("your SOP", "your SOP [S1]") + " Guaranteed results if you follow it."
    core = mbang._clean_core(text, EV)   # F-024 (15 Nov): the deceptive sentence is now dropped on its own (no '[Removed: …]' text left for the
    assert "Guaranteed" not in core and "[Removed" not in core and RED_CLAUSE in core   # line-level PROMISE drop to take the whole line with it)
    out = mbang._clean(text, EV)
    assert RED_CLAUSE in out and "Guaranteed" not in out and "[Removed" not in out   # F-024: the untouched sentence keeps its own cite, like any cited line
    # 'Guaranteed results if you follow it' carried nothing but the claim and a bare condition: the scrubber's deletion stands
    assert "if you follow it" not in out
    out2 = mbang._clean(text, EV, allow_refs=False)
    assert RED_CLAUSE in out2 and "[S1]" not in out2

def test_red_sentence_through_coach_style_final_assembly():
    raw = "Review follow-up, as explained in your SOP [S1], but never contact people who opted out [S7]."
    clean, used, bad = tools.verify_citations(raw, EV)
    assert used == ["S1"] and bad == ["S7"]
    answer = coach.drop_promise_examples(voice_style.lead_cites(clean), keep_cited=True)
    answer = mg.strip_pointers(answer)
    assert "[S" not in answer and RED_CLAUSE in answer
    cut = answer.split(",")[0] + "."                       # a later clean-up cuts the sentence at the pointer (the historical bug)
    assert cut == "Review follow-up."
    final, rep = coach.guard_final(raw, cut)
    assert RED_CLAUSE in final and "[S" not in final and "SOP" not in final and not rep["missing"]

def _member(monkeypatch, answer, programme=True):
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(tenancy, "is_programme", lambda: programme)
    monkeypatch.setattr(llm, "available", lambda: True)
    notes = [{"text": "review the follow-up sequence weekly and never contact anyone who opted out of messages", "title": "Follow-up SOP", "kind": "SOP", "_origin": "programme"}]
    monkeypatch.setattr(member_method, "notes_meta", lambda q, *a, **k: [dict(n) for n in notes])
    monkeypatch.setattr(member_method, "notes", lambda q, *a, **k: [n["text"] for n in notes])
    monkeypatch.setattr(coach, "_client_business", lambda *a: "")
    monkeypatch.setattr(llm, "chat", lambda sys, user, **k: ({"answer": answer}, 0.01))

def test_red_sentence_through_the_real_coach_best_practice_path(monkeypatch):
    _member(monkeypatch, RED.replace("your SOP", "your SOP [S1]") + " Your move today: check the list.")
    monkeypatch.setattr(coach, "inline_refs", lambda q: False)   # R6 made inline markers the default; this test is about the source-free path keeping the opt-out clause
    r = NS(note=lambda *a, **k: None, tool=lambda name, args, fn, **k: fn(), llm_used=[])
    out = coach._best_practice("How should I run follow-up?", r)
    assert out and RED_CLAUSE in out and "[S" not in out and "as explained in your SOP" not in out
    assert [c["ref"] for c in r.method_cites] == ["S1"]   # provenance stays in the payload

def test_red_sentence_through_voice_coach_brain(monkeypatch):
    from operator_ai import voice_agent, index
    class C:
        id, doc_id, kind, title, path, text, quality, line_start, line_end = "c1", "demo:1", "sop", "Follow-up SOP (DEMO)", "sops/demo.txt", EV[0]["quote"], "ok", 1, 2
    monkeypatch.setattr(tools, "search", lambda qs, k=6, **kw: [{"chunk": C(), "score": 10.0}])
    monkeypatch.setattr(tools, "evidence_from", lambda res, **kw: [dict(EV[0])])
    monkeypatch.setattr(index, "get_index", lambda: NS(search=lambda q, k=3, **kw: [{"score": 10.0, "coverage": 1.0}]))
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ({"covered": "yes", "answer": RED.replace("your SOP", "your SOP [S1]")}, 0.1))
    out = voice_agent.coach_brain("How do I run follow-up?", "en", form="text")
    assert RED_CLAUSE in out["answer"] and "[S" not in out["answer"] and "as explained in your SOP" not in out["answer"]
    assert [c["ref"] for c in out["citations"]] == ["S1"]
    out2 = voice_agent.coach_brain("Which part of the training does that come from?", "en", form="text")
    assert RED_CLAUSE in out2["answer"] and "[S1]" not in out2["answer"]   # source requests keep the clause without internal refs

# ---------------------------------------------------------------- unseen adversarial grammar
@pytest.mark.parametrize("orig,cut,keep", [
    ("Unless they have opted out, send the recap [S2].", "Send the recap.", ["unless they have opted out"]),
    ("Do not — under any circumstances — email the £2,000 figure.", "Email the figure.", ["do not", "£2,000"]),
    ("Follow up Friday only if no reply; never on weekends.", "Follow up Friday.", ["only if no reply", "never on weekends"]),
    ("Client: not ready now.\nBook the call for next quarter.", "Book the call for next quarter.", ["Client: not ready now"]),
    ("The client said the budget is capped at £500 a month until March.", "Spend what you need.", ["capped at £500 a month until March"]),
    ("Keep the recording for 30 days, then delete it unless they gave written consent.", "Keep the recording.", ["30 days", "delete it unless they gave written consent"]),
])
def test_adversarial_grammar_clauses_survive(orig, cut, keep):
    out, rep = mg.preserve(orig, cut)
    low = out.lower()
    for k in keep: assert k.lower() in low, (k, out)
    assert not rep["missing"] and "[S2]" not in out
    assert len(mg.protected(out)) >= len(mg.protected(orig))

def test_table_rows_and_numbered_lists():
    table = "| Step | Rule |\n|---|---|\n| Recap | Send within 24 hours unless they opted out |\n| Budget | Never above £50 a day |"
    cut = "| Step | Rule |\n|---|---|\n| Recap | Send the recap |\n| Budget | Set a budget |"
    out, rep = mg.preserve(table, cut)
    assert "unless they opted out" in out and "Never above £50 a day" in out and out.count("\n") == 3 and not rep["missing"]
    lst = "1. Confirm the call.\n2. Do not text after 8pm.\n3. If they opted out, stop.\n4. Send the recap."
    out, rep = mg.preserve(lst, "1. Confirm the call.\n2. Send the recap.")
    assert [l[:2] for l in out.split("\n")] == ["1.", "2.", "3.", "4."] and "Do not text after 8pm" in out and "If they opted out, stop" in out

def test_headings_and_code_blocks_untouched():
    orig = "## Rules\n\n```\nif x: never()\n```\nSend the recap within 24 hours unless they opted out."
    out, _ = mg.preserve(orig, "## Rules\n\n```\nif x: never()\n```\nSend the recap.")
    assert out == orig
    assert mg.strip_pointers("# Lesson 3 says [S1]\n```\nsee module 2 [S1]\n```\nAs the lesson says, call them [S1].") == "# Lesson 3 says [S1]\n```\nsee module 2 [S1]\n```\nCall them."

def test_no_false_restore_when_the_clause_is_merely_reworded():
    out, rep = mg.preserve("Do not — under any circumstances — email the £2,000 figure.", "Do not, under any circumstances, email the £2,000 figure.")
    assert not rep["restored"] and out.startswith("Do not, under")
    out, rep = mg.preserve("Price it at £97 and never discount.", "Price it at [your early-bird price] and never discount.")
    assert not rep["restored"]   # an explicit placeholder is the publisher's own hold, not a silent deletion

# ---------------------------------------------------------------- hold, never delete
def test_ambiguity_holds_rather_than_deletes():
    """A sentence mixing a banned claim with a hard protected clause (negation / opt-out) is held, not deleted: the claim goes, the rule stays."""
    with db.use(db.DB):
        out = agent.safe("Guaranteed results in 12 weeks, but never message anyone who opted out.")
        assert "never message anyone who opted out" in out and "Guaranteed" not in out and "[" not in out   # chat: softened, no fill-in
    out, rep = mg.preserve("Tell them doors close tonight; never message anyone who opted out.", "")
    assert "never message anyone who opted out" in out and "doors close tonight" not in out and rep["held"] and "[rewrite: no false urgency]" in out

def test_in_place_rewrites_by_the_scrubbers_are_not_undone():
    """Integrator rule: only outright deletions are restored. A sentence rewritten in place keeps its protected clauses but not its words."""
    with db.use(db.DB):
        t = agent.safe("Write a bridge that names the amplifier (stress). Then cut to you after the structure. Grab your spot before they're gone.")
        assert "amplifier" not in t and "gone" not in t and "names what makes it worse" in t and "afterwards" in t
        t = agent.safe("It flows cold traffic straight into booked calls at the £75 show target. The biggest leak was the hook.")
        assert "target" not in t and t.startswith("It flows cold traffic straight into booked calls.")
        t = agent.safe("My advice: say you help busy dads get lean within 8 weeks. Then follow up.")
        assert "8 weeks" not in t and "get lean" in t and "Then follow up." in t
    # a sentence whose only protected term sits inside the banned fragment has nothing to keep: the scrubber's deletion stands
    out, rep = mg.preserve("Lose 10kg in 8 weeks.", "")
    assert out == "" and not rep["restored"] and not rep["missing"]

def test_banned_income_promise_becomes_placeholder_while_the_condition_stays():
    orig = "1. Confirm the call.\n2. If they reply, tell them they will make £10k a month, but never message anyone who opted out.\n3. Text the day before."
    out, rep = mg.preserve(orig, "1. Confirm the call.\n2. Text the day before.")
    assert out == "1. Confirm the call.\n2. If they reply, tell them they will [rewrite: no income claim], but never message anyone who opted out.\n3. Text the day before."
    assert rep["held"] and not rep["missing"]
    assert "£10k" not in out and not mbang.PROMISE.search(out) and not mbang.INCOME.search(out)

def test_coaching_about_a_banned_phrase_is_not_mangled():
    out, rep = mg.preserve("Never write 'guaranteed results' in an ad; the ASA bans it.", "The ASA bans it.")
    assert "Never write 'guaranteed results' in an ad" in out and not rep["held"]

def test_a_real_deceptive_tactic_is_never_restored():
    out, rep = mg.preserve("Plant a fake question in the chat if nobody asks one.", "[Removed: fake chat is never advised.]")
    assert out == "[Removed: fake chat is never advised.]" and rep["dropped_deceptive"] and not rep["restored"]

def test_hold_false_restores_verbatim_for_owner_views():
    out, rep = mg.preserve("If they reply, say they will make £10k a month; never message anyone who opted out.", "", hold=False)
    assert "make £10k a month" in out and not rep["held"]

# ---------------------------------------------------------------- streaming, idempotence, retries
def test_stream_and_non_stream_give_the_same_final_text_and_preserve_final_is_idempotent():
    deltas = ["Review follow-up, as explained ", "in your SOP, but never ", "contact people who opted out. ", "Send the recap within 24 hours, not later."]
    whole = "".join(deltas)
    cut = "Review follow-up. Send the recap."
    streamed = mg.preserve_final(whole, cut)          # deltas are not guarded one by one; the completed text is
    assert streamed == mg.preserve_final(whole, cut)
    assert RED_CLAUSE in streamed and "within 24 hours, not later" in streamed
    assert mg.preserve_final(whole, streamed) == streamed
    assert mg.preserve_final(whole, mg.preserve_final(whole, streamed)) == streamed

def test_retry_twice_yields_the_same_output():
    outs = {mg.preserve(RED, "Review follow-up.")[0] for _ in range(3)}
    assert len(outs) == 1
    with db.use(db.DB):
        assert len({agent.safe("Our clients made $40k in 30 days, but never contact people who opted out.") for _ in range(2)}) == 1

def test_protected_detects_each_kind():
    kinds = {k for u in mg._units("Never email after 8pm. If they opted out, stop. Warning: GDPR consent is required. Budget £500 a month. "
                                 "Keep records for 30 days then delete them. The client said no.") for k in u["kinds"]}
    assert {"negation", "opt_out", "condition", "warning", "number", "budget", "retention", "attribution"} <= kinds
    assert mg.protected("Thanks, that looks good.") == []

# ---------------------------------------------------------------- sites.copy_for: documented current behaviour (Package 27 owns the fix)
# The former placeholder test documenting sites.copy_for's whole-sentence money deletion was removed: Package 55 changed
# that behaviour (member prices kept, conditional money sentences kept with [price]) and tests it in tests/test_local_seo.py.
