# Handoff (current): session 15b, why Render could not build 15f58089, fixed on the branch (2026-11-27, Europe/London = GMT)

- Render build log (from Ramsey): Docker step 10 `RUN npm run build` exited 1 (26 Nov 16:08 PST, Node 20.20.2).
- Cause, reproduced here: `git archive 15f58089 web` into an empty folder, `npm ci`, `npm run build` -> ENOENT
  ../operator_ai/brand_rule.json from web/scripts/door-assets.mjs (the last build step). The v5 brand rule (efb6683d) made that script
  read operator_ai/brand_rule.json, which is outside web/; the Docker web stage copies only web/. A full checkout (dev machine, CI web
  job) always has the file, so it failed only in the image. Not in 5b679e4d (the read did not exist there).
- Fix: deploy/Dockerfile copies operator_ai/brand_rule.json to /operator_ai/brand_rule.json before `npm run build`. With the same layout
  in the scratch folder the build exits 0 (door-assets: 25 public files). New tests/test_docker_web_stage_inputs.py (red first, 2 of
  3): works out the web stage's files from the Dockerfile and fails if a build script reads a file outside web/ that no COPY provides.
- Render's own log (Ramsey, second paste: dep-dc4cgja9lscs73e6nkk0, 00:08 GMT 27 Nov) shows the same line: ENOENT
  '/operator_ai/brand_rule.json' at web/scripts/door-assets.mjs:30:30. Cause confirmed, not just reproduced.
- BEFORE EVERY MASTER PUSH: `python scripts/web_stage_build_check.py` (new). It replays the web stage's WORKDIR / COPY / RUN lines in a
  folder that holds only what the stage copies, from committed files (git archive). At 15f58089 it fails with Render's exact error;
  at the fixed head it prints WEB STAGE BUILD OK. Also a step of the CI `web` job. It uses this machine's Node and OS, not node:20
  on Linux, so it proves the stage's inputs, not the image.
- Other Linux-only suspects checked: import path case (696 imports, 0 differ from disk, same on the git-archive copy); web/package.json,
  package-lock.json and the Dockerfile are identical between 5b679e4d and 15f58089; no Node-22-only API in the build scripts. NOT
  checked: an actual Linux / Node 20 build (no Docker or WSL here). The image has still never been built from this exact tree.
- master is still 15f58089 and still cannot build, so live stays 5b679e4d whatever Render does. Ramsey, 27 Nov: tell him before any
  master push; live must stay 5b679e4d until Junior or Ramsey says deploy. A new go is needed; the old "Deploy tonight" is spent.

# Handoff (current): session 15, launch-day session is the writer again: reds cleared, full suite clean (2026-11-27, Europe/London = GMT)

Branch: windows-local-setup @ 2151de7b + docs commits, pushed. Live: 5b679e4d. Nothing deployed by this session.
- CORRECTION (06:55 GMT, found after the paragraphs below were written): origin/master is NOT 5b679e4d. Session 14 was still
  active overnight (its commit f4b23368 sits between mine): Ramsey said "Deploy tonight", it pushed tag
  rollback/5b679e4d-20261127-0000 and fast-forwarded master to 15f58089 at 00:01 GMT, and Render never switched (/health still
  5b679e4d at 06:50; HSTS header still without includeSubDomains). AGENT_LOG Deploys table, row 2. So: master = 15f58089, live =
  5b679e4d, and ANY Render deploy or restart-with-rebuild will ship 15f58089 (CSRF + HSTS includeSubDomains) at an unplanned time.
  First thing needed: the Render Deploys page / build log for 15f58089 (owner only). 15f58089 itself was gated with 6 failed and 6
  timeouts under load; 2151de7b on top of it is the clean one (tests only, no app code changed since 15f58089).
- Writer: Ramsey moved the pen back to the launch-day session at about 04:20 GMT on 27 Nov ("Yes, you write"). Session 14 looked idle
  (no test processes). Run `git fetch` and `git log -5` first all the same.
- Linux run: DROPPED by Ramsey ("Skip Linux run", 27 Nov). WSL was tried: Virtual Machine Platform is on, the WSL program and Ubuntu
  are not installed, a restart is pending. So every "passes on Linux" claim for a Windows-only skip is UNVERIFIED, and P0-06 CI has
  still never run (GitHub billing).
- 2151de7b, tests only, no assertion changed:
  - test_creative_gate: ffmpeg is installed but outside the suite's minimal PATH; the video test now finds it (tests/_tools.ffmpeg_dir).
  - test_backup_restore: a checkout with no .venv on the minimal PATH has no python, so backup.sh exited 127; the test passes
    OPERATOR_PY = its own interpreter.
  - test_robustness: about 280 write routes x 13 junk bodies x 4 roles is about 340 s on its own, over the 300 s cap even alone. One
    role per file now (tests/test_robustness_bodies_anon / owner / student / setter.py, calling test_robustness.no_5xx_on_wrong_shaped_bodies);
    same routes, bodies and assertion; test_every_role_has_its_own_file keeps the list complete. A NEW role goes in BODY_ROLES plus a file.
  - test_acceptance_b flake EXPLAINED: opening the app starts agent_schedules' threads; "exec-hub-tick" walks every workspace on disk
    every 30 s and, for one an earlier test left with live email, does the hourly SendGrid suppression read through requests.request,
    i.e. through the recorder of whichever test is running. A later `net.calls == []` then failed, a different test each slow run. The
    file marks agent_schedules as started before the app can start it, and its last test checks the two threads are absent. Do NOT put
    a test that opens the app at the top of that file: it changes the order of app start and Scenario 7 then fails (seen once).
  - Windows-only skips added (2): test_live_proof::test_tenant_create_writes_password_file_never_prints_it (mode 0o600), and
    test_uploads_scan::test_scanned_pdf_is_read_with_vision when pdftoppm is absent (poppler is not installed on this machine; the
    production image installs poppler-utils). Windows-only skips are now 11 (9 from ce3e84ea, listed in session 13 below).

Full suite at 2151de7b (Windows, 653 files, one per process, 300 s cap, 4 streams, quiet machine, about 50 minutes; ../lx_out0..3.txt):
8,317 passed, 0 failed, 0 errors, 0 timeouts, 99 skipped, 20 xfailed. test_acceptance_a 34 passed and test_acceptance_b 73 passed
alone before the streams (../acc4_out.txt). This is PASS in code on Windows only; not on Linux, not on live.
Second full run (2 streams, P0-05): same sha, 653 files, 2 streams, finished 06:48 GMT (../mx_out0..1.txt): 8,317 passed, 0 failed, 0 timeouts, 99 skipped, 20 xfailed. Two clean runs in a row; P0-05 is PASS in code on Windows.
Skips, explained: the "baseline 52" in earlier notes was not a like-for-like figure. The full run before Window A (74f8e6e8, 634
files, ../fx_out*) had 102 skips. Since then: -14 (web bundle is built before the gate: test_phase4_door_gate 3, test_web_preview 2,
test_next_da246_bundle_scan 2 and seven single ones), +9 Windows-only skipif in ce3e84ea, +2 in 2151de7b = 99.

Deploy state: Ramsey's go for the bundle was given to session 14 (26 Nov, "Deploy tonight"); the HSTS subdomain check is not recorded
as done; a tab opened before the deploy gets one 403 "Refresh the page". Blocker now is Render not building 15f58089. Next window
(00:00-05:45 London), once Render is understood: the tag rollback/5b679e4d-20261127-0000 is already on origin; fast-forward master
to the gated head, then `bash ../live_check.sh <sha>`: /health
sha, /readyz, /ready (age_s), LT-62 smoke, HSTS header, cross-site POST = 403, a signed-in write from the web app and from /classic/.
Next: Window B from P0-14 (P0-22 QA logins early); corrections leftovers listed in session 14 below.

Tests corrected in 2151de7b (R14: each provides its own precondition or is isolation; no assertion loosened): tests/test_creative_gate.py
(PATH), tests/test_backup_restore.py (OPERATOR_PY), tests/test_robustness.py + 4 new files (split per role), tests/test_acceptance_b.py
(timers held off + 1 new test), tests/test_live_proof.py and tests/test_uploads_scan.py (Windows-only skipif).

# Handoff (current): session 14, one writer again: corrections + launch-day Window A + live master merged (2026-11-26, Europe/London = GMT)

Branch: windows-local-setup @ 99e8d4cf + this docs commit. Live: 5b679e4d (NOT 67849aa4 any more). Nothing deployed by this session.
- Who wrote what: session 12 (corrections 67849aa4) and session 13 (launch day Window A) ran at the same time on this branch for
  about two hours. Ramsey then made the corrections session the only writer. Sessions on other branches (claude/delphi-parity-20261126
  in ../wt_100base) still run tests on this machine; their load makes timeouts here unreliable.
