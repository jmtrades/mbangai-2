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

---

## B. Deep research: screens, flows, internals (Grok Bot research worker, 21 Oct, research finished 13:30 BST)

This section adds to section A and doesn't replace it. Backup of the pre-merge file: `docs/JEREMY_AI_TEARDOWN.md.bak-20261021-1327`.

**Evidence labels.** **C** (confirmed) means the item is visible in a vendor-published screenshot or demo frame: an image in `docs/jeremy_ai_refs/` (indexed in its `README.md`), or a public interactive Arcade demo. **D** (documented) means the vendor's help text states it, but no screenshot shows it. **I** (inferred) means reasoned from indirect evidence, with the reasoning given.

**Extra sources for this section:**
- [AR:flow] are the public Arcade demos embedded in help articles (demo.arcade.software). Step data is in `research/sources/jeremy_ai_web/arcade_steps.json`, and frames are `docs/jeremy_ai_refs/arcade_<flow>_NN.png`.
  - Flows: getting-started (12 frames), calling (5), skills (19), create-worker (39, demo id oKO5PqXa2YBHy9Plb8Kb), bottleneck-worker (19), ad-creative-worker (14), uc-creative-variations (13).
- Help-centre article text is saved in `research/sources/jeremy_ai_web/art/<id>-*.clean`.
- [SP] is the default worker system prompt shown in the Instructions tab of the create-worker Arcade (oKO5PqXa2YBHy9Plb8Kb). A copy is in `research/sources/jeremy_ai_web/utari_worker_system_prompt_excerpt.txt` (33k chars).
- [SUNA] is https://github.com/kortix-ai/suna (open-source agent platform: core prompt and message tools).
- [K30], [K32] and [K37] are MBang's own Kajabi lives: `/workspace/refs/mbang_kajabi/videos/live_30*`, `live_32*` and `live_37*` (breakdown.md and transcript).
- [Wis] is Wistia metadata for the help-centre videos, in `research/sources/jeremy_ai_web/wistia/*.json`. It holds titles only: there are no captions, and the videos weren't watched.

### B1. What it is, who it's for, price, access

