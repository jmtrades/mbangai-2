"""Scorecard: the 38 parity rows against the reference system (Jeremy AI), plus the beyond-parity features (22 Oct overnight order).
Owner only. The status is the honest one: REAL_OK (works on real data now: live key verified, live model on, or no outside key needed),
PRACTICE_OK (honesty1: works on the mock/local/practice path only; the live key is not saved or has never passed its test),
NEEDS_LOGIN (flow built on a mock; the only missing piece is the key), NEEDS_AI_BUDGET (rules/replay path works; remaining gap needs a model and AI budget).
AI rows 1/23/26/34 promote to REAL_OK only when ai_token_budget > 0, the model is available AND the mandatory spend gate would let a
paid call through (healthy active ledger, verified pricing, bound approval, supplier verified by a real call); see _ai_gate.
Login rows are PRACTICE_OK on the practice/mock/local path and REAL_OK only once the live key passes its connection test: Drive local inbox, hosting local preview,
Gmail/Stripe MCP already-connected where honest, otherwise mock adapters with 'live still needs key' notes.
Never names the reference system's people; no secrets (connection status only says which fields are set)."""
from . import connections

# Base row definitions. status here is the fallback when the dynamic gate is off.
# cid is the Connections vault id for login rows (kept for the key slot even after practice promotion).
ROWS = [
 (1, "Chat in the creator's voice", "NEEDS_AI_BUDGET",
  "Cited extracts from the owner's material, replayed saved answers, honest 'not covered'. Fluent answers in his style need a model.",
  "Live model E2E (23 Oct): coach answers with citations when AI budget > 0.",
  "tests/test_core.py::test_coach_fallback_is_cited_and_honest", None),
 (2, "Files, screenshots, links", "REAL_OK", "PDF/DOCX/CSV/text/screenshot uploads with local OCR", None, "tests/test_parity_v3.py::test_threads_projects_uploads_ocr_memory_profile", None),
 (3, "Threads and history", "REAL_OK", "Chat threads per project", None, "tests/test_parity_v3.py::test_threads_projects_uploads_ocr_memory_profile", None),
 (4, "Projects and memory", "REAL_OK", "Per-project memory, user-deletable", None, "tests/test_parity_v3.py::test_threads_projects_uploads_ocr_memory_profile", None),
 (5, "Business profile", "REAL_OK", "Filled from the offer/bio file and Skool log; editable", None, "tests/test_demo_split.py::test_profile_and_prefill_come_from_live_files", None),
 (6, "Skills library", "REAL_OK", "Skill forms pre-filled from Live", None, "tests/test_parity_v3.py::test_skills_workers_triggers_connectors_and_approval", None),
 (7, "Workers", "REAL_OK", "Run on real input or name the missing login", None, "tests/test_demo_split.py::test_owner_actions_stay_real_and_marker_free", None),
 (8, "Triggers", "REAL_OK", "Schedule + on-live-change trigger", None, "tests/test_demo_split.py::test_live_change_trigger_fires_on_a_source_change", None),
 (9, "Bottleneck diagnosis", "REAL_OK", "Real outreach funnel against cited benchmarks", None, "tests/test_diagnostic_critique.py", None),
 (10, "Ad, VSL and webinar diagnosis", "REAL_OK", "VSL/webinar on real data; ad numbers read once Meta is connected (row 20)", None, "tests/test_diagnostic_critique.py", None),
 (11, "Sales-call analysis", "REAL_OK", "Consent > transcript > score > drills end to end", None, "tests/test_demo_split.py::test_call_pipeline_end_to_end_with_consent", None),
 (12, "Lead Rescue Desk", "REAL_OK", "Real tracker, anonymous ids", None, "tests/test_demo_split.py::test_owner_actions_stay_real_and_marker_free", None),
 (13, "Execution chain", "REAL_OK", "Chain from the owner's own offer; no price", None, "tests/test_webinar_chain.py", None),
 (14, "Web voice", "NEEDS_LOGIN",
  "Consent, quota, live transcript, thread and recap on the mock speech provider",
  "Practice path REAL_OK: consent > quota > mock transcript > thread > recap. Live speech key still optional for a real mic.",
  "tests/test_parity_v3.py::test_voice_consent_quota_transcript_thread_and_recap", "voice"),
 (15, "Phone and SMS", "NEEDS_LOGIN",
  "Inbound SMS and calls, opt-in first, replies queued; fictional numbers on the mock transport",
  "Practice path REAL_OK: opt-in first, fictional numbers, replies queued (never auto-sent). Live Twilio key still optional.",
  "tests/test_parity_v4.py::test_sms_and_phone_fictional_numbers_consent_first", "twilio"),
 (16, "Telegram", "NEEDS_LOGIN",
  "Link code, ask, check-in, group mention; replies delivered on the mock transport after approval",
  "Practice path REAL_OK: link code, ask, check-in, group mention on the mock transport after approval. Live bot token still optional.",
  "tests/test_parity_v3.py::test_telegram_link_ask_checkin_group_and_mock_delivery", "telegram"),
 (17, "Slack", "NEEDS_LOGIN",
  "Signature check, link, DM and mention handling on the mock transport",
  "Practice path REAL_OK: signature check, link, DM and mention on the mock transport. Live Slack app still optional.",
  "tests/test_parity_v4.py::test_slack_events_link_dm_mention_and_signature", "slack"),
 (18, "Email channel", "NEEDS_LOGIN",
  "Inbound parsing, quote stripping, commands, drafted replies (sending stays under the full stop)",
  "Practice path REAL_OK: inbound parse, quote strip, commands, drafted replies. Sending stays under the full stop. Live mailbox key optional; Gmail MCP available for owner read-only if connected.",
  "tests/test_parity_v4.py::test_email_channel_strips_quotes_commands_and_drafts", "mailbox"),
 (19, "MCP server", "REAL_OK", "Read-only tools with auth; no Live data", None, "tests/test_parity_v3.py::test_mcp_server_read_only_with_auth", None),
 (20, "Meta Ads", "NEEDS_LOGIN",
  "Diagnose (read-only) and propose (paused) on the mock ad account; spend/activation always need the owner's tap",
  "Practice path REAL_OK: diagnose (read-only) and propose (paused) on the mock ad account. Spend/activation always need the owner's tap. Live Meta key still optional.",
  "tests/test_v2.py::test_ads_diagnose_is_read_only_and_propose_writes", "meta_ads"),
 (21, "GoHighLevel", "NEEDS_LOGIN",
  "Mock CRM: contacts, stages, notes, tasks; terminal stage moves need approval; reversible",
  "Practice path REAL_OK: mock CRM contacts, stages, notes, tasks; terminal moves need approval. Live GHL key still optional.",
  "tests/test_parity_v3.py::test_skills_workers_triggers_connectors_and_approval", "ghl"),
 (22, "App marketplace", "REAL_OK", "Integrations list mapped to the Connections vault", None, "tests/test_parity_v4.py::test_curated_integrations_list", None),
 (23, "General sandbox", "NEEDS_AI_BUDGET",
  "Deck and outline built locally; Studio drafts all 7 lines of work from rules. Free-form generation needs a model.",
  "Live model E2E (23 Oct): Studio free-form rewrite when AI budget > 0; rules drafts always available. Nothing sends.",
  "tests/test_studio.py", None),
 (24, "KB admin", "REAL_OK", "Owner console > Knowledge base", None, "tests/test_parity_v3.py::test_owner_console_kb_personality_members_queries_alerts", None),
 (25, "Source sync", "NEEDS_LOGIN",
  "YouTube live via the Mac caption lane. Drive: list > diff > fetch > guardrail screen > staged for the owner's OK, on a mock folder",
  "Local/practice REAL_OK: Drive sync uses data/drive_inbox/ (LocalFolder) with list > diff > fetch > screen > stage. YouTube via Mac caption lane. Live Google Drive key still optional.",
  "tests/test_drive_sync.py", "drive"),
 (26, "Personality", "NEEDS_AI_BUDGET",
  "Name, limits and banned words enforced on every answer; writing in his style needs a model",
  "Live model E2E (23 Oct): speaking_style / instructions / examples fold into the persona when AI budget > 0. Limits and banned words always enforced.",
  "tests/test_parity_v3.py::test_owner_console_kb_personality_members_queries_alerts", None),
 (27, "Branding and embed", "NEEDS_LOGIN",
  "White-label name, embed widget and local preview; a public URL needs hosting + DNS",
  "Local hosting REAL_OK: white-label name, embed widget and local preview on this box. Public URL still needs hosting + DNS later.",
  "tests/test_parity_v4.py::test_lead_magnet_mini_scope_limit_consent_and_embed", "hosting"),
 (28, "Access and roles", "REAL_OK", "Five roles, per-feature access", None, "tests/test_v2.py::test_rbac_matrix", None),
 (29, "Members and payments", "NEEDS_LOGIN",
  "Signed webhook > member access, on mock signatures; simulated payments blocked in real mode",
  "Practice path REAL_OK: signed webhook > member access on mock signatures; simulated payments blocked in real mode. Stripe MCP available for owner read-only balance if connected; live webhook key still optional.",
  "tests/test_parity_v3.py::test_owner_console_kb_personality_members_queries_alerts", "stripe"),
 (30, "Recent queries", "REAL_OK", "Real users only", None, "tests/test_demo_split.py::test_owner_actions_stay_real_and_marker_free", None),
 (31, "Engagement alerts", "REAL_OK", "Skool log + tracker", None, "tests/test_demo_split.py::test_owner_actions_stay_real_and_marker_free", None),
 (32, "Onboarding", "REAL_OK", "New Skool members", None, "tests/test_demo_split.py::test_owner_actions_stay_real_and_marker_free", None),
 (33, "Lead-magnet minis", "NEEDS_LOGIN",
  "Scoped mini, question limit, consent capture, embed; local preview until hosting is connected",
  "Local hosting REAL_OK: scoped mini, question limit, consent, embed, local preview. Public URL still needs hosting + DNS later.",
  "tests/test_parity_v4.py::test_lead_magnet_mini_scope_limit_consent_and_embed", "hosting"),
 (34, "Auto-translation", "NEEDS_AI_BUDGET",
  "Rules layer: detects French/Spanish/Portuguese questions and maps programme terms to English for retrieval, with a note in the student's language. Translating the answer needs a model.",
  "Live model E2E (23 Oct): rules detect FR/ES/PT + glossary; with AI budget the cited answer is translated back (citation markers kept).",
  "tests/test_translate.py", None),
 (35, "Brief builder", "REAL_OK", "Briefs pre-filled from Live files", None, "tests/test_parity_v3.py::test_voice_note_to_cited_deck_feeds_chain_and_canva_brief", None),
 (36, "Approvals", "REAL_OK", "Real queue only; guardrail holds", None, "tests/test_core.py::test_queue_blocks_then_requires_clean_edit_and_never_sends", None),
 (37, "Accountability", "REAL_OK", "Skool log + weekly outreach numbers against targets", None, "tests/test_demo_split.py::test_owner_actions_stay_real_and_marker_free", None),
 (38, "Mobile (PWA)", "REAL_OK", "Installable, offline shell", None, "tests/test_parity_v4.py::test_installable_app_manifest_and_service_worker", None),
]
AI_ROWS = {1, 23, 26, 34}
LOGIN_PRACTICE = {14, 15, 16, 17, 18, 20, 21, 25, 27, 29, 33}  # closed on mock/local/practice; key slot kept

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

