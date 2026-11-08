# Tests that cannot pass on this Windows development account

Machine: Windows 11 Home 10.0.26200, Python 3.13 venv (`.venv\Scripts\python.exe` is the venv redirector), normal user account
(no SeCreateSymbolicLinkPrivilege, Developer Mode off), Git for Windows tools on PATH (`bash`, `nice`, `pdftotext`; no `flock`,
`pkill`, `crontab`, `pdftoppm`). No Linux, WSL or Docker on this machine.

Nothing here is skipped or edited away: every test below still runs and still fails on this account. Each entry gives the exact
failing call, the exact error, why it cannot pass here, and what verifies it. Where the product part could be checked on Windows,
the "Windows evidence" line says how (a throwaway copy of the test with only the POSIX-only line changed, deleted afterwards).

Command used for every reproduction (repo root, Git Bash):

    PYTHONUTF8=1 OPERATOR_KS_NO_FLAGS=1 OPERATOR_KNOWLEDGE_STORE='C:\Users\ramse\mbangai\operator-ai\data\knowledge_store' \
      .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider --tb=line <test id>

Verifier for every entry: the Linux CI / staging run of the same test id (Ubuntu, ext4, the production `/workspace/operator-ai`
layout, cron, util-linux, poppler-utils). An entry is closed only by that run passing.

## Status at fdb1e55a (wiring-pass pin, per-file run on a frozen snapshot, 2026-11-08; HEAD ce9851ce)

Latest full run: 298 files, 4,673 passed, 23 failed, 2 errors, 34 skipped, 0 deselected, 0 timeouts
(`docs/baselines/2026-11-08-wiring-pass/perfile_summary_fdb1e55a.json`, logs in `perfile_logs/`). Every one of the 25 failed/error
ids and the 34 skipped ids is classified individually, with the exact log text, class, Linux equivalent, launch relevance and
platform scope, in **`docs/TEST_RUN_CLASSIFICATION_fdb1e55a.md`**. Summary of that document:

- 25 failed/error ids: Windows platform limit 14, missing Linux host 7, missing local tool 1 (`pdftoppm`), snapshot-only 2,
  test-isolation race 1, **product defects 0**. The two snapshot-only ids (`test_grok_parity_honesty::test_every_evidence_pointer_exists_in_repo`,
  `test_release_prep::test_real_store_is_hydrated_read_only`) were re-run in this repository at ce9851ce and pass (10 passed; 29 passed + 1 skipped).
- 34 skipped ids: missing local tool 14 (Chrome/Chromium 13, caddy 1), missing Linux host 13, snapshot-only 4 (all re-run in the
  repository and passing: `test_procedure_ledger.py` 14 passed, `test_readiness_candidate.py` 13 passed, `test_release_prep.py` 29 passed),
  Windows platform limit 2, missing credentials 1 (`AI budget off`).
- New since 8e058a6d: `test_hardening3.py::test_reaped_jobs_late_result_is_dropped_and_effects_run_once` failed in the snapshot run
  (`'running' == 'queued'`): a leftover job worker from an earlier test in the same file claimed the requeued job first. Fixed after
  the pin, test-only, in commit ce9851ce (the test pauses leftover workers; assertions unchanged); `test_hardening3.py` passes in the
  repository at ce9851ce (16 passed; run 06:53-06:55 PST in the shared working tree, before the uncommitted product edits now
  present there from another stream, earliest mtime 06:58:35). **No full rerun (per-file or integrated) has happened since that
  fix**, and no Linux run of any entry in this file has been produced on this machine.
- The two `test_reliability.py` errors now surface as the module fixture's `git clone` of a non-git snapshot (exit 128) rather than
  the Linux-only exec failures recorded in section A; the subject (cron, POSIX venv, `pkill`) is unchanged and Linux-only.
- `test_coaching.py::test_api_roles_demo_labels_and_no_internal_names` passed in the snapshot (section C's folder-name effect only
  applies to the `C:\Users\ramse\mbangai` checkout path).

Sections A-D below remain the entry-by-entry rationale and Windows evidence for the ids that were already failing at 8e058a6d.

## Final-pin status (candidate 8e058a6d, per-file run on a frozen snapshot, 2026-11-08)

