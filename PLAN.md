# Operator AI: roadmap and gaps (17 Oct 2026)

Competitor facts used here are in `research/jeremy_ai.md` (sourced). Framing: "publicly shown / not publicly shown", never claims about what it lacks.

## Where v0 already differs from what Jeremy AI shows publicly
1. **Visible agency.** Every run shows its plan, each tool call and the result live. Public Jeremy AI pages show chat and voice answers, plus a worker/trigger builder (docs.utari.ai).
2. **Verified citations.** Answers cite file + line range, invented refs are stripped, and the agent says "not covered" instead of guessing. Passage-level citations aren't publicly shown for Jeremy AI.
3. **Human-in-the-loop by design.** Every outbound item passes guardrails, then an owner approval queue, then an audit log. Approval/audit controls aren't publicly shown.
4. **Built for a programme owner, on their curriculum, under their brand.** Student coaching, work review, onboarding, accountability and fulfilment in one place. Jeremy AI is publicly positioned as one expert's clone for individual operators and teams.

## Where Jeremy AI is publicly ahead (be honest in the pitch)
- Data scale (claimed 11,400+ hrs of calls, 85k DMs, 400+ SOPs, 1,200+ audits) vs our ~100 lessons + 33 SOPs.
- Channels: Telegram, SMS, phone voice in a cloned voice, team group chats, MCP. We have a web app only.
- Integrations/actions: claims ad accounts, CRMs, thousands of connections (utari.ai). We have none live.
- Usage proof: 400k+ messages claimed. We have zero real users.

## Done since v0 (17 Oct)
Rerank + eval set (56 gold, 10 not-covered, 6 audits, stored per run), local embeddings (bge-small) hybrid search, Settings page, auth + roles, DEMO check-in form, job queue + burst, Webinar Ops, Ads Ops (mock + gated Meta adapter), mock CRM, demo run, external best-practice sources.

## Roadmap
> **Current roadmap (21 Oct 2026): `docs/SPEC_MBANG_v2.md`** (MBang knowledge base, capability map, ordered milestones to the demo gate "ready to show MBang and set a price"). Sources and prices: `docs/SOURCES.md`. The list below is the earlier 17 Oct roadmap, kept for history.

**Next 1-2 weeks (make the demo bullet-proof)**
- Retrieval quality: add a reranking pass (LLM picks the best 6 of 20) and a small hand-made eval set (30 Q→expected file) run in CI. Known miss: the no-show benchmark (`if_this_then_that.txt` L102) on multi-part questions.
- Re-transcribe the 12 garbled lessons with a larger Whisper model (they're down-weighted today).
- Reviewer: per-asset-type example library (good/bad, from the SOPs), rubric weights tuned with the owner, Loom audio → transcript upload.
- Streaming answers; multi-turn coach memory per student.
- Settings page: brand, colours, logo, qualification weights, risk thresholds, approval policy.

**Next 30 days (pilot with one cohort)**
- Auth + roles (owner, coach, setter, student), a per-student workspace and history.
- Real check-in form (weekly), Skool/community import, calendar connector (Cal.com/Google) that books only on approval, email/DM send through a connector only after approval.
- Owner digest delivered weekly (still approval-gated). Cohort analytics: activity vs outcomes, at-risk early warning precision.
- Telegram/WhatsApp channel for students (coach + reviewer only).

**60-90 days (beat it on the owner's terms)**
- Triggers: new Loom/transcript in a folder → auto-review queued for the coach; new lead → qualify + brief.
- Ad-account read-only diagnostics (Meta Insights) for students' clients → bottleneck analysis with course rules.
- Voice: student call-in coach (configurable voice, never a real person's).
- Multi-tenant white-label: one deployment per programme, own corpus, own brand.

## Gaps / risks
- No real users or outcome data yet. Don't claim results.
- Corpus licence: the course material belongs to the course owner. Use it only with their permission, inside their deployment.
- Embeddings run locally (bge-small on CPU), because xAI exposes no embedding models to this key. Rebuilding the index takes about 5 minutes.
- Port 8810 conflict with the GrowthOps demo (see README).
