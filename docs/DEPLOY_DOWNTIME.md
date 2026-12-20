# Deploy downtime on Render (retest 29b01706, 20 Nov 2026)

## What happened

At about 17:3x UK an environment-variable change on the `mbang-ai` Render service caused roughly one minute of HTTP 502.

## Why it happens

- On Render, **every environment-variable change is a new deploy**. It counts the same as a push to `master`.
- The service runs as **one instance with a persistent disk**. The disk holds `/data`: SQLite, the knowledge store and uploads.
- Render can only attach a disk to one running instance. So on each deploy it **stops the old instance before the new one boots**. It can't keep the old instance serving while the new one starts.
- The gap lasts from the old process stopping until the new one passes its health check. That's the image start, the boot checks and the library-health check, so typically 40–100 s (about 100 s was measured in the 30 Nov 2026 review; plan for up to 2 minutes). Render's proxy returns 502 during the gap.

**Zero-downtime deploys aren't possible with this layout.** That's true of the platform whatever the app does. Code can't remove the gap. It can only make the gap invisible or harmless to members.

## What the app now does during the gap

`web/src/lib/api.ts` handles 502, 503 and 504 responses from the app's own API, and any network failure while the app was reachable a moment earlier. When this happens:
- reads (GET) retry quietly with backoff for up to about 2 minutes;
- the member sees one banner: "The app is updating. This usually takes about a minute; we'll carry on automatically."
- writes (POST, PUT, DELETE) are **never** retried automatically, so nothing can be charged or sent twice. The member gets the same banner, and the button can be pressed again once it clears.

## How to change settings without members noticing

1. **Batch settings changes.** Make them together, once, instead of one at a time. Each save is a deploy.
2. **Change them in quiet hours.** UK 02:00–06:00 has the least member traffic. Owner usage tiles show the hourly pattern.
3. **Settings that don't need a restart** are better stored in the app's owner settings (database) than in Render environment variables. That covers feature switches, prices, budget caps and model names. Anything already editable on the owner Settings / Billing pages should be changed there, not in Render.
4. After any deploy, check `/health` shows the new `sha` and `boot` number, and take a quick look at the member home page.

## Options for true zero downtime (Junior decides: cost and work)

| Option | What changes | Downtime on deploy | Effort / cost |
|---|---|---|---|
| A. Keep as is + banner (now) | nothing | ~1 min, members see the banner, reads resume | none |
| B. Render maintenance page during planned changes | turn on Render's maintenance mode for the service (if your plan shows it under Settings) before batching changes | same gap, but a branded page instead of 502 | none, manual step |
| C. Move state off the disk | SQLite → managed Postgres; `/data` uploads and stills → object storage (S3/R2); knowledge store baked into the image or on object storage | none: 2+ instances with rolling deploys | large migration (data layer, tests, backups); about $20–50/month more |

The recommendation is A now, plus B for planned settings changes, with C as a scaling project. C is also part of the 700-member capacity plan (`docs/CAPACITY_700.md`).

## Live traffic release procedure

A push to an auto-deploy branch can restart the paying service. Keep review and
container builds on non-production branches. Before promoting a release, pipe
the current Render service JSON to `python scripts/rolling_preflight.py`.
This read-only check exits nonzero on a persistent disk, fewer than two
instances, an unverified readiness path, maintenance or auto-deploy. A passing
result permits a rehearsal only. The command cannot block a direct Git push.

1. Keep the current disk and service untouched. Establish a tested, restorable
   backup. Prepare a separate diskless deployment using a shared database and
   private object storage. Backfill files, verify checksums and tenant scopes,
   and reconcile changes made during backfill. Verify approval receipts,
   balances, pending renders, leases and webhook deduplication across replicas.
   Never scale a copy of the existing local filesystem as a second writer.
2. Use backward-compatible schema changes. Keep the previous build able to
   read new records throughout the rollback window. Verify the candidate and
   previous version against the same isolated DEMO data, with sends and
   charges blocked. Route only after both instances return 200 on `/ready`.
3. Rehearse a rolling restart during sign-in, an upload, an active chat, a
   render and a duplicate webhook. Verify reconnection, a single worker claim
   and a single receipt. Any 5xx, lost draft, stale balance, cross-workspace
   read or repeated action blocks promotion.
4. Promote the exact tested SHA after the live checklist is complete. Keep the
   old service available for rollback with writes fenced to one authoritative
   store. If checks fail, return traffic to the last verified build and drain
   the candidate. Never restore a stale disk over new customer transactions.

Render documents the persistent disk limitation in
[Deployment limitations](https://render.com/docs/disks#disk-limitations).
