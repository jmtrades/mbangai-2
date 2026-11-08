# Per-test classification of the fdb1e55a full run (Windows, per-file snapshot)

Run under classification: the per-file run of candidate `fdb1e55a10440364d11e3273a4a58aef47af6d48` on a `git archive`
snapshot (junctions: `.venv`, `data/knowledge_store`, `web/node_modules`), 2026-11-08, Windows 11 Home 10.0.26200,
Python 3.13.17, pytest 9.1.1, one pytest process per file (`scripts/pytest_per_file.py`, 1500 s cap).
Raw logs: `docs/baselines/2026-11-08-wiring-pass/perfile_logs/<file>.txt`; totals in
`docs/baselines/2026-11-08-wiring-pass/perfile_summary_fdb1e55a.json`: **298 files, 4,673 passed, 23 failed, 2 errors,
34 skipped, 0 deselected, 0 timeouts, `no_summary_files: []`**. Environment: `env.txt` in the same folder.

This document answers Junior's A14 requirement: every one of the 25 failed/error ids and the 34 skipped ids is classified
individually, with the exact error or skip reason copied from the log, the class, whether a Linux equivalent exists or is
required for launch, and the precise platform scope. It does not narrow collection, and it does not turn a product failure
into an exclusion. The existing entry-by-entry rationale in `docs/TEST_EXCLUSIONS_WINDOWS.md` (sections A-D) still holds and is
referenced rather than repeated; this file adds the ids that changed since the 8e058a6d pin and the per-id verdicts.

## How to read the classes