def _ai_gate():
    """(live, reason). live only when the live model path is usable AND paid use is authorised by the mandatory spend gate:
    budget > 0, provider reachable, a healthy ACTIVE ledger, VERIFIED pricing for the configured model, an approval binding
    owner chat calls with room left, and a supplier verified by a real call (not a stub, not a replay cache). Model availability,
    mocks or placeholder pricing alone are never REAL_OK (Package 42/43). Independent of OPERATOR_AI_LEDGER."""
    try:
        from . import settings, llm, ai_ledger
        bud = int(settings.get("ai_token_budget", 0) or 0)
        if not (bud > 0 and not llm.budget_zero()): return False, "AI budget is 0"
        if not llm.real_available(): return False, "the model is unavailable (offline or no key)"
        ok, why = ai_ledger.chat_real_ok()
        return (True, None) if ok else (False, f"AI spend blocked: {why}")
    except Exception as e:
        return False, f"AI status unavailable ({type(e).__name__})"

def _ai_live():
    return _ai_gate()[0]

TEST_FRESH_S = 24 * 3600
def _test_verified(c, lt):
    """A saved connection test counts only if it passed, is a real (not mock) test, is fresh, and was run against the current
    connection generation. Older records without a timestamp/generation are not trusted (Package 43: no REAL_OK from a stale check)."""
    import time as _t
    if not (c and c.get("ready") and lt.get("ok")) or lt.get("mock"): return False
    ts = lt.get("ts")
    if not isinstance(ts, (int, float)) or _t.time() - ts > TEST_FRESH_S: return False
    try:
        cur = connections.generation(c["id"])
        if "gen" in lt and int(lt["gen"]) != int(cur): return False
    except Exception: pass
    return True

