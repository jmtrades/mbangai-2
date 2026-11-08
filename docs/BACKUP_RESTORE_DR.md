# Backup, restore and disaster recovery as the code defines it (A5/A15)

Status: read from `scripts/state_backup.py` (format `operator-ai-backup/2`), `scripts/backup.sh`, `scripts/restore.sh`,
`scripts/backup_retention.py`, `scripts/backup_catchup.sh`, `scripts/restore_drill.py`, `deploy/offsite_backup.sh`,
`deploy/systemd/operator-ai-backup.*`, `deploy/docker-compose.yml` (`backup` service), `scripts/watchdog.sh`,
`operator_ai/metrics.py`, `operator_ai/connections.py`, `operator_ai/ai_ledger.py`, `operator_ai/spend_guard.py`,
`docs/RELEASE_RUNBOOK.md` sections 5-6, `docs/DATA_LAYER.md`. Candidate `ce9851ce`. One isolated rehearsal was run in a temp
directory (section 7); nothing under the repository's `data/` or `backups/` was read or written.

## 1. What a backup contains (`state_backup.collect()` + `backup()`)

Trigger paths: `scripts/backup.sh` -> `state_backup.py backup --data $OPERATOR_DATA_DIR --out $OPERATOR_BACKUP_DIR` ->
`scripts/backup_retention.py`. Callers: systemd `operator-ai-backup.timer` (every 6 h, `00/6:15`) via `deploy/offsite_backup.sh`;
compose `backup` service (loop, 21600 s); box `scripts/watchdog.sh` (every 21600 s, port-8850 watchdog only);
`scripts/backup_catchup.sh` (cron every 10 min, runs only when the newest archive is older than `MAX_AGE_MIN`, default 120).

| Included | Rule in code | Notes |
|---|---|---|
| Every SQLite database at the top of the data dir: `*.db` | `data.glob("*.db")` | `operator.db`, `demo.db`, `global_usage.db`, `capmap.db`, any other `*.db` |
| Every `*.db` inside the file sets below (so `tenants/**/*.db` including `tenants/registry.db`, `domains/*.db`) | walk of `FILE_SETS` | SQLite **online backup API** (`sqlite3.Connection.backup`), consistent while the app runs; `-wal/-shm/-journal` skipped |
| Per database: `PRAGMA user_version`, `_schema_version` rows (data_layer stores), table -> columns, sqlite_master fingerprint | `schema_info()` -> `MANIFEST.schemas` | shown by `restore.sh --check` |
| Directories (whole trees, symlinks never followed): `sites`, `deliverable_files`, `agent_uploads`, `uploads`, `video_ads`, `invites`, `playbooks`, `schedules`, `agent_memory`, `kb`, `catalog`, `tenants`, `domains`, `ai_ledger`, `webinars`, `webinarrun`, `settings` | `FILE_SETS` | `agent_memory` carries `notifications/`, `member_browser/` (browser profiles + artifacts) and other `agent_memory.scope_dir(...)` stores **only if they live under `agent_memory`**; `scope_dir` location was not verified per store in this pass |
| Files: `creatives/live_jobs.json`, `creatives/queue.json` | `FILE_SETS` | only these two creatives files |
| Vault ciphertext: `secrets/vault.bin` and every `tenants/<id>/secrets/vault.bin` | `_is_secret`: `vault.bin` travels | encrypted at rest (SHA-256 CTR keystream + HMAC, `connections.py`) |
| Vault keys `vault.key` **only** when `OPERATOR_BACKUP_INCLUDE_VAULT_KEYS=1` | `_is_secret` | default off; `MANIFEST.vault.keys_included` records it |
| Knowledge store **reference** (not content): format, entry count, head seq + hash, last commit, ledger sha256, view commit, LFS payload list, committed pin (git HEAD, ledger blob match), mirror/pack-log reconciliation | `ks_pointer()`, `mirror_reconcile()` | refuses to run without a store unless `OPERATOR_BACKUP_ALLOW_NO_KS=1` |
| Knowledge store **content** only with `--ks full` / `OPERATOR_BACKUP_KS=full`: `STATE.json`, `mirror_log.jsonl`, `ledger/ledger.jsonl`, `blobs/*/*` | `ks_full_into()` | views and `index.sqlite` are derived and not copied; the 8 LFS payloads are blobs, so they travel in full mode (~1.9 GB per the docstring) |
| Config snapshot: every `OPERATOR_*` variable **name**, values only for `CONFIG_VALUE_ALLOW` (ENV, ROLE, DEMO_MODE, DISABLE_LLM, LLM_MODEL, BRAND, THREADS, LEADER, AGENT_SCHEDULES, READY_MIN_*) and never anything with KEY/TOKEN/SECRET/PASSWORD/PASS/CREDENTIAL/WEBHOOK in the name | `config_snapshot()` | restore does not apply it; compare by hand |
| `code.git_head` | `_git_head()` | the SHA the backup was taken under |
| Derived search index `index_*.pkl`: newest copy kept ONCE beside the archives in `<backups>/index_cache/`, not inside | `_cache_index()` | restore copies it back if the target has none |
| `MANIFEST.json` with sha256 + size + kind of every file and a checksum of the file list | `backup()` | archive `data_<ts>.tgz`, mode 0600, written via `.part` + `os.replace` |

