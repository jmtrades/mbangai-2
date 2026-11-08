# Production data audit (addendum section 17)

Date: 2026-11-08 (Europe/London). Candidate: branch `windows-local-setup`, base e7770a99 plus the integration-pass working
tree. Scope: every seed, reset, sample, simulate and practice path; startup seeders; background ticks; shared caches; sample
fallbacks; default financial metrics; generated demo assets; public pitch routes; owner-view scoping. Method: grep of
`operator_ai/` and `scripts/` for `DEMO|demo_|sample|seed|fake|mock|fixture|practice|simulate|burst`, reading each hit, and
a route-level classification test that fails when a new route matching those words is not classified.

## The switch

* `live_ops.production()` (new): true only when `OPERATOR_ENV` is explicitly `production`, `prod` or `live`. Nothing infers
  production from hostnames or cookies.
* `live_ops.real()` (changed): true on every non-demo database in split mode (unchanged) **and on every non-demo database in
  production, even in the legacy single-file layout**. Before, a production box left in single-file mode had `real()` false,
  so every `if live_ops.real()` guard in the codebase fell through to the DEMO behaviour (demo prefill, demo rows shown).
* `live_ops.no_fakes()` (changed): also true whenever `production()`.
* `live_ops.DEV_ONLY` + `production_refusal()` + `install_production_guard(app)` (new): an outermost pure-ASGI guard answers
  `403 {"production": true, "route_class": "dev_only"}` for every development/test route before any handler, session lookup or
  database access. `live_ops.require_dev()` / `ProductionRefused` give the same refusal to code called outside HTTP.
* `/readyz` refuses readiness in production when the candidate is unidentified, the database layout is single-file, or the
  guard is not installed (`readiness.ready_report`).

Evidence levels: **BUILT** = code present; **CONTROLLED** = exercised by the named test in a temp data dir.

## Findings

