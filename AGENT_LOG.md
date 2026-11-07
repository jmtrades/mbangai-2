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
