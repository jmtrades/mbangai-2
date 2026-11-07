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