- Live moved under us: master = 5b679e4d ("member pro renders + AI presenter", merged from hf-members-20261126 by another session,
  Junior approval 26 Nov 12:14 UK in its message). Merged into this branch as e5887a63. operator_ai/api_mbang.py conflicted only
  because master converted it CRLF -> LF; merged after normalising, no real conflict. The file is LF now.
- 77208910: the P0-09 CSRF guard refused every signed-in write from the classic page (operator_ai/static/index.html, served at
  /classic/ and as the fallback for / without a web bundle): it has its own request helper and sent no X-CSRF-Token. Fixed; new
  tests/test_p0_09_csrf_classic.py (red first). No behavioural test can see this kind of gap because tests/conftest.py echoes the
  token for every test client: any NEW page with its own fetch must be checked by hand or by a source test like this one.
- 99e8d4cf: one unused import in tests/test_hf_members.py (lint back to 0).

Full suite at 99e8d4cf (Windows, 649 files, one per process, 300 s, 4 streams; ../kx_out0..3.txt, logs ../kx_logs): 8,150 passed,
6 failed, 6 timeouts, 97 skipped, 20 xfailed. The machine was heavily loaded by another session during this run
(test_acceptance_a alone: 4,727 s; 81 s on a quiet machine at 77208910), so every red was re-run alone afterwards:
  - Known Windows / baseline, red at 67849aa4 too (earlier gates): test_uploads_scan (scanned PDF vision), test_backup_restore round
    trip, test_creative_gate::test_video_low_res_fails (KeyError 'duration'), test_live_proof (file mode), test_robustness (300 s).
  - Pass alone at 99e8d4cf: test_cm_add_c87_ub (u02), test_goal_scenarios (225 s), test_outgoing_binding (187 s), test_acceptance_a
    (34 passed, 398 s), test_L04_charge_le_shown (4 passed, 465 s: over the 300 s cap even alone today).
  - test_A02_board_pack ... ::test_get_is_free_instant: asserts a GET takes < 0.5 s; took 0.53 s in the suite, failed once alone and
    passed on the next run. Timing only.
  - NOT explained: test_acceptance_b fails one different test per run (S9 licensed asset, or S11 prompt injection / provider
    errors). 72 of 72 passed alone at 77208910 on a quiet machine; 1 failed alone at 99e8d4cf (S9) on a slow one. It was flaky at
    67849aa4 as well. Treat as open.
  - Skips: 97 against a baseline of 52. Nine are the skipif(win32) added in ce3e84ea; the rest are still to be listed and justified.
Suite at 77208910 (before the master merge, 648 files): 8,092 passed, 5 failed, 6 timeouts, 97 skipped; same triage.
Suite at 1652e6df (corrections only, 635 files): 22 red files, all baseline or load; the two regressions of 74f8e6e8 gone.

NOT deployed, and why it needs Junior / Ramsey before the window
- The branch is now one bundle: corrections 67849aa4 + v5 G1.2 / G1.3 / G1.12 part + launch-day P0-04..P0-12 + live 5b679e4d.
  It cannot be deployed piece by piece any more.
- P0-10 turns on HSTS includeSubDomains by default. Browsers remember it; every subdomain of mbangai.com must already serve HTTPS.
  That is an owner check (HANDOFF session 13 "Owner items") and is not confirmed.
- P0-09: a tab opened before the deploy gets 403 "Refresh the page" on its first write; scripts that sign in with a cookie and
  then post must echo opai_csrf in X-CSRF-Token.
- Session 13's own conditions are not met: P0-04 / P0-05 not closed, no second (2-stream) run, no Linux run.
- When it does go: tag rollback/5b679e4d-<ts> first (NOT 67849aa4), fast-forward master to the gated sha, then /health sha, /readyz,
  /ready (age_s), LT-62 smoke, HSTS header, cross-site POST = 403, a signed-in write from the web app and from /classic/.

