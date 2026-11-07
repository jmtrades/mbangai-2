# Claude Code / Operator AI Builder lane split
Shared status: append to `AGENT_LOG.md` after every session or major step; Operator AI Builder reads it for progress and blockers.

## Ownership and handoff
- **Claude Code** owns code changes and refactors, specifically the signup implementation and its tests.
- **Operator AI Builder** owns access-flow fixes, test verification, and anything outgoing, subject to existing explicit approvals.
- Resolve signup/access overlap with a file-level handoff: no concurrent editing of shared files. Claude Code implements signup and tests; Builder reviews, verifies, and coordinates access-boundary fixes rather than racing changes. Agree the file owner before editing shared files.

## Before any merge
Junior must paste Claude Code's diff summary to Operator AI Builder **before any merge**. Builder runs the checks and keeps the approval trail, pinning the exact diff/commit, tests run and results, failures, and relevant explicit user permission. A summary alone is neither approval nor a passing check. Changed diffs require renewed verification.

## Hard boundaries
Claude Code must never:
- Modify `/workspace/growthops`.
- Contact MBang or send anything to anyone.
- Execute live actions that reach real people or real accounts.
- Impersonate a real person.
- Print secrets.

Claude Code may touch all accounts and do all the work, but it must never pull the trigger on anything outgoing: no sending messages, no contacting anyone, and no executing live actions that reach real people or real accounts. Everything outgoing requires Operator AI Builder's approval before it fires, with existing explicit-user-approval controls still in force.

Keep course transcripts and SOPs read-only. Keep fixture/demo/test labels truthful; never present fixtures as real production data. Preserve unrelated dirty files and frozen checkpoints.

This coordination request authorizes no merge, deployment, production change, spending, or new outgoing permissions. Builder's outgoing lane does not itself authorize sending anything; existing approval controls remain in force. Do not change application code as part of preparing this file.
