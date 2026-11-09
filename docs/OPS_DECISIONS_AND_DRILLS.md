# Operations proposals and open decisions

Nothing here is approved. Numbers are proposals until the owner sets them.

## RTO and RPO

`scripts/state_backup.py` rehearsal now rebuilds the knowledge view and reports `rto_seconds` and `rpo_seconds`. It has only run on small fixture stores on this Windows laptop, so those numbers aren't evidence for production.

Proposal to measure against, on the real host with the real store: RTO 4 hours, RPO 24 hours for the database and member files, 7 days for the knowledge store. These are starting targets, not measurements.

## Restore drill schedule (proposal)

Before the pilot, then monthly during it, then quarterly. Each drill restores to an isolated folder with outbound effects off, confirms views rebuild and no held write repeats, and records the measured times.

## Weekly full-store backup

Proposal: weekly full copy of the knowledge store to an owner-chosen offsite location. No location is chosen, so no offsite copy exists.

## Owner decisions

| Decision | Options | Recommendation |
|---|---|---|
| `mastering_vsls` signed tag | Keep or remove | Remove unless the original record can be produced: the body has no byline |
| `member_browser` sign-in state in backups | Include or exclude | Exclude: restoring means members sign in again, and backups hold no live sessions |
| Display brand | "MBang AI" | Recorded. Rights evidence for the name still comes from the owner |
| Teacher voice or likeness | Not authorized | Stays off. Needs a separate consent packet |
| Legal review of refused tactics | Model review only so far | Qualified review before public release |

## 700-member harness

`scripts/load_mix.py` states the full mix and what it demands. Its free mode only does read-only requests. It hasn't run against a real host, and AI, voice, video and browser load stay unmeasured until a funded run is approved.
