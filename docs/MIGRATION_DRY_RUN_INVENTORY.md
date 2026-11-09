# Migration dry-run inventory

Source: `operator.db`, the local Windows database, opened read-only on 2026-11-09. Names and counts only. This is NOT the production database: that one hasn't been seen, so this shows the method and the local shape only.

Tables: 71. Rows: 30. Tables no code here creates: 0. They are never deleted.

## Planned column changes

| Table | Column | State here |
|---|---|---|
| `coach_tasks` | `signal_key` | table absent, created on first use |
| `ex_email_seq` | `conn_gen` | would be added |
| `ex_social_queue` | `conn_account` | would be added |
| `member_calls` | `thread_id` | table absent, created on first use |
| `channel_messages` | `provider_message_id` | would be added |
| `vsl_leads` | `self_reported` | table absent, created on first use |
| `call_consents` | `tenant` | present |
| `ex_actions` | `binding` | present |
| `ex_email_seq` | `claimed_by` | present |
| `goal_runs` | `actor` | present |
| `goal_steps` | `claim_key` | present |
| `member_memory` | `version` | table absent, created on first use |
| `oauth_states` | `tenant` | table absent, created on first use |
| `browser_sessions` | `worker_url` | table absent, created on first use |
| `w5_prospects` | `identity` | table absent, created on first use |
| `support_tickets` | `category` | table absent, created on first use |
| `voice_audio_turns` | `timing` | table absent, created on first use |
| `voice_consents` | `person` | present |
| `vsl_leads` | `booking_id` | table absent, created on first use |
| `web_regs` | `tz` | table absent, created on first use |

## Tables no code here creates (keep, ask the owner)

None.

## All tables

| Table | Rows |
|---|---|
| `actions` | 0 |
| `ad_spend_audit` | 0 |
| `audit` | 1 |
| `biz_agent_runs` | 0 |
| `biz_builds` | 0 |
| `call_consents` | 0 |
| `calls` | 0 |
| `chain_bookings` | 0 |
| `chain_events` | 0 |
| `chain_inbox` | 0 |
| `chain_leads` | 0 |
| `channel_links` | 0 |
| `channel_messages` | 0 |
| `checkins` | 0 |
| `clients` | 0 |
| `deliverables` | 0 |
| `drill_cards` | 0 |
| `drills` | 0 |
| `drive_staged` | 0 |
| `eval_runs` | 0 |
| `ex_actions` | 0 |
| `ex_email_seq` | 0 |
| `ex_social_queue` | 0 |
| `followup_enrollments` | 0 |
| `followup_systems` | 0 |
| `goal_board` | 0 |
| `goal_claims` | 0 |
| `goal_runs` | 0 |
| `goal_steps` | 0 |
| `job_effects` | 0 |
| `jobs` | 0 |
| `kb_import` | 0 |
| `leads` | 0 |
| `mcp_tokens` | 0 |
| `memories` | 0 |
| `messages` | 0 |
| `meta_actions` | 0 |
| `meta_budget_log` | 0 |
| `meta_calls` | 0 |
| `meta_campaign_strategy` | 0 |
| `meta_campaigns` | 0 |
| `meta_idem` | 0 |
| `meta_oauth` | 0 |
| `meta_practice` | 0 |
| `mini_sessions` | 0 |
| `minis` | 0 |
| `mock_ads` | 13 |
| `profiles` | 0 |
| `projects` | 0 |
| `queue` | 0 |
| `rehearsals` | 0 |
| `roast_docs` | 0 |
| `runs` | 0 |
| `sessions` | 0 |
| `settings` | 1 |
| `spend_requests` | 0 |
| `students` | 0 |
| `studio_runs` | 0 |
| `threads` | 0 |
| `twilio_calls` | 0 |
| `uploads` | 0 |
| `usage_events` | 4 |
| `users` | 0 |
| `voice_agent` | 0 |
| `voice_consents` | 0 |
| `voice_metrics` | 0 |
| `voice_sessions` | 0 |
| `widget_sessions` | 0 |
| `workers` | 11 |
| `ws_files` | 0 |
| `ws_runs` | 0 |
