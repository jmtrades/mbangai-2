# Resume prompt

Read `operator-ai/docs/launch/HANDOFF_AP.md` and the last AGENT_LOG HANDOFF. Confirm https://mbangai.com/health shows sha e2faa77a4ca5cd0329d12ca35f6d98cb3f6a7273 and /readyz returns 200. Then:

1. Finish the uncommitted JI batch. Fix the listed suite failures through fixtures, keeping the JI-04 and JI-10 fail-closed defaults. Run the rest of listrel.txt, then push with tag `pre-ji-e2faa77a`.
2. Continue `CLAUDE_AUTOPILOT_TRAINING_d108d5db.md` from §3.1 AP-08, then §3.2 (`NOT_BUILT` must be empty) and §4.
3. Continue `CLAUDE_MASTER_COMPLETE_f630ce8f.md` from the rest of LB-07, then LB-10.

Same rules as before:
- Pushes are pre-approved after targeted tests pass. Tag first, then confirm /health and /readyz.
- No git stash. Don't touch `data/knowledge_store`.
- Stripe TEST only. No live flags. No messages, emails or OAuth grants to real people.
- No force-push. No secrets. Don't touch Render env vars or AI caps.
- Run each test file separately with a 10-minute cap.
- One writer in the folder.