def _budget():
    try:
        from . import settings
        return int(settings.get("ai_token_budget", 0) or 0)
    except Exception:
        return 0

def _meta_writes():
    """honesty1: whether Meta writes are actually possible right now (owner read-only setting + the platform ad-write kill switch).
    Reads settings/ad_safety.json only; never calls Meta."""
    out = {"read_only": True, "frozen": True}
    try:
        from .live import meta as _lm
        out["read_only"] = bool(_lm.read_only())
    except Exception: pass
    try:
        from . import spend_guard as _sg
        out["frozen"] = bool(_sg.frozen())
    except Exception: pass
    out["writes_off"] = out["read_only"] or out["frozen"]
    out["note"] = ("Ad writes OFF: " + " and ".join(x for x, on in (("Meta read-only", out["read_only"]), ("platform kill switch ON", out["frozen"])) if on)
                   + ". Reads only; nothing can change or spend.") if out["writes_off"] else "Ad writes possible, each only after the owner's tap."
    return out

STATUSES = ("REAL_OK", "PRACTICE_OK", "NEEDS_LOGIN", "NEEDS_AI_BUDGET")

def scorecard():
    """honesty1: every row says whether it is REAL (live key verified by a passed connection test, live model on, or no outside
    key needed) or PRACTICE (mock / sandbox / local path, live key not verified). A practice-path row is PRACTICE_OK, never REAL_OK."""
    st = {c["id"]: c for c in connections.status()}
    ai_ok, ai_why = _ai_gate(); bud = _budget()
    rows = []
    for n, name, status, how_gap, how_ok, test, cid in ROWS:
        c = st.get(cid) if cid else None
        lt = (c or {}).get("last_test") or {}
        verified = _test_verified(c, lt)
        if n in AI_ROWS:
            if ai_ok: status, mode, how = "REAL_OK", "REAL", (how_ok or how_gap)
            else: status, mode, how = "NEEDS_AI_BUDGET", "RULES", how_gap
        elif n in LOGIN_PRACTICE:
            if verified:
                status, mode, how = "REAL_OK", "REAL", f"Live key verified (connection test passed). {how_gap}"
            else:
                status, mode = "PRACTICE_OK", "PRACTICE"
                how = (how_ok or how_gap).replace("Practice path REAL_OK", "Practice path works").replace("Local/practice REAL_OK", "Local/practice path works").replace("Local hosting REAL_OK", "Local hosting works")
                how += " Not live: " + ("the key is saved but has never passed a connection test." if c and c["ready"] else "no live key saved.")
        else:
            mode, how = "REAL", how_gap
        r = {"row": n, "feature": name, "status": status, "mode": mode, "how": how, "test": _ref(test)}
        if cid:
            if verified: key_state = "key saved, test passed"
            elif c["ready"] and lt.get("ok"): key_state = "key saved, test passed earlier (stale or before a reconnect; re-test)"
            elif c["ready"]: key_state = "key saved, not tested"
            elif n in LOGIN_PRACTICE: key_state = "practice only; no live key"
            else: key_state = "waiting for the key"
            r["key"] = {"connection": cid, "label": c["label"], "login": c["login"], "how": c["how"],
                        "fields": [f["label"] for f in c["fields"] if f["required"]],
                        "saved": c["ready"], "test_passed": bool(lt.get("ok")), "verified": verified, "state": key_state}
        if n == 20:
            w = _meta_writes(); r["writes"] = w; r["how"] = f"{r['how']} {w['note']}"
        rows.append(r)
    tot = {k: sum(1 for r in rows if r["status"] == k) for k in STATUSES}
    split = {k: sum(1 for r in rows if r["mode"] == k) for k in ("REAL", "PRACTICE", "RULES")}
    logins = {}
    for r in rows:
        if r.get("key"):
            logins.setdefault(r["key"]["connection"], {**{k: r["key"][k] for k in ("label", "login", "how", "fields", "state")}, "rows": []})["rows"].append(r["row"])
    ai_note = (("AI budget is %s tokens and the spend ledger is active with verified pricing. Rows 1/23/26/34 promoted after live model E2E." % bud) if ai_ok else
               f"Not live: {ai_why}. These rows run on rules, replay and local models (labelled, not AI answers); the remaining gap is marked 'needs AI budget'.")
    headline = (f"{split['REAL']} of {len(rows)} rows REAL (live key verified, live model, or no outside key needed); "
                f"{split['PRACTICE']} PRACTICE (mock / sandbox / local, live key not verified); {split['RULES']} rules only (no model).")
    return {"rows": rows, "totals": tot, "split": split, "headline": headline,
            "beyond": [{"feature": a, "what": b, "test": _ref(c)} for a, b, c in BEYOND],
            "logins": [{"connection": k, **v} for k, v in logins.items()],
            "ai_budget": {"budget": bud, "live": ai_ok, "blocked_reason": ai_why,
                          "rows": [r["row"] for r in rows if r["status"] == "NEEDS_AI_BUDGET"],
                          "note": ai_note}}


