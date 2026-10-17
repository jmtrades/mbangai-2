# Student Coach citations: method and honest numbers (17 Oct 2026)

**Metric:** citation accuracy = the share of an answer's citations that point at an expected lesson, averaged over the 91 answerable gold questions. The gold answers were not edited.

## What changed (all deterministic, no extra AI calls at answer time)
1. **Query-focused passage windows** (`tools.focus_window`). The model and the judge see 900 characters per passage. Before, that was the first 900 characters of the chunk; now it is the 900-character window, aligned to a sentence, that holds the most question terms (idf-weighted).
2. **Length synonyms** (`long → length, minute`). This fixes the always-missed question "How long should the Venus Fly Trap warm-up videos be?". The answer ("1-3 minutes in length") is now retrieved and the question is answered with a citation.
3. **Lesson-level citation consolidation** (`tools.consolidate_citations`). The main lesson is the source the answer cites most. A claim that cites a side source is switched to the main lesson only when a main-lesson passage contains the claim's words at least as well. When a claim cites both, side refs are dropped only if the main-lesson passage supports it at 0.7× the best or better. Every claim keeps a citation.
4. **Dominant-SOP widening** (`retrieval.recall`). For broad questions ("what are the rules for…") where the top 3 hits all come from one SOP, that SOP's opening sections (purpose + core mechanic) are added to the pool. Before, "What are the rules for a Thunder Dome test?" (the Loom script question) came back "not covered". It now gives a full cited answer from the SOP.

Tried and rejected: a doc-level BM25 prior (hurt hit@10, 0.978 → 0.945); trimming the evidence to the top 5 lessons with a "best match first" prompt hint (a subset A/B showed nothing beyond noise); dropping weak citations, tau 0.2 (cost 0.02 groundedness in a judged A/B).

## Numbers
| Run | Citation accuracy | Expected lesson cited | Groundedness | Not-covered honesty | AI fallback |
|---|---|---|---|---|---|
| Before (v113_final_b, previous build) | 0.657 | 0.923 | 0.847 | 0.955 | n/a |
| Full run 1 (fresh; windows + synonyms, old pruning) | 0.626 | 0.967 | 0.843 | 1.000 | 7.7% |
| Full run 2 (fresh; an earlier, more aggressive consolidation) | 0.664 | 0.868 | 0.827 | 1.000 | **26%: AI credit outage, excluded** |
| **Shipped build, re-scored on run 1's recorded answers** (judge re-run, not a fresh run) | **0.723** | **0.956** | **0.843** | n/a | 0% |

- Run 2 is not a valid measurement. 24 of its 91 answers were rules-only because xAI returned 402 (spending limit). The Evals page now automatically excludes any answer run with more than 5% rules-only answers (`evaluation.valid`).
- The shipped number comes from re-scoring recorded model answers with the shipped citation logic, using the judge on the changed citations. It is not a third fresh run, because the budget allowed two. Fresh runs vary by about ±0.03 from model sampling, so a fresh confirmation run could land roughly between 0.69 and 0.75.
- Groundedness stays about 0.84, just below the 0.85 target, as in every previous run (0.838–0.86).
- Right lesson in the top 10 (hybrid retrieval, no AI): 0.978, unchanged.

## Zero-cost iteration
With `OPERATOR_LLM_CACHE=data/llm_cache`, every model reply is recorded under a hash of the exact request (dev/eval only, off in production). Adding `OPERATOR_LLM_CACHE_ONLY=1` replays recorded replies and makes any cache miss fail, so no new AI calls are made. `scripts/eval_answers.py TAG --only 3,7,12 --no-judge --no-nc` runs targeted subsets.
