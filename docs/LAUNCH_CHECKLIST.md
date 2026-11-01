# Launch checklist with evidence (as of 1 Nov 2026, ~02:00 Europe/London)

| Area | Status | Evidence |
|---|---|---|
| Signup with community code | PASS | Code row "EKVP": 500 uses, 30 days, 0 used. Path: data/launch_community_invite.txt. E2E run 3 signed up a fresh member through :8860 |
| QA code | REVOKED | hint epqD revoked after 3 test uses |
| Tenant isolation | PASS | tests/test_buyer_isolation.py 14/14, incl. members only see their own creative renders |
| Member AI chat, web search, prospects, hiring, goals-from-chat, swarm, video hooks, mobile | PASS | E2E run 3: /workspace/launch-e2e/member_result_run3.json, screenshots agent11/launch_*.png |
| Office cards for members (pulse, plan my day, export, playbooks, build a tool) | PASS live on :8860 | all export links 200, mini-app /s/<slug>/app 200; tests/test_member_office_cards.py |
| Member ad image | PASS live | in-house, 6 variants all 200 to the member, 404 to other members; agent11/launch_ads_member_inhouse.png |
| Capacity | PASS on box | 150 concurrent users, 0 errors; 40-chat wave 40/40. **Blocked by the ngrok free tier, see LAUNCH_BLOCKERS #1** |
| Watchdog | PASS | cron scripts/ensure_running.sh restarted :8850 after every promote kill |
| Backups | PASS | hourly cron at :17 plus a pre-promote backup (backups/data_20261101_014930_478.tgz) and tag pre-promote-0149 |
| Error log | PASS | data/logs/errors.jsonl with ref IDs, owner GET /api/ops/errors, friendly 500 |
| Viktor office layer | MERGED (flags off) | rollover_months=0, OPERATOR_VIKTOR_WIPE unset; tests/test_viktor_office.py 10/10 |
| Web UI check | PASS | node web/scripts/check.mjs: passed (100 files) |
| Tests (one file at a time) | PASS | agentic_fixes 30, agent 24, agent_meta 11, viktor_office 10, buyer_isolation 14, ad_research 45, credits 7, goals 16, mbang_ai 18, web_chat 10, sites 4, funnel_live 4, inhouse_ad 3, creative_gate 9, creative_cut 3, video_ads_chat 11, tenancy 8 |