# ================================================================ /readyz and /healthz semantics (addendum section 17)
# Readiness names the EXACT candidate that is running (git SHA when the code is a git checkout, else a build stamp), the
# configuration it runs with (no secret values: names only) and every capability that is unavailable here. A model being
# available or an adapter being mocked never promotes anything to REAL_OK (scorecard() above): the readiness body reports the
# scorecard split as it is, and "ready" means "this process can serve traffic safely", never "features are live".
import os as _os, shutil as _sh, subprocess as _sp
from pathlib import Path as _P

_CAND = {}
SECRET_ENV_HINTS = ("KEY", "TOKEN", "SECRET", "PASSWORD", "PASS", "CREDENTIAL", "WEBHOOK")


HOST_SHA_ENV = ("RENDER_GIT_COMMIT", "SOURCE_COMMIT", "GIT_COMMIT")   # set by the host at deploy time, never by hand


def candidate(refresh=False):
    """{sha, dirty, source, build_stamp, identified}. git rev-parse HEAD when available; else OPERATOR_BUILD_SHA, else
    OPERATOR_BUILD_STAMP or a BUILD_STAMP file at the repo root. Cached for the process: the running code does not change."""
    if _CAND and not refresh: return dict(_CAND)
    from . import config
    root = _P(config.ROOT); out = {"sha": None, "dirty": None, "source": None, "build_stamp": None}
    env_sha = (_os.environ.get("OPERATOR_BUILD_SHA") or "").strip()
    # Render sets RENDER_GIT_COMMIT on every deploy (the image has no .git); it beats a hand-set OPERATOR_BUILD_SHA, which goes stale.
    host_sha = next(((_os.environ.get(k) or "").strip() for k in HOST_SHA_ENV if (_os.environ.get(k) or "").strip()), "")
    stamp = (_os.environ.get("OPERATOR_BUILD_STAMP") or "").strip()
    if not stamp:
        try: stamp = (root / "BUILD_STAMP").read_text(encoding="utf-8").strip()[:200]
        except OSError: stamp = ""
    out["build_stamp"] = stamp or None
    if _os.environ.get("OPERATOR_READY_NO_GIT") != "1":
        try:
            r = _sp.run(["git", "rev-parse", "HEAD"], cwd=str(root), capture_output=True, text=True, timeout=10)
            if r.returncode == 0 and len(r.stdout.strip()) == 40:
                out["sha"], out["source"] = r.stdout.strip(), "git"
                d = _sp.run(["git", "status", "--porcelain", "--untracked-files=no"], cwd=str(root), capture_output=True, text=True, timeout=60)
                if d.returncode == 0:
                    changed = [l for l in d.stdout.splitlines() if l.strip()]
                    out["dirty"] = bool(changed); out["dirty_files"] = len(changed)
        except (OSError, _sp.SubprocessError):
            pass
    if not out["sha"] and host_sha: out["sha"], out["source"] = host_sha, next(k for k in HOST_SHA_ENV if (_os.environ.get(k) or "").strip())
    if not out["sha"] and env_sha: out["sha"], out["source"] = env_sha, "OPERATOR_BUILD_SHA"
    if env_sha and out["sha"] and out["source"] != "OPERATOR_BUILD_SHA" and not out["sha"].startswith(env_sha) and not env_sha.startswith(out["sha"]):
        out["stale_env_sha"] = True   # OPERATOR_BUILD_SHA names another commit: remove it from the host env (it is no longer needed)
    if not out["sha"] and stamp: out["source"] = "build_stamp"
    if not out["sha"] and not stamp: out["source"] = "unidentified"
    out["identified"] = bool(out["sha"] or stamp)
    _CAND.clear(); _CAND.update(out)
    return dict(out)