25 failing ids (23 failed + 2 errors) out of 294 files. Every one is listed in sections A-D below, or is a snapshot-only effect
shown to pass in the repository at the same commit (raw logs: docs/baselines/2026-11-08-final-pin/inrepo_logs/):

- Snapshot-only (the `git archive` snapshot has no untracked spec, no git history and junctioned store paths):
  `test_grok_parity_honesty::test_every_evidence_pointer_exists_in_repo` (10 passed in repo),
  `test_release_prep::test_real_store_is_hydrated_read_only` (29 passed, 1 skipped in repo).
- Load-sensitive test defect, fixed after the pin (test-only change): `test_hardening3::test_start_recovery_leaves_a_live_processes_claim_alone`
  (see "Fixed in this pass").
- The two errors are `test_reliability.py` (section A: bash scripts / cron). No timeouts, no deselections.
- `test_coaching.py::test_api_roles_demo_labels_and_no_internal_names` passes in the snapshot (its path has no "mbang") and fails in this
  checkout only because the checkout folder is `C:\Users\ramse\mbangai` (section C).

## A. Linux-only subject (POSIX mode bits, symlinks, cron, util-linux, process groups)

| Test | Failing call | Exact error on Windows | Why it cannot pass here |
|---|---|---|---|
| `test_grokparity2.py::test_publish_validation` | `os.symlink("/etc/passwd", d / "pw.txt")` (line 49) | `OSError: [WinError 1314] A required privilege is not held by the client: '/etc/passwd' -> '...\files\todo\pw.txt'` | Creating a symlink needs SeCreateSymbolicLinkPrivilege (admin or Developer Mode). The symlink-refusal it tests is a Linux sandbox defence (`/etc/passwd`). |
| `test_grokparity.py::test_publish_preview_and_serve` | `os.symlink("/etc/passwd", d / "pw.css")` (line 101) | `OSError: [WinError 1314] A required privilege is not held by the client: '/etc/passwd' -> '...\files\site\pw.css'` | Same as above. Note for the agentpc owner: on Windows a directory *junction* (no privilege needed) is `is_junction()`, not `is_symlink()`; the member computer runs on Linux in production, so this is not a live gap, but a Windows-hosted sandbox would need a junction check too. |
| `test_demo_split.py::test_vault_stores_keys_encrypted_and_never_returns_them` | `stat.S_IMODE(d.stat().st_mode) == 0o700` (line 133) | `AssertionError: assert (511 == 448)` | NTFS has no POSIX mode bits; `os.chmod` only toggles the read-only flag, so a directory always reports 0o777 and a file 0o666/0o444. Access control on Windows is ACLs. **Windows evidence:** the same test with only that line changed to an existence check passed (vault written, secret absent from every API body and from the vault bytes, test call and delete work). |
| `test_audit_fixes2.py::test_login_limiter_is_shared_across_processes` | `(db.stat().st_mode & 0o777) == 0o600` (line 19) | `AssertionError: assert (True and (33206 & 511) == 384)` | POSIX mode bits (as above). Every line before it (the cross-process limiter) passes here; **Windows evidence:** copy without the mode check passed. |
| `test_live_proof.py::test_tenant_create_writes_password_file_never_prints_it` | `stat.S_IMODE(os.stat(f).st_mode) == 0o600` (line 66) | `AssertionError: assert (438 == 384)` | POSIX mode bits. **Windows evidence:** copy with only the mode clause removed passed (password file written, never printed, live switches off, course-KB resale refused). |
| `test_backup_restore.py::test_backup_restore_round_trip` | `oct(arc.stat().st_mode & 0o777) == "0o600"` (line 18) | `AssertionError: assert '0o666' == '0o600'` | POSIX mode bits. Past that line a second Windows-only effect appears: the test's helper `_v(p)` (`sqlite3.connect(p).execute(...).fetchone()`) leaves its connection to `operator.db` open until garbage collection, and Windows refuses to replace an open file, so `restore.sh` reports `swap failed ([WinError 5] Access is denied: '...operator.db.restoring_<ts>' -> '...operator.db'); previous files put back` (the rollback works). On Linux rename-over-open-file succeeds. The product round trip itself is verified on Windows by `test_v1.py::test_backup_restore_roundtrip` run through `bash` (passed). |
| `test_audit_fixes2.py::test_backup_catchup_runs_only_when_stale` | `scripts/backup_catchup.sh` line `flock -n 9 \|\| { ... skipping; exit 0; }` | `AssertionError: assert 'backing up now' in '2026-11-07T22:04:28-08:00 catch-up: another run holds the lock, skipping\n'` | `flock(1)` (util-linux) does not exist in Git Bash, so the guard's `\|\|` branch always runs; the script also uses `stat -c %Y` and `nice`. It is a cron job for the Linux box. |
| `test_watchdog_policy.py::test_slow_server_needs_consecutive_misses_and_dead_process_restarts_at_once` | `_wait(lambda: subprocess.run(["curl", ...]).returncode == 0)` (line 50), then teardown `os.killpg(wd.pid, 15)` (line 67) | `assert False` (server never came up under the watchdog), then `AttributeError: module 'os' has no attribute 'killpg'. Did you mean: 'kill'?` | `scripts/watchdog.sh` manages a Linux process tree: process groups (`start_new_session`, `os.killpg`), `pkill -f`, `/proc` CPU sampling. None exist on Windows. Not re-run here on purpose: a failed teardown would leave `bash watchdog.sh` processes behind (none were left from the logged run; checked with `Win32_Process`). Error text from the logged full run. |
| `test_watchdog_policy.py::test_wedged_idle_server_is_restarted_after_two_quick_misses` | `_wait(...)` (line 78), teardown `os.killpg` (line 84) | `assert False`, then `AttributeError: module 'os' has no attribute 'killpg'` | Same as above. |
| `test_reliability.py::test_cron_reinstalled_without_touching_other_entries` | `subprocess.run([str(clone / "scripts/ensure_running.sh"), "--cron-only"], ...)` (line 33); fixture teardown `subprocess.run(["pkill", ...])` (line 22) | `FileNotFoundError: [WinError 2] The system cannot find the file specified` | Executes a `.sh` file directly (Windows cannot exec a shebang script) to install crontab entries; the teardown needs `pkill`. Cron is Linux-only. Not re-run here on purpose (it clones the repo and starts a server); error text from the logged full run. The fixture's failed teardown can leave `%TEMP%\opai_clone_*` directories behind. |
| `test_reliability.py::test_deleted_venv_is_rebuilt_and_app_comes_up` | `subprocess.run([str(clone / "scripts/ensure_running.sh")], ...)` (line 46) | `OSError: [WinError 193] %1 is not a valid Win32 application` | Rebuilds a POSIX venv (`.venv/bin`) and starts the app under cron/watchdog: Linux deployment subject. Same note as above. |

