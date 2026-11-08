# API ops migrations

Storage added by the api_ops wiring stream. Both tables live in the bound database: the owner's `data/operator.db` (and the demo DB in
split mode) and every member workspace database under `data/tenants/<id>/`. They are created lazily (`CREATE ... IF NOT EXISTS`) by
`operator_ai/ops_store.py` on first use, so no deploy step is required; the statements below are for manual migration, audit and rollback.

## 2026-11-08 - ops_records / ops_events (ops_store.py)

One generic, tenant + member scoped record table for features whose module is pure functions but needs state:

| kind | written by | scope on read |
|---|---|---|
| `rev_share_agreement`, `rev_share_statement` | rev share routes | team (owner role) |
| `report_measurements`, `eod_config`, `eod_result` | reporting routes, ops worker | team (owner/coach) |
| `hiring_role`, `capacity_model` | hiring / team routes | team (owner) |
| `team_cadence` | team cadence routes | team (owner/coach) |
| `ecommerce_catalogue`, `ecommerce_proposal`, `ecommerce_key` (internal event-signing key, never returned) | ecommerce routes | team (owner) |
| `experiment` | experiment routes | team (owner) |
| `lifecycle_plan` | lifecycle routes | team (owner/coach) |
| `migration_plan` | migration routes | team (owner) |
| `retention_check` | ops worker | team |
| `practice_plan`, `thinking_session`, `positioning`, `creative_brief`, `cold_pitch`, `content_calendar`, `book_funnel`, `challenge_manifest` | member routes | the member only |

Create:

```sql
CREATE TABLE IF NOT EXISTS ops_records(
  id TEXT PRIMARY KEY,            -- '<kind prefix>_<12 hex>'
  tenant TEXT NOT NULL,           -- tenancy id, or 'owner' for the owner's own database; checked on every read
  member TEXT NOT NULL,           -- username that owns the record
  kind TEXT NOT NULL,
  ref TEXT,                       -- natural key (client name, store id, idempotency key, plan id ...)
  status TEXT,
  data TEXT NOT NULL,             -- JSON
  version INTEGER NOT NULL DEFAULT 1,
  created REAL,
  updated REAL);
CREATE INDEX IF NOT EXISTS ops_records_scope ON ops_records(tenant, kind, member);
CREATE INDEX IF NOT EXISTS ops_records_ref ON ops_records(tenant, kind, ref);

CREATE TABLE IF NOT EXISTS ops_events(   -- append-only history per record (created / updated / approved / queued ...)
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  record_id TEXT NOT NULL,
  tenant TEXT NOT NULL,
  member TEXT,
  event TEXT NOT NULL,
  detail TEXT,                     -- JSON, max 4000 chars
  at REAL);
CREATE INDEX IF NOT EXISTS ops_events_rec ON ops_events(record_id);
```

Rollback (drops only the api_ops state; module-owned tables are untouched; approval-queue items already created stay in `queue`):

```sql
DROP INDEX IF EXISTS ops_events_rec;
DROP TABLE IF EXISTS ops_events;
DROP INDEX IF EXISTS ops_records_ref;
DROP INDEX IF EXISTS ops_records_scope;
DROP TABLE IF EXISTS ops_records;
```

Run per database file (owner DB, demo DB, each `data/tenants/<id>/*.db`). After a rollback the routes recreate empty tables on next use.

## Tables used but NOT created here

These belong to their modules and are created by them (unchanged by this stream): `refund_cases`, `charges`, ... (refund_triage.py),
`ful_tasks` (fulfilment_state.py), `lc_sequences`, `lc_steps`, `lc_events`, `lc_prefs` (lifecycle.py), `lm_*` (lead_magnet.py),
`pf_market` (profile_funnel.py), `ref_contacts`, `ref_terms` (referrals.py), `content_assets` (content_engine.py), `retention_evidence`
(retention.py), `report_exports` (reporting.py), community permission tables (community_ops.py), `queue` / `audit` (db.py),
`ex_actions` (exec_hub.py). Local SEO manifests stay JSON files under `data/local_seo/<tenant>/` (local_seo.py).