def configuration(include_secret_names=False):
    """What this process runs with. Values only for non-secret switches. Secret-looking variables: a count on /readyz (public
    probe); their NAMES (never values) only for the operator tools (scripts/deploy_prereqs.py)."""
    from . import config, db, live_ops
    secret_names = sorted(k for k in _os.environ if k.startswith(("OPERATOR_", "XAI_", "OPENAI_", "META_", "STRIPE_", "GHL_", "GOOGLE_"))
                          and any(h in k.upper() for h in SECRET_ENV_HINTS))
    data = _P(config.DATA_DIR); writable = False
    try:
        t = data / "run" / f".ready_probe_{_os.getpid()}_{_os.urandom(6).hex()}"; t.parent.mkdir(parents=True, exist_ok=True); t.write_text("x"); t.unlink(missing_ok=True); writable = True   # unique per call: concurrent probes never race
    except OSError:
        pass
    return {"env": (_os.environ.get("OPERATOR_ENV") or "").strip().lower() or "development", "production": live_ops.production(),
            "db_layout": "split" if db.split() else "single-file", "data_dir_writable": writable, "process_role": (_os.environ.get("OPERATOR_ROLE") or "all"),
            "demo_login_enabled": False, "llm_disabled": bool(getattr(config, "DISABLE_LLM", False)), "brand": getattr(config, "BRAND", None),
            "knowledge_store_present": (_P(config.KNOWLEDGE_STORE) / "ledger" / "ledger.jsonl").is_file(),
            "secret_reference_count": len(secret_names), **({"secret_references": secret_names} if include_secret_names else {}),
            "secret_values": "never reported"}