## B. Linux deployment layout assumed by the test (production paths, POSIX venv)

| Test | Failing call | Exact error on Windows | Why it cannot pass here |
|---|---|---|---|
| `test_knowledge_store.py::test_production_defaults_read_from_store_view` | `assert v.endswith("knowledge_store/views/current")` (line 64) | `AssertionError: assert False` (`v` is `'\\workspace\\operator-ai\\data\\knowledge_store\\views\\current'`) | The probe strips every `OPERATOR_*` variable to read the *production* defaults, which are the Linux deployment paths (`/workspace/operator-ai/...`); on Windows `str(Path)` renders them with `\`. The local Windows setup always sets `OPERATOR_KNOWLEDGE_STORE`. The other 19 store tests (symlink swap, mirror, restore drill, ingest) now pass on Windows after the junction fallback in `knowledge_store._point_current`. |
| `test_deception.py::test_live_26_source_lines_cited_in_docs_exist` | `glob.glob("/workspace/refs/mbang_kajabi/videos/live_26*/breakdown.md")` (line 89) | `AssertionError: Live #26 breakdown missing` / `assert []` | Reads the raw originals at the Linux box's `/workspace/refs` (not present here, and the hard rules forbid creating anything under `/workspace`). **Windows evidence:** the same line checks against the store's read view `data/knowledge_store/views/current/refs/mbang_kajabi/videos/live_26_*/breakdown.md` (read-only) all hold (lines 4, 7, 49-52) and `docs/GUARDRAILS.md` cites "lines 4, 7, 49-52". |
| `test_deploy_bundle.py::test_blank_env_placeholders_fall_back_to_defaults` | `subprocess.run([PY, "-c", code], ...)` with `PY = ROOT/.venv/bin/python` | `FileNotFoundError: [WinError 2] The system cannot find the file specified` | The test hard-codes the POSIX venv layout (`.venv/bin/python`); a Windows venv is `.venv\Scripts\python.exe`. **Windows evidence:** copy with `PY = sys.executable` passed. |
| `test_deploy_bundle.py::test_preflight_never_prints_values` | same `PY` | `FileNotFoundError: [WinError 2] The system cannot find the file specified` | Same; copy with `PY = sys.executable` passed (sentinel key and domain never printed). |
| `test_v1.py::test_backup_restore_roundtrip` | `subprocess.run([str(root / "scripts/backup.sh")], ...)` (line 59) | `OSError: [WinError 193] %1 is not a valid Win32 application` | Executes a shebang shell script directly. **Windows evidence:** copy that runs the same two scripts through `bash` passed (42 restored). |

