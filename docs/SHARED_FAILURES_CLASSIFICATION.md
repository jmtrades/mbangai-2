# Shared-process test failures, classified (run at fe04f19d, 2026-11-08)

68 tests failed only when test files shared a process (4-shard run). Each passes when its own file runs alone. **Result: 1 real product defect, now fixed. The other 67 are classified as test pollution, but only part of that is proven**: the bisect was stopped early at the user's request.

| How firmly each was established | Tests |
|---|---|
| inferred | 47 |
| not reproduced | 4 |
| proven | 17 |

| Cause | Tests |
|---|---|
| Shared rows or ids | 26 |
| Shared process state | 17 |
| Global setting left behind | 9 |
| Demo data or mode left behind | 7 |
| Leftover background worker | 4 |
| Fixed test data reused | 3 |
| Background worker in the test's window | 1 |
| REAL PRODUCT DEFECT, fixed | 1 |

- **proven**: reproduced with one earlier file, or with imports alone. **not reproduced**: passed even with all earlier files, so it depends on load or timing. **narrowed**: reproduced with a group of files. **inferred**: labelled from the error text only, not reproduced.
- Whole-app interoperability is still not proven: these failures weren't removed, the integrated run wasn't repeated, and the suite still leaks state between files. Known leakers: `test_method_lab`, `test_api_ops`, `test_flows`, `test_goal_scenarios`, `test_signup_nocode` (bisected); `test_domains_polish`, `test_call_json_harden` (load-test AI stub left on, read from the code).

## The two checks that could have been product problems

**`/api/checkin`: real defect, fixed.** A check-in for a student id that doesn't exist returned 500, after writing an orphan check-in row. It now returns 404 before any write. Regression test: `tests/test_checkin_missing_student.py`. The bug shows up in any database without that student id; the shared run just exposed it. The junk-body test's 500s also listed a signed-out client; alone, that client gets 401, and how it passed sign-in in the shared run wasn't traced.

**`test_tenant_isolation_matrix`: no cross-workspace access found; the original failure itself wasn't reproduced.** The test reported that workspace A's data changed during B's crawl. Rerunning the same shard up to that test passed, with zero table changes in A. A direct probe with no B requests at all showed one `flows.tick_all()` adding a row to A's `fl_cursors`, so A's data can change with no B involvement. That fits an intermittent failure when the flows worker ticks during the crawl, but which table changed in the original failing run wasn't recorded, so this is the likely cause rather than a proven one. The test now leaves out `fl_cursors` (worker bookkeeping) and still checks every other table. This isn't a penetration test.

## Every test