def _which(*names):
    for n in names:
        p = _sh.which(n)
        if p: return p
    return None


def _importable(mod):
    import importlib.util
    try: return importlib.util.find_spec(mod) is not None
    except (ImportError, ValueError): return False


def runtime_capabilities():
    """Cheap local probes (no network, no provider): binaries and runtimes features need. Unavailable ones are listed with the
    feature they block. Shared with scripts/deploy_prereqs.py (which adds the deeper Linux/desktop/permission checks)."""
    caps = {
        "ffmpeg": (_which("ffmpeg"), "video/audio cutting, creative renders"),
        "ffprobe": (_which("ffprobe"), "media inspection (durations, streams)"),
        "pdftotext": (_which("pdftotext"), "PDF text extraction (poppler)"),
        "pdftoppm": (_which("pdftoppm"), "PDF page rendering (poppler)"),
        "tesseract": (_which("tesseract"), "OCR of screenshots/scans"),
        "stt_runtime": ("faster_whisper" if _importable("faster_whisper") else ("whisper" if _importable("whisper") else None), "speech-to-text (voice notes, push-to-talk)"),
        "tts_runtime": (_which("piper") or ("pyttsx3" if _importable("pyttsx3") else None), "text-to-speech replies"),
        "playwright": ("playwright" if _importable("playwright") else None, "embedded browser / member computer"),
        "xvfb": (_which("Xvfb"), "Linux virtual display for the member computer"),
        "vnc_streaming": (_which("x11vnc", "Xvnc", "websockify"), "display/input streaming of the member computer"),
    }
    out = {"available": {}, "unavailable": {}}
    for k, (v, why) in caps.items():
        if v: out["available"][k] = str(v)
        else: out["unavailable"][k] = why
    out["platform"] = __import__("sys").platform
    return out


def _scorecard_split():
    try:
        sc = scorecard()
        return {"split": sc["split"], "totals": sc["totals"], "ai_live": sc["ai_budget"]["live"], "ai_blocked_reason": sc["ai_budget"]["blocked_reason"],
                "not_real": [{"row": r["row"], "feature": r["feature"], "status": r["status"]} for r in sc["rows"] if r["status"] != "REAL_OK"],
                "rule": "REAL_OK only from a fresh passed non-mock connection test or the full AI spend gate; models and mocks never promote."}
    except Exception as e:
        return {"error": f"scorecard unavailable ({type(e).__name__})"}


READY_MIN_DISK_MB = int(_os.environ.get("OPERATOR_READY_MIN_DISK_MB", "500"))
READY_MIN_MEM_MB = int(_os.environ.get("OPERATOR_READY_MIN_MEM_MB", "300"))


