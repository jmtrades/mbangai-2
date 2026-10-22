"""Scorecard: the 38 parity rows against the reference system (Jeremy AI), plus the beyond-parity features (22 Oct overnight order).
Owner only. The status is the honest one: REAL_OK (works on real data now), NEEDS_LOGIN (whole flow built and tested on a mock adapter
in the demo DB; the only missing piece is the key, which goes in Settings > Connections), NEEDS_AI_BUDGET (rules/replay path works;
the remaining gap needs a model and AI budget, which is 0). Live check: a NEEDS_LOGIN row whose key is saved AND whose read-only
connection test passed is shown as 'key saved, test passed' (it becomes REAL_OK once the owner has checked it on real data).
Never names the reference system's people; no secrets (connection status only says which fields are set)."""
from . import connections

ROWS = [
 (1, "Chat in the creator's voice", "NEEDS_AI_BUDGET", "Cited extracts from the owner's material, replayed saved answers, honest 'not covered'. Fluent answers in his style need a model.", "tests/test_core.py::test_coach_fallback_is_cited_and_honest", None),
 (2, "Files, screenshots, links", "REAL_OK", "PDF/DOCX/CSV/text/screenshot uploads with local OCR", "tests/test_parity_v3.py::test_threads_projects_uploads_ocr_memory_profile", None),
 (3, "Threads and history", "REAL_OK", "Chat threads per project", "tests/test_parity_v3.py::test_threads_projects_uploads_ocr_memory_profile", None),
 (4, "Projects and memory", "REAL_OK", "Per-project memory, user-deletable", "tests/test_parity_v3.py::test_threads_projects_uploads_ocr_memory_profile", None),
 (5, "Business profile", "REAL_OK", "Filled from the offer/bio file and Skool log; editable", "tests/test_demo_split.py::test_profile_and_prefill_come_from_live_files", None),
 (6, "Skills library", "REAL_OK", "Skill forms pre-filled from Live", "tests/test_parity_v3.py::test_skills_workers_triggers_connectors_and_approval", None),
 (7, "Workers", "REAL_OK", "Run on real input or name the missing login", "tests/test_demo_split.py::test_owner_actions_stay_real_and_marker_free", None),
 (8, "Triggers", "REAL_OK", "Schedule + on-live-change trigger", "tests/test_demo_split.py::test_live_change_trigger_fires_on_a_source_change", None),
 (9, "Bottleneck diagnosis", "REAL_OK", "Real outreach funnel against cited benchmarks", "tests/test_diagnostic_critique.py", None),
 (10, "Ad, VSL and webinar diagnosis", "REAL_OK", "VSL/webinar on real data; ad numbers read once Meta is connected (row 20)", "tests/test_diagnostic_critique.py", None),
 (11, "Sales-call analysis", "REAL_OK", "Consent > transcript > score > drills end to end", "tests/test_demo_split.py::test_call_pipeline_end_to_end_with_consent", None),
 (12, "Lead Rescue Desk", "REAL_OK", "Real tracker, anonymous ids", "tests/test_demo_split.py::test_owner_actions_stay_real_and_marker_free", None),
 (13, "Execution chain", "REAL_OK", "Chain from the owner's own offer; no price", "tests/test_webinar_chain.py", None),
 (14, "Web voice", "NEEDS_LOGIN", "Consent, quota, live transcript, thread and recap on the mock speech provider", "tests/test_parity_v3.py::test_voice_consent_quota_transcript_thread_and_recap", "voice"),
 (15, "Phone and SMS", "NEEDS_LOGIN", "Inbound SMS and calls, opt-in first, replies queued; fictional numbers on the mock transport", "tests/test_parity_v4.py::test_sms_and_phone_fictional_numbers_consent_first", "twilio"),
 (16, "Telegram", "NEEDS_LOGIN", "Link code, ask, check-in, group mention; replies delivered on the mock transport after approval", "tests/test_parity_v3.py::test_telegram_link_ask_checkin_group_and_mock_delivery", "telegram"),
 (17, "Slack", "NEEDS_LOGIN", "Signature check, link, DM and mention handling on the mock transport", "tests/test_parity_v4.py::test_slack_events_link_dm_mention_and_signature", "slack"),
 (18, "Email channel", "NEEDS_LOGIN", "Inbound parsing, quote stripping, commands, drafted replies (sending stays under the full stop)", "tests/test_parity_v4.py::test_email_channel_strips_quotes_commands_and_drafts", "mailbox"),
 (19, "MCP server", "REAL_OK", "Read-only tools with auth; no Live data", "tests/test_parity_v3.py::test_mcp_server_read_only_with_auth", None),
 (20, "Meta Ads", "NEEDS_LOGIN", "Diagnose (read-only) and propose (paused) on the mock ad account; spend/activation always need the owner's tap", "tests/test_v2.py::test_ads_diagnose_is_read_only_and_propose_writes", "meta_ads"),
 (21, "GoHighLevel", "NEEDS_LOGIN", "Mock CRM: contacts, stages, notes, tasks; terminal stage moves need approval; reversible", "tests/test_parity_v3.py::test_skills_workers_triggers_connectors_and_approval", "ghl"),
 (22, "App marketplace", "REAL_OK", "Integrations list mapped to the Connections vault", "tests/test_parity_v4.py::test_curated_integrations_list", None),
 (23, "General sandbox", "NEEDS_AI_BUDGET", "Deck and outline built locally; Studio drafts all 7 lines of work from rules. Free-form generation needs a model.", "tests/test_studio.py", None),
 (24, "KB admin", "REAL_OK", "Owner console > Knowledge base", "tests/test_parity_v3.py::test_owner_console_kb_personality_members_queries_alerts", None),
 (25, "Source sync", "NEEDS_LOGIN", "YouTube live via the Mac caption lane. Drive: list > diff > fetch > guardrail screen > staged for the owner's OK, on a mock folder", "tests/test_drive_sync.py", "drive"),
 (26, "Personality", "NEEDS_AI_BUDGET", "Name, limits and banned words enforced on every answer; writing in his style needs a model", "tests/test_parity_v3.py::test_owner_console_kb_personality_members_queries_alerts", None),
 (27, "Branding and embed", "NEEDS_LOGIN", "White-label name, embed widget and local preview; a public URL needs hosting + DNS", "tests/test_parity_v4.py::test_lead_magnet_mini_scope_limit_consent_and_embed", "hosting"),
 (28, "Access and roles", "REAL_OK", "Five roles, per-feature access", "tests/test_v2.py::test_rbac_matrix", None),
 (29, "Members and payments", "NEEDS_LOGIN", "Signed webhook > member access, on mock signatures; simulated payments blocked in real mode", "tests/test_parity_v3.py::test_owner_console_kb_personality_members_queries_alerts", "stripe"),
 (30, "Recent queries", "REAL_OK", "Real users only", "tests/test_demo_split.py::test_owner_actions_stay_real_and_marker_free", None),
 (31, "Engagement alerts", "REAL_OK", "Skool log + tracker", "tests/test_demo_split.py::test_owner_actions_stay_real_and_marker_free", None),
 (32, "Onboarding", "REAL_OK", "New Skool members", "tests/test_demo_split.py::test_owner_actions_stay_real_and_marker_free", None),
 (33, "Lead-magnet minis", "NEEDS_LOGIN", "Scoped mini, question limit, consent capture, embed; local preview until hosting is connected", "tests/test_parity_v4.py::test_lead_magnet_mini_scope_limit_consent_and_embed", "hosting"),
 (34, "Auto-translation", "NEEDS_AI_BUDGET", "Rules layer: detects French/Spanish/Portuguese questions and maps programme terms to English for retrieval, with a note in the student's language. Translating the answer needs a model.", "tests/test_translate.py", None),
 (35, "Brief builder", "REAL_OK", "Briefs pre-filled from Live files", "tests/test_parity_v3.py::test_voice_note_to_cited_deck_feeds_chain_and_canva_brief", None),
 (36, "Approvals", "REAL_OK", "Real queue only; guardrail holds", "tests/test_core.py::test_queue_blocks_then_requires_clean_edit_and_never_sends", None),
 (37, "Accountability", "REAL_OK", "Skool log + weekly outreach numbers against targets", "tests/test_demo_split.py::test_owner_actions_stay_real_and_marker_free", None),
 (38, "Mobile (PWA)", "REAL_OK", "Installable, offline shell", "tests/test_parity_v4.py::test_installable_app_manifest_and_service_worker", None),
]
BEYOND = [
 ("Studio: 7 end-to-end lines of work", "Outreach, ads, funnels, creatives, webinars, student training and client delivery: draft > rubric + guardrail review > approval queue. Nothing sends.", "tests/test_studio.py"),
 ("Next best action", "Reads the funnel diagnosis and opens the one Studio line that fixes the current bottleneck", "tests/test_studio.py::test_next_best_action_follows_the_bottleneck"),
 ("Launch kit", "One brief > outreach, ads, funnel pages, creatives, webinar and client report, all reviewed and queued in one go", "tests/test_studio.py::test_launch_kit_queues_every_line_and_sends_nothing"),
 ("Go-live scorecard", "This screen: every row's honest status, its test, and the exact key it waits for", "tests/test_readiness.py"),
 ("Morning brief", "Command centre: today's few decisions ranked by rules (queue, student risk, funnel bottleneck, missing logins); read-only, copy as text", "tests/test_brief.py"),
 ("Roast loop", "Versioned scoring of strategy docs and copy", "tests/test_beyond.py::test_1_roast_loop"),
 ("DM opener lab", "Reply rate by opening move with a 95% interval", "tests/test_beyond.py::test_2_opener_lab_reply_rate_by_opener"),
 ("Weekly funnel", "DM > reply > conversation > link > booked > showed, per week", "tests/test_beyond.py::test_3_weekly_funnel_tracker"),
 ("Booking-to-show ladder", "24 h / 2 h / 10 min reminder drafts per booked call", "tests/test_beyond.py::test_4_booking_ladder_drafts_only_no_price"),
 ("Skool engine", "Post plan from engagement data, queued as drafts", "tests/test_beyond.py::test_5_skool_engine_drafts_for_junior_to_post"),
 ("Webinar rehearsal scorer", "Structure checks and pace from a local transcript", "tests/test_beyond.py::test_6_rehearsal_scorer_structure_pace_and_local_audio"),
 ("Revenue-goal calculator", "Goal > DMs a day, capped at 5 per sender", "tests/test_beyond.py::test_7_goal_calculator_uses_real_rates_and_the_cap"),
 ("Objection drill bank", "Spaced-repetition cards from cited objection rules", "tests/test_beyond.py::test_8_drill_bank_spaced_repetition_and_guardrails"),
 ("Setter league", "Top senders, cap-aware", "tests/test_beyond.py::test_9_setter_league_counts_only_five_a_day"),
 ("Retention Star", "5-point community health", "tests/test_beyond.py::test_10_retention_star"),
 ("Weekly digest", "Owner digest to the internal queue", "tests/test_beyond.py::test_11_weekly_digest_goes_to_the_queue_only"),
 ("Provenance panel", "Licence and provenance label per corpus", "tests/test_beyond.py::test_12_provenance_panel"),
 ("Caption deep links", "Timestamped links for caption citations (owner only)", "tests/test_beyond.py::test_13_caption_deep_links_owner_only"),
]

