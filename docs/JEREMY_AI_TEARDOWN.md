# Jeremy AI teardown (INTERNAL ONLY)

Internal working document. It names the competitor and its owner; none of this text, and none of these names, may appear in anything MBang's students see (SPEC_MBANG_v2.md §5). Everything below is what public pages **claim**; nothing was tested by use (we have no account, and we didn't sign up). Where a page is vague the item says **unverified**. Paraphrased, not copied.

Two contributors write here: the build agent (section A, 21 Oct 13:15-13:40 UK) and Grok Bot's deep-research worker (screens, flows, screenshots in `docs/jeremy_ai_refs/`). Merge, don't overwrite. The parity matrix built from this inventory lives in `docs/SPEC_MBANG_v2.md` §12.

Sources (fetched 21 Oct 2026):
- [H] https://www.jeremyhaynesai.com/ · [P] https://www.jeremyhaynesai.com/plans
- [W] https://jeremyhaynes.com/the-best-agentic-ai-tool-for-marketing-sales-utari-walkthrough/ · [O] https://jeremyhaynes.com/two-offers-1k-10k-month/
- [U] https://www.utari.ai/ (the platform underneath; "Utari Eternal" clone service)
- Help centre https://support.utari.ai/en/collections/19678556-jeremyai (31 articles) and the Eternal owner guides https://support.utari.ai/en/collections/19678560-utari-eternal. Article ids below are `support.utari.ai/en/articles/<id>`.
- Earlier notes: `research/jeremy_ai.md` (17 Oct).

## A. Feature inventory (build agent)