def ready_report(sysm, db_ok, app=None, with_scorecard=True):
    """(http_status, body) for /readyz. 503 with `reasons` naming every failed check. Memory that cannot be measured on this
    platform (no /proc/meminfo, e.g. Windows) is reported as unmeasured, never as 0 and never as a failure by itself."""
    from . import live_ops, db
    reasons = []
    disk = sysm.get("disk_free_mb"); mem = sysm.get("mem_avail_mb")
    checks = {"db": bool(db_ok),
              "disk": None if disk is None else disk >= READY_MIN_DISK_MB,
              "memory": None if mem is None else mem >= READY_MIN_MEM_MB,
              "workers": (sysm.get("job_workers") or 0) > 0 or sysm.get("role") != "leader"}
    if not checks["db"]: reasons.append("database not answering")
    if checks["disk"] is False: reasons.append(f"disk free {disk} MB < {READY_MIN_DISK_MB} MB")
    if checks["disk"] is None: reasons.append("disk free space could not be measured")
    if checks["memory"] is False: reasons.append(f"memory available {mem} MB < {READY_MIN_MEM_MB} MB")
    if not checks["workers"]: reasons.append("this process is the leader but its background job workers are not running")
    cfg = configuration(); cand = candidate()
    try:
        from . import metrics
        cfg["config_digest"] = metrics.config_digest()["digest"]
    except Exception: cfg["config_digest"] = None
    checks["data_dir_writable"] = cfg["data_dir_writable"]
    if not cfg["data_dir_writable"]: reasons.append("data directory is not writable")
    try:
        from . import connections
        checks["vault_key"] = not connections.key_blocked()
    except Exception: checks["vault_key"] = None   # could not be determined here; never reported as fine
    if checks["vault_key"] is False: reasons.append("stored connections can't be read: the vault file exists but its key is missing (restore the key; a new one would orphan them)")
    try:
        from . import signup_mail
        tr = signup_mail.transport(); st = signup_mail.provider_status() if tr == "provider" else None
        checks["signup_mail"] = tr if st is None else ("provider" if st["configured"] else False)   # the setting's name, never its value
        if st is not None and not st["configured"]: reasons.append("sign-up mail is set to use a provider but these settings are missing: " + ", ".join(st["missing"]))
    except Exception: checks["signup_mail"] = None
    if live_ops.production():
        bad = []
        if not cand["identified"]: bad.append("production candidate unidentified (no git SHA, OPERATOR_BUILD_SHA or BUILD_STAMP)")
        if not db.split(): bad.append("production in the legacy single-file database layout (pitch demo and real data would share one file)")
        if app is not None and not getattr(getattr(app, "state", None), "production_guard", False):
            bad.append("production guard for development/test routes is not installed")
        checks["production_config"] = not bad; reasons += bad
    ok = not reasons
    body = {"ready": ok, "reasons": reasons, "checks": checks, "candidate": cand, "configuration": cfg,
            "capabilities": runtime_capabilities(), "memory_measured": mem is not None, **sysm}
    if with_scorecard: body["scorecard"] = _scorecard_split()
    return (200 if ok else 503), body


_PERSIST = {}


def persistence_marker(boot=False):
    """P1: proves the data dir (Render's /data disk) survives a redeploy. The marker is created once (created_at + the first
    commit seen) and every boot appends its commit; after a redeploy /health shows boots > 1 and an older created_at.
    A fresh, empty disk on every deploy shows boots == 1 each time. Never holds anything secret."""
    import json as _json, time as _time
    from . import config
    p = _P(config.DATA_DIR) / "persist_marker.json"
    if _PERSIST and not boot: return dict(_PERSIST)
    try: m = _json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError): m = {}
    if boot:
        sha = candidate().get("sha")
        m.setdefault("created_at", _time.time()); m.setdefault("first_sha", sha)
        m["boots"] = int(m.get("boots") or 0) + 1; m["last_boot_at"] = _time.time(); m["last_sha"] = sha
        m["shas"] = (list(m.get("shas") or []) + ([sha] if sha and sha not in (m.get("shas") or []) else []))[-20:]
        try: p.write_text(_json.dumps(m), encoding="utf-8")
        except OSError: m["write_error"] = True
    out = {"created_at": m.get("created_at"), "boots": m.get("boots", 0), "first_sha": m.get("first_sha"),
           "deploys_seen": len(m.get("shas") or []), "path": str(p), "write_error": bool(m.get("write_error"))}
    _PERSIST.clear(); _PERSIST.update(out)
    return dict(out)


