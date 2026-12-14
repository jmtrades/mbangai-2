# Deploy downtime, and what moving state off the disk would take (14 Dec 2026)

Master prompt 14 Dec, bug 11. Nothing in this note has been migrated. It records why each deploy takes the site down, what was
shortened this round, and the work a move to Postgres would be.

## Why every deploy is an outage

The Render service has a persistent disk mounted at `/data`. A disk can be attached to one instance at a time, so Render cannot
start the new instance beside the old one. A deploy is: stop the old instance, detach the disk, attach it to the new instance, start
it. Between the stop and the moment the new instance opens its port there is nothing to answer, and visitors get a 502. No health
check setting changes that while the disk is attached. The Health Check Path only decides when Render calls the new instance live.

So there are two separate things:

1. **The gap cannot be removed while state lives on the disk.** Removing it needs the app to run without a disk (below).
2. **The gap can be made shorter**, by doing less between "container starts" and "port opens". That is what changed this round.

## What happens between container start and the open port

Measured on a development machine (a fast laptop; the Render instance is slower, so read these as proportions, not live timings).
Live timings were not available to this session: they are in the Render deploy log.

| Step | Where | Before | Now |
|---|---|---|---|
| Hand root-made files on the disk back to the app user | `deploy/entrypoint.sh` (`find /data`) | walks the disk | unchanged |
| Bring the image's newer knowledge store onto the disk | `scripts/ks_promote_seed.py` | about 10.5 s to conclude "up to date" | under 1 s when nothing changed (`--fast`) |
| Replace LFS pointer files | `scripts/ks_lfs_fetch.py` | about 1 s | unchanged |
| Hydration gate before the server | `scripts/ks_hydration_check.py` | about 4 s, plus a sha256 of 1,015 MB (8 payloads) every start: about 2 s here, more on a network disk | the 1 GB is hashed only when a payload is new or changed (`--trust-stamp`) |
| Import the app (328 modules) | `uvicorn operator_ai.app:app` | 8.1 s (compiled from source every boot) | 4.5 s (bytecode compiled into the image) |
| Startup handlers | `operator_ai/app.py` | about 1.5 s in production (the 2.4 s demo seed never runs there) | unchanged |
| Search index | background thread | does not hold the port (`OPERATOR_INDEX_BACKGROUND=1`) | unchanged |

What changed, in code:

- `deploy/Dockerfile`: `python -m compileall -q operator_ai scripts` after the code is copied. The image sets
  `PYTHONDONTWRITEBYTECODE=1`, so until now every boot compiled all of the app's modules again before the port opened.
- `scripts/ks_promote_seed.py --fast` (used by the entrypoint): a finished run leaves a stamp beside the store,
  `<store>.promote_stamp.json`, with the sha256 of both ledgers and the current view. While both ledgers still have exactly those
  bytes and the same complete view is current, the answer is the same and the full pass is skipped. Any difference, or no stamp,
  runs the full pass as before.
- `scripts/ks_hydration_check.py --trust-stamp` (the entrypoint exports `OPERATOR_KS_TRUST_STAMP=1`): a payload whose sha256
  matched is recorded in `<store>.lfs_verified.json` (oid, size, mtime) and not hashed again while those are unchanged. A changed
  payload is hashed and a wrong one still stops the start. `OPERATOR_KS_TRUST_STAMP=0` hashes every time. The daily store verify
  (`operator_ai/upkeep.py`) still reads every byte.
- Tests: `tests/test_boot_speed_1214.py`.

The first deploy after this change still does the full passes once (there is no stamp yet); the saving starts with the deploy after.

What these do not touch: the time Render takes to stop the old container, move the disk and pull and start the new image. That is
most of the two minutes and is outside the app.

## Two things that help without a migration

- **Health Check Path = `/ready`** in the Render dashboard (it is `/health` today; `render.yaml` already says `/ready`, but an
  existing service only takes it from the dashboard). With `/health`, Render calls the instance live while the search index is still
  loading. With `/ready` it waits until the app can answer. It does not remove the gap.
- **Deploy when it is quiet.** Deploys are manual, so batch changes and deploy outside UK and US daytime.

## What lives on `/data` today

