# Resume prompt

Read `operator-ai/docs/launch/HANDOFF_AP.md` and the last AGENT_LOG entries. Confirm https://mbangai.com/health shows the newest pushed sha and /readyz returns 200. Queue: `CLAUDE_MASTER_ALL_e2faa77a_20261123.md` (read in sections), in its order.

1. If push G is not on master yet: run tests/test_new08_member_no_is_not_opt_out.py, test_new09_goal_jobs_run.py, test_new14_no_source_stills.py and the stills/brain suites, tag `pre-all-<live short sha>`, commit NEW-08/09/14 as push G, push, confirm /health and /readyz.
2. Continue MASTER_ALL Step 1 at NEW-15 (controls at 0 credits), then NEW-13, NEW-17, NEW-10; then Step 2 (LB-01 onward). NEW-09 part (4) waits for AP-17/AP-11/outreach readers.
3. Held for Step 8 AP-08: tests/test_AP08_meta_reader.py (RED at e2faa77a) + scratchpad patch p_ap08.py.

Same rules: pushes pre-approved after targeted tests; tag first; no git stash; don't touch data/knowledge_store; Stripe TEST only; no live flags; no messages/OAuth to real people; no force-push; no secrets; no Render env/AI caps; each test file separately, 10-minute cap; one writer (.claude_session.lock).