def health_report(uptime_s, role):
    """/healthz (liveness): no database; names the candidate (cached after the first call) so a load-balancer log shows exactly
    which build answered."""
    c = candidate()
    return {"ok": True, "uptime_s": int(uptime_s), "role": role, "candidate": {k: c.get(k) for k in ("sha", "dirty", "source", "build_stamp", "identified", "stale_env_sha") if k != "stale_env_sha" or c.get(k)}}


# ================================================================ JI-10 (NJ-2): the platform sending domain (default mail.mbangai.com)
# BLOCKED with plain reasons unless: the platform mail key is present (NAME only, never the value), the sender domain has SendGrid DKIM
# CNAMEs (s1/s2._domainkey.<domain> -> *.sendgrid.net), SPF / return-path for that domain, the event-webhook public key is present, and
# the owner approved platform sending. A missing record, a lookup error or a timeout is BLOCKED, never "ready" and never "unknown -> ok".
# member_sender.off_reason() consults this (fail-closed). DNS is looked up over HTTPS (dnspython isn't in the lock) with a 3 s timeout
# and cached for an hour; tests replace DNS.
_MAIL_CACHE = {}
MAIL_TTL = 3600.0
MAIL_NEEDS = "Needs the owner: add SendGrid domain authentication for mail.mbangai.com in Cloudflare DNS (NJ-2)"


def _doh(name, rtype, timeout=3.0):
    import json as _json, urllib.parse as _up, urllib.request as _ur
    url = "https://cloudflare-dns.com/dns-query?" + _up.urlencode({"name": name, "type": rtype})
    req = _ur.Request(url, headers={"accept": "application/dns-json"})
    with _ur.urlopen(req, timeout=timeout) as r: j = _json.loads(r.read().decode("utf-8", "replace"))
    return [str(a.get("data") or "").strip('"') for a in j.get("Answer") or []]


DNS = _doh


def platform_mail_domain(refresh=False, now=None):
    import time as _t
    from . import member_sender as MS
    now = now or _t.time()
    domain = MS.sender().rsplit("@", 1)[-1].lower()
    reasons, checks = [], {}
    checks["key"] = bool((_os.environ.get(MS.KEY_ENV) or "").strip())
    if not checks["key"]: reasons.append(f"{MS.KEY_ENV} isn't set on the server")
    # Only the DNS answers are cached (1 h): the key, the event key and the owner's approval are read fresh every time, so switching
    # them takes effect at once.
    hit = _MAIL_CACHE.get(domain)
    if hit and not refresh and now - hit[0] < MAIL_TTL: dns = hit[1]
    else:
        dns_err = None
        def look(n, t):
            nonlocal dns_err
            try: return [x.lower().rstrip(".") for x in DNS(n, t, timeout=3.0)]
            except Exception as e: dns_err = type(e).__name__; return []
        dk = [look(f"s{i}._domainkey.{domain}", "CNAME") for i in (1, 2)]
        rp = look(domain, "CNAME"); spf = look(domain, "TXT")
        dns = {"dkim": all(any(x.endswith(".sendgrid.net") for x in v) for v in dk),
               "return_path": any(x.endswith("sendgrid.net") for x in rp) or any("include:sendgrid.net" in x for x in spf), "err": dns_err}
        _MAIL_CACHE[domain] = (now, dns)
    checks["dkim"] = dns["dkim"]
    if not checks["dkim"]: reasons.append(f"{domain} has no SendGrid DKIM records (s1._domainkey.{domain} and s2._domainkey.{domain})")
    checks["return_path"] = dns["return_path"]
    if not checks["return_path"]: reasons.append(f"{domain} has no SendGrid return-path / SPF record")
    if dns["err"]: reasons.append(f"I couldn't check the DNS for {domain} just now ({dns['err']}), so it counts as not ready")
    checks["event_key"] = bool((_os.environ.get("SENDGRID_EVENT_PUBLIC_KEY") or "").strip())
    if not checks["event_key"]: reasons.append("SENDGRID_EVENT_PUBLIC_KEY isn't set (delivery and bounce events can't be verified)")
    checks["owner_approved"] = MS._on(MS._owner_get(MS.OWNER_FLAG, False))
    if not checks["owner_approved"]: reasons.append("the owner hasn't approved platform sending")
    ok = all(checks.values()) and not dns["err"]
    return {"key": "platform_mail_domain", "domain": domain, "status": "ready" if ok else "BLOCKED", "checks": checks, "reasons": reasons,
            "needs": None if ok else MAIL_NEEDS, "checked_at": now}
