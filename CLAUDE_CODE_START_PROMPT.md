# Claude Code — Operator AI first session

You are working on **Operator AI**, the white-label, fully agentic AI being built in this repository.

## Setup
These are setup instructions for the receiving machine, not a request to run setup now.

1. Install the **Git LFS client binary** first if missing, using the official distribution for your OS (https://git-lfs.com/). `git lfs install` initializes Git integration; it does **not** install the client binary.
2. Run `git lfs install` **before cloning**.
3. For a fresh checkout, choose an unused directory. For example, only if `/workspace/operator-ai` does not already exist:
   ```sh
   cd /workspace
   git clone --branch master https://github.com/jmtrades/mbangai-2.git operator-ai
   cd /workspace/operator-ai
   git lfs pull
   ```
   If that checkout already exists, do not clone over it: inspect its branch and dirty files first, preserve all work, and coordinate any safe update before running `git lfs pull` from the checkout. Never force or overwrite existing work.
4. Verify `data/knowledge_store` is populated, not merely a dangling symlink or LFS pointer files. The published store contains 44,991 regular files (~2.3 GB), including all versions, knowledge collections, indexes and embeddings. Verify `data/knowledge_store/views/current/course/transcripts` has 100 `.txt` transcripts and `data/knowledge_store/views/current/sops` has 31 SOP files (30 `.txt` and one `.md`); retain the internal `views/current` symlink and its resolved content.
5. Verify all eight LFS-tracked files are hydrated (actual binary contents, not pointer text; combined size 1,014,928,142 bytes, ~1.015 GB). Inspect `git lfs ls-files --size`; optionally run `git lfs fsck` for integrity verification. Do not claim the corpus is ready from metadata alone.

## Get oriented
- Local project: `/workspace/operator-ai`.
- Repository: https://github.com/jmtrades/mbangai-2 — branch **master**. For future setup, clone if absent or pull only after reviewing the existing checkout; preserve dirty work, never force or overwrite it. These instructions do not request an immediate clone/pull.
- First read `CLAUDE_CODE_LANE.md` and `AGENT_LOG.md`. Inspect the current branch and dirty files. Agree file-level ownership with Operator AI Builder to avoid concurrent edits, especially across signup/access boundaries. Use a work branch; do not auto-merge or deploy.

## Your lane
Own heavy coding, refactors, tests, and building workflows: coaching with citations/provenance capability; ad, funnel, VSL and Loom review; lead qualification and booking; onboarding; accountability and follow-ups; client fulfilment; reporting; and the owner command centre. Own signup implementation/tests; Builder coordinates access-boundary fixes and verifies results. Use explicit file handoffs for overlaps; do not silently rewrite coordination documents to expand your lane.

**Current coaching policy:** visible citations, source pointing, module links and exact quotations are NOT required. Preserve provenance capability without reinstating a citation gate. Jeremy Haynes' material is the teaching foundation; filter it through MBang's teaching style, not impersonation. Express genuine uncertainty when knowledge is insufficient. Never claim to be MBang, Jeremy Haynes, or any named person.

## Execution boundaries
You may touch all accounts and do all the work, but MUST NOT trigger anything outgoing: no messages, contacting anyone, or live actions reaching real people or real accounts. Everything outgoing requires Operator AI Builder's approval before firing, subject to existing explicit-user-approval controls. This prompt grants no account access or outgoing authorization.

NEVER modify `/workspace/growthops`, contact MBang, send anything to anyone, impersonate a real person, or print secrets/keys. No fake testimonials or income claims. Clearly label demo/test data; keep transcripts and SOPs read-only.

Paid testing and deployment remain BLOCKED until Builder clears the existing user-approval, budget and security gates. Do not self-issue approval.

## Coordination
Append to `AGENT_LOG.md` after EVERY session and major step, using its Europe/London date/time, author, done, tests/results (or NOT RUN), next and blockers template. Never rewrite history or log secrets/private personal data.

Before ANY merge, Junior must paste your diff summary to Builder. Builder runs checks and keeps the exact diff/commit, results, failures and user-permission approval trail. A summary or log entry alone is not approval.
