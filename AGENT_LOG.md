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
