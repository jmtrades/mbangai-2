# Release runbook (Package 43 preparation)

Status: **prepared, NOT deployed, NOT load-tested at 700 members.** Nothing in this document has been run against a public
server, domain, certificate, mail provider or paid AI provider. Every real step below is **Builder-owned** and needs the
approvals named in it. Evidence levels used here: BUILT (code + offline tests), CONTROLLED (exercised against a local fixture),
BLOCKED (needs access, money or a decision that this package does not have).

## 0. Release checklist: what has never been run (read before every release)

- [ ] **The Docker image has never been built.** `deploy/Dockerfile` and `deploy/docker-compose.yml` (Shape B) have only been
      syntax-checked. The first build on a machine with Docker is a release task of its own, not a formality.
- [ ] **Shape A has never run on a real host.** The systemd units, the health / backup / logrotate timers, Caddy and
      `deploy/healthcheck.sh` (`docs/DEPLOYMENT_LINUX.md` section 3) have never been started on a Linux server. Treat the first
      install as a rehearsal: expect to fix the units.
- [ ] The only layouts that have run are the Linux box's cron watchdog scripts and the Render service. Anything this runbook
      says about Shape A or Shape B is a procedure, not a record.
- [ ] `OPERATOR_SECRET_KEY` is set on the host (Google sign-in is off without it), and neither `OPERATOR_DRAFT_PREVIEW_OPEN`
      nor `OPERATOR_LLM_STUB` is set (`/ready` answers 503 in production while either is on). `docs/ENV_VARS.md` lists every variable.
- [ ] **The real-pack citation test has been run against the knowledge pack this release ships, and it passed (not skipped).**
      It is skipped by default on any checkout with no built pack, and CI (`.github/workflows/tests.yml`) has no pack, so a green
      suite does not show that it ran. On the release host, or any machine holding the built pack, point `OPERATOR_REAL_PACK_PATH`
      at the pack directory (the `kbpack_<sig>` folder that holds `meta.json`) and run the one test by name:

      `OPERATOR_REAL_PACK_PATH=/path/to/kbpack_<sig> OPERATOR_REQUIRE_REAL_PACK=1 .venv/bin/python -m pytest -q -rs tests/test_goal_jobs.py::test_real_pack_every_plan_step_cites_ids_that_resolve_in_the_live_knowledge_pack`

      Expect `1 passed`. `1 skipped`, a failure, or a path with no `meta.json` (the test fails on that, it does not skip) blocks
      the release. Record the pack's `sig` and the result in the release ticket. (`tests/test_audit_596_ops.py` keeps this item here.)

## 1. Release candidate and pin

1. Builder chooses the release commit `<release-commit>` on the integration branch and records it in the release ticket.
2. The knowledge store is part of that pin: `data/knowledge_store/ledger/ledger.jsonl` is committed and its 8 large payloads
   are Git LFS objects. A deploy is a git checkout of `<release-commit>` followed by `git lfs pull`.
3. Builder reruns the full baseline plus the security, cross-tenant, browser, provider and semantic suites against that exact
   pin (handoff Phase J). Any failure is a release blocker unless Junior explicitly accepts it as a residual risk.

## 2. Pre-start gates (every start, automatic)

| Gate | Command | Fails when |
|---|---|---|
| Knowledge store hydrated | `scripts/ks_hydration_check.py` (systemd `ExecStartPre`, container `CMD`) | ledger unreadable; `views/current` missing, not a directory or incomplete; a view file missing; counts differ from `OPERATOR_KS_EXPECT_*`; any of the 8 LFS payloads missing, still a pointer file, or its sha256 differs from its oid |
| Venv matches lock | `scripts/ensure_venv.sh` | requirements.lock changed and the rebuild fails |
| Settings present | `scripts/preflight_live.py --env deploy/.env` (manual, before the first start) | required settings missing (never prints values) |