## C. Windows file / process semantics (product verified correct; the test's own mechanics differ)

| Test | Failing call | Exact error on Windows | Why it cannot pass here |
|---|---|---|---|
| `test_db_conn_cache.py::test_reuse_and_replaced_file` | `os.replace(b, a)` (line 16) while `db` holds its cached connection to `a.db` | `PermissionError: [WinError 5] Access is denied: '...\b.db' -> '...\a.db'` | The test replaces a database file another handle has open. Linux allows rename-over/unlink of an open file (the inode check in `db._cached` then reopens); Windows refuses (SQLite's Windows VFS does not open with FILE_SHARE_DELETE). Consequence for Windows hosting: a restore or tenant purge must run with the app stopped (as `run_local.ps1` does). |
| `test_db_conn_cache.py::test_settings_init_once_and_after_replace` | `os.remove(p)` (line 51) on the open `s.db` | `PermissionError: [WinError 32] The process cannot access the file because it is being used by another process: '...\s.db'` | Same. |
| `test_ent_multiprocess.py::test_background_loops_run_in_exactly_one_process_and_fail_over` | `assert first == [str(a.pid)]` (line 35) | `AssertionError: ['46376']` / `assert ['46376'] == ['44596']` | `sys.executable` is the venv redirector `.venv\Scripts\python.exe`, which starts the real interpreter as a child, so `Popen.pid` is the launcher and `os.getpid()` in the child is a different process. **Windows evidence:** the same scenario with the child writing `os.getppid()` (the launcher pid): first = [a.pid] (one leader), after = [a.pid, one follower] (exactly one takeover), final count 2. The leader lock (fcntl shim over `msvcrt.locking`) behaves correctly. |
| `test_agentic_fixes.py::test_background_threads_keep_the_member_workspace` | `assert seen["p"] == "/tmp/opai-ctx-test.db"` (line 238) | `AssertionError: assert '\\tmp\\opai-ctx-test.db' == '/tmp/opai-ctx-test.db'` | `db.path()` is a `Path`; the test compares its `str()` with a POSIX literal. The workspace *is* carried into the thread: `seen["p"] == str(Path("/tmp/opai-ctx-test.db"))` holds (checked). Portable form for the test owner: `Path(seen["p"]) == Path("/tmp/opai-ctx-test.db")`. |
| `test_provenance.py::test_kb_documents_carry_provenance_and_default_to_unconfirmed` | `by = {d["path"].rsplit("/", 1)[-1]: ...}` (line 20) | `AssertionError: assert None == 'source_unconfirmed'` | Splits a native Windows path on `/`. **Windows evidence:** copy splitting on either separator passed (Hammer Them SOP = source_unconfirmed, unconfirmed outnumber confirmed, non-owner licences unconfirmed). Portable form: `Path(d["path"]).name`. |
| `test_coaching.py::test_api_roles_demo_labels_and_no_internal_names` (coach role only) | `assert not _m` (line 93) | `AssertionError: ('coach', '...angai\\\\operator-ai\\\\data\\\\knowledge_store\\\\views\\\\current\\\\sops\\\\show_rate_sales_guide.txt...')` | The staff-only `path` field (the servable file the UI opens) is the absolute path of the checkout, and this checkout lives in `C:\Users\ramse\mbangai\`; the word "mbang" comes from the folder name, not the product. On Linux the path is `/workspace/operator-ai/...`. **Windows evidence:** with the checkout path masked, every role passes (student labels are the attribution-v1 groups only). |

## D. Missing OS tool on this machine (would pass with the tool installed; installing needs the user's go-ahead)

| Test | Failing call | Exact error on Windows | Why it cannot pass here |
|---|---|---|---|
| `test_uploads_scan.py::test_scanned_pdf_is_read_with_vision` | `uploads._pdf_pages(b)` -> `pdftoppm` (line 13) | `AssertionError: assert (0 == 0 and 0 == 1)` (no page images) | `pdftoppm` (poppler-utils) is not installed; Git for Windows ships `pdftotext` only. The text half now works on Windows (see fix below); the page-image half needs poppler. Linux deploys have poppler-utils. |

## Fixed in this pass (were Windows failures, now pass here; Linux behaviour unchanged)

- `test_outcomes_and_plan.py::test_frontend_byline_owner_vs_buyer`: the test now picks `node_modules/.bin/esbuild.cmd` on Windows and imports the bundle by `file://` URL (integrator, 2026-11-08); same assertions; passes.
- `test_hardening3.py::test_start_recovery_leaves_a_live_processes_claim_alone`: intermittent in full-file runs because the test read the dead worker's start token after it exited, when Windows could already have reused the pid for a live process; the test now records a token that cannot match any live process, and pauses leftover job workers (4 consecutive full-file runs: 16 passed).

- `operator_ai/knowledge_store.py` `_point_current`: on Windows, when a symlink cannot be created, `views/current` becomes a directory
  junction (no privilege needed); the old link (never its target) is removed before the swap because MoveFileEx cannot replace a
  directory link. `display_path` normalises `\` so citations show `course/transcripts/x.txt` instead of an absolute path.
- `scripts/knowledge_dataset.py`: listed and found paths both use `/` (`as_posix()`), so `verify` no longer reports every nested
  file as "unlisted" on Windows.
- `operator_ai/proc_start.py` (new) used by `jobs.py` and `spend_guard.py`: process start-time token from `/proc` on Linux
  (unchanged) and `GetProcessTimes` on Windows. Before, Windows had no token, so start-up recovery re-queued jobs that a *live*
  process was still running (double execution risk), and spend executions in another live process looked crashed.
- `operator_ai/uploads.py`: `_pdf` wrote the upload to an open `NamedTemporaryFile` that Windows will not let `pdftotext` open, so
  every uploaded PDF read as empty on Windows (`I/O Error: Couldn't open file`); now a closed file in a temp dir. `nice` is used
  only when present (same pattern as `creative_gate.py` / `video_ads.py`).
- `operator_ai/chrome_bin.py` (new) used by `inhouse_ad.py`, `browse.py`, `funnel_qa.py`: Chrome path is still
  `/usr/bin/google-chrome` on Linux; on Windows the installed Chrome/Edge (override: `OPERATOR_CHROME`). In-house ad renders failed
  on Windows before.
- `evals/__init__.py`: a harness started with a minimal POSIX env (no `SystemRoot`) could not initialise Winsock on Windows
  (`WinError 10106`, then `NameError: base_events`); `SystemRoot` is restored from the OS before anything imports `socket`.

## Patches needed in files owned by other streams (APPLIED by the integrator on 2026-11-08: app.py preview `as_posix()` for /assets/ and /media/, agent.py `_pstart` via proc_start)

- `operator_ai/app.py` (`preview`, ~line 1179) — `test_web_preview.py::test_preview_served_with_csp_and_classic_ui_stays_default`
  fails with `AssertionError: assert (200 == 200 and 'immutable' in 'no-cache')` because `"/assets/" in str(f)` never matches a
  Windows path. Patch: use `f.as_posix()` in both cache-control checks:
  `if "/assets/" in f.as_posix(): ...` and `elif "/media/" in f.as_posix(): ...`.
- `operator_ai/agent.py` (`_pstart`, ~line 2526) — same `/proc` gap as `jobs.py`: on Windows `WORKER_ID` has no start token, so
  `_owner_gone` reports every other live worker's turn as orphaned. Patch: `def _pstart(pid): from .proc_start import pstart; return pstart(pid)`.