| Item | Finding | Label | Source |
|---|---|---|---|
| Product | Jeremy Haynes' AI clone for agency owners, coaches and info-product sellers. It's sold as an "agentic AI" that knows his methods (ads, funnels, VSLs, webinars, sales). | D | [H], [W] |
| Platform underneath | **Utari** (utari.ai), Jeremy's own agentic platform. The app runs at `jeremy.utari.ai`, and its help centre is support.utari.ai. | C | screenshots (URLs in arcade_steps.json), [U] |
| History | It started on Delphi in Feb 2025 as an internal tool. It left Delphi because Delphi had no agentic mode, no file or link uploads, and character limits. Jeremy then built Utari with hired AI developers, inspired by Manus. | D | [W], `research/jeremy_ai.md` |
| Price | $1,000/mo or $10,000/yr, cancel any time. It's also included in the $10K/mo Inner Circle. Team seats are priced per user through the CSM. | D | [P], [O], [H] |
| Access | Sign-in is by a 6-digit email code at `jeremy.utari.ai/auth`, claimed as "in under 60 seconds". No password. | D | [H], FAQ "sign-in code didn't arrive" (collection 19750174) |
| White-label resale | **Utari Eternal**: "your own AI clone", done for you, by application, about $25K/yr. Owners get the full instance console (B3). Utari Eternal shows as the plan name on the workspace switcher. | C (console) / D (price) | `jeremy_ai_refs/15788313_mintlify-sop1-dashboard-home.jpg`, [U], `research/jeremy_ai.md` |
| MBang link | Live 37: MBang saw an "AI Jeremy" demo in a video setting and asked "can you white label that?". He then called "the developer team" to put people on a subscription. That matches a Utari Eternal-style instance. | D (MBang's words) | [K37] breakdown item 14, transcript lines 99-105 |
| MBang's plan | Live 32: "AI Mbang… coming out in the next few weeks", priced at "25 bands" (about $25K, the Eternal price). Live 30: his "mind… in the Telegram group… on-demand access to my brain 24/7". | D | [K32] [25:11-28:48], [K30] [53:28-56:35] |
| Do not confuse | "Jeremy AI" from Jeremy Ethier (Built With Science, fitness) is a different product. | D | web search |

### B2. Member screens (what a paying student sees)

There are two UI generations in public demos. The **old shell** appears in the dark admin screenshots and most Arcades. The **new shell** appears in the uc-creative-variations Arcade, probably the current one (I: it's the newest demo).

**S1. Old shell: home and new chat.** C. `arcade_getting-started_05.png`, `15788313_mintlify-sop1-dashboard-home.jpg`
- Left sidebar: **New Chat (⌘J)**, **New Voice Call**, then an icon tab row: Chats · Workers · Triggers · Skills. Below that, chat history grouped by date ("This Week"). A "Refer Friends · Get 100 credits" card sits at the bottom, with the workspace/plan switcher at bottom-left.
- Centre: the prompt **"What do you want to get done?"**, and a composer with attach (+), a Google Drive picker, a **worker selector** (default "Jeremy AI"), a mic and send.
- Quick-action chips under the composer: **Slides · Data · Docs · Canvas · Video · Research · Image**. These are Suna/Kortix-style output modes (I).

**S2. New shell: Dashboard.** C. `arcade_uc-creative-variations_10.png`, `_06.png`
- Sidebar: Dashboard, Chats, Voice call, Projects, Knowledge, Integrations, Videos (with a count badge), **Work** (Workers, Triggers, Studio), More.
- A **"Getting started 0 of 3"** checklist: Add context · Connect Meta Ads · Connect a CRM.
- Top bar: notifications bell, Talk to Support, Help Center, Share Feedback, Use Cases.
- Main panel: "Hey there, <name> 👋", and a composer with a **New project** selector and the worker selector. Disclaimer under the composer: "AI-generated answers can be incorrect…".
- Right rail: a **"From the desk of Jeremy AI"** welcome card with a CTA ("Audit something I'm shipping") and **Recent chats**.

**S3. Chat thread.** C. `arcade_skills_18.png`, `arcade_bottleneck-worker_11.png`, `arcade_calling_05.png`
- The header has an auto title (e.g. "Coaching Program VSL", "Coaching Business Diagnosis"), a **Share** button, and files and side-panel icons.
- While working, the agent shows **tool chips** inline: "Load Skill", then a "load_skill · Success" card. Status text reads "Now I'll pull the frameworks from the KB… Piecing it together" or "Running the play…".
- Answers are long-form markdown with headings and numbers. No passage-level citation chips are visible in the diagnosis answer (C, absence in this frame). However, the owner can toggle "Hide knowledge base sources", so some kind of source display exists (D, B3 Access).

**S4. Voice call (web).** C. `arcade_calling_03.png`, `_05.png`, `15788317_04b-voice-call-active.jpg`
- The screen shows an avatar, "Jeremy AI · Voice Call", a big call button and **"N minutes remaining this month"**.
- During the call: a timer, a red hang-up button, and a live transcript that starts with the greeting.
- After hang-up, the **transcript is saved as a normal chat thread**, and the member can keep going in text.

**S5. Workers list.** C. `arcade_uc-creative-variations_06.png`
- A table with Name, Tags and Updated, plus badges: **Default** on Jeremy AI, **Imported** on Bottleneck Diagnosis.
- The shared workers: Jeremy AI, Bottleneck Diagnosis, Ad Creative Diagnosis, VSL Conversion Diagnosis, Webinar Funnel Diagnosis.

**S6. Create worker.** C. `arcade_create-worker_03.png`
- A modal with three paths: **Configure Manually**, **Configure by Chat** ("Let AI set it up for you") and **Explore Templates**.

**S7. Worker config page.** C. `arcade_create-worker_07.png`, `_21.png`; URL `/agents/config/<id>`
- Sidebar "My Workforce", and a Start Chat button. Tabs:
  - **Instructions**: Description, plus System Prompt with Edit/Save. A new worker is prefilled with the default Utari prompt [SP].
  - **Tools**: not shown publicly.
  - **Integrations**: Browse Apps, plus Custom MCP.
  - **Knowledge**.
  - **Skills**: Import skill / Add skill. On-screen text: "the agent sees a one-line summary of each in its system prompt and calls load_skill to read the full body when relevant".
  - **Triggers**: empty state with Add trigger.
- Shared workers are **locked** for members: name, icon and instructions are hidden, and there's no version history or export. Members can still attach their own private integrations. D, 17444165.

**S8. Skills library.** C. `arcade_skills_02.png`, `_13.png`; URL `/skills`
- Tabs: **Inherited** and **My Skills**, plus search. "Instance-wide (20)" cards show a name, a "REQUIRED when the user asks to…" trigger line, a size and an example prompt.
- Inherited skills seen: ad-scaling-framework, ai-manipulation-mastery, book-funnel-builder, build-book-funnel-creative, build-venus-fly-trap-ad-funnel, challenge-funnel-design, craft-messaging-frameworks, deck-sales-letter-funnel, diagnose-ad-fatigue, direct-response-ad-creation, and more (cut off in the frame).
- **New skill** modal: Name (1-64 chars, lowercase-hyphens), Description (must start with the trigger condition), Sample query, and Body (markdown, up to 64 KB). On-screen text: "Skills in your library apply to every worker you own on this instance."

**S9. Projects and Memories.** D, 17444405.
- Projects scope memory, so facts from client A never surface in client B. Chats outside a project use **Universal** memory.
- A **Memories** page lists saved facts, with a cap. Members can view and delete them.
- URL `/projects/<id>/thread/<id>` (C, seen in Arcade URLs).

**S10. Business Profile.** D, 17631385 and 17631386; URL `/business-profile`
- 42 questions in 8 sections, 14 of them required, with fields capped at 250, 500 or 1,000 characters. When the AI uses it, chat shows a "Reading My Business Profile" status.
- When chat learns a fact, it proposes an update as an **approval card** showing the old value next to the new, with **Approve / Not now**.
- It's used only in web chat. Telegram, Slack, email, voice and the mobile app don't use it yet (this also confirms a mobile app exists, D).

**S11. Prompt Guide.** C (public page). https://jeremyai-guide.netlify.app
- A brief builder with these sections: ROLE · DESIRED OUTCOME · KNOWN FACTS · ASSUMPTIONS/UNKNOWNS · THE MATERIAL · WHAT I WANT BACK · OFF-LIMITS · BARRIERS. Empty sections are marked [MISSING].
- Also offers a "read-only lookup" mode and a "Master Prompt System" for Claude. Cross-reference 17237943.

### B3. Owner console (Utari Eternal instance). This is what MBang would get as a white-label

There's a bottom-left owner menu (C, `15788313_mintlify-sop1-owner-menu.jpg`):
- **Instance**: Instance Config, Bulk Import, Members, Analytics, Voice Calls, Notifications.
- **General**: Knowledge Base, Skills, Support, Integrations, API Keys, Channels, Settings, Theme.

| Screen | Layout and fields | Label | Source |
|---|---|---|---|
| Instance Config › Branding | Logo (PNG/JPEG/WebP/SVG, 2 MB), Display Name, Description (shown on public/embed/share pages), Brand Color, Embed Background Color, Save Configuration | C | `15788315_sop2-branding-current.jpg` |
| › Personality | AI Personality Instructions (injected into every conversation); Speaking Style (max 5,000 chars); Style-guide file (.txt/.md/.pdf/.docx, 10 MB); **Custom Instructions** (max 20 short testable rules); **Response Style Examples** (max 30 Q/A pairs) | C | `15788315_sop2-personality-*.jpg` |
| › Messages | "Message on No Answer" (max 400) | C | `15788315_clipboard.jpeg` |
| › Access | Public / Authenticated / Invite Only; toggles: allow members to create workers, allow creating triggers, **hide KB sources/citations** | C | `15788318_sop5-access-settings.jpg` |
| › Voice | Voice clone upload (30 s to 5 min WAV/MP3/M4A); Voice Agent (the worker whose tools and personality run the call); Greeting; **Thinking message** (played while a tool runs); minutes quota (5,000/mo); Enable toggle, locked until a clone is active | C | `15788317_sop4-voice-*.jpg` |
| › Sources | Auto-sync a Google Drive folder, or a YouTube channel with an initial backfill of 10/25/50/100 videos, then keep syncing new uploads into a chosen KB folder | C | `15788316_10-sources-overview.jpg`, `_14-youtube-backfill-options.jpg` |
| Knowledge Base | Folders one level deep (e.g. TRANSCRIPTS · 61 files); folder menu Rename / **Set Content Priority** / Delete; file menu **Edit Summary / Convert to skill** / Delete; files are dated Markdown transcripts | C | `15788316_02`, `_05`, `_06` |
| Content Priority | **Voice/Style Source** (highest, used for writing style) › **Opinions & Beliefs** › **Knowledge** (default) | C | `15788316_04-content-priority-modal.jpg` |
| Add Knowledge | Upload / Text / Google Docs / YouTube tabs; PDF, DOC, TXT, MD, CSV; 50 MB | C | `15788316_07-add-knowledge-modal.jpg` |
| Bulk Import | Storage meter (200 GB); recursive folder drop, auto-batched; URL import (up to 50 URLs) | C (storage, folder) / D (URLs) | `15788316_08-bulk-import-top.jpg`, 15788316 |
| Members | **Whop and Stripe payment webhooks**: a member is added on payment success or activation, and removed on a failed invoice, cancellation or deactivation; invite by email, CSV import, search, resend, remove | C | `15788318_sop5-members-webhooks-invite.jpg`, `_member-management.jpg` |
| Analytics | Last 30 days; **annual token budget (7B tokens)** with a reset date; tiles: Members, New Members, Threads, Messages, Tokens Used; **Recent Queries** table (query, member, date, open) used to spot KB gaps | C | `15788318_sop5-analytics-overview.jpg` |
| Notifications | Master switch; email recipients; webhook plus secret; rules: first login (24 h), low engagement (<3 prompts in 48 h), hasn't returned (72 h), heavy prompts, inactive N days; each rule has realtime or digest delivery (e.g. daily 09:00 UTC = 10:00 BST), a cadence and re-alert; Test webhook; last delivery health; **Delivery (24 h)** tab with fires, deliveries, failures (status "transient", "timeout") and **Replay DLQ** | C | `15788318_sop5-notifications-*.jpg` |
| Channels | **Email** (start tasks by email, toggle); **Telegram** (BotFather token, Connect); **Slack** (Add to Slack: DM or @mention) | C | `15788317_05-channels.jpg` |
| Integrations / App Credentials | Meta Ads connection: system-user token (never a personal token), name, act_ default account exported as `AD_ACCOUNT_ID` **in the agent sandbox**, Verify, Save; "stored encrypted at rest"; one ad-account profile per connection | C | `15788317_sop4-integrations-current.jpg`, `_07-meta-connection-modal.jpg` |
| Settings | General (avatar, name, email, language, delete account), Memory, KB, Integrations, API Keys, Support | C | `15788313_mintlify-sop1-settings-memory.jpg` |
| Health signals | A banner "We are investigating a login issue" and a toast "Failed to load threads: Failed to fetch" appear in the vendor's own screenshots | C | `15788313_…dashboard-home.jpg`, `15788317_sop4-setup-map-…jpg` |

### B4. Workflows and interaction patterns

1. **Chat → skill → answer.** C, `arcade_skills_18.png`. The user writes a brief and may pick a worker. The agent loads a matching skill (`load_skill`), pulls KB frameworks, shows progress chips, then streams a long markdown answer. The skill is chosen automatically from the one-line descriptions, or the user names it (D, 15788306).
2. **Diagnosis workers, a fixed output contract.** D, 15788308-11; C, `arcade_bottleneck-worker_11.png`.
   - The answer: compute stage rates for a bounded period → name **one** bottleneck → rank the other constraints (probability, severity, downstream risk) → say **what not to do yet** → give one attack point for 7-14 days → state confidence → say what data would change the call.
   - It's used in passes: first pass → evidence pass → decision pass → follow-up pass.
   - The worker asks for exports (Meta CLI output, GA/Clarity, CRM, Calendly, Stripe, Gong/Fireflies/**Recall.ai**/Zoom, Gmail/Klaviyo, Sheets/Notion) when they aren't connected (D, 15788308).
3. **Voice.** C. Start a call on the web → greeting → a "thinking" line while tools run → hang up → the transcript becomes a chat. The marketing says it's also on a real phone number in his cloned voice (D, [H]). No phone or SMS screen is public.
4. **Workers you build.** C, create-worker Arcade, 39 steps. Configure Manually, or by Chat (the AI writes the config) → set instructions → attach skills, knowledge and integrations → add triggers (schedule, or an event such as a new transcript in a Drive folder; D, 16949723) → Start Chat.
5. **Approvals.**
   - Business Profile edits proposed by chat need **Approve / Not now** (D, 17631385).
   - Lead Rescue Desk writes **drafts only**, labelled DRAFT (D, 17666499).
   - The MCP-report use case is "read-only… never touches budgets without your explicit approval" (D, 16276334).
   - All three are prompt- or feature-level guardrails. No general approval queue or audit log is shown anywhere (C, by absence).
   - The agent's own protocol uses `ask` for anything that needs input, and `complete` at the end [SP].
6. **Slack.** D, 16418219; Wistia "slack-walkthrough" [Wis]. Install with Add to Slack and set a Default worker. The bot replies in threads when @mentioned, or in DMs. Each Slack user is linked to their Jeremy AI account by sign-up email, and Slack shares memory with web.
7. **Telegram.** C (channel card). The owner pastes a BotFather token, and members chat with the bot. The group-chat "team mode" is claimed in [H].
8. **MCP server, outward.** D, 15850212; [Wis] "Claude MCP".
   - `persona-mcp.utari.ai/mcp/` exposes 3 tools: `send_message`, `get_response`, `persona_info`.
   - The Bearer token is created in General Settings › MCP and shown once. claude.ai takes it as `?k=<token>`.
   - Usage bills to the instance owner, and threads are shared with web.
   - Use cases filmed with real users [Wis], 16276334/45/51:
     - Luis Warkuss: daily/weekly ad reports to Slack.
     - Marcos Ruiz: setter management.
     - Antoine Chedid: agency delivery audit with French client recaps.
   - Each is grounded in a "business contract" (timezone, currency, attribution, thresholds).
9. **GoHighLevel, inward.** D, 16607550; [Wis] "gohighlevel connection FINAL". Worker › Integrations › **Custom MCP**: URL `services.leadconnectorhq.com/mcp/`, an `Authorization: Bearer pit-…` header and a `locationId` header. That gives 36 HighLevel tools (contacts, pipeline, calendars, conversations).
10. **Meta Ads.** C (modal); D (15788312).
    - Setup: a system-user token goes in, then **Verify**. The verify step shows the account, Pages and scopes.
    - The help text says "approved JeremyAI workflows can use the connected account when permissions and enabled tools allow".
    - The FAQ adds that "JeremyAI is not Meta Ads Manager": its numbers can differ from Ads Manager.
11. **Growth loops.** D, [W], `research/jeremy_ai.md`.
    - A 90-day onboarding email sequence of prompt ideas.
    - Email-gated skill `.md` lead magnets that drop-sell the platform.
    - Mini **instances** per webinar or challenge, with a limited KB. A sales-page instance uses email code, a message cap and VPN/IP blocking.
    - Instances are also used as setters and on live sales calls.

### B5. How it's built (inferred architecture)

- **I: Utari is a fork or rebrand of Kortix Suna.** Evidence [SP], [SUNA]:
  - The default worker prompt begins "You are Utari, an autonomous AI Worker created by the Utari team".
  - It uses Suna's communication protocol: every reply goes through the `ask` or `complete` tools, never raw text.
  - It has a `/workspace` sandbox (Debian, Python 3.11, Node 20, Chromium, port 8080) and `execute_command`.
  - The tool names match Suna's: task_list, kb tool, presentation, canvas, image edit, people/company/paper search, apify, transcription, agent_creation, trigger.
  - MCP is two-step (`discover_mcp_tools` → `execute_mcp_tool`), with Composio-style app tool names (e.g. `GMAIL_SEND_EMAIL`).
  - The Workers, Triggers, Skills, Custom MCP and "Configure by Chat" UI matches Suna's agent builder.
- **I: voice runs on Vapi.** A `vapi_voice_tool` with `make_phone_call` appears in [SP]. The voice-clone provider isn't named.
- **Knowledge.** C/D. KB folders feed retrieval, and content priority weights style and opinions above plain knowledge. Edit Summary implies a per-file summary is stored and probably used for routing (I). Convert to skill turns a KB doc into a skill.
- **Model provider.** Not visible publicly. The [SP] language rule ("never output Chinese…") hints at a multi-provider router (I, weak).
- **Exposure note.** [SP] is the vendor's own default prompt, shown in a public demo. We may study and cite it, but we must not copy it into MBang AI.

### B6. Training data and freshness
- Claims (D, [H], [W]): 11,400+ h of Zoom, 85,000+ DMs and emails, 400+ SOPs, 1,200+ audits, "1,000+ private paid training videos", daily Drive autosync, and ad-platform admin and action logs exported as training data.
- What the console shows (C): KB folders of dated transcript `.md` files, Drive and YouTube sync, content priority, and Recent Queries for finding gaps.
- The data comes in through ingestion and retrieval, not fine-tuning (I: the UI has no training step). The "voice" comes from the Personality config plus Voice/Style-priority sources.

### B7. Onboarding
- Sign-in by email code (D). New shell has a "Getting started 0 of 3" checklist: Add context → Connect Meta Ads → Connect a CRM (C).
- There's a "From the desk of Jeremy AI" welcome card (C), the Business Profile (D), a 90-day prompt-idea email sequence (D, [W]), the Prompt Guide (C), Use Cases and Help Center links in the top bar (C), and Talk to Support (C).
- Owner side: the Instance Owner Setup Map, ordered as Config → Voice → Integrations → Channels (C, `sop4-setup-map`), plus engagement alerts for first login, low engagement and no return (C).

### B8. Limits and complaints
- **Delphi era:** dozens of questions it couldn't answer; link, character and file limits; some churn (D, [W]).
- **Help-centre FAQs** list the known pain points (D, collection 19750174, 16910327):
  - generic answers
  - "why did the answer change"
  - skills not triggering
  - the sign-in code not arriving
  - memory not carrying across projects (by design)
- The Business Profile is used only in web chat (D).
- Features depend on what's enabled. Shared-worker instructions are hidden from members (D).
- Meta numbers may not match Ads Manager (D).
- The vendor's own screenshots show a login-issue banner and a "Failed to load threads" error (C).
- Independent reviews: none on Trustpilot or Reddit. One positive LinkedIn post (Félix de la Chevrotière, "4 mois que je paie 1000$/mois…"). No job posts found. LinkedIn lists Utari with 1 employee (Arlington, TX), which suggests the developers are contractors (I).

### B9. Not visible publicly
- Model and provider.
- The shared workers' actual instructions, which are locked.
- Skill bodies.
- The Tools tab.
- The Studio and Videos pages.
- Phone-number voice and SMS setup.
- The Telegram member UX.
- The mobile app.
- The launch "video call".
- Retrieval internals and answer quality at scale.
- Churn and retention numbers.
- The contents of the 5 single-frame Arcade videos and all Wistia videos (no captions).
- **Jeremy's YouTube.** The box got "Sign in to confirm you're not a bot" (logged in `data/kb/BLOCKED`, 13:15 BST). Per instructions it wasn't routed around.
- The details of the white-label MBang's dev team mentioned in [K37]. Nothing public shows it.
- [K30], [K32] and [K37] contain no Jeremy AI screens.

## C. Parity matrix: MBang AI vs Jeremy AI

MBang status is taken from `SPEC_MBANG_v2.md` §6/§9 and a repo grep on 21 Oct. The grep found no Slack, MCP, webhook, Stripe, Whop, memory, upload or invite code.
- **Have**: works today.
- **Partial**: some of it exists.
- **Missing**: not built.

The build agent planned a §12 matrix in the spec. This table is the input for it.

| # | Jeremy AI feature (label) | MBang AI today | Status | How to exceed it |
|---|---|---|---|---|
| 1 | Free-form chat in the creator's voice (C) | Coach Q&A with retrieval; answers rule-based or extractive while `ai_token_budget=0` | Partial | Turn on the AI budget; keep **passage-level citations** on every answer (Jeremy's aren't visible, C) |
| 2 | Paste or attach files, screenshots, links, Drive (C) | No chat upload | Missing | Parse uploads into the same cited evidence model; show "what I read" |
| 3 | Threads, titles, Share, history (C) | `/api/runs`-style history only | Partial | Threads tied to the student record and their accountability timeline |
| 4 | Projects plus scoped memory and Memories page (D) | None | Missing | Memory that the student can see and edit, with provenance; coach can review it |
| 5 | Business Profile, 42 questions, with approval card (D) | Student profile plus onboarding inputs | Partial | Profile auto-filled from onboarding and check-ins, with the same approve/not-now card, **used on every channel** (Jeremy: web only) |
| 6 | Skills library, inherited and user-made, `load_skill` on demand (C) | SOP rules and rubrics in code; not user-facing | Partial | Skills built from MBang's signed SOPs, versioned, with a run count and an outcome score |
| 7 | Workers: create manually, by chat or from templates; locked shared workers (C) | 9 fixed agents (coach, reviewer, sales, onboarding, accountability, fulfilment, ads_ops, webinar_ops) | Partial | Keep the fixed agents and add an owner-only builder; students get templates, not raw prompts |
| 8 | Triggers, schedule or event (C, D) | KB-ingest cron only | Missing | Triggers that feed the approval queue (e.g. a nightly ad check drafts actions) |
| 9 | Bottleneck Diagnosis (C) | Deterministic diagnostic (M2) with cited benchmarks | **Have (ahead)** | Already better: deterministic maths with cited benchmarks. Add the "what not to do yet", confidence and data-that-would-change-it fields |
| 10 | Ad Creative / VSL / Webinar Funnel Diagnosis (C) | Self-critique rubric (M3), webinar stages in the diagnostic, ads_ops | Partial | One scored rubric per asset type, each with line-cited fixes |
| 11 | Sales-call analysis (D) | No call review | Missing | Score calls against MBang's close rubric and push the drills into coaching (M5) |
| 12 | Lead Rescue Desk, drafts only (D) | Sales follow-ups (value-only) plus the approval queue | Have | Ours can go out after approval and is logged; Jeremy's stops at drafts |
| 13 | Execution chain (webinar build end to end) (not shown) | Webinar chain M4 plus delivery steps | **Have (ahead)** | Lead with it in demos |
| 14 | Web voice call with cloned voice, thinking message, minutes quota, transcript saved as chat (C) | None (M9) | Missing | Voice with consent, cited recap after the call, and actions taken on the call queued for approval |
| 15 | Phone-number voice and SMS (D) | None | Missing | Same as row 14, plus call-to-check-in |
| 16 | Telegram bot (C) | None | Missing | **Priority: MBang asked for it** [K30]. Group mode with per-member identity and accountability nudges |
| 17 | Slack bot (D) | None | Missing | Thread replies plus owner digests (team) |
| 18 | Email channel (C) | None | Missing | Low priority |
| 19 | MCP server for Claude, Cursor and similar (D) | None | Missing | Expose the cited coach and the diagnostic as MCP tools; respect the scrub rules |
| 20 | Meta Ads connection with Verify, used by agents (C) | Mock ads adapter; writes hard-gated | Partial | Read-only live connector first; writes only through the approval queue, with rollback (already built) |
| 21 | GoHighLevel via Custom MCP (D) | Mock CRM adapter | Partial | Native GHL adapter feeding the leads and accountability views |
| 22 | Custom MCP / app marketplace (C) | None | Missing | Curated short list only (GHL, Meta, Stripe, Calendly, Drive) |
| 23 | General agent sandbox: Slides, Docs, Data, Canvas, Image, Research, Video (C) | None | Missing | Templated outputs tied to the programme (webinar deck, VSL doc) rather than generic tools |
| 24 | KB admin: folders, content priority, edit summary, convert to skill, add/bulk import, 200 GB (C) | Ingestion scripts, source weights (Kajabi 1.35), provenance labels; no admin UI | Partial | UI for it, plus **method provenance** (whose method) and licence labels, which Jeremy doesn't have |
| 25 | Source sync: Drive and YouTube backfill (C) | Kajabi plus public-web cron | Partial | Add Drive; YouTube only where it's legitimately reachable |
| 26 | Personality config: instructions, speaking style, rules (20), examples (30), no-answer message (C) | Brand settings; "his style" profile not built | Partial | Build the style profile from MBang's lives, then **eval it against held-out answers** (evals view exists) |
| 27 | Branding and embed colours, public/embed pages (C) | White-label brand setting | Partial | Embed widget on MBang's pages (row 33) |
| 28 | Access modes and member permissions (C) | Role-gated auth (owner, coach, student, setter, closer) | **Have (ahead)** | Finer roles already exist |
| 29 | Members: invites, CSV, Whop/Stripe payment webhooks (C) | Students list; no invites or webhooks | Partial | Stripe/Whop webhook → student created → onboarding plan starts automatically |
| 30 | Analytics: token budget, usage tiles, Recent Queries (C) | Command centre KPIs plus budget setting | Partial | Add the Recent Queries and unanswered-question list feeding KB gaps, plus **student outcome** analytics (Jeremy tracks usage, not results) |
| 31 | Engagement notifications with digest/webhook, DLQ (C) | Accountability sweep and churn flags on business metrics | Partial | Combine app engagement with business results in one risk score and owner digest |
| 32 | Onboarding checklist, welcome card, 90-day email (C, D) | Onboarding agent plus 30/60/90 plan (DayOne view) | **Have (ahead)** | Ours is a plan with accountability; add the 3-step checklist UI |
| 33 | Lead-magnet and mini instances (email code, message cap, VPN/IP block) (D) | None | Missing | Public demo instance with a scrubbed KB and a capped quota |
| 34 | Auto-translation, 100+ countries (D) | English only | Missing | Answer in the student's language; keep citations in the source language |
| 35 | Prompt guide / brief builder (C) | Structured forms on diagnostic and critique | Partial | Make forms the default; flag missing fields, like Jeremy's [MISSING] |
| 36 | Approvals (profile card, drafts-only, read-only by prompt) (D) | **Approval queue, audit log, rollback, deception guardrails** | **Have (ahead)** | Code-enforced, not prompt-enforced. Say so in the pitch |
| 37 | Student accountability, check-ins, curriculum (not shown) | Built | **Have (ahead)** | Lead with it |
| 38 | Mobile app (D) | Web only (responsive) | Missing | PWA first |

**Gaps ranked by impact.** MBang's own asks are [K30] Telegram, "can call", and his "brain 24/7"; the white-label price point is [K32].
0. **AI budget** (`ai_token_budget=0`). Every chat-quality comparison is lost until it's on. This is a dependency, not a feature.
1. **Telegram, then voice** (rows 16, 14-15). These are what MBang described.
2. **Chat basics**: uploads, threads, projects, memory and the Business Profile (rows 2-5). This is the core daily use. Missing uploads is exactly why Jeremy left Delphi.
3. **Live Meta and GHL read connectors** (rows 20-21), and the **MCP server** (row 19).
4. **Owner console UI**: KB admin, personality and style, members with payment webhooks, Recent Queries, engagement alerts (rows 24-31).
5. **Skills, workers and triggers** that the owner can author (rows 6-8).
6. **Sales-call analysis** (row 11), and the remaining diagnosis workers (row 10).
7. **General output tools, translation, lead-magnet instances, mobile** (rows 23, 33, 34, 38).

**Where MBang AI is already ahead:**
- citations
- approval queue, audit log and rollback
- the deterministic, cited diagnostic
- the self-critique rubric
- the webinar execution chain
- provenance and licence labels
- deception guardrails
- student accountability and onboarding plans
- role-based access

**Naming reminder:** this document is internal. No names from §5 of the spec may appear in anything students see.
