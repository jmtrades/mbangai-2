# Data layer (domains-v1)

Plain description of where Operator AI keeps data, how it is versioned, checked, backed up and restored — and what is **not** done yet.

## Stores (catalog: `python -m operator_ai.data_layer catalog`)
| Store | Where | Kind |
|---|---|---|
| owner_db | `DATA_DIR/operator.db` | SQLite (WAL) – users, leads, approvals, threads |
| tenant_dbs | `DATA_DIR/tenants/*/…db` | SQLite per buyer tenant |
| domains | `DATA_DIR/domains/registry.db` | SQLite – domain registry + events (sandbox rows flagged `sandbox=1`) |
| funnels | `DATA_DIR/sites/<slug>/` | JSON + submissions jsonl |
| deliverable_files, uploads, agent_memory, workspace_misc | under `DATA_DIR` | files |
| kb_sources | `data/kb/` (incl. kajabi) | files |
| course_transcripts | `/workspace/course/transcripts` | **read-only corpus** (owner-only) |
| sops | `/workspace/sops` | **read-only corpus** |
| kb_index | in-memory/derived | rebuilt from the sources; never backed up |

## Schema versions and migrations
Each DB has a `_schema_version` table. `data_layer.MIGRATIONS` lists the steps (domains v1; app v1 baseline, v2 `leads_source` index). `python -m operator_ai.data_layer migrate` applies only missing steps; it is idempotent. The db locking/connection layer (`db.py`) was not changed.

## Integrity checks
`python -m operator_ai.data_layer check [--deep] [--no-kb]` → `PRAGMA quick_check` (`integrity_check` with `--deep`), row counts, schema versions, and KB coverage compared to `DATA_DIR/catalog/corpus_manifest.json`.
Coverage today (honest): **98 of 100 transcript media ids are indexed** (missing: `aw3z5n2vo4`, `zpym3px9df`); most transcripts are indexed via their kajabi copies, not the direct path. 29 SOP docs are indexed. Gaps are reported as warnings, not failures.

## Backups
`scripts/backup.sh` (cron, 2-hourly, plus the hourly job) now archives every DB including `domains/*.db`, the file stores (sites, uploads, agent_memory, kb, catalog…), and read-only **copies** of the transcripts and SOPs under `_corpus/`. Each archive has a `MANIFEST.json` with a sha256 for every DB and the corpus file counts. Secrets are not included. Size is about 28 MB compressed per archive (the KB text is the bulk of it).

## Retention
`scripts/backup_retention.py` (grandfather-father-son): keep the newest 20, plus the newest per day for 14 days, per ISO week for 8 weeks, and per month for 12 months. It only touches `data_*.tgz`. Use `--dry-run` to preview.

## Restore drill
`scripts/restore_drill.py [archive]` unpacks into a fresh scratch dir (never the live dir) and checks integrity and checksums for each DB and the corpus counts. It then boots the app in a separate process on the restored data and checks `/api/health`, every funnel, every registered domain and `data_layer.check`. It writes `restore_drill_<ts>.json` next to the archive and deletes the scratch dir. It also copies the cached index in and reports whether the first start was warm. The last run against the staging copy (1 Nov, 15:17 UK) passed 18/18 checks in about 6 s with a warm index (92,359 chunks).

## KB retrieval (who sees what)
`autofunnel.ground()` only cites course transcripts, the kajabi course copies and SOPs. The **owner** view shows title, path and line numbers (citations). The **member/buyer** view shows only the method label, and the text goes through `client_net`/`safe` scrubbing, so no MBang, Haynes, Fladlien, Devin or other names reach buyer tenants. The course KB stays owner-only.

## Not done yet (honest)
- **Backups sit on the same disk as the live data. There is no off-site or second-machine target yet.** If the disk is lost, the backups are lost with it. The next step is an encrypted off-site copy, and that needs Junior's choice of provider and approval.
- There is no point-in-time recovery between archives (up to 1–2 h of loss).
- The KB search index (~220 MB, derived) is not inside each archive. `backup.sh` keeps one copy of the newest index in `<backups>/index_cache/` (0600, older ones pruned) and records it in the manifest. `restore.sh` and the restore drill copy it back, so the first start after a restore loads it (~3 s) instead of rebuilding it (~103 s, measured on staging, 1 Nov). If the cache is missing or the corpus changed (signature mismatch), it rebuilds as before. The cache sits on the same disk as the backups.
- Two transcripts are still not indexed.

## Audit hardening (1 Nov 2026)
- **File modes.** Data is owner-only. `scripts/run.sh` sets `umask 077`, and `scripts/secure_perms.sh` sets every directory under data/ and backups/ to 0700 and every SQLite file to 0600. The script is idempotent, so re-run it after a manual restore.
- **Backups survive missed cron minutes.** `scripts/backup_catchup.sh MAX_AGE_MIN [--verify]` runs every 10 minutes from cron. It backs up only when the newest archive in the target dir is older than the limit, and a flock stops two runs overlapping.
  - Why: the box is sometimes paused (VM snapshot or fork), and cron never re-runs a minute it slept through. The 2-hourly 18:07 run was lost that way.
  - It replaces the fixed `7 */2` and `17 *` slots.
- **Sign-in limiter is shared.** Failed sign-ins are recorded in DATA_DIR/run/login_fails.db (0600), which all workers share.
- **Leader heartbeat.** The leader writes DATA_DIR/run/leader_hb.json every 15s. The command-centre "workers" alert uses this file together with the leader lock, so it no longer depends on which worker answered.
- **Vault key (documented only, NOT moved).** The vault encryption key lives next to the vault under data/. Anyone who can read a full copy of data/ can therefore decrypt the vault. Backups already skip `secrets/`, `*.key` and `*.pem`.
  - Recommended: move the key outside DATA_DIR (for example ~/.config/operator-ai/vault.key at 0400, or an env var injected by the process manager).
  - Then re-check that `scripts/backup.sh` never picks it up.
  - Deferred so that live decryption is not risked on launch eve.
