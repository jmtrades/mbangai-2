# Work Reviewer: deterministic call-to-action check (17 Oct 2026)

**Problem.** The audit eval's flaw detection was 0.833 (below the 0.85 target). The one miss came from a bad heuristic: a sentence
that *describes* the business ("We call every new enquiry within 5 minutes") was counted as a second call to action, and that
signal went to the model. So the good ad (A2) got a low CTA score.

**Change (no AI, `operator_ai/agents/reviewer.py`).**
- `cta_asks(text)` counts real asks: a sentence that *starts* with an action verb ("Tap…", "Book…", "Click…", "Fill out…"), or contains an
  inline ask ("link below", "DM me", "book a call"…). Descriptive "We call…" is not an ask. The same ask repeated (a VSL's closing line said
  three times) counts once.
- `calibrate()` runs after the model, as a visible `rule_calibration` step in the trace. It only overrides the CTA score when the count is
  unambiguous: 0 asks → capped at 3; 2+ different asks → capped at 4; exactly one ask, in the close → floor of 7 (ads and funnel pages only,
  because the VSL/Loom rubric also requires "book a call", which is left to the model). Each override says "Rule check: …" in the issue text.

**Verification (no AI calls).** Replayed over the 14 recorded reviewer outputs for the 6 audit tasks (from the runs table):
flaw detection 0.833 → **1.0**. Expected answers were not changed. Unit test: `test_reviewer_cta_rule_check_ignores_descriptive_verbs_and_counts_asks`.

**Not yet confirmed.** The Evals page still shows **0.833** because it only changes after a fresh audit eval run, which calls the AI
(spend). Run it with `evaluation.audit_eval()` (6 tasks, about 6 to 18 reviewer AI calls) once Junior OKs AI spend.

## Fresh eval attempt, 18 Oct 2026 (excluded)
One approved paid run (113 questions, judge on, no cache, replay off). Partway through, xAI returned HTTP 402 `spending-limit` (out of credits). 22% of answers fell back to retrieval-only, which is above the 5% validity bar, so the run is stored but **excluded** from scores and trend, and the audit set was not run. No retry was made. Raw figures from that invalid run, for the record only: citation accuracy 0.678, groundedness 0.85, expected source cited 0.923, not-covered honesty 1.0, false not-covered 0.0. Usage: 359 calls, 644,277 prompt + 23,455 completion tokens, reported cost about $0.77. The headline numbers and the "provisional" labels stay as they were until a valid fresh run (after a credit top-up) confirms them. Details: `docs/eval_answers_fresh_20261018.json`.

## Offline citation re-score, 18 Oct 2026 (provisional)
New deterministic `tools.focus_citations` step. Re-scored offline (cache-only replay, network blocked, 0 AI calls): citation accuracy **0.730** on the 70 of 91 gold questions whose recorded replies still replay (0.713 before the step; 0.715 over all 91 including 21 retrieval-only answers). It is a re-score, not a fresh run; groundedness not re-judged. Method and caveats: `docs/CITATIONS.md`.
