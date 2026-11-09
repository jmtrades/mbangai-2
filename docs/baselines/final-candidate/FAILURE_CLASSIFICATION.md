# Every failing id from the run at 84b72843, classified

Focused rerun of all 22 ids on Windows, 2026-11-09: 21 failed, 1 error, none flaky. Command: pytest with the ids from `failing_ids.txt`, `-q --tb=short -p no:warnings`, output read per id.

There is no Linux here: WSL is not installed and Docker is absent, and installing either needs your permission. So "POSIX-only" below is a reasoned hypothesis from the error text, **not proof**. Each needs a Linux run before it can be cleared.

## Fixed in the test, behaviour unchanged, assertion no weaker (6)

| Id | Cause | Fix |
|---|---|---|
| test_agentic_fixes::test_background_threads_keep_the_member_workspace | Compared a path to a literal `/tmp` string | Compare to the normalised path |
| test_deception::test_live_26_source_lines_cited_in_docs_exist | Looked only under `/workspace` | Also looks in the store's view copy; every line assertion kept |
| test_deploy_bundle::test_blank_env_placeholders_fall_back_to_defaults | Hard-coded `.venv/bin/python` | Uses the Windows venv path on Windows |
| test_deploy_bundle::test_preflight_never_prints_values | Same | Same |
| test_ent_multiprocess::test_background_loops_run_in_exactly_one_process_and_fail_over | A Windows venv `python.exe` is a launcher, so `Popen.pid` isn't the interpreter | Each process writes a label; one-runner and one-takeover assertions kept |
| test_provenance::test_kb_documents_carry_provenance_and_default_to_unconfirmed | Split a Windows path on `/` | Normalises the separator first |

None of the six was a product defect. The earlier guess that test_provenance was a product gap was wrong.

## Still failing: needs a POSIX host or a missing tool (15 failures and the 1 error)

| Id | Direct evidence | Class |
|---|---|---|
| test_audit_fixes2::test_backup_catchup_runs_only_when_stale | `flock` is not in Git Bash; the script reads that as "lock held" | POSIX tool |
| test_audit_fixes2::test_login_limiter_is_shared_across_processes | Asserts file mode 0600, Windows reports 0666 | POSIX modes |
| test_backup_restore::test_backup_restore_round_trip | Asserts 0600, gets 0666 | POSIX modes |
| test_demo_split::test_vault_stores_keys_encrypted_and_never_returns_them | Asserts dir mode 0700, gets 0777 | POSIX modes |
| test_live_proof::test_tenant_create_writes_password_file_never_prints_it | Asserts 0600, gets 0666 | POSIX modes |
| test_db_conn_cache::test_reuse_and_replaced_file | WinError 5 replacing a file with an open connection | Windows file locking |
| test_db_conn_cache::test_settings_init_once_and_after_replace | WinError 32, same | Windows file locking |
| test_grokparity::test_publish_preview_and_serve | WinError 1314: making a symlink needs a privilege | Windows symlink privilege |
| test_grokparity2::test_publish_validation | WinError 1314, same | Windows symlink privilege |
| test_reliability::test_cron_reinstalled_without_touching_other_entries | Runs a `.sh` directly: WinError 193 | POSIX exec |
| test_reliability::test_deleted_venv_is_rebuilt_and_app_comes_up (failure) | WinError 193 | POSIX exec |
| test_reliability::test_deleted_venv_is_rebuilt_and_app_comes_up (teardown error) | `pkill` absent | POSIX tool |
| test_v1::test_backup_restore_roundtrip | WinError 193 | POSIX exec |
| test_watchdog_policy::test_slow_server_needs_consecutive_misses_and_dead_process_restarts_at_once | `os.killpg` and `flock` absent | POSIX tool |
| test_watchdog_policy::test_wedged_idle_server_is_restarted_after_two_quick_misses | Same | POSIX tool |
| test_uploads_scan::test_scanned_pdf_is_read_with_vision | `pdftoppm` absent, Poppler not installed | Missing tool |

## What this does and doesn't prove

- On Windows these permission checks fail because the file modes don't mean anything there. So **the protection of secret files on Windows is unproven**, and Windows isn't the production target.
- The backup, watchdog and self-heal scripts have never run on any platform in this project's evidence since the move to Windows. They are launch-required, so a Linux run is required, not optional.
- No test was skipped, deleted or weakened to change these results.

## Older lists

The roughly 22 older ids are this same list: comparing `failing_ids.txt` with the earlier full runs showed no new id, so they aren't an additional set. The older shared-process figures (68 ids, of which 47 inferred, 4 not reproduced, 17 proven) are in `docs/SHARED_FAILURES_CLASSIFICATION.md`. The latest full run used 3 shards, each a single process, with no failure outside this list. That is evidence the leakers no longer break those shards. It is not a one-process run and it isn't a Linux run.

## Update at 8db95f01

Pin `8db95f010ee9960c338dc971b436e679aad216fc`, tree `c84a2767285a27668d2c662614380ef65e3ec967`. Windows only, 3 shards, about 67 minutes: **5,246 passed, 16 failed, 1 error, 31 skipped, 3 xfailed.** Logs and ids: `docs/baselines/final-completion-8db95f01`. The 15 failures and the error above remain. One more is open and unclassified: `test_provenance::test_student_ask_about_hammer_them_has_no_ownership_claim` hangs in shard order and passes alone, cause not yet found.