| What | Form | Notes |
|---|---|---|
| Accounts, sessions, queue, everything the owner workspace creates | `operator.db` (SQLite) | |
| The pitch demo | `demo.db` (SQLite) | not used on the public host |
| Each member workspace | one SQLite file per workspace, plus the workspace registry | isolation between members is "a different file" |
| Platform ledgers | `global_usage.db`, `capmap.db`, AI spend ledger, usage JSON files | |
| Knowledge store | 32,482 ledger entries, 27,590 content-addressed blobs (about 1 GB in 8 LFS payloads), views, `index.sqlite` | read-mostly; the same store is already baked into the image at `/opt/knowledge_store` |
| Files members make or upload | `deliverable_files/`, `creatives/`, `kb/`, `prospects/` | decks, PDFs, images, uploads |
| Runtime | `run/` (leader lock, heartbeats), `logs/`, `egress_mode`, backups | the leader lock is an OS file lock |

## What a move to Postgres would take

The size of it, from the code as it stands:

- 2,359 calls to the database helper (`db.q`, `db.x`, `db.xn`, ...) in 181 modules. They all go through `operator_ai/db.py`, which
  is the one good thing: there is a single place to change how a query is run.
- 27 places in 21 files open SQLite directly and bypass that helper.
- 310 `CREATE TABLE` statements, written inline in the modules that own them (there is no migration tool).
- SQL that is SQLite-only and has to be rewritten or translated: `?` placeholders everywhere, 126 `INSERT OR IGNORE / OR REPLACE`,
  272 uses of `strftime(` / `datetime('now'`, 52 `PRAGMA`, 18 uses of `rowid` / `lastrowid`, 5 `json_extract`.
- The test suite (run one file per process, about 100 minutes) creates temporary SQLite files everywhere. It has to keep passing.

The work, in the order it would be done:

1. **Decide the tenancy mapping.** Today a workspace is a file, and `tenancy.use(workspace)` binds every query to it. The closest
   mapping is one Postgres schema per workspace (`SET search_path`), which keeps that binding and the isolation guarantee without
   adding a `tenant_id` to 310 tables and every query. One shared database with a `tenant_id` column is the other option and is a
   rewrite of most queries; it is not recommended.
2. **A second backend behind `db.py`.** Connection pool, the schema binding, transactions, and a translation layer for the SQLite
   forms above. Keep SQLite as a backend so local runs and the offline suite are unchanged. Move the 27 direct connections onto the
   helper first.
3. **Schema.** Turn the 310 inline table definitions into something that can create a Postgres schema for a new workspace and
   upgrade an existing one. SQLite's loose column types have to be made exact (text that holds numbers, integers that hold booleans,
   JSON kept as text).
4. **Locks and the leader.** The per-file locks in `db.py` go away (Postgres does it). The background-worker leader is an OS file
   lock on the disk today (`operator_ai/leader.py`); it becomes a Postgres advisory lock. This is what finally lets two instances run
   at once.
5. **Files.** Deliverables, creatives, uploads and backups move to object storage (S3-compatible), with the download routes reading
   from there. The knowledge store is read from the image copy instead of the disk; anything a member adds to their own library goes
   to object storage plus Postgres rows. Until this step is done the disk has to stay, and so does the outage, so this step is not
   optional.
6. **Run the whole suite against Postgres** in CI as well as SQLite, and fix what differs (ordering without `ORDER BY`, case
   sensitivity of `LIKE`, integer division, upserts, timestamps).
7. **Move the data.** Per workspace: copy, compare row counts and a checksum per table, then switch that workspace. Do it in a
   maintenance window with the disk kept read-only as the way back. Rehearse on a copy of the live disk first.
8. **Remove the disk** from the service only after a full period on Postgres with backups proven by a restore. From then on
   deploys overlap and there is no gap.

Honest estimate: this is several weeks of focused work (steps 2, 3 and 6 are most of it), not something to slip into a bug-fix
round, and the risk is in step 6 (behaviour that differs quietly between the two databases) and step 7 (the live data). It also adds
running costs: a managed Postgres instance and an object-storage bucket.

A smaller first step, if the outage has to go sooner: steps 4 and 5 for the files only, then keep the SQLite files on the disk of a
separate small "state" service that the web service talks to. It removes the gap for the web service but adds a network hop to every
query and a second thing to run. It is not recommended over doing the move properly.