| # | Finding | Location | Disposition | Test | Evidence |
|---|---|---|---|---|---|
| F-01 | Pitch-demo sign-in reachable on any deployment | `app.py:615` `POST /api/auth/demo` | DEV_ONLY: 403 in production | `test_production_isolation.py::test_dev_only_routes_are_refused_in_production_for_every_caller` | CONTROLLED (guard installed in the test; app.py wiring pending patch) |
| F-02 | Shared fictional sample workspace sign-in | `buyer.py:426` `POST /api/auth/sample` | DEV_ONLY; `scripts/sample_tenant.py` refuses in production | same + `test_seeders_refuse_in_production_even_when_called_directly` | CONTROLLED |
| F-03 | Demo cohort reset / demo pipeline run / burst of fictional leads | `app.py:807,857,883,886` | DEV_ONLY; `demo_story.clean_story` and `seed_story_questions` raise `ProductionRefused` in production and on any real database (`demo_story.py:11`) | same two tests | CONTROLLED |
| F-04 | Startup seeds fictional students/leads/clients and a 2,000-student load cohort | `app.py:28-35` (`seed.seed`, `pipeline.seed_scale`) | `seed.seed()` returns without writing in production and on any real database (`seed.py:20-21`). `pipeline.seed_scale` is called from app.py: **app.py patch** skips the whole demo-seeding block in production | `test_seeders_refuse...`; wiring `test_app_py_installs_the_guard_and_skips_demo_seeding_in_production` | seed.py CONTROLLED; seed_scale skip BUILT as patch, test red until applied |
| F-05 | Mock practice ad account reset; generated DEMO creative thumbnails | `app.py:814`; `api_ads.py:24` (`demo-thumb/{id}.svg`, produced by the fixture Meta source `ads_analysis.py:259`) | DEV_ONLY (both) | dev-only route test | CONTROLLED |
| F-06 | DEMO business profile writer | `api_v3.py:124` `POST /api/profile/demo` | DEV_ONLY (already refused on `real()`, now also refused in single-file production) | dev-only route test | CONTROLLED |
| F-07 | `scripts/reseed_leads.py` wrote 3 + 300 fictional leads into the **default database, i.e. the real owner `data/operator.db`** | `scripts/reseed_leads.py:1-12` (before) | Fixed: binds the separate demo DB only; refuses in production and in single-file mode | `test_seeders_refuse...` (subprocess with `OPERATOR_ENV=production`) | CONTROLLED |
| F-08 | Builder pitch-demo reset | `api_v4.py:38`, `scripts/reset_builder_demo.py` | DEV_ONLY; script refuses in production | dev-only route test + script subprocess | CONTROLLED |
| F-09 | Outreach practice run / simulated prospect events (fictional prospects, mock delivery) | `api_v4.py:136,141`; `outreach_loop.py:55` already skips fixtures on `no_fakes()` | DEV_ONLY | dev-only route test | CONTROLLED |
| F-10 | Simulated inbound channel messages (Telegram, Slack, email, SMS, phone, WhatsApp) and simulated phone call | `api_v3.py:199-231`, `api_v5.py:97,154` | DEV_ONLY in production (fabricated messages). Note: `app.py client_path_ok` allows `/simulate` for member workspaces; in production the guard answers first | dev-only route test (member caller included) | CONTROLLED |
| F-11 | Mock-signed payment webhook and simulated payment create members/revenue | `api_v3.py:270,273` | DEV_ONLY | dev-only route test | CONTROLLED |
| F-12 | DEMO AI pass spent the owner's budget on demo screens | `demo_ai.py:13` | `on()` false in production | `test_seeders_refuse...` | CONTROLLED |
| F-13 | Owner command centre error rate showed `0.0` with no traffic (unknown shown as 0) | `metrics.py:46-50` | `error_rate_pct` is `None` with `data_status: "no_data"`; `system()` returns a `freshness` map (source, as_of, ok/missing/no_data) for every tile | `test_metrics_expose_missing_data_status_never_zero` | CONTROLLED. **Web follow-up (not my file):** `web/src/views/OwnerCommand.tsx:170` calls `t.error_rate_pct.toFixed(1)`; it must render `null` as "no data" |
| F-14 | Business pulse tiles showed 0 when the source table could not be read | `office.py:17-33,117-130,159-168` | `_n_known` returns `None`; tiles carry `source`, `as_of`, `data_status`, value `"unknown"` | `test_pulse_tile_is_unknown_when_its_source_is_missing` | CONTROLLED |
| F-15 | `/readyz` always 503 on Windows (memory unmeasured counted as 0 MB) and gave no reason; no candidate identity | `app.py:572-581` | `readiness.ready_report`: unmeasured memory reported, never a failure by itself; `reasons`, `candidate`, `configuration`, `capabilities`. **app.py patch** | `test_readiness_candidate.py` (function level green; HTTP wiring test red until patch) | BUILT/CONTROLLED. Observed on the local probe server (port 8873): `{"ready": false, "checks": {"memory": false}, "mem_avail_mb": null}` |
| F-16 | Background ticks: workers, agent schedules, goals, ops worker, exec hub | `api_v3.py:32`, `agent_schedules.py:241`, `goals.py:1040`, `ops_worker.py:78`, `exec_hub.py:620` | Audited: none inserts fictional rows into a real workspace; `workspace.init` and `outreach_loop.init` already skip fixtures on `no_fakes()` | `test_no_fake_rows_after_startup_and_every_background_tick` (production env, owner DB + two member workspaces, every tick once, lazy-seeding reads) | CONTROLLED |
| F-17 | Schema default `demo INTEGER DEFAULT 1` on `students`, `checkins`, `leads`, `clients`: any insert that omits `demo` labels a real row as fictional (real data hidden from real views) | `db.py:57-60` | **Not my file (db.py).** Proposed reviewed migration: default 0 for new rows; never relabel existing rows automatically. New databases now default to 0 (`db.py`). Existing databases: `scripts/migrate_demo_default.py` (dry run by default, backup first, changes the default only, keeps every row's label; not run automatically and not yet run on real data) | `tests/test_migrate_demo_default.py` | FIXED for new databases; existing ones wait for the owner to run the migration |
| F-18 | Real lead captured by a lead-magnet mini is stored with `demo=1` | `minis.py:97` | **Not my file.** Should be `demo=0` outside the demo DB (`int(db.is_demo_db())`) | none | FIXED (verified 2026-11-08: minis.py:97 inserts demo=int(db.is_demo_db()); a real visitor's lead is real data) |
| F-19 | Real check-ins via a channel and via `POST /api/checkin` stored with `demo=1` | `channels.py:139`, `app.py:1037` | **Not my files.** Same fix: `int(db.is_demo_db())` | none | FIXED (verified 2026-11-08: channels.py:139 and app.py:1039 insert demo=int(db.is_demo_db())) |
| F-20 | "Fictional demo cohort" banner flag is true for the owner app whenever the request is not a member workspace, including the real owner database | `app.py:1114-1118` `_demo_numbers()` | **app.py (not mine).** Should be `db.is_demo_db() or tenant == sample-studio` | none | OPEN (reported) |
| F-21 | Practice mode per executor area (labelled PRACTICE, off by default, fake `practice_*` ids) | `api_exec` `POST /api/mbang/exec/areas/{aid}/practice`, `exec_hub.fake_id` | Reviewed and allowed (explicit opt-in, never counted as live). **Policy decision for Builder/Junior**: add to `DEV_ONLY` if production must not offer practice mode | classification test lists it under `DEV_REVIEWED_ALLOWED` | BUILT |
| F-22 | MockGHL offered an invented calendar in a real workspace | `adapters/ghl.py` | Fixed earlier by the funnel stream (`self.real = live_ops.no_fakes()`, ghl.py:50). With the `no_fakes()` change it is also real in production single-file mode | funnel stream tests | (other stream) |
| F-23 | Owner-only views | `owner_command.py:35-41` (`_owner_only`, `_role_ok`), `app.py` `/api/owner/command/system` | Verified server side: coach in the owner workspace 403, member workspaces 401/403, anonymous 401 | `test_owner_views_enforce_role_and_scope_server_side` | CONTROLLED |
| F-24 | Shared caches: owner command centre summaries | `owner_command.py:20-34` | Already labels stale summaries (`STALE_S`) and uses `UNKNOWN` for missing finance/capacity sources; demo workspaces badged | existing `tests/test_owner_command_truth.py` | CONTROLLED (pre-existing) |
| F-25 | Generated screenshots / pitch tooling | `scripts/capture_screens.py`, `scripts/builder_demo_click.py`, `scripts/mbang_shots.py` | Run only against a server you start; they read through the demo sign-in, which is refused in production, so they cannot produce "production" screenshots of fictional data | dev-only route test | BUILT |
| F-26 | `scripts/purge_demo_rows.py` (removes fixtures older builds seeded into real DBs, dry-run first, backup before apply) | `scripts/purge_demo_rows.py` | Kept as the reviewed migration for already-seeded real databases; it never touches the demo DB and lists demo-flagged queue items without deleting them | existing | BUILT |

Reviewed and allowed (names match the audit words but are real features): `POST /api/auth/reset`, `/api/auth/reset/start|verify`,
`/api/tenant/voice/reset`, `/api/buyers/reset-code`, `/api/ops/practice-plan[/{action}]` (the member's own sales-practice plan),
`GET /api/diagnostic/demo` and `GET /api/coaching/demo` (they return `live_ops.prefill` whenever `real()`, which production now
always is). The list lives in `live_ops.DEV_REVIEWED_ALLOWED`; the classification test fails on anything new.

Not deleted, not relabelled: no fixture was removed; seeded demo rows in the pitch demo database stay labelled DEMO; no
fictional row was relabelled real or vice versa.

## app.py patch (integrator applies; I did not edit app.py)

Three hunks, file `scratchpad/patch/app_py_section17.patch` in the report: (1) skip the demo-seeding block at startup when
`live_ops.production()`; (2) `/healthz` -> `readiness.health_report`, `/readyz` -> `readiness.ready_report(m, dbok, app=app)`;
(3) `live_ops.install_production_guard(app)` after the last `add_middleware` (outermost).

## Fixture-table review and real-data inventory (2026-11-08, read-only, counts only)

Read with `mode=ro`; no row content was read or shown. `scripts/migrate_demo_default.py` dry run on the same databases: every target table has 0 rows, so the
default change would relabel nothing; it is still NOT applied (needs the owner's go-ahead and a stopped server).

| Database | Table | demo DEFAULT | rows | rows demo=1 |
|---|---|---|---|---|
| data/operator.db | `biz_builds` | 0 | 0 | 0 |
| data/operator.db | `calls` | 1 | 0 | 0 |
| data/operator.db | `checkins` | 1 | 0 | 0 |
| data/operator.db | `clients` | 1 | 0 | 0 |
| data/operator.db | `deliverables` | 0 | 0 | 0 |
| data/operator.db | `drive_staged` | 0 | 0 | 0 |
| data/operator.db | `followup_enrollments` | 0 | 0 | 0 |
| data/operator.db | `kb_import` | None | 0 | 0 |
| data/operator.db | `leads` | 1 | 0 | 0 |
| data/operator.db | `profiles` | 0 | 0 | 0 |
| data/operator.db | `queue` | 0 | 0 | 0 |
| data/operator.db | `students` | 1 | 0 | 0 |
| data/operator.db | `studio_runs` | 0 | 0 | 0 |
| data/operator.db | `users` | 1 | 0 | 0 |
| data/operator.db | `ws_files` | 0 | 0 | 0 |
| data/tenants/x7e658c8d/tenant.db | `biz_builds` | 0 | 0 | 0 |
| data/tenants/x7e658c8d/tenant.db | `calls` | 1 | 0 | 0 |
| data/tenants/x7e658c8d/tenant.db | `checkins` | 1 | 0 | 0 |
| data/tenants/x7e658c8d/tenant.db | `clients` | 1 | 0 | 0 |
| data/tenants/x7e658c8d/tenant.db | `drive_staged` | 0 | 0 | 0 |
| data/tenants/x7e658c8d/tenant.db | `followup_enrollments` | 0 | 0 | 0 |
| data/tenants/x7e658c8d/tenant.db | `kb_import` | None | 0 | 0 |
| data/tenants/x7e658c8d/tenant.db | `leads` | 1 | 0 | 0 |
| data/tenants/x7e658c8d/tenant.db | `outreach_loops` | 1 | 0 | 0 |
| data/tenants/x7e658c8d/tenant.db | `outreach_practice_prospects` | 1 | 0 | 0 |
| data/tenants/x7e658c8d/tenant.db | `profiles` | 0 | 0 | 0 |
| data/tenants/x7e658c8d/tenant.db | `queue` | 0 | 0 | 0 |
| data/tenants/x7e658c8d/tenant.db | `students` | 1 | 0 | 0 |
| data/tenants/x7e658c8d/tenant.db | `studio_runs` | 0 | 0 | 0 |
| data/tenants/x7e658c8d/tenant.db | `users` | 1 | 1 | 0 |
| data/tenants/x7e658c8d/tenant.db | `ws_files` | 0 | 0 | 0 |

Disposition of the adapter/fixture tables still on `DEFAULT 1` (`ac_*`, `cf_*`, `crm_*`, `ghl_*`, `hs_*`, `ad*`, `call_review`, `outreach_loop`, `users`):
all are empty in the real databases except `users` in the tenant database (1 row, demo=0). Their inserts pass `demo` explicitly in the adapters
(grep `INSERT INTO <table>` in operator_ai/adapters); the default only matters for an insert that omits the column. Proposed: include them in the same
reviewed migration (default 0, rows untouched) after the owner approves; until then the production guard (`OPERATOR_ENV=production`) refuses seeders.
A demo flag alone proves neither fictional nor real: provenance of any future non-empty table must be reviewed before relabelling.
