# Incident runbook (F-113, first part)

For whoever is on duty when mbangai.com misbehaves. Release prep (pins, migrations, gates) is in `docs/RELEASE_RUNBOOK.md`, and
backups and restore are in `docs/BACKUP_RESTORE_DR.md` and `docs/OPS_DECISIONS_AND_DRILLS.md`. This page covers what to do in the first
30 minutes.

**Not built yet, so don't look for it:** a single safe-mode switch that pauses all outgoing work, a feature-flags panel, a staging
service, an on-call rota and error monitoring (OS-15). Until they exist, use the levers in section 3.

## 1. Severity

| Level | Means | Examples | First move |
|---|---|---|---|
| SEV1 | Members can't use it, or harm is happening | site down or 5xx for everyone; data shown to the wrong workspace; money or ads moving without approval | roll back (section 2), freeze ads (section 3), tell members |
| SEV2 | One core path broken for many | sign-in, chat, builds, credits or checkout failing | roll back if the last deploy caused it, otherwise fix forward |
| SEV3 | Wrong but workable | one screen errors, bad copy, slow answers | ticket and fix in the next batch |

## 2. Is it the last deploy? Roll back

1. `curl -s https://mbangai.com/health` shows the live commit (`sha`). Compare it with `master` and with `AGENT_LOG.md`.
2. **Fastest:** Render dashboard → the web service → Deploys → the previous good deploy → **Rollback**. This is owner-only (Render
   account). It takes about 3–4 minutes, with 40–100 seconds of 502s while the single instance restarts (F-112; about 100 s measured on 30 Nov 2026, see `docs/DEPLOY_DOWNTIME.md`).
3. **From git, no Render access needed:** every fix batch gets a tag `pre-fix-YYYYMMDD<letter>` pointing at the commit live before it
   (`git tag -l 'pre-fix-*'`). Run `git revert --no-edit <bad>..master` and push to `master`. Never force-push; `master` auto-deploys.
4. Poll `/health` until it shows the new sha. Then smoke-test it: every public page loads with no 5xx, member-only APIs refuse
   anonymous callers (401/403), and a test member can sign in and get a chat answer. The fix lane runs this as `smoke.py` and
   `doorcheck.py`, which live outside the repo.
5. Write what happened in `AGENT_LOG.md`.

## 3. Levers you have today

| Problem | Lever |
|---|---|
| Ads spending or about to spend | Owner ad kill switch: `POST /api/owner/ad-safety {"frozen_all": true}` (owner session). Every ad write stops, and it is checked again at execution. |
| A library source shouldn't be quoted | Owner licence switch: `POST /api/owner/library/licences` turns that source off in member answers (F-020). |
| AI costs running away | `cost_confirm.THRESHOLD`: builds over it ask the member first. Credits are held and only spent when a file is delivered. |
| Outgoing email or messages | Member sends go through the approval queue; nothing leaves without an approval. Pause by not approving, and fix the cause. |
| A member asks to delete their account | Settings → Privacy & data; the owner queue is at `GET /api/office/deletion-requests`. There is a 7-day cancel window and erasure at 30 days (F-100). |

## 4. Secrets and keys

Keys live in Render environment settings (owner-only). If a key leaks: rotate it at the provider, update the Render env value,
redeploy, and confirm `/health`. Never paste a key into chat, a ticket or a log.

## 5. After the incident

Within a day: add a line to `AGENT_LOG.md` (what, when in UK time, impact, cause, fix, the test that now covers it). Add a regression test
before closing.