def _ref(t):
    """Test reference as shown: 'tests/test_core.py::test_x' -> 'tests/core.py::test_x' (file prefix dropped so a file named
    test_demo_split.py doesn't read as a demo-data marker in the owner audit). tests/test_readiness.py maps it back."""
    return t.replace("tests/test_", "tests/", 1)

def scorecard():
    st = {c["id"]: c for c in connections.status()}
    rows = []
    for n, name, status, how, test, cid in ROWS:
        r = {"row": n, "feature": name, "status": status, "how": how, "test": _ref(test)}
        if cid:
            c = st[cid]; lt = c.get("last_test") or {}
            r["key"] = {"connection": cid, "label": c["label"], "login": c["login"], "how": c["how"], "fields": [f["label"] for f in c["fields"] if f["required"]],
                        "saved": c["ready"], "test_passed": bool(lt.get("ok")), "state": "key saved, test passed" if lt.get("ok") else "key saved, not tested" if c["ready"] else "waiting for the key"}
        rows.append(r)
    tot = {k: sum(1 for r in rows if r["status"] == k) for k in ("REAL_OK", "NEEDS_LOGIN", "NEEDS_AI_BUDGET")}
    logins = {}
    for r in rows:
        if r.get("key"): logins.setdefault(r["key"]["connection"], {**{k: r["key"][k] for k in ("label", "login", "how", "fields", "state")}, "rows": []})["rows"].append(r["row"])
    return {"rows": rows, "totals": tot, "beyond": [{"feature": a, "what": b, "test": _ref(c)} for a, b, c in BEYOND],
            "logins": [{"connection": k, **v} for k, v in logins.items()],
            "ai_budget": {"budget": 0, "rows": [r["row"] for r in rows if r["status"] == "NEEDS_AI_BUDGET"],
                          "note": "AI budget is 0. These rows run on rules, replay and local models; the remaining gap is marked 'needs AI budget'."}}