## 2. What is NOT backed up (precise)

Read against the data-dir locations the code uses (`grep` of `DATA_DIR / "..."` across `operator_ai/`):

| Not included | Why / consequence |
|---|---|
| Knowledge store blobs, ledger and LFS payloads in the **default** (`reference`) mode | restored from git + `git lfs pull` at the pinned commit; `restore` refuses when the live store does not contain the archive's head seq/hash (`--allow-ks-mismatch` to override). Full DR needs `--ks full` (section 5) |
| `secrets/vault.key`, `tenants/<id>/secrets/vault.key` (default), every other file in a `secrets/` dir, `*.key` anywhere (e.g. `video_ads_link.key`, `run/viewer_token.key`), `*.pem`, `secrets.env` | by design; the vault ciphertext is unreadable without the key. **Escrow is a documented intention, not a mechanism** (section 4) |
| `ai_ledger/` **is** included (ledger.jsonl, ledger_id.json, ledger_head.json, pricing file, `owners/*.lock`, `.lock`) | but the lock files are stale after restore; `ai_ledger.recover()` turns orphaned reservations into UNKNOWN, never free |
| `logs/` (`errors.jsonl`, `server*.log`, `watchdog.log`, `backup.log`, `jobworker.log`) | not in `FILE_SETS`; operational history is lost on a restore to a new host |
| `run/` (`leader.lock`, `metrics-<pid>.json`, `viewer_token.key`, probes) | process-local; `viewer_token.key` is regenerated, so open viewer tokens die |
| `voice_audio/` (raw caller/reply WAVs, `_engine/` scripts) | by design short-lived (caller audio deleted on recognition; 24 h retention) |
| `public_prod/` (`upstreams`, `url`, `proxy.pid`, `logs/`) | box proxy state; `scripts/workers.sh set N` recreates `upstreams` |
| `creatives/` other than `live_jobs.json` and `queue.json`; `creative_cuts.json` | rendered creative files are lost |
| `drive_inbox/`, `outbox/`, `prospects/`, `cold_pitches/`, `chain_previews/`, `goal_artifacts/`, `local_seo/`, `ad_research/`, `ai_eval/`, `knowledge_dataset/` | not in `FILE_SETS`. `goal_artifacts/` (goal-run outputs) and `outbox/` are member-visible state: a restore silently drops them |
| `ad_safety_audit.jsonl` (spend_guard's append-only audit of every ad-spend request/approval/refusal/execution) and `ad_safety.json` (kill-switch state) | **an audit ledger that is not backed up**; the `ad_spend_audit` table inside the DB is. After a restore the file-level audit trail and the kill-switch state are gone |
| `xai_image_usage.json`, `xai_video_usage.json`, `voice_usage.json`, `credits_config.json`, `egress_mode` | daily media caps (50 images/day, USD 1 video/day) and credit config reset to empty after a restore: **a restore mid-day re-opens the day's cap** |
| `backups/` inside the data dir, `index_*.pkl` (except the one cached copy), `emb` caches (`OPERATOR_EMB_DIR`), `.venv`, `web/dist` | derived or code; rebuilt |
| Caddy logs, journald, cron tables, `deploy/.env` itself | host configuration; outside the data dir |
| `member_browser/profiles` **if** `agent_memory.scope_dir("member_browser")` resolves outside `agent_memory/` | `missing: needs a one-line check of scope_dir's base for the member_browser store before relying on profile backups` |

Ledgers asked about explicitly: effect ledger (`ex_actions`), approvals (`queue`, `spend_requests`, browser approvals), goals
(`goal_runs`, `goal_steps`), flows/schedules (`schedules/` dir + tables), consents (`call_consents`, `voice_consents`), uploads
(`uploads/`, `agent_uploads/`) are **inside the SQLite databases or the listed directories and are backed up**. The two file-based
ledgers that are **not**: `ad_safety_audit.jsonl` and the media/voice usage counters above.

## 3. Restore (`state_backup.restore()`, `scripts/restore.sh`)

* Verifies before touching anything: `MANIFEST.json` present and format 2, file-list checksum, every file's sha256 + size, no missing or
  extra files, `PRAGMA integrity_check` on every DB, knowledge-store head present in the live store (or `--allow-no-ks` /
  `--allow-ks-mismatch`), target has no databases the archive does not know (`--keep-extra`).
* Refuses (exit 2) while the app holds the target: leader lock held (`fcntl`), or on Windows any DB file open in another process.
* Two phases: stage `<name>.restoring_<ts>` beside each target and re-verify; swap with `os.replace`, keeping `<name>.pre_restore_<ts>`;
  roll back on any failure.
* After the swap: `hold_inflight()` marks `ex_actions` `running` -> `unknown`, `ex_email_seq` `sending` -> `unknown`, `meta_actions`
  `running` -> `unknown`, `spend_requests` `executing` -> `interrupted`, writes an `audit` row per DB and `RESTORED_FROM.json`.
  Nothing is replayed; each held row must be reconciled by provider read-back.
* `restore.sh ... --check`: verification + schema listing only.
* `scripts/restore_drill.py [archive]`: unpacks to scratch, integrity + sha check, boots the app against the scratch dir with LLM
  disabled, reads `/api/health`, funnels and domains, writes `restore_drill_<ts>.json` beside the archives (the command centre alerts
  when the newest drill is older than 8 days or failed).
* `state_backup.py rehearse <archive> --dest <empty dir>`: isolated restore + verification report `rehearsal.json`;
  `full_disaster_recovery` is true only for a `--ks full` archive whose store content, mirror reconciliation and every check passed.

## 4. Encryption, off-site, key escrow: status

| Property | Status | Evidence |
|---|---|---|
| Archive encryption at rest | **absent**. `data_<ts>.tgz` is plain gzip, mode 0600. Only `vault.bin` inside it is ciphertext | `backup()` uses `tarfile.open(part, "w:gz")`; no `gpg`/`age` call anywhere in `scripts/` or `deploy/` |
| Off-site copy | **optional and unencrypted in transit beyond what rclone/rsync provide**; only when `OPERATOR_OFFSITE_BACKUP` is set; rclone if the value has `:` and rclone exists, else `rsync -a` | `deploy/offsite_backup.sh`; template value empty |
| Off-site verification | **absent**: nothing lists or hashes the remote copy; `metrics._backup_age_h()` looks only at local dirs | `metrics.py` |
| Vault key escrow | **documented intention only** ("escrowed separately, Builder-owned"); no script, no location, no rotation. `connections._key()` creates `vault.key` on first use if missing, so a restore without the key silently starts a **new, empty** vault key and the restored `vault.bin` becomes unreadable | `connections.py:27-30`, `state_backup.py` docstring, `deploy/README.md` step 4 |
| Vault key rotation / re-encryption | **absent** | no code path |
| Ledger protection | `ai_ledger` hash chain + head pointer; tampering is detected (fail closed), not prevented | `ai_ledger.verify()` |
| Retention | GFS in `backup_retention.py`: newest 20 + 14 daily + 8 weekly + 12 monthly; never deletes the newest | code |
| Member deletion vs backups | **undecided** (privacy/legal; `docs/RELEASE_RUNBOOK.md` section 8) | |

## 5. Proposed RTO / RPO (for owner review; not decided)

Assumptions marked (A) are mine, from the scripts' timings and the archive sizes seen; nothing has been timed on a Linux host.

| Scenario | Proposed RPO | Proposed RTO | How it would be met | Gap today |
|---|---|---|---|---|
| App process crash / host reboot (data intact) | 0 (SQLite WAL on disk) | 10 min (A: `TimeoutStartSec=600` covers index + embeddings warm-up) | systemd `Restart=always`; `ks_hydration_check` on start | none beyond unproven Linux start |
| Bad release (code defect, data fine) | 0 | 30 min (A) | `docs/RELEASE_RUNBOOK.md` section 4 revert order; additive migrations | revert order never rehearsed |
| Data corruption / wrong data | **6 h** (timer interval; 2 h on the box via `backup_catchup.sh` MAX_AGE_MIN=120) | 1 h (A: stop, `restore.sh --check`, `restore.sh`, start, reconcile held rows) | local archive + `restore.sh` | ledgers in section 2 that are not backed up; held in-flight rows need manual read-back |
| Disk / host loss, store intact in git | 6 h for app state; **0 for the knowledge store** (git + LFS) | 4 h (A: new host build per `docs/DEPLOYMENT_LINUX.md` + restore) | off-site copy of the reference archive + `git lfs pull` | no off-site target, no encryption, no vault key escrow: **RTO is unbounded without the key** (connections must be re-entered) |
| Host loss **and** git/LFS unavailable | 24 h (A: daily `--ks full` archive as the runbook proposes) | 8 h (A: 1.9 GB store restore + `knowledge_store materialise` view rebuild) | `state_backup.py backup --ks full` to off-site daily | not scheduled by any unit/compose service; never run with a real store; mirror (`OPERATOR_KNOWLEDGE_MIRROR`) not reachable from any defined host |
| Vault key loss | n/a | **not recoverable**; re-enter every connection | escrow | escrow does not exist |

Proposed acceptance for the owner: RPO 6 h app state / 24 h store content / 0 for code and store via git; RTO 4 h for a rebuilt host
with escrowed keys; monthly rehearsal with `rehearsal.json` kept with the release ticket. Alternatives: 2-hourly timer (box behaviour)
if 6 h is too long; `OPERATOR_BACKUP_INCLUDE_VAULT_KEYS=1` **only** if the off-site target is encrypted (it is not today).

## 6. Rehearsal procedure (what can be run today, in order)

```bash
# 0. never against the live data dir; export an isolated OPERATOR_DATA_DIR / OPERATOR_BACKUP_DIR first
scripts/backup.sh                                                   # or: .venv/bin/python scripts/state_backup.py backup --data $D --out $B [--ks full]
.venv/bin/python scripts/state_backup.py verify  $B/data_<ts>.tgz   # unpack to temp, per-file hashes, DB integrity
scripts/restore.sh $B/data_<ts>.tgz --check                         # + schema versions + store head check
.venv/bin/python scripts/state_backup.py rehearse $B/data_<ts>.tgz --dest $(mktemp -d)/rh    # isolated restore, rehearsal.json
scripts/restore_drill.py $B/data_<ts>.tgz                           # boots the app on a scratch copy (LLM off), restore_drill_<ts>.json
# negative cases (must refuse, change nothing): flip one byte; drop a DB from the tar; remove MANIFEST.json; point OPERATOR_KNOWLEDGE_STORE
#   at a store behind the pin  -> tests/test_release_prep.py does exactly these on a temp dir
```
Linux-only parts of the full procedure: `restore` with the app stopped (`systemctl stop operator-ai`) on a real data dir; off-site path
(`deploy/offsite_backup.sh` with a real `OPERATOR_OFFSITE_BACKUP`); `--ks full` with the real store and the mirror reachable.

## 7. Rehearsal actually run (this session, Windows 11, isolated temp directory)

Why it was safe: `OPERATOR_DATA_DIR` pointed at a fresh scratchpad directory, the database was created empty with `db.init()`,
`OPERATOR_KNOWLEDGE_STORE` pointed at a **non-existent** path (so nothing under `data/knowledge_store` was read) with
`OPERATOR_BACKUP_ALLOW_NO_KS=1` recording the absence, `OPERATOR_SECRETS_FILE` pointed at a non-existent file, `OPERATOR_DISABLE_LLM=1`.
The only repository read outside the scripts was `git rev-parse HEAD` (recorded as `code.git_head` in the manifest). No server started.

Commands (Git Bash, repo root; `T` = `C:/Users/ramse/AppData/Local/Temp/claude/5edb371b5aa68e97/eb04bffb-4ba9-411e-b257-d55b772df381/scratchpad/dr_rehearsal`):

```bash
export PYTHONUTF8=1 OPERATOR_DATA_DIR="$T/data" OPERATOR_BACKUP_DIR="$T/backups" OPERATOR_KNOWLEDGE_STORE="$T/no_store" \
       OPERATOR_BACKUP_ALLOW_NO_KS=1 OPERATOR_DISABLE_LLM=1 OPERATOR_SECRETS_FILE="$T/none.env" OPERATOR_KS_NO_FLAGS=1
.venv/Scripts/python.exe -c "from operator_ai import db; db.init()"                      # -> operator.db, 40960 bytes
.venv/Scripts/python.exe scripts/state_backup.py backup --data "$T/data" --out "$T/backups"
.venv/Scripts/python.exe scripts/state_backup.py verify "$T/backups/data_20261108_065734_769.tgz"
.venv/Scripts/python.exe scripts/state_backup.py rehearse "$T/backups/data_20261108_065734_769.tgz" --dest "$T/rehearse"
```

Output (verbatim, paths shortened to `$T`):

```
1 database(s), 0 other file(s); knowledge store ABSENT
$T/backups/data_20261108_065734_769.tgz                      # 2382 bytes, rc=0
data_20261108_065734_769.tgz: 1 file(s), 0 problem(s)         # verify rc=0
  operator.db: user_version=0 data_layer={} tables=7
  1 file(s) verified (sha256 + size), databases integrity ok; archive recorded no knowledge store
2026-11-08T14:57:45+00:00 restored $T/backups/data_20261108_065734_769.tgz -> $T/rehearse/data (1 files)
  ok   archive verifies (per-file sha256, db integrity)
  FAIL knowledge store content included: reference-only archive: disaster recovery also needs the store content (--ks full)
  ok   application state restored into the isolated destination
  ok   integrity operator.db
rehearsal FAILED; full disaster recovery proven: False; report $T/rehearse/rehearsal.json      # rc=1
```

`rehearsal.json`: `knowledge_store_mode: reference`, `held_in_flight: {}`, `ok: false`, `full_disaster_recovery: false`.
`RESTORED_FROM.json`: `files: 1`, `previous_suffix: .pre_restore_20261108_065745`, `vault_keys_included: false`, `config_names: 7`.
`MANIFEST.json`: `knowledge_store.present: false` with reason `no knowledge store at backup time (OPERATOR_BACKUP_ALLOW_NO_KS=1)`;
`vault.files: []`; `config.names` = the 7 `OPERATOR_*` names exported above (no values).

Result, honestly: the backup -> verify -> isolated restore path **works** on this platform for the application state (3 of 4
checks pass), and the rehearsal **correctly fails** because a reference-only archive is not disaster recovery. The same `FAIL` line
will appear for every archive the 6-hourly timer produces until `--ks full` is scheduled. What this run did not prove: a real data
dir with tenants, vault files, the ai_ledger directory and the knowledge store pointer; the `--ks full` path; the app-stopped
check on Linux (`fcntl` leader lock); timings.

## 8. Engineering gaps found (backup/DR only)

1. No full-store backup is scheduled anywhere (`--ks full` exists only as a manual flag); `rehearse` therefore fails by design on every automated archive.
2. No encryption of archives and no off-site verification; `OPERATOR_OFFSITE_BACKUP` ships plaintext tgz.
3. Vault key escrow has no mechanism, and `connections._key()` auto-creates a new key on a restored host, turning the restored vault unreadable without any warning at start (`restore` prints a note, the app does not).
4. `ad_safety_audit.jsonl`, `ad_safety.json` (kill switch), `xai_*_usage.json`, `voice_usage.json`, `credits_config.json`, `goal_artifacts/`, `outbox/` are outside `FILE_SETS`.
5. `restore_drill.py` and `rehearse` write reports but nothing in the deploy units schedules either (the command centre alert expects a weekly drill).
