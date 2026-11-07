# Brief for per-lesson summaries (Junior's private course notes)

Goal: write one Markdown summary per lesson for the wistia IDs listed in your group file.
- Transcript: /workspace/course/transcripts/<id>.txt (faster-whisper "base", so expect misspelled names/jargon; check key terms against /workspace/sops/*.txt and /workspace/course/*.txt PDFs when unsure, e.g. "Base44", "Hydra").
- Metadata (title, product, url): /workspace/course/media_ids.json. Duration in seconds: grep the id in /workspace/course/batch.log ("dur N").
- Category: product mgo-sales-training = "Sales Training". For mgo-training-library decide from the title/content: "Weekly Group Call" (Q&A/coaching call with students, often a long descriptive title like "offer positioning, advertising & content") or "Live Training" (a taught lesson).
- Output: /workspace/course/summaries/<id>.md. Write each file as soon as that lesson is done (so progress survives). Skip ids whose summary already exists and looks complete. Read long transcripts in chunks; don't load everything at once.

Each summary uses this structure:
```
# <Title>
- Product: … | Category: … | Duration: ~N min | Source id: <id>

## Core idea
2–3 sentences.

## Process / steps taught
Numbered, actionable, reusable steps.

## Scripts, templates, frameworks named

## Metrics / KPIs used
Definitions only, no target numbers presented as benchmarks.

## Flagged claims
Every speaker anecdote, revenue figure, client result, conversion/show-rate number or guarantee, written as: Speaker claims "…" (no timestamps). Never restate as a benchmark. Write "None noted" if none.

## Honesty conflicts
Any tactic that misleads prospects (guarantees, manipulative/fake urgency, fabricated scarcity, income claims, risky financing such as credit-card float, pressure tactics). Recorded, not endorsed. "None noted" if none.

## Maps to
GrowthOps stage(s) + agent. Stages/agents (from /workspace/agent_architecture.md §5): 5.1 Prospecting (Prospector), 5.2 Outreach (Outreach agent), 5.3 Sales (Setter AI + Junior as closer), 5.4 Contracts & billing (Deal Desk), 5.5 Onboarding (Onboarding agent), 5.6 Creative (Creative Studio), 5.7 Media buying (Media Buyer), 5.8 Funnels (Funnel Builder), 5.9 Email (Lifecycle agent), 5.10 Reporting & finance, 5.11 Retention, 5.12 Emergency revenue, 5.13 Hiring (Talent agent), 5.15 Internal ops. Also "Founder mindset/ops" if relevant.
```
Rules:
- Weekly group calls: Q&A is situational. Extract only generalisable rules; skip student-specific chatter and omit names or personal details of other attendees.
- Be concrete; the reusable process is the valuable part. Typical length 300–900 words, longer for dense 60–90 min trainings, shorter for short clips.
- Never invent content not in the transcript. If a transcript is garbled or nearly empty, say so in the summary.
- These notes are private to Junior; don't publish or send anything anywhere.
