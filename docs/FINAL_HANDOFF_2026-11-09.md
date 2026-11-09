# Final engineering handoff, 2026-11-09

Branch `windows-local-setup`, base `0bda87a0940f7b7702632eeabfabfdd3184b080a`. Local commits only: nothing pushed, merged, deployed, sent or spent.

**Labels:** ENGINEERING COMPLETE FOR REVIEW is not claimed, because internal gaps remain below. DEPLOYMENT READY, PILOT VERIFIED and PUBLIC RELEASE APPROVED are not met. No row is REAL VERIFIED. The full live vision is NOT COMPLETE.

## 1. Pin

Last code commit, and the one the full run tested: `8db95f010ee9960c338dc971b436e679aad216fc`, tree `c84a2767285a27668d2c662614380ef65e3ec967`. The final HEAD adds only evidence and docs on top. Its full SHA, tree hash and working-tree delta are in the bundle's `MANIFEST.json`.

Dirty and not mine, left alone: `data/knowledge_store/integrity.json`, `integrity.log`, deleted `data/knowledge_store/views/current`, untracked `C/`, `CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md`, and the input prompt `.txt` files, which are never committed.

## 2. Bundle

`C:\Users\ramse\mbangai\handoff_private\<12-char sha>`, outside the repository, with `MANIFEST.json`. Excludes secrets, private runtime records and teaching originals.

## 3. Crosswalk and evidence

| What | Where |
|---|---|
| P00-P61, variants, section 2A | `docs/RESIDUAL_CROSSWALK.md`, last section for this run |
| Comparison benchmark | `docs/COMPARISON_BENCHMARK.md` |
| Procedures | `docs/procedure_ledger/LINKS_SUMMARY.md`, `ledger_reviewed.json` |
| Provider scope, flow nodes | `docs/PROVIDER_SCOPE_AND_EXECUTORS.md` |
| Calls | `docs/CALL_MEDIA_ROUTE.md`, `docs/MASTER_PROMPT_CHECKPOINTS.md` |
| Communication modes | Telegram, Slack, email, SMS, WhatsApp, in-app chat and calls: CONTROLLED. Rows above |

## 4. Unfinished

| Item | Class |
|---|---|
| **Open shared-process item:** `tests/test_provenance.py::test_student_ask_about_hammer_them_has_no_ownership_claim` hangs in shard order and passes alone. Cause not yet found | Internal |
| Real media path for two-way voice and video | External: host, keys, SDK install permission |
| Agent seeing the member | External: paid vision, not approved |
| Linux suite, member desktop under a sandbox | Environment: no permitted Linux here. WSL and Docker absent, installs need permission |
| Every real provider journey | External: accounts and per-action approval |
| `wire_shape_verified` on native ad compilers | External: needs a permitted real account |
| HubSpot writes | Internal |
| Telegram and Slack moderation and member lists | Internal, scoped out. P59 not complete |
| `diagnostic.analyse` picks the stage furthest below benchmark; the review says the teaching picks the earliest | Internal, needs a primary-text check and an owner view |
| Same-niche conflict guard | Internal |
| `meta_ads.spec_from_manifest`, `webinar_system.series_create`, `challenge.analyse_cohort` have no production caller | Internal |
| Procedure ledger: 515 partial, 41 gap | Internal |
| Native social comment webhooks | Internal and credentials |
| Zoom, YouTube broadcast | UNSUPPORTED |
| Independent review | Independent verification |
| Rights, privacy, legal review of refusals | Rights or business decision |

## 5. Tests

Pin `8db95f010ee9960c338dc971b436e679aad216fc`, tree `c84a2767285a27668d2c662614380ef65e3ec967`. Windows only, 3 shards, about 67 minutes: **5,246 passed, 16 failed, 1 error, 31 skipped, 3 xfailed.** Logs and ids: `docs/baselines/final-completion-8db95f01`.

Command: `.venv/Scripts/python.exe scripts/pytest_shards.py "$PWD" docs/baselines/final-completion-8db95f01 3`, with `PYTHONUTF8=1 OPERATOR_KS_NO_FLAGS=1`, `OPERATOR_EMB_DIR` and `OPERATOR_KNOWLEDGE_STORE` set to the repo's data folders.

No deselections. No Linux run, because no permitted Linux sandbox exists here.

**15 failures and the 1 error** were already on the list classified in `docs/baselines/final-candidate/FAILURE_CLASSIFICATION.md`: POSIX file modes, POSIX tools or exec, Windows file locking, the symlink privilege, and missing Poppler. They need a Linux host or a missing tool to confirm, so they are not cleared.

**1 failure is new and unexplained: the provenance test above.**

- It failed in all three full runs of this completion work (`598037b7`, `796989c5`, `8db95f01`) and passed in the earlier run at `84b72843`. Between those runs both the code and the 73 test files sharing its process changed, including the new `tests/test_internal_gaps.py`, so neither is ruled out.
- At `598037b7` and `796989c5`, the 60-second wait ran out. At `8db95f01`, with the wait raised to 240 seconds, the run was still `running`.
- It passes alone: 11 of 11 in its file. So my earlier reading, that this was only a slow index load, was wrong. The commit message at the pin says "let a slow index load finish", and that isn't what the evidence shows. The 240-second wait stays, and it doesn't fix this.
- A replay in shard order, with a thread dump, was stopped on the owner's instruction before it finished, so there is no dump. I can't say whether this is test isolation or a product defect. A stuck run in a shared process could be a real defect. It shouldn't be treated as pollution until it's explained.

Also found: the local Windows `fcntl` stand-in could report a false lock when a closed descriptor number was reused. Reproduced, fixed in `tools/win_fcntl/fcntl.py`, regression test added. This affects Windows only: Linux uses the real `fcntl`.

## 6. Frontend

`cd web && npm run build` passes at the pin. One earlier build under a 50-second cap printed a stack trace whose message wasn't captured; the next uncapped build was clean.

Viewed in the browser pane: the voice and video call screen and the new panels. See `docs/MASTER_PROMPT_CHECKPOINTS.md`. Accessibility was read from the page's accessibility tree only; no audit tool ran. No real microphone, camera or speaker was used.

## 7. Raw corpus, LFS, links

Not re-verified in this run. No corpus file was changed by me. The `views/current` junction shows as deleted in git status, as it did at the start of this run, and was left alone.

## 8. Migration dry run

`docs/MIGRATION_DRY_RUN_INVENTORY.md`: local database only, read-only, names and counts. The production database hasn't been seen. Nothing was deleted.

## 9. Security, rights and brand

`docs/OPS_DECISIONS_AND_DRILLS.md`. Open for the owner: `mastering_vsls` tag (recommend removing unless the record can be produced); `member_browser` sign-in state (recommend excluding from backups). Brand recorded as "MBang AI". No voice or likeness was cloned.

## 10. Backup, capacity, rollback

Restore rehearsal rebuilds the view and reports RTO and RPO, on fixture stores only. RTO and RPO for production are proposals. `scripts/load_mix.py` models 700 members; paid parts weren't run. No offsite backup exists. Rollback is unrehearsed on a real host.

## 11. Budget

40 US dollars total with the 15 dollar smoke allowance included: unchanged. No ledger was created or reset, no paid call was made in this run, and the isolated screen check had no model keys. State: HELD.

## 12. Approval packet and live plan

`docs/APPROVAL_PACKET.md`. All eleven scenarios are controlled-only. None was executed against real accounts. Scenario 10 now includes a real process kill and restart, on Windows, against stand-in providers.

## 13. Real-account journeys

Verified: none. Awaiting access or approval: all.

