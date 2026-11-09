# Comparison benchmark (internal)

Frozen 2026-11-09 from the public teardown rows in `docs/JEREMY_AI_TEARDOWN.md` section A. Those rows are what the other product claimed publicly when it was researched, not what was measured. Nothing here is a current win over that product.

Levels: BUILT (code exists), INTEGRATED (a member can reach it), CONTROLLED (tested with stand-ins), REAL VERIFIED (a native receipt on a real account), BLOCKED. No row in this table is REAL VERIFIED. Blocker types: credentials, rights, budget, host, engineering.

| Row | Claimed capability | Here | Blocker to the next level |
|---|---|---|---|
| J1 | Chat in the creator's approach | INTEGRATED, CONTROLLED. Answer quality and speed not measured live | budget (AI ledger held) |
| J2 | Telegram and SMS | INTEGRATED, CONTROLLED, with native id and delivery capture | credentials, SMS provisioning |
| J3 | Phone calls with a cloned voice | In-app calls CONTROLLED. No phone number. No clone: refused without subject consent | host, budget, rights |
| J4 | Team seats and group chat | Roles INTEGRATED. Group chat CONTROLLED on Telegram and Slack | credentials |
| J5 | Slack with shared memory | INTEGRATED, CONTROLLED, shared memory across channels | credentials |
| J6 | Paste anything | INTEGRATED, CONTROLLED, with limits. "No limits" isn't claimed | none for this level |
| J7 | Skills | INTEGRATED, CONTROLLED | budget for live quality |
| J8 | Reusable workers | INTEGRATED, CONTROLLED | budget for live quality |
| J9-J12 | Diagnosis workers | INTEGRATED, CONTROLLED. `diagnostic.analyse` picks the stage furthest below benchmark, not the earliest as taught (open) | engineering, budget |
| J13 | Sales-call analysis | INTEGRATED, CONTROLLED. Screen added this run | budget for live quality |
| J14 | Lead rescue | INTEGRATED, drafts wait for approval | credentials |
| J15 | Triggers | INTEGRATED, CONTROLLED. Native social comment webhooks aren't wired, and say so | credentials |
| J16 | Meta and GoHighLevel | Adapters BUILT, practice graph CONTROLLED. HubSpot is read-only | credentials, each write's approval |
| J17 | MCP server | BUILT (`mcp_server.py`), route present | host |
| J18-J20 | User-built reports and audits | Not a product row: possible through tools, not proven | none claimed |
| J21 | Memories and projects | Per-member memory CONTROLLED. Per-project scoping inside one member isn't found | engineering |
| J22 | Business profile | INTEGRATED, CONTROLLED | none for this level |
| J23 | Prompt builder | Not checked in this run | engineering, to confirm |
| J24 | Agentic execution | Goal engine and guarded executors CONTROLLED. "Runs ad accounts" is not claimed | credentials, approvals |
| J25 | Real-time translation in a cloned voice | Text translation BUILT. Voice translation not built, no clone | engineering, rights |
| J26 | Owner console | INTEGRATED, CONTROLLED | none for this level |
| J27 | Knowledge ingestion, Drive sync | BUILT, CONTROLLED | credentials |
| J28 | Plan contents | Procedure ledger: 60 implemented, 515 partial, 41 gap of 969 | engineering |
| J29-J30 | Training data and scale claims | Not comparable, and no scale evidence exists here | not claimed |
| J31 | Answers change with context | Behaviour present, not measured | budget |
| J32 | Disclaimer | INTEGRATED | none |

## Added stack

| Capability | Here | Blocker |
|---|---|---|
| Two-way video call with a remote agent | Session rules CONTROLLED. No real media path, so the screen shows a labelled AI tile | host, keys, SDK install (`docs/CALL_MEDIA_ROUTE.md`) |
| Member computer | Code BUILT. Desktop under a sandbox not run | Linux host |
| Live webinar on Zoom or YouTube | UNSUPPORTED: no integration, no claim | engineering and credentials if wanted |

## Beyond-comparison rows

A row needs a capability the other product lacked and evidence. Candidates, all CONTROLLED only, so none can be stated as a win yet: exact-hash approval binding, no-replay after a killed worker, refused-tactic guards with tests. We don't know whether the other product has these, because the teardown can't show internals.

Not to be claimed anywhere: perfect; no errors; works on every website; better in every aspect; billion times better; ready for launch without native receipts. Earlier rows where the other product was ahead on live connections or answer speed stay as they were: no live comparison has been run.