Still open from the corrections file: NEW-28 (session 13's P0-11 adds a 60 s / 120 s grace; AG-35 unchanged; not reproduced on live);
/api/health has no age or ceiling; Google sign-in and sign-up don't mark a known device; buyer.team_remove forget has no test.
Then v5: G1.12 rest, G1.4 onward (the v5 branch is merged here; work on windows-local-setup).

# Handoff (current): session 13, LAUNCH_DAY_MASTER_20261126 Window A (2026-11-26, Europe/London = GMT)

Branch: windows-local-setup @ ce3e84ea + the docs / CI commit after it. Live: 67849aa4 (nothing deployed; outside the window all session).
Start check 09:02 GMT: /health 67849aa4, /readyz 200 0.21 s, /ready 200 0.35 s.
- Merged claude/operator-ai-100 (efb6683d) into windows-local-setup as 55822537 (only HANDOFF / RESUME conflicted; both sides kept).
- Skipped as already done: P0-01, P0-02, P0-03 (74f8e6e8), the warm-up part of P0-05 (1652e6df), P0-13 (tag on origin), B2 / B3 parts
  of P0-11 / P0-12 done in session 12.
- Done in ce3e84ea (each green when its file is run alone; the FULL suite at ce3e84ea was started and its result is NOT read yet:
  ../hx_out0..3.txt, logs ../hx_logs): P0-04, P0-07, P0-08, P0-09, P0-10, P0-11, P0-12. P0-06 workflow in the commit after it.
- Web: npm run verify green at ce3e84ea. ruff (the launch file's command): 0. secret scan --cached: 0.
- Linux full-suite run: BLOCKED. This machine has no WSL and no Docker, and GitHub Actions is refused for billing. Installing WSL or
  Docker needs Ramsey's OK (standing rule: ask before installs).

Things the next session and the verifier must know
- P0-09 CSRF (operator_ai/csrf_guard.py): a POST / PUT / PATCH / DELETE under /api/, /t/ or /mcp that carries a session cookie needs
  (1) Origin or Referer = the app's own origin / https://mbangai.com / https://www.mbangai.com and no Sec-Fetch-Site: cross-site, and
  (2) header X-CSRF-Token = cookie opai_csrf. The cookie is set with the session (not HttpOnly). web/src/lib/csrf.ts adds the header
  to every same-origin write. A script that signs in with a cookie jar and then posts (the verifier's tools included) must echo the
  cookie in that header, or send the session in x-session with no cookie. Exempt: signed webhooks, /api/public/, /api/widget/,
  /api/mini/. /api/browser/ keeps its own stricter source check (token still required). A browser tab opened before the deploy
  gets 403 "Refresh the page" on its first write.
- P0-10: includeSubDomains is now the default (public_edge.HSTS_INCLUDE_SUBDOMAINS). OPERATOR_HSTS_INCLUDE_SUBDOMAINS=0 is the off switch.
- P0-08: index file is index_<sig>.ix1.npz. A legacy .pkl is converted once and kept as .bak (about 300 MB at owner size; nothing
  prunes it). Old code after a rollback without a pack rebuilds from the corpus unless the .bak is renamed back.
- P0-11: a follower keeps serving its cached ready while the leader holds the lock, the heartbeat is at most 60 s past stale and the
  cache is under 120 s old (app.LEADER_BLIP_GRACE_S / LEADER_BLIP_CACHE_S). AG-35 unchanged.
- P0-12: /api/auth/reset/verify marks the browser as the account's known device.

Tests corrected under R14 (each because it pinned behaviour this file changes, or to provide its own precondition)
- test_master_final_platform_b3 (2 HSTS tests: default is now includeSubDomains).
- test_index_compact::test_legacy_pickle_compacted_beside_original (new file format; score assertions unchanged).
- tests/conftest.py: the test client echoes the CSRF token as the web app does (never touches Origin; csrf_raw=True switches it off).
- Self-provisioning: test_demo_split and test_web_a11y_static (build the web bundle when missing, tests/_web_build.py),
  test_parity_v5 (GHL test id by monkeypatch; tone made with stdlib wave), test_release_prep (temp hydrated store; git found off
  PATH), test_readiness_candidate and test_image_includes_evals (git found off PATH, tests/_tools.py), test_backup_restore (closes
  its connection).
- skipif(sys.platform == "win32") added (9): test_grokparity2::test_publish_refuses_a_symlink (symlink privilege);
  test_audit_fixes2::test_login_limiter_file_is_owner_only (mode 0o600) and ::test_backup_catchup_runs_only_when_stale (flock);
  test_db_conn_cache x2 (cannot replace an open SQLite file); test_backup_restore::test_backup_archive_is_private (mode 0o600);
  test_v1::test_backup_restore_roundtrip (.sh exec); test_watchdog_policy x2 (Linux supervisor). None of these has been seen green
  on Linux yet.
- Deleted: none. xfail added: none.

Decisions taken (launch file section 13)
1. test_demo_split is fixed by building the bundle first, not at the source: the markers are in the legacy pitch page that / falls
   back to without a bundle. A source fix would be "no pitch-page fallback for a real owner".
2. HSTS: constant on, env name kept as the off switch.
3. Lint clean-up removed about 20 unused bindings; five were bare subscripts that raised KeyError on malformed data
   (mbang_method d["style"], capacity_model model["stages"], sites c["how"], ads_analysis g["id"], vslfunnel m["copy"]). Left removed.
4. tests/** ignore F811 in ruff.toml (pytest fixture pattern). No ignore for product code.
5. Three helpers (subagents of this one session) did P0-04, P0-07 and P0-08; their work was reviewed by test results, not line by line.

Full suite at ce3e84ea (Windows, 647 files, one per process, 300 s, 4 streams; ../hx_out0..3.txt, logs ../hx_logs):
  8,259 passed, 7 failed in 7 files, 0 errors, 1 timeout, 97 skipped (baseline 52: NOT yet explained, each skip still to be
  justified), 20 xfailed.
  - Mine, fixed in the commit after bacb9607: test_cm_add_c87_e3_mfa::test_password_reset_does_not_skip_the_second_factor (it pins
    the line `if tok: _set_cookie(resp, tok)`; my P0-12 edit had reshaped it. Code put back in that shape; test untouched).
  - Not re-run at 67849aa4 this session, so "baseline" below is from earlier gates, not proven today: test_live_proof (file mode on
    Windows), test_creative_gate::test_video_low_res_fails (KeyError 'duration'), test_uploads_scan (scanned PDF vision),
    test_backup_restore round trip (backup.sh exit 127 under the gate PATH; green in the main checkout's env),
    test_acceptance_a S5 and test_acceptance_b S11 (a different single test fails per run under load), test_robustness (300 s).
  These 7 are still red: P0-04 / P0-05 are NOT closed. No second run (2 streams) yet.

Not verified
- Linux. Anything on live. The /classic page in a browser under its new CSP. Whether the live box
  has a pack for its signature (decides if the index migration runs on boot). test_acceptance_b showed two unidentified failures in
  one loaded run and none alone.

Owner items (new or changed)
- GitHub billing (CI has never run the new workflow). Confirm every subdomain of mbangai.com serves HTTPS (HSTS now covers them).
- A Linux runner for the second full-suite run: fix billing, or allow WSL / Docker on this machine.

# Handoff (current): session 12, CLAUDE_CORRECTIONS_67849aa4 (2026-11-26, Europe/London = GMT)

Branch: windows-local-setup @ 74f8e6e8 (local, NOT pushed, NOT live). Live: 67849aa4. Outside the 00:00-06:00 window all session.
- In-flight v5 item at the start: none uncommitted (efb6683d on claude/operator-ai-100 already held G1.3 / G1.12 part / G1.2).
  The baseline run at ffb2b2f8 was paused at 321 of 643 files to free the machine (outputs kept: ../b5_out0.txt, ../b5_out1.txt).
- Where I stopped in each file:
  - operator_ai/meaning_guard.py: NEW-57 done (STEP_LABELS, _over_cap, _rule_obj, step_label; honour() writes the label).
  - operator_ai/chat_quote.py: NEW-58 done (SCRIPT_SUPPLIED, SCRIPT_WORK, renders_from_script; asks_render reads it).
  - operator_ai/agent.py: NEW-58 done (creative_intent; _wrap lists needs_quote so a held render says so). Nothing half-done.
  - operator_ai/agent_general.py, agent_methodlab.py: yield to a render-from-script ask. Done.
  - operator_ai/auth.py: B2 done (known table in login_fails.db; device_known, remember_device, forget_devices; throttled /
    note_failure / clear_failures take the device; LOCK_ALERT_IPS alert). NOT done: forget_devices is not yet called on password
    reset or "sign out everywhere"; Google sign-in, the email sign-in link and sign-up do not yet mark the device as known
    (only /api/auth/login and /t/{tid}/auth/login do).
  - operator_ai/app.py: B2 login wiring done; B3 done (PROBE_MAX_AGE_S, PROBE_STALE_GRACE_S, _PENDING, _probe_stale; age_s on
    /ready, ready() and /readyz). /api/health has no age or ceiling yet (the corrections name /ready and /readyz).
  - operator_ai/connections.py, tenancy.py: N-9 marker done.
  - operator_ai/legal.py: opai_known listed on /cookies.
- Tests: new tests/test_B2_lockout_known_device.py (6); added to test_N_group_v4 (NEW-57 x2, N-9 x2), test_B5 (NEW-58: 5 render
  phrasings, 7 script asks, 4 run_turn), test_B3 (5 frozen-clock). Corrected under R14: test_master_final_c16 ::
  test_chat_build_relabels_its_row, test_N_group_v4 :: test_N8_a_real_conflict_is_named. Deleted: none.
- Honest notes: (1) for NEW-57 the red was the 4 existing tests; my 2 new NEW-57 tests were written in the same step as the fix,
  so they were never seen red. (2) NEW-58 was wider than the verifier's local check: besides creative_intent, the general-answer
  route claimed "this script" as a code question and the method tools matched words inside a pasted script, so the 3 phrasings did
  not reach the render through agent.plan even at 2a0f1ff1. (3) B3 ceiling is "older than 600 s AND refresh outstanding > 30 s",
  not age alone: age alone would 503 the first probe after an idle, which is the thing v4 B3 fixed. (4) The verifier's "no rollback
  tag" finding: rollback/2a0f1ff1-20261126-0431 is on origin (ls-remote). (5) NEW-28 not changed. (6) The 5 load-timeout files
  not yet investigated; the gate logs a stack dump at 240 s for each.
- Gate: FULL suite at 74f8e6e8 running (see RESUME_AP.md session 12). No result yet: nothing here may be called PASS until it is read.
- Known baseline red seen in the related run: test_audit_fixes2::test_login_limiter_is_shared_across_processes (file mode 0o600 on
  Windows; red at ffb2b2f8 too).

# Handoff: session 8, REBUILD_MASTER v4 step 2 blockers (2026-11-25, Europe/London = GMT)
# Handoff (current): session 11, v5 continuation: G0 deployed, G1.3 + G1.12 (part) + G1.2 (2026-11-26, Europe/London = GMT)

## 26 Nov 2026 05:45: v5 group G0 done; G1 in progress (0% of section 9 items checked signed-in: no QA login)
Branch: claude/operator-ai-100 (pushed; see `git log -3`)   Live: 67849aa4 (deployed 26 Nov 04:42 GMT)
- Queue: docs/launch/_private/PASTE_INTO_CLAUDE_v5.md (gitignored copy of the repo-root PASTE_INTO_CLAUDE_v5_CONTINUATION.md, never
  committed). It replaces PASTE_INTO_CLAUDE.md. Progress log: PROGRESS_100_PERCENT.md (new G0-G12 layout; read "Next action" first).
- G0 DONE: Ramsey approved the v4 deploy in his 26 Nov message. Rollback tag rollback/2a0f1ff1-20261126-0431, master fast-forwarded
  2a0f1ff1 -> 67849aa4 at 04:31. 502 window 04:40:42-04:42:20. /health 67849aa4, /readyz 200 0.19 s, /ready 200 0.20 s and 0.34 s after
  a 14 minute idle (P0-07 holds on live), /api/health 200 0.26 s. LT-62 anonymous PASS: one throwaway username, 8x401 then 429
  (Retry-After 896). Signed-in smoke UNTESTED: no QA login (owner item 1).
- v5 work is NOT deployed: Ramsey's message says "branch pushes only for that work". Deploying the branch to master needs his word,
  even inside the window (the v5 file alone would allow it).
- Done, test-first:
  - G1.3 socket guard: tests/conftest.py blocks socket connect / connect_ex / create_connection and asyncio create_connection to any
    non-loopback host with "real network call blocked in tests"; the attempt is recorded and the test fails at teardown even when the
    product code swallowed the error. tests/test_socket_guard.py (6). The whole suite has NOT yet run with the guard on.
  - G1.12 (part) one brand rule: operator_ai/brand_rule.json + operator_ai/brand_rule.py. "MBang AI" (and its possessive)
    allowed; the person, the misspelt brand, MGO, Megalodon, outside people, course brands and AI / vendor names forbidden (vendors
    allowed on owner routes only). name_scrub keeps the brand and turns the misspelt brand back into it. web/scripts/check.mjs and
    door-assets.mjs read the same file ("MBang AI" may now be written in UI code). scripts/gate_names.py + gate_names_allow.txt (3
    entries) + tests/test_gate_names.py (12) + tests/test_brand_rule_v5.py (35).
  - G1.2 coaching leak: a student read "MBang programme, ..." citation labels and a coach read the course platform's name in titles
    and file folders on /api/coaching and /api/critique. Non-owners now read "Programme, ..." and neutral titles (brand_rule.member_obj).
  - Other leaks the gate found and that are fixed at the source: the owner display name on /api/owner/personality and /api/v3/status
    for non-owners; a corpus id with the course platform's name on /api/corpus; the speech engine's product name on /api/voice/agent
    and /api/voice/metrics; the SMS provider's name in "no ... keys in this tenant's vault" gates and the phone simulator label; the
    render provider's name in a 403 message and as a JSON key on /api/mbang/creatives (coach); the internal feature id in /api/me
    (now "assistant"; the app maps it back); a person's name in the Leads screen's auto-add label.
- Name gate result: every GET route + fixture POSTs as anonymous, student, setter, closer, coach = 0 hits (2,610 requests).
  STILL OPEN in G1.12: (1) owner role = 34 distinct hits: source-admin pages name the outside authors, and about 40 files say
  "Junior" in owner copy (several tests pin those strings: test_ji10, test_ji11, test_release_prep, test_ai_ledger); (2) the sweep does
  not yet sign in as a member-workspace user or a client-viewer; (3) the web/dist bundle pass (`--no-bundle` was used) and the
  web/src/lib/scrub.ts extension; (4) draft bodies are scanned but the demo queue was empty in the sweep.
- Gate (alone.sh, clean env): 79 related test files alone (47 + 32). Reds, all known baseline: test_acceptance_b S11 (flaky / order), test_parity_v5 x2, test_dr_gaps x11 (Windows). One red was mine and is fixed: test_knowledge_store (the rule file must not live in method_data; it is operator_ai/brand_rule.json). Web verify pass. Lint equal to base. No-placeholder gate pass. Not run: the full suite at this head.
- Baseline (G1.1): a full run of 643 files at ffb2b2f8 in ../wt_100base started 04:33 in two streams (lists ../b5_p0.txt, ../b5_p1.txt;
  output ../b5_out0.txt, ../b5_out1.txt; logs ../b5_logs). It ran beside my fast loops, so its "did not finish" reds
  (test_access_and_budget x4, test_buyer_isolation, test_addendum_g_reviews_credits, test_autonomy_acceptance x2) are load reds until
  re-run alone; test_access_and_budget passed alone (8 passed, 36 s). Real so far: test_audit_fixes2 x2 (Windows), test_backup_restore
  (bash scripts/backup.sh exits 127 on Windows: read it). Re-checked green at head, alone: test_credits_concurrency (no double spend),
  test_higgsfield_only, test_studio, test_fix7_member_cites, test_schedules, test_lead_followups.
- Rule conflicts for Junior (in PROGRESS "Conflicts with rules"): /privacy and /subprocessors must name the sub-processors (allow-listed
  with that reason); owner source-admin pages show outside authors' names by design (show_source_names) while R5 bans people names on
  owner routes too.
- Tests corrected: tests/test_parity_v3.py::test_owner_console_kb_personality_members_queries_alerts (a student now reads the product
  name as owner_display_name, not "The MBang team": v5 decision 1); tests/test_ji10_platform_mail_readiness.py (the owner needs-line says
  "Needs the owner: ..." instead of naming a person; the same rename was made in owner console copy in connections.py, live_data.py,
  launch_readiness.py, readiness.py, kb_sources.py, member_sender.py). Tests deleted: none.
- Environment notes: (1) a Bash heredoc on this machine halves backslashes ("\\b" arrives as a backspace character): write regex edits
  with the Edit / Write tools or a script file, never an inline heredoc. (2) Connecting to 127.0.0.1:9 hangs here instead of refusing.
  (3) operator_ai/api_mbang.py and tests/conftest.py are CRLF in the index; most other files are LF: check `git ls-files --eol` before
  staging. (4) Scratch files beside the checkout: ../b5_*, ../g112_*, ../gn_*.txt, ../ed*.py, ../fix*.py, ../docs11.py, ../deploy_poll.txt.
- Owner items (unchanged, section 10.4): QA member + owner logins (1), media provider key (2), Stripe test keys + price book + grant
  (3), OAuth apps (4), sandbox accounts (5), P0-10 decision (7).
Next action: see PROGRESS_100_PERCENT.md.

# Handoff (current): session 10, PASTE_INTO_CLAUDE.md "Operator AI to 100%" (2026-11-25 evening, Europe/London = GMT)

- Queue: PASTE_INTO_CLAUDE.md (repo root, uncommitted, never commit). It replaces the parity prompt: Whop (T1) and Meta lifecycle (M1)
  are OUT of scope; the Whop work stays parked on `parity-20261125` (ac278cc5). Order W0 -> W8. Progress log: PROGRESS_100_PERCENT.md
  (repo root, committed): read its "Next action" line first.
- BRANCH: `claude/operator-ai-100`, cut from windows-local-setup 67849aa4, pushed. master / main NOT touched: the queue file forbids
  merges and deploys, so the v4 fast-forward of master (B1-B5, N-5..N-9 on windows-local-setup) is STILL OWED and still needs the
  00:00-06:00 London window plus Ramsey's word that the queue file's "no deploys" does not cover it.
- Push conflict, decided: the file says "never push"; Ramsey's session message says "push the branch after each group". Branch pushed.
- Start check 19:38 GMT: /health 200, /readyz 200, /ready 200.
- Skipped as already done: W0.1 leader-lock hang (fixed in an earlier session), the load-test output file (already written to tmp).
  The file's "today" facts are from 0bda87a0 (7 Nov); the current code was trusted where they differ.
- DONE this session (test-first, all new tests green alone in a clean env):
  - W1.1 calendar port: operator_ai/calendar_port.py (Slot / Booking, DemoCalendarAdapter with seeded DEMO busy blocks,
    GoogleCalendarAdapter over live/gcal, GHLCalendarAdapter over adapters/ghl, for_tenant resolver Google -> GHL -> Demo, propose /
    apply / cancel_booking, show-up kit of 4 pending drafts, delivery_text). db.decide books on approval of kind 'calendar-book';
    spend_guard.owner_only_kind covers it; routes GET /api/calendar/port and POST /api/queue/{id}/cancel-booking; Queue.tsx shows the
    calendar in use, DEMO badge, booking state and an owner-only Cancel. agents/common.next_slots, outreach_loop, goals._slots and
    voice_agent._slots all read the port; no "placeholder" slot source is left. tests/test_calendar_port.py (17).
  - W1.8 no-placeholder gate: scripts/gate_no_placeholder.py + scripts/gate_no_placeholder_allow.txt (38 entries, each with a reason)
    + tests/test_gate_no_placeholder.py (14). PASS on the tree.
  - W1.2 (contract only): operator_ai/review_contract.py (ReviewResult, validate, check) + tests/test_review_contract.py (25, a golden
    fixture per asset type). NOT yet done: making reviewer / deep_review / funnel_qa / critique / coaching / diagnostic / call_review
    return a ReviewResult.
  - W1.3 (module only): operator_ai/loom_review.py (URL -> asks for the recording, never fetches; upload or transcript -> timestamped
    fixes; plain-words errors) + tests/test_loom_review.py (7). NOT yet done: wiring into chat / uploads, the local STT hook
    (voice_agent.STT has no transcribe_bytes yet), and removing the yt-dlp Loom pull in video_links.py (conflicts with "never scrape Loom").
- Gate (alone.sh, clean env, 133 related files): 130 test files run. Reds caused by this work: 2, both fixed and re-run green (test_outgoing_paths: see Tests corrected; test_demo_split owner-GET marker: /api/calendar/port now says 'practice', not a demo flag). All other reds are baseline: dr_gaps x11, grokparity2 publish, parity_v5 x2, readiness_candidate, robustness TIMEOUT600, acceptance_b S9 (red in earlier baselines), and autonomy_acceptance webinar '24h before' (red on the untouched 67849aa4 worktree too).
- W0 baseline: a fresh run of all 641 files at 67849aa4 (worktree ../wt_100base, lists ../base100_part00 / 01, output
  ../base100_out00.txt / 01) was PAUSED at 48 files because it starved the gate. Reds so far: test_grokparity2::test_publish_validation
  (known, Windows path) and test_A02_board_pack_view_free_generate_priced::test_get_is_free_instant_and_never_calls_the_model (new:
  check alone, may be load). Resume it with the files not yet in the output. Remove ../wt_100base when done (`git worktree remove`).
- Allow-list note: "Coming soon" wording for connections waiting on Google / TikTok external review is allow-listed as an excluded
  seam; W3 is to rename that state ("Needs developer app" / "Needs <X> set up by the owner").
- Open for Ramsey / Junior: (1) rule 5 bans "MBang" in member-facing text but the customer brand is "MBang AI": which wins at the name
  gate? (2) the v4 master deploy vs the file's "no deploys". (3) carried over: voice_clone.py vs "no cloned voice".
- I overwrote ../t1.sh (a scratch helper outside the repo from an earlier session) with a new fast-loop runner without reading it first.
- Tests corrected: tests/test_outgoing_paths.py::test_direct_senders_only_called_from_approval_hooks (calendar_port.py added to the
  allowed .create_event callers, plus new assertions that its Google path checks the approved item before creating anything). The red
  it raised was real: the port's book() could reach a live calendar with no approval check; live adapters now refuse without one.
  Tests deleted: none.

# Handoff (current): session 8, REBUILD_MASTER v4 step 2 blockers (2026-11-25, Europe/London = GMT)

- Queue: CLAUDE_REBUILD_MASTER_v4_20261125.md (uncommitted; saved to docs/launch/_private/, now in .gitignore). Start check 05:48 GMT:
  /health 2a0f1ff1 (= origin/master), /readyz 200, /ready 200 (3.2 s cold). No half-done item. Skipped as live/verified: AG-1,
  AG-10a, AG-16, AG-17, AG-19, AG-31, AG-32, AG-36, P0-02/AG-33, P0-03 receipt (PART 0.4 list).
- NOT DEPLOYED: v4 says deploy only 00:00-06:00 London (P0-10 owner decision); the work was gated after 06:00, so it is on
  windows-local-setup only (CI runs; Render deploys master). Next session deploys it in the window first (RESUME_AP session 8).
- B1 P0-01: live saved the go-ahead reply without its "That's already done" opening (the whole-reply pass dedupes stock phrases), so
  the next go-ahead saw no deliverables and rebuilt. Now the reply's meta has goahead_ref + deliverables_ref; the look-back reads meta.
  Test test_B1_six_goaheads_one_build (6 go-aheads through run_turn, opening line stripped as on live).
- B2 SW-1: FAIL_LIMIT_USER default 8 (was 100): 8 fails per username, any IP, then 429 + Retry-After. Lock message no longer says
  "this device". The log prints once per worker which header gave client_ip ("client_ip source: ...") — check Render logs.
- B3 P0-07: /ready, /readyz, /api/health serve the cache at any age; a refresh stuck > 60 s no longer blocks the next; caches warm
  at boot on Render. B4 SW-2: all-blocked tool steps (status blocked/needs_fix/not_connected) cost 0; Google Ads asks for the link.
- B5 AG-30: script asks ("30-second video ad script") go to methodlab ad_script (new cold_30 kind), never creative render.
- N-5 quote ignores email domains; N-7 ledger "Build: <deliverable title>"; N-8 rules out only words after the negation, names the
  dropped step; N-9 practice webhook token under practice_verify_token (older vaults read the same way), member field Not set.
- Tests corrected (asserted replaced behaviour): test_SW1 other-visitor case, test_agentic_fixes room test, test_launch_final_security
  F-014 test + message, test_ship_fixes_20261115 ip_a/ip_b (all B2); test_connection_lifecycle fields_set, test_chain_e2e token (N-9).
- Gate: B group 194 related files alone + N group 72, clean env. Reds all baseline: audit_fixes2 x2 (Windows chmod, no flock),
  grokparity2 publish, parity_v5 x2, readiness_candidate, watchdog_policy x2 (N-1), dr_gaps x11. Secret scan 0. Lint equal to base.
- Signed-in live checks: UNTESTED (not deployed; no QA login). Owner: P0-10 still open (deploy window until storage moves).

- Queue: CLAUDE_ONE_PROMPT_20261125.md (uncommitted). Start check: /health d15112ae, /readyz 200, /ready 200 (3.2 s cold), no half-done
  item in the tree. Skipped as already live: AG-1, AG-10a, AG-16, AG-17, AG-19 charging, AG-31, P0-05 (verified by the verifier).
- Push 1 (96b80820, rollback/d15112ae-20261125-0140, live 01:51 GMT): SW-1. Cause: on Render the edge does not always pass
  CF-Connecting-IP, so client_ip fell to the last X-Forwarded-For hop (the edge, different per request) and the pair lock never filled.
  client_ip now trusts True-Client-IP after CF-Connecting-IP (Render only); login_fails.db read/write errors go to ops_alerts.
  LT-62 PASS on live (throwaway username qa-test-sw1-*, 8x401 then 429, Retry-After 897).
- Push 2 (7d4eadd4, rollback/96b80820-20261125-0155, live 02:06 GMT after ~2 min of 502 = P0-10): P0-02 + P0-03 receipt.
  chat_quote names the render (cap + ad copy + render) for a picture/video ask and 2 browser minutes for a site/profile ask; the turn's
  charge box carries that quote (usage.turn_budget); a render past it is not started and its price is said (0 charged); browser holds
  are capped to what is left; the chat part is charged at most what side spends left; a render is on the turn receipt at once and
  creative_jobs.reconcile_turn moves the receipt to the job's real cost. Signed-in live check: UNTESTED (no QA member login).
- Gate reds this session, all equal at d15112ae (wt_d151) or flaky and green on rerun: audit_fixes2 x2 (0o600 on Windows, backup
  catch-up), watchdog_policy x2 (N-1), robustness timeout (N-1), acceptance_b S9 + S11, creative_gate, grokparity2 publish,
  acceptance_a (S4 at base / S5 at head, both pass on rerun), cm_add_c87_ub u02 (red at base, green on rerun).
- Push 3 (26afd53e, rollback/7d4eadd4-20261125-0451, live 05:01:11 GMT; 502 04:59:30-05:01:11): SW-2 (a reply ending at a connect
  state or pre-flight block costs 0, label "Not connected or blocked, so nothing ran: not charged"), P0-01 completion (every plain
  go-ahead phrasing, also after an earlier "already done" reply; no bold in that reply), P0-07 (/ready, /readyz, /api/health
  stale-while-revalidate, refresh in a background thread in the caller's context, 60 s hard limit; stale leader still checked on
  every /ready). Live: /ready 0.22-0.27 s, /readyz 0.12 s after 20 s gaps (PASS on live); /api/health first call after boot 3.6 s,
  then 0.2 s. SW-2 / P0-01 signed-in checks UNTESTED (no QA member login).
- Owner item (P0-10): Render can't do zero-downtime deploys for a service with a persistent disk; every deploy has ~100 s of 502.
  Options: deploy at quiet hours and accept the window, or move state off the disk. Code can shorten boot, not remove the gap.
- Open from PART 1: P0-08 + the card-aware go-ahead, P0-09, P0-11, N-1, then P1 with SW-3..SW-12. P0-02 not covered yet: the
  upload-analysis charge on a photo upload turn, and research run as a usage.billed action (its own quote): check on live.
- Tests corrected: none.

# Handoff: session 6, LAUNCH_MASTER P0a + P0b (2026-11-24)

- Queue: CLAUDE_LAUNCH_MASTER_20261124.md (repo root, uncommitted) is the one queue (P0 -> P6, section 7 push plan). Its PART Z
  (= 08_partZ.md, SW-1..SW-22, LT-61..LT-69) goes after P0 and before P2 (i.e. alongside P1). Not started: SW-1 is the blocker to do first
  after P0 (login throttle: 14 wrong passwords, no 429 on live; check buyer.client_ip behind the proxy + the swallowed login_fails.db write).
- Push 1 (45065aba, rollback/c7d44aec-20261124-2318): P0-01 (go-ahead after a copy build returns its links at 0; _already_built reads the
  chat's last finished assistant turn's deliverables) + P0-05 (no-charge label names the reason; "credit cap" stop only when something
  chargeable ran). Live 23:29 GMT.
- Push 2 (3c3b5076, rollback/45065aba-20261124-2329): P0-03 export part (history.csv shows a hold as debit / given back / in progress),
  P0-04 (copy credits from the job's own charge box), P0-06 (/ready cache served only while the worker source is fresh).
- Tests corrected: test_addendum_g_agent::test_credit_cap_and_step_cap_stop_the_loop asserted "credit cap" on a turn where every step
  failed (0 charged); now asserts "nothing was charged" there and "credit cap" when a step succeeded (AG-39).
- Open from P0: P0-02 (turn cap must cover render/upload holds, or the quote names each tool cost; the receipt for background renders),
  P0-03 receipt part (meta.credits for renders that finish after the turn), P0-07 (cold /ready 5.1 s on live after this deploy),
  P0-08, P0-09, P0-10 (switchover: ~1.5 min of no answer 23:27:25-23:28:58), P0-11, P0-12 watch.
- Gate reds this session were all baseline: creative_gate, grokparity2 publish, acceptance_b S11 (order), audit_fixes2 x2, readiness_candidate.
- Not checked live (no QA member login): every signed-in chat/ledger flow in P0-01/03/04/05.

# Handoff (current): session 5, push 2: corrections C-08..C-24 + DFY A1a + A2 trust fixes (2026-11-24)

- Commits: C-18/C-20/C-21, C-14/C-16/C-22, C-08/C-09/C-11/C-19 (+ hook variant), C-23 (f140 public routes), C-01 (owner grant health line
  GET /api/owner/credit-grants/health + RUNBOOK "Launch credits for new members"), C-12 (chat page builds = priced funnel_build /
  webinar_build, quoted first), C-24 (/readyz + /api/health async, cached), DFY A1a (AG-1, AG-19, AG-26, AG-27, AG-10 parallel posts),
  DFY A2 AG-16 (empty message 400) + AG-17 (low-balance warning is an in-app notice, not an approval draft), DFY A1b AG-10 (a bare
  go-ahead after a finished build in the same chat returns its link, no rebuild, 0 credits), A2 AG-31 (onboarding numbers + no stock tone).
- AG-32 decision: the five routes are member-scoped by design (owner/personality and owner/connections read the member's own workspace
  values via CLIENT_ALLOW; owner/judgement reads the member's own Autopilot rules (L-09); ops/retention/onboarding-sequence and
  ops/sop/workflows are member features, Depends(MEMBER)). No secrets or platform data. Left as is.
- Tests corrected (assert replaced behaviour): test_L01_control_free_at_zero (C-03: a vague goal from identity_q.is_free_text must return
  200 at 0 credits; every other text still 402), test_launch_final_section_a (lines 24/28/29) and test_ship_fixes_20261115 (line 185):
  C-21 wording "isn't available ... Nothing was charged" replaces "coming soon".
- Corrections status: C-01..C-24 done except C-13 (landing numbers = DFY A2 / MASTER_FINAL P-09, done there) and C-25 (Junior: legal).
  C-23 demo_split + CSP: pass alone at every commit here; load-only reds, in NEXT_PASS.
- DFY status: A1a + A1b AG-10 rebuild shipped. Open from A1: creative_jobs per-job copy credits (NEXT_PASS); AG-13 0-credit path rides
  with P-08 checkout test mode in A2. A2 open: PART 4 4c..4f (P-04..P-12), AG-9, NEW-56, NEW-16, NEW-45. AG-16/17/31/32 done.
- Not tested on live (no QA member login, no owner login): every signed-in chat flow in this push (C-02/C-03/C-11/C-12, AG-1/AG-19 on a
  real failed browse), email HTML rendering, OAuth callbacks, full funnel/webinar builds, images/video, owner console, paid checkout.
- Junior/owner actions (unchanged): publish pb-2026-11-23a; create the launch grant (RUNBOOK click path; the health line says when a
  new member is covered); legal pages (C-25).

# Handoff: session 5, corrections group C1 + C-02 (2026-11-24)

- Pushed 6c4136ca + ec11aa21 (+ this docs commit): CLAUDE_CORRECTIONS_3a6585c7 / _1181be36 items C-02..C-07, C-10, C-15 (B-2 chat price =
  quote cap, vague goal asks one free question, no "AI unavailable" text, /ready signed in, member data kept, board-pack single-flight,
  identity fixed answer, no mock labels in member JSON). Rollback tag rollback/1181be36-20261124-1820.
- Tests corrected: test_L02_no_fallback_outbound (`"runs": 0`: an outbound run that the filter blocks reports 0 runs). test_L01 conflicts
  with C-03 (a vague goal is now free at 0 credits); its correction ships in the next push (94bb3ee0).
- Gate (603 files, 6 parallel, wt at ec11aa21): every red is either in the session-4 baseline, red at 3bd166dd too (dr_gaps 11, creative_gate,
  image_includes_evals 2, p9_item21 runner/fixture in image, parity_v5 2, readiness_candidate, release_prep runbook migrations), load-only
  (A02, honesty1, acceptance_a, release_prep hydrated store: pass alone), or fixed in the next push (L01, f140 /subprocessors).
- Stacked and gated next: C-18/C-20/C-21, C-14/C-16/C-22, C-08/C-09/C-11/C-19, C-23, C-01 (owner grant health line + RUNBOOK click).
- C-13 (landing numbers) = DFY A2 / MASTER_FINAL P-09: done there, not twice. C-12 (chat build price from the book), C-24 (speed) open.

# Handoff: session 4 end (2026-11-23, ~80% context)

- Live 1181be36: push H + 1a (3a6585c7) and PART 4 groups 4a+4b. Rollback tags rollback/062cbe0b-20261123-1745, rollback/3a6585c7-20261123-1829.
  Live checks: /health sha, /readyz 200 (5/5), /ready 200, live_lockdown_check 0 GAPs, /api/owner/credit-grants/templates 401 signed out.
- Owner actions now possible (Junior / verifier, NOT Claude): publish pb-2026-11-23a from the owner price-book screen; create the
  "Free monthly allowance" grant from Credits > Launch credits (template button; confirm shows worst-case USD a month).
- Note: until pb-2026-11-23a is published, the live book is still pb-2026-11-11c (open sign-up 200, warnings 25/10, no included coaching).
- Where to resume: docs/launch/RESUME_AP.md (next = PART 4 group 4c).

# Handoff: push H + 1a gate (2026-11-23, session 4)

- Gate: the 63 files red in the parallel run were rerun alone at 07413b60 (600 s each, ../alone_07413b60.txt): 35 still red. Those 35 alone
  at 062cbe0b (../alone_base_062cbe0b.txt): 21 failing tests were head-only, all from L-07/L-08/L-09; everything else is equal at base
  (baseline: cm_add_c87_ub u02, db_conn_cache, demo_split owner markers, grokparity2 publish, f140 /subprocessors, launch_final_security
  CSP on "/", live_proof, parity_v5 (2), release_prep (2), uploads_scan, v1 backup, watchdog (2), web_a11y bundles, acceptance_b S9,
  audit_fixes2 (2), backup_restore; test_robustness times out at 600 s at both).
- Code fix: L-09's 200 "honest note" aliases for platform-owner console routes (/api/owner/brief, /api/owner/command/log, /api/owner/members,
  /api/live/accountability, /api/live/onboarding, /api/evals, /api/beyond/links) are removed: members get the server-side 403 again (security
  tests require it). The web never asks for them in a member workspace (runtime guards). /api/autopilot/rules/{id}/reset added to
  live_ops.DEV_REVIEWED_ALLOWED.
- Tests corrected (asserted replaced behaviour or followed a redirect): test_L09_member_ui_no_403 (owner-only calls must have their runtime
  guard in source and still get 401/403/404 from the server), test_L07 (does not follow an /api/* redirect into the web bundle),
  test_ship_fixes_20261115 voice status (L-09: GET 200 "not available", start 403), test_agent_meta + test_meta_run_ads (L-07: member card
  in plain words; platform owner still gets env names), test_connect_security + test_connection_lifecycle (run with connect.* switched
  visible: they test plumbing for when unhidden), test_api_exec (L-08: google_ads card not listed to a member; area endpoint still gives
  the setup card). test_L41 unused import removed.

# Handoff: MASTER_FINAL on top of 062cbe0b (2026-11-23, session 3)

- Queue: CLAUDE_MASTER_FINAL_20261123.md replaces LAUNCH_TODAY, FULL_AUTONOMY v1/v2 and MASTER_ALL (MASTER_FINAL wins where they overlap).
  Summary in my words: five stages in strict order (1 launch blockers incl. sign-up F-1..F-5 and PART 4 pricing; 2 webinar/ad quality
  rebuild + majors; 3 minors; 4 full autonomy; 5 final proof), one bounded pass per stage, new findings go to docs/launch/NEXT_PASS.md,
  fix-or-hide for every member feature, full-suite no-regression gate and live smoke after every push.
- Stage 1 push group 1a (F-1..F-5): PASS in code at ef79a1fd, not pushed. F-1: absolute https mail links on the canonical host
  (config.CANONICAL_PUBLIC_URL), real anchors, real sends refused without an https base. F-2 not reproduced. F-3 FormData submit + exact
  server storage (over-length refused). F-4 step labels. F-5 mail_hint.
- Tests corrected this session (they asserted replaced behaviour or lacked a precondition): test_signup_mail_provider fixture and
  test_launch_readiness "everything set" now set OPERATOR_PUBLIC_URL=https://mbangai.com (F-1); test_master_final_platform_b3 voice test
  follows L-09 (GET 200 not available; start/turn 403).
- Push H (L-01..L-09 + L-41 grant) still unpushed; gate in progress. Where to resume: docs/launch/RESUME_AP.md.

# Handoff (current): LAUNCH_TODAY on top of 062cbe0b (2026-11-23)

- Live: 062cbe0b (push G). Queue now: CLAUDE_LAUNCH_TODAY_062cbe0b_20261123.md (top priority, Tier 1 -> 2 -> 3), then
  CLAUDE_FULL_AUTONOMY_v2_20261123.md (replaces the old 062cbe0b file, ignore that one; only what LAUNCH_TODAY didn't cover), then CLAUDE_MASTER_ALL_e2faa77a_20261123.md where it stopped
  (Step 1 after NEW-14; NEW-15 = L-01, NEW-13 = L-03, NEW-17 = L-02, NEW-10 = L-06 are covered by LAUNCH_TODAY, so skip them there).
- FULL_AUTONOMY Part A maps one-to-one onto LAUNCH_TODAY L items (A-01 = L-01, A-02 = L-03, A-03 = L-06, A-04 = L-02, A-05 = L-04, A-06 = L-07,
  A-07 = L-08, A-08 = L-09, A-09 = L-34, A-10/A-11 = L-32, A-12 = L-33, A-13 = L-35, A-14 = L-40, A-16 = L-31). Do Part A only where LAUNCH_TODAY
  left something open; A-15 (standing approval for sends) is not in LAUNCH_TODAY.
- A second session ("CLAUDE_FULL_AUTONOMY task queue") wrote A-01 and A-02 into this checkout earlier on 23 Nov; it is idle. Its work was verified
  and committed here (L-01, L-03). One writer only from here on.

## Done in this checkout (committed, not yet pushed unless the push log below says so)
| Item | Status | Tests |
|---|---|---|
| L-01 controls free at 0 (chat, coach box, /api/mbang/ask; status reads free) | PASS in code | test_L01_control_free_at_zero, test_A01_* |
| L-02 no fallback text in deliverables / queue; never-contacted follow-up refused; old rows quarantined + refunded at startup | PASS in code | test_L02_no_fallback_outbound |
| L-41 option B launch credit grants (owner-only, registry data, no env flip) | PASS in code; Junior picks A/B | test_L41_credit_grants |
| L-03 board pack GET free, POST generate priced once | PASS in code | test_A02_board_pack_view_free_generate_priced |
| L-04 charge <= shown cap; question-back turns free; Credits shows the chat cap | PASS in code | test_L04_charge_le_shown |
| L-05 Studio outreach = followup_message kind/price | PASS in code | test_L05_studio_outreach_kind |
| L-06 / L-31 jobs only for areas named to run; only visible types; no blocked jobs left (needs "Connect Meta") | PASS in code | test_L06_no_unrequested_jobs, lb09 tests (corrected) |
| L-07 member surface clean: member_surface.py middleware (member workspaces only) + source fixes (coach plan steps, ledger "Not charged: balance was empty", /api/config without model state, Workspace/Console copy, AI error text without provider name, no OPERATOR_VIKTOR_WIPE flag) | PASS in code | test_L07_member_surface_clean (every member GET route) |
| L-08 connections: old Meta Ads link 303s to Meta sign-in; /api/oauth/callback/meta works; Google, Calendly, HighLevel, TikTok hidden from members (member_features connect.*) so never listed, start = plain 404; members see only connected / available | PASS in code; live check owed | test_L08_oauth_visible_ones_work |
| L-09 no 403 boxes: /api/video-links, /api/sending, /api/autopilot in CLIENT_ALLOW; /api/autopilot/rules (own workspace) replaces /api/owner/judgement in AutopilotRules; /api/voice/agent answers 200 "not available yet"; owner-console GETs a member UI may ask for answer the honest note (200) | PASS in code | test_L09_member_ui_no_403 (calls generated from member-reachable web views) |

Tests corrected for L-07/L-08 (they asserted what the spec replaces): test_oauth_connect (env names now checked owner-side via oc.missing, and
never in a member body), test_api_meta status card (no env names to a member), test_credits (ledger wording), test_phase4_connectors and
test_launch_final_a4_connectors (member start of a hidden/rejected provider is a 404 "not offered", not 409 "coming soon"; the Calendly flow test
now switches Calendly visible first), test_launch_day_audit (hidden Sheets row not listed), test_addendum_g_data_a11y (Google start = 404 for members).

L-08 redirect URIs for Junior (unchanged at the providers; the unified pattern also works): Meta https://mbangai.com/api/assistant/meta/oauth/callback
(and now /api/oauth/callback/meta), every other provider https://mbangai.com/api/oauth/callback/<provider> or the pretty /oauth/<slug>/callback already
registered. Old paths were NOT turned into redirects: the token exchange must send the same redirect_uri the provider has on file, so moving them needs
Junior to register the new URI first. To unhide a connector: set FEATURES["connect.<p>"]["visible"] = True in operator_ai/member_features.py once its
start + callback pass on live with a test user.

acceptance_b: one scenario fails in a full-file run (Scenario 9 at e963a498, Scenario 11 now), and each passes when run alone, at 062cbe0b too:
order-dependent, see the base full-file run in AGENT_LOG.

Tests corrected because they asserted the wrong behaviour: test_master_f630_lb09_autopilot_start.py and test_master_f630_lb09_onboarding_start.py
(asserted ads + outreach + funnel blocked jobs); test_A01 negative list no longer lists "is autopilot running?" (now a free status read).

## Hidden at launch (operator_ai/member_features.py) and what unhides each
- Autopilot funnel, outreach, organic jobs: their readers (FULL_AUTONOMY A-10). Webinar job: reader proven on live. Standing spend: Junior (d4).

## Junior decisions still open
- L-41: option A (Stripe live, needs MBang's Stripe activation) and/or B (create a grant on the owner Credits screen; suggested 3,000 for new members,
  30 days). Grant label says "Launch credits: N (until date)": the member-output scrub replaces the brand name, so "from MBang" was dropped.
- Billing v1 vs v2: grant expiry is enforced only on billing v2 (lots). If production is still v1, a grant does not expire by itself.

## Gate notes (this machine)
- No pytest-xdist; the full suite runs one process per file (scratchpad gate.sh) in a separate worktree (C:/Users/ramse/mbangai/wt_gate).
- Set PYTHONUTF8=1 (as run_local.ps1 does); without it test_coaching and test_fix4_answers fail on Windows encoding, not on code.

---

# Handoff (current): push E on top of e2faa77a (2026-11-23)

- Live: 06d39be6 (push E). Base sha for push F: 06d39be6. Rollback tags: pre-all-e2faa77a (push E), pre-all-06d39be6 (push F).
- Push F = MASTER_ALL Step 0 JI gaps: JI-04 scheduled refresh of Suggested leads (ops_worker, 0 credits, no sends), JI-05 rule values read by the brain
  (spike, max step, pause standing, read-back tolerance), JI-06 analytics prune on the schedule, JI-07 Settings tick-box consent, JI-09/JI-10 checks.
  JI-05 values with no code path yet (vsl/funnel/outreach/email/sms/crm/acct/retry/ads.g) are read when their AP connectors are built (Step 8).
- Push E = JI batch JI-01..11 + WIRING_TEST_ACCOUNTS sections 2/3 + LB-07 part 2 (reserved credits, research-goal estimate and hold cap).
- Queue from now on: CLAUDE_MASTER_ALL_e2faa77a_20261123.md (replaces the old queue; it wins where it overlaps).
  - WHERE I STOPPED IN MASTER_ALL: Step 0 done (push F). Step 1: NEW-08, NEW-09 (parts 1-3), NEW-14 done and tested, UNCOMMITTED = push G. Next: NEW-15, NEW-13, NEW-17, NEW-10, then Step 2.
  - Prepared, not pushed: tests/test_AP08_meta_reader.py (RED at e2faa77a, 4 failed) + scratchpad patch p_ap08.py (MASTER_ALL Step 8 AP-08).
- Session lock: .claude_session.lock (untracked) while this session writes.

---

# Handoff: corrections, autopilot and master files, plus the JI batch (2026-11-23)

The session "Corrections and master file deployment" owns `operator-ai`. Ramsey's answers, in his own words: "This one owns it", "This session", "This session does it". The "Junior items prompt tasks" session has stopped and must not write here. One writer only.

## Live
- `origin/master` = `e2faa77a` (push D). `/health` shows that sha and `/readyz` returns 200.
- Rollback tags:
  - `pre-ap-de654c37`: the base for push D.
  - `pre-master-f630-20261123c` = d108d5db: the base for push C.
- **Push C (`de654c37`):**
  - Corrections d108d5db 1–7.
  - LB-08: PARTIAL (only ads "creative" drafts use the real builder, `ad_pack.save`).
  - LB-09: PASS in code (chat, the Start card and onboarding).
  - `test_acceptance_b` thread-join fixture.
- **Push D (`e2faa77a`):**
  - AP-20: per-day Meta insights and `derived()`.
  - AP-04 (part): real Meta warnings.
  - AP-19: webinar reader fix.
  - AP-07: stop one job, pause / resume / stop all, chat controls.

## Where I stopped in each file
- **CLAUDE_CORRECTIONS_d108d5db.md:** done (push C).
- **CLAUDE_AUTOPILOT_TRAINING_d108d5db.md:**
  - Done:
    - §1: done (= LB-08 partial, LB-09).
    - §2: AP-07 done; AP-04 part done; AP-01/02/03/05/06 not checked line by line.
    - §3.0 AP-20: done for Meta.
    - AP-19: only the `get` → `load` bug is fixed.
  - Next:
    - §3.1, from AP-08 (the rest of Meta: `learning_stage_info`, `ad_review_feedback`, `/copies`), then AP-09 Google and AP-10 TikTok (neither exists), then AP-11 to AP-18.
    - §3.2: `NOT_BUILT` must become `{}`.
      - funnel: needs `funnel_events` (AP-17). Coordinate with JI-06 analytics (`operator_ai/analytics.py`).
      - outreach: inbox connector / GHL.
      - organic: IG insights.
    - §4 onward.
  - Point 6 of AP-20 (results from the CRM and calendar, joined by UTM or ad id) is LEFT.
- **CLAUDE_MASTER_COMPLETE_f630ce8f.md:** not resumed since push B. Next:
  1. The rest of LB-07: the "Reserved" display, and the research-goal hold ≤ the estimate.
  2. §3.B LB-10.
  3. LB-05 and onward.
  - LB-08 builders still left: show-up reminders, openers, posts, titles, page versions. There's an xfail(strict) test for these in `tests/test_master_f630_lb08_real_builders.py`.

## JI batch (CLAUDE_JUNIOR_ITEMS_PROMPT.md, untracked: never commit it)
JI-01 to JI-11 are applied in the working tree and **uncommitted**. All 11 `tests/test_ji*.py` files pass.

Files touched:
- operator_ai: legal, lead_search, goals, lead_followups, app, api_member_areas, operator_brain (`is_spike`), public_edge, agent_ops, footage_import, oauth_connect, readiness, member_sender, launch_readiness, mfa, office, review_input.
- New modules: `analytics.py`, `judgement.py`, `judgement_defaults.py`, `video_links.py`.
- Other: docs/*, `requirements.lock` (+yt-dlp==2026.10.26), `tests/conftest.py` (autouse `readiness.DNS` fake and a default `SENDGRID_EVENT_PUBLIC_KEY`), web (`Leads.tsx`, `OwnerCredits.tsx`, `MetaCards.tsx`, `Autopilot.tsx` with the `AutopilotRules` mount, `AutopilotRules.tsx`, `SiteVisits.tsx`).

**Related-suite failures to fix before pushing.** Only 44 of the 122 files in listrel.txt have run. The logs are in `C:\Users\ramse\AppData\Local\Temp\claude\5edb371b5aa68e97\22652353-4fa5-4a79-a9d1-234873316145\scratchpad\runrel\`. Failure counts per file:

| Test file | Failed |
|---|---|
| build_d1_platform_send | 16 |
| corrections_d108_new06_goal_leads | 2 |
| corrections_d108_new07_optout_wired | 1 |
| addendum_g data_a11y | 3 |
| addendum_g sales | 1 |
| addendum_g security_ops | 1 |
| autonomy_acceptance | 1 |
| acceptance_a | 1 |
| acceptance_b | 1 |
| cm_add_c87_push3 | 1 |
| ent_multiprocess | 1 |

Causes found so far, both from the new safe defaults, which are correct and stay:
- **JI-10 (platform mail is BLOCKED until ready).** `build_d1_platform_send` gets "Sending from MBang AI isn't set up on this server yet". `readiness.platform_mail_domain` needs:
  - `MS.KEY_ENV`;
  - DKIM s1/s2 CNAMEs and return-path for the *sender* domain;
  - `SENDGRID_EVENT_PUBLIC_KEY`;
  - `MS.OWNER_FLAG`.

  That test uses the sender `hello@mail.example-platform.co.uk`, so the conftest DNS fake probably doesn't answer for that domain. Fix the test fixtures so the preconditions hold (key env, DNS records for its domain). Don't loosen the gate.
- **JI-04 (found leads are only "suggested" until approved; `lead_search.auto_add()` defaults to False).** new06 and new07 expect inserted leads. In those tests, either `monkeypatch.setattr(lead_search, "auto_add", lambda: True)` (the goal path) or approve the suggested lead (end to end). No assertion is loosened.
- The other failures haven't been triaged. Read each log first.

**Incomplete or weaker than spec.** As reported by the JI session; check before logging:
- **JI-04:**
  - There is no scheduled lead refresh, so the "refresh inserts suggested" requirement is covered only by a static test.
  - Not every brain or Autopilot query is checked for excluding `status='suggested'`. Only `goals.tool_openers`, `lead_followups.open_leads` and `/api/leads` exclude it.
- **JI-05:** only `is_spike` (`ap.j.spike`) reads a value. The other 19 are stored and editable but nothing reads them. They are defaults pending Junior (NJ-AP-10).
- **JI-06:** the daily salt is in memory, so a restart splits that day's unique counts. Check that the 24 h hash drop and the 13-month prune actually run on a schedule.
- **JI-07:** consent is chat-only, with no UI checkbox. PARTIAL.
- **JI-09:** `docs/APP_REVIEW/META.md` isn't checked.
- **JI-10:** check that the item renders on the owner readiness screen.
- **JI-01:** delete the no-op line `rep(...) if ... else None` near `_processors` in `legal.py`.

**To ship the JI batch:**
1. Fix the failures above.
2. Run the rest of listrel.txt one file per process: 600 s cap, `PYTHONUTF8=1`, `.venv/Scripts/python.exe`. Kill any task that runs over 30 minutes.
3. `npm run verify`.
4. `scripts/secret_scan.py --cached` must report 0 findings.
5. ruff F821,F823,F811,E9,B006: the baseline is 8.
6. Tag `pre-ji-e2faa77a`.
7. Write one AGENT_LOG entry by JI id, with the red lines from `ji_red.txt` in the JI scratchpad.
8. Stage specific files only. Never stage: the prompt files, `C/`, the `views/current` deletion, or `data/knowledge_store`.
9. Push `HEAD:master` (fast-forward).
10. Wait up to 15 minutes for `/health` to show the new sha and `/readyz` to return 200.

## Windows notes
- Write LF only, with binary IO, and check for `\r\n`. Bash heredocs turn `\b` into the byte 0x08, so write patch scripts with the Write tool.
- Never use `git stash`.
- A scratch worktree `wt_head` is still registered and locked. Windows wouldn't delete it; leave it.
- `test_fix3_funnel` and `test_fix4_answers` fail on Windows cp1252 unless you run with `PYTHONUTF8=1`. They pass on Linux.

## Junior-only (not done, not for Claude)
- NJ-1, NJ-2, NJ-d4, NJ-4, NJ-25/26, NJ-R1, NJ-LIA.
- NJ-AP-1 to NJ-AP-4: test accounts (Meta BM test ad account, IG/FB test page, GHL sub-account, Google + Calendly).
- NJ-AP-10: approve the JI-05 judgement defaults.
- The `STANDING_SPEND` d4 switch.
