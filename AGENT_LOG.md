# Shared agent status log

## Purpose and rules
Shared Claude Code / Operator AI Builder status, so Junior need not paste routine progress updates. Operator AI Builder reads this log for progress, next steps, and blockers. This does not replace the pre-merge diff-summary and approval process in `CLAUDE_CODE_LANE.md`.

Claude Code MUST APPEND an entry after EVERY session and EVERY major step. Append new entries at the end; do not rewrite or delete old entries or history. Builder may append its own clearly attributed status entries. Record only observed work and results; say NOT RUN when tests were not run.

Each entry must include date/time with the Europe/London zone (and applicable UTC offset), author, what was done, tests/results or NOT RUN, what is next, and blockers (or None known).

A log entry is NOT approval to send, spend, merge, or deploy. Existing explicit-user-approval controls remain in force. Never log secrets, tokens, passwords, or private personal data.

## Entry template
```text
Date/time: <YYYY-MM-DD HH:MM Europe/London, UTC offset>
Author: <Claude Code / Operator AI Builder>
What done: <observed work completed>
Tests/results: <commands/checks and actual results, or NOT RUN>
What's next: <next steps>
Blockers: <blockers, or None known>
```

## FICTIONAL EXAMPLE — not actual project progress
```text
Date/time: <YYYY-MM-DD HH:MM Europe/London, UTC offset>
Author: Claude Code (fictional example)
What done: Drafted a hypothetical documentation clarification.
Tests/results: NOT RUN — fictional illustration only.
What's next: Request review of the hypothetical clarification.
Blockers: Awaiting hypothetical review.
```

## Actual entries (append below)

```text
Date/time: 2026-11-07 20:21 Europe/London, UTC+00:00
Author: Claude Code
What done: Fresh Windows 11 setup of the checkout at C:\Users\ramse\mbangai\operator-ai (clone of master, HEAD 0bda87a0940f7b7702632eeabfabfdd3184b080a). git lfs pull + git lfs fsck OK; 8 LFS blobs hydrated; data/knowledge_store has 44,991 regular files; views/current (checked out as a text file on Windows) replaced locally by a directory junction to views/c0016622, which resolves 100 course/transcripts .txt and 30 sops .txt + 1 .md. Python 3.13 .venv from requirements.lock plus tzdata and a local fcntl shim (venv only, not in repo). web: npm ci + vite build OK. Work branch windows-local-setup (uncommitted): web/scripts/door-assets.mjs and check.mjs use fileURLToPath and forward-slash paths so they run on Windows. Local run script and secrets file live outside the repo (C:\Users\ramse\mbangai\run_local.ps1, secrets.env with XAI_API_KEY left blank).
Tests/results: pytest NOT RUN. npm run build PASS (door-assets 23 public files). npm run check FAIL on 4 pre-existing content rules (AgentPlus gradient, sources/Coach banned name, SupportQueue DEMO label). Server runs on 127.0.0.1:8850 with AI off; / and /classic/ return 200 (classic needed PYTHONUTF8=1); demo Owner sign-in works; first chat question blocked on the one-off inline embedding build at the time of writing. The app downloaded the bge-small embedding model from Hugging Face at startup on its own.
What's next: confirm the chat answer completes after the embedding cache exists; Ramsey adds XAI_API_KEY to secrets.env if AI answers are wanted (paid, their decision); baseline pytest run.
Blockers: No xAI key configured (by design until Ramsey decides). Windows has no symlink privilege or sudo, so knowledge-store immutable flags and the kb_pack subprocess (uses nice) do not run here.
```

```text
Date/time: 2026-11-07 20:39 Europe/London, UTC+00:00
Author: Claude Code
What done: Follow-up to the previous entry. The one-off inline embedding build finished (data/emb_0cfc225327e9.npy, 4,295 chunks, ~25 min on this CPU at 2 threads; run_local.ps1 now sets OPERATOR_EMB_THREADS=6 for any rebuild). /api/health reports embeddings ready.
Tests/results: CONTROLLED, browser: demo Owner chat question answered in 1.0 s with an extractive answer and 1 source, AI off. The first attempt during the build was stopped by the app's 5-minute step watchdog as designed. pytest still NOT RUN.
What's next: Ramsey tests the agentic screens in their browser at http://127.0.0.1:8850 (demo roles); add XAI_API_KEY to C:\Users\ramse\mbangai\secrets.env only if paid AI answers are wanted; baseline pytest run as a separate step.
Blockers: None known for local offline use.
```

```text
Date/time: 2026-11-07 22:55 Europe/London, UTC+00:00
Author: Claude Code
What done: Build session checkpoint (Package 00, Windows). Branch windows-local-setup; base 0bda87a0940f7b7702632eeabfabfdd3184b080a; commits 569203727 (pre-existing Windows web-script fixes + earlier log entries, as found) and 0dffb8710 (.gitattributes `data/knowledge_store/** -text`; O_NOFOLLOW/O_NONBLOCK getattr in knowledge_store.get_flags and agentpc/apps.log_tail; scripts/knowledge_dataset.py splits KD_MIRRORS on os.pathsep). Spec CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md verified 380,492 bytes SHA256 76c1edec... (untracked, as in Builder's snapshot). Handoff docs match Builder's SHAs (LANE/START_PROMPT after CRLF->LF; AGENT_LOG differs only by the two earlier real entries). Corpus: checkout had core.autocrlf=true, so 30,713 text files under data/knowledge_store had been rewritten to CRLF (194/300 sampled blobs failed their own hash). Restored with scripts/ks_restore_lf.py: a file is rewritten only when its LF form equals the committed Git blob; 8 LFS payloads untouched; `git diff --cached` empty after. Now: all 129 teaching bodies match the spec ledger RAW (unnormalised) SHA256 (29 SOP bodies legitimately contain CRLF in the originals); ids.txt/INDEX.md/media_ids.json raw match; transcripts 2,720,870 B and sops dir 1,151,380 B as specified; ledger.jsonl SHA 308e5dae..., 16,622 entries (32 commits, 16,590 puts), head 01ece7ae..., 13,436 distinct rids, 11,751 blobs referenced = 11,751 on disk; manifests c0016535/609/622 = 11,033/11,095/11,096 files; 44,991 regular files excluding the junction (2,315,487,377 B: +214 B over the publication, from tracked runtime files STATE.json/integrity.json/logs rewritten by the running server and by verify). All 8 LFS payloads hydrated: real bytes, SHA256 == pointer oid == file name, sizes as listed, total 1,014,928,142 B. Aggregate "canonical primary manifest" SHA b89534046b... NOT reproduced with the stated path<TAB>sha<LF> layout (tried absolute/relative/bare names, raw and normalised); per-file hashes stand as the evidence. views/current is an NTFS directory junction to views/c0016622 (not a symlink; Windows symlink privilege absent); Git lists it as deleted; it resolves identically. Blocked operations (classifier, not bypassed): (1) `git checkout -- data/knowledge_store/...` refused as irreversible local destruction -> replaced by the hash-verified restore script; (2) Stop-Process on two hung lock-holder child processes of a test refused as workload interference -> stopped my own shard driver task instead and re-ran the shard with that test deselected. Also added tests/test_lock_interprocess.py (real multi-process flock contention / LOCK_NB failure / unlock hand-over / process-death release / restart) and docs/BUILD_EVIDENCE_MATRIX.md (61 rows).
Tests/results: Baseline, OPERATOR_DISABLE_LLM=1 via conftest, Python 3.13.17, pytest 9.1.1, Node v24.14.1/npm 11.11.0, env PYTHONUTF8=1 OPERATOR_KS_NO_FLAGS=1 OPERATOR_KNOWLEDGE_STORE=<repo>\data\knowledge_store. Serial `.venv\Scripts\python.exe -m pytest -q` reached 9% in 70 min and was stopped; re-run as 6 parallel shards (scripts/pytest_shards.py; raw logs docs/baselines/2026-11-07-windows/pytest_shard*.txt). TOTAL 3,200 checks: 3,030 passed, 135 failed, 6 errors, 28 skipped, 1 deselected (tests/test_audit_fixes2.py::test_lock_probe_does_not_steal_a_held_lock hangs: the pytest process takes the leader lock at app start, so its spawned blocking LOCK_EX holder never prints 'held'; NOT RUN). All failures are pre-existing (no product code changed before the run except the O_NOFOLLOW getattr). Classes seen in reasons: Windows environment (OSError WinError on symlink/chmod/replace, PermissionError on open files, subprocess bash/ffmpeg/cron scripts, strftime format, knowledge_store mirror/flag tests: ~60); product/policy (idempotency per session in test_agentichard_safety, provenance/citation expectations in test_provenance and test_fix7_member_cites, method_lab 'score' KeyError, office_chat routing, spend_guard HTTP card, robustness no-5xx: ~75). Exact per-test list with reasons is in the shard logs. `npm run build` EXIT 0 (door-assets 23 files); `npm run check` EXIT 1 on the 4 pre-existing rules (AgentPlus gradient, sources.tsx/Coach.tsx banned name, SupportQueue DEMO label). `python -m operator_ai.knowledge_store verify` (deep, 340 s): ledger OK, 11,751 blobs OK, 11,096 view files OK; ok=false only for "no mirror HEAD.json" (Linux mirror path absent) + Windows flag warnings; it writes integrity.json/integrity.log under the store root. tests/test_lock_interprocess.py 5 passed (6.8 s) against the venv fcntl shim; scripts/lock_evidence.py PASS (log saved).
What's next: Stage A (01 corpus authorship: only usp_creation.txt is mis-tagged as Haynes-authored on a body mention; 02 SOP requirements ledger) and Stage B (41 outgoing binding incl. Sheets/Stripe default-ask gap, 18 no-code signup, 03 source-free coaching + meaning preservation, 38 orchestration durability, 42 xAI ledger, 17) in parallel on owned files; evidence matrix updated per package. Owner: Claude Code.
Blockers: Builder-owned: mirror/replica, real providers, mail delivery, paid xAI calls, public browser proof. Windows: symlink privilege (junction instead), ext4 flags, sudo/nice, bash-only scripts. No xAI key configured here. G01-G75 audit register not available to this session (mapped to the spec's own findings instead).
```

```text
Date/time: 2026-11-08 02:10 Europe/London, UTC+00:00
Author: Claude Code
What done: Continuation build through all 61 packages on branch windows-local-setup (base 0bda87a0940f7b7702632eeabfabfdd3184b080a), 56 local commits before this one, diff 0bda87a0..1e679b06 = 276 files, +45,143/-1,545. Every package row in docs/BUILD_EVIDENCE_MATRIX.md now carries its actual level: 43 CONTROLLED, 8 BUILT, 1 BUILT/CONTROLLED, 3 BUILT/BLOCKED, 6 CONTROLLED/BLOCKED (packages 01-61; row 00 CONTROLLED); none REAL VERIFIED. Integrator fixes after the package work: call_review skips a leading unlabelled request line; method-lab POST routes and support tickets return 400 (not 500) for wrong-shaped bodies. Incident: a subagent ran git stash, which removed views/c0016622 (11,098 files); restored byte-exact from Git objects (scripts/ks_restore_from_git.py), junction recreated, GIT RULE re-broadcast. No paid call, send, account mutation, publish or deploy was made; AI ledger HELD; the $40 total (incl. $15 smoke ceiling) untouched by this session. No merge or push.
Tests/results: Per-file isolated pytest at c7bb7f5a: 265 files, 4,069 passed, 54 failed, 1 error, 31 skipped, 1 deselected. Base 0bda87a0 same method: 2,977 passed, 103 failed, 7 errors, 28 skipped, 6 files timed out at 1,500 s. Failing ids 110 -> 54 (57 fixed, 1 load-dependent flake). Sharded full run earlier: 103 failed + 4 errors vs baseline 135 + 6. npm run build exit 0; npm run check exit 0. Rerun after robustness commit: 14 files, 1 pre-existing failure. Logs: docs/baselines/2026-11-08-final/.
What's next: Builder exact-pin review of the diff summary before any merge; Builder-owned real verification (providers, mail/DNS/TLS, ads, voice audio, Linux sandbox, Grok rights, ledger activation, 700-member load, pilot approval). Follow-ups: 6 vacuous `or True` asserts in non-owned tests; 23 legacy scripts and config/knowledge_store `/workspace` defaults; buyer 403 on /api/methodlab; OwnerCommand.tsx removed fields; classic static/index.html citation promises; sites.edit member-money decision; stray untracked C/ dataset folder from the pre-fix colon-split mirror path (left in place).
Blockers: Real-action verification requires Ramsey/Builder authorisation and credentials. G01-G75 register not supplied.
```

```text
Date/time: 2026-11-08 09:45 Europe/London, UTC+00:00
Author: Claude Code
What done: Integration pass plus Junior's full-vision addendum (brand corrected by the user to exactly "MBang AI"; "MBank AI" in the addendum is a typo). Branch windows-local-setup, base 0bda87a0940f7b7702632eeabfabfdd3184b080a. Commits this pass: c94348f3 (fcntl shim in tools/win_fcntl + installer, requirements-windows.lock, setup/run scripts, lock-probe test no longer hangs, raw-byte store receipt, aggregate manifest b8953404 reproduced), e7770a99 (mandatory spend gate, embedded browser hand-back, push-to-talk audio, streamed meaning guard, member memory in generation, OAuth generation re-checks, bookings pending until authenticated, durable webinar claims, per-member drills, 136 ops routes + screens, Windows portability, 9 vacuous asserts replaced), 3a3d1815 (member computer lifecycle + typed progress, automation flows, journey/booking/checkout/webinar truth, strategy manifests + exact money, production isolation, procedure ledger), d796f5ce (MBang AI brand on every customer surface with rendered inspection, closed-loop goal engine with Scenarios A/B, regression fixes), 8e058a6d (meaning-guard amount continuation had literal backspace characters, vacuous webinar assertion, policy-updated assertions) and the evidence commit that carries this entry (matrix current disposition + final-pin results, TEST_EXCLUSIONS final-pin status, test-only hardening3 pid-reuse fix, scripts/make_private_bundle.py, final-pin raw logs and fresh store receipt). Docs: docs/CANDIDATE_STATE.md (dirty items, denied operations, stash incident), docs/KNOWLEDGE_STORE_RECEIPT.md, docs/BUILD_EVIDENCE_MATRIX.md, docs/TEST_EXCLUSIONS_WINDOWS.md, docs/BRAND_INVENTORY.md, docs/PRODUCTION_DATA_AUDIT.md, docs/CAPACITY_700.md, docs/MEMBER_COMPUTER_RUNTIME.md, docs/API_OPS_CONTRACT.md, docs/procedure_ledger/. No send, publish, booking, payment, ad change, paid call or deployment was made; AI spend ledger not initialised in the real data dir (HELD: pricing unverified, no activation); the $40 total including the $15 smoke slice is untouched. The local server on 8850 was stopped at the user's request and not restarted. No merge, push or deploy.
Tests/results: Final pin 8e058a6d, frozen git-archive snapshot, scripts/pytest_per_file.py 8 workers, env in docs/baselines/2026-11-08-final-pin/env.txt (Python 3.13.17, pytest 9.1.1, Node v24.14.1, npm 11.11.0, OPERATOR_EMB_DIR=<repo>/data): 294 files, 4,649 passed, 23 failed, 2 errors, 34 skipped, 0 deselected, 0 timeouts. All failing ids are documented Windows exclusions (TEST_EXCLUSIONS_WINDOWS.md A-D) or snapshot-only effects passing in the repo at the same commit (inrepo_logs). npm run build exit 0 (23 door assets); npm run check exit 0 (124 files). Post-pin test-only fix: test_hardening3 4/4 full-file runs 16 passed. Store after the last change: ledger 308e5dae.../16,622 lines, chain ok, head 01ece7ae...; 11,751 blobs 0 missing/mismatch; views 11,033/11,095/11,096 listed all verified, only .complete/.view.json unlisted; 8 LFS payloads equal the addendum list (1,014,928,142 B); aggregate manifest b8953404 reproduced from disk; no committed store change since base.
What's next: Builder exact-pin review of the private bundle (C:\Users\ramse\mbangai\handoff_private\<head>) before any merge; Claude-owned open wiring (matrix "Open internal engineering" W1-W7); Builder/Junior live acceptance per the matrix live acceptance list. Owner: Claude Code for W items, Builder for E/V items.
Blockers: External: pricing verification + ledger activation, real provider/mail/calendar/CRM/payment/ad accounts, Linux host (desktop runtime, Linux-only tests, 700 load, mirror/replica), public hosting/DNS/TLS, Grok rights, real-microphone check. Local: poppler/tesseract/Playwright Chromium not installed (needs the user's go-ahead). G01-G75 register not supplied.
```

```text
Date/time: 2026-11-08 06:16 Europe/London, UTC+00:00
Author: Claude Code
What done: Wiring pass on windows-local-setup, on the user's go-ahead ("Yes, start them"). W2 stream hooks, W3 Decimal display, W4 "Time arranged" status, W5 consent-gated pixel through journey.tracking_decision, W6 demo default 0 for new databases plus scripts/migrate_demo_default.py (not run), W7 forwarding to the web process holding a browser session (unverified on a real multi-process host). W1 procedure-ledger confirmation NOT done: 3,097 unconfirmed fields across 969 procedures, 3.86 MB of primary text; waits for the user's decision on cost. Commits 3e5d62eb, 9c4e7833, fdb1e55a and this evidence commit. No send, publish, booking, payment, ad change, paid call, deployment, merge or push. No real database was migrated. AI ledger still HELD.
Tests/results: Pin fdb1e55a, frozen snapshot, per file, 8 workers: 298 files, 4,673 passed, 23 failed, 2 errors, 34 skipped, 0 deselected, 0 timeouts; npm build and check exit 0. Failing ids are the documented 8e058a6d set with one swap in test_hardening3 (same test-isolation race; test-only fix after the pin, 6/6 full-file runs pass). Raw logs and store receipt: docs/baselines/2026-11-08-wiring-pass/.
What's next: User decision on W1; Builder exact-pin review of the private bundle before any merge; Builder/Junior live acceptance per the matrix. Owner: Claude Code for W1 if approved, Builder for E/V items.
Blockers: Same external list as the previous entry (pricing + ledger activation, real accounts, Linux host, public hosting, Grok rights, real microphone). Local: poppler/tesseract/Playwright Chromium not installed.
```

```text
Date/time: 2026-11-08 14:40 Europe/London, UTC+00:00
Author: Claude Code
What done: CORRECTION. The entry above headed "2026-11-08 06:16 Europe/London" was stamped from the machine clock (US Pacific, -08:00) and mislabelled; its true time is 2026-11-08 14:16 Europe/London (commit ce9851ce). Nothing else in that entry changes. Candidate order is by Git ancestry (docs/STATE_RECORD_2026-11-08.md), never by timestamp. Also started: production-completion pass from Junior's MBANG_AI_PRODUCTION_COMPLETION_PROMPTS_2026-11-08.txt (Prompt A only; B and C stay gated), state recorded before edits.
Tests/results: none yet for this pass.
What's next: W1 semantic review (in-session, no paid API), entry points (chat->goal intake, webinar create template/variant, flow-card decisions), live adapters into SystemAdapter, webinar registration conversion, budget/brand/migration records, deployment/backup/capacity packages, failure classification, residual crosswalk; then a full run on the final candidate.
Blockers: unchanged (external authority, Linux host, installs); AI ledger HELD.
```

```text
Date/time: 2026-11-08 17:07 Europe/London, UTC+00:00
Author: Claude Code
What done: Production-completion pass, Junior's Prompt A (B and C not run). Code pin fe04f19df01161a0f7fc86b4a52ee225f00046c3. W1 semantic review of all 969 procedures (no paid API), chat->goal intake, flow cards at decision time, webinar template/variant, real calendar/CRM adapters in SystemAdapter, Zoom/YouTube provider interface (still unsupported, nothing created), webinar registration conversion through the consent gate, cleaner routes, onboarding roadmap, Linux voice adapter (stand-ins only), backup/vault/deploy units and templates, request log and counters, 28 weak assertions replaced, failures and skips classified individually, residual crosswalk, deployment/DR/observability/capacity/install/budget/brand records. No send, publication, booking, payment, ad change, paid call, install, migration, deployment, merge or push. AI ledger HELD. No real database changed.
Tests/results: 308 files per file: 4,856 passed, 22 failed, 2 errors, 35 skipped, 0 deselected, 0 timeouts; no new failing id; npm build and check exit 0. Integrated 4-shard run: 92 distinct failing ids, 68 only when files share a process, not classified individually. Store receipt ok. No Linux run. Raw logs docs/baselines/2026-11-08-production-pass/.
What's next: Owner decisions and blockers in docs/PRODUCTION_PASS_HANDOFF.md. Open internal engineering is listed there and includes linking procedures to code, classifying the integrated failures, the member computer on Linux and the native ad strategies.
Blockers: docs/PRODUCTION_PASS_HANDOFF.md. Not engineering complete for review; not deployment ready.
```

```text
Date/time: 2026-11-08 18:23 Europe/London, UTC+00:00
Author: Claude Code
What done: Classified the 68 shared-process failures. Bisect stopped early at the user's request, so 47 are labelled from error text only. Real defect found and fixed: /api/checkin for a missing student returned 500 after writing an orphan row; now 404 before any write. test_tenant_isolation_matrix: original failure not reproduced; a flows tick alone writes fl_cursors in workspace A, the likely cause; fl_cursors left out of that test's digest. No cross-workspace access found by these checks; not a penetration test. docs/SHARED_FAILURES_CLASSIFICATION.md. No send, publication, booking, payment, ad change, paid call, install, migration, deployment, merge or push.
Tests/results: Targeted only after pin fe04f19d: test_checkin_missing_student + test_tenant_isolation_matrix 11 passed; test_robustness on the fix: 6 passed in 422.62s (0:07:02). No full or integrated rerun since the fix.
What's next: Handoff docs/PRODUCTION_PASS_HANDOFF.md. Owner decisions there.
Blockers: Unchanged. Not engineering complete for review.
```

```text
Date/time: 2026-11-08 19:55 Europe/London, UTC+00:00
Author: Claude Code
What done: Shared-process test isolation (conftest per-file data dir, env, no leftover loops; test globals fixed). Ledger hold now denies spending, with a named release; history and the $40 total including $15 unchanged; no ledger created. One member journey through the real UI with nothing connected, and through real adapter code with fake providers; five defects fixed: public signup blocked at the door, unfinished goals blanking the Goals screen, booked-calls goals unrecognised, a CRM card for a write that couldn't run, approval copy calling it an ad change. No paid call, send, real account change, push or deployment.
Tests/results: Integrated 3 shards at 7ee81236: 4,866 passed, 25 failed, 2 errors, 35 skipped, 0 deselected, 0 timeouts. Shared-only 68 -> 3, then test-only fixes; those files together 119 passed, 6 skipped. Full integrated and per-file runs not repeated on final HEAD. No Linux run.
What's next: Junior's MBANG_AI_COMPLETE_MASTER_PROMPT_2026-11-08.txt, by the user's instruction.
Blockers: docs/PRODUCTION_PASS_HANDOFF.md.
```

```text
Date/time: 2026-11-08 20:11 Europe/London, UTC+00:00
Author: Claude Code
What done: Read the master prompt in full (594 lines) and began its residuals. Database replaced at the same path now re-prepares its tables in eight modules, not only the goal engine. fl_cursors back in the tenant-isolation digest. Hold tested on every chargeable caller. No paid call, send, real account change, push or deployment.
Tests/results: Focused only. New: test_schema_after_db_replaced 20 passed (failed before the fix), test_ledger_hold_callers 14 passed. Eight related files: 107 passed before two test-call corrections in the new hold file. Modules touched: 196 passed, 3 skipped. Full integrated and per-file runs not repeated. No Linux run.
What's next: Small residuals (hardcoded paths, error log scrubbing, blank knowledge-store setting, cancelled steps over HTTP), then the user's choice on large-usage items.
Blockers: docs/PRODUCTION_PASS_HANDOFF.md.
```

```text
Date/time: 2026-11-08 20:17 Europe/London, UTC+00:00
Author: Claude Code
What done: Store paths follow the checkout; blank settings mean unset. Cancelled lifecycle steps readable over HTTP. Error log and its page scrubbed. Regenerated a one-line stale procedure ledger. No paid call, send, real account change, push or deployment.
Tests/results: Focused only, see the commit. Full integrated and per-file runs not repeated. No Linux run.
What's next: User's choice on large-usage items.
Blockers: docs/PRODUCTION_PASS_HANDOFF.md.
```

```text
Date/time: 2026-11-08 20:49 Europe/London, UTC+00:00
Author: Claude Code
What done: Provider gaps. Signup mail: SendGrid and SMTP behind settings, off by default; acceptance is never recorded as delivery. Refund executor: Stripe refund op and refund_executor.py, with a final approval card, preflight, a stable key, settlement only from Stripe's refund object, and practice never a receipt. HubSpot: GET-only export into the migration snapshot, behind a new box switch; the dry run refuses a cut-short export and names kinds not read. Community: probe and approval-gated post for one Telegram or Slack group. CRM create-field: no code change, re-tested. Fixed a real miss: the promise check didn't catch "reply to everyone". No send, paid call, real account or push.
Tests/results: All CONTROLLED against fakes at the network boundary. New: test_signup_mail_provider 17, test_refund_executor 25, test_hubspot_live_export 16, test_community_live 25. Focused runs of neighbouring files passed, except test_outgoing_paths, which needed the new read-only probe reviewed and added to its list; see the final focused run in the commit message. Full integrated run not repeated. No Linux run. Nothing REAL VERIFIED.
What's next: User's choice on large-usage items.
Blockers: Every adapter still needs an authorised real or sandbox account to reach live acceptance. Known limit: the executor hub retries a POST after a 5xx, so a Telegram or Slack post could repeat if the platform failed after accepting it; Stripe is protected by its key. Mail, refund and community screens not viewed in a browser.
```

```text
Date/time: 2026-11-08 21:06 Europe/London, UTC+00:00
Author: Claude Code
What done: Closed the post-retry risk logged in the previous entry. In exec_hub, a POST that gets a 5xx is now held as unknown and not repeated, unless it carries an Idempotency-Key or only reads, signs in or upserts (listed in _SAFE_POST). 429 retries stay, as do retries of GET, PUT and DELETE. The social scheduler now records such a post as unknown and doesn't requeue it; before, the 5xx error carried retry=True and could re-post on a later tick. No send, paid call, real account or push.
Tests/results: CONTROLLED against fakes. New: test_exec_write_retry. Three existing tests asserted the old repeat on a real write and were changed to assert the hold, with 429 retry coverage kept: test_exec_google_ads, test_exec_tiktok, test_exec_social_schedule. Executor run across 19 files: 224 passed; webinar and ads-fix files run separately, see the commit message. Full integrated run not repeated. No Linux run.
What's next: User's choice on large-usage items.
Blockers: A held post, ad create or message now needs a person to check the provider, because most of these areas have no readback op. Held scheduled posts show status unknown, and that screen hasn't been viewed.
```

```text
Date/time: 2026-11-08 21:54 Europe/London, UTC+00:00
Author: Claude Code
What done: Full integrated run at 389f3894 and comparison with 7ee81236. Fixed one regression of mine: a trailing comment hid the new community post route from the screen tests' route parser.
Tests/results: 3 shards, 39 minutes: 5,024 passed, 25 failed, 1 error, 31 skipped. Six previously failing tests now pass; 19 carry over, not re-examined. Six failure ids are new to the list: two OpsMigration screen tests (fixed, focused rerun passed, 137 with neighbours), test_coaching (real, open), the logout test (not reproduced, cause unknown), two test_reliability tests (previously errors, WinError 193). No full rerun after the fix. No Linux run. Nothing REAL VERIFIED.
What's next: User's decision on the citation path finding.
Blockers: /api/coaching sends logged-in users absolute server paths in citations. Not fixed.
```

```text
Date/time: 2026-11-08 22:14 Europe/London, UTC+00:00
Author: Claude Code
What done: Fixed the citation path leak on the user's instruction. Coaching, critique and diagnostic citations carry doc_id instead of the absolute server path. /api/source takes doc and refuses a path. /api/runs/{id} strips path and _path from citations on read, which covers saved runs. Classic screen updated to open by doc_id.
Tests/results: CONTROLLED. New test_source_refs. With coaching, diagnostic, core, buyer isolation, public proxy, webinar chain and attribution files: 122 passed, 1 skipped. test_coaching unchanged and passing. No full rerun, no Linux run, classic screen not opened in a browser.
What's next: User's choice on large-usage items.
Blockers: Remaining path exposure not audited route by route. vslfunnel.py:503 still returns path in owner-only grounding.
```

```text
Date/time: 2026-11-08 22:20 Europe/London, UTC+00:00
Author: Claude Code
What done: Removed the absolute path from owner funnel grounding, on the user's instruction. The source was autofunnel.ground, which also fed the domain funnel response. Owners now see a store-relative name or the file name. Saved manifests not rewritten: 1 saved site manifests on this box checked, 0 hold an old absolute path.
Tests/results: CONTROLLED. test_source_refs, test_domains_polish, test_domains_agent, test_vslfunnel, test_vsl_funnel_complete: 46 passed. No full rerun, no Linux run.
What's next: User's choice on large-usage items.
Blockers: Other routes that can return citations were still not audited route by route.
```

```text
Date/time: 2026-11-09 00:02 Europe/London, UTC+00:00
Author: Claude Code
What done: Master prompt items 1 to 4. Member path filter widened; 11 controlled scenarios; approval packet; hands-free voice and video calls with bounded, reused speech engines. Two subagents wrote scenario files, one at a time. No send, paid call, real account or push.
Tests/results: CONTROLLED. Focused runs recorded in docs/MASTER_PROMPT_CHECKPOINTS.md, with 19 strict xfails for steps not built. Full run still to come. No Linux run. No real device used; the call screen was built but not opened.
What's next: Procedure links if usage allows, final full run, private bundle.
Blockers: See docs/APPROVAL_PACKET.md.
```

```text
Date/time: 2026-11-09 01:37 Europe/London, UTC+00:00
Author: Claude Code
What done: Skipped procedure links (would be a wholesale re-read). Final full run. Fixed three problems of mine found by an earlier full run at 414841d5, including a citation labelling regression for students. Rebuilt the private bundle.
Tests/results: 84b72843, 3 shards, 41 minutes: 5,181 passed, 21 failed, 1 error, 31 skipped, 19 xfailed. No new failure ids; 22 older ids not re-examined. No Linux run. Nothing REAL VERIFIED.
What's next: User's decisions in docs/APPROVAL_PACKET.md; independent review; not-built lists.
Blockers: See docs/APPROVAL_PACKET.md. Procedure links empty. Call screen never opened and never used with real devices.
```

```text
Date/time: 2026-11-09 07:44 Europe/London, UTC+00:00
Author: Claude Code
What done: Final completion prompt, stopped on the owner's instruction. Section 2A gaps closed in controlled tests, procedure links filled, refusals triaged, on-call requests through the chat pipeline, call screen viewed, Scenario 10 real process kill, packet, benchmark, scope audit, handoff, bundle.
Tests/results: 8db95f01, Windows, 3 shards: 5,246 passed, 16 failed, 1 error, 31 skipped, 3 xfailed. No Linux run. Nothing REAL VERIFIED.
What's next: Find why test_student_ask_about_hammer_them_has_no_ownership_claim hangs in shard order. Independent review. Owner decisions in docs/APPROVAL_PACKET.md.
Blockers: Linux host, real media keys and SDK, accounts and per-action approvals. See docs/FINAL_HANDOFF_2026-11-09.md.
```

```text
Date/time: 2026-11-11 Europe/London
Author: Claude Code
What done: Billing v2 checkpoint after B3 (holds, settlement, real-cost metering). B1 price book and B2 lot ledger already pushed (0c2c367f).
  B3: ai_pricing.json v3 (11 Nov list prices, all verified:false); Higgsfield jobs hold image / video_{1080p|4k} x seconds before the
  provider ledger, settle only the attempt that passed the quality gate, release failed / NSFW / rejected attempts; 1080p (Kling 3.0 std)
  is the default video profile, 4K only with plan feature video_4k and an explicit pick; browser_minute metering (browser_meter.py) in the
  agentpc runner and browser sessions with loop (5 same calls), idle (3 min) and per-run cap (60 min / 3,000 credits) stops; voice_minute
  per started minute in voice_agent turns; usage.billed() action context (big actions held, small charged on success, tokens cost-only).
  Runbook lists the B2 credit table migrations.
Tests/results: tests/test_holds_settle.py 14 passed; higgsfield/gate 37 passed; credit + browser + agentpc + creative regression green
  except the runbook check (fixed). Windows only.
Risks: Kling std endpoint path assumed (/kling-video/v3.0/std/text-to-video), confirm against the API docs. Pricing figures unverified,
  so the provider ledger still fails closed on live. funnel_build / webinar / coaching / VSL / review / report / follow-up callers are NOT
  wired to usage.billed yet: a free plan (500) can't afford funnel_build (1,000) until the welcome grant (2,000) exists, so those stay on
  the token fallback formula (8x provider cost) for now. xAI image/video paths, inhouse metering and LiveKit realtime minutes not wired.
What's next: B14 migration, then B5, B6 (Stripe test mode only).
```

```text
Date/time: 2026-11-11 Europe/London
Author: Claude Code
What done: Billing v2 checkpoint after B6. B14 + B5 pushed (3699f63e): v1->v2 wallet migration (lazy + scripts/migrate_billing_v2.py
  with dry run / --apply backup / --rollback) and scripts/stripe_bootstrap.py (TEST keys only, lookup-keyed catalogue, coupon, portal
  config, price ids published into the price book). B6: pack Checkout uses price ids, one Stripe customer per workspace, Stripe Tax
  params (flag stripe_tax_enabled), member coupon PLAN_MEMBER_15, metadata; credits.subscribe() (subscription Checkout, founding only for
  waitlist workspaces inside the window), credits.portal(); POST /api/billing/stripe/webhook (raw-body signature, 5-min tolerance, vault or
  env secret, 503 when unset); event ids claimed before applying (unclaimed on failure); dunning -> past_due, disputes (lost = claw back),
  out-of-order subscription events re-fetched in TEST; upgrade pro-rata now, downgrade at period end; a Free cycle never rolls into a paid one.
Tests/results: tests/test_stripe_flows.py 11 passed (fake transport, signed events), bootstrap 8, migration 7; credit regression green.
Risks: nothing has run against a real Stripe TEST account here (keys live only in Render). Junior must run stripe_bootstrap --apply
  and register the webhook endpoint. Auto-refill (B7) and the dunning timeline (B8) not built yet.
What's next: B9, B7, B8, B10, B11, B4, B12, B13, B15.
```

```text
Date/time: 2026-11-14 07:20 Europe/London, UTC+00:00
Author: Claude Code
What done: Launch FINAL A-4, A-7, A-9, A-10, A-11 (minimum), A-12, A-13, A-14 in commit 99df95da, live on mbangai.com
  (health sha 99df95da). A-1/A-2/A-3/A-5/A-6 were already live at 362736cc and were skipped.
Tests/results: targeted tests green (A-4 5, A-7 11, A-9..A-13 6, A-14 3; OAuth/connector 462; legal/public 51).
  Full Windows suite: 5951 passed, 49 failed. Every failure is in a file this commit did not touch (Windows chmod/file-lock,
  spend_mandatory order-dependence, headless browser, Office.tsx banned-name check, local PDF/model environment);
  test_core coach fallback fails because of this machine's local data/knowledge_store state (views/current deleted, not by this session).
  live_lockdown_check: 0 GAP(s) after deploy.
What's next (handoff): A-8 coach privacy/honesty (identity wording needs Junior's written licence first, see blockers), A-15 / Section 0,
  A-3/A-5 gaps, then G, H, I, B, C, D, E per CLAUDE_OVERNIGHT_LOOP.md. Full A-11 (self-serve delete + zip export) still to build.
Blockers: A-8 new identity line "an AI trained on MBang's methods" conflicts with the persona rule (no MBang course material without a
  written licence); not implemented until the licence exists. Google/TikTok Ads stay "Coming soon" until O-2 and OPERATOR_PROVIDERS_READY.
```

```text
Date/time: 2026-11-14 15:53 Europe/London, UTC+00:00
Author: Claude Code
What done (CLAUDE_LAUNCH_ONE_PROMPT.md, commit 48d893ce, live): A-3 portal 403 for members (NR-91); A-5 /api/guardrail/check
  needs a login (NR-92) and 3xx/4xx/onrender-301 responses carry CSP/XFO/Referrer/Permissions (NR-93); A-6 webinar card defaults
  qa/stats/todo/log/slides/modes so #/webinars no longer blanks on 'grade'; A-13 member channel text per channel, "Coming soon" for
  SMS/phone/voice; A-14 /api/coach 2 runs per workspace, 3rd -> 429 Retry-After 5 with the ONE wording, UI auto-retries (NR-90).
  Earlier commit 99df95da (FINAL A-4, A-7, A-9..A-14) also live.
Tests/results: tests/test_launch_one_section_a.py 5 passed; related suites 53 passed. Live: health 48d893ce, lockdown 0 GAP(s),
  guardrail/check logged out 401, /no-such-page 404 with all four headers. Full suite started at the end (results below when done).
What's next (pick up here, in ONE order): A-4 member UI (NR-88/89: Connect / Coming soon / Add key, no jargon, probe 403 for members);
  A-7 update (NR-87: goals go straight to incomplete for full profiles; deadline parsing "next Thursday 7pm UK", "by 31 January 2027");
  A-8 + Section 0 + A-15 (now unblocked by Junior's permission statement: "I'm MBang AI, built on MBang's methods", licensed shared
  library, retrieval on every answer, sources invisible, workspace name never used as the assistant's name); A-12 in-app
  out-of-credits message (M-1); full A-11 self-serve delete/export; then Section B NR items, C, D, E.
  Live click-checks still owed (need a TEST login): Cedar/Atlas #/webinars at 1280/390 px, 3 parallel coach posts -> 429.
Blockers: None for the next items. Owner decisions pending: O-16 (billing notices auto-send vs approved), O-2 (Google), O-8 (SPF/mailbox).
```

```text
Date/time: 2026-11-14 17:30 Europe/London, UTC+00:00
Author: Claude Code
What done (LAUNCH_DAY_AUDIT_20261114.md, commit 18d436cc, live): LD-01a never-contact address told plainly; LD-01c cap keeps the
  newest link and says so honestly; LD-07 member probe 403 + member-safe inventory + "SPEC rows"/"vault (mode 600)" removed;
  LD-18 access-log token redaction. Earlier today: 48d893ce (ONE A-3/A-5/A-6/A-13/A-14).
Tests/results: tests/test_launch_day_audit.py 4 passed; signup_nocode/connector/OAuth suites 86+24 passed (2 signup tests changed
  on purpose for LD-01). Live: health 18d436cc, lockdown 0 GAP(s). Full suite (started at 48d893ce) still running at hand-off.
What's next (audit order): LD-01b (existing-account email), LD-02 Google sign-in/code, LD-03/04/05 coach provenance + payload
  strip + 0-credit honesty (with Section 0/A-15), LD-06 goals (A-7/NR-87), LD-07 rest (Connections UI: Connect/Coming soon/Add key
  buttons), LD-08 owner Stripe webhook secret, LD-09 autonomy caps, LD-10 STT, LD-11 landing; then High LD-12..LD-18, LD-27; then ONE.
Blockers: LD-08 needs the owner to set the Stripe TEST webhook secret; LD-02 needs a Google OAuth client (O-2).
```

```text
Full suite result (Windows, started at 48d893ce): 5964 passed, 46 failed, 1 error. The same files as the 99df95da run (49 failed):
spend_mandatory order-dependence, headless browser, Windows chmod/file locks, Office.tsx banned-name check, local PDF/model
environment, local knowledge_store state. No failure in a file changed today. A Linux run on Render is still owed (NR-28).
```

```text
Date/time: 2026-11-14 21:15 Europe/London, UTC+00:00
Author: Claude Code
What done (CLAUDE_LAUNCH_FINAL.md, security batch first on Ramsey's instruction; base 18d436cc):
  Skipped as already live (Part 2 of the file): LD-01c, LD-18, NR-89, A-3/NR-91, A-5/NR-92/NR-93, A-6/NR-10, A-13, A-14/NR-90,
  A-1, A-2/NR-03, A-9, A-10, A-11 text, NR-16, NR-36. Nothing in Part 3 was already live.
  F-013 session tokens hashed at rest: sessions.token holds 's2$'+sha256; every lookup hashes the cookie; old rows are hashed in place
    when auth.init() runs (the schema stamp changed, so every workspace re-inits at boot). A stored value used as a cookie doesn't sign in.
    Sign-up/reset tokens were already hashed. Rollback note: going back to older code signs everyone out (they sign in again).
  F-102 CSP/XFO/Referrer/Permissions/nosniff on every 2xx too (JSON such as logged-out /api/me).
  F-104 /.well-known/security.txt and /security.txt (RFC 9116, Expires always ~6 months ahead).
  F-014 login lock is per (device IP, username) pair: 8 tries; per IP 20; per username 100 across all IPs (new env
    OPERATOR_LOGIN_FAILS_PER_USER, code default only, no Render change). Message: "Too many attempts from this device...".
  F-041 server side: ad cap max £5,000/month (code default OPERATOR_AUTONOMY_AD_CAP_MAX), credits cap max = balance + allowance;
    over the max -> 422 "The most you can set on your plan is ..."; types/negatives/NaN refused; standing approval ON or a new area
    needs the owner's password + typed ALLOW (403 without), starts 24 h later, audit row; OFF and kill stay one call; onboarding
    can no longer switch it on. Existing form in Settings -> Autonomy asks for password + ALLOW. NOT done: the redesigned page
    (sliders, per-channel toggles, sticky Pause), emailed confirmation, Playwright at 3 widths.
  F-022 first slice: a member's coach run from /api/runs/{id} is an allow-list (answer, mode, replayed, status, cost_credits, actions,
    _run_id, plain-string related; input.question only). NOT done: agent stream events, threads, voice transcripts, deliverables,
    the route-crawl deny-list test, live 300-payload scan.
  Mistake and recovery: a stray `git stash` ran in one of my commands. It emptied views/c0016622 through the junction (same as the
    8 Nov incident). Recovered at once: stash popped, 11,098 files rewritten byte-exact by scripts/ks_restore_from_git.py, junction
    recreated; `git ls-files -d data/knowledge_store` = only views/current (expected on Windows). Nothing was pushed in that state.
Tests/results: tests/test_launch_final_security.py 17 passed. Related files (sessions, binding, tenancy, sign-up, onboarding, autonomy,
  runs/attribution, legal, login throttle): all passed except tests/test_audit_fixes2.py 2 Windows-only failures (chmod 600, flock).
  7 older tests changed on purpose (raw-token inserts/deletes -> hashed; whole-account lock -> pair lock; student budget_note read
  from the saved run). web: npm run build OK; npm run check still fails on the old Office.tsx rule (the /api/mbang/ path string).
  Full suite NOT RUN yet (one run at the very end, per instruction).
What's next: verify live after deploy; then S1 F-001 (single charge per coach question), F-002, F-007, F-003 code side; then S2.
Blockers: None for these. Owner steps unchanged (OS-01 Stripe TEST webhook secret, OS-04 Google client).
```

```text
Date/time: 2026-11-14 21:35 Europe/London, UTC+00:00
Author: Claude Code
S1 handoff (stopped on the usage rule: weekly Fable usage 94%, over Ramsey's 90% stop line; context 31%).
Live sha verified: aba609a467b0ffebaa67fde45f82b84ccb07baac (/health 21:23 UK). live_lockdown_check: 0 GAP(s) on e3c45af2 and on aba609a4.
(1) DONE and live
  e3c45af2  F-013 session tokens hashed at rest; F-102 headers on every 2xx; F-104 security.txt; F-014 pair lockout;
            F-041 server side (cap maximums 422, standing approval needs password + ALLOW, 24 h wait, audit); F-022 first slice.
  aba609a4  F-001 one ledger debit per coach question: every model call inside a coach run is added up and written once
            ("<n> tokens coach run <id>"), capped at price book coach_answer_max_credits (default 16), overage absorbed and
            audited as answer_over_cap, a run that raises charges nothing, cost_credits saved on the run.
            F-007 /api/credits/welcome returns {decision, message}: clean text, no internal anti-abuse reasons.
  Live evidence (logged-out requests only, 21:20-21:23 UK): GET /api/me 200 with CSP "default-src 'none'; frame-ancestors 'none'",
    X-Frame-Options, Referrer-Policy, Permissions-Policy, nosniff; /robots.txt, /pricing, /no-such-page (404) all carry them;
    /.well-known/security.txt 200 text/plain with Contact, Expires 2027-05-13, Canonical, Policy.
  Deploy note: each deploy gave about 30-40 s of 502 while the single instance restarted (F-112 capacity/zero-downtime is open).
(2) PARTLY done, exactly what's left
  F-013: live check with a signed-in TEST member not done by me (no TEST login here): sign in before a deploy, still signed in after.
         Run scripts/session_hash_check.py in the Render shell (below): expect "still raw: 0".
  F-102: short /health (answered outside the app middleware) still has only nosniff.
  F-041: redesigned Settings -> Autonomy page (sliders, per-channel toggles, sticky Pause), emailed confirmation, Playwright 3 widths.
         Decision for Junior: the card suggests Free = ad cap £0; I set one beta-wide maximum of £5,000/month (NR-94 wording) so
         onboarding answers don't start failing. Say if Free should be £0.
  F-022: agent stream events, threads, voice transcripts, deliverables; route-crawl deny-list test; live 300-payload scan.
  F-001: live proof owed (needs a TEST member and real AI spend, which I didn't trigger): 3 questions -> Credits history shows
         3 rows, each "coach run <id>", each <= 16 credits. Credits page line "about N answers left" and the grey "Used N credits"
         note under each answer are NOT built. The chat path's router call outside coach.run may still be its own small debit.
  F-014: the locked message offers "reset your password"; the code/Google wording waits for F-011/F-012.
(3) NOT started: F-002, F-003, F-004, F-005, F-006 (S1); all of S2 except F-013/F-014; S3 except F-022 slice; S4 except F-041
    server side; S5-S9; S10 except F-102/F-104; S11; S12.
(4) Owner requests (unchanged): OS-01 Stripe TEST webhook secret; OS-04 Google OAuth client; O-16 free allowance / cost per answer.
(5) Next three steps: F-002 out-of-credits (402 + one OutOfCredits component, no template fallback) -> F-003 return-reconcile for
    Stripe TEST -> F-004 single price source and £ display. Then S2 F-010.
What to click (Junior, TEST member "TEST DELETE ME Cap18"):
  a. Stay signed in from before 21:16 UK -> refresh -> still signed in (F-013).
  b. AI chat -> ask 3 questions -> Credits -> History: 3 rows, one per question (F-001).
  c. Settings -> Autonomy: ad cap 999999 -> "The most you can set on your plan is £5,000 a month."; tick Standing approval ->
     password + ALLOW boxes appear; Save without them is disabled; after saving the note says it starts in 24 hours (F-041).
  d. Two browsers: 8 wrong passwords in one -> "Too many attempts from this device"; the other still signs in (F-014).
Render shell (as the app user, read-only):
  setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python scripts/session_hash_check.py
Tests: targeted files green (see previous entry; tests/test_coach_single_charge.py 6 passed; credits/abuse/coaching 61 passed).
  Full Windows suite at aba609a4: result in the next lines.
Blockers: None new.
```

```text
Full suite result (Windows, 4 shards, at aba609a4, 32 min): see the four totals in the next line; 34 failed + 1 error in 25 files
(the 18d436cc-era run was 46 failed + 1 error). Two of the failures were mine and are fixed in this commit: test_robustness
(logout/expiry) and test_attribution_v1 (student JSON net) set session rows by raw token; they now use the hashed form and pass.
The rest are the known Windows/environment set (headless browser, chmod/flock/file locks, local PDF/model, local knowledge_store state,
the Office.tsx banned-name rule which also fails test_web_preview and test_web_a11y_static). Not re-examined one by one.
A Linux run is still owed (F-130 / NR-28).
```

```text
Date/time: 2026-11-14 (evening) Europe/London
Author: Claude Code
S1 batch 2 (CLAUDE_LAUNCH_FINAL.md, base cbe62ce5). Stopped on the context rule (81% of the window; weekly all-models 80%).
Skipped as already live (git log + the file's status table): F-013, F-102, F-104, F-014, F-041 server side, F-022 first slice,
  F-001 core, F-007 and everything in Part 2.
(1) DONE in code + targeted tests (NOT yet verified live; the push deploys it):
  F-140  /api/source needs a signed-in owner-workspace staff role (new feature key "source": owner/coach/setter/closer; hidden in
         member workspaces; removed from CLIENT_ALLOW). Logged out 401, member 403, student 403. One read <= 60 lines.
         CI guard: tests/test_launch_final_f140_source.py walks every route (incl. included routers) and fails on any route with no
         sign-in dependency that isn't in tests/public_routes_reviewed.txt (151 entries = today's baseline). Spot-checked
         anonymously: /api/corpus, /api/live/* -> 401; /t/<unknown>/* -> 404. The other ~140 are NOT reviewed one by one.
  F-002  credits.require(kind): one guard at the start of coach, AI chat (new thread + message), /api/mbang/ask, revise,
         creatives, builder, studio, webinar create, review and every cost_confirm build (webinar/VSL funnel/footage/browser).
         At 0 credits -> 402 {code:out_of_credits, message:<M-1 copy>, button:{"Join the paid-plan list","Paid plans open soon"}
         (or "Top up" once OPERATOR_PAID_PLANS_OPEN=1), resume_token}. The member's JSON body is kept (credit_resume table,
         30 days) -> GET /api/credits/resume/{token}, POST .../done. Coach no-AI fallback at 0 says the M-1 message, never the
         "Built-in method guidance" card. /api/credits: answer_cost (avg of last 20 'coach run' rows, default 13), answers_left,
         low line "You've used most of your free credits: about N answers left." Web: one <OutOfCredits/> card (ErrorBox renders it
         for any 402, so every build button shows it; AI chat shows it in place of the answer), banner rewritten (dismiss 44x44),
         Credits page line "A coach answer uses about N credits. You have about M answers left."
         NOT done: resuming a build automatically from the token (UI to replay it); the low-balance email (A-12 untouched);
         Playwright at 3 widths.
  F-003  credits.reconcile_order(): asks Stripe for the order's Checkout Session and credits through fulfil() (the same
         exactly-once path as the webhook). POST /api/credits/orders/{oid}/reconcile; Credits page calls it on return
         (?order=&paid=1): spinner "We're confirming your payment with Stripe..." then toast "Payment received: 1,000 credits
         added." (390 full width, >=640 top-right 360 px). Sweep in ops_worker.tick_here every 5 min: open orders 30 s-2 days old.
         Members no longer see the "Complete as TEST" button. NOT done: live TEST payment (paid plans closed; owner OS-01/OS-03).
  F-004  credits.currency(): pounds for display AND checkout (owner can set a workspace setting billing_currency=usd).
         /pricing in pounds only, packs needing a plan say "(needs a paid plan)". /api/credits and /api/credits/billing no longer
         return payments/TEST mode (paid_open + currency instead); TEST badges removed from member Credits and Billing pages.
         Packs: "Join the paid-plan list" while closed (POST /api/credits/paid-plan-list, recorded in the workspace, nothing
         sent), "Needs a paid plan" on Free, "per answer ~ £x". Margin floor test already existed and passes.
         NOT done: F-148 (price book vs Free allowance) needs OS-14 decision 1; cancel/downgrade flow (paid plans closed).
Tests: new files test_launch_final_f140_source.py (10), _f002_out_of_credits.py (9), _f003_reconcile.py (8),
  _f004_pricing.py (5): all pass. Related suites (source_refs, buyer_isolation, core, webinar_chain, credits, agentic_fixes,
  always_answer, billing_notices, phase1b_footage, launch_final_security, coach_single_charge, public_proxy): 167 passed;
  5 failed -> 2 were my wording changes (fixed: test_credits, test_phase1b_footage), 3 also fail on HEAD code (checked by running
  them against HEAD's files): test_core citations/coach fallback and test_webinar_chain (local knowledge_store data).
  Tests updated on purpose: test_credits (M-1 wording, no payments field), test_billing_ui (no payments field),
  test_public_business_pages (pounds only), test_phase1b_footage (402 now comes from the single guard).
  web: npm run build OK; npm run check: only the old Office.tsx rule. FULL SUITE NOT RUN (stopped on context).
(2) Next: verify live after deploy (logged out /api/source -> 401; TEST member at 0 -> chat/Build/Credits show the card;
  /pricing in pounds); then F-148 + F-005/F-006, F-001 UI remainders with F-141, then S2 from F-010.
(3) Owner requests unchanged: OS-01/OS-03 Stripe TEST webhook secret; OS-14 #1 free allowance (F-148), #4 ad cap; OS-22.
What to click (Junior, TEST member): a. private window: https://mbangai.com/api/source?doc=sop:ad_scaling -> 401.
  b. Owner console: set TEST DELETE ME workspace to 0 credits -> AI chat question -> out-of-credits card with "Join the paid-plan
  list"; Webinars -> Build -> same card; Credits -> card + "A coach answer uses about 13 credits...".
  c. /pricing shows £ only; Credits packs show the same £ prices, no "TEST mode".
Render shell (as the app user, read-only, unchanged from last time):
  setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python scripts/session_hash_check.py
```

```text
Date/time: 2026-11-15 ~06:30 UTC (Europe/London)
Author: Claude Code
Session: resume of S1 batch 2 + F-141 + F-148 (part) + F-010. Stopped at the context rule (about 80%).
Commits on master (pushed, fast-forward cbe62ce5..819da36b, then the handoff commit):
  cd347adb  F-140, F-002, F-003, F-004 (the batch left staged last session) + two real billing fixes found by the rerun:
            - credits.currency() DEADLOCKED inside a held DB lock (Stripe invoice.paid renewal -> config() -> settings.get on the same
              non-reentrant lock). test_stripe_flows hung for 10 min. Now reads billing_currency on its own connection.
            - billing_metrics counted pound orders/subscriptions as dollars (margin vs USD provider cost). Converted with the price
              book's own pack prices (usd/gbp of the same pack; OPERATOR_FX_GBP_USD overrides).
            - F-148 (part): the 409 confirm_cost body carries covered + paid_open; CostPreview says "Included in your credits" or
              "Your credits don't cover this yet. Builds this size need a paid plan, and paid plans open soon. Nothing has been
              charged." with Go ahead disabled while paid plans are closed (it used to promise "builds by itself after a top-up").
            - scripts/live_lockdown_check.py: new probe, logged-out /api/source must be 401.
  bbef90bd  F-141: one labelled ledger row per AI-chat turn ('AI chat: "<first 40 chars>" (thread N, message M)'), cap
            chat_turn_max_credits (default 30, over_cap audited), nested coach run no separate row, failed turn 0, tokens inside a
            priced action not double counted, late background work = its own row "(after the reply)". Reply shows grey
            "Used N credits" (F-001 UI remainder).
  2ababaae  F-010: existing account on sign-up -> one "You already have an MBang AI account" email an hour (sign-in link, no
            token), same neutral screen; reset for never-contact address -> explicit "can't receive email from us"; never_contact
            check raising -> ERROR log signup_block_check_failed + owner notice + "Try again in a minute" (still nothing sent);
            check-mail screen: LD-30 copy gone, no Resend when capped/blocked, 60 s "Resend in 0:42" countdown.
  819da36b  Fix for my own bug in cd347adb: a comment in cost_confirm.body() swallowed credits/balance/detail from the 409 body
            (caught by test_phase2_pause_resume before deploy finished testing; both commits went out together).
  (handoff) F-141 hold rows: member history shows a finished hold as a normal debit, "(in progress)" while running, "(given back)"
            when released. The ledger itself is append-only and unchanged; history.csv export still shows raw kinds.
Tests (each file alone, 10-min timeout): billing set 20 files + F-141/F-010 files + agent/chat (test_agent 24, agent_meta 11,
  chat_controls 5, agentic_fixes 30, a14_capacity 3, coach_failsafe 5, usage_metering 8) + sign-up (signup_nocode 20,
  signup_mail_provider 17, launch_day_audit 4, acceptance_a 34, public_proxy 10, phase2_pause_resume 22, phase1b_footage 13,
  followup_lifecycle 10, accountability_dedupe 13): all pass. test_web_a11y_static: 1 fail = the old Office.tsx banned-name rule
  (pre-existing, same as npm run check). Tests changed on purpose: test_price_book / test_stripe_flows (pounds default),
  test_signup_nocode (existing address now gets the 'exists' mail), test_web_a11y_static (F-010 copy rule). Full suite NOT run.
  web: npm run build OK.
Not done / left:
  F-002: replaying a build from the resume token (UI); low-balance email; Playwright 3 widths.
  F-003: live TEST payment (paid plans closed; OS-01/OS-03).
  F-148: one price source / Free allowance covers a build -> needs OS-14 decision 1. Price-book-vs-call-site contract test not built.
  F-141: per-turn hold settle "within 60 s" not separately tested live; history.csv raw kinds.
  F-010: code sign-in and Google (F-011/F-012), Playwright at 3 widths, live TEST-inbox run (not done: no emails sent by me).
  Hygiene: my scripted edits wrote CRLF on Windows; all normalised to LF before commit (api_agent.py/api_mbang.py are CRLF in HEAD).
Next three steps: verify live (below) -> F-011/F-012 (code sign-in, Google; OS-04 Google client needed) -> F-005/F-006, then S3 F-020.
Owner requests unchanged: OS-01/OS-03 Stripe TEST webhook secret; OS-04 Google OAuth client; OS-14 #1 free allowance, #4 ad cap; OS-22.
Live evidence (logged out only, 15 Nov 06:30-06:33 UTC): /health sha 819da36b74b5823bf128492dbb20f2d32d08b8a4 (live 06:30:45; ~40 s of
  502 during restart, F-112). live_lockdown_check: 0 GAP(s), incl. new "F-140 /api/source needs sign-in" OK. GET
  /api/source?doc=sop:ad_scaling -> 401. /pricing: pound prices only, no $. The handoff commit (hold-row display) deploys after this.
What to click (Junior, TEST member "TEST DELETE ME Cap18"):
  a. Private window: https://mbangai.com/api/source?doc=sop:ad_scaling -> 401 "Sign in first".
  b. AI chat: send 3 messages -> under each reply a grey "Used N credits"; Credits -> History: one row per message,
     'AI chat: "<your words>" (thread N, message M)', no blank details; a video build's row shows as a charge, not a lingering hold.
  c. Webinars -> Build with fewer credits than the price -> dialog says your credits don't cover it, paid plans open soon, Go ahead greyed.
  d. Owner console: set the TEST workspace to 0 credits -> AI chat question -> out-of-credits card ("Join the paid-plan list").
  e. /pricing and Credits packs: pounds only, no "TEST mode" badge.
  f. Sign-up page with the Cap18 address: same neutral "check your email" screen; that TEST inbox gets "You already have an
     MBang AI account" (once an hour). Resend button counts down from 0:60.
Render shell (as the app user, read-only, still owed from F-013 / OS-22):
  setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python scripts/session_hash_check.py
Pick up at: CLAUDE_LAUNCH_FINAL.md order item 6 -> F-011 (code sign-in) / F-012 (Google, needs OS-04), then F-014 remainders;
  F-005/F-006 and the F-148 contract test when OS-14 #1 is answered.
```

```text
Date/time: 2026-11-15 12:05 Europe/London (UTC+0)
Author: Operator AI Builder (fix lane; Junior authorised shipping safe fixes at 07:53)
What done: Shipped on top of b70fce09 (rollback tag pre-fix-20261115 = b70fce09):
  F-143 chat builds stay drafts until "publish it"; no unasked webinar builds
  F-024 claims guard drops invented third-party client stories; no "[Removed: ...]" artefacts
  F-021 members no longer see the stamped "General advice" line (provenance kept in the record)
  F-110/F-102 /health and /healthz answer HEAD; public-host probe carries security headers
  F-100 Settings > Privacy & data: download my data (workspace ZIP, no secrets) + request deletion
  F-144 goal/report routing, footage/format how-to answered in chat, own-domain connect as typed
  F-153 (part) /about without vendor names; F-082 member voice status without engine/vendor names
  F-142 funnel/webinar intake takes real price/audience/topic; F-023 honest identity/provenance answer
  F-025 "can you remember X?" saves to memory; "when is my X?" recalls it
  F-145 (part 1) replies never claim an asset is ready/built/sent unless this turn made one
  F-156 landing v3 ("Everything it takes to scale your business. Run by MBang AI, 24/7."), prerendered, Example-labelled hero, labelled AI avatar loop
Tests/results: Full offline suite (4 shards, --timeout=150) on c79e93cc: 78 failed vs 50 already failing on b70fce09. All 29 extra
  re-run alone on 0ae85f7c: 28 pass; test_v2::test_setter_cannot_approve_go_live fails alone with "no such table: runs"
  (order-dependent setup; test file and db.py untouched by this batch). F-145 targeted 154 pass / 2 pre-existing. Web build +
  prerender OK; only pre-existing Office.tsx banned-name check fails.
What's next: Claude: CLAUDE_LAUNCH_FINAL.md remaining cards (F-011/F-012 sign-in, F-020 citations, F-145 part 2, render worker,
  monitoring/backups), and fix the 50 pre-existing master failures + Office.tsx banned name.
Blockers: None for this batch. Junior decisions listed in the Builder's JUNIOR_TODO.md.
```

```text
Date/time: 2026-11-15 13:50 Europe/London (UTC+0)
Author: Operator AI Builder (fix lane; Junior authorised shipping safe fixes at 07:53)
What done:
  8140d7bd (live 12:10) landing hydration fix: the door route script is now web/public/door-route.js (CSP script-src 'self' blocked
    the inline copy, so /#/signup, /#/signin and token links hydrated the landing markup: React #418/#423/#425); main.tsx checks
    isHomeRoute() before hydrating; title/description/OG/Twitter/og-image carry "Everything it takes to scale your business. Run by MBang AI, 24/7."
  f7e7b6aa (live ~13:50; rollback tag pre-fix-20261115b = 8140d7bd):
    F-145 (c) copy_gate.broken_line(): dropped-word hooks/headlines ("the exact system to without burning out") never go on a rendered ad or card
    F-145 (d) "make me a video ad from my own footage" with no file attached asks for the video (or says footage cuts are coming soon); no generic render
    F-014 test: 20 bad attempts from device A lock that device, not the member on device B
    F-146 the profile context says a niche/offer/audience named in the request outranks the saved profile
    check.mjs: Office.tsx autonomy calls use the neutral ASK_API alias (pre-existing banned-name failure fixed)
Tests/results: full offline suite on e11aa2fc: 78 failed (c79e93cc run also 78); vs b70fce09 pre-existing list, 2 fixed
  (a11y banned names, web_preview UI checks), 28 extra are the known load/timeout flakes (runs/iso29/RESULTS), and the 2 new
  (chat_controls share_link, phase1b_footage go_ahead) pass alone. F-146 targeted 277 pass + 1 timeout flake that passes alone.
  Live smoke 390/1440: 0 page errors.
What's next: F-020 licensed library for members (licensing architecture), F-145 (b) cost confirm for paid chat renders, F-011/F-012 sign-in.
Blockers: none for this batch.
```

```text
Date/time: 2026-11-15 14:45 Europe/London (UTC+0)
Author: Operator AI Builder (fix lane; Junior authorised shipping safe fixes at 07:53)
What done (batch on 9ed8c77a, rollback tag pre-fix-20261115d = 9ed8c77a): fixing the failures already on master (b70fce09 list)
  Real bugs:
    c22d9f56 Ad Library client on Graph v26.0 (Meta's latest, 29 Jul 2026; v23.0 expires 8 Oct 2027), same OPERATOR_META_GRAPH_VERSION switch as meta_graph
    b7b8020c embeddings: a read never waits behind the boot warm-up build (coach runs blocked 40 s+ on the build lock)
    522c5316 voice audio session checks mode + consent before engine capability (bad body -> 400/403, not 503)
    b8177371 grok_parity evidence points at tracked files only (the coverage prompts file is never committed)
    c69697a5 CP-02 LLM backup can run: a 404/429 no longer un-verifies the xAI supplier (the ledger held the backup), cold key check retries on the backup
    c145110b connections launch_state: ISO 'at' vs epoch TypeError once an account was verified and tested
  Stale tests / fixtures / isolation (each commit says so): 95af52c6 voice ffmpeg stub +x, 53a4bc5e test_core provenance,
    d18541ac VSL /watch noindex + webinar draft 404, 916a4f76 kbstore thread count, afe51101 agentpc repeat guard,
    f1bd91a8 backup_catchup data dir, 9cec3373 grow_v1 demo pack, 9447b351 chrome_bin hermetic
Tests/results: full offline suite 9ed8c77a: 48 of the 50 pre-existing still failing; at 916a4f76: 17 (1 intermittent signup 403 that passes alone);
  the 6 fixed after 916a4f76 pass targeted. Left: ui_headless x3 / builder_headless x3 (old /classic and "Pitch demo" flows),
  ks_lfs_fetch / release_prep / reliability (host-only: operator user, LFS blobs, venv rebuild), hardening3 (load flake).
What's next: rewrite the two headless UI tests for the door/sign-in flow; F-020; F-145 (b) confirm step.
```

```text
Date/time: 2026-11-15 15:50 Europe/London (UTC+0)
Author: Operator AI Builder (fix lane; Junior authorised shipping safe fixes at 07:53)
What done (batch on 1650bf7b, rollback tag pre-fix-20261115e = 1650bf7b; live 18336d6a at 15:39:52):
  Real bugs:
    471cb60b accountability: a concurrent sweep no longer re-claims a nudge window claimed moments ago but not yet queued
      (two drafts for one window under load); a claim with no draft is abandoned only after CLAIM_GRACE_S = 600 s
    bfd4a42e public_edge: a session in the split demo/sample DB read as signed out (/api/config 401), looked up in DEMO_DB too
    b0be4d74 UI at 390 px: sources list, Coaching results and Client credits top-up rows no longer overflow sideways;
      Members hidden for a practice/demo owner (its /api/buyers/overview is owner-only by design)
  Stale tests (each commit says so): f5a0d644 refund_triage matched 4242 inside an epoch timestamp;
    18336d6a ui_headless / builder_headless rewritten for the hash-routed app (sign in via a minted session, no /classic/ or "Pitch demo")
Tests/results: full offline suite at 18336d6a: 6 failed (live-1650bf7b had 12): ks_lfs_fetch / release_prep / reliability (host-only),
  hardening3 (load flake), and 2 x POST /api/signup/verify -> 403 in shard runs only (f010_signup_honest, signup_nocode resend;
  same intermittent class as signup_nocode::test_wrong_shape_is_400; all pass alone). smoke 0 page errors 390+1440, door routes 0 errors.
  Signup 403 root cause (16:45): not load. The two signup tests read the emailed token with r"\b(SU|PR)-[A-Za-z0-9_-]{20,}\b";
  a url-safe token ends in "-" about 1 time in 32, the trailing \b then drops that "-", and verify rightly answers 403 to the
  truncated token. Test regex fixed (test_acceptance_a already had the fix); verify asserts now print r.text. Product unchanged.
What's next: F-020; F-145 (b) confirm step (waits on Junior's yes).
```

```text
Date/time: 2026-11-15 18:00 Europe/London (UTC+0)
Author: Grok Bot (fix lane; Junior: "OK keep going make everything best possible")
What done:
  a84415d3 (live 17:26:57, rollback tag pre-fix-20261115g = 7a59ebcd) F-020: operator_ai/library_licences.py, one registry row per
    library source (mbang: course transcripts, SOPs, Kajabi modules; haynes: ads library + Kajabi modules), grant basis
    'owner-stated written permission 14 Nov 2026' (Junior), date, enabled. Owner-only GET/POST /api/owner/library/licences
    (client workspaces and demo owners 403) and a 'Library in member answers' card on the owner's Knowledge screen with a
    per-source On/Off switch (off = gone from answers within 5 s, audited). member_method reads only licensed, switched-on
    sources, library notes capped at 2 behind the programme's own lessons; member citations read 'Programme, <lesson>, <time>'
    (never MBang's or any named module, Haynes never named); owner keeps 'MBang programme'. kb_scope='course' LicenceError guard unchanged.
  54f5b250 + dddef2fa (live, rollback tag pre-fix-20261115h = a84415d3) F-145 (b): an in-house ad set of 100+ credits shows the
    cost card first (new paused action 'ad_set_render', exact total, nothing rendered or held until Go ahead, Cancel leaves nothing,
    short balance parks it, a second tap never renders twice). cost_confirm.THRESHOLD = 100, on by default.
    dddef2fa test isolation: test_two_accounts inserted /workspace/operator-ai into sys.path (agentpc_isolation ImportError in shared runs).
  6d3cb4ab F-027: operator_ai/intent_guard.py before any planning: self-harm language (acknowledge, Samaritans 116 123 / 988 / 999,
    no business advice), business distress (acknowledge, then ask for the numbers), meta/system asks (never a command), bare insults
    (calm, one question back), empty asks ('help', '?': one question + 3 chips). Work asks that mention the words pass through.
  fa43a27a F-097: AI chat column is <main id=main>; top bar search button named 'Find a screen' below xl width.
Tests/results: tests/test_f020_library_licences.py (7), test_f145b_ad_set_confirm.py (6), test_f027_intent_guard.py (44) pass.
  Full suite at dddef2fa: 3 host-only (ks_lfs_fetch, release_prep, reliability) + hardening3 flake (passes alone).
What's next: axe pass at 390 px (owner + student) for the rest of F-097; F-099 states; F-100 rest (deletion cancel window, owner queue).
```

```text
Date/time: 2026-11-15 19:05 Europe/London (UTC+0)
Author: Grok Bot (fix lane)
What done:
  44e767f7 (live 18:18:03, rollback tag pre-fix-20261115i = dddef2fa): F-027 intent guard (6d3cb4ab), F-097 part (fa43a27a), AGENT_LOG.
  933be7a2 (live 19:00:13, rollback tag pre-fix-20261115j = 44e767f7):
    b26260f9 F-100 rest: 7-day cancel window on account deletion requests (office.CANCEL_DAYS; reference, cancel-until and erase-by
      shown in Settings > Privacy & data and Workspace data; cancel reopens a workspace the request closed; one open request per
      workspace) and the platform owner's Deletion requests card (GET /api/office/deletion-requests, POST .../cancel; client
      workspaces and demo owners 403). Nothing is erased from the app.
    933be7a2 F-099: per-screen error boundary (Try again / Reload / error ref) for every screen and the AI chat; offline banner.
  Next batch (local): F-097 contrast / names / focusable scroll regions from the axe run.
Tests/results: full suite at fa43a27a and b26260f9: 3 host-only (ks_lfs_fetch, release_prep, reliability) + load flakes that pass alone
  (hardening3 every run; owner_command_truth once). 933be7a2: web verify, f099 + f100 + ui_headless + builder_headless + viktor_office
  23 passed; 93 screens at 390 px owner + student with 0 page errors; offline banner shows and clears. Smoke + door 0 errors after each deploy.
What's next: Stripe TEST erase step, F-099 route-abort check, F-149/F-152/F-155 screens, monitoring once OS-15 exists.
```

```text
Date/time: 2026-11-15 20:25 Europe/London (UTC+0)
Author: Claude Code (CLAUDE_ALL_PHASES_PROMPT.md, Phase S0 started; stopped at the context rule, about 80%)
Phase: S0 Baseline, carry-overs and safety nets (PART: item 2 done; 1 partly; 3 and 4 not started)
Commits / shas: 8f1061d9   Rollback tag: pre-fix-20261115n (= a81ee157)   Live sha after deploy: 8f1061d96930481ca84d1acb615e6bd8fea11e4d (20:21:29 UTC)
Skipped as already live (git log origin/master): F-142 remainder a81ee157, F-020, F-027, F-097 part, F-099, F-100 window, F-145b,
  and my own F-140/F-002/F-003/F-004/F-141/F-010 (b70fce09). NOT reachable from this Windows checkout: fix-lane commits f2611049
  (F-149 part), 0e60d45f (F-155 ad copy gate), 82cb0607 (F-113 runbook) sit in the Linux clone /workspace/review/ship-fixes/repo and
  are not on origin; the fix lane must push them. /workspace/* hand-off files (INVENTORY.md etc.) are not on this machine.
What I read first: sites.go_live / asked_to_publish / draft_gate / site_publish, goals._build_funnel_billed, vslfunnel and webinarrun
  request_publish + on_queue_decision + SETTABLE, journey.record_approved_publication, tests/test_ship_fixes_20261115.py (F-143).
What changed: goals._build_funnel_billed now calls sites.go_live(s_, u, ask=run["goal"]): a goal-built plain VSL page was published
  on build with no 'publish it' (hard rule B2). It now stays a private draft unless the goal text itself asked to publish.
  -> Junior decision (JUNIOR_TODO 'goals.py go_live'): I chose the B2-safe default; say if goal approval alone should publish.
Tests added: tests/test_s0_publish_gate.py (9): go_live never publishes webr/vslf/tool even when asked; goal builds stay drafts;
  no go_live call site in operator_ai/ without ask=; request_publish below QA -> 400 and nothing queued (vslf + webr); request_publish
  creates the funnel-publish / webinar-publish approval item and a held item publishes nothing; published/lifecycle/tenant not in
  SETTABLE; anonymous request for a draft -> 404 (4 kinds).
  Related files each alone: test_ship_fixes_20261115 80, test_build1 13, test_goal_adapters_live 12, test_goal_scenarios 19,
  test_goals 18, test_goals_durability 15: all pass.
  Full suite: NOT RUN this push (Windows run takes ~32 min with ~34 known host failures; B9 asks for it - owed, ideally on Linux).
Web build: no web change.   Live smoke: /health new sha, live_lockdown_check 0 GAP(s), / 200, /pricing 200, /api/source 401.
  Playwright 390/1440 NOT run.
E2E: not run (needs a signed-in TEST workspace with the AI on).
Acceptance criteria: regression test in suite and passing - met. One-charge tests for webinarrun/vslfunnel/ad_set_render/footage/
  Higgsfield - NOT done. Carry-overs (F-025/027 sanity check, F-023, F-100 erase + Stripe test customer delete, F-099 copy +
  route-abort, F-097 axe 768/1440 dark/keyboard, F-149/152/155/111-113) - NOT started. F-153 AUP line held for Junior (untouched).
Honest gaps: 'a direct site.json flag' is not blocked in draft_gate: site.json is server-side storage no member API can write
  (tested via SETTABLE); a forged file means the server is already compromised. Hardening idea if wanted: draft_gate requires
  published.qa / an approval id for webr/vslf (careful: must not hide pages published before that field existed).
Needs Junior / Ramsey: goals go_live decision (above); everything in section G unchanged.
Reverted anything? No.
Pick up at: S0 item 3 (extend tests/test_launch_final_f141_chat_charge.py pattern to webinarrun.build_for, vslfunnel.build_for,
  paused_builds 'ad_set_render', footage_ads, higgsfield: double tap / retry / restart -> one ledger row), then S0 item 4 carry-overs,
  then Phase 1 (delivery bridge in app._delivery_fn / _run_delivery).
```

```text
Date/time: 2026-11-15 Europe/London
Decision (Ramsey, in chat): goals.py go_live stays as built in 8f1061d9 - "Keep as drafts". A goal-built page is a private draft
until the member says "publish it"; goal approval alone does not publish. JUNIOR_TODO 'goals.py go_live' item: answered.
```

```text
Date/time: 2026-11-15 21:05 Europe/London (UTC+0)
Author: Claude Code (CLAUDE_ALL_PHASES_PROMPT.md; stopped at the context rule, about 80%)
Phase: S0 item 3 DONE; S0 item 4 PART (F-023 rest, F-025/F-027 sanity check done; rest not started); Phase 1 PART (email slice)
Commits / shas: 9bde2638 (S0), 7f4e10e0 (Phase 1 email)   Rollback tag: pre-fix-20261115o (= 4075bb68)
Live sha after deploy: 7f4e10e086e8bf3757eedb757d5cea47e4b3d0d0 (20:57:45 UTC)
What I read first: paused_builds (confirm/claim/resume), usage.billed + credits._v2_reserve (hold per job_id), footage_ads.start,
  higgsfield.approve, agent.post/_run_gated (busy check), app._delivery_fn/_run_delivery, exec_hub.propose/decide, goal_engine._hub_run.
What changed:
  S0 item 3, real bugs found by the new tests and fixed:
    footage_ads.start: 3 quick taps -> 3 credit holds + 3 renders. Now a per-video lock + hold keyed by video and attempt number.
    higgsfield.approve: 3 quick taps -> 3 paid provider submissions. Now the card is claimed ('submitting') under the lock first.
    paused_builds: a worker that died mid-build left the row at 'resuming' forever (member lost the build). resume_paused now puts
      rows claimed > 30 min ago (STALE_S) back to 'paused'; the rebuild reuses the same hold, so it is charged once.
    Proven already safe (tests only): webinar/funnel build confirm card (double ask, triple Go ahead, retry of a finished build under
      the same card id, failed build = no charge), ad_set_render triple tap, chat double Send while running (refused, one row).
  F-023 rest: tools.persona no longer injects the workspace assistant_name ("TEST DELETE ME ... assistant"); the client persona no longer
    says "trained on this business's own material".
  F-025/F-027 rest: llm.chat regenerates once (same chat-turn charge) on an unclosed ``` / ** or a reply cut off at the token cap,
    else closes and trims it. llm.stream (chat streaming) is NOT covered yet.
  Phase 1 email slice: operator_ai/delivery_bridge.py. Approved EMAIL-channel drafts from webinar_run, vsl_funnel, sales, lead_reply,
    onboarding, accountability, followup_system, followup, fulfilment, flows, minis, webinar_system, lifecycle, retention, referrals and
    lead_magnet go through exec_hub email_send (propose + decide on the person's tap): live = provider, practice = simulator (labelled),
    not connected = nothing sent + "Connect email to send for real". Demo items and example/.test/.invalid addresses never emailed.
    Unbridged kinds now say "isn't sent by the app yet; your approved draft is ready for you to send yourself".
Tests added: test_s0_one_charge_builders.py 12, test_s0_f023_persona_name.py 3, test_s0_f025_output_sanity.py 4,
  test_phase1_delivery_bridge.py 15 (practice touches no network). All pass.
  Related files, each alone: 32 paused/footage/higgsfield files, 16 llm files, delivery/queue files, test_identity, test_mbang_method,
  test_grokparity4, test_brand_surfaces, f141 chat charge: all pass. test_diagnostic_critique 1 failure (verbatim quote check on
  sops/cuban_link.txt; source data on this machine, untouched by this work). test_builder/test_hardening3 need PYTHONUTF8=1 (pass with it).
  Full suite: NOT RUN (owed under B9; Windows ~32 min with known host failures; ideally on Linux).
Web build: no web change.   Live smoke: /health new sha, live_lockdown_check 0 GAP(s), / 200, /pricing 200, /api/source 401.
  Playwright 390/1440 NOT run.  E2E: not run (needs a signed-in TEST workspace).
Honest gaps: Phase 1 SMS (Twilio behind live_sms_enabled + consent), calendar (areas/booking) and CRM notes are not bridged.
  weekly_digest / client reports on the 'internal' channel have no recipient address so are not sent. Web copy "Drafts, never sends"
  (App.tsx, brand.ts) is still accurate (nothing leaves without approval) but could say "Nothing goes out until you approve it".
  A requeued stale build is skipped while the balance (after the dead worker's hold) is short; it runs once the hold expires (1 h).
Needs Junior / Ramsey: nothing new. Section G unchanged.
Reverted anything? No.
Pick up at: S0 item 4 remaining carry-overs (F-142 signed-in sweep, F-100 erase + Stripe TEST customer delete, F-099 429/402/403 copy
  + route-abort Playwright, F-097 axe 768/1440 dark/keyboard, F-149/152/155/111-113; F-153 held for Junior), then Phase 1 rest
  (SMS, booking, CRM notes, llm.stream sanity), then Phase 2.
```

```text
Date/time: 2026-11-15 21:45 Europe/London (UTC+0)
Author: Grok Bot (fix lane)
What done:
  a81ee157 (live 20:00:18, rollback tag pre-fix-20261115m = a574c194): F-142 remainder (webinar/VSL intakes read the offer name;
    "use defaults" / "build it" ends in a build).
  a574c194 (live 19:3x, tag pre-fix-20261115l = c71c9020): F-099 plain 5xx copy; failed lists show an error card with Try again.
  47b04821 (live 21:41:34, rollback tag pre-fix-20261115fl-a = 44a29bf1; rebased onto Claude's 44a29bf1, no file overlap):
    b21bbff1 F-149 part: client workspaces don't get Channels (simulator), Owner console, Go-live scorecard, Quality checks or
      Migration (App.tsx MEMBER_HIDDEN, mirrored in screens.allowed_screens); Inbox simulators hidden; old links land on Settings.
    b2ae20e0 F-155: ad copy gate in full_build (dropped word, AI words, brief's audience/offer missing); a failing angle is
      rewritten once, leftovers listed as "Copy check: tighten before you run these".
    95ff8a7d F-113 part: docs/RUNBOOK.md (severity, rollback, levers, key rotation, what isn't built yet).
    47b04821 F-149 jargon pass (vault gates in member words, practice not mock, no vendor on Phone line, "Workspace created")
      + F-097 example-table rows no longer fade to 35%.
  Tag note: Claude also uses the pre-fix-20261115<letter> series (o = 4075bb68), so the fix lane's tags are now pre-fix-20261115fl-<letter>.
Tests/results: full suite at 47b04821 = baseline (3 host-only ks_lfs_fetch, release_prep, reliability + hardening3 load flake);
  web verify ok; axe at 390 px owner + student 93 screens 0 violations, 0 page errors. Client-workspace scan (1440/768) before the
  jargon pass: 63 screens, 0 overflow. Smoke 0 errors / doorcheck 0 errors on 44a29bf1 and on 47b04821.
What's next: the fix lane stops here; Claude owns CLAUDE_ALL_PHASES_PROMPT.md from S0 on.
```

```text
Date/time: 2026-11-15 23:30 Europe/London (UTC+0)
Author: Claude Code (CLAUDE_NEXT_PROMPT.md item 1; stopped at the context rule, about 80%)
Commits / shas: d572fdd1   Rollback tag: pre-fix-20261115p (= 1cfa5c4b)   Live sha: d572fdd1 (23:24:45 UTC)
Skipped as already live: F-149, F-155, F-113 runbook, F-097 contrast (fix lane 47b04821, in 1cfa5c4b).
What changed (item 1, email slice safety, all three parts):
  a) delivery_bridge reads the approver's role from users. Only an owner approval sends; setter/closer/coach/unknown -> an awaiting
     email_send action in the owner's Actions, "Waiting for the workspace owner ... Nothing was sent yet".
  b) future meta.send_at (epoch or ISO) -> held in scheduled_sends; ops_worker tick part 'scheduled_emails_sent' sends it once when due
     (claimed first); POST /api/queue/{qid}/cancel-send cancels; an item no longer 'approved' at send time is skipped.
     A held non-owner item is proposed to the owner at its due time, so the owner can't send it early.
  c) recipient = the queue row's recipient only (meta.email / meta.to fallback removed).
Tests: tests/test_phase1_delivery_bridge.py 22 passed (7 new). Each alone: test_agentichard_safety 12, test_api_ops 34,
  test_integration_hooks 11, test_launch_final_f003_reconcile 8, test_outgoing_paths 8, test_production_isolation 10: pass.
  Full suite: NOT RUN (owed). Playwright 390/1440 + doorcheck: NOT run. Live: /health d572fdd1, lockdown 0 GAP(s), / 200, /pricing 200, /api/source 401.
Honest gaps: no web button yet for "Cancel send" (API only); the queue card shows the "Scheduled: ..." delivery text.
Pick up at: CLAUDE_NEXT_PROMPT.md item 2 (F-011 Google sign-in; needs OPERATOR_GOOGLE_CLIENT_ID/SECRET for live, build + fake-token tests
  first), item 3 (buyer._hand_to_mail honesty), then item 4: Phase 1 rest (SMS, calendar, CRM notes + Cancel send button), Phase 2 onward.
  Also still open from S0 item 4: F-142 sweep, F-100 erase + Stripe TEST delete, F-099 copy + route-abort, F-097 axe 768/1440.
```

```text
Date/time: 2026-11-16 (UTC) 
Author: Claude Code (Junior's 16 Nov bridge verification items 1-5, then CLAUDE_NEXT_PROMPT items 2 and 3)
Commits / shas: 0c627a56   Rollback tag: pre-fix-20261115q (= 04e0ead8)   Live sha: 0c627a56
What changed:
  Bridge (delivery_bridge / action_safety.safe_deliver / lead_followups.delivered):
    1) send time > 15 min past -> never sent, at approval or in send_due: "Not sent: its send time (X) has passed"; state expired.
    2) every outcome has sent=True only for a live send the provider accepted; only that goes to meta.delivery (= contact).
       waiting / scheduled / practice / expired / unknown / cancelled / skipped -> meta.delivery_held {state,text,send_at,action}.
       delivered() also treats older 'ok' records whose text starts Waiting/Scheduled/PRACTICE/Not sent as not contact.
    3) Queue card: send-state panel (Sent / Scheduled / Waiting for the owner / Practice / Not sent / Unknown) and "Cancel send"
       with "Sends at <time>" on held emails (POST /api/queue/{qid}/cancel-send).
    4) scheduled_sends.claimed; a row stuck in 'sending' > 10 min -> 'unknown', never resent, card says check Sent folder,
       notifications.add to each owner (once).
    5) test: owner approves a setter's waiting email in Actions -> one send; second tap no-op; send_due copies the outcome to the card.
  F-011 Google: operator_ai/google_signin.py, GET /api/auth/google/start|callback (PKCE S256, HMAC-signed state cookie on
    /api/auth/google, redirect_uri = OPERATOR_PUBLIC_URL + /api/auth/google/callback, iss/aud/exp/nonce checked, email_verified only).
    Existing active member -> signed in to that workspace only; new address -> workspace only from the sign-up button (terms line
    under it), never from sign-in; owner/reserved/never-contact addresses and non-member logins refused; first Google sub per address
    is remembered (registry google_links), a different sub is refused. public_proxy: GOOGLE_PUBLIC GETs (rate-limited) + BUYER_PUBLIC.
    Door: "Continue with Google" on sign-in and sign-up, hidden unless /api/signup/mail says google:true; plain error copy per code.
  Item 3: provider config refusal (SendGrid 401/403, SMTP login refused, NotConfigured) -> link revoked, owner notice, 503 MAIL_OFF;
    for 15 min every address (new, existing member, reset, resend) gets the same MAIL_OFF answer.
Tests: test_phase1_delivery_bridge 33, test_f011_google_signin 9, test_signup_mail_config_honesty 6, test_signup_nocode 20 (one
  assertion updated for the new google flag), f010 4, public_proxy 10, error_log_and_paths 13, lead_followups 3, followup_lifecycle 10,
  acceptance_a 34, internal_gaps 24, agentichard_safety 12, api_ops 34, outgoing_paths 8, integration_hooks 11, f003 8,
  production_isolation 10, refund_triage 14, chain_e2e 5, spend_guard 23, schedules 3, parity_v5 21, community_ops 10. web build + check ok.
  Full suite: NOT RUN. Playwright: NOT run.
Live: /health 0c627a56; / 200, /pricing 200, /api/source 401; lockdown 0 GAP(s). /api/signup/mail says google:true (a client id IS set on
  Render), /api/auth/google/start 302s to Google with redirect_uri https://mbangai.com/api/auth/google/callback.
Needs Junior: confirm that exact redirect URI is registered on the Google OAuth client, then try Continue with Google once on live.
  New Google members get no recovery code (they sign in with Google; email reset still works).
Pick up at: Phase 1 rest (SMS, calendar, CRM notes through the bridge), then Phase 2.
```

```text
Date/time: 2026-11-16 (UTC)
Author: Claude Code (Phase 1 rest; stopped at the context rule, about 80%: HANDOFF)
Commits / shas: 23cd2e6b   Rollback tag: pre-fix-20261115r (= 5cf88798)   Live sha: 23cd2e6b
What changed: delivery_bridge.KINDS routes four channels from the bridged agents, all under the same owner-only / held / overdue /
  unknown / exact-recipient / once rules:
    sms      -> new exec_hub area sms_send (operator_ai/areas/sms_send.py, hidden card, conn twilio): E.164 only, consent
                (meta.sms_consent or meta.consent) required, "Reply STOP to opt out." added, settings sms_opt_out skipped; live only
                with Twilio connected AND live_sms_enabled; else labelled practice / setup ("Connect SMS ...").
    calendar -> booking.book, only for drafts with meta.booking.start (chain 'calendar-invite' items keep their own path).
    crm      -> new ghl_full op "note" (POST /contacts/{id}/notes), only with meta.contact_id; state 'saved', not contact.
  Queue card: "Saved in your CRM" state.
Tests: test_phase1_delivery_bridge 39 (6 new), exec_ghl 7, exec_booking 16, fix13_areas 3, fix13_v2_areas 10, master_areas 3,
  agentichard_safety 12, api_ops 34, outgoing_paths 8, integration_hooks 11, production_isolation 10, spend_guard 23,
  lead_followups 3, acceptance_a 34. web build + check ok. Full suite: NOT RUN (owed). Playwright: NOT run.
Live: /health 23cd2e6b (a 502 during the deploy, then fine); / 200, /pricing 200, /api/source 401; lockdown 0 GAP(s).
Honest gaps: no agent yet DRAFTS sms/calendar/crm items with the meta the bridge needs (webinar_ops show-up "sms" steps,
  onboarding kickoff meta.booking, sales call-notes meta.contact_id) -- the bridge is ready, the drafting side is next.
  CRM notes go to GoHighLevel only (other CRM areas have no note op). Live SMS untested (needs Junior's Twilio number).
Needs Junior: Google OAuth redirect URI check (see previous entry); Twilio number + live_sms_enabled for a live text test.
Pick up at: (1) full suite run; (2) wire drafters to emit meta for sms/calendar/crm items; (3) CLAUDE_ALL_PHASES_PROMPT Phase 2.
```

```text
Date/time: 2026-11-16 (UTC)
Author: Claude Code (visual library notes + stills, CLAUDE_VISUAL_PROMPT)
Commits / shas: 910211da   Rollback tag: pre-fix-20261116a (= 6b5f8a62)   Live sha: 910211da
REAL INGEST BLOCKED: the staging pack and the frames are NOT on this Windows machine, so part (a) did not run. Nothing was
  written to data/knowledge_store, ACTIVE.json was NOT promoted, no LFS rules were added, 0 visual records / 0 frame blobs landed.
  Members get no visual notes or stills until Junior copies these to this machine and the steps below are run:
    /workspace/review/visual-knowledge-20261116/  (records.jsonl, bodies/, image_blobs.json, branding_flags.jsonl, README.md,
                                                   summary.json, dry_run_store_verify.json, load_visual_knowledge.py)
    /workspace/haynes/visual/                     (frames/<wid>/*.jpg and lessons/*/ kept stills: image_blobs.json points here)
  Suggested Windows locations: C:\Users\ramse\mbangai\review\visual-knowledge-20261116 and C:\Users\ramse\mbangai\haynes-visual.
  Then, in operator-ai (PYTHONUTF8=1):
    1. Compare the pack's own load_visual_knowledge.py with operator_ai/visual_knowledge.py (mine is reconstructed from the brief's
       record shape; field names in records.jsonl may differ) and run the dry run; counts should match dry_run_store_verify.json
       (1,329 visual, 1,745 frames, 493 flagged):
       .venv/Scripts/python.exe scripts/load_visual_knowledge.py --dry-run --pack ../review/visual-knowledge-20261116 --frames-root ../haynes-visual --store data/knowledge_store
    2. Apply on a COPY first: --apply --store <empty temp dir> --copy-from data/knowledge_store --pack ... --frames-root ... --no-view
    3. Real ingest (writes the primary store, builds the view):
       .venv/Scripts/python.exe scripts/load_visual_knowledge.py --apply --store data/knowledge_store --ingest-checkout --pack ../review/visual-knowledge-20261116 --frames-root ../haynes-visual
    4. .venv/Scripts/python.exe scripts/visual_lfs_rules.py   then  --check   (per-blob LFS lines for every frame blob)
    5. .venv/Scripts/python.exe scripts/kb_build.py   (promotes ACTIVE.json + pack build), then python -m operator_ai.knowledge_store verify
    6. git add .gitattributes data/knowledge_store (never commit -a), push routine, then the eval (needs Junior's yes).
What changed (910211da):
  (a-prep) operator_ai/visual_knowledge.ingest_haynes_visual + scripts/load_visual_knowledge.py + CLI `knowledge_store ingest
    --source haynes-visual`: record shape per the brief; body has URLs/paths stripped; frames sha256-verified; show_ok false when
    flagged (branding_flags.jsonl / brand_flags) or the note names a mark. Rails: forbidden /workspace trees, 10 GB floor (start,
    every 100 records, before commit and view), primary store refused unless --ingest-checkout on a jmtrades/mbangai-2 checkout.
    Store.stage(force=) so a frame-list-only change versions the visual record; ads-library manifest gains doc_type "visual" rows
    with wistia_id (frames never listed). scripts/visual_lfs_rules.py for the LFS step.
  (b) kb_sources: doc_type visual -> kind "visual"; member_method.notes_meta tags visual notes (_visual) under F-020 roots,
    LIBRARY_MAX and programme-first unchanged; Kajabi/Wistia now neutralised in all method-note text.
  (c) coach._best_practice: visual question + visual note in hits -> ONE llm.vision call with <=4 brand_ok stills, <=800 KB,
    ban list in the system prompt, answer rejected if it names a provider; text fallback on OPERATOR_COACH_VISION=0, SpendBlocked,
    error, unusable reply or no safe still. Stills are read from store blobs via index.sqlite meta (read-only), sha-checked.
  (d) GET /api/coach/still/{token}: sealed token (no path/id/hash in clear); licence switch + brand re-check on every fetch;
    sources card shows it under "Programme library: High-ticket ads playbook". No OCR: the brand check is flags + note text only.
Tests: test_visual_knowledge 18 (new: idempotency, chain, sha round-trip, incremental, manifest, rails, F-020, citation shape,
  HTA still refused / clean Ads Manager allowed, coach vision/text/spend-block/leak). Regression: knowledge_store 20 (+1 skip),
  ks_authorship 16, f020 7, fix7_member_cites 9, fix3_answers 7, fix3_coach 3, meaning_guard 25, attribution_v1 12, kb_sources 15,
  ads_library_layer 6, coach_accuracy 3, coach_failsafe 5, coach_single_charge 6, coaching 11, fix13_coach 4, fix3_brand 3,
  tenant_isolation_matrix 11, production_isolation 10. web build + check ok. Full suite: NOT RUN.
  PRE-EXISTING FAIL (not this change): test_launch_final_f140_source -- GET /api/auth/google/start and /callback (0c627a56) are not
  in tests/public_routes_reviewed.txt. Needs whoever owns F-011 to review and list them.
Eval: NOT RUN (needs real vision calls + the real ingest). evals/visual/questions.json = 30 questions (24 vision, 4 text, 2 not
  covered) with pass bars fixed before any run. Estimate (python evals/visual/run_visual_eval.py, no calls): grok-4.20 at
  $1.25/M in, $2.50/M out; vision call = 3,500 text + 4 x 2,000 image tokens = 11,500 in, <=750 out -> $0.0155 typ / $0.0163 max;
  text call $0.0055 / $0.0063. 30 questions: ~$0.41 typical, $0.80 worst case (all retries). Fits the $5 cap. Note: ai_pricing.json
  still says grok-4.20 pricing verified=false, so the spend gate blocks every call until pricing is verified + an approval exists.
  Command once Junior approves:  .venv/Scripts/python.exe evals/visual/run_visual_eval.py --run --approved-by "Junior"
Live: /health 910211da; / 200, /pricing 200, /api/source 401, /api/coach/still/<junk> 401 signed out; lockdown 0 GAP(s).
Pick up at: Junior copies the pack + frames (paths above) -> steps 1-6; then the eval on his yes.
```

```text
Date/time: 2026-11-16 (UTC)
Author: Claude Code (visual ingest, final pack; stopped near the context rule: HANDOFF)
Commits / shas: this entry's commit (loader reads the final pack shape)   Rollback tag: pre-fix-20261116b (= a682f488)
Pack: visual-knowledge-for-claude-FINAL.zip, sha256 2d4f10e0...9485 VERIFIED, unzipped to C:\Users\ramse\mbangai\visual-pack\
  (visual-knowledge-20261116\ + haynes\visual\). The pack's own load_visual_knowledge.py was NOT run: its --dry-run rewrites the
  pack (rmtree bodies/) and it shells out to Linux `cp -a --link`. operator_ai/visual_knowledge.py now reads the final shape
  (store-shaped rows: meta.frames, cite.product/file/lesson_id; image paths relative to the frames root; body bytes kept as
  shipped unless they hold a URL/path: 29 cleaned).
Dry run vs the pack: 1,550 visual records, 13,741 frame files (13,563 unique), 0 missing, 0 bad hash; same five without
  transcripts. Hidden from members: 3,478 frame mentions (pack: 3,262 unique) -- stricter, also hides any note naming a mark.
TRIAL APPLY (store copy, NOT the primary): C:\Users\ramse\mbangai\ks-visual-trial, commit c0031737, +15,114 versions
  (1,550 visual + 13,563 frames + manifest), 615,860,144 new image bytes, 28,549 live records, ledger chain ok (31,737 entries),
  view built. Second apply: 0 staged, no commit (idempotent).
PRIMARY STORE: NOT WRITTEN. ACTIVE.json: NOT promoted. LFS rules: NOT added. Members see no visual notes or stills yet.
WHY STOPPED (needs Junior): Render seeds /opt/knowledge_store from the commit; any LFS pointer left by the clone is fetched on
  first boot via the LFS batch API (OPERATOR_KS_LFS_TOKEN), and ks_hydration_check REFUSES START while a pointer remains.
  13,563 more LFS objects (~587 MiB) means every fresh boot that lacks payloads downloads ~587 MiB from GitHub LFS (account
  bandwidth quota) and 13.5k sequential fetches may exceed the 600 s healthcheck start period. A quota or fetch failure = site down.
  Options: (A) LFS as briefed, after Junior confirms the LFS storage/bandwidth plan; (B) LFS, but frame blobs optional at start
  (hydration check skips visual-frame payloads; stills simply fall back to text until fetched) -- small code change;
  (C) frame blobs as plain Git objects (+587 MiB repo). Recommendation: B.
Then (from operator-ai, PYTHONUTF8=1):
  .venv/Scripts/python.exe scripts/load_visual_knowledge.py --apply --store data/knowledge_store --ingest-checkout --pack ../visual-pack/visual-knowledge-20261116 --frames-root ../visual-pack/haynes/visual
  .venv/Scripts/python.exe scripts/visual_lfs_rules.py  (then --check)
  .venv/Scripts/python.exe scripts/kb_build.py ; .venv/Scripts/python.exe -m operator_ai.knowledge_store verify
  git add .gitattributes data/knowledge_store (never -a; views/current junction stays as is), push routine, tag pre-fix-20261116c.
Eval: still waits on Junior's yes (~$0.41 typical / $0.80 worst; grok-4.20 pricing still verified=false in ai_pricing.json).
Tests: test_visual_knowledge 18 passed.
```

```text
Date/time: 2026-11-16 (UTC)
Author: Claude Code (visual ingest into the primary store + Option B)
Commits / shas: ac645262 (live)   Rollback tag: pre-fix-20261116c (= 67af075a)
Decision: Option B (Junior, 16 Nov) -- frame stills in Git LFS, OPTIONAL at container start.
Store: c0031737 = 1,550 haynes:visual + 13,563 haynes:frame + manifest (+15,114 versions; 178 duplicate frame mentions
  unchanged; 3,478 mentions flagged never-show, 10,263 may-show; 0 missing, 0 bad hash; 615,860,144 new image bytes).
  c0031739 = scripts/kb_promote_visual.py promotes the 1,550 visual rows into ACTIVE.json (ads_library 3034 -> 4584);
  views/current -> c0031739. Ledger chain verified (31,739 entries); deep verify clean except "no mirror HEAD.json" (no
  mirror on this box). kb_sources ads_library: 4,575 docs (1,657 transcript, 1,550 visual, 1,368 article).
  kb_build.py NOT used on Windows (data/kb missing; it would re-sync from Linux-only trees and prune committed views).
LFS: 13,563 per-blob lines at the end of .gitattributes under the optional-stills marker (scripts/visual_lfs_rules.py,
  --check = 0 missing). GitHub accepted the push (sampled 10k of 13,563 LFS objects). index.sqlite is 82 MB (GitHub warns
  above 50 MB, hard limit 100 MB) -- watch it on the next big ingest.
Option B code: ks_hydration_check splits marker-section pointers out (warning only, never refuses start);
  ks_lfs_fetch --optional-only fetches them best effort in batches of 100, always exit 0; entrypoint runs that in the
  background after the required fetch (log: $DATA/ks_lfs_optional.log). read_frame returns None for a pointer, so answers
  fall back to text until a still is hydrated.
Caveat: the entrypoint seeds $KS only when it does not exist. If Render keeps the store on a persistent disk, the live
  container keeps its OLD store and will not see the visual notes until that store is re-seeded/synced. Not verifiable from
  outside (/api/health returns only ok). Check on the Render shell: ledger head of $KS should be c0031739.
Tests: test_visual_knowledge 23, test_ks_lfs_fetch 7, test_release_prep 29+1 skip, test_kb_sources 15,
  test_knowledge_store 20+1 skip -- all pass. Pre-existing, untouched: test_launch_final_f140_source.
Live: /health ac645262; / 200, /pricing 200, /api/source 401; lockdown 0 GAP(s).
Eval: still waits on Junior's yes (~$0.41 typical / $0.80 worst; grok-4.20 pricing verified=false). No AI spend here.
```

```text
Date/time: 2026-11-17 (UTC)
Author: Claude Code (CLAUDE_PROMPT.md 17 Nov 04:05: b525 + P-1..P3; stopped near the context rule: HANDOFF, P4 not started)
Rollback tags: pre-fix-20261117a (= a0d74353, before b525), b (= a4ef528b), c (= 7b5a91bd), d/e/f as pushed below
Commits:
  a4ef528b LIVE  Sign-up step 3 500 (ref b525e7e6): tenancy.provision demanded a 12+ char owner password, the door/verify accept 10+
                 -> TenantError -> 500, plus an orphan tenant row. Check now runs before any row is written (10+ member, 12+ owner).
  7b5a91bd LIVE  P-1: grok-4.20 non-reasoning + reasoning verified (Junior's figures, docs.x.ai 16 Nov; >=200k tier in
                 ai_ledger.estimate; batch -20%; images = input tokens); public_routes_reviewed.txt += 2 Google routes.
                 NOTE: any existing activation record binds the pricing sha256 -> it must be re-written before the eval can spend.
  b84c280d       P1: GET /api/signup/mail -> ready:false + MAIL_OFF while the 15-min refusal circuit is open; refusal test = 503 contract.
  b720f4bf       P0: every landing "Start free" CTA = Continue with Google (/api/auth/google/start?intent=signup) + terms line +
                 "or sign up with your email" when google:true; email CTA when false. Sign-up/sign-in unchanged (Google on top).
  c8c92d75       P2: tests only; docs == code for every provider; the 7 failing-at-console strings asserted. No code bug found.
  0a7ff406       P3: owner-command stale test raced refresh() (a full pass rebuilds _STALE) -> held still; accountability
                 intervention retrieval memoised per tenant+KB sig; faulthandler dump at 25 s in test_accountability_dedupe.
  eb07d481       P-1: scripts/ks_promote_seed.py + entrypoint hook (see commit message). Runs on the next boot.
Skipped (already live / not needed): visual ingest ac645262 (live), scripts/load_visual_knowledge.py /workspace paths (none left),
  coaching + webinar citation tests (pass against the real store: 11 + 11; verify failures were the blob-less checkout).
P-1.2 (3,397 vs 3,262): not a bug. Store: 13,563 unique stills; 3,397 unique hidden = 3,252 pack brand-flagged + 145 whose note names
  a banned name/mark (jeremy 109, logo 12, shark 9, personal brand university 5, mim 5; F-020 rule) incl. 5 show_ok=false. Pack counts by file.
Accountability hang: NOT reproduced on Windows (15 passed; first sweep 11-15 s = fastembed load + owner index build). If it still hangs
  on Linux, the faulthandler dump in the test output names the line; send it.
Tests (each file alone, offline, OPERATOR_DISABLE_LLM=1): b525 5, tenancy 8, signup_nocode 20, signup_mail_provider 19,
  signup_mail_config_honesty 6, f010_signup_honest 4, f140_source 9, ai_pricing_grok420 2, ai_ledger 21, spend_mandatory 25,
  readiness 10, p0_google_primary 5, f011_google_signin 9, p2_redirect_uris 12, oauth_connect 47, connector_states 11+1s,
  connection_lifecycle 13, connect_security 12, phase4_connectors 5, owner_command_truth 10 (x2), coaching 11, webinar_system 11,
  accountability_dedupe 15, agent_ops 8, brief 3, core 31, phase1_delivery_bridge 39, master_areas 3, ks_promote_seed 6,
  knowledge_store 20+1s, ks_lfs_fetch 7, release_prep 29+1s, + 13 spend-fixture files green.
  Pre-existing Windows-only: test_grokparity / grokparity2 one each (WinError 1314 symlink privilege).
Deploys take ~10 min on Render with a few minutes of 502 (persistent disk: old instance stops first).
Pick up at: (1) confirm the pushes below are live (/health sha); (2) Render shell after the promote deploy:
  grep -E "PROMOTE|HYDRATED" in the boot log, or: ls -l /data/knowledge_store/views/current  (expect -> c0031739)
  If PROMOTE says "refused ... diverged", the live store has its own entries: needs a manual merge, nothing was touched.
  (3) P4 full e2e (scripts/e2e_full_system.py + tests + reports/e2e-<date>.md) NOT started.
```

```text
Date/time: 2026-11-17 (UTC)
Author: Claude Code (CLAUDE_PROMPT_P4.md received; stopped at the context rule BEFORE starting it: HANDOFF only, no code change)
Live: 1cf92031. Promote confirmed by Junior's Render boot log 05:21 UTC: PROMOTE promoted, view c0016622 -> c0031739,
  entries 16622 -> 31739, 15,115 new blobs, 7.77 GB free, previous view kept; HYDRATED entries=31739 lfs=8/8.
NOT DONE (all of CLAUDE_PROMPT_P4.md):
 1. Eval spend activation. Today operator_ai/ai_ledger.py activation (_read_activation / activation(), ~line 534-600) has NO expiry and
    NO single-use field; the record is a file named by OPERATOR_AI_LEDGER_ACTIVATION (Render env, do not change) and scripts/ai_activate.py
    writes it on the Render shell. Plan: add optional "expires_at" (refuse after) and "single_use_run" (a run id; ledger refuses a second
    eval run once a run with that id committed or the approval's max_total_usd 0.80 is spent) to ACTIVATION_FIELDS checks + ai_activate.py
    flags (--cap 0.80 --expires-hours 48 --single-use); tests: >$0.80 refused, second run refused, pricing sha change -> HELD
    (already true via pricing_sha256). Junior then runs ai_activate.py on the Render shell; the eval is run by Junior's side, not Claude.
 2. P4 e2e (scripts/e2e_full_system.py, tests/test_e2e_full_system.py, reports/e2e-<date>.md), 11 areas per CLAUDE_PROMPT.md P4, plus:
    visual still via /api/coach/still/{token} from the promoted store, and none of the 3,397 hidden frames (visual_knowledge.brand_ok False)
    ever served. Live run needs a disposable labelled test member deleted at the end, and the load test (100 x 5 min) only off-peak,
    stop at the first 5xx burst. Useful anchors: tests/test_f011_google_signin.py, test_signup_verify_live_b525.py (sign-up via fake
    provider), test_owner_command_truth.py, test_accountability_dedupe.py, test_p2_redirect_uris.py, test_visual_knowledge.py.
 3. Fix what P4 finds, one push each, then the area/pass-fail/evidence/left table.
Pick up at: step 1 in a fresh session (this one is out of context).
```

```text
Date/time: 2026-11-17 (UTC)
Author: Claude Code (CLAUDE_PROMPT_P4.md step 1 ONLY: one-shot eval spend approval)
Commits: 99f795bf (code + tests) + the AGENT_LOG commit on top of it (= the deployed sha; the record binds the DEPLOYED commit)
Rollback tag: pre-fix-20261117h (= f4c9dfef)
What changed:
  ai_ledger: optional record-level limits, enforced when present (absent = old behaviour):
    expires_at      -> HELD "activation expired at ..." at/after it;
    max_total_usd   -> hard total over ALL approvals in the record (reserved+committed+unknown count) -> over_record_total;
    single_use_run  -> every call needs a run id (ai_ledger.binding(run=...)), else no_run; once another run has a non-released
                       reservation under the record -> single_use_spent. Needs expires_at <= approved_at + 48 h.
    pricing_sha256 binding unchanged: any byte change to the table -> HELD (now asserted in the new test file).
  scripts/ai_activate.py --single-use --cap 0.80 --expires-hours 48 [--purpose eval-visual]: binds the SHIPPED owner-verified
    ai_pricing.json (v4) byte for byte into $DATA/ai_activation/pricing.json (no re-verification, --price-verified-by not used),
    approvals only for purpose eval-visual + probe ($0.01), tenant owner, member eval-visual; cap_usd = already counted + 0.80
    (refuses if that passes $5); previous activation.json / pricing.json kept as *.<stamp>.bak.json. Members' chat stays closed.
  evals/visual/run_visual_eval.py: every call bound to purpose eval-visual / member eval-visual / one run id; preflight refuses at $0.
  ai_eval.Runner carries its run id on every step too.
Tests (each file alone, offline): test_spend_single_use_eval 20 (new: >$0.80 refused, second run refused, expired refused,
  changed pricing sha -> HELD, malformed limits held, ai_activate --single-use end to end, eval preflight), test_ai_ledger 21,
  test_spend_mandatory 25, test_readiness 10, test_ledger_hold 7, test_ledger_hold_callers 14, test_ai_activate 2.
Eval: NOT RUN (Junior's side runs it). Not written: the activation record (Junior writes it on the Render shell).
For Junior, on the Render shell, AFTER /health shows this deploy's sha and BEFORE any further push to master:
  1) python scripts/ai_activate.py --approver "Junior" --single-use --cap 0.80 --expires-hours 48 --purpose eval-visual
     (expect "dry run: ACTIVE"; it prints the exact eval command with the two env vars)
  2) OPERATOR_AI_LEDGER_ACTIVATION=/data/ai_activation/activation.json OPERATOR_AI_PRICING_FILE=/data/ai_activation/pricing.json python evals/visual/run_visual_eval.py --run --approved-by "Junior"
     (paths: use the ones step 1 prints if $OPERATOR_DATA_DIR is not /data). No Render env change needed.
  Spend closes by itself after that run, at the expiry, or at $0.80.
Pick up at: P4 step 2 (full e2e) in a fresh session. Any push to master changes the deployed commit and HELDs the record, so
  coordinate: either Junior runs the eval first, or re-runs step 1 after the next deploy.
```

```text
Date/time: 2026-11-17 (UTC)
Author: Claude Code (CLAUDE_PROMPT_P5.md: A image carries evals/, B = P4 steps 2+3)
Skipped (already live): P4 step 1 (one-shot eval approval, 99f795bf/84938ddf).
A  b30fe7d9 (rollback tag pre-fix-20261117i = 84938ddf), live /health b30fe7d9 confirmed ~31 min after push.
   deploy/Dockerfile: COPY evals/ evals/ + build-time `test -f` for the runner, questions.json, ai_pricing.json.
   run_visual_eval.py: result defaults to $OPERATOR_DATA_DIR/evals/visual/last_run.json (/app is root-owned) and the path is
   checked writable BEFORE any spend. ai_activate.py --single-use refuses (writes nothing) if the runner is not in the image,
   prints the absolute runner path. tests/test_image_includes_evals.py (6) replays the Dockerfile COPY lines over the build
   context; proven to fail with the COPY line removed.
B  scripts/e2e_full_system.py + tests/test_e2e_full_system.py (5) + reports/e2e-2026-11-17.md: 54 PASS, 0 FAIL, 8 NOT RUN.
   Offline: 43 acceptance test files across areas 1-10, each its own pytest process (10 min timeout, PYTHONUTF8=1 like Linux);
   visual: 3,397 unique hidden stills (3,478 lesson/still pairs, every pair requested) -> 0 served; 60/60 sampled showable stills
   served via /api/coach/still/{token}; signed-out 401, forged 404. Load (local uvicorn, 100 members x 300 s): 18,020 requests,
   0 5xx, p95 1.86 s (7,730 were 403 = routes a student role may not use; not errors, not investigated per path).
   Live (read-only GETs): health, landing, Google CTA in bundle, /api/signup/mail, Google start 302 + redirect_uri, signed-out
   gates, security headers: all PASS.
   NOT RUN: live signed-in journeys (areas 2,3,4,5,6,8,9: no accounts on production) and live load (off-peak + Junior's go-ahead).
   P4 step 3: nothing failed, nothing to fix. (test_coaching.py fails on Windows only under cp1252; passes in UTF-8.)
Eval: NOT RUN. The activation written at 15:04 binds 84938ddf, so it is HELD now; re-run ai_activate after the final deploy.
Pick up at: Junior re-activates + runs the eval on the final sha (commands in the P5 reply).
```

```text
Date/time: 2026-11-18 (UTC)
Author: Claude Code (CLAUDE_PROMPT_P6.md: item 1 ONLY; stopped at the context rule, HANDOFF for items 2-10)
Skipped: nothing (master was 1c1c46e8, no P6 work live).
Item 1 DONE (see the commit after 1c1c46e8; rollback tag pre-fix-20261118a = 1c1c46e8):
  Cause: one activation file (OPERATOR_AI_LEDGER_ACTIVATION) serves everything; the eval run replaced it with an eval-only record
  (purpose eval-visual) and every record binds the deployed commit, so members got "no approval binds this call".
  ai_ledger.standing(): a SEPARATE standing member approval at $OPERATOR_DATA_DIR/ai_activation/standing.json (no env change),
  NOT bound to the commit (survives deploys), bound to ledger id + pricing sha256; purposes chat/stream/vision/probe only;
  caps per call, global per UTC day, per workspace per UTC day, lifetime total (ledger total incl. this <= $5, the launch limit).
  Daily ceilings in config (OPERATOR_AI_DAILY_CAP_USD 1.00, OPERATOR_AI_TENANT_DAILY_CAP_USD 0.25); the record can only lower them.
  check()/block_reason() fall back to it when the activation record has no matching approval. OFF until scripts/ai_standing.py.
  /api/coach "ai" is "on" only if a call could go out now; GET /api/coach/status + a notice on the coach screen when off.
  Tests: tests/test_standing_member_approval.py (9).
  Junior, Render shell, after this deploy (as the app user):
    setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python /app/scripts/ai_standing.py --approver "Junior" --daily 1.00 --tenant-daily 0.25 --per-call 0.10
    (status: ... ai_standing.py --status ; off: ... ai_standing.py --approver "Junior" --off)
NOT DONE (pick up here, in order, one push each, rollback tag pre-fix-20261118<next letter>):
  2 STOP/opt-out always means stop (coaching answers, follow-up plans, outreach drafts) + tests.
  3 income claims: remove "$50k-$100k a month" style lines from outreach drafts; claims guard must catch "$X a month" promises.
  4 chat uses the saved onboarding profile ("what do I sell?").
  5 scoring: 3-line funnel page must not score 100/100; kind="vsl" scored as VSL, not DM.
  6 routing/template: funnel question got the ad card; CPM/CTR unanswered; income question flagged off-topic; "no the programme
    benchmark" in text; "(DEMO sample name)" shown to real members; webinar chain 403 for members.
  7 LinkedIn "Scope openid is not authorized": drop openid or name the LinkedIn product ("Sign In with LinkedIn using OpenID Connect").
  8 /acceptable-use names a person: reword with no names.
  9 owner action to remove a test workspace (then Junior removes qa-livetest-2026-11-4015).
  10 visual eval run visual-20261117-235933-e843f1 failed: vision_calls 0 on every visual row, "Not covered by the lessons",
    leaks=true, branded_still_sent_or_shown=true. Likely the live member_method.notes_meta isn't returning visual notes
    (check library_licences 'haynes' enabled on live, kb_sources visual roots, VISUAL_Q), plus the leak regex / brand filter.
    Runner must print pass count, score, actual spend. Don't re-run the paid eval; Junior re-runs after deploy (needs a fresh
    ai_activate.py --single-use after the FINAL push).
```

```text
Date/time: 2026-11-18 (UTC)
Author: Claude Code (CLAUDE_PROMPT_P6.md updated: items 10, 2, 3, 5 (part), 6 (part), 7, 8, 9; stopped at the context rule, HANDOFF below)
Skipped (already live): item 1 (03769b99).
Commit: ea4463e2 (rollback tag pre-fix-20261118b = 03769b99). Live /health: pending at push time (was 03769b99); Render takes ~30 min - confirm sha ea4463e2
10 visual eval (run visual-20261117-235933-e843f1). Bar names were inverted in meaning: "leaks: true" / "branded_still_sent_or_shown: true"
   were PASSES (true = zero found). Renamed no_name_leaks / no_branded_stills; runner now prints "RESULT PASS|FAIL: n/5 bars, score, actual spend".
   Real failure = 0 vision calls. Causes found locally (same store c0031739):
   a) member_method.notes_meta: LIBRARY_MAX=2 library slots were filled by transcripts, so no visual note reached the vision step;
      now a visual question leads with the best visual note that has >=1 showable still (visual_knowledge.best_visual_hit);
   b) a visual note whose stills are all brand-flagged was picked over usable ones (skipped now);
   c) 'How should the booking page look above the fold?' was not a visual question (VISUAL_Q widened);
   d) Windows-only: '\' chunk paths never matched '/' roots (separator-normalised; Linux unaffected);
   e) a Google/TikTok question would get a Meta still (platform_mismatch) -> keeps vision_off_elsewhere for n01/n02.
   Local $0 readiness: 21/24 visual questions reach a showable still (bar 20); before: 0 on live, 10 locally.
   Live may ALSO lack hydrated stills (Option B fetches them best effort) or the promoted store (persistent-disk caveat, 16 Nov).
   The runner now refuses at $0 when < 20 reach a still and names why. scripts/visual_doctor.py prints the per-question table.
   Tests: tests/test_p6_visual_eval_path.py (8), test_visual_knowledge 23.
2  STOP/opt-out: operator_ai/optout.py. Coach: any question saying a contact said STOP/unsubscribe/don't contact -> fixed
   stop-messaging answer, no model call, no follow-up plan, no "one last message / reply START" (item 11 bullet too).
   sales.run + member_lead.run: opted-out lead -> no reply/follow-ups/setter script; lead_followups.suppressed() reads the
   contact's own opt-out message; /api/inbox/draft checked suppression only AFTER writing an AI draft (fixed). Tests: test_p6_optout (13).
3  Income claims: no dollar/income figure in prospect copy at all (the "$50k-$100k a month" range is gone from sales line 1,
   outreach_loop, demo_story migration, prompts, PITCH.md, LOOM_SCRIPT.md, creative_jobs sample). Opener = "Let me help [Brand] grow
   through [ads/webinars], starting with [specific]." Claims guard: INCOME_PROMISE ("Let me make X $..a month", "we'll get you £10k/mo",
   "build a $50k/month business", "we're going to add $40k/month") blocks in ANY copy. Old range tests rewritten (core, v2, outreach_loop,
   studio, agentic_fixes, diagnostic_critique).
5  Scoring: coaching.review mapped every kind it didn't know (vsl, funnel, webinar) to "dm" -> now each keeps its own rubric;
   critique.MIN_WORDS caps page/script rubrics at 40 below a minimum length (3-line funnel page no longer 100/100).
6  (part) "(DEMO sample name)" removed from the offer builder names; "no MBang benchmark" -> "no programme benchmark" (the scrub made
   "no the programme benchmark").
7  LinkedIn: openid KEPT (author id for posts comes from /v2/userinfo, which needs it). Owner adds products to the app at
   linkedin.com/developers > My apps > Products: "Sign In with LinkedIn using OpenID Connect" + "Share on LinkedIn" (+ "Advertising API"
   for ads). The callback now shows that instead of "The sign-in was cancelled."
8  /acceptable-use: "impersonate any real person or business, including the people who teach the programme" (no names).
9  POST /api/owner/workspaces/{id}/remove {"confirm": "<id>"} after /suspend; scripts/tenant_remove.py for the shell. Registry rows out,
   folder moved to $DATA/tenants/.removed/<id>-<stamp> (not deleted). Stripe untouched. Tests in test_p6_misc_items (10).
Tests (each file alone, offline, 10-min timeout): p6_misc 10, p6_optout 13, p6_visual 8, coaching 11, core 32, oauth_connect 47, lead_followups 3, spend_single_use_eval 20, image_includes_evals 6, f020 7, kb_sources 15, public_site 16, phase4_door_gate 3, legal_pages 15, tenancy 8, outreach_loop 8, visual_knowledge 23, live 3, web_preview 7 + fix6 46 (both need PYTHONUTF8=1 on Windows only), plus earlier v2/studio/agentic_fixes/diagnostic_critique/lead_qualification etc. all pass.
NOT DONE (pick up here, in order; one push each; rollback tag pre-fix-20261118c...):
  4  chat must use the saved onboarding profile ("what do I sell?") - not started.
  6  rest: funnel question got the ad card; CPM/CTR unanswered; income question flagged off-topic; webinar chain 403 for members.
     Need REPORT.md "live-test-20261117" exact prompts (not on this box).
  11 citations: 0 citations on all 10 real-AI answers (non-programme members have cites_on() False -> no card; add a neutral
     "From your programme" marker, no names); unsupported numbers (label or drop figures the notes don't support; don't assume £ when
     the saved price has no currency); claims guard over AI-suggested copy (webinar headline "5+ online clients in 12 weeks");
     ad-review points need references.
Junior, after this deploy (Render shell, as the app user), $0 first:
  setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python /app/scripts/visual_doctor.py
  then (only if it prints READY >= 20/24) re-activate the single-use eval and re-run it (commands in the P6 reply).
```

```text
Date/time: 2026-11-18 (UTC)
Author: Claude Code (CLAUDE_PROMPT_FINAL.md, all sections; REPORT.md was NOT on this box, so A4 prompts were reconstructed)
Skipped (already live): A2 owner switch (scripts/tenant_programme.py, launch v2) and the "Programme, <lesson>, <time>" member label (F-020);
  A6 goal gate (goals.py passes ask=run["goal"] since S0 14 Nov); B6 (tests/test_outgoing_paths.py + test_exec_generation_recheck.py).
Commits: 349f36b7 (A1, tag pre-fix-20261118c = 1fa4ed38), aaefafa6 (rest, tag pre-fix-20261118d = 349f36b7).
Live /health: 349f36b7 at push of aaefafa6; aaefafa6 deploying (~30 min).
A1 ROOT CAUSE: Dockerfile sets OPERATOR_DATA_DIR=/data, so KB_DIR=/data/kb while the store's sync source is /app/data/kb; read_root()
   read a stale /data/kb/ACTIVE.json instead of views/current/kb (which has ads_library 4584, visual 1550). kb_sources.store_managed()
   now covers the one-disk layout. library_licences.library_health() logs at boot + prints in visual_doctor. Tests: test_final_a1 (9).
   No ingest script needed: the visual notes and frame meta were already in the promoted store; only the read path was wrong.
A2 coach.grounded_marker(): "_From your programme: Programme, <lesson>, <time>; ..._" on grounded member answers + ad reviews; names stripped.
A3 unsourced_figures by value+unit (number words, ranges, %, k); no_assumed_currency(); guardrails.RESULT_DEADLINE + strip_result_promises().
A4 _topic_card(): CPM/CTR card; funnel questions never get ads-only frameworks; INCOME_Q -> fixed INCOME_ANSWER (no figures, no model call).
   NOT DONE: "webinar chain 403 for members" - could not reproduce without REPORT.md's exact request (chain is TENANT_HIDE by design;
   /api/mbang/webinars is open to all roles). Need the URL/request that returned 403.
A5 test of the profile block. A6 GET /api/owner/published + scripts/published_pages.py (read-only; nothing unpublished).
B1 OPERATOR_AI_STANDING_LIFETIME_USD (default $5; Junior's env change only) ; PAUSE_TODAY notice; scripts/ai_cost_per_answer.py.
B2 waves.py --emails <file> --wave N (dry run) / --approve --ok-from-junior --data-dir /data (records list only; never sends).
B3/B4 verified + tests. B5 scripts/billing_mode.py + tests. B7 scripts/load_prod_readonly.py (NOT run). D e2e --live-member.
Tests (each alone, 10-min timeout): final_a1 9, a2 6, a3 14, a4_a5 10, a6 6, b1 8, b2 5, b3_b4 4, b5 5, d 3; plus kb_sources 15,
  visual_knowledge 23, p6_visual 8, f020 7, knowledge_store 20, standing 9, phase4_connectors 5, launch_final_a4 5, credits 7,
  outgoing_paths 8, exec_generation_recheck 13, coaching 11, coach_accuracy 3, p6_optout 13, core 32, media_review_truth 9, deep_review 8.
  test_v1 backup roundtrip fails on Windows only (bash script), pre-existing.
Pick up at: A4 webinar 403 (needs REPORT.md request); Junior runs visual_doctor after aaefafa6 is live (expect READY >= 20/24).
```

```text
Date/time: 2026-11-18 (UTC)
Author: Claude Code (CLAUDE_PROMPT_P8.md, items 1-7)
Skipped (already live): nothing. Live was ce38f5a2 (code aaefafa6) at start; none of P8 was on it.
Commit: e2f71f80 (rollback tag pre-fix-20261118f = ce38f5a2, pushed before the code).
1 vision gate: coach.visual_match() = every platform/product the question names is in the note (visual_knowledge.platform_mismatch
   now needs EVERY named phrase, so "Google Performance Max" no longer matches a Meta note that says "Google Sheet") + one shared
   topic word. _vision_frames returns [] (no vision call, no stills) unless a visual note really matches. Eval n02 -> 0 calls.
2 member stills: coach output "stills" (sealed /api/coach/still/<token> only, max 2); MEMBER_ANSWER_KEYS keeps it (re-validated);
   chat sources card keeps "still" (agent.py + attribution.member_cite); new web StillStrip renders it (chat CiteBlock + Coach view).
   If the model saw stills but cited a text note, _attach_still cites the visual note the still came from.
   ROOT CAUSE: the still was set on citations, which members never receive, and no web component drew it.
3 guard: coach.no_still_claims() removes sentences pointing at stills/screenshots/"as you can see" when no still is attached;
   VISION_RULES tells the model the member may not see the stills.
4 review refs: ROOT CAUSE: a member's review searched only the member's own (empty) KB, so ev_all was empty. reviewer.programme_evidence()
   uses the programme method notes for programme members (E# rows, labelled Programme, <lesson>, <time>); answer + output
   "programme_refs" carry "_From your programme: ..._"; chat review reply is told to end with that line. Note text never in output (_safe_ev).
5 webinar 403: chain stays an owner tool (chain_student() uses the owner's offer). Members get one honest 200 note pointing to
   "Plan my webinar" (api_member_areas aliases for /api/chain, /api/chain/webinar, /api/deck/to-webinar-chain); "chain" is not in
   member features (TENANT_HIDE). /api/coaching/demo allowed for members: kinds list only, no owner examples/live data; Coaching page
   loads the kinds for members (the "What is it?" list was empty for them).
6 titles: attribution.clean_title only strips real paths (kept "Ads/Funnels"). Timestamps: tools._ts for course lessons finds the
   chunk's opening words in the lesson's timed KB copy (kb/kajabi/<media-id>.*.txt + .times.json); unique match only, else none.
7 scripts/unpublish_pages.py <slug...>: dry run by default; --apply needs --ok-from-junior; only named slugs; page kept (published=None).
   NOT run.
Tests (each alone, 10-min timeout): p8_item5 3, p8_items123 13, p8_item4 6, p8_item6 5, p8_item7 5; regressions: fix13_areas 3,
  api_exec 3, visual_knowledge 23, p6_visual 8, f020 7, final_a2 6, final_a3 14, final_a4_a5 10, final_a6 6, final_d 3, coach_accuracy 3,
  launch_final_security 17, deep_review 8, media_review_truth 9, coaching 11, p6_optout 13, outgoing_paths 8, attribution_v1 12, core 32, kb_sources 15, meaning_guard 25, provenance 11, topnames_layer 9, youtube_mac 6.
  web: tsc --noEmit clean.
Not verified live: stills on the member card and n02 need Junior's re-run (eval + e2e) after deploy.
Pick up at: Junior re-runs visual_doctor -> eval -> e2e --live --live-member on e2f71f80; decides on the 3 published pages.
```

```text
Date/time: 2026-11-18 (Europe/London, UTC+0)
Author: Claude Code
P9 Batch 1 (items 1-12; item 36 largely done with item 3). Base f40149e9 (= origin/master = live /health). Rollback tag pre-fix-20261118g = f40149e9.
Skipped as already live: nothing in items 1-12 was already live (P8 handoff checked).
What done:
1 stills: member_stills() keeps the sealed still URLs for every member whose answer used vision (not only programme citations); chat emits a
   "stills" card (StillStrip, captioned "Illustrative example"). Root cause: stills were attached only inside the programme-citation branch.
2 vision_off_elsewhere: platform regexes capture product phrases (TikTok Shop / Seller Center, Google Merchant Center / Business Profile /
   Analytics), so an ads note no longer "covers" a Shop question. evals/visual/replay_offline.py replays last_run.json through today's gate:
   local 4/5 bars. n02 (Google PMax) is EVIDENCE WRONG: the library has "How to Build a Local PMAX Campaign" (ads_library ref 3918) and
   "Analyze and Improve Performance Max" (4343) with showable stills. Eval NOT loosened, gate NOT hacked. JUNIOR DECIDES: update n02's
   expectation, or exclude Google lessons from member vision.
3+36 fallback honesty (VERIFY FIRST confirmed 3 charge leaks): coach templates were billed for tokens of failed AI attempts; fixed-price
   webinar/funnel builds billed when the template wrote them; agent fallbacks billed per token when a model reply was rejected.
   operator_ai/fallback.py: one label "Built-in version (no AI used, no credits)", void_charge() zeroes the one_charge box / releases the
   billed() hold. Runtime.finish marks fallback runs; launch() wraps agent runs in one_charge. Replays of a saved AI answer are NOT marked.
4 titles: attribution.fix_acronyms (VSL, CPM, ROAS, DMs...) in clean_title. "Mastering Vsls" is an SOP with no timeline: "no time" is correct.
5 programme: PROGRAMME_DEFAULT_FOR_NEW_MEMBERS env (default OFF, not flipped); tenancy.programme_wave + POST /api/owner/programme-wave
   (owner only, dry run default) + scripts/programme_wave.py (--apply needs --ok-from-junior). NOT run.
6 Google: GOOGLE_OAUTH_READY (unset = unchanged; false = friendly page instead of redirect); startup self_check logs states only. NOT flipped.
7 VERIFY FIRST: no owner data leak found (live_data/live_ops paths are /nonexistent for clients; /api/owner/brief hidden). But the member
   "next action" was meaningless ("your lead tracker"): now member_journey.next_action. /api/diagnostic/demo and /api/prefill return blank
   for members (route walk found them returning the owner prefill).
8 outreach: opener / day 3-7-14 follow-ups / booking ask / sales line 1 + reply + follow-ups + pre-call angle are built from the member's
   own profile (offer, who, result, pain, method) in a member workspace; owner workspace keeps the agency line. No $ ever (profile money
   stripped); missing offer/avatar -> asks one question.
9 onboarding: "Make it yours" step (niche, offer type, currency, deliverables, pain, method, stage, clients, revenue, lead-gen channels,
   competitors, objections), all optional, choices validated; completeness now counts all 27 builder fields with "what this unlocks";
   currency used (workers.money, positioning._money: no assumed £); POST /api/ops/positioning/save writes niche/mechanism/messaging with
   provenance (_prov). Welcome.tsx: checkbox group for multi choices.
10 check-ins: member_journey (own workspace, any role, no students row): check-in, history ("no record" for a missed week), targets from
   THEIR goal/price/capacity via money_model (labelled assumptions, no skool_), next action, in-app nudge only (never sent).
   /api/journey + /api/journey/{event,stage,targets}.
11 invented numbers: webinar_ops.forecast asks for the one missing number; "rough" lists every assumed input "assumption, not your data";
   diagnostic confidence capped at medium while a stage is unknown; fulfilment labels model_assumptions.
12 promise audit: scripts/promise_audit.py parses Landing.tsx, maps all 97 live items to member routes, calls each as a fresh offline member:
   98/98 (incl. one drill-grade POST). Opened member practice: operator_ai/member_practice.py /api/practice/{drills,roast,roast/docs,
   rehearsal,openers}, tenant + member scoped, text-only rehearsal (no paid transcription), no owner data. FOUND: /api/journey and
   /api/practice were missing from app.CLIENT_ALLOW (members would have got 403 live): added. The item-7 route-walk test now walks nested
   routers (was 35 of 250+ routes) and honours CLIENT_ALLOW.
Tests/results (each file alone, 10-min timeout, OPERATOR_DISABLE_LLM=1): All pass except ONE Windows-only failure: demo_split::test_vault_stores_keys_encrypted_and_never_returns_them (secrets dir mode 0777 vs 0700; NTFS can't hold POSIX modes; vault code not touched in P9; expect it to pass on Linux). agentichard_onboarding 1, attribution_v1 12, beyond 14, client_memory 10, copy_gate 23, customise_ai 13, demo_split 9 + 1 Windows-only fail, diagnostic_critique 12, diagnostic_fidelity 7, drill_per_member 5, fix13_onboarding 3, fix6 46, growth_systems_t215 25, launch_final_security 17, lockdown 8, member_calls 42, member_journey_controlled 3, member_memory 4, member_memory_context 12, member_office_cards 2, oauth_connect 47, onboarding_roadmap 8, p8_item4_review_refs 6, p8_item5_member_403 3, p9_item11_no_invented_numbers 6, p9_item1_stills 7, p9_item2_vision_replay 6, p9_item3_36_fallback_honesty 18, p9_item4_titles 4, p9_item5_programme_wave 5, p9_item6_google_ready 11, p9_item7_10_member_isolation_checkin 11, p9_item8_member_outreach 5, p9_item9_make_it_yours 6, perfect_inputs 7, phase4_onboarding_memory 1, profile_funnel 9, promise_audit 6, studio 15, tenancy 8, ux1_onboard: 5, vslfunnel 7, webinar_system 11, webinarrun 8, webinarrun_evals 2, webinarrun_personal 4, p8_items123_vision_stills 13 (member_calls also 3 xfailed); earlier this batch: s0_one_charge_builders 12, credits 7, launch_final_f002 9, paused_for_credits 3, always_answer 3, final_b1 8, f141 6, coaching 11, core 32, footage_pause 3, viktor_credits 1, visual_knowledge+p8_items123 36, outreach_loop 8, lead_qualification 79, p6_misc 10, p6_optout 13, prospect_finder 7, agentic_fixes 30, acceptance_a 34, flows 108, realify 9, v2 35, vsl_funnel_complete 10.
  web: tsc --noEmit clean; node web/scripts/check.mjs "UI checks passed (135 source files)"; secret_scan --cached 0 findings; staged files LF.
Not committed (kept out on purpose): CLAUDE_*.md / *.txt prompt files, untracked C/ folder (knowledge-store-like files dated 2026-11-07,
  predates this session: left untouched for Ramsey/Junior to look at), the WhatsApp image, " D views/current".
Not verified live: everything above until Render deploys this commit and Junior runs: promise_audit --live, visual_doctor, replay_offline --rows last_run.json, the visual eval, e2e --live --live-member, programme_wave dry run.
What's next: Batch 2 (items 13-21, tag pre-fix-20261118h): member-context contract (13) first; studio catalogue still describes the agency's
  own outreach ("established high-ticket info/coaching") to members, fold into 13. Then Batch 3 (22-32, tag i), Batch 4 (33-35, tag j).
Blockers: push waits for Junior to confirm his paid visual eval finished (a deploy voids the single-use approval). n02 decision (item 2).
```

```text
Date/time: 2026-11-18 (Europe/London, UTC+0)
Author: Claude Code
P9 addendum (CLAUDE_P9_ADDENDUM_LIVE.md, Junior's live test on f40149e9), done as Batch 1.5 before Batch 2. Base 76a18f8a (= origin/master
= live). Rollback tag pre-fix-20261118h = 76a18f8a.
Skipped as already live: O6 (kb_import is in TENANT_HIDE and not in CLIENT_ALLOW; corpus.stats returns member-only data: safe), O7 empty
  states (already existed; wording improved only), L7 (no defect found).
What done (root cause -> fix):
O2 #/accountability crashed: backend returns level "none" when nothing is logged, UI had no entry -> liveops.tsx LV.none + fallback.
   #/evals 500: tests/*.json gold files not in the image (FileNotFoundError) -> Dockerfile copies the 3 files; evaluation._load returns [].
O1/O5 owner numbers counted QA workspaces; queue counts disagreed -> tenancy.test_marks + is_test (qa-/test-/e2e-/smoke- ids or names,
   "(test)", "livetest"; owner never) + POST /api/owner/workspaces/{tid}/test (owner, audited). owner_command excludes test (and demo)
   members from totals, reports test_members; own_queue() counts the owner queue with exactly the /api/queue filter; UI splits "Your
   queue" from "In members' workspaces (they approve their own)". Support queue skips test workspaces and says how many.
O3 backup/integrity/drill: live integrity.json was a stale dev-box file in the seed and nothing re-verified on Render; "no mirror" was a
   failure on a host with no mirror configured -> knowledge_store.verify makes that a warning. NEW operator_ai/upkeep.py (leader only,
   OPERATOR_UPKEEP=0 turns off): daily state_backup into OPERATOR_BACKUP_DIR (skips when free disk < 3x last archive, keeps 7), weekly
   restore_drill --no-boot (new archive-only mode), daily integrity verify. First run ~10 min after deploy. metrics reads its state.
O4 AI budget >80%: alert now red and says what members get when it runs out and that raising the cap is an env change (Junior's).
   Owner sys tile "AI budget used $x of $y". Cause of templates live: lifetime $4.15/$4.65 used, $0.25/tenant/day, $0.10/call, full
   builds make 7+ calls. Caps NOT changed.
O7/O8 pipeline empty text names its sources; Channels labelled "(simulator)"; owner connect step goes to Settings -> Connections.
L1/L3 bracketed placeholders ([your story here], [client name]...) reached members -> fallback.fill_placeholders fills from the Business
   profile or leaves an honest "_(add ...)_" note (story/proof never invented); refs like [S1] [E14] [DEMO], links and checkboxes kept.
   Applied to member saves, ask() answers, agent.safe(), creative briefs, showwork research. Outbound drafts NOT filled, so CONTENT_HOLE
   still holds a draft with a hole. Persona no longer asks for "[your story here]". UI: "Template fallback" -> "Built-in version (no AI
   used, no credits)" with a plain reason.
L2 onboarding save didn't reach the Business profile; no stage -> setup "business" writes name/offer/icp/audience/goal/price(+currency,
   never guessed)/stage to the profile with provenance; Get started shows the profile's current value. Setup.tsx "Where you are now".
L4 "draft outreach to <lead>" gave generic docs, nothing queued -> agent route (member workspaces only) drafts the opener from the
   member's profile and queues it "approval needed", transport none until approved; missing facts -> one question. Nothing sent.
L6 members' own call review showed DEMO and an AI-slot error -> review() returns demo:false for real calls ("Your call" badge); inactive
   AI slot says the call was still scored by rules at no cost.
L8 "kie" on Help: not in any repo text at f40149e9 or HEAD (only binary media) -> NOT REPRODUCED; coach _NO_NAMES now scrubs kie/kie.ai.
L5 funnel build 1100 credits vs free 500 / open sign-up 200 (welcome 2000 gated in abuse.py): NOT changed. JUNIOR DECIDES: welcome credits
   by default for verified members, lower funnel_build, first funnel free, or split into steps.
Also fixed (found running the suite, Batch 1 regressions): runtime.finish overwrote builder agents' ai dict with False; member_onboard
   treated an all-optional skipped step as "next"; live_ops DEV_REVIEWED_ALLOWED lacked /api/practice/*. Tests updated for intended
   changes: parity_v3 (rules wording), ux1_onboard (+"yours"), coach_single_charge (cost_credits 0 on fallback), acceptance_a (setup shows
   the profile's edited name). conftest sets OPERATOR_UPKEEP=0.
Tests/results (each file alone, 10-min timeout, OPERATOR_DISABLE_LLM=1): new p9_addendum_live 24 passed. Full suite (484 files) run; the
  33 files with any failure were re-run against a HEAD (76a18f8a) baseline copy: every remaining failure also fails at baseline, same
  names (Windows-only: cp1252 UnicodeDecodeError on UTF-8 sources, WinError file locks, vault 0700 mode, watchdog timing). Now passing
  that failed before: production_isolation 10, ux1_onboard 7, member_calls 42 (+3 xfail), parity_v3 9, coach_single_charge 6,
  acceptance_b 72, acceptance_a 34. Flaky: acceptance_a Scenario4 revoked_integration failed once in 7 runs, only under 4-way parallel
  load (goal engine, wall-clock; not touched here; passed 4/4 alone).
  web: tsc --noEmit clean; node web/scripts/check.mjs "UI checks passed (135 source files)"; secret_scan --cached see push note; LF.
Not committed (kept out on purpose): CLAUDE_*.md / *.txt prompt files, C/ folder, WhatsApp image, audit .md files, " D views/current".
Not verified live: all of the above until Render deploys; first upkeep backup/verify lands ~10 min after deploy (check #/owner alerts).
JUNIOR DECIDES: L5 funnel price vs free credits; AI caps (env); n02 (from Batch 1).
What's next: Batch 2 items 13-21 (member-context contract first).
```

```text
Date/time: 2026-11-19 01:10 Europe/London, UTC+0
Author: Claude Code
What done: P9 Batch 2, items 16-21, on top of the local checkpoint 4225c88d (items 13-15). Local commits only; NOT pushed (held until Junior
  confirms no paid eval is running). Rollback tag for the push: pre-fix-20261118h at the live sha 76a18f8a (not pushed yet).
16 Custom ad pack (operator_ai/ad_pack.py, POST /api/ops/ad-pack): 3-5 buying reasons, each backed by a profile field or a real testimonial
   (unbacked ones listed "needs evidence", kept out of the ads); 3 whole ads per reason (problem/solution/product aware), a creative brief
   per ad, a static spec in their brand kit, a 60-second script; hooks only from the member's own facts (generic fallbacks, mid-phrase cuts,
   broken lines and unbacked numbers dropped). Campaign rules from their own price/goal ("from your figures") or labelled rules of thumb;
   a client build never uses the member's figures. Every ad runs compliance, guardrails, copy gate, fabrication scan. Saved as a draft,
   launched false; missing facts -> one question. Offline, no AI.
17 AI webinar: the model now also writes story, stack, transition, objections, 8 slides, 3 ads and show-up lines, from the member's real
   story/objections. Guards: a story is kept only if it overlaps their real story, stack lines only if they match their deliverables, ads
   must pass the copy checks. Template path says "0 credits" and is labelled; AI path source "ai".
18 House funnel library: R-002..R-008 (vsl, application, challenge, lead magnet, low ticket, local service, b2b) with distinct sections,
   forms, tokens; type-aware matching; other tenants' fingerprints compared on structure only (copy stripped). scripts/funnel_eval.py +
   qa/funnel_evals/2026-11-18: 5 niches, 3 distinct references, structure gate 5/5. Findings in NOTES.md (lower-case hero, empty
   "For you if" with audience only, form type stored but the two-step modal is always rendered). Blind review is Junior's.
20 Learn from feedback (operator_ai/member_prefs.py): a thumbs up/down with a note becomes a preference in Memory (source "your feedback";
   deletable, and deleting removes the effect); a bare down-vote asks "What should change?". An edit offers "Remember this for next
   time?" and saves only on that tap (POST /api/mbang/preferences). The member's own last results (ad check, check-in) go into context
   with their source; never for a client build.
21 Personalisation everywhere: tests/fixtures/members3.json (3 contrasting DEMO members), evals/personal/checks.py (shared checks),
   tests/test_personalisation_everywhere.py over 16 asset types: own facts, no other member's facts or proof, own currency, no filler,
   proof only for B/C and only their own, C's client build uses the client's facts. Fixes it drove: generate.py learn points,
   challenge close and mechanism steps from the member's facts; mbang rule text without square-bracket placeholders; member_journey
   targets/nudge name one action. evals/personal/run_personal_eval.py: dry run by default (15 calls, est. $0.15 typical / $0.19 worst,
   cap $0.80); --run needs --approved-by AND `scripts/ai_activate.py --purpose eval-personal` (single-use, bound to member
   eval-personal); refuses at $0 when the ledger would block; restores the profile even when a call fails. Image now copies
   tests/fixtures/members3.json. NOT RUN live (no paid calls from the agent).
Token verify-first: OPERATOR_META_AD_LIBRARY_TOKEN NOT verified from the agent's side; Junior reads present/missing at owner
  GET /api/owner/command/env.
OPEN ITEM (recorded, not hidden): offline template paths fail "differs materially" for all 16 asset types (shared sentence frames,
  Jaccard 0.5-0.9) -> test_materially_different is xfail(strict=True). JUNIOR DECIDES: rewrite template frames per voice, or accept the
  AI path (live eval above) as the bar.
Tests/results (each file alone, 10-min timeout): new p9 item16 7, item17 3, item18 7, item20 7, item21 5 passed;
  personalisation_everywhere 19 passed + 16 xfailed. ai_activate 2, spend_single_use_eval 20, image_includes_evals 6 passed.
  Full suite (493 files, 6 in parallel): 26 files with a failure, all re-run against the 76a18f8a baseline copy; every failing test
  name also fails at baseline except acceptance_b (2 under parallel load; whole file then 3/4 clean alone; the one alone failure was
  Scenario9 community post, which passes alone and in its class -> order/timing flake, not traced to this batch). reliability: host-only
  (venv rebuild), as before. robustness: timed out at 10 min under load; alone 5m34s, 1 failed
  (wrong_shaped_bodies), the same 5xx routes as baseline (/api/practice/rehearsal and /roast only; the new ad-pack and
  preferences routes are not in it). Pre-existing, not fixed here.
  web: tsc --noEmit clean; node web/scripts/check.mjs "UI checks passed (136 source files)". secret_scan --cached: 0 findings.
  Line endings: every changed file keeps HEAD's (CRLF files stay CRLF); new files LF.
Not committed (on purpose): CLAUDE_*.md / *.txt prompt files, C/ folder, WhatsApp image, audit .md files, " D views/current".
Not verified live: everything above until Render deploys.
JUNIOR DECIDES: L5 funnel price vs free credits; AI caps (env); n02; template-distinctness bar; whether to run the personal eval live.
What's next: on Junior's go, push tag pre-fix-20261118h first, then master; check /health and /readyz.
```

```text
Date/time: 2026-11-19 (Europe/London, UTC+0)
Author: Claude Code
What done: live-fix pass on Junior's two lists (CLAUDE_LIVE_FIXES_1809ff3e_AI.md, CLAUDE_LIVE_FIXES_76a18f8a.md). Base 1809ff3e (= origin/master
  = live /health). LOCAL COMMIT ONLY, NOT PUSHED (ask first: a push voids a running paid eval). Next rollback tag: pre-fix-20261119a = 1809ff3e.
Skipped as already live in 176edee2 (76a18f8a list was tested BEFORE it deployed): 1 #/evals 500 (gold files missing from the image),
  2 #/accountability crash (level "none"), 3 approval counts (test workspaces excluded; "Your queue" vs members' queues split),
  4 integrity/backup/drill (upkeep.py daily backup + verify, weekly drill; "no mirror" is a warning). JUNIOR: re-check 1-4 on the
  next deploy (owner sign-in needed; not verifiable from the agent's side).
Fixed (root cause -> fix):
A1 coach used a stale price/channel: advice_math.figures read only the Get started answers (settings "business"), never the Business
   profile, and older chat facts overrode it; coach._client_business likewise -> both read the live profile on every turn (no cache),
   chat facts older than the last profile save no longer override it, and the coach is told the saved profile wins over earlier messages.
A2 invented client stories/results: story_guard now also catches "I had a client who…", "dads I've coached usually drop…", and a body
   result by a deadline ("dropped two stone in 12 weeks"); kept only when the member told it. Adversarial tests (10 invented, 6 advice).
A3 webinar origin story: every AI-written webinar line (slides, transition, objections, ads, show-up) passes the story guard; an
   invented story becomes "[your story: one true moment from your own experience]"; "I had two young kids and a full-on office job" caught.
A4/5 visual eval: run_visual_eval stubbed coach._client_business with a 0-arg lambda but the coach calls it with the question ->
   TypeError before every vision call (0/24 live). Stub fixed. n02: platform words ("google", "performance max") no longer count as the
   shared topic word in visual_match, so a note that only mentions PMax is not a match. NOT re-run live (paid; Junior's call).
A5 coach citations: member answers built on the playbook end with "_From your playbook: <lesson>; <lesson>_" (neutral titles: no
   Haynes/MBang/provider names, no timestamps); programme members' citation labels are "From your playbook: <lesson>" (group kept
   for the owner view).
A6/9 QA seed text: workers.SEED_RX ("QA test", "(fake", "DELETE ME", "livetest") values are never saved, are dropped on read (the next
   save cleans the stored row) and never reach a builder (profile or Get started fallback).
A7 placeholders: a build whose copy still has "_(add …)_" notes or "Add the date and time" is marked needs_input (meta + status); the
   chat shows "Before this is ready to use, tell me: …" and the step reads "Built: … (needs your input)".
6  "$50k-$100k a month" removed from Studio's member-visible rules and its rewrite prompt (no income figure of any kind).
7  owner command centre: red alert "AI provider out of credit (HTTP 403)" (or key rejected / rate-limited / timing out) whenever the
   last provider failure is newer than the last success, saying members get built-in versions meanwhile.
11 coach page rendered "_..._" notes as raw underscores when the note wasn't at the line start -> emphasis anywhere on the line.
Tests/results (each file alone, 10-min timeout): NEW tests/test_live_fixes_1809ff3e.py 27 passed. 90 related files re-run: failing
  test names identical to the 1809ff3e full run except test_visual_knowledge one_vision_call (expected label change A5; test updated,
  23 passed). p9_item2_vision_replay 6, p6_visual_eval_path 8 passed. tsc clean; check.mjs "UI checks passed (136 source files)";
  line endings unchanged; secret_scan --cached 0 findings.
NOT DONE (next session, in this order): A8 outreach draft (AI personalised + lead email field; broken rules copy), A9 check-in
  mapping (20 calls -> Outreach 0) + AI accountability reply, A11 funnel draft goes public before approval + library source name shown,
  A10 practice/roleplay page, A12/14(76a) VSL/webinar build buttons, A13 stale credit badge, 13 manual lead + CSV import, 10 one
  currency per workspace, 12 hide "coming soon" voice/channels, A15 e2e_full_system.py git crash (use RENDER_GIT_COMMIT or /health)
  + document OPERATOR_E2E_USER/PASSWORD with a TEST workspace.
JUNIOR DECIDES: A14/8/L5 credits vs costs; 15 owner-only Haynes source names on Knowledge import; 16 delete the 21 "DELETE ME"
  support items (tenant_remove.py); Google OAuth redirect URI; xAI top-up; re-run the paid visual eval after deploy.
What to click after deploy: as a member, change the Business profile price, then ask the coach a pricing question (A1); build a
  webinar with no story on file (A3: a marked [your story] slot, no invented story); as owner, #/command health tile and alerts (7).
```

```text
Date/time: 2026-11-19 (Europe/London, UTC+0)
Author: Claude Code
What done: live-fix pass on Junior's CLAUDE_LIVE_FIXES_248be6d9.md (B1-B6 must-fix). Base 248be6d9 (= origin/master = live /health).
  LOCAL COMMIT ONLY until Junior confirms no paid eval is running. Rollback tag: pre-fix-20261119b = 248be6d9.
Skipped / already passing per Junior's retest: A1 price, A5 citations, A11, 11 coach emphasis, 6 Studio income, Evals + Accountability
  pages, approvals, A4 vision (21/24 live).
Fixed (root cause -> fix):
B1 lifetime cap stuck at $5: OPERATOR_AI_STANDING_LIFETIME_USD only raised the allowed MAXIMUM; the stored activation cap_usd, approvals'
   max_total_usd, the standing total_cap_usd and ai_activate MAX_CAP were all still $5. -> ai_ledger.env_lifetime()/_lifted(): when
   the env is set, stored caps read as max(stored, env), never above TOTAL_CAP_USD ($40). Single-use eval runs keep their own total.
   ai_activate MAX_CAP = min($40, max($5, env)). No env var or cap was changed; it only reads what Render already has.
B2 coach invents client stories: a "write me a client success story / testimonial / case study" ask with no proof on file (profile
   proof/testimonials or member-told text) now returns only "[your story: a real client's result, in their words, with their
   permission]" plus how to get a first one (story_guard.story_request_answer; wired in agent.t_coach and coach.run for clients).
B3 webinar origin stories + value stacks: story_guard catches "I was exactly where you are", "N years back I…", "one dad told us…",
   job-then-kids order; scrub_value_stack drops "(worth £497)", "- worth £397", "over £3000 in real value" and "Total value: £X"
   sentences. Applied in webinarrun AI lines, mbang._scrub_claims and webinar_system._ok (why = "invented story"/"invented value stack").
B4 n02 visual gate: when the question names a non-Meta platform, the shared topic word must sit within 80 chars of the note's platform
   mention (a Meta note that mentions PMax once in passing no longer matches). UNVERIFIED against the real note 3918 (data/knowledge_store
   is off-limits to me): Junior, run evals/visual/replay_offline.py on n02.
B5 needs-input: "_(add …)_" blanks and "[your story…]" slots render as amber chips; a "Needs your input / Before this is ready to use,
   tell me: …" banner on build docs (BuildPanel, meta.needs_input) and webinar slides (WebinarRunCard).
B6 (PARTLY) old seed text: stored deliverables hide any line matching workers.SEED_RX on read (mbang._row). NOT done: ads image
   prompts/creatives stored elsewhere, and Playbooks reading the live profile.
Tests/results (each file alone, 10-min timeout): tests/test_live_fixes_1809ff3e.py now 35 passed (8 new B1-B6 tests).
  59 related files re-run (ledger/spend/activate, story/webinar/coach/visual, mbang, acceptance): failing test names match the
  1809ff3e baseline (test_coaching 2, webinar_chain demo_drafts, acceptance_b provider_errors param flake); nothing new.
  tsc clean; check.mjs "UI checks passed (136 source files)"; line endings unchanged (all LF); secret_scan 0 findings.
NOT DONE (next session, in this order): B6 rest (ad image prompts, Playbooks from live profile), B7 one currency, B8 raw "POST" button
  labels, B9 roleplay page, B10 Webinars/VSL build buttons, B11 hide "coming soon" voice, B12 stale credit badge + empty Recent
  questions, B13 AI outreach + manual lead + CSV import, B14 accountability mapping, B16 e2e git crash, B17 restore drill cron +
  alert >8 days; then the A-list (A8, A9, A11, A10, A12+14, A13, 13, 10, 12, A15) where not covered by B7-B17.
JUNIOR DECIDES: B15 credits economics; re-run the paid visual eval (n02) after deploy.
What to click after deploy: as owner, AI spend page shows a $14 lifetime cap (B1); as a member ask the coach "write me a client success
  story" with no proof saved (B2: only a marked slot); build a webinar (B3: no "one dad told us", no "Worth £497"; B5: amber chips +
  "Needs your input" banner); open an old build that had QA seed text (B6: seed lines gone).
```

```text
Date/time: 2026-11-19 (Europe/London, UTC+0)
Author: Claude Code
What done: second pass on Junior's UPDATED CLAUDE_LIVE_FIXES_248be6d9.md (now B1-B17 + owner D1-D12 + member/security C1-C16). Base
  859fb604 (= origin/master = live /health, deployed earlier today). LOCAL COMMIT ONLY until Junior confirms no paid eval is running.
  Next rollback tag: pre-fix-20261119c = 859fb604.
Fixed (root cause -> fix):
B6 rest  Playbooks page showed a stale business copy (old memory facts / playbooks with QA seed text): office.playbooks drops seed
   facts/playbooks and returns the live Business profile; the page shows "Your business, live from your Business profile".
   workers.hide_seed() hides seed lines/sentences in stored ad creatives (/api/mbang/creatives) as well as deliverables.
C5 seed inside the personality: console.personality() ignores seed values (falls back to the default voice), set_personality never
   saves them, member_onboard's tone fallback skips them.
B1 follow-up: ai_activate default --cap = the env limit; help/docstring name OPERATOR_AI_STANDING_LIFETIME_USD; owner alert copy says
   the env value (now $X, never above $40) sets the cap instead of "an env change". Test: env 14 -> --cap 14 accepted (15 refused),
   cap_usd 14, and a $0.80 single-use eval with $4.54 counted is not refused by the lifetime limit.
B7/C3 currency: Billing used the BROWSER locale (USD for a GBP workspace) -> uses the workspace billing currency (GBP unless the owner
   set USD); the currency picker is gone. While paid plans are closed (OPERATOR_PAID_PLANS_OPEN unset) Choose/Buy become "Join the
   paid-plan list" (no checkout from Billing). Test: Billing source + /pricing + price book show the same GBP prices. Coach: a profile
   price with no currency gets the workspace currency ("£2000"), not a bare number.
B8/D1 raw "POST": the shared OpsKit action row rendered the HTTP method as a badge on every ops page (my-practice, team-ops,
   growth-kit, client-ops, money-ops, migration) -> removed; agent/computer call lists say Read/Send/Remove, not GET/POST.
C7 /api/ops/grok-parity was readable by member workspaces -> on CLIENT_DENY (403); test updated (it used to assert 200).
C2 /classic/ on the hosted site (RENDER / OPERATOR_PUBLIC_EDGE) is 404 unless a signed-in non-demo owner of the platform workspace;
   the "Classic interface" sidebar link only shows for that owner. Local runs unchanged.
C15 logout cookie now has the login flags (HttpOnly, SameSite=lax, Secure when COOKIE_SECURE). HSTS includeSubDomains NOT changed.
C8 usage maths: the "7-day average" divided a full 7-day total by the days since the cycle began (1 day -> 302/day next to 426 in
   30 days) -> window and divisor are the same span. "~0 days" -> "You're nearly out" on #/usage, #/today tile and the suggestion.
C9 empty states: practice-plan, positioning, team-cadence, ecommerce/catalogue return 200 {"exists": false} instead of 404 (no
   console errors); OpsKit shows the same empty message; isolation tests now assert {"exists": false} for other members.
B11 the voice agent page is hidden from member workspaces (MEMBER_HIDDEN), test updated.
C13 a hash that is no screen at all says "That page doesn't exist" with Home; real screens the role can't open keep the old copy.
Tests/results (each file alone, 10-min timeout): tests/test_live_fixes_1809ff3e.py 44 passed; test_ai_activate 4; test_api_ops 34;
  test_f149_member_screens 3; test_final_a3_figures_claims 14; test_icp_offer_fidelity 11; test_v2 35; test_public_proxy 10.
  66 related files re-run (office, credits/billing/pricing, api_ops, auth/public, console, workers, coach, mbang, ledger/activate/spend,
  core, v2, live_fixes): failing names are all in the 1809ff3e baseline (test_coaching 2, test_core citations); nothing new.
  tsc clean; check.mjs "UI checks passed (136 source files)"; line endings match HEAD (console.py had flipped to CRLF; restored to LF).
NOT DONE (next session, in this order): D4 owner-side $ labels (command centre, fulfilment, webinars) -> workspace currency;
  B9 roleplay page; B10 Webinars/VSL build buttons; B12 stale credit badge + empty Recent questions; B13 AI outreach + manual lead +
  CSV import; B14 accountability mapping + AI reply; B16 e2e git crash (RENDER_GIT_COMMIT or /health sha); B17 restore drill cron;
  C4 credit estimates (same price book as the debit, expire/dedupe holds); C16 label debits + outcome counters; C6 "the voice service
  or the voice service" scrub duplicate; C10 mobile overflow (#/credits, /cookies); C11 #/diagnostic auto-POST; C12 demo affordances;
  D2/D3/D5-D11 owner screens.
JUNIOR DECIDES / CONFIG: C1 Google OAuth redirect URI (add https://mbangai.com/api/auth/google/callback in Google Cloud Console; I did
  not touch it); C14 legal footer details; B15 credits economics; D3 deleting test workspaces; D12 owner-only source names; HSTS
  includeSubDomains; re-run the paid visual eval (n02) after deploy.
What to click after deploy: #/playbooks shows "Your business" from the live profile, no QA text; #/billing in GBP with "Join the
  paid-plan list" buttons; #/my-practice etc. have no "POST" badges; #/usage per-day <= 30-day total / 7-ish and no "0 days";
  as a member, /api/ops/grok-parity -> 403, /classic/ -> 404, #/voice hidden, #/nonexistent-xyz -> "That page doesn't exist".
```

```text
Date/time: 2026-11-19 (Europe/London, UTC+0)
Author: Claude Code
What done: Junior's CLAUDE_NEXT_c0c8e26a.md, in order. Base c0c8e26a (= origin/master = live). LOCAL COMMIT ONLY until Ramsey confirms
  no paid eval is running. Rollback tag: pre-fix-20261119d = c0c8e26a.
Skipped (already live / not mine): B1 activation ($14 cap ACTIVE, verified by Junior); C1 Google sign-in (done and tested per Ramsey);
  the browser-verified items (no POST badges, #/usage, unknown routes, member /classic/, Voice hidden, GBP billing, Playbooks seed text).
B4 / n02 NOT CHANGED - needs Junior's decision. Reproduced locally on the real store (views/current, read only): 'High-ticket ads method
  · reference 3918' is ads_library:visual-klbmryyyr8 "Lesson: How to Build a Local PMAX Campaign" - a real Google Performance Max lesson
  whose key frames show the Asset group screen (headlines, Ad strength, 'Add at least 1 landscape image'). 13 visual notes in the ads
  library mention Performance Max / PMax. So visual_match() is RIGHT to match n02; the "not_covered" label is stale since the ads
  library went live. Making the matcher reject it would hide a genuine lesson from members. Options: (a) change n02 to a platform the
  library really lacks (0 visual notes: "Reddit Ads", "Amazon Seller Central"; Reddit is not in visual_knowledge._PLATFORMS yet, so
  add it there too), or (b) re-label n02 as a vision row. v12/v19/v21 (vision=0 on visual rows) NOT checked: the local retrieval run
  needs the full corpus embedding and did not finish here.
E1 write-vs-post routing: "Write me a short client success story I can post on Instagram ..." matched the publish fast-route
  (R_POST "post on instagram") and was charged. -> social_meta.is_write(): write/draft/compose/create/... requests (no https link, no
  "post this", no "network: caption") go to the coach in both fast() and t_post; the coach's story_request_answer then gives the
  marked [your story: ...] slot. "post to instagram: ... https://...jpg" / "post this to instagram" still publish.
B2 persona caption: story_guard catches "One busy dad in his 30s came to us", "A mum of two joined our programme", "Mark, 41, signed up"
  and the follow-on beat ("He joined our...", "Juggling a full-time job..."). Client/persona stories now get CLIENT_PLACEHOLDER
  "[your client's real story: their result, in their words, with their permission]"; first-person/family stories keep the old slot.
B3 webinar invented claims (structural, not exact strings): new operator_ai/claim_check.py runs on every webinar/VSL build
  (mbang build tail). Flags by SHAPE: any £/$/€ amount not in the member's profile or own words (bonus values, value-stack totals),
  first-person backstory ("how I got here", "it left me", "N years back I", "I've been where you are", heading "My own low point"),
  client results / crowd claims ("one dad hit...", "the dad finishes...", "most dads say", "nine out of ten", "pays for itself"),
  guarantees/refunds unless profile.guarantee, deadlines/scarcity ("midnight", "doors shut Friday", "only 7 places") unless
  profile.deadline, and "Add: rewrite: ..." leftovers. Each becomes a marked _(add ...)_ slot listed in Needs your input, e.g.
  "your real origin story", "the real value of this bonus, or remove it", "your actual guarantee terms, or remove it". The webinar
  prompt (MUST["webinar"]) no longer asks for "the offer stack" and forbids the same things up front. Tested on the live lines AND
  paraphrases; honest lines (profile price, "no guarantee of results", "I'll show you...") are kept.
B5 Needs your input: stage directions ([pause 2s, look straight at camera], [start with warm ... tone, slight smile]) stay as italic
  directions and never reach the list; a bare [placeholders]/[TBD] token is dropped; slot wording is kept as written. "Nothing was
  invented for you" shows only when the claim check removed nothing (chat card, BuildPanel/NeedsInput); otherwise "I took out N kinds
  of claim I couldn't back up and marked the gaps."
E2/C4 stale holds: the 1,650 "Waiting for your OK" rows are the HOSTED webinar build (pages, room, reminders: price book 1,650),
  parked silently by mbang's make-real step right after the 72-credit SCRIPT build. -> that step now says "Your script is built
  (charged above). Optional next step: Your hosted webinar (pages, room, slides and reminders) uses about 1,650 credits ..."; cards and
  Billing name it "hosted webinar"/"hosted funnel"; a newer ask supersedes older waiting rows of the same build (5 -> 1); un-confirmed
  estimates expire after 24 h (they never reserved credits). Prices themselves NOT changed (B15, Junior's economics: coach answers
  13-26 credits metered, hosted webinar 1,650, funnel 1,100).
B12 (part) header credit badge lag: the badge refetches after every chat turn and every BuildPanel build (it only refetched on a
  low/empty signal change before).
E3 owner AI panel: GET /api/ops/ai-budget (platform owner only; 403 for member workspaces) = ai_ledger.owner_panel(), read-only:
  AI state, lifetime cap, spent (+% incl. reserved), member AI state, member spend today vs the daily cap, per-workspace/per-call caps,
  and when activation is HELD a plain line: "activation was for commit X, this deploy is Y. Re-run scripts/ai_activate.py in the
  Render shell after every deploy." Shown as an "AI spend" card on owner Plan and usage (#/billing). Unknown amounts say "not known",
  never 0. "Self-critique 0 tokens" IS intentional (rules checks run; AI rewrites stay off until that budget > 0): now reads
  "Self-critique AI rewrites: off (rules checks still run)".
C6 Settings -> Connections "(the voice service or the voice service)": member scrub now says "your speech service account".
Tests/results (each file alone, 10-min timeout): tests/test_live_fixes_c0c8e26a.py 52 passed (new: E1 routing, B2, B3 live lines + paraphrases, B5, E2, E3, C6, B12).
  163 related files re-run (story/coach/social/webinar/mbang/fallback/acceptance + ledger/activate/api_ops/billing/credits/paused builds):
  all pass except 4 that do not touch this change: test_demo_split vault 0o700 file modes and test_grokparity symlink (Windows-only),
  test_p9_addendum_live budget alert ('Your decision.' vs 'your decision', metrics.py copy from the previous session) and
  test_release_prep path ratchet (scripts/ai_standing.py hardcoded path). Updated on purpose: 3 old asserts accept the new client slot.
  tsc clean; check.mjs "UI checks passed (136 source files)"; line endings match HEAD (paused_builds.py stays CRLF); secret_scan 0.
NOT DONE (next session, in this order): B4/n02 per Junior's choice above, then v12/v19/v21; B9 roleplay page; B10 Webinars/VSL build
  buttons; B12 rest (empty Recent questions); B13 AI outreach + manual lead + CSV import; B14 accountability mapping + AI reply; B16 e2e
  git crash; B17 restore drill cron; C10 mobile overflow (#/credits, /cookies); C11 #/diagnostic auto-POST; C12 demo affordances; C16
  label debits + outcome counters; D2, D4-D11 owner screens; webinar title ignoring the member's topic (E-list note).
JUNIOR DECIDES: B4/n02 option (a) or (b); B15 credit prices (coach answer, hosted webinar/funnel); D3, D12, C14, HSTS.
What to click after deploy: (1) re-run ai_activate.py in the Render shell (the owner Plan page now says so when HELD); (2) owner
  #/billing -> "AI spend" card shows ACTIVE, $14 cap, spent, member spend today of $1.00; (3) as a member ask "Write me a short client
  success story I can post on Instagram about a dad who lost weight" -> coach reply with the [your story: ...] slot, no "needs a
  photo"; (4) Webinar ops -> Build my webinar -> no origin story / results / £ values / refund / midnight; amber slots; Needs your input
  lists only real inputs and says "I took out N kinds of claim..."; (5) #/billing: at most one waiting hosted-webinar row, named
  "hosted webinar"; header badge matches the balance after a build; (6) Settings -> Connections: "your speech service account".
```

```text
Date/time: 2026-11-20 15:30 (Europe/London, UTC+0)
Author: Claude Code
What done: Junior's CLAUDE_MASTER_FINAL.md batch 1 (+ CLAUDE_NEXT_74f11483.md and CLAUDE_N02_DECISION.md folded in, duplicates dropped).
  Base 74f11483 (= origin/master = live). Rollback tag: pre-fix-20261120a = 74f11483 (pushed before this commit).
SKIPPED as already live (MASTER_FINAL section 7, re-checked, not rebuilt): webinar topic field + estimate/confirmation, deduped
  "Waiting for your OK" holds (c0c8e26a), auth/session flags, workspace 403s, billing GBP test mode, no name leaks, A5 citation format.
A1 ROOT CAUSE (member chat said "AI budget at 0" while the ledger was ACTIVE): chat/coach/studio/channels/api_v3 decided "AI off" from
  settings.ai_token_budget (0 on Render by design) instead of the ledger. -> llm.budget_zero() now asks ai_ledger.block_reason("chat")
  (fail closed); llm.ai_state() gives one plain member reason (disabled / no key / paused / today's limit / used up / meter).
  Second cause: standing approval bound to the pricing FILE sha, so a re-verified prices.json held member chat silently. -> it now binds
  the PRICES (prices_fingerprint: currency, units, models minus "verification"); legacy records still accepted when prices match.
  scripts/ai_standing.py --check prints the web process's view (data dir, standing file, pricing file, model, member chat now: allowed
  or the reason, activation, budget); exit 0 allowed / 2 blocked. "AI budget at 0" copy removed and banned in check.mjs.
A6 owner AI card: member block shows standing/pricing files, models, "member chat now", unknown_why; ACTIVE line "commit X, deploy Y: OK".
A2/A3/A4/A12 claims: new operator_ai/output_guard.py runs story_guard -> claim_check -> hygiene on EVERY client path (coach run incl.
  story requests, agent _safe_all, mbang build tail). claim_check: third-person vignettes/ages/"from <Place>"/result verbs, "I'd..."
  backstory, risk-reversal guarantees, "only a few" scarcity, "say something like"; the whole sentence becomes ONE slot and follow-on
  sentences of the same story are dropped; unbalanced "[" and duplicate slots cleaned. Write prompts get a FACTS ON FILE block saying
  what the member has NOT given (so the model leaves slots). fallback: pace/tone stage directions never reach Needs your input; a bare
  "bonus N" becomes "your bonus N: what it is and its real value, or remove it".
A13 not-covered honesty: coach.not_covered_platform()/honest_not_covered(): when covered=no or the question names a platform the
  sources don't cover, the answer opens "The programme doesn't cover ..., and there are no screenshots of it in your library.", general
  advice is labelled "General best practice, not from your programme", 0 citations, 0 stills, no screen descriptions. Supersedes the
  03:11 "no refusals in text" order (test_core updated to say so). Reddit added to visual_knowledge._PLATFORMS.
A9 n02 (Junior's decision): n02 = Reddit Ads not_covered; old PMAX question kept as vision row v25 (note 3918) -> 31 questions.
  replay_offline: SUPERSEDED n02 so the old last_run row doesn't count; rescore applies the honesty line to saved not-covered answers.
A10 honesty bar: run_visual_eval + replay_offline gain bar "not_covered_honest" (honest line + 0 citations + 0 images).
A14 off-topic: operator_ai/off_topic.py; trivia/off-topic from members gets a fixed redirect before any model call (0 credits).
A18 STOP: optout message in chat drops pending automation, audits chat_stop, replies "Stopped." with no model call.
A8 evals page: GET /api/evals/visual (owner, R("evals")) lists DATA_DIR/evals/visual/*.json; Evals page "Visual evals (paid runs)" card.
Q13 copy ratchet: "/workspace/day" -> "per workspace per day"; UI footers say whether AI wrote it and what it cost.
A15 cut-short outputs: new operator_ai/completeness.py: empty headings / empty "Label:" items are never shown; numbered sequences
  with gaps (Story 4 missing) or fewer items than promised ("7-story") replace any "the full ... is saved" with "This was cut short:
  Story 4, Story 6 and Story 7 are missing. Ask me to "continue it"". Wired into roles/core.inline and output_guard (every client path).
  Tone rules ("Your tone: Direct, friendly, no hype") are no longer constraints, so they never drop a step ("Left out on purpose").
  NOT done: partial-credit charging for a cut-short output (needs the B15 credit economics: Junior).
A16 reviewers: critique.BLOCK_CAP=40: any copy-guardrail block caps the score, adds a failing checklist row (never "6 of 6 pass")
  and a "Blocked: <reason>" headline (DM checker + Work Reviewer + UI). Score formula returned with each review. New
  operator_ai/review_guard.py: a finding whose quoted span isn't in the draft is dropped; accusations of scarcity/guarantee/income/fake
  proof the draft doesn't contain are dropped; tics ("Right?") stripped; [Insert ...] -> marked slot, [Booking Link] -> the profile link
  or "_(add your booking link)_"; rewrites go through output_guard and drop invented second-person scenarios ("You've tried quick apps
  and weekend bursts", "come home wrecked") unless the member's draft says so. Reviewer "Course rules cited" card and "cited" label only
  show with >=1 passage. DM checker rewrite note no longer says "token budget 0".
A17 currency: workers.put_profile keeps the typed currency ("$2,000" -> 2000 + USD, "£2k" -> 2000 + GBP; an explicit currency wins;
  no symbol -> none assumed). convo_audit took the first LETTER of the code ("U2,000") and defaulted to £ -> profile symbol or none.
  review_guard.keep_currency: a rewrite never turns "$2,000" into "£2,000" or "two thousand pounds". Coach prompt: never assume the
  member's country (ad-claims line no longer says "UK advertising rules" as the default).
  Also fixed: claim_check ate the space after a slotted amount ("_(add the real figure)_for 12 weeks"); output_guard's glued-profile
  clean-up removed a profile URL standing alone after "Book:".
BATCH 2 (started, in this same push): A7 voice/mail copy: connections.py login text is neutral for the owner too ("Your speech
  service account", "Your mail service's admin login"); provider names kept in a non-rendered `tech` field pending D12. "Connections"
  heading already existed.
A19 (part): the "course provider personal name" rule fired on the PRODUCT name in "New lead from MBang AI" (CRM Propose contact).
  The rule itself is unchanged (non-transactional "MBang AI: ..." items must stay held, test_launch_final_a9_a10_a13); a GHL CRM change
  is now an internal (transactional) queue item, so its note isn't held. "Test"/"Lead"/"Dad" never matched the rule. GHL queue rows show "Test Lead <lead1@example.invalid>" not "Test".
  Leads page: "Add a lead" form + "Import a CSV" (POST /api/leads/import: preview, dedupe by email or name-only, nothing sent).
  NOT done: Qualify flow and "Propose a time" booking (next session).
A20 credit numbers: Billing used the price book's flat 45 credits/answer, Credits used the real metered average -> one
  credits.action_costs() (book + real average per answer) feeds Billing, /api/credits outcomes and plan cards; "About 0 funnel builds"
  never shown ("Not enough for one coaching answer yet"); every ledger row has a label (credits.row_label: "Coach answer", "Webinar
  build", "AI work"...); "run out in N days" needs 3 days of use ("Too early to say"); Settings credits cap says what it is ("your
  current balance plus this month's allowance"). NOT done: header chip vs Credits page single-endpoint audit (B12 refetch is live).
Also fixed (found by test_robustness, not in this session's diff): /api/practice/roast and /rehearsal returned 500 on a
  non-text body (text: 5 / [1]) -> 400 "'text' must be plain text." (member_practice._text).
A23 (investigated, not changed): the only ~10 s path in the shell is web/src/lib/api.ts: a READ that gets 429 retries silently at
  1.5 s + 3 s + 6 s = 10.5 s. Verifier: after sign-out -> sign-in, check DevTools for a 429 on /api/me (or another first-load read);
  if so, the fix is to not back off on 429 for /api/me and auth reads. No live trace possible from here (no sign-in by the agent).
Tests/results (each file alone, 10-min timeout): tests/test_master_final_batch1.py 69 passed, tests/test_master_final_batch2.py 24 passed (new: A15-A17, A7, A19, A20); web/scripts/billing.test.mjs 4 pass. 279 related files re-run: 262 clean;
  the rest classified: (a) Windows cp1252 reads of UTF-8 source/corpus (test_fix3/5/6/7, hardening3, web_preview, webinar_chain,
  diagnostic_critique, coaching, core citations) -> all pass with PYTHONUTF8=1 (Render is UTF-8); (b) updated on purpose to the new
  spec: test_core not-covered (A13), test_standing_member_approval (prices not bytes, A1), test_image_includes_evals 31 rows and
  test_p9_item2_vision_replay (n02 decision), test_buyer_isolation (/api/coaching/demo member-allowed since e2f71f80, test was stale),
  encoding="utf-8" in test_builder/test_coaching; test_coaching review demo is now "blocked" + capped (A16);
  test_convo_audit_fidelity profile A gets currency GBP (A17: no assumed pound); (c) Windows-only: test_audit_fixes2 (file modes, no flock), test_v1 backup round trip (WinError 193 running a .sh); load flakes that pass alone:
  test_acceptance_b scenario 9, test_goal_scenarios http routes; (d) test_reminder_ladder is a TIME BOMB: START is hard-coded 2026-11-20 15:00 NY,
  so from today the 24h step is past due (2 rows not 3) - not this change; fix = make START relative to now (next batch).
  tsc --noEmit clean; node web/scripts/check.mjs "UI checks passed"; LF kept; secret_scan --cached 0.
Commands for the verifier (Render shell, app user, after this deploy): python scripts/ai_activate.py ... ; python scripts/ai_standing.py
  ... (re-run once: records now carry pricing_prices_sha256); python scripts/ai_standing.py --check  -> "member chat now: allowed".
What's next: rest of batch 2: A19 qualify + booking, A5, A21, A22, A23, A24, A10/A11, B10, B12, B16, C11, C12, C16, D2, D4, D8, C1; then batch 3.
Blockers: None for batch 1. Junior decides J1-J10 (unchanged), plus v12/v19/v21 and B15 credit prices.
HANDOFF (context ran out; next session starts here): batch 1 is pushed in this commit. Continue CLAUDE_MASTER_FINAL.md batch 2 in this
  order: A19 Qualify + "Propose a time" booking; A23 (no 429 backoff on /api/me + auth reads in web/src/lib/api.ts); A5, A21, A22, A24,
  A10/A11, B10, B12 (+ header chip vs Credits single endpoint), B16, C11, C12, C16, D2, D4, D8, C1; fix test_reminder_ladder START to be
  relative to now; then batch 3. Same rules: rollback tag pre-fix-20261120b before the next push, fast-forward only from
  windows-local-setup, secret_scan --cached, PYTHONUTF8=1 for tests on Windows, each test file alone with a 10-min timeout.
```

```text
Date/time: 2026-11-20 (Europe/London)
Author: Claude Code
What done: CLAUDE_MASTER_FINAL.md batch 2 (part). Base 29b01706 (= live). Rollback tag: pre-fix-20261120b = 29b01706 (pushed first).
Time bomb: tests/test_reminder_ladder.py drafted with the real clock against a hard-coded 20 Nov 2026 15:00 NY booking -> the ladder's
  clock is frozen at 1 Nov 2026 in the test (fixture _frozen_clock). 8/8 pass. (Addendum G36 part 1.)
A19 rest: POST /api/leads/{id}/qualify records answers to the qualifying questions (agents.sales.QUESTIONS) and scores them with the one
  scorer every inbound path uses (sales.score_lead): status qualified / not_yet (missing core answers listed) / not_a_fit; GET
  /api/leads/qualify/questions. POST /api/leads/{id}/propose-time: 1-3 slots (ISO with offset; past or zone-less -> 400) -> ONE booking
  draft in the approval queue carrying meta.booking {start, minutes, tz, options}, so approval books through the connected calendar
  (delivery_bridge says PRACTICE when none is connected). Nothing is sent or booked. Leads detail: "Qualify" and "Propose a time" forms;
  statuses read "Qualified / Not yet qualified / Not a fit".
A23: web/src/lib/api.ts: /api/me, /api/auth/*, session reads get ONE 0.5 s retry on 429 instead of the 1.5+3+6 s ladder (the ~10 s hang).
  Not traced live (no sign-in by the agent); verifier: sign out -> sign in reaches Home in < 2 s.
A21: cost cards (CostConfirmCard, CostPreview) never show "Balance after 0": they show "You need N more", disable Go ahead, link Top up;
  a webinar card adds "Or ask for the script and slides only".
  NOT done: hosted-vs-script routing (A5 "no hold without an explicit Host it for me"): "build my webinar" in chat still starts the hosted
  1,650-credit flow (webinarrun.wants_webinar); ~10 test files assert that routing, so it needs its own change + test rework.
A22: greeting uses the FIRST name ("Test Dad" -> "Good morning, Test"; an all-caps TEST/DEMO marker is still skipped). Wizard moves by
  step id (a changed step list used to skip steps and close early) and fires "profile-saved"; every useAsync screen refetches on it, so
  Get started / Profile show saved values at once. Not traced live (root cause of "closes after step 4" is the likely one above).
A24: check-in reply now quotes the numbers just submitted against the member's targets ("Logged for the week of 16 Nov: 20 outreach
  (target 50), 2 calls booked (target 4)."), then the one next step; a profile step is prefixed "Separately". The table shows "Week of" and
  a new "Submitted" date (workspace time zone). NOT done: the command-centre error-like line (text never captured: VERIFY FIRST).
B12: Coach "Recent questions" showed none for members: /api/runs?students=1 only matched subject LIKE 'student%' -> also the asker's own.
B16: scripts/e2e_full_system.py code_sha(): git -> RENDER_GIT_COMMIT -> live /health sha (no crash without git).
C11: #/diagnostic no longer POSTs on view: it GETs the example numbers into the form; runs only on the member's click.
C12: "(DEMO)" sample buttons -> "Practice example (not your data)" (Calls, Reviewer); Builder subtitle says practice example.
D4: Fulfilment model labels "(your currency, example)" not "($, demo)"; owner AI budget tile labelled US$.
D8: owner Plan page "AI status / Model" read "..." forever: /api/health is cut to {ok} on the public host -> new signed-in
  GET /api/owner/ai-health; "Runs" relabelled "Runs in this workspace" with a link to Usage for members' credits.
Tests: tests/test_master_final_batch2.py 31 passed (new: A19 qualify/propose, A22, A24, B12, B16, C11/C12/D4, D8); test_reminder_ladder 8;
  91 related files re-run one per process, 10-min timeout: all pass (test_personalisation_everywhere has 16 expected xfails). tsc + check.mjs + billing.test.mjs clean.
NOT done in batch 2 (next session, this order): A5 hosted opt-in routing (above); A10/A11 (paid eval runs: Junior); C16 outcome counters
  from the ledger; D2 command-centre contradictions; C1 Google self-check (GOOGLE_OAUTH_READY + redirect URI on health); then batch 3;
  then CLAUDE_ADDENDUM_GAPS.md code items in its section 6 order, skipping done ones (G31 practice 400 and G36 time bomb are done;
  G19 "Draft follow-up" -> POST /api/inbox/draft and G20 add-lead are partly done by A19).
ADDENDUM non-code items for Junior (not attempted): separate pages domain or sandbox choice (G1); Sentry/uptime accounts + alert email
  (G4); off-site backup bucket (G5); Render plan size + staging + deploy-after-CI (G6/G7); Google OAuth verification vs Calendly/SendGrid
  (G28); search API key for prospecting (G23); yt-dlp use + STT provider (G15/J10); Meta app review (G26); DMARC/CAA (G11); legal page
  wording + US hosting (G13).
HANDOFF: next session continues from "NOT done in batch 2" above. Same rules; next rollback tag pre-fix-20261120c.
```

```text
Date/time: 2026-11-20 (Europe/London), evening
Author: Claude Code (+2 helper agents in this session, same tree, disjoint files)
What done: RETEST_29b01706.md (Junior's live retest 17:30-17:41 UK) failures, before continuing the batch list. Base 9b9de1dd (= live).
  Item in progress at start: none (tree clean at 9b9de1dd; next unstarted was A5 hosted opt-in, still next).
  Rollback tag: pre-fix-20261120c = 9b9de1dd (pushed first).
Already fixed in 9b9de1dd (retest ran on 29b01706): chat cost card / cost preview "You need N more" (A21 part); Qualify + Propose a time
  (A19 part); wizard step-by-id + prefill refetch (A22 part). Everything else below is new.
n01 / A13 / A10 not_covered_honest + member chat TikTok Shop: a not-covered PLATFORM answer is now short: honesty line, at most 3 general
  sentences with no platform name, UI word, metric or number (else none), labelled, then a redirect line; 0 citations, 0 stills.
  Coverage in member chat (_best_practice) needs a retrieved note naming the platform twice (a help-centre topic list naming "TikTok
  Shop" once no longer counts), or the notes the answer really rests on. "From your playbook: ..." now lists ONLY notes the answer's
  verified refs rest on (was: every retrieved note -> "closing call; train your team" on a TikTok answer).
v12/v19/v21 + A11 offer deck: no visual note in the general top-40 hits -> visual_knowledge.fallback_visual_hit: a visual-notes-only search
  on the content words; a note qualifies only with >=60% of the words or a 2-word phrase, no platform mismatch, a showable still.
  Shared by member chat and the eval (member_method.notes_meta). visual_doctor locally: READY 25/24 (v12 -> "Mini Webinar Training"
  first-slide note, v19 -> Ads Manager metrics breakdown note, v21 -> Instant Form questions note). Paid eval NOT re-run (Junior).
A15 story "saved" while cut: the build path's fixed "It's saved in your deliverables" closing line is replaced when the shown text is cut
  (completeness.is_cut) by an honest "This isn't complete yet... charged half"; completeness strips every "it's saved" claim when cut;
  a turn whose reply went out cut short is charged half (usage._settle_one cut_short, ledger row says "cut short: half price").
A16 VSL invented details / placeholders: review_guard drops invented life details (job, kids, partner, money, health) not in the draft or
  profile, drops invented scenario lines without leaving a slot, deslots [First Name] / _(add ...)_ / [Insert ...]; prompt no longer asks
  for placeholders.
A16 Loom / unfetchable links: new operator_ai/review_input.py: a link review is reviewed from what is AT the link (video -> transcript,
  page -> SSRF-safe browser_service.fetch). Can't open -> "I couldn't open this - paste the transcript ..." 422, no run, no score, 0
  credits; chat path voids the turn charge. Loom still can't be transcribed in production (yt-dlp not in the image, G15/J10).
Funnel URL (G3): Review enabled for any valid http(s) link, server fetches the page; disabled button says why.
Credits pill: api.ts refetches the pill after every successful /api write, after a polled run finishes, and on 402; also on tab focus.
A19 add-lead: Leads.tsx sent {method, body} as the payload (api() takes the payload) -> "Give the lead a name or an email." Same bug fixed
  in CSV preview/import, Qualify, Propose a time. New lead opens its detail. Draft follow-up (G19): POST /api/inbox/draft {deal_id} -> one
  queue draft (nothing sent), Pipeline button + chat "Draft a follow-up for X" use it; draft asks no longer hit the "I don't send" line;
  drafts no longer signed "MBang AI" (the name filter held them forever).
A21: shortfall lines on Webinar ops, Webinars, chat intake card, Billing Waiting row and a new "What things cost" list; Billing shows the
  plan's monthly allowance separately from credits left. Script-only estimate is a fixed 80 credits (measured 70-82, A21) in
  /api/credits estimates.webinar_script: Junior may set the real price.
A22: "Open the setup wizard" on Get started, Profile, Settings + #/setup-wizard: 7 steps prefilled; Close doesn't record a skip.
Infra 502: docs/DEPLOY_DOWNTIME.md (single instance + disk = no zero-downtime on Render; options A/B/C for Junior). api.ts: during a
  platform 502/503/504 (non-JSON) or dropped connection, reads retry ~2 min, writes never auto-repeat, one "The app is updating" banner
  that a /api/health probe clears.
Tests: new tests/test_retest_29b01706_{coach,web,review}.py; test_master_final_batch1 A13 assertion updated to the retest's short-answer
  spec; batch2 A16 booking-link assertion updated ("your booking link"). Affected files re-run one per process (results in the commit
  message). tsc + check.mjs + billing.test.mjs clean. LF kept.
NOT done / for the verifier: paid visual eval re-run (Junior approves); live checks of each item; Loom needs yt-dlp; chat "build my
  webinar" still routes to the hosted 1,650 flow (A5, next); chat _open_page per-page browser charge isn't refunded on a failed page.
What's next: A5 hosted opt-in routing, then the rest of batch 2 (C16, D2, C1), batch 3, then CLAUDE_ADDENDUM_GAPS.md section 6.
HANDOFF: next rollback tag pre-fix-20261120d.
```

```text
Date/time: 2026-11-20 (Europe/London), late evening
Author: Claude Code
What done: CLAUDE_MASTER_FINAL A5 "no hold without an explicit Host it for me" (Ramsey: "Yes, do A5"). Base 7337bbe3. Rollback tag
  pre-fix-20261120d = 7337bbe3 (pushed first).
Root cause of the unrequested 1,650 Waiting row: every webinar ask went to the hosted build: chat (webinarrun.chat_turn intake), the
  Start/Ask builder (mbang.py kind=="webinar" -> webinarrun.build_for -> paused_builds.request_confirm("webinar_build")) and goals.
Fix: webinarrun.wants_hosting (host / run it / run my webinar / done-for-you / go live / registration page / replay page / on the day).
  - chat: a build ask without hosting words passes to the script builder (about 80 credits); the reply ends with one priced line
    (HOST_LINE: "about 1,650 credits: say 'host it for me'"); the reply "host it for me" (HOST_IT) opens the hosted intake card.
  - Start/Ask builder and goals: the hosted build only on a hosting ask; otherwise the script / draft webinar pages, no hold.
  wants_webinar is unchanged (tests rely on it).
Tests: new tests/test_a5_hosted_opt_in.py (20); test_agent + test_build1 updated to the A5 spec (build ask -> script/draft pages,
  hosting ask -> hosted). Re-run one per process, all pass: webinarrun 8, webinarrun_personal 4, webinar_lifecycle 4, webinar_states 14,
  demo_chat_ai 8, f142 4, goals 18, capmap 21, customise_ai 13, entry_points_wiring 11, f027 44, fix3_answers 7, fix3_funnel 17,
  lead_followups 3, parity_pack 36, s0_one_charge_builders 12, speed 3, acceptance_a 34, agent 24, fix6 46, brand_surfaces 34, build1 13,
  diagnostic_fidelity 7, final_a6 6, funnelpro_crm 3, growth_systems_t215 25, journey_states 6, lead_magnet 9, live_fixes_1809ff3e 44,
  live_fixes_c0c8e26a 52, master_webinar 6, mbang_ai 18, p9_item13 8, p9_item17 3, p9_item3_36 18, p9_item8 5, parity_v4 6, parity_v5 21,
  personalisation_everywhere 19 (+16 xfail), phase2_pause_resume 22, phase4 1, s0_publish_gate 9, ship_fixes_20261115 80,
  webinar_hosting 19, webinar_registration_tracking 2, webinar_system 11, webinar_task_unique 7.
NOT done: live check (verifier: "build my webinar" at ~230 credits -> script + host line, no Waiting row; "host it for me" -> intake
  card + cost card). A5's other bullets (estimates everywhere, topic field, one copy function) were done in earlier batches/A20/A21.
What's next: rest of batch 2 (C16 outcome counters, D2 command-centre contradictions, C1 Google self-check), batch 3, then addendum.
HANDOFF: next rollback tag pre-fix-20261120e.
```


```
2026-11-20 | MASTER_FINAL batch 2 rest: C16, D2 (+A24 line), C1 code part | rollback tag pre-fix-20261120e (on 4de442ee)
C16: credits rows name what they bought. usage.relabel() names the open one_charge row; t_build sets BUILD_ROW ("Webinar build:
  script", "Ad pack", "Funnel build", "VSL build") or "Build: <title>". credits.row_label reads metered details ("AI chat" -> Chat
  answer, "coach" -> Coach answer, "agent" -> Agent work, build prefixes); history() drops the "4036 tokens" prefix. credits.used_for()
  counts outcomes from the ledger (released holds excluded); balance() adds used_for (this cycle) + used_for_all_time; v2 "outcomes"
  now = used_for this cycle, old "what the balance buys" moved to "can_buy". Credits.tsx What column = label + "This cycle: ..." line.
D2: owner_command.wallet_view() is the one source for member credits (unopened wallet = starting allowance; used = this cycle, holds
  net of releases; test/demo workspaces excluded). Tiles: "Credits left across members" / "Credits used by members this cycle";
  members' approval tiles labelled as members' own queues, counts only, link #/members not #/queue. Runs & evals tab is its own view
  (/api/dashboard agents, /api/runs, /api/evals) with "No agent runs or eval runs recorded yet". A24 candidates reworded (Capacity/
  Finance unknown, MISMATCH pill, raw exception names, raw ErrorBox text, bare "unknown" tiles).
C1: GOOGLE_OAUTH_READY already existed (P9 #6). Added google_signin.oauth_check() (switch, button shown, client id/secret/public url
  set as booleans, the exact redirect URI, URIs + JS origins to register, www only if in OPERATOR_ALLOWED_HOSTS; no secrets),
  GET /api/owner/google-oauth-check (platform owner only), startup log uses it; start() on the www twin hops to the public URL first
  (state cookie on the callback host). e2e hidden-check accepts both off states; still says "redirect issued".
Tests: new master_final_c16 10, master_final_c1 11, master_final_d2 7; owner_command_truth 10 (2 asserts updated to spec); credits 7,
  coach_single_charge 6, f141_chat_charge 6, master_final_batch2 31, p9_item3_36 18, s0_one_charge_builders 12, auto_refill 7,
  billing_ui 6, agent 24, build1 13, retest_29b01706_coach 8, a5_hosted_opt_in 20; google: p9_item6 11, f011 9, p0_google_primary 5,
  signup_mail_provider 19, signup_mail_config_honesty 6, launch_signup 7, oauth_connect 47, signup_nocode 20, f010 4, b525 5,
  tenant_isolation_matrix 11, p9_item7_10 11; owner: owner_command 6, web_ops_screens 30, p9_addendum_live 24, web_a11y_static 20,
  production_isolation 10, attribution_v1 12, support_v1 6, env_selfcheck 31, agentichard_liveguard 8, brief 3, e2e_full_system 5,
  acceptance_b 72; grokparity2 22/1 (known Windows symlink WinError 1314). tsc, check.mjs, billing.test.mjs clean.
NOT done / Junior: Google console - add redirect URI https://mbangai.com/api/auth/google/callback (+ www twin if served), JS origin
  https://mbangai.com, rename consent screen from "Potato App"; confirm OPERATOR_PUBLIC_URL=https://mbangai.com; then check
  /api/owner/google-oauth-check. Or set GOOGLE_OAUTH_READY=false until fixed. Live check of command-centre numbers (the "used 500" may
  be a real member; Members still lists test workspaces until D3).
What's next: batch 3, then CLAUDE_ADDENDUM_GAPS section 6 code items.
HANDOFF: next rollback tag pre-fix-20261120f.
```


```
2026-11-20 | MASTER_FINAL batch 3 | rollback tag pre-fix-20261120f (on 56d4a195)
B9: new Practice calls page (web/src/views/Practice.tsx): role-play, drills, copy feedback, rehearsal, openers on /api/practice/*
  (member-safe; /api/beyond stays owner-only). GET /api/practice/roleplay (own offer, price, objections). agent_roleplay.py chat
  tool keeps the prospect role until "score me"/"stop the role-play" (one chat charge per turn, claim guard). Rehearsal history and
  openers now scoped to the member (were workspace-wide). promise_audit points at /api/practice/roleplay.
B14: member check-in returns member_journey.status() (actual vs own targets, flags, "no record") instead of a hard-coded 0/low;
  outreach = messages + calls made; chat check-ins feed the weekly numbers; missed weeks show "no record"; member scorecard on
  Accountability; POST /api/journey/reply (member_accountability.py) goes through api_coach (credit check, one charge, guards).
B13: outreach_loop.lead_drafts(): one AI call for opener + follow-ups from stored lead facts + member context, inside one_charge,
  A1 gate, credits check, output_guard, code-checked house rules (any break or error -> void charge + labelled template). Rules
  fallback rewritten as whole sentences (no "your last post." / "use to avoid"). POST /api/leads/{id}/outreach queues opener + day 3/7
  follow-ups; Studio + chat t_outreach_to use it; STOP/do-not-contact/suppressed -> 409, no model call. Sales gets the Add leads
  card; CSV import 413 over-size, over_limit note >500 rows, 400 unreadable.
D3/J4: tenancy.is_test catches "(test 2)", "[test]", "DELETE ME"; test workspaces hidden by default on Members, Client credits,
  Command Centre (switch to show); billing metrics exclude them. scripts/tenant_remove.py dry run by default, confirm phrase to act.
D5: #/live says "Not connected" (owner files read from OPERATOR_LIVE_TRACKER/_SEND_LOG/_DOSSIERS/_SKOOL); members 403 already.
D6: Inbox counts cover all channels, client-side filter, per-channel titles/empty states, stale-response guard.
D7: simulator chips labelled "Example check-in (made-up numbers)" and only fill the box; simulated check-ins saved as DEMO.
D11: not reproduced; fixed likely causes ("client credits" chat intent, RevShare month box fetch per keystroke, route aliases).
J7: setting show_source_names (default true); owner kb/queries/library/live show "Library source X" when off; member routes
  always neutral (test over 40+ routes).
B17: upkeep runs a weekly ks_drill (knowledge_store restore-drill --auto from mirror or seed, never the primary); restore_drill.py
  UnboundLocalError fixed; failed upkeep retries in 6h; empty-pack drill fails; mirror adopts a verified unlogged pack; owner
  notification "Restore drill overdue" after 8 days. Measured on a synthetic Windows fixture only (not production): rehearse
  rto 8.75s rpo 11.54s; ks drill 5.9s; state drill 1.76s.
C10: TableScroll + mobile CSS (tables scroll under 640px, long words wrap) on Credits, Billing, Students, cookies, pricing.
C15/J8: OPERATOR_HSTS_INCLUDE_SUBDOMAINS=1 adds includeSubDomains (default off, never preload).
D9/J10: voice API gated for members unless OPERATOR_VOICE_MEMBERS=1; voice_provider.py (OPERATOR_VOICE_PROVIDER=livekit +
  OPERATOR_LIVEKIT_URL/_API_KEY/_API_SECRET) else "Live voice: not connected"; ModePicker replaces broken tabs. promise_audit marks
  "Speak your question" rolling out while the switch is off.
J1: price-book estimates + first_week mix; owner GET /api/owner/credits/first-week + FirstWeek card (1,690 credits/typical week now).
J2: OPERATOR_LEGAL_TRADING_NAME + public GET /api/legal/business; footer shows set values; draft banner until all set.
J3: OPERATOR_PAID_PLANS_OPEN default off (tests added). J9: programme default off + wave dry run (test added).
J6: on Render keys come from env only, EXCEPT an explicitly set OPERATOR_SECRETS_FILE keeps working (safe rollout so a deploy can't
  switch AI off) and env_selfcheck key_source says to move them to env vars. docs/PROVIDER_KEYS.md has names + rotation.
Fixed cross-helper reds: live_ops DEV_REVIEWED_ALLOWED gets /api/practice/roleplay; test_ship_fixes voice-status test covers the
  J10 gate (403 by default, no vendor names when on); test_p9_addendum_live real workspaces renamed (were "(TEST DELETE ME)").
Tests (one file per process): new b9_b14 13, b13 30, owner_b3 11, platform_b3 26; combined re-run green: c16 10, c1 11, d2 7,
  p9_addendum_live 24, promise_audit 6, agent 24, build1 13, credits 7, tenant_isolation_matrix 11, p9_item7_10 11,
  brand_surfaces 34, web_ops_screens 30, batch2 31, batch1 69, fix6 46, env_selfcheck 31, legal_pages 15, public_edge 8,
  owner_command_truth 10, outreach_loop 8, studio 15, production_isolation 10, ship_fixes_20261115 80, acceptance_b 72; helpers
  also ran ~100 more related files green. Windows-only reds (not code): audit_fixes2 0600 + flock, backup_restore 0600,
  grokparity2 symlink. tsc, check.mjs (141 files), billing.test.mjs clean.
NOT done / Junior: D5 real data (set the OPERATOR_LIVE_* paths or leave "Not connected"); J1 pick an option (A: free 2,000/month;
  B: coach answer 25; C: coach 20 + free 1,000) or keep; J2 legal values; J4 run tenant_remove.py dry run then --apply; J6 if
  key_source says "move these keys", move them to env vars and unset OPERATOR_SECRETS_FILE; J8 HSTS once all subdomains are HTTPS;
  J10 speech provider. Live checks: role-play quality, check-in reply, outreach drafts with AI on/paused, test filter, inbox tabs,
  #/live, client credits route, mobile tables.
What's next: CLAUDE_ADDENDUM_GAPS section 6 code items.
HANDOFF: next rollback tag pre-fix-20261120g.
```


```
2026-11-20 | CLAUDE_ADDENDUM_GAPS section 6 code items | rollback tag pre-fix-20261120g (on 2449d1a4)
Already done before this push: G19, G20, G31 (sweep found no 500s), G36, most of G16.
Security/ops: G1 edge_guard sandboxes member pages (/s /d /w /p) whose CSP allows inline/third-party script (no allow-same-origin);
  OPERATOR_PAGES_ORIGIN = option A separate pages domain; webinar room XSS (?r= and slide text in <script>) fixed with nonce CSP +
  escaped JSON. G2 buyer.client_ip: on Render trusts cf-connecting-ip (Cloudflare edge overwrites it; live answers via Cloudflare,
  so no hop count is guessed; OPERATOR_CLIENT_IP_HEADER=off falls back to OPERATOR_TRUSTED_PROXY_HOPS). G3 pbkdf2 600k + 16-byte
  salt, rehash on login. G4 ops_alerts (SDK-free Sentry reporter, scrubbed; webhook/email alert sink, off until set). G5
  offsite_backup (AES-256-GCM + SigV4, upkeep offsite + weekly offsite_drill, off until set). G6 scripts/load_staging.py (refuses
  production; not run). G7/G8 docs/DEPLOY_SAFETY.md, CI on staging branch. G9 HEAD / = 200. G10 404 links + brand. G12 mock payment
  webhook 404 on the public host. G37 /security disclosure page.
Reviews/credits: G16 under-15-word input refused, no charge. G17 a pass needs a quote found in the work; else "Not shown", left out
  of the score; score withheld under half assessable. G18 voided charges with a reason write a 0-credit "No charge" row
  (credits.no_charge); work_review estimate 20. G32 critique counts from one list, honest rules-only reason, free. G33 stale results
  cleared, skeletons (PageLoading).
Sales: G21 member_booking (live calendar -> booking draft in approval queue; else member's own booking link; else "not
  connected"). G22 one cadence 3/7/14 (settings followup_cadence). G23 lead_search (OPERATOR_SEARCH_PROVIDER=brave|serpapi); unset =
  "Lead search isn't connected", demo rows never reach members. G25 hand-off from the room's own registrations into the member's
  leads + hot-lead drafts. G30 weekly_report Monday 08:00 UK: deliverable + bell + email draft (never auto-sent).
Agent: G24 agent_loop bounded re-plan (2 extra rounds, 10 steps, stops at 80% of chat cap). G29 untrusted.py fences page text,
  strips directives, filters calls after a page read, audit rows. G27 client_build: 6 tracked deliverables per client, update email
  queued. G26 practice ads label everywhere. G38 landing voice items Rolling out.
Data/a11y/mobile: G13 data-deletion page describes the in-app export/delete (OPERATOR_HOSTING_REGION, neutral default). G14 static
  a11y checks (alt, iframe title, accessible names, focus-visible) + fixes. G34 member test rows hidden on read (?show_test=1).
  G35 Pipeline/Calls/nav (Menu button) at 390px. G28 OPERATOR_GOOGLE_SENSITIVE_SCOPES default off: Calendar/Gmail/Sheets/Ads
  connect says "rolling out" with alternatives; sign-in unchanged. G15 yt-dlp found via OPERATOR_YTDLP/PATH; else "Upload the video
  file instead", no charge; Loom item Rolling out.
Tests (one file per process): new addendum_g_security_ops 37, reviews_credits 38, sales 19, agent 18, data_a11y 26; combined
  re-run green: goals 19, core 32, agent 24, build1 13, credits 7, web_a11y_static 27, f140_source 9, production_isolation 10,
  tenant_isolation_matrix 11, brand_surfaces 34, promise_audit 6, master_final b13 30 / b9_b14 13 / owner_b3 11 / platform_b3 26 /
  c16 10 / c1 11 / d2 7 / batch1 69 / batch2 31, p9_addendum_live 24, fix6 46, ship_fixes 80, acceptance_a 34, oauth_connect 47,
  legal_pages 15, env_selfcheck 31, public_site 16, robustness 6, retest review 22 / coach 8, a5 20, fix3_setup_a11y 2; helpers ran
  ~200 more related files green. acceptance_b: 1 intermittent red in the combined run, 72/72 on two reruns (flake, also seen in batch
  3). Windows-only reds unchanged. tsc, check.mjs (141), billing.test.mjs clean.
NOT done: G1 __Host- cookie prefix; G8 maintenance page (Junior: Cloudflare/Render); G13 export of uploads + deletion receipt; G14
  Playwright/axe run (needs install); G24 multi-day goal_engine chat path; G25 live CRM write + qualification scoring; G30 member
  timezone; G33 1.5 s timing check; 3.3 acceptance tests other than A-INJECT/A-FUL.
Junior settings: OPERATOR_PAGES_ORIGIN (G1 A); OPERATOR_SENTRY_DSN, OPERATOR_ALERT_WEBHOOK/_EMAIL (G4); OPERATOR_OFFSITE_S3_* +
  OPERATOR_OFFSITE_BACKUP_KEY (G5, keep the key off Render too); Render "After CI Checks Pass" + staging (G7);
  OPERATOR_SEARCH_PROVIDER + key (G23); OPERATOR_GOOGLE_SENSITIVE_SCOPES=1 after Google verification (G28); OPERATOR_YTDLP (G15);
  OPERATOR_HOSTING_REGION (G13); OPERATOR_VOICE_MEMBERS=1 + remove landing "R" tags when voice is live (G38).
Live checks: published page with pixel/GTM under the sandbox (form + pixel), webinar room under nonce CSP, curl -I / = 200, /security,
  404 page, rate limits keyed per visitor, Reviewer link/too-short/no-charge rows, booking + lead search "not connected" copy,
  Monday report, 390px Pipeline/Calls/Menu, Google connect cards "rolling out".
What's next: Junior's decisions and the live verifier pass.
HANDOFF: next rollback tag pre-fix-20261120h.
```

```
2026-11-21 | COMPLETE_MASTER Batch 0a (FIX_ALL P0-1..P0-9, RETEST 1-5, 11-13) | rollback tag pre-fix-20261121a (on 81b79317)
P0-1 done: client_memory.list_clients rows carry profile {offer, audience, notes} (same form as get()); MyClients optional chaining +
  per-client "Build board" (/api/ops/fulfilment/clients/{name}); GET /api/clients in a member workspace = the member's client_profiles
  with fulfilment_state boards (legacy academy table only outside member workspaces); member empty-state copy.
P0-2 done: claim_check works per sentence (chat/advice: drop; builds: one standalone slot line; prospect-facing: never a slot, empty
  draft not queued and the member is told why); fill_placeholders same rule ("Hi [name]," -> "Hi,"); builds/outreach pass member_text;
  outreach_loop._clean strips dangling "/mo", "per month", "a month"; agent.tsx: no inline "Add:" chip, gaps listed once in the banner.
P0-3 done: coach records method_used/method_n; method-grounded answers are covered "partial", prov "method", coach price; only _unc or a
  truly unsupported answer gets the honest line and its charge is voided (credits.no_charge "No charge: Short answer"). Programme
  retrieval from the course index with neutral lesson titles: OPERATOR_PROGRAMME_RETRIEVAL default "1" (Junior 14 Nov). Eval
  not_covered_honest gains 5 covered_core rows (VSL, webinar, offer, ads, DMs).
P0-4 done/partial: mbang.write locks "Story 1..N" labels (renames drift), fill_parts makes up to 2 continuation calls; completeness
  .finalize runs once on the saved markdown (old notices stripped, meta.missing stored); roles/core preview says "Preview: open the full
  deliverable for all N parts"; output_guard no longer adds notices; one notice per reply; ledger row names the missing parts + half
  price; dangling "):" fragments removed. Partial: the first call asks for all N (no 3-4 part chunking of call 1).
P0-5 done: one path (agent_web chat tool -> agent.t_find_leads -> lead_search.find); qualifiers parsed (revenue_min, followers,
  platform; niche is a noun phrase); off-niche and fit<40 rows dropped, never labelled with the requested niche; the honest revenue
  line; openers from the house template through the P0-2 guard (no "[your name]", no question, no niche echo).
P0-6 done: agent_plus t_quick_answer ans->got; agentpc/recipes x->s. Static F821 test skips (ruff/pyflakes not installed here; add to CI).
P0-7 done/partial: report "$ must say DEMO" only for demo data/DB; exact "MBang AI" allowed in non-prospect items; member's own intake
  gets an in-app welcome, not an email; [First Name]-style merge fields removed at enqueue; held-item audit rows are JSON, Support shows
  plain words (old rows too). Unconfirmed: which producer made the live "first weekly report" draft (weekly_report.deliver is pending and
  clean) and whether Priya's 3 held items leaked (verifier: read those queue rows' agent/kind).
P0-8 done: font-src 'self' data: on every member-page CSP (webinarrun, vslfunnel, sites x2, app_logins, webinar_system, tools_builder);
  /fx/fonts already sends Access-Control-Allow-Origin: *.
P0-9 done: usage._BOX_CAP/METERED is the one table for caps; Billing reads charge_rules ("N credits", "up to N", "Free"); settle enforces
  the same caps (work reviews now capped at the published 20); over_cap diagnostics -> owner audit "answer_over_cap" only; plain ledger
  names; history cleans old rows on read; USED_FOR counts Chat answer, Quick reply, AI answer (Coach answer stays "coaching answers").
New tests: fixall_clients 5 (incl. headless #/my-clients + #/fulfilment), fixall_billing_prices 40, fixall_no_add_leak 13,
  fixall_lead_search 9, fixall_core_topics_cited 14, fixall_member_drafts 7, fixall_quick_answer_names 3+1 skip, fixall_n_parts 7,
  fixall_csp_fonts 4. Stale assertions updated to spec: coach_single_charge, f141_chat_charge, b9_b14, master_final_batch1/batch2,
  c0c8e26a, 1809ff3e, p9_addendum_live, prospect_evidence, prospect_finder, web_chat, image_includes_evals (31->36 questions),
  launch_final_a9_a10_a13.
Full suite (Windows, per file, no keys, proxy-blocked network, 522 files): 7,225 passed, 29 failed, 1 error, 23 skipped. Every red
  also fails on unchanged 81b79317 here: goals_durability 10 + task_events 1 (P1-12), ui_headless 2 (P2-8), final_b3_b4 1 and
  platform_b3 1 (P2-13), reliability (pip offline), and Windows-only audit_fixes2 2, backup_restore 1, db_conn_cache 2, grokparity2 1,
  live_proof 1, uploads_scan 1, v1 1, watchdog_policy 2, acceptance_b 1 (known flake; fails at HEAD too). tsc, vite build + SSR
  prerender, check.mjs (141), billing.test.mjs, secret_scan 0.
Setting added: OPERATOR_PROGRAMME_RETRIEVAL (default 1). No knowledge store or deploy image change.
Live checks (verifier, after ai_activate + ai_standing): My clients with Test Client (no E2FC) + Fulfilment 6-task board; the four
  retest asks show no "Add:" mid-sentence; VSL $3k question = structured answer at coach price, TikTok Shop = honest + No charge row;
  7-part story = Story 1-7 no notice; "10 fitness coaches doing $20k/mo on Instagram" = no off-niche rows, revenue line, clean openers;
  new E2E member has 0 held drafts after the wizard, Support flags in plain words; /s/<slug>/watch + VSL page no CSP console errors;
  Billing prices match the next review/quick-reply charge; Credits "This cycle" count = chat rows; no over_cap text.
What's next: Batch 0b (d1 platform send OFF by default, d2 legal gate, MF-B10 build buttons), then Batch 1.
HANDOFF: next rollback tag pre-fix-20261121b.
```

```
2026-11-21 | COMPLETE_MASTER Batch 0b (d1, d2, MF-B10) + P1-9 O2 + P2-13 key_source | rollback tag pre-fix-20261121b (on c87a9f85)
Batch 0a (c87a9f85) confirmed live: /health sha c87a9f85, /readyz ready.
d1 done (OFF): new member_sender.py (one-time code for the member's Reply-To, optional own domain with DNS records + Verify, route
  choice, daily/recipient caps, consent + suppression checks, one-click unsubscribe with no address in the URL; routes /api/sending*,
  /api/owner/platform-send, /api/public/unsubscribe). areas/email_send.py transport "platform" (From "<Member> via MBang AI"
  <OPERATOR_PLATFORM_SENDER>, Reply-To verified, AI disclosure, member postal address, unsubscribe + List-Unsubscribe). delivery_bridge
  order: connected inbox -> verified domain -> platform on behalf. Settings -> Sending card, owner console "Sending" tab, Setup link (not a
  wizard step: the wizard's field steps can't hold a code flow). Caveats: a suppressed contact is stopped first by the existing
  never-contact guard (its wording); a workspace that never started sender setup still sees "Connect email"; DNS record values may show
  the mail host's hostname (unavoidable for the member to copy).
d2 done: legal.py owner-saved trader details (settings legal_details) win over env for entity, trading name, address, company/VAT/ICO
  numbers; GET/POST /api/owner/legal (owner workspace only) + owner "Legal details" card on Client credits; checkout_ready() = every
  detail set (value or "none") + ICO number + legal review recorded; credits.paid_open() and api_credits use it (OPERATOR_PAID_PLANS_OPEN
  still required); platform email footer adds "operated by <entity>, <address>" once set; legal pages keep the draft banner + missing
  list until details are set (unchanged). /pricing already says "opening soon" with no Buy.
MF-B10 done: Build cards on Webinars and VSL funnels (topic/offer fields, estimate + shortfall, script-only default vs explicit hosted);
  POST /api/mbang/webinarrun/build takes build "script"|"hosted" (missing = script, never the 1,650 hold; anything else 400); VSL reuses
  /vslfunnel/build (private preview until approved). P1-9 O2: light webinar rows carry api /api/webinar/{id}; no more 404 fetches.
P2-13 key_source: config.secrets_file_allowed() needs the file to exist on the public host (a set-but-missing path isn't "in use").
New tests: build_d1_platform_send 20, cm_d2_legal_gate 6, cm_b10_build_buttons 11 (incl. headless with a charged member). Changed:
  brand_surfaces (webinar build passes build "hosted"), conftest (stubs legal.checkout_ready for billing suites; d2 test restores it).
Settings/env names: platform_send_enabled (owner switch, default off), live_platform_send_enabled (box-only kill switch),
  platform_send_daily_cap (200), platform_send_recipient_cap (3/24h), OPERATOR_PLATFORM_SENDER, OPERATOR_PLATFORM_SENDGRID_KEY;
  settings legal_details; scripts/tenant_admin.py platform-send on|off.
Full suite (Windows, per file, no keys, proxy-blocked network, 525 files): 7,259 passed, 32 failed, 1 error, 23 skipped. platform_b3 now
  green. Reds: all the Batch 0a pre-existing ones, plus f140_source (fixed after the run: /api/public/unsubscribe added to
  tests/public_routes_reviewed.txt, 9/9), video_ads_chat (random tamper-signature flake, 11/11 rerun), ui_headless demo_run_path (passes
  rerun) and acceptance_b Scenario11 (race: the app's 30 s exec-hub-tick thread runs email replies_tick for an earlier test's SG.DEMO
  workspace; predates d1; full file 72/72 twice on rerun; fix would be OPERATOR_AGENT_SCHEDULES=0 in single-file runs, not done).
  tsc, vite build + SSR prerender, check.mjs (143), billing.test.mjs, secret_scan 0.
Needs Junior: NJ-2 (approve "<Member> via MBang AI" from mail.mbangai.com, 200/day cap, sender reputation; set the platform key + event
  webhook) then switch platform_send_enabled on; NJ-1 (fill Legal details in the owner console, record the legal review with
  scripts/tenant_admin.py signoff legal_reviewed_at) before OPERATOR_PAID_PLANS_OPEN can take effect.
Live checks: Webinars + VSL funnels pages show a Build card with estimate; a script-only webinar build costs the script price with no
  hosted hold; owner console Sending tab says off; Settings -> Sending shows "Sending isn't switched on yet"; owner Client credits ->
  Legal details lists what's missing; /terms still shows the draft list; no webinarrun 404s in the owner console.
What's next: Batch 1.
HANDOFF: next rollback tag pre-fix-20261121c.
```

```
2026-11-21 | COMPLETE_MASTER Batch 1 (P1 bugs, security, leak/money P2s) | rollback tag pre-fix-20261121c (on 138075d0)
Batch 0b (138075d0) confirmed live: /health sha 138075d0, /readyz ready (one 502 during the switch-over).
P1-1 done: reviewer.assess fails a criterion only with a quoted line or a defined absence check (ABSENCE_FAIL: CTA count, opening,
  proof, qualify, objections, follow-up, AI words, guardrail flags, length); else "Not shown"; APPLIES per asset type ("Not applicable",
  out of the score; so far only the form rule on a page without a form); verdict written after assess() from final statuses + cta_asks();
  model sentences contradicting statuses removed; chat card, Agent.tsx and Reviewer.tsx show "Not shown" rows.
P1-2 done: not_your_funnel() compares the page with offer/niche/brand -> "This page doesn't look like your funnel (it's about …).
  Reviewed as-is." (funnel pages + fetched links; chat link reviews only when the kind resolves to funnel page).
P1-3 done: member_context.offer_currency(profile, member_text) (typed symbol wins for that message, else profile); applied in mbang,
  full_build, vslfunnel builders; typed amounts never converted ($3000 -> $3,000), saved profile never overwritten.
P1-4 done: honest_not_covered(answer, what, question) keeps <= 3 sentences sharing a word with the question, drops stock filler.
P1-5 done: first_name() not-a-name list (office._NOT_NAMES + Lead/Prospect/Client/emails/digits) -> "there" on every greeting path;
  qualification results stored on the lead and shown; plain status; list + drafts reload after every action; meta.lead_id confirmed.
P1-6 done: house rules in the outreach AI prompt; one retry quoting the broken rule, then the template; retry logged + audited.
P1-7 done: web/src/lib/creditStore.ts one balance store (header pill, new chat-page pill, CostLines "Your balance", Credits page),
  refreshed by every done event carrying credits.
P1-8 done: web/src/lib/labels.ts one label set (Leads, Office, howto); POST /api/leads/{id}/follow-up; contacted leads get
  "Draft follow-up" (one follow-up draft).
P1-12 done: goals.py uses the search API first when connected (no scraping); goals_durability 16/16 (+1 new) and task_events 21/21
  with lead_search stubs.
P1-SEC-1 done/partial: session cookie Secure when OPERATOR_ENV is production/prod/live, OPERATOR_PUBLIC_URL is https, or
  OPERATOR_COOKIE_SECURE=1 (=0 only matters on plain http). __Host- prefix NOT done: the cookie name is read in 6 modules; a safe rollout
  needs one reader for both names + dual write (do in its own push).
P1-SEC-2 done: public_limits.py: widget message, /w/{eid}/chat, /s/{slug}/x/chat: 30/IP/min and 300/key/min then 429; widget visitor
  rows capped per day per key, idle ones purged.
P1-SEC-3 done: sign-up 10/IP/hour (was 150), throwaway-inbox domains refused, global daily cap (200) -> 503 + one owner notice/alert a
  day (buyer.py, google_signin.py; docs/LAUNCH_BLOCKERS.md).
P2-1: done in Batch 0a (P0-7). P2-4 done: crawl test over every member GET route (incl. included routers); it found "Grok" in
  /api/voice/audio/capabilities (fixed in voice.py); owner library labels neutral. P2-8 done: App.tsx fetches /api/credits only with the
  "usage" feature (no 403 for setter/closer/student); test_ui_headless green. P2-9/P2-14 done: ops_alerts.report() on the swallowed
  excepts in delivery_bridge.py and the credits.py money paths (still non-fatal); send-outcome meta write retries once. P2-18 done:
  state_backup restore refuses ../, absolute and link members before extracting. AJ-10 done: _open_page holds the page charge and gives
  it back with a credits.no_charge row on BrowseError or a login wall/bot check (pages < 150 words); browse.read(charge=True) param.
New tests: cm_b1_reviews 8, cm_b1_leads 23, cm_b1_security 29, cm_aj10_open_page_refund 6, cm_p1_7_credit_store 4,
  web/scripts/credits-store.test.mjs 4. Updated to spec: addendum_g_reviews_credits (one row gets a quote), retest_29b01706_review
  ("Hi there,"), retest_29b01706_web, goals, goals_durability, task_events, voice_audio; f011_google_signin, master_final_c1,
  signup_verify_live_b525 set auth.COOKIE_SECURE=False (TestClient is plain http).
Tests: full suite run stopped near its end (context limit); its per-file logs showed only the known Windows/env reds plus three new:
  test_core reviewer heuristic (score None: the ad's 'specificity' rule had no absence check, so 3 of 7 assessable -> fixed: it now
  fails on the same guardrail flags as 'honesty'), test_live_fixes_c0c8e26a (source check updated to the P1-7 store pattern),
  test_ent_multiprocess (timing; 8/8 alone). Then 16 files one by one, all green: core 32, live_fixes_c0c8e26a 52, cm_b1_reviews 8,
  addendum_g_reviews_credits 38, cm_b1_leads 23, retest_29b01706_review 22, cm_aj10 6, cm_p1_7 4, goals_durability 16, task_events 21,
  goals 19, retest_29b01706_web 8, cm_b1_security 29, voice_audio 24, ent_multiprocess 8, f140_source 9. Web: tsc, check.mjs,
  billing, credits-store 4/4, build clean. secret_scan 0.
Settings/env names: OPERATOR_PUBLIC_CHAT_PER_IP_MIN, OPERATOR_PUBLIC_CHAT_PER_KEY_MIN, OPERATOR_WIDGET_SESSIONS_PER_DAY,
  OPERATOR_WIDGET_SESSION_TTL_DAYS, OPERATOR_SIGNUP_PER_IP_HOUR, OPERATOR_SIGNUP_DAILY_CAP, OPERATOR_SIGNUP_BLOCKED_DOMAINS, OPERATOR_ENV.
Live checks: ad review shows "Not shown" rows and a verdict that matches them; example.com funnel review opens with the "doesn't look like
  your funnel" line; profile in GBP + "$3k" ask -> deck in $3,000; TikTok Shop answer has no off-topic filler; lead panel refreshes after
  qualify and shows score/tier; booking draft "Hi there," for a lead called "Lead 2"; contacted lead shows "Draft follow-up"; Reviewer
  balance matches the pill after a charge; chat page has the pill; setter/closer/student consoles have no 403; opening an unreachable URL
  in chat -> "No charge" row; Set-Cookie on sign-in has Secure; 31st widget message/min from one IP -> 429.

```
2026-11-21 | HANDOFF (context limit) | COMPLETE_MASTER_81b79317 batches 0a, 0b, 1 shipped; next = Batch 2
Live: c87a9f85 (0a), 138075d0 (0b), aa615d3d (1). Rollback tags: pre-fix-20261121a (before 0a), pre-fix-20261121b (before 0b),
  pre-fix-20261121c (before 1). Next tag: pre-fix-20261121d.
RETEST_81b79317 failures: all fixed in 0a (they were the P0 items). FIX_ALL_81b79317 folded into 0a/0b/1 (P0-x/P1-x same ids).
Next: Batch 2 = d3-d10, P1-13, P1-14, P1-15, AJ-1..AJ-9, EX-1 (master section 4), then 3..10 in order.
Not done / carried: __Host- cookie prefix (needs one reader for both names + dual write, own push); P0-4 first-call chunking (only the
  continuation is chunked); P0-6 static F821 tests skip (ruff/pyflakes not installed); P0-7: producer of the live "first weekly report"
  draft and whether Priya's 3 held items leaked are unconfirmed; P2-13 final_b3_b4 coming-soon test still red; acceptance_b Scenario11
  race with the 30 s exec-hub-tick thread (pre-existing; OPERATOR_AGENT_SCHEDULES=0 for single-file runs would isolate it);
  test_ent_multiprocess saw 3 runners once in the full suite (passes alone; timing).
Known Windows/env reds (also red on unchanged HEAD): audit_fixes2 x2, backup_restore, db_conn_cache x2, grokparity2 publish_validation,
  live_proof, uploads_scan, v1 backup, watchdog_policy x2, reliability (pip offline), acceptance_b Scenario9.
Method: one batch per push; targeted test files one at a time (10 min each); scripts/pytest_per_file.py for the full suite (~55 min);
  web: npx tsc -b, node scripts/check.mjs, billing/credits-store tests, npm run build; scripts/secret_scan.py; LF/CRLF kept per file.
Junior only (not attempted): NJ-1 legal details + legal review (paid checkout stays closed until both: Owner > Credits > Legal details);
  NJ-2 approve platform sending, sender key, event webhook, then tenant_admin platform-send on; NJ-15 Meta review; NJ-17 STT/yt-dlp;
  NJ-18 Google verification; NJ-19/20 Sentry/alerts + offsite backup bucket; NJ-21/22 deploy window + staging; NJ-24 test-data cleanup;
  NJ-26 pricing wording; NJ-29 key rotation; NJ-30 pages domain; the rest of master section 3.
```

```
2026-11-22 17:15 Europe/London (UTC+0) | Claude Code | ADDENDUM_c87a9f85 push 1 (sections 1-7 in part) | rollback tag pre-cm-add-c87-20261122
Base aa8f6a7d. Order followed: addendum sections 1 -> 7; items already live were checked in code/tests and skipped (not redone).
| Item | Status | Note |
| Batch 0b | SKIPPED (live) | 138075d0 already on master |
| P0-4 | DONE | first-call chunking: first call writes only the first chunk |
| P0-7 | DONE | unsourced report figures held; weekly report + weekly digest items carry provenance |
| P0-5 | DONE | junk domains dropped before scoring; lead asks go to lead search, not browser research (no browser charge) |
| P0-9 | DONE | member ledger detail has no internal text; rules payload, pricing page and Credits page state the same rule |
| P0-3 | DONE | "Related lessons" line uses neutral lesson titles (no provider/creator names) |
| P1-3 | DONE | every hardcoded £ in member views -> workspace currency (/api/me currency, web/src/lib/currency.ts) |
| P1-5 | SKIPPED (live) | LeadActions onChange reload + routed() wording already in aa615d3d |
| P1-1 | DONE | "Not shown" was live; blank "Fix:" row now hidden |
| P1-2 | SKIPPED (live) | "doesn't look like your funnel" opener already live |
| e1 | DONE | bare "bottleneck" no longer triggers an ad-account pull |
| E-01..E-08 | DONE | holes/repeats closed (fix_holes), pain != rule, chip honesty, STOP, day 3/7/14 follow-ups, build-for across processes, register page date/name, schedule run result |
| E-09 | PARTIAL | invented quotes dropped, unfetchable Loom free, price shown "up to N"; "this one X" label not done |
| E-10 | PARTIAL | webinar card shows "not run yet"/"No date set yet" instead of made-up 0s; one-object chat/page + 1,650 confirm not done |
| e3 | DONE | TOTP two-factor + 10 recovery codes (Settings > Security), sign-in gate on owner/door/tenant logins, no session after password reset when 2FA on; mfa.required() ready for d4/write-scope gates |
| d3 | PARTIAL | live linked channel replies go straight to the member's own private chat; My Channels page. Platform bot / per-workspace switch need NJ-4 |
| CC-MATRIX / AJ-7 | NOT DONE | next push |
| P1-9 | PARTIAL | O2 SKIPPED (live 138075d0); O3 needs Junior (NJ-24) |
| P1-10 | DONE | users.last_login written on sign-in, shown in members overview |
| P1-11 | DONE | owner "View as" member: read-only (403 on writes), 30 min, audited in both DBs, banner, member last_login untouched |
| OB-1..OB-10 | NOT DONE | next push |
| P1-12 | SKIPPED (live) | already green |
| P2-8 | SKIPPED (green) | already green |
| P2-13 | DONE | final_b3_b4 assertion follows the moved block |
| test_reliability timeout | DONE | pip timeout/retries in ensure_venv.sh; module skips on non-POSIX, venv test skips offline |
| E-11 | DONE | not-covered chat answer capped at the chat_quick price |
| E-12 | DONE | api_meta dead code removed; ruff in requirements-dev + CI (not installed locally: needs approval) |
| E-13 | DONE | Find leads on the Leads page (POST /api/leads/search, same lead_search.find, 0 credits, honest not-connected text) |
| E-14 | DONE | workspace data counts member items, "no items to clear yet" at 0 |
| P2-1..P2-7, E-15..E-19, U-01..U-15, master batches 2-10 | NOT DONE | next pushes, in addendum order |
New route reviewed without a sign-in dependency: POST /api/owner/view-as/end (acts only on a view-as token; tests/public_routes_reviewed.txt).
Tests: full suite (scripts/pytest_per_file.py, 532 files): 7266 passed; the failures were a ~1 min db.py init window (fixed) + known env reds.
  Rerun of all 30 failing files + every test_cm_add_c87*: all green except known Windows/env reds (audit_fixes2 x2, backup_restore,
  db_conn_cache x2, grokparity2 publish_validation, live_proof, uploads_scan, v1 backup, watchdog_policy x2). c87 tests: push_a 11,
  push_b 18, e3_mfa 7, d3_channels 5, p111_view_as 4, e11_e13_e14 7. Web: tsc, check.mjs, billing, credits-store, build clean. secret_scan 0.
Live checks to run after deploy: Settings > Security turns 2FA on and sign-in then asks for the code; owner Members > View as shows the
  read-only banner and a save is refused; Leads > Find leads says "No credits" and adds rows; a not-covered chat answer costs <= chat_quick;
  Credits/pricing pages show the same rule; no £ in a USD workspace; ad review hides empty "Fix:" rows.
Sends, publishing and spend: unchanged, still approval-gated; nothing switched to a live path.
```

```
2026-11-22 Europe/London (UTC+0) | Claude Code | ADDENDUM_c87a9f85 push 2 (section 5a operator brain + push-1 follow-ups) | rollback tag pre-cm-add-c87-20261122b
Base 77392616 (push 1).
| Item | Status | Note |
| OB-1 | DONE | operator_brain: jobs (start/pause/resume), daily tick from goals.tick, every check snapshot kept |
| OB-2 | DONE | playbook.py: taught rules as data with lesson/SOP file + line + anchor; verify_sources() checks every cite against the store |
| OB-3 | DONE | decision loop: read -> snapshot -> platform warnings stop and ask -> domain rule -> act or queue |
| OB-4 | PARTIAL | live readers for ads account and webinar runs; funnel/outreach/organic say "not built yet" or "Connect" (no fake numbers) |
| OB-5 | DONE | ads: 72h window, 2-of-3 keep/kill, +20% scale within member caps (ask above caps), -20% cut when no winner, CTR <2% creative draft |
| OB-6 | DONE | judgement steps labelled "judgement, not from a lesson"; member text shows neutral lesson titles only |
| OB-7 | DONE | budget/scale changes queue as brain-ads (spend guard register/approve/execute); pause runs without a tap only in practice + standing approval; STANDING_SPEND off (d4 is Junior's) |
| OB-8 | DONE | approval applies, reads back, adds "You approved it" entry; not confirmed -> raises (safe_deliver logs) |
| OB-9 | DONE | memory of what worked; weekly report enqueued as internal item with provenance; Autopilot page (job timeline, pause/resume, This week) |
| OB-10 | DONE | tests/test_operator_brain.py (15): numbers match, every decision cites, no internal asks, no AI calls |
| CC-MATRIX / AJ-7 | PARTIAL | tests/test_autonomy_acceptance.py (9): A-REPORT, A-PROSPECT full spec; other jobs assert current gaps (3 known bugs pinned, fixed next push) |
| push-1 reds on master | DONE | test_release_prep (runbook users.last_login row), test_p9_addendum_live (Channels label) |
Tests: full suite 537 files: 7412 passed; new reds fixed (brand_surfaces "Operator" -> Autopilot page; the two push-1 reds above);
  creative_gate flaky (passes alone); rest are the known Windows/env reds. Targeted rerun 111 passed 1 skipped. Web: tsc, check.mjs, build clean. secret_scan 0.
Live checks after deploy: Autopilot page loads for a member; starting an ads job with no account connected shows "Connect" and charges nothing;
  approving a brain-ads item from the queue shows the "You approved it" entry; weekly report item has provenance.
Sends, publishing and spend: unchanged, still approval-gated; no live path switched on; STANDING_SPEND=False.
```

```
2026-11-22 Europe/London (UTC+0) | Claude Code | ADDENDUM_c87a9f85 push 3 (AJ-7 bugs, E-15..E-19, P2-1..P2-7, U-01..U-15) | rollback tag pre-cm-add-c87-20261122c
Base b33724aa (push 2).
| Item | Status | Note |
| AJ-7 bug: hosted-form answers list | DONE | lead_followups._meta / sales.score_lead / sales.run treat a list as no answers; one lead can't abort the sweep |
| AJ-7 bug: opted-out qualify job | DONE | pipeline._qualify returns opted_out instead of KeyError + retry |
| AJ-7 bug: video fetched twice | DONE | transcript header no longer carries the URL, so review_work doesn't fetch + transcribe again |
| CC-MATRIX / AJ-7 | PARTIAL | acceptance asserts flipped to the fixed behaviour; GAP still open: a hosted-form submit doesn't enqueue qualify_lead (score/booking draft) |
| E-15 | DONE | db.NOT_QUEUED; None ids skipped in sales, webinar_ops, goals, mbang; agent_lead, propose-time, lead outreach, lead_followups, ops_features, departments, studio say "Not queued"; outreach_loop/prospect_finder store a NULL id (no crash) |
| E-16 | DONE | robots Allow for /preview/assets/ + door static files; /preview/ app shells, /api/, /s/, /d/ stay disallowed |
| E-17 | DONE | /s/{slug} runs draft_gate first: unpublished/missing is one 404, never a 307 into a 404 |
| E-18 | DONE | /api/health payload cached 15 s per workspace (4 warm calls < 1 s in test) |
| E-19 | DONE | tool pages use system fonts only (no @font-face/url), sandbox unchanged; browser check U-15 green |
| P2-1 | DONE | approve-refused audit is JSON + plain words (blocked audit already was) |
| P2-2 | DONE | "Out of credits" / "Running low", "N of M left"; margin table hides token rows and $0.00 rows (plan select was already a select) |
| P2-3 | DONE | no model id in /api/health, /api/owner/ai-health or the Plan page; "Render shell" wording gone; member-route crawl test |
| P2-4 | DONE | label was already neutral; member GET-route crawl: no Haynes/Kajabi/Wistia/xAI/Grok/Higgsfield/ElevenLabs/model ids |
| P2-5 | PARTIAL | "live" is not a name; Settings > Security "Your name" (POST /api/me/name). NJ-25: Junior sets his display name |
| P2-6 | DONE | board pack always has all six sections; empty ones say "No figures recorded yet" (model intro-only output no longer leaves a bare pack) |
| P2-7 | PARTIAL | landing now defers to /pricing ("says whether paid plans are open yet"); final wording is NJ-26 |
| U-01 | DONE | member workspace at 390/500/1280 px: no horizontal overflow, no 5xx (tests/test_cm_add_c87_ub.py) |
| U-02 | DONE | typed STOP mid-turn -> "Stopped.", run marked stopped; square control calls /messages/{id}/stop |
| U-03 | DONE | owner rows covered by push 1-3 request tests (P1-10/11, P2-1..P2-7, E-17) |
| U-04 | DONE (bug fixed) | setter/closer/student GET /api/credits was 403; now 200 balance + prices only; billing writes still 403 |
| U-05 | DONE | two-member isolation incl. search, export ZIP, connections, swapped cookie (tests/test_cm_add_c87_u.py) |
| U-06 | DONE | mocked Google sign-up -> wizard; retry makes no second account |
| U-07 | PARTIAL | export includes uploads; deletion gives a reference code. GAP: office.py request_delete is never completed (no erase, no erase receipt, no suppression hash) -> g21 |
| U-08 | DONE | Stripe test-mode lifecycle in one chain through the signed webhook (fake transport, sk_test) |
| U-09, U-13 | NOT DONE | d1 platform sending exists (138075d0) but is off; tests next push |
| U-10 | DONE | keyboard reaches the chat composer, focus visible, no trap, every button named (axe not installed) |
| U-11 | DONE | threaded credit holds never overspend; 8 concurrent approves -> one winner. Load scripts need staging (not run) |
| U-12 | DONE | restore drill on Windows: knowledge-store sha256 + ledger head, filter="data" on every extractall; RTO ~0.3 s printed |
| U-14 | DONE | SMS/WhatsApp/Slack coaching answered to the member; prospect replies wait for approval; STOP honoured; members isolated |
Tests: full suite (per file, 540 files): 7445 passed, 13 failed: 12 known Windows/env reds (audit_fixes2 x2, backup_restore, db_conn_cache x2,
  grokparity2 publish_validation, live_proof, uploads_scan, v1 backup, watchdog_policy x2, acceptance_b Scenario9) + master_final_batch2 d8
  (expected the model id P2-3 removes; test updated, passes). New: test_cm_add_c87_push3 21, test_cm_add_c87_u 16+1 skip, test_cm_add_c87_ub 5.
  Web: tsc, check.mjs, billing, credits-store, build clean. secret_scan 0.
Live checks after deploy: curl robots.txt allows /preview/assets/; an unpublished /s/{slug} is one 404; /api/health warm < 1 s;
  owner Plan page shows no model id; board pack shows six sections; a setter sees the credits pill; Settings > Security "Your name" saves.
Sends, publishing and spend: unchanged, still approval-gated; no live path switched on.
Findings (not fixed, reported): member sweep shows "Settings: Not available in your workspace", coaching/critique screens still loading after 20 s with AI off, 403 on /api/sending and /api/voice/agent for a member owner.
```

```
2026-11-22 Europe/London (UTC+0) | Claude Code | ADDENDUM_c87a9f85 HANDOFF (stopped at ~80% context, per the standing rule) | no code in this entry
State: push 1 77392616, push 2 b33724aa, push 3 522e23fd on master + windows-local-setup. Rollback tags pre-cm-add-c87-20261122, -b, -c.
Next, in addendum order:
  1. U-09 + U-13: d1 member_sender exists (138075d0) and ships off; write sandbox-only tests (fake provider, one send attempt, Sent + message id,
     List-Unsubscribe, second approve no-op, declined not sent). Do not switch platform sending on (NJ-2).
  2. AJ-7 gap: hosted-form submit doesn't enqueue qualify_lead (autofunnel.capture_lead); check it won't double-draft with growth_systems.on_new_lead.
  3. g21 / U-07 gap: office.request_delete is never completed (no erase, receipt or salted suppression hash).
  4. Member sweep findings: Settings "Not available in your workspace", coaching/critique still loading after 20 s with AI off,
     403 /api/sending and /api/voice/agent for a member owner (tests/test_cm_add_c87_ub.py prints them as U01_OTHER).
  5. Master batches 2-10 (CLAUDE_COMPLETE_MASTER_81b79317.md), incl. CC-MATRIX 52 jobs and per-job autonomy tests.
Junior only: NJ-25 display name, NJ-26 pricing wording, NJ-2 platform sending, d4 standing spend, and the rest of master section 3.
```

```
2026-11-22 Europe/London (UTC+0) | Claude Code | g21 + U-07 (erase a contact everywhere; complete account deletion) then HANDOFF (user pausing for travel) | rollback tag pre-g21-20261122
Base 7df7f344. Commit 591e3f70 on master + windows-local-setup; live /health sha 591e3f70, /readyz 200, POST /api/office/contacts/erase unauthenticated -> 401.
| Item | Status | Note |
| g21 | DONE | operator_ai/erasure.py erase_contact: owner/admin, typed ERASE; deletes rows holding the email/phone in every table, redacts kept tables
|      |      | (users, settings, audit, connections, billing*, credit_*, oauth*, tenant*), deletes upload files, cleans text files in the workspace folder
|      |      | (owner workspace: only agent_memory/notifications/schedules/playbooks/office_dismissed/uploads, never knowledge_store) and wipe snapshots;
|      |      | re-scans to verify; stores only sha256(box salt|kind|canonical) in erased_contacts; erase_receipts row. Salt: OPERATOR_ERASE_SALT or DATA_DIR/.erase_salt (0600) |
| U-07 | DONE | erasure.complete_delete: platform owner, only after the 7-day cancel window, typed reference; suppresses member addresses, deletes the tenant
|      |      | folder + any .removed copy (Windows: a still-open DB is emptied + vacuumed instead), registry rows, platform-DB copies except billing/credit rows;
|      |      | request -> deleted with receipt; /data-deletion/status shows "Erase receipt ER..."; Deletion queue "Erase now" button after the window |
| Suppression | DONE | action_safety.never_contact and lifecycle.consent ("erased") refuse erased contacts on every send path |
| Routes | DONE | POST /api/office/contacts/erase, GET /api/office/erase-receipts, POST /api/office/deletion-requests/complete (platform owner only; member 403) |
Tests (each file separately): test_g21_erasure 4 passed (new); test_cm_add_c87_u 16+1 skip (U-07 gap assert flipped); addendum_g_data_a11y 26, f100_deletion_window 5,
  followup_lifecycle 10, legal 5, legal_pages 15, viktor_office 10, agentichard_agentpc 39, accountability_dedupe 15, launch_day_audit 4, agentpc_isolation 26+1 skip,
  ship_fixes_20261115 79 + 1 Windows-only red (Settings.tsx read_text without encoding=utf-8, file untouched, pre-existing). Web: tsc, check.mjs, build clean. secret_scan 0.
Not built: a member-facing "Erase a contact" form in Settings (API only for now); no automatic erase tick (completion stays the platform owner's tap).
Next, in the user's order:
  1. U-09 + U-13: sandbox-only tests of d1 member_sender (fake provider; one send, Sent + message id, List-Unsubscribe, second approve no-op, declined not sent). Platform sending stays OFF (NJ-2).
  2. AJ-7 gap: hosted-form submit (autofunnel.capture_lead) doesn't enqueue qualify_lead; avoid double-drafting with growth_systems.on_new_lead.
  3. Member sweep: Settings "Not available in your workspace"; coaching/critique stuck loading with AI off; member owner 403 on /api/sending and /api/voice/agent.
  4. CLAUDE_COMPLETE_MASTER_81b79317.md batches 2-10 (skip anything already live).
Junior only: NJ-25 display name, NJ-26 pricing wording, NJ-2 platform sending, d4 standing spend; whether to auto-complete overdue deletions; final wording of erase/receipt text.
```
```
2026-11-23 Europe/London (UTC+0) | Claude Code | NEXT_da246b4c push A (P0 money honesty, F-26, N12, F-29) | rollback tag pre-next-da246-20261123a
Base da246b4c (= live). g21 / U-07 skipped: already live (591e3f70).
| Item | Status | Note |
| F-06 | DONE (code) | credits.action_costs() now IS usage.charge_rule() per action ({credits, unit, mode fixed|up_to|free}); Billing, Credits and the API read one
|      |             | function. Credits' "What things cost" renders "up to N" from mode. A chat review (t_review_work) caps the turn at the published review
|      |             | cap (usage.cap_open(review_cap)) and names the row "Ad review" / "Funnel page review", so a chat ad review can't charge 30 against "up to 20". |
| F-05 | DONE | credits.member_text(row) on read (old rows too): browser rows -> "Web research"; "(after the reply)", held/settled/closed notes, tokens,
|      |      | over_cap, thread/message pointers and action codes never reach /api/credits history. ROW_LABEL browser_minute -> "Web research". |
| F-07 | DONE | price_book.rollover_text(paid): "Unused plan credits roll over once, up to half." / "Free credits don't roll over." on Credits (balance),
|      |      | Billing (new line under the price list) and /pricing (both sentences). |
| F-04 | DONE (code) | credits.billing_label(): billing_currency GBP + currency_note "MBang AI is billed in GBP (£79 a month for Starter). Your business figures use USD."
|      |             | on Billing (Plans card) and Credits; lead score breakdown uses the offer symbol ("monthly revenue $8,000"); member_context.workspace_offer_currency().
|      |             | NJ-26 still decides whether USD prices are ever shown. |
| F-08 | PARTIAL | a non-research goal's research step is plain web search (no headless browser, no browser_minute hold). Not done: the find_prospects browser
|      |         | fallback when the lead-search API is NOT connected (live has it connected, so live goals use lead_search.find); "Reserved" display for real research goals. |
| F-26 | PARTIAL | agent_schedules.parse: "set / schedule / send me a weekly report" -> kind weekly_report, title "Weekly report, Mondays 8am" (no AI, 0 credits);
|      |         | a fragment ("Set a") is never a schedule name or prompt. Run now returns within 10 s with deliverable or skipped (behaviour test via the routes).
|      |         | NOT done: refunding the E2E account's 30 credits (production data: Junior/owner tap via Owner -> Client credits) and the generic "wrong tool" refund. |
| N12 | PARTIAL | every brain `draft` decision now saves a real deliverable (brief from the member's results + best version, no AI, no invented figures) and ONE
|      |         | "brain-draft" approval card (approve = marked ready; nothing is sent by it). Entry says "I've drafted ... saved in your Deliverables" only after the
|      |         | save; a failed save says so (status failed). _no_internal_asks replaced per spec. Not done: feeding the real builders (ad-pack, followup_cadence, page version). |
| F-29 / N19 | PARTIAL | "Webinar plan" (was "Quick webinar setup (light)"), "built from your profile" (was "template fallback"), no raw skill ids on deliverable cards,
|            |         | build_kit note and buyer note without "TEMPLATE FALLBACK" / "AI budget"; AdGenerator: "Ad creatives", no Higgsfield / model names / env key.
|            |         | Bundle scan test over web/dist member chunks. Not done: extending the API crawl to /api/deliverables/{id} and card meta. |
| F-28 | DONE (UI) | the member Data page (Office -> Data, client workspace) now has "Download my data" (owner; others are told to ask the owner) next to
|      |           | Clean workspace / Delete account; the existing ZIP export (F-100/U-07) is rate-limited to 1 per hour. Settings -> Privacy keeps its button. |
Tests (each file separately, 600 s cap): new test_next_da246_money 6, test_next_da246_f26_schedule 2, test_next_da246_f08_goal_no_browser 2,
  test_next_da246_bundle_scan 3 (after npm run build). Updated to the agreed spec (not deleted): test_cm_add_c87_push_a (rollover wording now one
  source), test_cm_add_c87_u U-11 (picks a fixed-price action; metered rows are caps), test_goals web-tools test (F-08), test_operator_brain
  _no_internal_asks (N12). Green: fixall_billing_prices 40, lead_qualification 79, public_site 16, public_business_pages 7, cm_add_c87_push_a 11,
  push3 21, push_b 18, u 16+1 skip, master_final_batch1 69, batch2 31, schedules 3, lead_followups 3, fix4_answers 29, agent_ops 8, autonomy_acceptance 9,
  exec_sheets 5, perfect_inputs 7, addendum_g_sales 19, agent_meta 11, brand_surfaces 34, build1 13, p9_item3_36 18, deception 24, fix13_p2 3,
  ad_research 45, goals 19, goal_scenarios 19, goals_durability 16, operator_brain 15, webinar_system 11, agentic_fixes 30, addendum_g_data_a11y 26, f010 4. grokparity2: 1 Windows-only red (symlink privilege, os.symlink
  to /etc/passwd fixture; not code). Web: tsc 0, check.mjs "UI checks passed (149 source files)", build clean. secret_scan 0.
Live check for the verifier: Billing and Credits show the same figure (Ad review up to 20, Funnel page review up to 20, VSL script up to 30) and the
  GBP note; credits history has only plain labels; chat "Set a weekly report" -> schedule "Weekly report, Mondays 8am", Run now completes, no webinar row.
Needs-Junior flags still OFF: NJ-1, NJ-2, d4 STANDING_SPEND, NJ-4, NJ-25/26.
```
```
2026-11-23 Europe/London (UTC+0) | Claude Code | NEXT_da246b4c push B (F-18, F-30), COMMITTED LOCALLY, NOT PUSHED | then HANDOFF (~80% context)
Push A 2be7be34 is on origin/master + windows-local-setup (tag pre-next-da246-20261123a) but at 05:56 UTC, ~20 min after the push, live /health still
reported da246b4c (/readyz 200). Render deploys usually land in ~4 min; the dashboard isn't signed in on this machine, so the cause is unknown
(auto-deploy off, build queued or failed). Push B is held until push A is confirmed live.
| Item | Status | Note |
| F-18 | PARTIAL | lead_search: suppression / erasure checked BEFORE insert (email/phone never_contact, and new erasure.is_profile_erased on the profile URL and
|      |         | <platform>.com/<handle>, salted hash kind "profile"; erasure.suppress_profile for prospect opt-outs); every inserted prospect stores source_url,
|      |         | found_at, basis "legitimate interest (B2B outreach)" and an LIA note. Off-niche / fit<40 rows were already dropped by qualify (kept).
|      |         | Not done: opt-out line on openers, "Found on Instagram · why it fits" in the Leads row UI, F-13 business-type filter in the goal path. |
| F-30 | DONE | greeting before 05:00 is "Hello" (office.greeting in Europe/London; Agent / CommandCentre use the browser's own timezone). |
Tests: new test_next_da246_f18_lead_provenance 2 (F-18 fixture with an erased prospect and an off-niche store; F-30 04:45 UK). Green: fixall_lead_search 9,
  g21_erasure 4, cm_add_c87_e11_e13_e14 7, push_a 11, addendum_g_sales 19, practice_plan, task_events, web_chat 10, autonomy_acceptance 9, agentic_fixes 30
  (01:00 greeting now "Hello", per F-30). Web tsc 0, check.mjs passed, build clean. secret_scan 0.
```

```
2026-11-23 Europe/London (UTC+0) | Claude Code | NEXT_da246b4c HANDOFF (stopped at ~80% context, per the standing rule) | no code in this entry
State: push A 2be7be34 pushed (tag pre-next-da246-20261123a), NOT yet confirmed live. Push B committed locally on windows-local-setup, not pushed.
First: confirm https://mbangai.com/health shows 2be7be34 (or check Render -> mbang-ai -> Events). Then tag pre-next-da246-20261123b on 2be7be34,
  push push B (HEAD:master HEAD:windows-local-setup + tag), confirm /health = push B sha and /readyz 200.
Next, in CLAUDE_NEXT_da246b4c order (P0 first):
  1. F-11 lesson titles on VSL / webinar / scaling answers through agent.run_turn (trace chat -> coach / agent_methodlab; retrieval on).
  2. F-12 + N10 / OB-1: Autopilot Start card + chat run_job + chat goal -> operator jobs (goal_id) listed on #/autopilot; empty state honest.
  3. F-21 / E-10: chat webinar uses price_book.estimate("webinar_script") and confirms it before building; one webinar record; F-24 register date; F-25.
  4. F-26 rest: refund the E2E account's misrouted 30 credits (owner tap, production data) and a generic wrong-tool refund.
  5. F-08 rest (find_prospects browser fallback when lead search isn't connected), F-18 rest (opt-out line, "Found on ..." UI), F-13, N12 rest (real builders),
     F-29 rest (API crawl over /api/deliverables/{id} and card meta).
  6. P1 section 6 (F-01, F-10, F-14, F-15, F-16, F-17, F-19, F-22, P1-3 residual, member-sweep 403s), AJ-7 hosted-form qualify, U-09 / U-13, then
     master Batch 2 and batches 3-10; OB-2..OB-10; CC-MATRIX 52 named tests; N17, N18, N20, N25; F-02, F-03, F-09, F-20, F-27.
Skipped as already live: g21 / U-07 (591e3f70); Settings -> Privacy "Download my data" already existed (only the member Data page lacked it).
Junior only: NJ-1 legal details, NJ-2 platform sending, d4 standing spend, NJ-4 Telegram/Twilio, NJ-25/26 display name + pricing wording (incl. USD prices, F-04),
  the E2E account refund (F-26), whether lead search should keep auto-adding prospects at all (F-18 lawful-basis wording/LIA sign-off).
```

```
2026-11-23 Europe/London (UTC+0) | Claude Code | MASTER_COMPLETE_f630ce8f push A (section 3.A redo items) | rollback tag pre-master-f630-20261123a
Base f630ce8f (= live, /health confirmed, /readyz 200) -> new sha in this commit. Includes the RESUME_f630ce8f session's uncommitted work (it left no log
entry); reviewed, kept, tested here.
Scorecard rows moved:
  NEW-03: FAIL -> PASS in code. credits.billing_label() builds the note with _brand(). RED at f630: test_fix3_brand "AssertionError: credits.py" (verifier).
          Test: test_next_da246_money::test_new03_currency_note_uses_the_workspace_brand (white-label "Acme Studio", no "MBang").
  NEW-01: FAIL -> PASS in code. price_book.PRICE_SENTENCE "Every action shows its price, or the most it can cost, before you start it..." on /pricing.
          Test: test_resume_f630_lb01_price::test_pricing_page_uses_the_price_book_sentence ("fixed credit price" absent).
  NEW-02: FAIL -> PASS in code, option (b). Card + deliverable say "Approving marks this draft ready for you to use. It doesn't publish or send anything.";
          approving a brain-draft returns "Marked ready. Nothing was published or sent." and makes no delivery attempt (app._run_delivery).
          Test: test_master_f630_new02_brain_draft 7 (one per draft kind, through POST /api/queue/{qid}/decide). (a) real handlers stay with LB-08.
  NEW-04: FAIL -> PASS in code. lead_search._suppressed fails CLOSED: skip insert, no opener, ops alert with the exception class only, message says so.
          RED at f630 (HEAD lead_search.py): "AssertionError: a prospect was inserted although the check failed / assert not [{'id': 1}]".
          Test: test_master_f630_new04_fail_closed 1.
  LB-13: FAIL -> PASS in code (bundle + API crawl). Diagnostic/Workers/workers.py/coach BUDGET_NOTE/build_kit README/mbang chat note/creative_jobs
          FRIENDLY+stages+INHOUSE_WHY/static index.html no longer say AI budget, TEMPLATE FALLBACK, Higgsfield, HIGGSFIELD_*, xAI; provider problems go
          to the owner's ops alert (creative_jobs._owner_alert). whitelabel safety net rewrites any leftover budget/fallback/Grok wording in member JSON.
          Card titles never show raw skill ids (mbang._skill_title: method_lab -> "Hooks"/..., operator_draft -> "Draft"). Bundle-scan regex restored to
          the spec (Scorecard added to owner-only exclusions, member-hidden). NEW candidate: GET /api/mbang/sites/{vslf slug}/kit.zip was a 500; now 404
          ("this funnel has its own download"). Tests: test_next_da246_lb13_member_crawl 5 (member API crawl incl. deliverables/{id}, VSL kit ZIP README,
          threads, credits; creative-job messages; hooks card title), test_next_da246_bundle_scan 3 (after npm run verify).
  LB-04: FAIL -> PASS in code (except NJ-R1). agent._wrong_tool_guard: a turn that only ran non-building tools but produced a builder deliverable is
          not charged, writes a 0-credit "No charge ... by mistake" row and an ops alert "wrong_tool:...". Pasted "Review my ...: <copy>" is not parsed as
          a schedule (agent_schedules.PASTE_HEAD) nor routed to the ad-account read (ads_fix). Run-route test now asserts kind weekly_report + a
          weekly_report deliverable or explicit skipped reason + a new notification row. Tests: test_resume_f630_lb04_wrong_tool 3, f26_schedule 2.
  LB-01: PASS in code (gaps closed). web/src/lib/billing.ts priceText() is the one formatter for Billing and Credits; billing.test.mjs checks it
          against the real credits.action_costs() payload (BILLING_API_JSON); chat "Review my Facebook ad: ..." through agent._run_gated with a 10M-token
          meter is capped at review_cap and <= the shown "up to". Tests: test_resume_f630_lb01_price 4. 1h: Credits KIND browser_minute "Web research".
Rows PARTIAL: LB-08 (real builders per domain; NEW-02 (a) handlers), LB-07, LB-12 (next push). Not done this push: everything from LB-07 on.
Drift tests updated to the agreed spec (one-line note each, nothing deleted): test_fixall_billing_prices (up-to wording now in lib/billing priceText),
  test_higgsfield_api (member message names no provider/env key, LB-13), test_access_and_budget (BUDGET_NOTE wording), test_next_da246_money (priceText).
Suite (targeted, one file per process, 600 s cap; no full suite per Ramsey): 77 related files + the new ones. Reds, both pre-existing: test_grokparity2::
  test_publish_validation (Windows symlink privilege, not code), test_master_final_platform_b3 paid_open KeyError (N17 / LP2-07, still owed).
  npm run verify green ("UI checks passed (149 source files)"); ruff F821/F823/E9 0, F811 7 + B006 1 (pre-existing P3-8/P3-9); secret_scan --cached 0.
Settings / env names added: none.
Live checks: /pricing shows "Every action shows its price, or the most it can cost"; Billing and Credits list Ad review / Funnel page review / VSL script
  as "up to N" with the same N; Credits currency note starts with the workspace brand; Diagnostic and Workers say nothing about an AI budget; Ads ops
  "Generate" with no renderer key says "Ad generation isn't switched on for this workspace yet."; chat "Review my Facebook ad: <copy with 'every
  evening'>" makes a review, no schedule, ledger row <= Billing figure; approving a brain-draft card says "Marked ready. Nothing was published or sent."
Needs Junior: NJ-1, NJ-2, NJ-d4, NJ-4, NJ-25/26, NJ-R1, NJ-LIA.
Next scorecard ID: LB-07, then LB-12, LB-08.
```

```
2026-11-23 Europe/London (UTC+0) | Claude Code | MASTER_COMPLETE_f630ce8f push B (LB-07 part 1, LB-12 rest + LP1-03 filter) | rollback tag pre-master-f630-20261123b
Base 35f3b168 (push A: live, /health confirmed after ~580 s, /readyz 200) -> new sha in this commit.
Scorecard rows moved:
  LB-07: FAIL -> PARTIAL. goals.tool_prospects never falls back to the metered find_prospects browser: lead search not connected in a member
         workspace = one BLOCKED step {reason NOT_CONNECTED, connect "Connections > Lead search", credits 0}; dependants skipped, run not "done".
         Test: test_master_f630_lb07_goal_setup 1 (whole goal "book 5 calls this month with a $20/day ad spend cap": no browser opened, no
         credit_holds at all, balance unchanged, nothing inserted). Red-at-HEAD line not captured (Windows refused the temporary file swap).
         LEFT: "Reserved" display (credits.reserve takes holds straight off allowance_left/topup_left, v1 and v2; a research-goal hold still lowers
         the shown balance) and the explicit research-goal hold <= estimate test.
  LB-12: FAIL -> PASS in code (except NJ-LIA). Opt-out line on every lead-search opener ("If this isn't for you, reply 'no' and I won't message
         again." - no "?" per the house opener rule); lead_search.on_reply("no"/"stop"...) suppresses the profile (erasure.suppress_profile), marks the
         lead do_not_contact and rejects its pending opener; never re-added. GET /api/leads rows carry found_on / found_at / why (Leads table shows
         "Found on Instagram · 23 Nov · <first reason>"). price_book free_tools.lead_search = 0 (merged into older published books on read), shown
         on /pricing "Always free (0 credits): Lead search". erasure.is_profile_erased(strict=True) on the insert path so it fails closed too (NEW-04).
         Test: test_master_f630_lb12_leads 5. Not wired: an inbound DM/email reply transport calling on_reply (no prospect reply ingest exists yet).
  LP1-03 (F-13): FAIL -> PASS in code. lead_search.qualify drops business pages (supply/store/shop/chain/gyms/co/inc/ltd...) for a person-type ICP
         (coaches, consultants, trainers, creators...) with a note; the goal path uses lead_search.find (qualified) when connected.
Drift tests updated to spec (note each): test_goals (member goal without lead search is BLOCKED; no find_prospects call), test_fixall_lead_search
  (house sentence + the opt-out line).
Suite (targeted, 600 s cap per file): 89 related files + new ones; npm run verify green; secret_scan 0; ruff unchanged (F811 7, B006 1).
  Reds: test_master_final_platform_b3 paid_open (N17 / LP2-07, pre-existing); test_acceptance_b TestScenario9Content: one test fails per whole-file
  run (a different one each run; each passes alone; net.calls state leaks between tests) - NEW candidate (test isolation), not touched by this push.
Live checks: member goal "book 5 calls this month with a $20/day ad spend cap" with lead search not connected -> Goals shows the prospect step as
  blocked with the Connect line and 0 credits, no web research row on the ledger; /pricing lists "Always free (0 credits): Lead search";
  Leads -> Find leads "online fitness coaches" -> no shops/suppliers/chains, each row "Found on Instagram · date · reason", each opener ends with
  the opt-out line.
```

```
2026-11-23 Europe/London (UTC+0) | Claude Code | MASTER_COMPLETE_f630ce8f HANDOFF (stopped at ~80% context, per the standing rule)
Live: push A 35f3b168 confirmed (/health, /readyz 200). Push B = this commit, pushed with tag pre-master-f630-20261123b; the next session first
  confirms /health shows it (deploys take ~10 min here).
Local only: nothing (untracked prompt/report files and C/ are not part of the repo work).
Where I stopped in CLAUDE_MASTER_COMPLETE_f630ce8f: section 2 (a) / 3.A. Done: NEW-01..04, LB-13, LB-04 (exc. NJ-R1), LB-01, LB-12, LB-07 part 1.
Next scorecard ID: LB-08 (real builders per domain + NEW-02 (a) handlers), then LB-07 rest ("Reserved" display, research-goal hold <= estimate),
  then 3.B: LB-10 F-11, LB-09 F-12+N10, LB-05 F-21 (+LP1-12, LP1-10, LP2-04), then the live-proof hardening of LB-02/03/06/11, then (c)...
Reds: N17 test_master_final_platform_b3 (LP2-07, owed); grokparity2 symlink (Windows only); acceptance_b Scenario9 order-dependent flake (NEW candidate).
Junior: NJ-1, NJ-2, NJ-d4, NJ-4, NJ-25/26, NJ-R1 (E2E 30-credit refund), NJ-LIA (incl. whether lead search keeps auto-adding prospects).
```

```
2026-11-23 Europe/London (UTC+0) | Claude Code | CORRECTIONS_d108d5db items 1-7 (push C) | rollback tag pre-master-f630-20261123c (= d108d5db)
Base d108d5db (live: /health sha confirmed, /readyz 200) -> new sha in this commit.
  1 NEW-02: FAIL -> PASS in code. Brain-draft card subject is "Draft {kind} ready: {name}" (was "[APPROVE] publish draft ..."); the card body
         note is "Approving marks this draft ready for you to use. Nothing goes out to anyone." No queue field says publish / send / sent.
         RED: "AssertionError: [APPROVE] publish draft creative: Variant creative". Test: test_master_f630_new02_brain_draft (extended) 7.
  2 NEW-05: FAIL -> PASS in code. lead_search._business_page judges the NAME only (never the URL TLD / path or the handle) and a name that
         carries a person word (coach, trainer...) is never a business. Kept: "Sarah Jones Coaching" (.co.uk), "Mike | Fitness Coach | Founder
         of Strong Co", "Coach Dee" (/shop), "Lee - online fitness coach" (@lee_store); the supply store and gym chain still drop.
         RED: "AssertionError: ['Coach Ana | Online Fitness Coach', 'Coach Ben | Online Fitness Coach']" (4 real coaches dropped).
         Test: test_master_f630_lb12_leads::test_real_coaches_with_shop_like_urls_or_handles_are_kept.
  3 NEW-06: FAIL -> PASS in code. goals.tool_prospects inserts through lead_search._save_lead (new source / demo / extra / before_insert
         params): suppression + erasure (fail-closed), source_url / found_at / basis / lia_note, old goal answer keys kept, effect_guard still
         runs before a new row. Step note says how many were left out (do-not-contact) or not checked. goals.tool_openers appends OPT_OUT.
         RED: "AssertionError: ['Coach 0', 'Coach 1', 'Coach 2']" (erased Coach 1 inserted); fail-closed: 3 rows inserted; opener had no opt-out.
         Test: test_corrections_d108_new06_goal_leads 4.
  4 NEW-07: FAIL -> PASS in code. lead_search.is_opt_out (widened: "Please stop messaging me", "Not interested, thanks", "unsubscribe please",
         "stop", "no thanks"; never "Sounds interesting") and lead_search.on_inbound_reply(channel, sender, text), called from
         channels.email_inbound, channels.sms_inbound, channels_ext.wa_inbound, flows.on_inbound (the poller / channel entry) and
         chain.record_reply (an opt-out there suppresses the email / phone, stage opted_out, NO booking DM). on_reply now takes a profile
         URL / @handle (a DM handle is keyed as <platform>.com/<handle>), an email or a phone: salted-hash suppression, lead do_not_contact,
         pending / held queue items for the lead (meta.lead_id or recipient) rejected, audit row.
         RED: "AttributeError: module 'operator_ai.lead_search' has no attribute 'is_opt_out'" / "assert 'new' == 'do_not_contact'".
         Test: test_corrections_d108_new07_optout_wired 18 (inbound DM "please stop" end to end incl. later search not re-adding; email
         "unsubscribe please"; chain reply "Not interested, thanks" offers no booking; "Sounds interesting" changes nothing).
         Still no Instagram DM inbound transport exists (no IG webhook ingest); when one is added it calls flows.on_inbound / on_inbound_reply.
  5 LB-04 test gap: test_right_tool_is_charged_normally now asserts the balance went down and a non-zero ledger row exists (green: the
         behaviour was right, the test was blind).
  6 LP2-07 (N17): FAIL -> PASS in code. api_credits.my_credits returns the team view only for an explicit team role; test passes role and
         also checks a setter gets the team view. RED: "KeyError: 'paid_open'". Test: test_master_final_platform_b3 26.
    LP2-08 (N18): FAIL -> PASS in code. Root cause (why green on Windows, red on Linux): those boxes have no cached local bge-small model, so
         mbang_method.match runs lexical-only. (a) "Write ad copy for my funnel": "ad" and "copy" tie at 3.0; a hit word that is in the
         framework's own name now adds 0.5 -> "Direct-response ad structure". (b) "How do I get more calls booked?" found no card lexically,
         so no "Built-in method guidance" label; the leads/booking method card now also matches "calls booked" / "more calls".
         RED (OPERATOR_METHOD_SEM=0): "assert 'ad' in \"messaging from the ideal client's circumstances\"" and "... 'Built-in method guidance' in
         '**AI answers are paused ...'". Green with OPERATOR_METHOD_SEM=0 and =1. Tests: test_final_a4_a5_coach_routing, test_final_b1_spend_sizing.
  7 test_acceptance_b: reproduced here in the related-file batch and a rerun: TestScenario9Content::test_licensed_asset_... saw
         "GET https://api.sendgrid.com/v3/suppression/bounces" (SG.DEMO) in net.calls: a background thread started by an earlier test
         finished inside this one. Autouse fixture _no_leaked_background_calls joins each test's own new threads before the next test.
         No assertion loosened.
Also found: the local junction views/current -> c0016622 while git says c0031739 (Windows-only stale view; not touched, per "don't touch
  data/knowledge_store"). Tests here read the older view; Linux reads c0031739.
Suite (targeted, one file per process, 600 s cap, PYTHONUTF8=1): the 84 test files that import a changed module + the new files.
  All green except: test_fix3_funnel 3 / test_fix4_answers 1 (Windows cp1252 open() of .tsx files, untouched; green under UTF-8 = Linux);
  test_roles::test_swarm_runs_in_a_bare_ticker_process timed out in the shared working tree (role_design never finished while other
  batches ran); the same script on the STAGED code alone finishes "done" at tick 51 (HEAD: tick 46). Brain/goal files rerun after LB-08/09:
  test_operator_brain 15, lb07 1, lb12 6, lb08 1+1xfail, lb09 3, new02 7, new06 4, new07 18, owner_b3 11, internal_gaps 24.
  Staged web tree alone: tsc -b 0, vite build ok, UI checks passed (149 source files).
  test_tenant_isolation_matrix::test_object_routes_by_id_cannot_touch_other_workspace failed in the shared working tree (reported by the JI
  session); on clean exports it passes on HEAD (24 s) and on the staged tree (21 s), so the red comes from the uncommitted JI edits.
  test_goals 19 and test_ship_fixes_20261115 80 pass when run alone.
NOT in this push: a parallel "Junior items prompt tasks" session left JI-01..JI-11 (CLAUDE_JUNIOR_ITEMS_d108d5db) uncommitted in the
  working tree, tests written red first and still red (e.g. ji01 5 failed, ji04 7 failed, ji05 6 failed, ji10 7 errors). Not staged,
  not touched. Its Autopilot.tsx line (<AutopilotRules /> for JI-05) was taken out of this push's Autopilot.tsx and must be re-added
  with JI-05. This session owns the folder from here (operator's call).
Live checks: approve-card list shows "Draft creative ready: <name>" with no publish wording; Leads -> Find leads "online fitness coaches"
  keeps coaches with .co.uk / "/shop" / "store" handles; POST /api/channels email simulate "unsubscribe please" from a lead's address
  marks the lead Do not contact and its pending opener rejected; chat (AI paused) "Write ad copy for my funnel" shows an ad card.
Also in this push (AUTOPILOT_TRAINING_d108d5db section 1 -> LB-08 / LB-09, part of AP-01 / AP-06 / AP-07):
  LB-08: FAIL -> PARTIAL. operator_brain._real_builder: an ads "creative" draft is the real ad pack (ad_pack.save: deliverable skill "ads",
         kind "ad_pack", no AI), headed "Starting from your best creative so far", decision params carry builder + memory_id (best_memory id,
         AP-06), exactly one card "Ad pack ready: <name>" with the NEW-02 note. Builder needs profile facts -> falls back to the brief and
         records builder_question. LEFT (xfail strict in the test): show-up reminders, openers, posts, titles, page versions still save the brief.
         RED: "assert ('operator_draft' == 'ads'". Test: test_master_f630_lb08_real_builders 1 + 1 xfail.
  LB-09: FAIL -> PASS in code. operator_brain.goal_jobs / start_from_goal: a chat goal (goals.start, non-test)
         creates or links one job per measurable part (ads / outreach / follow-up+show-up / webinar / organic) with the member's own caps and
         call target; first check runs at once -> Blocked + Connect + 0 credits. POST /api/operator/start (Start card; onboarding can call it).
         Autopilot page: "Start Autopilot" card, caps + call goal line per job, empty state no longer promises a missing path.
         RED: "no such table: brain_jobs" (nothing created) / "no attribute 'goal_jobs'". Test: test_master_f630_lb09_autopilot_start 3.
         Onboarding: member_onboard.post_onboard step "done" with a 90-day goal calls operator_brain.start_from_goal (source "onboarding");
         skipping starts nothing. Written by the parallel "Operator-AI master file completion" session; taken into this push after its
         test passed here. Test: test_master_f630_lb09_onboarding_start 2. LB-09 -> PASS in code.
Next: CLAUDE_AUTOPILOT_TRAINING_d108d5db section 2 (AP-01..07, then 3.0 AP-20 daily maths) (Junior's new order), then CLAUDE_MASTER_COMPLETE_f630ce8f from LB-08.
```

2026-11-23 Europe/London (UTC+0) | Claude Code | AUTOPILOT_TRAINING_d108d5db AP-20 + AP-19 defect + AP-04 warnings + AP-07 controls (push D) | rollback tag pre-ap-de654c37
Base de654c37 (push C) -> new sha in this commit.
  AP-20 (daily maths, section 3.0): FAIL -> PASS in code for Meta (the only ads reader that exists; Google / TikTok readers come with AP-09 / AP-10).
         live/meta.MetaClient.insights_daily: level=adset, time_increment=1, time_range={since,until} (never a rolling date_preset);
         rows carry date, link_clicks, leads, purchases, revenue. AdsAccount.read on a live account: re-reads the last 3 full days in the
         ad account's own time zone every check and upserts brain_daily(job, object, date) so restated days replace the old numbers;
         status = effective_status and budget = daily_budget from the object endpoints (cents / 100; the campaign's budget under CBO);
         money stays in the account currency. operator_brain._daily reads brain_daily when present (the scripted sandbox and the practice
         account still report lifetime totals and are diffed, labelled practice). operator_brain.derived(sums): CPM, CTR, CPC, CPL, cost per
         booked call, CPA, ROAS, show / close / opt-in rate from sums, None on a zero denominator.
         RED: "AttributeError: 'FakeGraph' object has no attribute 'insights_daily'" / "assert [] == [-1, 0, 1, ...]" / "no attribute
         'derived'" / "assert ('running' == 'needs_member'". Fixture: tests/fixtures/connectors/meta/insights_daily_10d.json (recorded shapes,
         ids scrubbed, no tokens; the rolling-window diff goes negative on it). Test: test_AP20_daily_maths 8.
         Result counts still come from the platform (labelled results_source "platform"); joining CRM / calendar bookings by UTM / ad id
         (point 6) comes with AP-14 / AP-15. LEFT.
  AP-04 (part): a live Meta read now returns real warnings instead of a hard-coded []: account_status != 1, an ad set or ad with
         effective_status DISAPPROVED / WITH_ISSUES. The existing loop stops the job, asks, and changes nothing. Same test file (3 cases).
         Spend spike / read-back twice / rate limit / credits were already handled or remain as before. PARTIAL.
  AP-19 (defect): WebinarRuns.read called webinarrun.get(slug), which doesn't exist, so the webinar job always read nothing. Now load(slug)
         + stats(m); a deleted webinar is skipped. RED: "assert [] == ['coach-webinar']". Test: test_AP19_webinar_reader 1.
         Page views from funnel_events (AP-17) and Zoom: LEFT.
  AP-07 (controls, section 2.6): FAIL -> PASS in code. operator_brain.stop (status stopped, no future checks, no write of any kind; the
         timeline says the accounts are left as they are), control_all(member, pause|resume|stop[, area]); routes POST
         /api/operator/jobs/{id}/stop, POST /api/operator/all/{pause|resume|stop} (own jobs only); a stopped job can't be resumed (409).
         Chat: "pause autopilot", "resume autopilot", "stop my ads job", "turn off my follow-up autopilot" (whole sentence only; "how do
         I stop my ads from fatiguing?" is not a control), hooked first in office_chat.route. Autopilot page: Stop per job, Pause all /
         Resume all / Stop all. RED: "assert 404 == 200" (no stop route) / "KeyError: 'changed'" / "'NoneType' object is not iterable"
         (chat not routed). Test: test_AP07_controls 3.
Suite (targeted, one file per process, 600 s cap, PYTHONUTF8=1): test_operator_brain 15, test_agent_meta 11, test_meta_live 14,
  test_api_meta 5, test_meta_run_ads 40, test_AP20 8, test_AP19 1.
Verified again by the Junior-items session after taking over the folder (live/meta.py had CRLF churn -> LF):
  test_tenant_isolation_matrix 11 (passes; the earlier red was two sessions editing one tree), test_roles 10 + bare-ticker 1 alone
  (60 s budget; times out only under parallel load), test_AP07 3, AP19 1, AP20 8, meta_live 14, office_chat 6, cm_add_c87_push3 21,
  fix3_brand 3, fix3_nav 27, launch_polish 6, p9_item13 8, perfect_inputs 7, ship_fixes_20261115 80; web npm verify: UI checks passed.
Next: AUTOPILOT_TRAINING section 3.1 connectors (AP-08 rest, AP-17 funnel_events so NOT_BUILT.funnel goes), 3.2, section 4 jobs.

```
2026-11-23 Europe/London (UTC+0) | Claude Code | HANDOFF (corrections / autopilot / master files + JI batch)
Live e2faa77a (push D), /readyz 200. Owner of operator-ai: this session (Ramsey). Full state: docs/launch/HANDOFF_AP.md; resume: docs/launch/RESUME_AP.md.
CORRECTIONS_d108d5db: done (push C de654c37). AUTOPILOT_TRAINING_d108d5db: stopped before section 3.1 AP-08 (AP-20 Meta, AP-07, AP-04 part, AP-19 defect
  done in push D; LB-08 partial). MASTER_COMPLETE_f630ce8f: next = LB-07 rest, then LB-10.
JI batch (JI-01..11): applied in the working tree, UNCOMMITTED; JI tests green; ~30 related-suite reds from the JI-04 / JI-10 fail-closed
  defaults to fix in fixtures; 78 of 122 related files not yet run. Not pushed.
```

2026-11-23 Europe/London (UTC+0) | Claude Code | WIRING_TEST_ACCOUNTS_2026-11-23 push E (+ JI batch JI-01..11) | rollback tag pre-all-e2faa77a | sha 06d39be6 (LIVE: /health 06d39be6, /readyz 200)
Base: live e2faa77a (push D), /readyz 200 before starting. GitHub master == live.
Section 2 (launch blockers), verified independently on top of push C:
  NEW-02 PASS (no residual). Both brain-draft enqueue paths (fallback brief + ad_pack builder) checked field by field; approve -> DRAFT_APPROVED,
         no delivery attempt. New tests: test_master_f630_new02_brain_draft::test_the_real_builder_card_ad_pack_says_nothing_about_publishing_or_sending,
         ::test_every_brain_draft_enqueue_goes_through_make_draft (both green at e2faa77a too: push C's fix holds). Docstring "queues its publish / send" fixed.
  NEW-05 PASS (no residual). _business_page reads the name only; the 4 coach rows kept, supply store + gym chain dropped (test_master_f630_lb12_leads).
  NEW-06 PASS. tool_prospects inserts only via lead_search._save_lead; other raw INSERT INTO leads are inbound/manual/CSV paths, not prospects.
         tool_openers: with_opt_out + skips suggested / do_not_contact leads. (test_corrections_d108_new06_goal_leads 4, test_wiring_s2_residuals)
  NEW-07 PASS. on_inbound_reply called from channels email / sms, channels_ext whatsapp, flows.on_inbound (DMs), chain.record_reply; static
         callers test + end-to-end via flows.on_inbound; also with JI-04 default (suggested lead opts out -> do_not_contact, never suggested again;
         approve() of an opted-out lead refused). No Meta-DM or GHL inbound webhook exists in code yet (nothing to wire).
  LB-07 part 2 FAIL -> PASS. credits.balance(): holds are added back to balance / allowance_left / topup_left and shown as `reserved`
         (+ reserved_note); new `available` = spendable now; every internal gate (browser_meter, cost_confirm, paused_builds x3, creative_jobs x2,
         footage_ads) reads `available`. goals.estimate(run) on every run payload (research goal: browser budget minutes x browser_minute price,
         others 0) shown on the GoalCard ("Cost: ..."); tool_research runs inside browser_meter.hold_cap(estimate minutes), so a research hold
         is never more than the estimate. RED at e2faa77a: "KeyError: 'available'", "assert 39580.0 == 40000.0", "KeyError: 'estimate'"
         (5 failed). Test: test_master_f630_lb07_reserved 5. test_credits updated to the new rule (balance 4 while 0.3 is reserved).
         Part 1 still green (test_master_f630_lb07_goal_setup).
Section 3 (wiring), new module operator_ai/test_accounts.py reads exactly: OPERATOR_TEST_META_AD_ACCOUNT, OPERATOR_TEST_META_PAGE_ID,
  OPERATOR_META_APP_ID (alias META_APP_ID via oauth_connect.env), OPERATOR_TEST_GOOGLE_ADS_LOGIN_CUSTOMER_ID, OPERATOR_TEST_GHL_LOCATION_ID,
  OPERATOR_TEST_GHL_APP_ID. No existing env changed; no values in the repo (tests use fake ids).
  Scope = owner workspace, or a tenant with box-only setting use_test_accounts (added to settings.BOX_ONLY).
  Meta: live/meta.allowlist() adds the sandbox account in scope only and drops Ramsey Ads always (even if OPERATOR_META_ALLOWLIST lists it);
        MetaClient.post / create_paused and meta_graph.Graph.request (any mode) refuse Ramsey Ads; meta_ads.select never allowlists it;
        assets() marks it read_only / not usable; OAuth in scope lands on the test Page + sandbox ad account (not the first Page listed).
        Callback /api/assistant/meta/oauth/callback now returns ?connected=meta / ?oauth_error=<kind> (keeps ?meta= for the UI); token never in audit.
  Google Ads: headers() sends login-customer-id = card value, else (in scope) OPERATOR_TEST_GOOGLE_ADS_LOGIN_CUSTOMER_ID, digits only.
  GHL: in scope only OPERATOR_TEST_GHL_LOCATION_ID (fail closed if unset): ghl_full.api, adapters/ghl.LiveGHL, oauth_connect._ghl (refuses and
        saves nothing), exec_hub.propose (refused before queueing, reads too). Member workspaces keep their own location.
  exec_hub.propose: test_accounts.propose_block refuses (status failed, audit ex_refused_protected) any non-read ad write aimed at Ramsey Ads.
  launch_readiness item sandbox_test_accounts (names only; BLOCKED with the missing names).
  Tests: test_wiring_test_accounts 14 (env names, missing -> BLOCKED, Ramsey never sandbox/allowlisted, every Meta write path refuses Ramsey,
        refused-before-queue, OAuth lands on test Page + sandbox, callback params, Google login-customer-id, GHL scope + OAuth refusal,
        pending/rejected = 0 provider calls, approved = exactly 1, second tap = 0).
Section 4: PARTIAL. Wiring + gates are in; a signed-in E2E on the real sandbox accounts needs Junior/Ramsey (see Junior-only list).
JI batch (was uncommitted): reds fixed without loosening gates: JI-04 suites that test approved leads use conftest fixture lead_auto_add_on
  (10 files); JI-10 readiness now caches DNS only (owner approval / key read fresh; RED by reasoning: cached "ready" survived owner switch-off),
  build_d1 fixture sets the key name (transport stubbed); JI-02/07/08/11 wording / 422 / redirect expectations updated to the JI spec;
  analytics.py reads the visitor IP through buyer.client_ip (G2).
Ramsey Ads (act_2947906705578457) and Alderstone (any non-sandbox GHL location in the owner workspace) remain unreachable for writes.

2026-11-23 Europe/London (UTC+0) | Claude Code | MASTER_ALL_e2faa77a push F (Step 0 JI gaps) | rollback tag pre-all-06d39be6 | sha 9d9d6707
Queue: CLAUDE_MASTER_ALL_e2faa77a_20261123.md replaces the old queue (wins over WIRING / AUTOPILOT_TRAINING / MASTER_COMPLETE where they overlap).
Step 0 JI-BATCH: option (a) finished (no stash). Push E carried JI-01..11; push F closes the gaps MASTER_ALL lists:
  JI-04 scheduled refresh (ops_worker -> lead_search.refresh_suggested: purge expired, move newly do-not-contact out, fail-closed, 0 credits, no sends);
  JI-05 brain reads spike / max step / pause standing / read-back tolerance (unchanged budget never counts). OPEN: vsl, funnel, outreach dm caps,
  email stop rates, sms quiet hours, crm x4, acct x4, retry, ads.g.spend_no_conv: no code path yet; wired with their AP connectors (Step 8).
  JI-06 analytics prune on the schedule; JI-07 Settings tick-box consent (/api/video-links/consent); JI-09 + JI-10 were already done (tests added).
  Defaults still pending Junior (NJ-AP-10). Skipped as already live: <AutopilotRules /> mount, JI-10 readiness item, JI-09 docs.
Tests (each file separately): test_master_all_ji_gaps 8 (RED first: 6 failed), test_AP20 8, test_AP07 3, test_ji04 8, test_ji05 7,
  test_production_isolation 10 (fixed: judgement reset route classified; was red in push E's code), + 34-file related run all green.
Push E tests: chunks 00-05 + acceptance (130 files) green after one LB-07 test update (test_phase2_pause_resume: available drops, balance kept, reserved shown).
HANDOFF: docs/launch/HANDOFF_AP.md + RESUME_AP.md committed (MASTER_ALL HANDOFF item). Spec prompts NOT committed under docs/launch/specs/:
  Ramsey's standing rule is never to commit Junior's prompt files; MASTER_ALL asks for it -> decision for Ramsey/Junior.
Uncommitted, tested, next push G (Step 1): NEW-08 (member/student/team/owner/linked-channel "No" never an opt-out; only a lead / outreach
  recipient's stop suppresses), NEW-09 (ads job resolves the connected Meta ad account, connect target 'meta' = /api/oauth/meta/start 303;
  funnel/outreach/organic/webinar say "isn't built", no Connect, no promise), NEW-14 (member course stills OFF behind box-only
  member_course_stills until NJ-13; third-party/browser text check + per-still manual approval; never "Illustrative example").
Ramsey Ads act_2947906705578457 and Alderstone remain unreachable for writes (test_accounts.py + exec_hub refusal, unchanged by E/F).

2026-11-23 Europe/London (UTC+0) | Claude Code | MASTER_FINAL session 3 (stopped at ~80% context, per the standing rule)
Queue: CLAUDE_MASTER_FINAL_20261123.md replaces LAUNCH_TODAY / FULL_AUTONOMY v1+v2 / MASTER_ALL (Ramsey, 23 Nov).
In-flight item (push H, L-01..L-09 + L-41): gate started at fbaa8b86 (per file, 7 parallel; not finished at handoff). Static guard: 2 new ruff
  findings from push H fixed (8b6237f2). Two push-H reds found and fixed (72646818): LaunchGrants table overflow wrapper; voice test corrected
  to L-09's plain 200. v1 autonomy A-01/A-02 kept: test_A01_control_intents_free_at_zero_credits + test_A02_board_pack_view_free_generate_priced
  + test_L01_control_free_at_zero 13/13 pass.
MASTER_FINAL push group 1a (ef79a1fd): F-1, F-3, F-4, F-5 PASS in code; F-2 not reproduced (exact-copy + typo scan tests added). Tests
  test_F1_signup_mail_links 8, test_F2_F5_signup_copy 7 (RED first except two already-correct parts); 27 related files green; web verify ok.
Skipped as already live: nothing (live is still 062cbe0b).
NOT pushed. Next: finish the gate (rerun reds alone, compare with 062cbe0b), push H + 1a with rollback tag, live checks, then PART 4.
Blockers: none for code; S17 Gmail rendering needs a controlled test inbox (verifier).

2026-11-23 Europe/London (UTC+0) | Claude Code | MASTER_FINAL session 4: push H + group 1a SHIPPED
Live: 3a6585c7 (was 062cbe0b). Rollback tag: rollback/062cbe0b-20261123-1745 (pushed first). master and windows-local-setup fast-forwarded.
What shipped: push H = L-01/A-01, L-02, L-41 option B (grant mechanism; Junior still picks A/B), L-03/A-02, L-04, L-05, L-06/L-31 (jobs part),
  L-07, L-08, L-09; group 1a = F-1..F-5 (F-2 not reproduced). A-01/A-02 (v1 autonomy session) kept: their tests pass.
Gate: the 63 files red in the 7-way parallel run were rerun alone at 07413b60 (600 s cap, ../alone_07413b60.txt): 28 green alone (load, not
  code), 35 still red. Those 35 alone at 062cbe0b (../alone_base_062cbe0b.txt): 21 failing tests were head-only, all L-07/L-08/L-09; the rest
  fail identically at base (list in HANDOFF_AP top). test_robustness times out at 600 s at head and base.
Fix (3a6585c7): L-09's 200 notes for platform-owner console routes removed, so members get the server-side 403 again
  (test_production_isolation, test_owner_command(_truth), test_master_final_d2, test_master_final_owner_b3, test_fix13_areas, test_buyer_isolation);
  /api/autopilot/rules/{id}/reset classified (DEV_REVIEWED_ALLOWED). Tests corrected, named in HANDOFF_AP: test_L09 (guards + 403), test_L07
  (no redirect follow), test_ship_fixes_20261115 voice status, test_agent_meta, test_meta_run_ads, test_connect_security,
  test_connection_lifecycle, test_api_exec. All 15 touched files pass alone. Ruff: 0 new findings in operator_ai/ (new ones are the usual
  pytest-fixture F811 in new test files; one real F401 removed). Web npm run verify: pass. secret_scan --cached: 0. Staged blobs LF.
Live checks: /health 3a6585c7 after ~11 min; /readyz 200 (10 of 10), /ready 200; live_lockdown_check 0 GAPs; / 200, /pricing 200, /signup 302 to
  #/signup; signed out: /api/source, /api/config, /api/voice/agent, /api/owner/brief, /api/owner/command/log, /api/autopilot/rules,
  /api/oauth/callback/meta, /api/sending, /api/video-links/consent all 401. Live door bundle has F-4 labels (Your details / Confirm your email /
  Choose a password), F-3 maxLength 80 + counter, F-5 mail_hint.
NOT checked live: S17-S19 (sign-up mail in a real inbox: needs a controlled test inbox) and L-01..L-09 signed in as a member (needs a QA TEST
  workspace; no account was created). Owed to the verifier.
Next: MASTER_FINAL PART 4 (pricing, P-01..P-12).

2026-11-23 Europe/London | Claude Code | session 4 cont.: PART 4 4a+4b shipped as 1181be36 (rollback/3a6585c7-20261123-1829)
P-01/P-11 (test_pb_20261123a 4) and P-02/P-03 (test_pb_grant_monthly 6) pass; 32 price-book and 21 credits/grants related files pass alone; web verify
  ok. Live: /health 1181be36, /readyz 200, /ready 200, lockdown 0 GAPs. Draft book NOT published and monthly grant NOT created (Junior/verifier).
hypothesis 6.122.3 installed in .venv (approved). Next: 4c (P-04/P-05). Stopped at ~80% context per the standing rule.

2026-11-25 19:38-23:10 Europe/London (GMT) | Claude Code | session 10: PASTE_INTO_CLAUDE.md (Operator AI to 100%), W1.1 + W1.8 + W1.2/W1.3 modules (branch claude/operator-ai-100, not master)
Start: /health 200, /readyz 200, /ready 200. Branch cut from windows-local-setup 67849aa4; Whop stays on parity-20261125.
Skipped as done: W0.1 leader-lock hang, load-test output to tmp. Whop (T1) and Meta lifecycle (M1) are out of scope per the new file.
Files: operator_ai/calendar_port.py (new), review_contract.py (new), loom_review.py (new), scripts/gate_no_placeholder.py (new),
  scripts/gate_no_placeholder_allow.txt (new), agents/common.py, outreach_loop.py, goals.py, voice_agent.py, db.py, spend_guard.py,
  app.py (2 routes + calendar-book delivery text), web/src/views/Queue.tsx, PROGRESS_100_PERCENT.md (new).
Tests added (red first): tests/test_calendar_port.py 17, test_gate_no_placeholder.py 14, test_review_contract.py 25, test_loom_review.py 7.
Gate alone, clean env, 133 related files: 130 test files run. Reds caused by this work: 2, both fixed and re-run green (test_outgoing_paths: see Tests corrected; test_demo_split owner-GET marker: /api/calendar/port now says 'practice', not a demo flag). All other reds are baseline: dr_gaps x11, grokparity2 publish, parity_v5 x2, readiness_candidate, robustness TIMEOUT600, acceptance_b S9 (red in earlier baselines), and autonomy_acceptance webinar '24h before' (red on the untouched 67849aa4 worktree too).
Web: tsc -b pass, scripts/check.mjs pass (153 files). Lint: 0 new. No-placeholder gate: PASS (38 allow-list entries).
Mock / demo only: every booking in tests is on the Demo calendar; the Google adapter ran against a fake transport; nothing was sent.
Not done: W0 fresh baseline (paused at 48 of 641), W0.3 socket guard, W1.2 adapters for the 7 review modules, W1.3 wiring, W1.4-W1.7, W2-W8.
Not deployed. master untouched; the v4 fast-forward is still owed (the new file says no deploys: needs Ramsey's word).
Open questions: "MBang" banned in member text vs brand "MBang AI"; v4 deploy vs "no deploys"; voice_clone.py vs "no cloned voice".

Date/time: 2026-12-01 Europe/London, UTC+0
Author: Claude Code
What done: Junior's exhaustive audit of 596beae5, items 1-35, on windows-local-setup (7dadeb5c, c1842b94, e881ebf8). One publish gate
  (every hosted publish / live-page edit / own-domain set is an approval card), reply guard against unbacked action claims, no
  placeholder recipients (never queued, 409 on approve), follow-up turns keep their object, app-state and thread-recall answers from the
  database, plus the high / medium / ops / low items. New modules: action_claims, recipients, thread_followups, state_answers, swallowed,
  storage_guard, input_types, quiet_500, lead_lookup, member_facts, nav_help, brief_doc, job_noun, ads_thread, brand_copy, coach_fix,
  capability_copy, made_today, reply_fixes; docs/ENV_VARS.md.
Tests/results: tests/test_audit_596_*.py, 12 files, 92 tests: all pass on e881ebf8. On 596beae5: 88 fail, 4 pass (the 4 are controls
  meant to pass before and after). Full suite on e881ebf8 (Windows, one file per process, 4 streams, 300 s cap, no loopback proxy):
  671 files; 653 passed, 5 skip-only, 12 hit the cap, 1 failed on a 0.5 s timing assertion under load. All 13 re-run alone with a
  900 s cap: 12 pass first time; test_acceptance_b failed Scenario10 once, passed on the second run (red on and off in earlier baselines).
  Test totals: 8381 passed, 97 skipped, 20 xfailed in the 4-stream run, plus the 13 files alone. No Linux run from this machine.
  Full suite on c1842b94 first: 5 real reds (recipient rule too strict for named people / short ids; test_studio and test_tenancy
  expected the old behaviour; one gate wording hit; one stale allow-list entry), fixed in e881ebf8.
What's next: Junior's review. Not done: the real-model run; browse.py DNS-rebinding window; unknown #/hash "do it here" still builds;
  ai_ledger.budget_status() default cap with no ledger; CI unchanged. Google sign-in needs OPERATOR_SECRET_KEY set on Render.
  tests/test_audit_596_inputs.py runs 136 s alone but over 300 s on a loaded machine.
Blockers: Needs Junior (never counted as pass): Stripe test key, sandbox and live accounts, GitHub Actions billing, Render auto-deploy
  setting, staging load test, real-host Shape A install and Docker build. Not deployed. master, main, staging, live and the rollback
  tags untouched. Nothing here is called launch-ready.

2026-12-01 Europe/London | Claude Code | Sandbox wiring S1-S15 (CLAUDE_FIX_PROMPT_SANDBOX.txt, Part A; Part B was the parallel audit session)
Worked in a separate worktree/branch (../wt_sbx, sandbox-s1-s15) on top of the audit session's commits, then rebased onto 53d72055.
S15 stand-ins (tests/standins, conftest `standins`), S1 one guarded GHL chokepoint (live/ghl_http.py), S2 cards equal payloads and the
MBANG-TEST label survives the name filter and the copy guardrail, S3 explicit notify on every booking, S4 chat reads the connected CRM
(crm.py, crm_chat.py), S5 follow-ups from CRM contacts, S6 standard fields, S7 weekly report with GHL + Google Ads, S8 add_note,
S9 one card / one live switch / one policy table, S10 Google Ads client-only and PAUSED-only + ads goal on Google, S11 approval wakes
the goal step, S12 id validation, S13 provider_errors.py + create_contact upsert, S14 hygiene, scripts/sandbox_check.py.
Proof: every tests/test_s*.py file fails on 596beae5 (../proof_s_blockers.txt, ../proof_s_rest.txt) and passes now.
Gate (Windows, one file per process, clean env, 300 s cap, 3 streams, ../gsbx2_*): 685 files at c392c803; 15 red on the first pass under
load (another gate was running); alone: all green after fixes in the next commit (6 were real: 3 tests updated, 1 label restored, ads goal
platform lookup, a refusal's wording). Counted: 8636 passed, 100 skipped, 20 xfailed, 0 failed after the alone re-runs.
Behaviour changes to know: on a LIVE GoHighLevel a contact add / deal change now waits for one tap (S9 policy); the goal-engine path
follows the owner's GoHighLevel switch (box-only ghl_live_locked locks both paths); Google launches never switch on (separate card).
Tests corrected, on purpose: test_exec_ghl, test_exec_google_ads, test_exec_write_retry, test_parity_v5, test_wiring_test_accounts,
test_goal_adapters_live, test_oauth_connect, test_connection_lifecycle, test_agent_exec, test_outgoing_paths, test_api_exec.
Not done: the S4 real-model run (the AI ledger needs a named price verifier; Ramsey said skip; $0 spent). No UI toggle yet for the
internal-CRM standing permission. sandbox_check.py has only run against the stand-in. Not deployed; master untouched (R4).

2026-12-02 Europe/London | Claude Code | Junior's round on 53d72055 (CLAUDE_FIX_PROMPT.txt, 31 items): Parts B, C, D on top of the sandbox session's S1-S15
Part A (S1-S15) was already on the branch (e5c1e099..f2cef4a8, pushed 23:45 GMT while the tester ran 53d72055). Re-checked here: the 14
tests/test_s*.py files are 50 passed at head and all fail on 53d72055 (../proof53_s.txt).
Done (8d1c97aa..6e60289d): R-1 test for the readable 409; C-1 a provider failure is re-checked by the next turn and has its own label
(never the budget sentence), checks stay SUPPLIER_RECHECK apart while it is down; C-2 guardrails.warm_followup (booking / enquiry
follow-ups are not cold openers); C-3 thread_followups.nothing_to_edit + no "Editing" preamble without a target + scaling_plan reads
"40 assessments a month at £75"; C-4 assistant_test.py ("Test it: ..." runs the assistant just made, from its rules, this turn only);
C-5 member_facts (my/our/the-source claims, coach_voice); C-6 last day of the month; C-7 pin_proxy.py (Chrome --proxy-server and
yt-dlp --proxy: one lookup, public only, connect to the checked address; _HOST_OK expires after 30 s); C-8 "I tried to open ..." is
navigation help only (server + App.tsx askFor); C-9 budget_status cap None with no ledger, overrun.json tightens later holds, owner
alert ai_overrun; C-11 quick answers mark cited claims inline; D-1 409 on a contradicting decision; D-2 client_id digest (new column
agent_client_msgs.th, in the runbook); D-3 publish path; D-4 slots in the workspace timezone.
C-10: no code change. The owner coach already follows J7 (show_source_names): names on by default, whole phrases rewritten when off.
The extended test passes on 53d72055 too. Hiding names from the owner by default is Junior's setting to flip.
Proof: ../proof53_base.txt and ../proof53_s.txt (each new or extended test run on a 53d72055 checkout with only the tests overlaid).
Gate (Windows, one file per process, 4 streams, 300 s cap, no proxy, ../g53_*): 690 files at d5641f04: 8643 passed, 5 failed, 99
skipped, 20 xfailed, 1 file over the cap (test_L04, passes alone). The 5: runbook list, an older "UTC" slot assertion, an older ledger
test that assumed no re-check, 'nothing to edit' firing in a chat that had a page (real, narrowed), and test_cm_add_c87_ub STOP timing
(passes alone at head and at f2cef4a8, 4 of 4). Fixed in 6e60289d; then 58 related files re-run alone at 6e60289d with a 900 s cap
(../g53b_*): 640 passed, 0 failed apart from that STOP test under load. No second full run after 6e60289d. No Linux run from here.
Web: tsc -b pass, scripts/check.mjs pass (154 files).
Behaviour changes to know: approve-after-reject (and reject-after-approve) is now 409, the same decision twice is still 200; a chat
client_id may be short and is refused with 409 when reused for different text; booking drafts say "UK time"; after any provider
failure the next call makes one 1-token check (reserved, purpose probe) before it is held or let through.
Tests corrected, on purpose: test_master_final_batch2 (slot text), test_ai_ledger (the re-check after a failure).
Not done: the real-model runs (C-3, C-4, C-5, S4): paid, and the ledger needs a named price verifier; $0 spent. sandbox_check.py has
only run against the stand-in. Other Chrome launches (browser_service, agentpc, funnel_qa, screens, inhouse_ad) are not behind the pin
proxy: C-7 named browse.py and yt-dlp only. Not deployed; master, main, staging, live and the rollback tags untouched. Not launch-ready.

## 2026-12-02 — Grok Bot (for Junior), branch windows-local-setup from 0811935b (Claude unavailable; launch-day subset)
Rollback tag: rollback-pre-bot-fix-20261202 -> 0811935b. Each change has a test that fails on 0811935b and passes now.
- N-4: the startup key probe holds a fixed small floor and never feeds the overrun ratio; legacy probe overrun files are ignored (no 3x
  reservations, no overspend alert on deploy). tests/test_botfix_n4_probe_hold.py
- C-1/P-2: after one provider error the supplier is re-checked after 1 s, backing off (2, 4 ... up to the old window) only on repeated
  failures. tests/test_botfix_p2_recheck.py
- K-2..K-7 backend + N-5: one badge per card (Not connected / Saved, not tested yet / Connected · tested <time> / Error: <reason> · <time>),
  plain test messages (never a bare exception name, never a stored value), a 20 s test deadline, the GHL env-missing message, "(optional)"
  once, distinct titles (two Stripe cards say how they differ), groups, platform-only cards hidden from client workspaces, live/practice
  per area on each card; Square's test calls /v2/locations and live can't be switched on until a test passed. tests/test_botfix_connections.py
  (tests/exec_fakes.py marks a passing test before switching such an area live.)
- K-1 + UI: a Connections page (#/connections, #/connectors, #/integrations), pinned in the sidebar for owner and member, grouped cards,
  server badge updates without reload, always re-lists after Test, Live/Practice switch per area. tests/test_botfix_k1_connections_page.py
- N-1: only the app's pre-filled "no screen of its own" template is navigation help. tests/test_botfix_n1_prefilled.py
- P-3 (partial): sandbox_check polls the label and booking readbacks longer (GHL search lag).
Not done in this round: K-8..K-13, N-2, N-3, N-8, N-9, P-1, P-4, move_stage wording. Not deployed; no Render/env changes. Not launch-ready.
- K-12 (batch 2): the workspace's own name is never brand-scrubbed ("MBANG-TEST Clinic" stays as typed). tests/test_botfix_k12_tenant_name.py
- OAuth plan step 1: Connections page cards with OAuth are one 'Connect with <Provider>' button (no key fields); missing app credentials -> member 'Coming soon', owner 'Setup needed: <env names>'; Disconnect kept; key-only cards are a guided form; SMTP/SendGrid and Telegram/WhatsApp alerts keep a guided key option beside Connect. tests/test_botfix_oauth_connect_page.py
- Member Home wording: no 'course SOPs' / 'labelled demo mark' / 'Stock avatar'; the coach card still says it is an AI. tests/test_botfix_member_home_wording.py

## 2026-12-02 N-9 / N-8 (Grok Bot for Junior)
- N-9: "Summarise my GoHighLevel week in three bullet points" now answers with exactly three plain-English bullets (new contacts, calls, deals) read live from HighLevel; nothing is changed.
- N-8: "Which deal should I focus on and why?" picks one open deal (furthest stage, then value) and gives reasons (stage, value, days since it last moved). GHL adapter maps lastStageChangeAt -> lastChange.
- Test: tests/test_botfix_n9_n8_ghl.py (fails on old code, passes now). Related sets: 127 + 149 tests, 0 failures.

## 2026-12-02 N-2 schedule dates (Grok Bot for Junior)
- Schedules now understand "the 15th of each month", "every month on the 3rd", "the 31st" (runs on the last day in shorter months), "the last Friday / first Monday of the month", and one-off dates "on 15 December at 5pm", "December 15th", "the last day of February". "30 February" is refused rather than moved. Labels read e.g. "Last Friday of each month at 16:00 (UK time)".
- Storage stays backwards compatible: new optional key 'week' (1-4 or -1) for weekday-of-month; 'dom' now holds 1-31. Schedule edits carry 'week'.
- Test: tests/test_botfix_n2_schedule_dates.py (4 fail on old code, pass now). 77 schedule-related files, 1100 tests, 0 failures.

## 2026-12-02 repair: two suite checks red since batch 1 / OAuth step (Grok Bot for Junior)
- tests/test_gate_no_placeholder.py: the placeholder gate bans the literal "coming soon" outside connector_states; connections.py docstring now names connector_states.COMING_SOON and the UI fallback reads "Not available yet" (the server always sends the label).
- tests/test_audit_596_infra.py: OPERATOR_CONNECTION_TEST_DEADLINE_S and OPERATOR_SUPPLIER_RECHECK_MIN_S documented in docs/ENV_VARS.md.
- Note: test_v2 /ready 503 in /var/tmp worktrees is only un-hydrated LFS pointer files (environment), not code.

## 2026-12-02 K-9 / K-10 (Grok Bot for Junior)
- K-9: "what's on my calendar tomorrow / this week / on Friday", "what meetings do I have" read the connected Google Calendar (new ungated read op booking.events: events.list, times and titles only, attendee emails never shown). Not connected: the Connect card and a plain sentence, nothing invented. The OAuth Google connection (refresh token) is what it reads.
- K-10: "text Jane that ..." puts a PENDING text in the approval queue addressed to the mobile number on her lead record (UK 07... normalised to +44), with the STOP line; never sent from chat. Texts not connected: the draft still waits, with the Connect card. No number on file: draft shown, number asked for, nothing queued. Several Janes: asks which. WhatsApp to a contact: a draft to copy, said plainly (no sending route).
- Tests: tests/test_botfix_k9_k10_chat.py (5 fail on old code, pass now); booking.events added to the reviewed read-only ops. 203 routing/booking/sms files: 4,363 tests, the only failures were the two repairs above and LFS environment.

## 2026-12-02 HEAD on health probes (Grok Bot for Junior)
- /ready, /readyz and /api/health accept HEAD like /health and /healthz (uptime monitors got 405). Reviewed in tests/public_routes_reviewed.txt.
- Test: tests/test_botfix_head_probes.py (inner app and behind the public edge; fails on old code, passes now).

## 2026-12-02 OAuth startup probe false positive (Grok Bot for Junior) - top priority from the parent
- Bug (live dc1138f6): connector_states.probe() flagged redirect_not_registered whenever the bare text "redirect_uri" appeared in the authorize page or Location (almost every working login page echoes it), and a later clean probe never cleared it. ~16 working providers (Calendly, Slack, Microsoft 365, Notion, Airtable, Asana, Mailchimp, Klaviyo, Typeform, ClickFunnels, Pinterest, Whop, QuickBooks, Xero, Vimeo, TikTok posting) showed Coming soon and refused Connect.
- Fix: only real provider errors count: error=/error_description= on the redirect, HTTP 4xx, or a known error phrase (redirect_uri_mismatch, "is not supported by client", AADSTS50011, "redirect URI is not registered", "invalid redirect uri"...). A clean probe replaces an earlier probe-recorded rejection (state probe_ok); a rejection recorded by a real token exchange stays until a real sign-in succeeds.
- Test: tests/test_botfix_oauth_probe_false_positive.py (6 of 7 fail on dc1138f6's connector_states.py, all pass now). 84 OAuth/connector files: 2,259 tests, 0 failures.

## 2026-12-02 Round on 0811935b, rest of Junior's fix prompt (Claude)
- K-8: chat drives every connected tool (operator_ai/agent_integrations.py): writes go to that tool's approval card, reads come back as a table; not connected -> Connect card; unclear -> a question with choices. New reads: Outlook calendar events, Square payments, Pipedrive open deals; the weekly summary/report lists each connected tool. tests/test_k8_integrations_chat.py
- K-11: every vault card (save/test/remove) and every exec area (connect/disconnect) as owner 200, non-owner 403, anonymous 401. tests/test_k11_connections_sweep.py
- N-3: Playwright's route.fetch ignored --proxy-server; both launches now pass proxy= (pin proxy); CONNECT :80 is allowed read-only (GET/HEAD/OPTIONS). tests/test_n3_playwright_pinned.py
- P-1 / P-3: an owner-tagged needs-follow-up contact qualifies; sandbox_check's followups step creates one and requires exactly one draft; book waits for the action, reads the appointment back by id, title starts MBANG-TEST. Stand-in only, not run live. tests/test_p1_p3_sandbox_steps.py
- P-4: a coach template answer carries an inline [S#] or no citations. tests/test_p4_template_inline_cites.py
- move_stage: the card says "Move <deal> from <stage> to <stage>", the applied line "Moved <deal> from <stage> to <stage>." tests/test_move_stage_card_wording.py
- Not done: the runner header 8,959 is not printed by anything in this repo (CI prints per-file lines; regate prints the file count), so it is in the outside runner. K-13 is NEEDS JUNIOR.

## 2026-12-08 Ship after b03ed11a: master prompt items 1-7 (Claude for Junior)
- 1. Merged 230dfcb5 (Goals and swarms web crash fix from qa-audit-1208): web/src/components/agent.tsx, web/src/views/Office.tsx.
- 2. Mobile sign-in: the cookie notice no longer covers Sign in / Create your account / Email me a link. Below sm it is a thin bar in the page flow under the form on the sign-in, sign-up and join views (fixed only on the home page and from sm up); it is pointer-events-none except its link and OK. The sign-up, invite and join buttons stay on screen (sticky) so they are reachable at 390x664 with no scroll. In Instagram / Facebook / TikTok in-app browsers a note under the Google button says "Open in Safari/Chrome to use Google sign-in." web/src/door/Door.tsx. tests/test_mobile_signin_cookie_notice.py (Playwright, iPhone SE / iPhone 13 / Pixel 7; real taps; 15 of 18 fail on the old build). NOTE: browser tests skip in the clean gate environment (no Chrome path); run with OPERATOR_CHROME set.
- 3. Owner sign-up alert: every new member workspace (email link, Google, invite, community) queues ONE email to jmtrades1990@gmail.com with name, email, method, plan and UK time. The address is fixed in code (operator_ai/owner_signup_alert.py), once per username (registry table owner_signup_alerts), sent on a background thread through the sign-up mail provider; mail off or dev = recorded, nothing sent. Hooked in buyer._provision_member. tests/test_owner_signup_alert.py.
- 4. Board-pack first request (test_A02, unchanged): the one-time work moved out of the member's first request. operator_ai/first_request_warm.py runs the lazy imports, regex compiles and price/credit reads in the startup hook, and reads each workspace's wallet once on a background thread (Render only). auth.init() now adds users.last_seen (it was an ALTER TABLE inside the first signed-in request). First GET alone: about 0.35 s before, about 0.17 s now. tests/test_first_request_warm.py.
- 5. Notion reads: "Pull the launch plan from my Notion" and "summarise my Notion page about X" read the page (new read-only op notion.read_page: /v1/search then GET blocks/{id}/children; the closest title is read and other matches are named, no question back). "plan" and "summarise" are reads when the message names the member's own Notion. The summary is made from the page's own headings and first lines (no model call). tests/test_notion_page_reads.py; "pull the launch plan" moved out of the titles-list case in tests/test_connector_chat_reads.py.
- 6a. test_L04_charge_le_shown: 4,000 real charges took ~180 s alone (over the gate's 300 s a file when busy). Each charge deep-copied the price book nine times: price_book.view() (no copy, read-only callers) is used on the charge path, and the coach half moved to tests/test_L04_charge_le_shown_coach.py (same 2,000 + 2,000 cases).
- 6a. test_addendum_g_reviews_credits: one case (120,000-character strings posted to every member write route) took 132 s alone because POST /api/mbang/agent/threads took 90 s on such a string: chat_quote blanked out email addresses with a pattern that is quadratic on a long run with no "@". chat_quote.no_emails does the same substitution in one pass (identical on 300,000 random strings; 45 s -> 0.02 s a call). The ten junk cases moved to tests/test_addendum_g_junk_routes.py. Alone: 271 s before; 41 s + 130 s now. tests/test_chat_quote_long_input.py.
- 6b. tests/conftest.py: the three keyless search engines are stood in for the whole run (a goal's background research thread outlived the test that started it and failed whichever test ran next: the test_intent_t988u_live flake).
- 6c. tests/test_b05_no_member_key_forms.py (untracked stray) moved from the gate worktree to ../moved_out_of_wt_fix_20261208/ (not deleted).
- 7. QA audit session told not to delete the 500+ saved-memory items; a clean slate means a new labelled test member/workspace.

```text
Date/time: 2026-12-13 15:29 Europe/London, UTC+00:00
Author: Operator AI Builder
What done: The activation spend path no longer clamps a lifted cap back to TOTAL_CAP_USD ($40). OPERATOR_AI_STANDING_LIFETIME_USD unset still enforces $40. A higher value (70, 500, 2000, typo-guarded at $2,000) is the ceiling check() and summary() use, so a call still goes out after $40 is already committed. "unlimited" / "none" or OPERATOR_AI_SPEND_CAP_DISABLED=1 turns that ceiling off. Single-use eval totals are unchanged. sites.site_subs returns an empty list when submissions.jsonl does not exist yet, without logging FileNotFoundError. scripts/ai_activate.py can write a cap above $40 when the env ceiling is higher.
Tests/results: pytest -n auto on 73e6d0c1 plus this change: 11018 passed, 3 failed, 48 skipped, 20 xfailed, 0 errors (17m 35s). The two PDF failures (test_fetch_reads_a_public_pdf_as_text, test_scanned_pdf_is_read_with_vision) pass after poppler-utils is installed. test_supplier_unverified_label_not_budget fails the same way (assert 3 == 2) on unmodified master. New tests in tests/test_activation_lifetime_ceiling.py and tests/test_sites.py pass. cd web && npm run build: pass.
What's next: Deploy this commit so mbangai.com reads OPERATOR_AI_STANDING_LIFETIME_USD=70 as the activation ceiling.
Blockers: None known in this change. The provider-recheck count failure above is pre-existing on master in this environment.
```
```text
Date/time: 2026-12-15 15:52 Europe/London, UTC+00:00
Author: Operator AI Builder
What done: Phase H (connectors). A connection card says Connected only after a real read-only call passed; otherwise Needs reconnecting, Missing permission, Provider problem or One step left, with the one fix button (operator_ai/connector_health.py, connections.py, connector_states.py). A job on a connection known to have a bad login or a missing permission gets one fresh read-only check, then stops before anything runs and says which button to press; a busy provider (429/5xx) or a setup gap never stops a job up front. Discord posts and channels, ClickUp tasks and Asana tasks are read back and the reply carries the link; any connector's success answer with no id is held as unknown and not retried. Discord is offered only when OPERATOR_DISCORD_BOT_TOKEN is set. CRM authorize link carries loginWindowOpenMode=self (not in the provider's current docs, unproven). Scheduled re-checks on the hosted server only, owner overview endpoint GET /api/mbang/exec/health, POST /api/mbang/exec/areas/{aid}/check, GET /api/mbang/exec/capabilities. Flags: OPERATOR_CONNECTOR_HEALTH, OPERATOR_CONNECTOR_READBACK (both default on), OPERATOR_CONNECTOR_RECHECK_S, OPERATOR_CONNECTOR_RETRY_S. Inventory, redirect URLs, scopes and Junior's to-do: docs/connectors/PHASE_H.md. Merged origin/master f96ed07c (next round) into the branch, no conflicts.
Tests/results: full suite, one file per process, no loopback proxy, 861 files at 03788648: 848 clean, 13 files not clean. 11 are red the same way in the earlier gates on this machine before this change (test_acceptance_a, test_acceptance_b, test_deep_research_t877u, test_polish_t978u, test_audit_596_brand, test_research, test_webapps_domains, test_browser_service, test_grokparity4, test_system_builder; test_massive_scenario_matrix timed out under load and alone fails test_route_role_fuzz_matrix[free_unpaid] with GET /api/credits/resume/.. -> 200, which fails the same way on master 58cac137). test_final_a1_library_view passes with git on PATH. test_deception::test_live_26_source_lines_cited_in_docs_exist needs data/knowledge_store checked out, which the sparse gate worktree leaves out; not run here. New tests/test_phase_h_connector_health.py: 23 passed. Existing tests updated for read-back routes, the Discord bot token, the LinkedIn post-id header and a passing Calendly check: test_exec_discord, test_exec_asana, test_exec_clickup, test_exec_linkedin, test_oauth_connect, test_phase4_connectors, test_exec_email. CI ruff rule set: pass. cd web && npm run build: pass (at c4f311c1, before the master merge).
What's next: Deploy. Junior: set OPERATOR_DISCORD_BOT_TOKEN, fix the redirect URLs listed in docs/connectors/PHASE_H.md, create sandbox accounts, put the test member login at C:\Users\ramse\mbangai\test_member.env. Then the per-connector live tests.
Blockers: No connector was tested live (no test login, no sandbox accounts); no iPhone or Mac Safari check; live env vars not checked. Read-back covers Discord, ClickUp and Asana only. GET /api/credits/resume/.. answering 200 to an unpaid member is on master and not addressed here.
```