| Test | Cause | Detail | Evidence | Basis |
|---|---|---|---|---|
| `test_exec_booking.py::test_unknown_post_outcome_is_held_and_never_retried` | Leftover background worker | a worker from an earlier file's app called the test's fake network | not reproduced | passed with every earlier file in the shard run first; load- or timing-dependent |
| `test_entry_points_wiring.py::test_flow_card_stale_after_a_connection_change_is_refused_at_decision_time` | Shared process state | state from an earlier file; not traced further | proven | bisected to `tests/test_flows.py` running first |
| `test_exec_email.py::test_gmail_refresh_then_raw_send` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | not reproduced | passed with every earlier file in the shard run first; load- or timing-dependent |
| `test_core.py::test_queue_blocks_then_requires_clean_edit_and_never_sends` | Shared process state | state from an earlier file; not traced further | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_owner_command.py::test_memo_reuses_until_a_workspace_changes` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_agentichard_safety.py::test_double_approve_runs_delivery_once` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_agentichard_safety.py::test_delivery_failure_is_plain_saved_and_retryable` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_agentichard_safety.py::test_retry_never_runs_for_pending_or_rejected` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_agentichard_safety.py::test_idempotency_replay_mismatch_and_bad_key` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_agentichard_safety.py::test_idempotency_keys_are_per_session` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_v1.py::test_meta_adapter_refuses_by_default` | Global setting left behind | an earlier file changed an environment variable or saved setting | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_v1.py::test_creates_are_paused_and_auto_on_mock_but_live_changes_need_approval_and_rollback` | Shared process state | state from an earlier file; not traced further | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_agent_ops.py::test_crm_write_mock` | Global setting left behind | an earlier file changed an environment variable or saved setting | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_owner_command_truth.py::test_approvals_reconcile_exactly_to_queue_and_ex_actions` | Shared process state | state from an earlier file; not traced further | proven | bisected to `tests/test_goal_scenarios.py` running first |
| `test_demo_split.py::test_startup_seed_writes_only_the_demo_db` | Demo data or mode left behind | an earlier file changed which database is the demo one, or seeded it | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_demo_split.py::test_every_owner_get_has_zero_demo_markers` | Demo data or mode left behind | an earlier file changed which database is the demo one, or seeded it | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_demo_split.py::test_owner_actions_stay_real_and_marker_free` | Demo data or mode left behind | an earlier file changed which database is the demo one, or seeded it | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_hardening2_crash.py::test_worker_survives_a_handler_that_raises` | Shared process state | state from an earlier file; not traced further | not reproduced | passed with every earlier file in the shard run first; load- or timing-dependent |
| `test_exec_social_schedule.py::test_chat_routes_and_practice` | Leftover background worker | a worker from an earlier file's app called the test's fake network | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_exec_google_ads.py::test_live_switch_needs_connection_and_switching_off_blocks_pending` | Leftover background worker | a worker from an earlier file's app called the test's fake network | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_access_and_budget.py::test_run_detail_checks_ownership` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_access_and_budget.py::test_positive_control_budget_above_zero_would_reach_the_ai` | Global setting left behind | an earlier file changed an environment variable or saved setting | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_access_and_budget.py::test_budget_zero_replays_a_saved_answer_with_a_clear_note` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_access_and_budget.py::test_run_list_matches_detail_rule_for_setters` | Shared process state | state from an earlier file; not traced further | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_lead_followups.py::test_schedule_runs_and_queues_drafts_only` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_exec_notify.py::test_telegram_token_redacted_in_call_log` | Leftover background worker | a worker from an earlier file's app called the test's fake network | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_agentic_routes.py::test_lead_qualify_creates_lead_and_queues_drafts_only` | Demo data or mode left behind | an earlier file changed which database is the demo one, or seeded it | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_agentic_routes.py::test_funnel_and_vsl_reviews_reach_reviewer_and_context_only_saves` | Demo data or mode left behind | an earlier file changed which database is the demo one, or seeded it | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_speed.py::test_quick_answer_streams_with_sources_and_chip` | Demo data or mode left behind | an earlier file changed which database is the demo one, or seeded it | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_v2.py::test_jobs_idempotent_and_retry` | Shared process state | state from an earlier file; not traced further | proven | bisected to `tests/test_api_ops.py` running first |
| `test_v2.py::test_burst_heuristic_scores_and_routes` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | proven | bisected to `tests/test_api_ops.py` running first |
| `test_spend_mandatory.py::test_readiness_never_real_ok_from_mocks_availability_or_placeholders` | Global setting left behind | an earlier file changed an environment variable or saved setting | proven | imported files alone (another file's import-time setting) |
| `test_capmap.py::test_growth_task_follows_a_strongly_named_play` | Shared process state | state from an earlier file; not traced further | proven | bisected to `tests/test_signup_nocode.py` running first |
| `test_production_isolation.py::test_no_fake_rows_after_startup_and_every_background_tick` | Shared process state | state from an earlier file; not traced further | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_prospect_finder.py::test_save_crm_and_queue_never_sent` | Shared process state | state from an earlier file; not traced further | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_api_exec.py::test_auth_and_setup_card` | Fixed test data reused | two files sign up the same email in one data dir | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_api_exec.py::test_connect_checks_never_echoes_secrets_and_blank_keeps` | Fixed test data reused | two files sign up the same email in one data dir | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_api_exec.py::test_one_tap_approval_over_http` | Fixed test data reused | two files sign up the same email in one data dir | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_lock_interprocess.py::test_same_process_relock_is_a_noop_and_unlock_releases` | Shared process state | state from an earlier file; not traced further | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_spend_guard.py::test_actions_budget_raise_needs_tap_and_rollback_cannot_raise_spend` | Global setting left behind | an earlier file changed an environment variable or saved setting | proven | bisected to `tests/test_method_lab.py` running first |
| `test_spend_guard.py::test_actions_rollback_that_would_raise_spend_is_refused` | Global setting left behind | an earlier file changed an environment variable or saved setting | proven | bisected to `tests/test_method_lab.py` running first |
| `test_spend_guard.py::test_http_queue_card_coach_refused_owner_tap_runs_once_and_kill_switch` | Global setting left behind | an earlier file changed an environment variable or saved setting | proven | bisected to `tests/test_method_lab.py` running first |
| `test_agent.py::test_consent_answer_unlocks_the_review_and_no_keeps_it_locked` | Shared process state | state from an earlier file; not traced further | proven | bisected to `tests/test_method_lab.py` running first |
| `test_agent.py::test_launch_locks_one_name_across_every_piece` | Shared process state | state from an earlier file; not traced further | proven | bisected to `tests/test_method_lab.py` running first |
| `test_parity_v5.py::test_voice_setter_qualifies_offers_two_slots_and_queues_booking` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | proven | bisected to `tests/test_method_lab.py` running first |
| `test_parity_v5.py::test_whatsapp_webhook_signature_link_answer_and_mock_delivery` | Shared process state | state from an earlier file; not traced further | proven | bisected to `tests/test_method_lab.py` running first |
| `test_parity_v5.py::test_workspace_plans_runs_steps_and_queues_outward` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | proven | bisected to `tests/test_method_lab.py` running first |
| `test_parity_v5.py::test_kb_bulk_import_stages_holds_refuses_and_needs_owner_approval` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | proven | bisected to `tests/test_method_lab.py` running first |
| `test_parity_v5.py::test_demo_proxy_routes_model_calls_through_the_capped_gate_and_offline_wins` | Shared process state | state from an earlier file; not traced further | proven | bisected to `tests/test_agent.py` running first |
| `test_tenant_isolation_matrix.py::test_object_routes_by_id_cannot_touch_other_workspace` | Background worker in the test's window | a flows tick adds a row to `fl_cursors` with no B request; see below | not reproduced | passed with every earlier file in the shard run first; load- or timing-dependent |
| `test_parity_v4.py::test_slack_events_link_dm_mention_and_signature` | Shared process state | state from an earlier file; not traced further | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_parity_v4.py::test_email_channel_strips_quotes_commands_and_drafts` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_parity_v4.py::test_lead_magnet_mini_scope_limit_consent_and_embed` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_customise_ai.py::test_revise_edit_makes_new_version_and_keeps_original` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_customise_ai.py::test_revise_endpoint_validates` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_customise_ai.py::test_queue_draft_customise` | Shared process state | state from an earlier file; not traced further | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_studio.py::test_each_line_drafts_reviews_and_queues_without_sending[outreach]` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_studio.py::test_each_line_drafts_reviews_and_queues_without_sending[ads]` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_studio.py::test_each_line_drafts_reviews_and_queues_without_sending[funnels]` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_studio.py::test_each_line_drafts_reviews_and_queues_without_sending[creatives]` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_studio.py::test_each_line_drafts_reviews_and_queues_without_sending[webinars]` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_studio.py::test_each_line_drafts_reviews_and_queues_without_sending[training]` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_studio.py::test_each_line_drafts_reviews_and_queues_without_sending[delivery]` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_studio.py::test_ads_plan_is_a_paused_proposal_only` | Shared rows or ids | the database is shared, so row ids and counts differ from what the file assumes | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_robustness.py::test_no_5xx_on_wrong_shaped_bodies` | REAL PRODUCT DEFECT, fixed | `/api/checkin` for a missing student returned 500 after saving an orphan row | proven | reproduced directly; fixed, regression test added |
| `test_agentichard_adpolicy.py::test_mock_pause_now_needs_tap_and_targeting_runs` | Global setting left behind | an earlier file changed an environment variable or saved setting | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_agentichard_adpolicy.py::test_execute_refuses_untapped_blocked_write` | Global setting left behind | an earlier file changed an environment variable or saved setting | inferred | from the error text; the bisect was stopped before reaching this file |
| `test_brief.py::test_real_owner_brief_has_no_demo_marker_and_students_are_refused` | Demo data or mode left behind | an earlier file changed which database is the demo one, or seeded it | inferred | from the error text; the bisect was stopped before reaching this file |