`--deep` additionally hashes every read-view file against its blob (minutes; use before a release, not every start).

## 3. Migrations (schema changes added this session)

All schema changes since base commit `0bda87a0` are **forward-only, additive and idempotent**: each module runs its own
`CREATE TABLE IF NOT EXISTS` and then `ALTER TABLE ... ADD COLUMN` guarded by `PRAGMA table_info`, at first use, in every
workspace database (owner `operator.db` and each `tenants/<id>/*.db`). There is no separate migration command; the first
request that touches a module migrates that database. Found with
`git diff 0bda87a0 -- 'operator_ai/*.py' | grep '^+.*ALTER TABLE'` (tests/test_release_prep.py keeps this list complete).

| Table | Change | Module | Package |
|---|---|---|---|
| `coach_tasks` | ADD `signal_key` TEXT, `window_start` TEXT, `note` TEXT, `closed_ts` REAL (+ unique signal_key index) | agents/accountability.py | 45 |
| `drill_cards` | if the old shape (no `member`): RENAME to `drill_cards_legacy`, CREATE the member-bound table, copy rows as member `owner`, DROP the legacy table | beyond.py | 32/35 |
| `drill_cards` | if no `tenant` column: copy the table to `drill_cards_bak_member_key` (rollback copy), RENAME to `drill_cards_pre_tenant`, CREATE with `tenant` TEXT NOT NULL and `UNIQUE(tenant, member, objection, prompt)`, copy every row with tenant = this database's workspace (`owner` for the owner DB), verify the row counts match (raises and keeps the backup if not), DROP `drill_cards_pre_tenant`; audited as `drill_cards_tenant_member`. Rows still keyed to the shared `owner` sentinel move to the workspace owner's own username the first time the OWNER opens their drills (`beyond.claim_legacy`); members and coaches never inherit them | beyond.py | 32/35 |
| `ex_email_seq` | ADD `conn_gen` INTEGER, `conn_account` TEXT (connection generation + account hash the sequence was approved on; NULL on older rows = only revocation/expiry are re-checked) | areas/email_send.py | 41/46 |
| `ex_social_queue` | ADD `conn_account` TEXT (account hash the plan was approved on) | areas/social_schedule.py | 36/41/46 |
| `member_calls` | ADD `thread_id` INTEGER (the chat thread requests made on this call run in; via `exec_hub.add_columns`) | member_call.py | section 7 |
| `channel_messages` | ADD `provider_message_id` TEXT, `delivery_status` TEXT (the provider's own id and last delivery report; NULL on older rows; via `exec_hub.add_columns`) | channels.py | section 2A |
| `vsl_leads` | ADD `self_reported` REAL DEFAULT 0 (when the lead SAID they booked; a pending signal only) | vslfunnel.py | 12/13 |
| `webinar_tasks` | NEW table `webinar_tasks(key TEXT PRIMARY KEY, qid, claimed_by, claimed_at, done_at)`: durable one-per-key claim for webinar drafts / series rollovers | webinar_system.py, webinarrun.py | 28 |
| `call_consents` | ADD `tenant` TEXT | call_review.py | 34 |
| `ex_actions` | ADD `binding` TEXT, `session` TEXT | exec_hub.py | 41 |
| `ex_email_seq` | ADD `claimed_by` TEXT, `claimed_at` REAL, `cancelled` INTEGER DEFAULT 0, `message_id` TEXT, `receipt` TEXT (via `exec_hub.add_columns`) | areas/email_send.py | 41/14 |
| `goal_runs` | ADD `actor` TEXT, `tenant` TEXT, `plan_hash` TEXT | goals.py | 38 |
| `task_progress` | ADD `thread_id` TEXT (the chat that started the run; NULL on older rows, which a chat does not show) | task_events.py | live retest |
| `goal_steps` | ADD `claim_key` TEXT, `plan_hash` TEXT | goals.py | 38 |
| `member_memory` | ADD `version` INTEGER DEFAULT 1, `lineage` INTEGER, `superseded_by` INTEGER, `superseded_at` REAL, `prov` TEXT | member_memory.py | 20 |
| `oauth_states` | ADD `tenant` TEXT, `conn` TEXT, `scopes` TEXT | oauth_connect.py | 46 |
| `browser_sessions` | ADD `worker_url` TEXT (the internal address of the web process holding a live session) | agentpc/browser_session.py | 39 |
| `w5_prospects` | ADD `identity` TEXT, `evidence` TEXT, `fetched_at` TEXT, `source_limitation` TEXT | prospect_finder.py | 08 |
| `support_tickets` | ADD `category`, `severity`, `scope` DEFAULT 'platform_member', `assigned_to`, `escalate_to`, `sla_state` TEXT, `sla_due` REAL | support.py | 56 |
| `voice_audio_turns` | ADD `timing` TEXT | voice_audio.py | 40 |
| `voice_consents` | ADD `person` TEXT, `revoke_request_id` TEXT, `provider_deletion` TEXT | voice_clone.py | 40 |
| `vsl_leads` | ADD `booking_id` TEXT, `personal_video` TEXT, `opted_out` INTEGER DEFAULT 0 | vslfunnel.py | 13 |
| `web_regs` | ADD `tz` TEXT DEFAULT '', `offer_anchor` REAL, `opted_out` INTEGER DEFAULT 0 | webinarrun.py | 28 |
| `credit_lots` | NEW table `credit_lots(lot_id PRIMARY KEY, source, granted, remaining, expires_at, order_id, ...)`: billing v2 credit lots (rollover, allowance, topup, comp, overdraft) | credit_lots.py | billing B2 |
| `credit_ledger` | ADD `entry_id` TEXT (unique index: idempotency key), `lot_id`, `price_book_version`, `action`, `hold_id` TEXT, `provider_cost_usd` REAL, `stripe_object`, `tenant_id`, `actor`, `reason` TEXT; append-only (no UPDATE/DELETE anywhere) | credit_lots.py | billing B2 |
| `credit_holds` | ADD `parts` TEXT (lot split), `action` TEXT, `job_id` TEXT, `est_qty` REAL, `settled` REAL, `provider_cost_usd` REAL | credit_lots.py | billing B2/B3 |
| `users` | ADD `last_login` REAL (last sign-in, shown on the owner's member list; guarded ALTER on start) | auth.py, db.py | master P1-10 (addendum c87a9f85) |
| `agent_client_msgs` | ADD `th` TEXT (digest of the message a chat client_id was first used for; a different message with the same id is refused with 409; guarded ALTER at first use, older rows have none and behave as before) | agent.py | round on 53d72055, D-2 |
| `credit_wallet` | ADD `interval` TEXT, `term_end` REAL, `billing_state` TEXT, `price_book_version` TEXT | credit_lots.py | billing B2 |
| `credit_grants` | ADD `recurrence` TEXT DEFAULT 'none' (monthly recurring owner grants; registry database, guarded ALTER on start); NEW tables `credit_grant_applications`, `credit_grant_cycles` (one row per grant per member, and per monthly cycle) | credit_grants.py | PART 4 groups 4a+4b |
| `whop_memberships` | ADD `ev_ts` REAL (time of the newest Whop event applied to this membership, so a late older event never overwrites a newer one; guarded ALTER on start, older rows have none and are treated as oldest) | whop_billing.py | t918u |
| `threads` | ADD `test` INTEGER DEFAULT 0, `pending_url` TEXT, `awaiting_consent` INTEGER DEFAULT 0 (guarded ALTER; older rows have none) | threads.py | chat threads |
| `avatar_calls` | ADD `mode` TEXT (`video` or `voice`) when the column is missing; guarded by `PRAGMA table_info` | avatar_call.py | t990u |
| `commas_orders` | ADD `trial` INTEGER DEFAULT 0, `trial_until` REAL DEFAULT 0 (7-day membership trial checkout and conversion; guarded ALTER at first use) | commas_billing.py | 7-day trial |

Versioned stores (`operator_ai/data_layer.py` `MIGRATIONS`, recorded in each database's `_schema_version` table) are reported
per database by every backup (`MANIFEST.json` -> `schemas`) and by `scripts/restore.sh --check`.

Migration rehearsal (Builder, before the release): restore the latest production archive into a scratch data dir
(section 6), start the candidate against it with `OPERATOR_DISABLE_LLM=1`, open each area once (or run
`scripts/restore_drill.py <archive>`), then run `scripts/restore.sh` on a fresh backup of the scratch dir with `--check` and
compare the `schemas` section: only the columns above may have been added.

## 4. Rollback

Triggers (any one, decided by the stop authority named in the pilot approval): a P0/P1 defect, cross-tenant data exposure,
data loss, sustained error rate above the pilot threshold, an unmetered or unexpected AI cost, or a failed restore check.

1. **Stop** the service (`systemctl stop operator-ai`, or `docker compose stop app`). Take a backup of the current state anyway
   (`scripts/backup.sh`) so the bad state can be examined later.
2. **Code**: on a rollback branch, `git revert` the package commits in **reverse order** (newest first), one commit per revert,
   so each step is reviewable; never `git reset` a shared branch. For this session's packages that order is, newest first:
   `git log --oneline 0bda87a0..<release-commit>` read from the top. Build and run the baseline tests on the reverted tree.
   Because every migration above is additive, older code ignores the extra columns; it does **not** need a schema rollback.
   The one exception is `drill_cards`: older code expects the table without `member`; on a code rollback past Packages
   32/35 restore the pre-release archive (step 3) instead of running old code on the new table.
   The per-tenant+member drill migration keeps its own rollback copy in every database it touched: with the service stopped,
   per database `sqlite3 <db> "DROP TABLE drill_cards; ALTER TABLE drill_cards_bak_member_key RENAME TO drill_cards;"` restores
   the exact pre-migration table (same ids, member keys and progress; grades made after the migration are lost, so export
   `SELECT * FROM drill_cards` first if they matter). Rehearsed in tests/test_drill_per_member.py. Once the release is accepted,
   `DROP TABLE drill_cards_bak_member_key` per database (the migration never reads it again).
   `webinar_tasks`, `vsl_leads.self_reported` and the `conn_gen`/`conn_account` columns are additive: older code ignores them.
3. **Data**, only when data is wrong (not for a pure code defect): `scripts/restore.sh <pre-release archive> --check`, then
   `scripts/restore.sh <pre-release archive>`. It refuses a partial, tampered or legacy archive, a target holding databases the
   archive does not know (`--keep-extra` only after a decision), and a knowledge store that does not contain the archive's
   ledger head. Replaced files stay as `<name>.pre_restore_<ts>`.
4. **Knowledge store**: never edited in place. A bad store state is fixed by checking out the previous pin's
   `data/knowledge_store/ledger` and blobs (`git lfs pull`), rebuilding the view, and rerunning `scripts/ks_hydration_check.py`.
5. Start, run `deploy/healthcheck.sh --ready`, record the rollback evidence (commands, outputs, times) in the release ticket.

## 5. Backups

`scripts/backup.sh` (systemd timer / compose `backup` service, every 6 h; retention below) writes `data_<ts>.tgz` (0600):

* every SQLite database (`*.db` at the top of the data dir, `tenants/**`, `domains/*`), online backup, with schema versions;
* application state files: `tenants/`, `sites`, `deliverable_files`, `agent_uploads`, `uploads`, `video_ads`, `invites`,
  `playbooks`, `schedules`, `agent_memory`, `kb`, `catalog`, `ai_ledger` (the authoritative paid-AI ledger), `webinars`,
  `webinarrun`, `settings`, creatives job state;
* encrypted vault files (`secrets/vault.bin`, `tenants/<id>/secrets/vault.bin`). Vault keys only with
  `OPERATOR_BACKUP_INCLUDE_VAULT_KEYS=1`; otherwise they are escrowed separately (**Builder-owned**: where, who holds access);
* the knowledge store **reference**: format, ledger entries, head seq + hash, last commit id, ledger sha256, view commit, LFS
  payload list, and the committed pin (git HEAD and whether the working ledger equals the committed ledger blob). The store's
  1.9 GB of content is not copied: it is restored from git + LFS at the pinned commit. The pointer also records the
  **mirror/pack-log reconciliation** (`mirror` section: pack-log entries, last pack, and whether the mirror on disk matched
  the log, or `checked: false` when the mirror is not reachable from the host: never counted as a pass);
* **full disaster-recovery mode** (`state_backup.py backup --ks full`, or `OPERATOR_BACKUP_KS=full`): the store CONTENT
  travels too (ledger, content-addressed blobs, `STATE.json`, `mirror_log.jsonl`); views and `index.sqlite` are derived and
  recorded by commit id. Run it at least daily to an off-site target; the 6-hourly reference archive stays small;
* compatible configuration: `OPERATOR_*` variable NAMES, values only for an allowlist of non-secret switches (never secrets);
* `MANIFEST.json`: sha256 + size of every file. A backup refuses to run without a knowledge store unless
  `OPERATOR_BACKUP_ALLOW_NO_KS=1`, which records the absence explicitly.

Off-site copy: `OPERATOR_OFFSITE_BACKUP` (rclone/rsync target, **Builder-owned** account and encryption).

## 6. Restore rehearsal (procedure)

Run before the release and then monthly. Never against the live data dir.

1. `scripts/backup.sh` (or pick the newest archive from the off-site copy - rehearse the off-site path at least once).
2. `scripts/restore.sh <archive> --check` - must print every database's schema versions, `N file(s) verified`, and that the
   current knowledge store contains the archive's head.
3. Restore into an **empty scratch dir**: `OPERATOR_DATA_DIR=$(mktemp -d) scripts/restore.sh <archive>`.
4. `scripts/restore_drill.py <archive>` - boots the app on a scratch copy (LLM disabled), reads `/api/health`, every funnel
   and registered domain, and the data-layer check; writes `restore_drill_<ts>.json` next to the archive.
5. Negative rehearsal (all must refuse and change nothing): an archive with one byte changed, an archive with a database removed,
   an archive with no `MANIFEST.json`, and a restore while `OPERATOR_KNOWLEDGE_STORE` points at a store behind the pin.
   `tests/test_release_prep.py` exercises exactly these cases on a temp data dir (CONTROLLED evidence; no real data).
6. Full rehearsal into an isolated destination (never the live data dir or the live store):
   `python scripts/state_backup.py rehearse <full archive> --dest $(mktemp -d)/rh` restores the application state and the
   knowledge store content, verifies every file hash, every blob against its address, the ledger head against the backup
   pointer and each database's integrity, and writes `rehearsal.json` (`full_disaster_recovery: true` only when the store
   content, the mirror reconciliation and every check passed). `tests/test_backup_restore_full.py` exercises it (CONTROLLED).
7. **Restore only with the app stopped.** `restore` refuses (exit 2, nothing touched) while the app's leader lock is held or,
   on Windows, while a database file is open in another process (the app's cached SQLite connections keep files open, so they
   could not be swapped). Stop every app/jobworker process for that data dir first.
8. After every restore, external actions that were **in flight** in the snapshot (`ex_actions` running, `ex_email_seq`
   sending, `meta_actions` running) are held as `unknown` and `spend_requests` executing become `interrupted`, recorded in
   `RESTORED_FROM.json` and the audit log. Resumed workers never replay them; reconcile each with the provider's readback.
9. Record: archive name, size, time to restore, drill report, and who ran it. RTO target and RPO (6 h with the default timer)
   are **Builder/Junior decisions** to confirm.

## 7. Observability and alerts

| Signal | Source | Alert (proposed; Builder wires the channel) |
|---|---|---|
| Liveness / readiness | `deploy/healthcheck.sh`, `/health`, `/ready` | 4 slow checks in a row (the health timer restarts); any restart loop |
| Knowledge store | `scripts/ks_hydration_check.py --json`, `integrity.json` from `knowledge_store.verify` | any problem; start refused |
| Backups | newest `data_*.tgz` age, `restore.sh --check` exit code | no archive in 2 x interval; verify failure |
| AI queue | `llm.inflight()` (`OPERATOR_LLM_MAX_INFLIGHT`=32, `OPERATOR_LLM_PER_WORKSPACE`=3, `OPERATOR_LLM_SLOT_WAIT`=40 s), "AI busy" fallbacks | busy-fallback rate above the pilot threshold for 10 min |
| AI spend | `operator_ai/ai_ledger.py` `summary()` (reserved + committed + unknown) | 50 % / 80 % of the activated cap; any `unknown` entry; any chain break |
| Errors | app log `data/logs/*.log`, Caddy access log (5xx share) | 5xx share > 1 % over 5 min |
| Resources | host metrics (CPU, RSS, disk free on data and backup volumes) | disk < 15 % free; RSS growth without plateau |

## 8. Retention

* Backups: grandfather-father-son in `scripts/backup_retention.py` - newest 20, plus one per day for 14 days, per ISO week for 8
  weeks, per month for 12 months.
* Logs: `scripts/rotate_logs.sh` (20 MB x 5 gzipped per log); Caddy access log rolled at 20 MB x 5.
* Member data retention and deletion periods, and how long backups may keep data of a member who asked for deletion, are
  **privacy/legal decisions (Builder + Junior)**; record them before the pilot. Backups older than that period must be removed
  or the deletion re-applied after any restore.

## 9. DNS, TLS and mail sender verification (Builder-owned, BLOCKED here)

* DNS: A/AAAA for `OPERATOR_DOMAIN` to the server; CAA permitting Let's Encrypt if CAA is used.
* TLS: Caddy obtains and renews the certificate (`ACME_EMAIL`); verify with a real browser and `curl -fsS https://$OPERATOR_DOMAIN/ready`.
* Mail sender: SPF, DKIM and DMARC for the sending domain, the provider's sender/domain verification, bounce and complaint
  handling, and a seed-inbox deliverability check. None of this can be done or claimed from this box; no mail is sent by this package.

## 10. Representative 700-member load plan (NOT executed)

**This plan is NOT executed.** Running it needs Builder + Junior approval of scope, users, limits, stop authority and cost, an
ACTIVE activation record in the authoritative ledger `operator_ai/ai_ledger.py`, and it must fit inside that ledger's money rule:
**USD 40 total, which includes the USD 15 smoke slice** (smoke USD 15 + everything else USD 25 = USD 40, never USD 55). The ledger
reserves before every paid call and counts reservations and unknown outcomes against the cap; a run that would exceed it is held.

The existing probes (`scripts/load_test.py`, `scripts/load700.py`, `scripts/load_probe.py`) are **fixture/local HTTP load**. They
now count only 2xx as success, fail on failed transactions, and prove the requested concurrency (a hidden worker cap fails the
run), but they are not 700-member AI capacity evidence.

### 10.1 Workload model (assumptions to confirm)

* Members: 700 registered; peak-hour active share `a` = 20 % (140 members); arrivals Poisson with a launch spike of 3 x the
  hourly mean in the first 10 minutes; think time 5-30 s between page actions (lognormal).
* Per active member per peak hour: 12 page reads, 2 writes, `k` = 3 AI requests (coach chat, review, draft) of which 1 streams.
* AI request size per path (measure from the smoke slice, do not guess): input tokens `t_in`, output tokens `t_out`.
* Provider quotas: requests/min and tokens/min of the activated model (Builder reads them from the provider account); the app
  bounds in-flight AI calls with `OPERATOR_LLM_MAX_INFLIGHT` and per-workspace slots, and returns "AI busy" after the slot wait.

### 10.2 What is measured

Arrival rate achieved vs planned; p50/p95/p99 latency per page and per AI path (time to first token, completion); queue depth
and slot-wait time; "AI busy" fallback rate; HTTP error rate (only 2xx is success); failed transactions; provider 429/5xx;
process RSS, CPU, open files; disk growth of the data and backup volumes; ledger reserved/committed/unknown; recovery after a
forced restart mid-run (time to ready, no lost or duplicated writes, no orphaned reservations).

### 10.3 Cost estimate formula

```
calls            = members * a * hours * k                       # AI requests in the run
cost_per_call    = (t_in * P_in + t_out * P_out) / 1000           # P_in / P_out: USD per 1K tokens from ai_ledger.pricing() (pricing_version recorded)
cost_usd         = calls * cost_per_call * (1 + r)                 # r: retry/regeneration share observed in the smoke slice
max_calls        = floor((USD 25 - reserved_unknown_usd) / (cost_per_call * (1 + r)))   # the non-smoke remainder of the USD 40 cap
```

Example with symbols only (prices are not assumed here): 700 members x 20 % x 1 hour x 3 = 420 AI calls. If the smoke slice
measures `cost_per_call * (1 + r)` above USD 25 / 420 = USD 0.0595, a full representative hour does not fit the cap; the plan
then runs a **bounded sample** (`max_calls` real AI calls spread across the arrival curve) while the remaining AI requests are
served by a labelled stub, and the report states the sample size and that capacity above it is extrapolated, not measured.

### 10.4 Steps once approved

1. Smoke slice (purpose `smoke...`, within USD 15): 10-20 real AI calls per path to measure `t_in`, `t_out`, latency, `r`.
2. Compute `cost_usd` and `max_calls`; Builder + Junior approve the numbers and the stop rules (error rate, p95, spend).
3. Staging copy only (never the live ports; DEMO workspaces labelled "DEMO load"); start from a restored production-shaped
   archive; run the arrival curve with `scripts/load_probe.py`-style accounting for HTTP and the ledger for AI.
4. Stop immediately on a stop rule; reconcile every ledger reservation; write the report with PASS/FAIL per measure.

## 11. Readiness / REAL_OK

* `/healthz` (liveness, no database) and `/readyz` name the exact candidate: git SHA and dirty flag when the code is a git
  checkout, else `OPERATOR_BUILD_SHA`, else `OPERATOR_BUILD_STAMP` / a `BUILD_STAMP` file written by the deploy bundle.
* `/readyz` returns 503 with `reasons` (database, disk, memory below limit, leader without job workers, data dir not writable,
  and in production: unidentified candidate, single-file database layout, development/test route guard not installed).
  Memory that cannot be measured (no `/proc/meminfo`, e.g. Windows) is reported as unmeasured, not as 0 and not as a failure.
* The body carries `configuration` (no secret values; a count of secret-looking variables) and `capabilities` (available and
  unavailable local runtimes: ffmpeg/ffprobe, poppler, tesseract, STT/TTS, Playwright, Xvfb/VNC) plus the scorecard split.
  REAL_OK comes only from a fresh, passed, non-mock connection test or the full AI spend gate; a mock adapter or an available
  model never promotes a row.
* Before a deployment: `python scripts/deploy_prereqs.py --target linux` on the host (exit 1 lists every missing required item;
  secrets are listed by name only).
* The HTTP wiring is a three-hunk app.py patch (Package 43/section 17 report).