| # | Capability (as claimed) | Detail | Source |
|---|---|---|---|
| J1 | Chat Q&A in the creator's approach | Web chat; ask naturally, paste offer/page/script/numbers; "answers in under 2 seconds" (speed unverified) | [H], 16949723, 15788304 |
| J2 | Chat on Telegram and SMS | Same assistant on Telegram / SMS | [H], [W] |
| J3 | Voice calls | Real phone number, low latency, cloned voice of the creator | [H], [W], 15788305 |
| J4 | Team mode | Seats for a team; drop it into a group chat; per-user pricing via a CSM | [H], [W] |
| J5 | Slack channel | Answers in Slack threads with the same memory as web; set a default worker | 16418219 |
| J6 | Paste anything | Numbers, screenshots, scripts, ad copy, files, links; "no character limits" | [H], [U] |
| J7 | Skills | Focused workflows (offers, messaging, VSLs, follow-up, ads, sales calls, content, strategy); browse a Skills page or name one; auto-picked when the ask matches | 15788306, 16949553 |
| J8 | Workers | Reusable, focused job set-ups: instructions + skills + relevant knowledge + tools; create personal workers; shared workers are locked (instructions private) but accept your own private integrations | 15788307, 17444165, [W] |
| J9 | Shared worker: Bottleneck Diagnosis | One constraint across the growth system (ads → lead quality → offer → pages → booking → show → close → follow-up → retention → capacity); stage rates for a bounded period; first hypothesis + one check before changing ads/offer | 15788308, 17456286 |
| J10 | Shared worker: Ad Creative Diagnosis | Decides hook vs proof vs mechanism vs lead quality vs funnel; whether an ad can be the control; what to keep; three variations that each change one thing | 15788309, 17458403 |
| J11 | Shared worker: VSL Conversion Diagnosis | Hook/proof/mechanism/offer/CTA/page-congruence/downstream; rewrite whole vs one section; separates facts from assumptions; what to measure before rewriting | 15788310, 17458838 |
| J12 | Shared worker: Webinar Funnel Diagnosis | Promise → registration → confirmation → reminders → attendance → retention → pitch → booking/checkout → replay → follow-up; which event format | 15788311 |
| J13 | Sales-call analysis | Paste a transcript; scores discovery, qualification, value, objections, closing; cites specific lines; 3 biggest mistakes; better language; checklist | 17665105 |
| J14 | Lead Rescue Desk worker | Quiet leads list → likely reason, one angle each, text < 300 chars + email < 120 words, ranked who-first, one file labelled DRAFT; drafts only | 17666499 |
| J15 | Triggers | Run a worker on a schedule or an event (e.g. a new call transcript in a Drive folder) | 16949723, [W] |
| J16 | Integrations | Meta Ads (via an Integrations setup), GoHighLevel (via HighLevel's MCP: contacts, pipeline, calendars, conversations), CRMs, Slack, Gmail, Stripe; "10,000+ tools"; "thousands of native connections" (count unverified) | 15788312, 16607550, [O], [U] |
| J17 | MCP server | Hosted MCP for the persona so Claude Code / Cursor / Claude can chat with it, same memory; personal connect token | 15850212 |
| J18 | Autonomous reports (user-built) | A user wires the MCP next to ad-tracking data; daily/weekly performance report to Slack | 16276334 |
| J19 | Setter management (user-built) | Audits each setter's numbers, coaches sales leadership, writes a troubleshooting playbook | 16276345 |
| J20 | Agency delivery audit (user-built) | CRM export → full pipeline audit, missed failures, client update drafted in the client's language | 16276351 |
| J21 | Memories + projects | Saves useful facts from chats; scoped per project so client A never leaks into client B | 17444405 |
| J22 | Business Profile | 42 questions in 8 sections (basics, offers & pricing, revenue & profit, marketing & funnels, sales & team, delivery & capacity, goals, tools); read automatically when a question depends on it; says which fields are blank | 17631385, 17631386 |
| J23 | Prompt guide / quick builder | Brief template: known / assumed / missing / what to address first; a "Quick builder" assembles a prompt | 17237943, 16949694 |
| J24 | Agentic execution | "Runs ad accounts, edits CRMs, builds reports, executes the work" ([U]); help centre wording is "can use the connected account when permissions allow". Approval controls: **unverified** (none shown publicly) | [U], [O], 15788312 |
| J25 | Translation | Auto-translates in real time to many languages, in the cloned voice | [U] |
| J26 | Owner instance console (Eternal) | Branding, personality/behaviour rules, messages, knowledge, sources, members/invites, analytics (spot knowledge gaps), notifications, channels, integrations, voice | 15788313, 15788315, 15788318, 15788317 |
| J27 | Knowledge ingestion | Uploads, bulk import, connected sources (Google Drive daily autosync), content priority, promote knowledge to a skill | 15788316, [W] |
| J28 | Plan contents | Campaign playbooks, funnel blueprints, media-buying guidance, offer architecture, automation recipes, sales enablement (objection libraries, one-call close outlines, follow-up cadences), creative systems (concepts, shot lists, UGC prompts, editing beats, thumbnails), analytics (KPI definitions, benchmarks, troubleshooting trees), implementation support, real-time updates, team usage rights | [P] |
| J29 | Training data (claim) | 11,400+ h calls, 85,000+ DMs/emails, 400+ SOPs, 1,200+ ad audits, "1,000+ private paid training videos"; daily Drive autosync | [H], [W] |
| J30 | Scale (claim) | 400K+ messages in 12 months, 100+ countries, $60K+/month revenue stream | [W], [U] |
| J31 | "Why did the answer change" | Answers update as more context arrives; positioned as expected behaviour | 16910327 |
| J32 | Disclaimer | "Educational tool. Not legal, financial, or tax advice." | [H], [P] |

**Not shown publicly** (absence isn't proof): passage-level source citations in answers; an approval queue or audit log before outbound actions; cohort/student management (onboarding plans, check-ins, churn risk, owner digests); curriculum progression; guardrails against deceptive tactics; provenance of which method is whose.

**Independent reviews:** almost none found. One LinkedIn post (French, Jul 2026) from a paying user, positive, no detail: https://fr.linkedin.com/posts/felix-dlc_%C3%A7a-fait-4-mois-que-je-paie-1000mois-pour-activity-7485112681004232704-O3XN. The homepage testimonial wall is the vendor's own selection (unverified). X search: not run (the x connector was not needed for this pass; add it in the deep-research section).

**What MBang's own team already does** (Grok Bot, 21 Oct): members build their own SOP-based "AI brain" by week six. So a Q&A brain alone is not a differentiator; parity work is prioritised toward delivery (doing the work end to end), training every student, and outreach / ads / funnels / creatives.
