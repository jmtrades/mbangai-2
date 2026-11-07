# Course transcript summarisation plan (Junior's personal notes)

Source: /workspace/course/transcripts/<wistia_id>.txt; metadata in media_ids.json (product, title, url).
Transcripts are faster-whisper "base" (small for 9wlvrbobnq) — expect name/jargon errors; verify key terms against PDFs/SOPs.

## 1. Per-lesson summary  → /workspace/course/summaries/<id>.md
For each lesson:
- Title, product, category (Sales Training / Live Training / Weekly Group Call), duration.
- Core idea (2–3 sentences).
- Process/steps taught (numbered, actionable) — the reusable part.
- Scripts/templates/frameworks named (e.g. "Hydra" short form, Cleaner role).
- Metrics/KPIs the process uses (definitions only).
- **Flagged claims** (separate section): every speaker anecdote, revenue figure, client result, conversion/show-rate number or guarantee, quoted as "speaker claims X" with timestamp-free quote. Never restated as a benchmark.
- Maps to: GrowthOps stage(s) + agent (e.g. Stage 4 Sales / Closer-support agent).
- Weekly calls: Q&A is situational — extract only generalisable rules; skip student-specific chatter and personal details of other attendees.

## 2. Roll-up → /workspace/course/course_digest.md
- Group by GrowthOps stage; dedupe repeated advice across lessons; note contradictions between lessons.
- Rank processes by how many lessons reinforce them.

## 3. Fold into agent_architecture.md
- Add/extend §8 SOP slots: each new process cites lesson title(s) as source.
- Only processes, checklists, decision rules and templates go in. Agent behaviours keep existing approval gates (outbound messages, ad spend, contracts, pricing).
- Any figure from the course enters only as a *client-specific target to be validated*, never as an expected outcome or sales claim.
- Append new items to the honesty-conflicts list (guarantees, manipulative urgency, fabricated scarcity, income claims, risky financing) — flagged, not applied.
- Keep a changelog entry and back up the file first (agent_architecture_v2.bak.md).

## Honesty rules (apply throughout)
1. Speaker anecdotes/figures = "flagged claim", not benchmark.
2. No client-facing copy may cite course results as Junior's results.
3. Tactics that mislead prospects are recorded as conflicts, not built in.
4. Transcripts and summaries are for Junior's private use; not republished.
