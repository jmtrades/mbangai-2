# Scale report (1 Nov 2026, launch-readiness pass)

All load ran on **staging only** (`/workspace/stage-scale`, ports 8881/8883) with the AI provider replaced by a stub that simulates provider latency, so no real AI credits were spent and live was never loaded. Live (:8860) answered 200 on every 5-second check during every ramp. Everything is synthetic and labelled `scale-NNNNN` / DEMO; nothing was sent to anyone.

Staging data: **5,128 workspaces, 100,074 chats** (synthetic). Each virtual member has its own session and its own client IP (`X-Forwarded-For`), as they would through the tunnel. Each one loads 3 screens, then sends one agent chat and streams it to the end.

## What was tested, and the result

### 1. Agent chats under concurrent load (`scale/ramp.py`)
| Members at once | Code | Chats finished | Errors | First reply p50 / p95 | Finished p50 / p95 | Screen loads p50 / p95 |
|---|---|---|---|---|---|---|
| 50 | before (c788777) | 50/50 | 0 | 12.4s / 12.7s | 17.1s / 18.0s | 1.5s / 1.8s |
| 50 | after | 50/50 | 0 | **0.86s / 0.98s** | 16.3s / 16.9s | 0.43s / 0.91s |
| 150 | before | 133/150 | **17 never finished** | 63.3s / 63.3s | 63.9s / 64.7s | 2.3s / 3.5s |
| 150 | after (final, 1fdf9c3) | **150/150** | **0** | **4.4s / 4.6s** | 31.4s / 70.4s | 1.4s / 3.1s |
| 300 | mid-fix (before d9ce4df proxy fix) | 143/300 | 157 (members signed out: 401) | 95.3s / 102.9s | 107.0s / 108.4s | 3.2s / 6.2s |
| 300 | after (final, 1fdf9c3) | **300/300** | **0** | 146.4s / 152.4s | 153.9s / 155.8s | 3.2s / 6.2s |
| 500 | after (497321f, 13:59) | 159/500 | 341 (client gave up waiting at 35-40s) | 137.2s / 152.5s | 164.5s / 165.9s | 5.4s / 12.1s |

**Passed:** up to 150 members chatting in the same moment, 0 errors, first reply under 5s. 300 at once: every chat finishes with 0 errors and nobody gets signed out.
**Did not pass:** 300+ members sending in the *same second* queue for about 2.5 minutes before the first reply, and at 500 most chats didn't finish within the test's patience window. That is the ceiling of one app process on one box (see bottlenecks). For a 100+ member launch, where members arrive over minutes rather than in one second, this is enough headroom. For thousands of members it is not.
Staging app memory peaked at **3.97 GB** during the final 150+300 run (4.48 GB during the 500 level); the box has 16 GB shared with live.