| Class | Meaning | What closes it |
|---|---|---|
| **Windows platform limit** | The test's own mechanics need a POSIX facility this Windows account does not have (symlink privilege, POSIX mode bits, rename-over-open-file, a POSIX venv layout, shebang exec, `/`-only path handling in the test). The product part was checked on Windows where possible (see "Windows evidence" in TEST_EXCLUSIONS_WINDOWS.md). | The Linux CI/staging run of the same test id passing. |
| **Missing Linux host** | The subject under test is the Linux deployment itself (cron, `flock`, process groups, `/workspace` production paths, the member-computer venv at `/opt/mbang-agentpc`, the owner's raw sources under `/workspace/refs`). There is nothing to run on Windows. | The Linux run of the same id. Launch-required where marked. |
| **Missing local tool** | Would pass here once a tool is installed (poppler `pdftoppm`, Chrome/Chromium, `caddy`). Installing needs the user's go-ahead. | Install + rerun here, or the Linux run. |
| **Snapshot-only** | Fails or skips only because the `git archive` snapshot is not a git checkout, has no untracked spec file and sits outside the repository. **Verified by running the same test file in the repository at `ce9851ce` (HEAD, = fdb1e55a plus the evidence commit) on 2026-11-08; results recorded per id below.** | Already closed by the in-repo run; a reproducible snapshot fix would be to copy the untracked spec and set `OPERATOR_KS_LFS_LIST` / run from a clone, which was not done (not required for the verdict). |
| **Test-isolation race** | Fails only when another test's leftover worker in the same pytest process interferes. | The post-pin test-only fix (commit `ce9851ce`) and an in-repo rerun. |
| **Product defect** | The product behaves wrongly for the launch target. | A product fix. **None found in this run; see the section at the end.** |
| **Missing credentials** | Needs a paid/live provider that is deliberately off here. | A separately authorised live run. |

In-repo verification command (repo root, Git Bash; read-only; `OPERATOR_EMB_DIR` and the store path set as in `env.txt`):

    PYTHONUTF8=1 OPERATOR_KS_NO_FLAGS=1 OPERATOR_EMB_DIR='C:\Users\ramse\mbangai\operator-ai\data' \
    OPERATOR_KNOWLEDGE_STORE='C:\Users\ramse\mbangai\operator-ai\data\knowledge_store' \
      .venv/Scripts/python.exe -m pytest -q -p no:cacheprovider -rfEs --tb=short tests/<file>.py

## 1. The 25 failed / error ids

Counts: Windows platform limit 14, missing Linux host 7, missing local tool 1, snapshot-only 2, test-isolation race 1,
product defect 0. "Linux eq." = does a Linux run of the same id verify the behaviour; "Launch" = is that behaviour required for
the Linux launch (Y) or Windows-hosting-only / informational (N).

| # | Test id | Exact error (from the per-file log) | Class | Linux eq. / Launch | Platform scope |
|---|---|---|---|---|---|
| 1 | `tests/test_agentic_fixes.py::test_background_threads_keep_the_member_workspace` | `AssertionError: assert '\\tmp\\opai-ctx-test.db' == '/tmp/opai-ctx-test.db'` at `assert seen["p"] == "/tmp/opai-ctx-test.db"` | Windows platform limit (test compares `str(Path)` with a POSIX literal; the workspace *is* carried into the thread, `Path(seen["p"]) == Path("/tmp/opai-ctx-test.db")` holds) | Linux: same id passes / Launch Y (verified by the Linux run) | Windows only, any account |
| 2 | `tests/test_audit_fixes2.py::test_backup_catchup_runs_only_when_stale` | `AssertionError: assert 'backing up now' in '2026-11-08T05:52:48-08:00 catch-up: another run holds the lock, skipping\n'`; stderr `scripts/backup_catchup.sh: line 11: flock: command not found` | Missing Linux host (`flock(1)`, `stat -c %Y`, `nice`: a cron job for the Linux box) | Linux: same id / Launch Y (backup catch-up is an operations requirement) | Any host without util-linux `flock` (Git Bash on Windows) |
| 3 | `tests/test_audit_fixes2.py::test_login_limiter_is_shared_across_processes` | `AssertionError: assert (True and (33206 & 511) == 384)` at `assert db.exists() and (db.stat().st_mode & 0o777) == 0o600` | Windows platform limit (NTFS has no POSIX mode bits; the cross-process limiter lines before it pass here) | Linux: same id / Launch Y | Windows only |
| 4 | `tests/test_backup_restore.py::test_backup_restore_round_trip` | `AssertionError: assert '0o666' == '0o600'` at `assert oct(arc.stat().st_mode & 0o777) == "0o600"` | Windows platform limit (mode bits; a second Windows-only effect, rename-over-open `operator.db`, sits behind it; see TEST_EXCLUSIONS_WINDOWS.md A) | Linux: same id / Launch Y (backup/restore) | Windows only |
| 5 | `tests/test_db_conn_cache.py::test_reuse_and_replaced_file` | `PermissionError: [WinError 5] Access is denied: '...\\b.db' -> '...\\a.db'` at `os.replace(b, a)` | Windows platform limit (SQLite's Windows VFS holds the file without FILE_SHARE_DELETE; Linux allows rename-over-open). Consequence recorded: on Windows hosting, restore/purge must run with the app stopped (`run_local.ps1` does). | Linux: same id / Launch Y | Windows only |
| 6 | `tests/test_db_conn_cache.py::test_settings_init_once_and_after_replace` | `PermissionError: [WinError 32] The process cannot access the file because it is being used by another process: '...\\s.db'` at `os.remove(p)` | Windows platform limit (same) | Linux: same id / Launch Y | Windows only |
| 7 | `tests/test_deception.py::test_live_26_source_lines_cited_in_docs_exist` | `AssertionError: Live #26 breakdown missing` / `assert []` (glob of `/workspace/refs/mbang_kajabi/videos/live_26*/breakdown.md`) | Missing Linux host (reads the owner's raw originals at `/workspace/refs`; the hard rules forbid creating anything under `/workspace` here). The store's read view carries the same lines (TEST_EXCLUSIONS_WINDOWS.md B). | Linux: same id / Launch Y (doc-citation honesty) | Any host without `/workspace/refs` |
| 8 | `tests/test_demo_split.py::test_vault_stores_keys_encrypted_and_never_returns_them` | `AssertionError: assert (511 == 448)` at `stat.S_IMODE(d.stat().st_mode) == 0o700 and ...` | Windows platform limit (mode bits; vault written, secret never returned: Windows evidence in TEST_EXCLUSIONS_WINDOWS.md A) | Linux: same id / Launch Y (secret handling) | Windows only |
| 9 | `tests/test_deploy_bundle.py::test_blank_env_placeholders_fall_back_to_defaults` | `FileNotFoundError: [WinError 2] The system cannot find the file specified` at `subprocess.run([PY, "-c", code], ...)`, `PY = ROOT/.venv/bin/python` | Windows platform limit (test hard-codes the POSIX venv layout; copy with `sys.executable` passed) | Linux: same id / Launch Y (deploy preflight) | Windows only |
| 10 | `tests/test_deploy_bundle.py::test_preflight_never_prints_values` | `FileNotFoundError: [WinError 2] ...` at `subprocess.run([PY, "scripts/preflight_live.py", ...])` | Windows platform limit (same) | Linux: same id / Launch Y (secret never printed) | Windows only |
| 11 | `tests/test_ent_multiprocess.py::test_background_loops_run_in_exactly_one_process_and_fail_over` | `AssertionError: ['3924']` / `assert ['3924'] == ['2448']` at `assert first == [str(a.pid)]` | Windows platform limit (`.venv\Scripts\python.exe` is a launcher; the child's `os.getpid()` differs from `Popen.pid`; with `getppid()` the leader/follower scenario holds: TEST_EXCLUSIONS_WINDOWS.md C) | Linux: same id / Launch Y (exactly-one background leader) | Windows venv launcher only |
| 12 | `tests/test_grok_parity_honesty.py::test_every_evidence_pointer_exists_in_repo` | `AssertionError: grok_bot_whole_product_parity: CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md:96` / `assert False` (`.../snap/CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md` does not exist) | **Snapshot-only**: the evidence pointer names the spec file, which is untracked (never committed) and therefore absent from `git archive`. **In-repo run at ce9851ce: `10 passed in 1.59s`.** | Linux: same id passes wherever the spec file is present / Launch Y (honesty of the parity statement) | Snapshot artefact, not a platform |
| 13 | `tests/test_grokparity.py::test_publish_preview_and_serve` | `OSError: [WinError 1314] A required privilege is not held by the client: '/etc/passwd' -> '...\\files\\site\\pw.css'` at `os.symlink("/etc/passwd", d / "pw.css")` | Windows platform limit (SeCreateSymbolicLinkPrivilege absent; the symlink refusal is a Linux sandbox defence) | Linux: same id / Launch Y (publisher refuses symlink escapes) | Windows non-admin, Developer Mode off |
| 14 | `tests/test_grokparity2.py::test_publish_validation` | `OSError: [WinError 1314] ... '/etc/passwd' -> '...\\files\\todo\\pw.txt'` at `os.symlink(...)` | Windows platform limit (same) | Linux: same id / Launch Y | Windows non-admin |
| 15 | `tests/test_hardening3.py::test_reaped_jobs_late_result_is_dropped_and_effects_run_once` | `AssertionError: assert ('running' == 'queued'` at `tests/test_hardening3.py:138` `r = db.q("SELECT status, claim FROM jobs WHERE id=?", (jid,), one=True); assert r["status"] == "queued" and r["claim"] is None` | **Test-isolation race** (new at this pin; not in the 8e058a6d list): a job worker left running by an earlier test in the same file claimed the requeued job before the assertion read it. Same mechanism as the start-recovery race fixed at the previous pin. **Fixed after the pin, test-only, commit `ce9851ce`: the test now pauses leftover workers (`jobs.stop()` / `jobs.start(was)`) around the unchanged assertions. In-repo run at ce9851ce: `16 passed in 23.15s`.** Not a product defect: the product's reaped-job behaviour (late result dropped, effects run once) is what the assertions check and they pass once the foreign worker is paused. | Linux: same id / Launch Y (no double execution) | Any platform (process-shared worker state inside one pytest process) |
| 16 | `tests/test_knowledge_store.py::test_production_defaults_read_from_store_view` | `AssertionError: assert False` where `v == '\\workspace\\operator-ai\\data\\knowledge_store\\views\\current'` at `assert v.endswith("knowledge_store/views/current")` | Missing Linux host (the probe strips `OPERATOR_*` to read the *production* defaults, i.e. the Linux `/workspace/operator-ai` layout; Windows renders it with `\`). The other 19 store tests pass here. | Linux: same id / Launch Y (production defaults) | Windows only |
| 17 | `tests/test_live_proof.py::test_tenant_create_writes_password_file_never_prints_it` | `AssertionError: assert (438 == 384)` at `stat.S_IMODE(os.stat(f).st_mode) == 0o600 and pw not in capsys.readouterr().out` | Windows platform limit (mode bits; file written, password never printed: Windows evidence in TEST_EXCLUSIONS_WINDOWS.md A) | Linux: same id / Launch Y | Windows only |
| 18 | `tests/test_provenance.py::test_kb_documents_carry_provenance_and_default_to_unconfirmed` | `AssertionError: assert None == 'source_unconfirmed'` (the test keys documents by `d["path"].rsplit("/", 1)[-1]` on a `\`-separated path) | Windows platform limit (test splits on `/` only; copy using `Path(...).name` passed: TEST_EXCLUSIONS_WINDOWS.md C) | Linux: same id / Launch Y (provenance defaults) | Windows only |
| 19 | `tests/test_release_prep.py::test_real_store_is_hydrated_read_only` | `AssertionError: {'source': 'store is outside the repository and OPERATOR_KS_LFS_LIST is not set (no committed LFS list applies)', 'expected': 8, 'found': 0, 'files': []}` / `assert 0 == 8` at `tests/test_release_prep.py:199` | **Snapshot-only**: the snapshot's store is a junction to a path outside the snapshot tree, so the committed LFS list does not apply and nothing is counted. **In-repo run at ce9851ce: `29 passed, 1 skipped in 24.70s`** (the skip is skip #28 below, Linux-only wrappers). The eight LFS payloads are also receipted byte-for-byte in `ks_receipt.json`. | Linux: same id / Launch Y (hydrated store) | Snapshot artefact |
| 20 | `tests/test_reliability.py::test_cron_reinstalled_without_touching_other_entries` (ERROR at setup) | `subprocess.CalledProcessError: Command '['git', 'clone', '-q', '...\\snap', '...\\opai_clone_jiubfzvk\\repo']' returned non-zero exit status 128.` in the module fixture `clone()` (`tests/test_reliability.py:16`) | Missing Linux host (primary: the test installs crontab entries via `scripts/ensure_running.sh --cron-only` and tears down with `pkill`; on Windows at the 8e058a6d pin it failed with `[WinError 2]` on that exec). The *logged* error at this pin is the fixture's `git clone` of a snapshot that is not a git repository, i.e. a snapshot artefact that masks the Linux-only failure. Not re-run in the repo on purpose: the fixture clones the repo and starts a server, which the hard rules forbid here. | Linux: same id / Launch Y (cron re-install) | Linux-only subject; error text is snapshot-specific |
| 21 | `tests/test_reliability.py::test_deleted_venv_is_rebuilt_and_app_comes_up` (ERROR at setup) | same `CalledProcessError` (shared module fixture) | Missing Linux host (rebuilds a POSIX `.venv/bin` and starts the app under cron/watchdog; `[WinError 193]` at the previous pin) | Linux: same id / Launch Y (self-healing deploy) | Linux-only subject |
| 22 | `tests/test_uploads_scan.py::test_scanned_pdf_is_read_with_vision` | `AssertionError: assert (0 == 0 and 0 == 1)` at `assert len(uploads._pdf(b).split()) == 0 and len(uploads._pdf_pages(b)) == 1` (`_pdf_pages` returned `[]`) | Missing local tool (`pdftoppm` from poppler-utils is not installed; Git for Windows ships `pdftotext` only, and that half, `_pdf(b) == '\x0c'`, now works) | Linux: same id (poppler-utils on the deploy image) / Launch Y (scanned PDF uploads) | This machine; any host without poppler |
| 23 | `tests/test_v1.py::test_backup_restore_roundtrip` | `OSError: [WinError 193] %1 is not a valid Win32 application` at `subprocess.run([str(root / "scripts/backup.sh")], ...)` | Windows platform limit (executes a shebang script directly; the same two scripts run through `bash` pass here with 42 rows restored: TEST_EXCLUSIONS_WINDOWS.md B) | Linux: same id / Launch Y | Windows only |
| 24 | `tests/test_watchdog_policy.py::test_slow_server_needs_consecutive_misses_and_dead_process_restarts_at_once` | `AssertionError:` / `assert False` at `tests/test_watchdog_policy.py:50` `assert _wait(lambda: "(re)starting" in read()), read()`; then in teardown `AttributeError: module 'os' has no attribute 'killpg'. Did you mean: 'kill'?` | Missing Linux host (`scripts/watchdog.sh` manages a Linux process tree: `start_new_session`/`os.killpg`, `pkill -f`, `/proc` CPU sampling). Not re-run here: a failed teardown would leave `bash watchdog.sh` processes behind. | Linux: same id / Launch Y (watchdog restarts) | Linux-only subject |
| 25 | `tests/test_watchdog_policy.py::test_wedged_idle_server_is_restarted_after_two_quick_misses` | `assert False` at `assert _wait(lambda: subprocess.run(["curl", "-fsS", "-m", "2", f"http://127.0.0.1:{port}/health"], ...).returncode == 0)`; teardown `AttributeError: module 'os' has no attribute 'killpg'` | Missing Linux host (same) | Linux: same id / Launch Y | Linux-only subject |

Differences from the 8e058a6d list (TEST_EXCLUSIONS_WINDOWS.md "Final-pin status"): `test_coaching.py::test_api_roles_demo_labels_and_no_internal_names`
passes in this snapshot (its path has no "mbang"; it still fails in the `C:\Users\ramse\mbangai` checkout for the folder-name reason given in
section C); `test_hardening3::test_start_recovery_leaves_a_live_processes_claim_alone` passes (fixed before this pin); the new id is #15; the two
`test_reliability` errors changed text from exec failures to the fixture's `git clone` failure because this run used a non-git snapshot.

## 2. The 34 skipped ids

Counts: missing local tool 14 (Chrome/Chromium 13, caddy 1), missing Linux host 13, snapshot-only 4, Windows platform limit 2,
missing credentials 1. Skip reasons are copied verbatim from the `-rfEs` short summary; the id is resolved from the marker or
`pytest.skip` call at the quoted file:line.

| # | Test id | Skip reason (log) | Class | Linux eq. / Launch | Platform scope |
|---|---|---|---|---|---|
| 1 | `tests/test_agentpc.py::test_safe_path_refuses_symlink_escape_posix` (`test_agentpc.py:44`) | `POSIX symlink case; Windows is covered by the junction in test_safe_path_refuses_escapes` | Windows platform limit (explicit `skipif(os.name == "nt")`; the junction variant runs and passes here) | Linux: same id / Launch Y (sandbox path escapes) | Windows only |
| 2 | `tests/test_agentpc.py::test_real_sandbox_escapes` (`:122`) | `needs the root launcher + staging base (set AGENTPC_REAL=1)` | Missing Linux host (root launcher, `sudo -n`, staging members base) | Linux staging: same id with `AGENTPC_REAL=1` / Launch Y (member-computer sandbox) | Linux staging only |
| 3 | `tests/test_agentpc_isolation.py::test_this_linux_box_is_honest` (`:83`) | `asserts what a Linux box really reports` | Missing Linux host (its Windows twin `test_this_windows_box_is_honest` ran and passed) | Linux: same id / Launch Y | Linux only |
| 4 | `tests/test_browser_service.py::test_session_reads_with_screenshots` (`:95`) | `no chrome` | Missing local tool (`bs.CHROME = "/usr/bin/google-chrome"` does not exist here) | Linux: same id / Launch Y (browser service) | Any host without Chrome at that path |
| 5 | `tests/test_browser_service.py::test_browser_redirect_to_metadata_blocked` (`:102`) | `no chrome` | Missing local tool | Linux / Launch Y (SSRF defence) | same |
| 6 | `tests/test_browser_service.py::test_browser_subresources_blocked` (`:110`) | `no chrome` | Missing local tool | Linux / Launch Y | same |
| 7 | `tests/test_browser_service.py::test_page_budget_per_session` (`:116`) | `no chrome` | Missing local tool | Linux / Launch Y (budget) | same |
| 8 | `tests/test_browser_service.py::test_contexts_isolated_between_tenants` (`:123`) | `no chrome` | Missing local tool | Linux / Launch Y (tenant isolation; a negative case Junior asks to retain) | same |
| 9 | `tests/test_browser_service.py::test_robots_in_browser` (`:132`) | `no chrome` | Missing local tool | Linux / Launch Y | same |
| 10 | `tests/test_browser_watchdog.py::test_watchdog_frees_a_hung_session` (`:8`) | `no Chrome on this machine` | Missing local tool (`which google-chrome`/`chromium`) | Linux / Launch Y | same |
| 11-13 | `tests/test_builder_headless.py::test_pitch_script_click_through[1]`, `[2]`, `[3]` (`:31`, `[3]`) | `no Chrome/Chromium on this machine` | Missing local tool (`screens.CHROME` is `which("google-chrome") or which("chromium")`; the Windows Chrome found by `chrome_bin.py` is not consulted by `screens.py`) | Linux / Launch Y (builder UI) | same |
| 14-15 | `tests/test_ui_headless.py::test_every_page_renders_cleanly[<vp>]` x2 (`:31`, `[2]`) | `no Chrome/Chromium on this machine` | Missing local tool | Linux / Launch Y (rendered UI proof; Junior also requires viewed screenshots, which a headless pass alone is not) | same |
| 16 | `tests/test_ui_headless.py::test_demo_run_path_renders` (`:38`) | `no Chrome/Chromium on this machine` | Missing local tool | Linux / Launch Y | same |
| 17 | `tests/test_content_policy.py::test_final_summary_is_indexed_source_unconfirmed` (`:211`) | `FINAL_SUMMARY.md not on this machine` | Missing Linux host (owner source file `kima.KAJABI_SUMMARY` lives with the raw originals, not in the store view) | Linux owner box: same id / Launch N for the app, Y for the provenance claim about that file | Owner Linux box only |
| 18 | `tests/test_deploy_bundle.py::test_deploy_smoke_local` (`:8`) | `caddy not installed` | Missing local tool (`caddy` binary) | Linux deploy image: same id / Launch Y (proxy/TLS smoke) | Any host without caddy |
| 19 | `tests/test_fix7_ad_stats.py::test_sales_count_is_not_revenue` (`:17`) | `member computer venv not installed` | Missing Linux host (`PY = "/opt/mbang-agentpc/venv/bin/python"`, module-level `pytestmark`) | Linux member-computer image: same id / Launch Y (member-computer tools) | Linux only |
| 20 | `tests/test_fix7_ad_stats.py::test_meta_export_with_value_column_uses_roas` (`:28`) | `member computer venv not installed` | Missing Linux host | Linux / Launch Y | Linux only |
| 21 | `tests/test_fix7_competitor.py::test_blocked_pages_left_out_and_names_clean` (`:9`) | `member computer venv not installed` | Missing Linux host | Linux / Launch Y | Linux only |
| 22 | `tests/test_fix7_unit_economics.py::test_script_numbers` (`:22`) | `member computer venv not installed` | Missing Linux host (`test_inputs_parsed` in the same file runs and passes here) | Linux / Launch Y (unit-economics arithmetic in the member computer) | Linux only |
| 23 | `tests/test_grokparity4.py::test_every_listed_package_imports_in_the_computer_venv` (`:33`) | `no member-computer venv on this box` | Missing Linux host | Linux / Launch Y | Linux only |
| 24 | `tests/test_knowledge_store.py::test_every_retrievable_document_lives_in_the_store_view` (`:68`) | `live store not built on this box` | Missing Linux host (`skipif` on `/workspace/operator-ai/data/knowledge_store/views/current/.view.json`) | Linux: same id / Launch Y (every retrievable document comes from the store view) | Linux production path only |
| 25 | `tests/test_mbang_method.py::test_every_cite_is_on_its_line` (`:25`) | `course files not on this box` | Missing Linux host (`COURSE = "/workspace/course"`, raw originals) | Linux owner box / Launch Y (citation lines) | Linux only |
| 26 | `tests/test_mbang_method.py::test_no_verbatim_copying_from_transcripts` (`:38`) | `course files not on this box` | Missing Linux host | Linux owner box / Launch Y (no verbatim copying) | Linux only |
| 27 | `tests/test_member_computer_lifecycle.py::test_linux_desktop_real` (`:417`) | `real Linux desktop runtime: needs Linux + Xvfb, xauth, xdotool, xwd|ffmpeg, mousepad and OPERATOR_DESKTOP_REAL=1 (missing here: Xvfb, xauth, xdotool, mousepad|galculator (no allow-listed desktop app installed))` | Missing Linux host (real desktop runtime) | Linux staging with `OPERATOR_DESKTOP_REAL=1` / Launch Y (member desktop) | Linux only |
| 28 | `tests/test_release_prep.py::test_shell_wrappers_round_trip` (`:389`) | `POSIX bash wrappers (Linux deploy target)` | Windows platform limit (explicit `skipif(os.name == "nt" ...)`) | Linux: same id / Launch Y | Windows only |
| 29 | `tests/test_release_prep.py::test_runbook_lists_every_migration_since_base` (`:468`) | `git history with base 0bda87a0 not available` | **Snapshot-only** (no `.git` in the snapshot). **In-repo run at ce9851ce: the file reports `29 passed, 1 skipped`, the one skip being #28; this test ran and passed.** | Any git checkout / Launch Y (runbook completeness) | Snapshot artefact |
| 30 | `tests/test_procedure_ledger.py::test_record_order_and_hashes_equal_the_spec` (`:77`) | `CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md not present` | **Snapshot-only** (`needs_spec`: the spec is untracked, absent from `git archive`). **In-repo run at ce9851ce: `14 passed in 11.22s`.** | Any checkout holding the spec / Launch Y (ledger equals the spec) | Snapshot artefact |
| 31 | `tests/test_procedure_ledger.py::test_generator_is_deterministic_matches_committed_and_never_touches_the_store` (`:204`) | `CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md not present` | **Snapshot-only** (`needs_view` + `needs_spec`). **In-repo: passed (same 14/14 run).** | same / Launch Y (generator never touches the store) | Snapshot artefact |
| 32 | `tests/test_readiness_candidate.py::test_candidate_is_the_git_sha_of_the_running_checkout` (`:31`) | `not a git checkout here (git unavailable)` | **Snapshot-only** (`git rev-parse HEAD` fails in the snapshot). **In-repo run at ce9851ce: `13 passed in 6.02s`.** | Any git checkout / Launch Y (`/readyz` names the exact candidate) | Snapshot artefact |
| 33 | `tests/test_translate.py::test_translate_answer_keeps_citation_markers_when_budget_on` (`:39`) | `AI budget off` | Missing credentials (needs `ai_token_budget > 0`, a non-zero spend budget and a live provider; paid AI is off by rule on this machine) | Linux live run under the spend gate / Launch Y (translated answers keep `[S1]` markers) | Any host with AI spend off |
| 34 | `tests/test_webinar_chain.py::test_chain_citations_resolve_to_real_lines` (`:55`) | `owner sources not on this box` | Missing Linux host (`/workspace/refs/mbang_kajabi/learnings.md` + `config.SOPS_DIR`) | Linux owner box / Launch Y (chain citations) | Linux only |

## 3. Product defects found

**None.** Every one of the 25 failures/errors is accounted for by a Windows facility the test's own mechanics need (14), a
Linux-only subject with no Windows counterpart (7), a missing local tool (1), a snapshot artefact shown to pass in the repository
at the same code (2), or a test-isolation race fixed test-only after the pin and shown to pass in the repository (1). Two
observations are worth keeping visible even though they are not defects for the Linux launch target:

- Windows hosting (not a launch target): SQLite files held by the connection cache cannot be replaced while the app runs (#5, #6);
  a Windows restore or tenant purge must stop the app first, as `run_local.ps1` does.
- `operator_ai/screens.py` only finds Chrome via `which("google-chrome")`/`which("chromium")`, while `operator_ai/chrome_bin.py`
  finds the installed Windows Chrome/Edge. That is why 13 headless UI/browser tests skip here rather than run. Harmless on Linux;
  a Windows-hosted screenshot/UI check would need `screens.py` to use `chrome_bin.path()`. Not changed in this pass (read-only).

## 4. The post-pin test-only fix and what has NOT been rerun

- Commit `ce9851ce` ("Evidence for wiring-pass pin fdb1e55a ...", 2026-11-08 06:16 -0800) changed one test file,
  `tests/test_hardening3.py`: `test_reaped_jobs_late_result_is_dropped_and_effects_run_once` now stops any leftover job
  worker (`jobs.alive()` / `jobs.stop()`), runs the unchanged assertions in `_reaped_case()`, and restarts the worker in
  `finally`. No product file changed in that commit (the rest is evidence: logs, receipts, AGENT_LOG, BUILD_EVIDENCE_MATRIX).
- **No full per-file or integrated rerun has happened since `ce9851ce`.** The only post-fix evidence is the in-repo
  single-file runs recorded above (`test_hardening3.py` 16 passed; `test_grok_parity_honesty.py` 10 passed;
  `test_release_prep.py` 29 passed / 1 skipped; `test_procedure_ledger.py` 14 passed; `test_readiness_candidate.py` 13 passed),
  all on 2026-11-08 06:53-06:55 PST against HEAD `ce9851ce` in the `C:\Users\ramse\mbangai\operator-ai` checkout. Caveat on
  "at ce9851ce": the checkout is a shared working tree. When these runs finished, no product file carried an uncommitted change
  (the earliest modified product file now in the tree, `operator_ai/flows.py`, has mtime 06:58:35, after the last run ended;
  `agent.py`, `db.py`, `goal_engine.py`, `webinar_system.py` followed at 06:58-07:04, from another stream). The tree was not
  hash-verified pristine, so these runs are evidence for the committed test files plus the product as it stood at that minute,
  not a substitute for a rerun on a frozen snapshot of the final HEAD. Junior's A14 asks for a rerun
  after the race correction and after any later change, on the final HEAD, including an integrated (non-per-file) run and the
  Linux intended-host suite; none of that is attached here. Per-file totals establish per-file behaviour only; they do not
  establish whole-app interoperability of shared workers.
- The Linux run that closes every "Linux eq." column above has not been produced on this machine (no Linux, WSL or Docker).

## 5. Timeouts, deselection, collection

`perfile_summary_fdb1e55a.json`: `deselected: 0`, `no_summary_files: []`, wall 1,272 s, every file produced a pytest
summary line; no file hit the 1,500 s cap. Collection was not narrowed: the per-file runner collects every `tests/test_*.py`.
