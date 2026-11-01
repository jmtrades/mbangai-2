# Growth team role agents (roles-v1)

Code: `operator_ai/roles/` (core, media_buyer, copywriter, designer, ideation, editor, extras, chat). Shared files touched: two small
`try:` blocks in `operator_ai/agent.py` (router call at the top of `plan()`; `roles.register()` in `_register_plus`). Tests: `tests/test_roles.py`.

Every role runs from a plain chat request **and** as a swarm member of the goal runner. Every artifact is saved with `mbang.save`
(Deliverables), audited as `role_artifact`, and appears in the owner command centre agent log through the thread messages.

| Role | Say | Produces | Safety |
|---|---|---|---|
| Media buyer | "media buyer: plan a Meta campaign at £50/day for leads" | Plan (objective, platform, 3 audiences broad/interest/retarget, budget split, bidding, target CPA, hook × audience testing matrix, kill/scale rules); builds campaign + 3 ad sets + 6 ads on the **labelled PRACTICE account** (`act_DEMO_0001`, all `[PRACTICE]`, PAUSED, £0); go-live = approval card; schedules a daily 08:00 UK optimiser | Nothing goes live or spends without approval. Real Meta account: existing `meta_*` tools, allowlist + gates + one-tap approval only |
| Media buyer optimiser | "optimise my ads" (also the daily schedule) | Reads insights, proposes kill (CPA > 1.5× target), scale (+20% when CPA < 0.7× target), duplicate winner (paused), creative refresh (frequency > 3) | Proposes only: kill/scale are approval cards; nothing changes on its own (tested) |
| Copywriter | "write me an email sequence / VSL script / landing page copy / ad copy / hooks / webinar copy / DM scripts" | Full asset grounded in transcripts + SOPs (retrieval). Owner sees sources; members see playbook topics only | Names scrubbed in member workspaces, AI-disclosure line, no fake testimonials, no income claims |
| Ad designer | "ad designer: make a variation set" / "storyboard a video ad" | Real PNGs rendered in-house (lead size + 1:1, 4:5, 9:16 + layout variants) in 3 angles; storyboard + in-house 9:16 kinetic cut (mp4 + srt) | Always in-house (no Higgsfield credits spent, nothing bought) |
| Ideation | "campaign ideas for my offer" / "brainstorm" | Ranked ICE table (impact, confidence, ease) with reasoning, from the course material + member memory/profile | — |
| Editor | "editor: <paste copy>" (or after any deliverable) | Rubric scorecard (hook, clarity, specificity, single CTA, compliance, reader focus), line edits, revised version, before/after score | Uses `critique_token_budget` as read; never resets it; AI rewrite only if budget > 0, otherwise rules rewrite |
| Growth team | "what can the growth team do?" | Table of roles and what to ask | — |
| Swarm | "run my growth team for <goal>" (owner/coach) | Goal kind `growth`: brief → ideas → copy → design + edit → media plan (paused practice, approval) → report | Same gates |

## Gap sweep (other growth-ops tasks)
Each is a saved artifact from a plain request ("build me a retargeting plan", etc.):

| Task | Honest status |
|---|---|
| Offer builder | Template + profile facts + course retrieval |
| Avatar / ICP research | From profile, memory and course; no external scraping |
| Competitor ad teardown | Reads the public Meta Ad Library logged-out and read-only through the existing ad-research path (about 35-75s; advertiser, hook, angle, offer, format, days running, plus gaps). Falls back to the framework/checklist, with a status note, if the library is unreachable |
| UGC brief | Full brief; finding creators is manual |
| Landing page CRO audit | Checklist audit; strongest when the page copy is pasted |
| Email deliverability check | SPF/DMARC DNS lookup when the domain is given (dnspython 2.9.1 is installed in the app venv); otherwise a checklist |
| Tracking / pixel / UTM | UTM scheme + pixel/CAPI checklist; does not install pixels |
| KPI + unit economics | Calculator with **labelled assumed rates** |
| Setter / closer scripts | Scripts only; nothing is sent |
| Content calendar | 2-week plan |
| Retargeting plan | Audiences, windows, budgets |
| Creative testing tracker | Reads PRACTICE insights (labelled demo) |

## Not perfect / known limits
- Real-account launch is not done by the media buyer itself: it hands off to the existing approval-gated Meta tools (allowlisted account only).
- With the LLM off/stubbed, copy and ideas fall back to rules templates, so they are more generic.
- Video cut is the in-house kinetic render; editing real member footage uses the existing video-ad pipeline (upload a clip in chat).
- The daily optimiser posts into the chat thread in-app; it never applies changes.
- Member workspaces never load the course index (licence: not for resale), so member copy and ideas are grounded in the member's own material plus the built-in method. Only owner/coach output carries course citations.
- Role-built campaigns go to their own empty mock account `act_PRACTICE_ROLES` ("PRACTICE (role-built) ad account - mock, no real money"), kept apart from the seeded DEMO campaigns on `act_DEMO_0001`. The optimiser drill falls back to the seeded DEMO data while the practice account has no spend, and says which account it read. The testing tracker groups rows as [role practice] and [seeded DEMO].
- The full `growth` swarm was run end to end on staging (LLM stub) as owner (API) and as coach (goals.start): brief, ideas, copy, design, edit, media plan and report all finished. The media plan built a paused campaign on `act_PRACTICE_ROLES` with the go-live action awaiting approval. The `/api/mbang/goals` API is owner-only (`ads` permission); coaches start runs from chat.
- The real-AI spot check (one request per role) is in `launch-e2e/roles_ai_spotcheck.json`. Guards now strip invented stats and promised results. Known gaps: "3 hooks + 1 short ad" still returns the full hook bank; the editor's AI rewrite stays off while `critique_token_budget` is 0 (the rules rewrite runs); the AI disclosure is added on save, not in the raw draft.
- The brief step does not pick up `offer:` from the goal sentence; role members read the offer from the request themselves.