What changed (all promoted to live at 14:21 UK, tag `pre-promote-1420`):
- `122ba5b` one lock per database file. Before, a single process-wide lock queued every SQL statement in every workspace behind each other (py-spy).
- `497321f` + `1fdf9c3` reuse database connections per thread. Before, every statement opened a new connection and re-parsed a ~100-table schema, which was ~75% of server time at 50 users.
- `dadee60` creative-job watchers use a cached read. Before, 330+ watcher threads re-parsed a 1.6 MB jobs file every 6 seconds.
- `89efbf9` startup skips workspaces already on the current schema: restart with 5k workspaces went **174s → 6s**.
- `d9ce4df` a slow app never signs members out at the proxy (it answers "busy" instead and doesn't cache failed checks). This caused the 401s at 300.

### 2. Owner dashboard with large member counts
- `/api/owner/command` at 5,128 workspaces / 100,074 chats: **warm p50 78 ms, max 86 ms**, counts exact against the seed. The first 60s after a restart is cold: 330–800 ms. **Passed.**
- Live after promote: 45 ms; log search 7 ms; CSV export 6 ms; a bogus session gets 401. Sample rows carry `demo: true` (19 flags on live).

### 3. Credits at high volume
- Debits are atomic and can't go below zero. A shortfall is logged as "uncollected", not charged twice. Top-up fulfilment is idempotent across processes.
- `tests/test_credits_concurrency.py` (multi-process; the old code went to −18.8): **passes**. `test_credits.py` 7/7 and `test_viktor_credits.py` 1/1 also pass. Every ramp chat debited credits through the same path, with 0 credit errors. **Passed.**

### 4. Nothing outgoing without the owner's approval
- `tests/test_outgoing_paths.py` (7/7 pass, mutation-checked) checks the list of every sending or spending operation. Each one waits for approval and never runs on its own. Standing permission is locked off. A call-site scan finds no sender outside the gate, and timed senders only replay approved plans.
- Ad pauses (Meta, Google, TikTok) and HighLevel tags now wait for approval too. Meta auto-optimise is locked at 0 (a request for >0 gets 403). `test_automation.py` 3/3: the 5 outward settings can't be switched to automatic (403). **Passed.** No approval cards were approved and nothing was sent in any test.

## Bottlenecks and single points of failure (honest)
| # | Weak point | What breaks | When it matters |
|---|---|---|---|
| 1 | **One box** (16 GB, shared by live, staging, browser and backups) | If the box dies, everything is down. A heavy job (tests, render, browser) slows live. | Now. The watchdog restarts the app, but not the box. |
| 2 | **SQLite files on local disk** | Fine for one process. Can't be shared by several app servers, and writes serialise per file. | Past one server (roughly 300+ members active at the same moment). |
| 3 | **Free ngrok tunnel** | One URL tied to this box, a warning page, and free-tier request/bandwidth limits. If the tunnel drops, the public link is down. | Launch day with 100+ members (Junior declined the upgrade for now). |
| 4 | **One uvicorn worker** (one Python process) | CPU-bound on one core under load. This is what produced the 300/500 queueing above. | 300+ members chatting in the same moment. |
| 5 | **In-process queues and threads** (agent runs, creative watchers, schedules, jobs loop) | A restart drops in-flight runs (members rerun them). Can't spread across servers. | Restarts during busy hours; any multi-server move. |
| 6 | **AI provider rate limits** | Capped at 32 calls in flight and 3 per workspace, renders at 2. Bursts past that wait in line, and provider 429s surface as "busy". | Real traffic at scale (the ramp used a stub, so real latency will be worse under burst). |
| 7 | **Backups on the same disk** | Every 2 hours, each one restore-verified, but stored on the same box. Lose the disk and you lose the backups. | Now. Needs an off-box copy. |
| 8 | Headless browser pool (3) | Research falls back to plain cited reads when busy. A hung Chrome is killed by the watchdog (fixed today). | Heavy research bursts. |

## Roadmap for thousands of members (costed estimates, nothing bought)
Prices are typical list prices as of late 2026 and need checking before any purchase. **Nothing has been purchased.**
1. **Stable public URL**: ngrok paid ($20/mo, declined for now) or a real domain behind Cloudflare (domain about $10–15/yr, free tier). *Before or right after launch.*
2. **Off-box backups**: nightly copy to object storage (S3/R2/B2), about $1–5/mo at this size. *This week.*
3. **Dedicated server** for live, separate from staging and agent work: 4–8 vCPU / 16–32 GB VPS, about $40–120/mo. *Before ~300 active members.*
4. **Postgres** (managed, about $15–60/mo to start) instead of per-workspace SQLite files, so several app processes can share data. About 1–2 weeks of migration work (no migrations during launch week).
5. **Several app workers behind a load balancer** plus a **job queue** (Redis about $10–30/mo, plus worker processes), so agent runs survive restarts and spread across cores and servers. About 1–2 weeks.
6. **Higher AI provider tiers** and per-plan rate limits. Cost scales with usage, which members fund through credits.
7. **Monitoring and alerts** (uptime plus error tracking, free to about $30/mo) and a second region or a warm standby, once revenue justifies about $100–300/mo more.

Rough running cost at about 1,000 active members: **about $250–600/mo in infrastructure, plus AI usage** (paid by member credits). At 5,000+ members, plan for about $1–3k/mo in infrastructure across 2–3 app servers, managed Postgres, Redis and object storage.

Files: `/workspace/launch-e2e/scale/` (ramp.py, ramp_before.log, ramp.log, ramp300b.log, ramp_final.log, mon.log, prof150.txt). Chart: `/workspace/strategy/MBANG_PITCH/redesign/progress/agent11/final_scale_ramp.png`.
