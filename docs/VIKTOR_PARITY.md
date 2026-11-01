# Viktor parity audit (MBang AI / Operator AI)

Viktor (viktor.com) sells an "AI employee" that lives in Slack/Teams. This is an honest feature-by-feature audit of MBang AI
against Viktor's public feature list, what branch `viktor-v1` adds, and where MBang AI is already ahead.
Status: **HAVE** = shipped on master, **BUILT** = added on `viktor-v1` (see HANDOFF.md), **PARTIAL**, **MISSING** (not planned / later).

## Where MBang AI already beats Viktor
| Area | MBang AI | Viktor |
|---|---|---|
| Course-trained coaching | Answers grounded in the owner's course lessons with citations (`sources` card), owner-only KB | Generic business knowledge |
| VSL / webinar funnel builder | Builds the copy, hosts real pages at `/s/{slug}`, form entries stored, ZIP export | Builds web apps, no funnel playbook |
| Research-first ads | Ad research, hooks and angles before writing; creative gate | Ad audit only |
| Video hook pipeline | Hook cuts, renders, TikTok/Meta practice + live paths | None |
| Swarms / goals | Multi-step goal runs with roles, budgets, pause/resume | Single agent |
| Approval gate | Every send / spend / post waits for the owner's tap; standing permissions are opt-in per area | Per-tool approval rules |
| Honest states | Real workspaces never show simulated numbers; DEMO is labelled; unconnected areas say what to connect | n/a |

## Feature audit
| Viktor feature | Before | After `viktor-v1` | Notes |
|---|---|---|---|
| AI employee in chat with tools | HAVE | HAVE | Web chat agent with plan + tools, Telegram channel |
| Own cloud computer / browser | HAVE | HAVE | browser_service web reads (owner switch) |
| 9,800+ integrations | PARTIAL | PARTIAL | ~14 deep areas (Google Ads, TikTok, Meta, GHL, Stripe, Calendly, email, Sheets, social...) + MCP. Depth over breadth |
| Finished PDFs | PARTIAL (markdown/ZIP) | BUILT | Pulse, ad analysis, client report, usage as real PDF (no extra dependency) |
| Spreadsheets | PARTIAL | BUILT | XLSX + CSV exports of ads, usage, pipeline, audit |
| Dashboards / deployed web apps | PARTIAL (funnel pages) | BUILT | "Build me a tool": hosted mini-app (calculator, quiz, checklist, intake form) on the funnel hosting, sandboxed, entries stored |
| App with DB + auth | MISSING | PARTIAL | Tool entries stored per workspace (owner views/export); no end-user auth on tools |
| Scheduled / recurring tasks | HAVE | HAVE | "every Monday send me…" from chat, in-app delivery (never email) |
| Morning business pulse | PARTIAL (numbers summary) | BUILT | Today page + chat "pulse": work, approvals, ads spend/CPA, pipeline, credits, Stripe revenue; what moved vs prior 7 days; honest not-connected states |
| Plan my day + Latest feed + All caught up | MISSING | BUILT | Greeting banner, Plan day, Latest feed, "All caught up. Nothing waiting on you." |
| Investor updates / board packs | MISSING | PARTIAL | Pulse PDF is the base; dedicated board-pack template later |
| Ad audit: pause waste, budget shift, hook rate | HAVE | HAVE | ads_analysis findings with pause/scale fixes through the gate (only act_2947906705578457 actionable) |
| CFO finance (Stripe/QuickBooks/NetSuite/GA) | PARTIAL (Stripe actions) | BUILT (Stripe) | Finance view: revenue 30d, MRR, refunds, balance from Stripe read-only; QuickBooks/NetSuite MISSING |
| CRM replacement | PARTIAL (GHL) | BUILT | Built-in pipeline (stages, value, next step) + CSV/XLSX; GHL stays for live sync |
| Outbound lead lists + sequences | HAVE | HAVE | prospect finder, outreach loop, all sends gated |
| Content engine | HAVE | HAVE | studio, social schedule, video ads |
| Learns the team (skills) | PARTIAL (memory facts) | BUILT | Playbooks page: learned facts + saved playbooks ("save this as a playbook"), view / run / delete |
| Work you didn't ask for | MISSING | BUILT | Suggestion cards in the feed (rule-based, dismissible, never act on their own) |
| Per-tool approval rules | PARTIAL (standing permission) | BUILT | Per area: Ask (default) / Always ask (even reads) / Block. Tightening only, enforced in exec_hub.propose |
| Audit logs | HAVE | HAVE (+export) | Audit page; CSV export added |
| Usage page: where credits went | PARTIAL (/api/usage counts) | BUILT | Credits by feature and by day, run-rate forecast, days left, low warning |
| Credits roll over 1 month, top-ups never expire | PARTIAL (top-ups roll, allowance expires) | BUILT (flag OFF) | `rollover_months` config (0 = today's behaviour); FIFO, rolled credits expire after one cycle |
| Clean-workspace data wipe | PARTIAL (deletion request page) | BUILT (flag OFF) | Client workspace only, typed confirm, snapshot first; owner workspace refused |
| Full account delete | PARTIAL (request form) | BUILT (flag OFF) | Client workspace only; logs request and suspends; owner refused |
| Workspace isolation | HAVE | HAVE | tenancy: own DB + files per buyer |
| Slack / Teams / Discord presence | PARTIAL (Telegram, web) | PARTIAL | Slack switch exists box-only; Teams/Discord MISSING |
| Notion-like intranet (Me / Company / People / OS sections) | PARTIAL (sidebar groups) | PARTIAL | Department "OS" = our Grow/Build/Ads groups; Directory/Who to ask/Days off MISSING |

## Not copied on purpose
No mascot, no Viktor branding or copy. Premium MBang AI look (font-display, signal accent, 18px cards).
