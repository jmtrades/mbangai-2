# MBang AI: Phase 2 deploy plan

Prepared 29 Nov 2026, revised 30 Nov 2026 after the independent Linux review of `cdf49f73`. **Nothing is deployed and nothing is
merged.** The review's verdict on `cdf49f73` was "do not deploy this commit"; this plan applies to the commit that fixes its
findings, and only after the gate below is fully met and a second Linux pass agrees.

## State

| Thing | Commit |
|---|---|
| Live on mbangai.com (`/health`) | `5b679e4d` |
| `origin/master` (Render could not build it: web stage missed `brand_rule.json`) | `15f58089` |
| Reviewed and rejected candidate | `cdf49f73` |
| Release candidate | the tip of `origin/windows-local-setup` that contains the review fixes; the exact sha is the one the gate ran on |

Branches: Render deploys **`master`**. GitHub's default branch is **`main`** (`03810613`), a separate line that is not deployed
and is left alone. `staging` exists for CI and for a staging service if one is created (`docs/DEPLOY_SAFETY.md` G7); no staging
service exists today. `master` is an ancestor of the candidate, so promoting is a fast-forward: no merge commit, no conflicts.

## What the review found, and what changed

| # | Finding | Now |
|---|---|---|
| 1 | Actions run 46320550513: no job started (billing limit). No Linux CI result. | Open. Needs the billing fix (Junior), then a push re-runs it. |
| 2 | `deploy/Dockerfile` never built; no container `/healthz`. | Open. `.github/workflows/container.yml` builds the image, starts it and checks `/healthz`; it runs when the commit is pushed to `container-check`. Not run yet (billing). No Docker or WSL on the Windows build machine. |
| 3 | `scripts/ks_hydration_check.py` exits 1 on a clone whose 8 LFS payloads are pointers; the old "real store" test used a fake store. | The check is right to refuse a pointer-only store. On the hydrated checkout it exits 0 (`entries=31739 view_files=12646 blobs=26866 lfs=8/8`). The fake-store test is renamed; `test_committed_store_is_hydrated` runs on the real store and, with `OPERATOR_KS_REQUIRE_REAL=1` (the container workflow), cannot skip. See "Knowledge store on Render" below. |
| 4 | `deploy/smoke_local.sh` signed in through `/api/auth/demo`, which does not exist. | The smoke makes a non-demo owner with a random password in its temp data dir and signs in through `/api/auth/login`. It also checks that `/api/auth/demo` hands out no session. The demo route was not reopened. |
| 5 | `test_browse_tool_refuses_before_any_job_and_never_fakes` reached dns.google / cloudflare-dns.com on a fake-IP resolver box. | The test fixes the name's address, fails on any DNS-over-HTTPS call, and never starts a real browser job. |
| 6 | Plan not in the repo; no `staging`; G7 wording; 502 window; rollback tag; default branch. | This file; `staging` branch; `docs/DEPLOY_SAFETY.md` G7 states the real position; 502 window documented as 40–100 s; the existing tag is reused (below); `main` documented above. |

## Gate before "deploy" (all on the same commit)

1. Windows full suite: green at `cdf49f73` (8,353 passed, 0 failed, 69 skipped, 20 expected-fail, 654 files). To be re-run on the fix commit.
2. **Linux CI green**: all 8 pytest shards, web, lint, gitleaks. A run whose jobs did not start is not a pass.
3. **Container check green** (`container.yml`): hydration check exit 0 on the real store, image built, `/healthz` 200 naming the commit from inside a running container.
4. A second independent Linux pass on that commit.
5. An explicit "deploy" from the owner.

## Knowledge store on Render

The image's start command runs `scripts/ks_hydration_check.py` before uvicorn and refuses to start on a store that is not hydrated.
- The live service runs the same start gate today (`5b679e4d`) against the store on its persistent disk (`/data/knowledge_store`),
  and the committed store is byte-identical between `5b679e4d` and the candidate (`git diff --stat` over `data/knowledge_store`
  and `.gitattributes` is empty). An existing store on the disk is never replaced by the entrypoint.
- A **new** disk (a staging service, a rebuilt service) starts from the copy in the image. If Render's clone left LFS pointers,
  `scripts/ks_lfs_fetch.py` downloads the 8 payloads on first boot and needs `OPERATOR_KS_LFS_TOKEN` (a read-only token for the
  repository) in that service's environment. Without it the start is refused. Whether the production service has that variable
  set has not been checked from here; it only matters if the disk is ever empty.
- A local clone: `git lfs pull --include="data/knowledge_store/blobs/2c/*,..."` for the 8 required paths (the first 8 lines of
  `.gitattributes`), then `python scripts/ks_hydration_check.py`.

## HSTS

`includeSubDomains` is OFF in this release (commit `135e1bdc`). The header is `max-age=31536000`, the same as live today.
`OPERATOR_HSTS_INCLUDE_SUBDOMAINS=1` would turn it on later; it is not set.

## Env vars

Nothing needs adding on Render. The three names new since the live build all have defaults and are optional:
`OPERATOR_INDEX_MIGRATE`, `OPERATOR_LOGIN_LOCK_ALERT_IPS`, `OPERATOR_PROBE_MAX_AGE_S`.

## Steps after an explicit "deploy"

1. `git fetch origin`; stop if `origin/master` is not `15f58089` or `origin/windows-local-setup` is not the gated commit
   (another session pushed).
2. Re-read `https://mbangai.com/health`. The rollback tag for the commit live today already exists:
   **`rollback/5b679e4d-20261127-0000`. Reuse it; never move, delete or re-create it.** Only if `/health` shows a different commit,
   make a new tag `rollback/<live sha8>-<YYYYMMDD-HHMM>` for that commit and push it.
3. `git push origin <gated sha>:master` (fast-forward only, never forced).
4. Watch `https://mbangai.com/health` until `sha` equals the gated commit. Expect 40–100 s of 502 while the single instance
   restarts (about 100 s was seen in the review; the web app retries reads for about 2 minutes). If Render's build fails, the old
   build keeps serving and nothing else is needed.
5. Live checks: `/healthz`, home page, signup, login, member dashboard, a coach chat answer with sources, one agentic job start
   (plan only, no outbound sends, no spend).

## Rollback (any live check fails)

- Fastest: Render dashboard, Rollback to the previous deploy (`5b679e4d`). That is a dashboard action for the account owner.
- From git, without force-push: a new commit on `master` whose tree is exactly the tag's tree
  (`git read-tree -u --reset rollback/5b679e4d-20261127-0000`, commit, push). Render builds it like the build that is live now.
- Then confirm `/health` and `/healthz`, and report.
