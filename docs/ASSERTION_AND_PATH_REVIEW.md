# Assertion and /workspace path review (A14)

Read-only reconciliation on branch `windows-local-setup`, 8 Nov 2026. Nothing was edited except this file; no test was changed, no path default was changed. Method: an AST scan of every `tests/*.py` (assert shapes, try/except around asserts, test bodies without assertions, skip/xfail marks) plus a textual grep, then each hit was read in context; a grep of `operator_ai/`, `scripts/` and `deploy/` for `/workspace` (and the `{LIVE_ROOT}` f-string defaults the grep cannot see), each hit read in context. `tests/test_release_prep.py -k store_path` was run read-only (2 passed) to confirm the ratchet list still matches.

## Summary

### 1. Assertions in `tests/`

| Class | Count | Meaning |
|---|---|---|
| A. cannot fail by construction | 4 | `>= 0` on a count/score/duration |
| B. status range accepts both success and refusal | 7 | the test does not decide which behaviour it claims; a neighbouring conjunct usually carries |
| C. test with no assertion | 3 | passes whenever nothing raises |
| D. implication whose absent branch always passes | 14 | `x is None or <check>` / `not r or <check>` where `None`/empty is the likely outcome |
| Acceptable implications (listed, no change proposed) | 8 | antecedent is exercised in the same test |
| Flagged by the scan and cleared on reading | 4 | false positives, recorded so they are not re-raised |
| `assert True` / `... or True` / `isinstance` as the only check / body is `pass` / `len(x) >= 0` | 0 | none remain |
| Unconditional `skip` / `xfail` | 0 | 31 `pytest.skip(...)` calls and 2 module `skipif` marks exist; every one is conditional on host state (binary, built bundle, corpus, venv, budget) |

Actionable total: **28** assertions in **22** files. Earlier passes (AGENT_LOG.md:66, BUILD_EVIDENCE_MATRIX row 57) replaced the `or True` at `test_video_ads.py:67` and listed six more; the A14 brief says nine were replaced. Today zero `or True` assertions remain (the only textual match, `test_scale1_kbstore.py:97`, is a monkeypatch stub), so that class is closed whatever the exact earlier count; the nine were not reconstructed individually (no git history was consulted, per the task rules). The class "asserts only on its own fixture input" has no automated detector; the flagged tests were read for it and none was found, but the rest of the 313 files were not read line by line for it.

### 2. `/workspace` defaults in `operator_ai/`, `scripts/`, `deploy/`

| Class | Count |
|---|---|
| (a) default that another host overrides via env (or a CLI flag, noted) | 41 |
| (b) hard-coded path with no override | 11 |
| (c) reference to the read-only corpus / GrowthOps data with no path opened (metadata string) | 1 |
| (d) comment, docstring, help text, or a literal used only for matching/redaction | 26 |
| not a filesystem path (HTTP route names) | 1 row covering 12 grep hits |
| deploy/ | 0 hits |

Rows classified a-d: **79** (38 in `operator_ai/`, 41 in `scripts/`). Of the 41 class-(a) defaults, **30** are read with `os.environ.get` in the module itself and are not known to `config.py` (`config.py` only owns `OPERATOR_KNOWLEDGE_STORE` and `OPERATOR_KS_KB_SRC`). **22** rows point at the authoritative teaching corpus (`/workspace/course`, `/workspace/sops`), the Grok Bot folders (`/workspace/refs/...`) or GrowthOps live data (`/workspace/growthops`, `/workspace/outreach_v4`, Skool log, DM pause flag): all are read-only sources that must stay untouched; every one of them is behind an env var (or a CLI flag in the two topnames ingest scripts) except `scripts/method_eval.py:43/45`, which open the raw originals directly with no override.

The earlier count of "23 legacy scripts" is the `LEGACY_SCRIPT_PATHS` ratchet in `tests/test_release_prep.py:433-437`. **All 23 are still on the list and still hit** (the ratchet test fails if any entry goes stale, and it passed today); a 24th script, `kb_youtube_mac_cron.sh`, mentions the path in a comment only. Within those 23 files there are 17 env/flag-overridable defaults, 10 hard-coded paths and 14 docstring/help/regex literals. `config.py` and `knowledge_store.py` still default to `/workspace/operator-ai/...` as the earlier report said; every such default has an env var, and the Windows runner and deploy set `OPERATOR_KNOWLEDGE_STORE`, which is the only one the app itself needs at run time.

## Table 1: assertions

### A. Cannot fail by construction

| file:line | assertion | proposed defect-sensitive replacement |
|---|---|---|
| tests/test_api_ops.py:313 | `assert a.post(P + f"/lifecycle/sequences/{e['seq_id']}/cancel", json={"why": "DEMO stop"}).json()["cancelled_steps"] >= 0` | A count is never negative. Pin it to the queued steps fetched at line 302: `== len([s for s in steps if s["status"] == "queued"])`, and re-read the steps afterwards to assert they are now `cancelled`. |
| tests/test_method_lab.py:255 | `assert c.post(B + "/copy-check", json={"text": "<two-sentence copy>"}).json()["score"] >= 0` | A score is never negative. Keep the response: `assert r.status_code == 200 and 0 <= r.json()["score"] <= 100` and assert the same copy with a guarantee claim scores lower (or lists the claim under its issues). |
| tests/test_release_prep.py:270 | `assert re.fullmatch(r"[0-9a-f]{64}", meta["sha256"]) and meta["bytes"] >= 0` | The sha check carries; `bytes >= 0` cannot fail. Replace the conjunct with `meta["bytes"] == (<staged dir> / rel).stat().st_size` (and `meta["sha256"]` == the file's real sha256). |
| tests/test_parity_v5.py:24 | `assert t["heard"] and t["answer"] and "[S" not in t["speak"] and t["timings"]["total_ms"] >= 0` | The first three conjuncts carry; `total_ms >= 0` cannot fail. Use `t["timings"]["total_ms"] > 0 and t["timings"]["total_ms"] >= max(<each stage timing>)`. |

### B. Status range accepts both success and refusal

| file:line | assertion | proposed defect-sensitive replacement |
|---|---|---|
| tests/test_flows.py:598 | `assert c1.post(f"/api/queue/{qid}/decide", json={"decision": "approved"}).status_code in (200, 403)   # a coach's tap never publishes` | Accepts both "refused" and "accepted". Line 599 (`active_version is None`) is the real check; pin this one to `== 403` and assert the queue row is still `pending`. |
| tests/test_buyer_isolation.py:207 | `assert o.status_code in (200, 400, 403), (...)` (every response in `outs`) | The leak regex on line 208 carries; the status set accepts any outcome. Pin per URL: `/api/review` `== 200` for a signed-in buyer and `/api/runs/{id}` `== 200`; keep the leak check. |
| tests/test_studio.py:69 | `assert r.status_code in (200, 400, 409) and (r.status_code != 200 or r.json()["status"] == "blocked_guardrail")` | A 400 or 409 passes with nothing checked. Pin to the one code the route returns and assert the row: `db.q("SELECT status FROM queue WHERE id=?", (first["queue_id"],), one=True)["status"] == "blocked_guardrail"` and no outbound action row exists. |
| tests/test_spend_guard.py:319 | `assert r2.status_code in (200, 403, 404, 409) and ad.get(live["id"])["daily_budget"] == new` | A replay that ran twice would also leave `daily_budget == new`. Pin the replay code (`== 409` or whatever decide() returns for a decided card) and assert exactly one executed action for `qid`: `len([x for x in actions.list(...) if x["queue_id"] == qid and x["status"] == "executed"]) == 1`. |
| tests/test_edge_cases.py:46 | `assert c.get("/api/me").status_code in (200, 401) and c.get(P + "/areas").status_code == 401           # signed out` | The `/areas == 401` conjunct carries; `/api/me in (200, 401)` cannot fail for any sane server. Use `c.get("/api/me").status_code == 401` or `.json().get("user") is None`. |
| tests/test_production_isolation.py:100 | `assert r.json().get("route_class") != "dev_only" and r.status_code in (200, 403)   # served by its handler (demo mode), not the guard` | The `route_class` check carries. Outside production the demo login is served, so pin `r.status_code == 200` and assert a session cookie/user is returned. |
| tests/test_web_preview.py:21 | `assert c.get("/preview/../operator_ai/app.py").status_code in (200, 404) and "FastAPI" not in c.get(...).text` | The body check carries, but a traversal must be refused, not served: pin `== 404` (fetch once, assert status and body on the same response). |

### C. No assertion

| file:line | test | proposed defect-sensitive replacement |
|---|---|---|
| tests/test_higgsfield_only.py:44 | `def test_net_layer_allows_normal_apis(): M.guard_url(...); M.guard_url(...); M.guard_url(...)` (no assert) | Passes whenever `guard_url` returns instead of raising, including if it silently returns a "blocked" value. Monkeypatch the transport under `net.request` and assert it is reached once per normal URL. |
| tests/test_higgsfield_only.py:54 | `def test_text_model_passes_guard(): M.guard_model("grok-4.20-0309-non-reasoning")` (no assert) | Mirror of line 50 for the allowed case: monkeypatch `llm._post`/transport and assert `llm.chat("s", "u")` reaches it with `config.LLM_MODEL` set to the text model. |
| tests/test_lock_interprocess.py:67 | `def test_same_process_relock_is_a_noop_and_unlock_releases(lockfile): fcntl.flock(...)x5` (no assert) | Only proves the calls do not raise. While held: `assert _line(_child("nb", 0, lockfile))["got"] is False`; after `LOCK_UN`: `assert _line(_child("nb", 0, lockfile))["got"] is True`. |

### D. Implication whose absent branch always passes

| file:line | assertion | proposed defect-sensitive replacement |
|---|---|---|
| tests/test_fix6.py:82 | `assert t2 is None or t2 == "Old Title"` | Pin the branch: `assert t2 == "Old Title"` (the row must still exist after the no-op update). |
| tests/test_fix6.py:316 | `assert not r or r[0]["calls"][0]["tool"] != "email_sequence"` | Passes when the planner returns nothing. Assert a plan exists and name the tool it must pick, or assert `r is None` if "no plan" is the claim. |
| tests/test_fix6.py:329 | `assert not r or r[0]["calls"][0]["tool"] != "webinar_run"` | Same as line 316: pin `r` and the expected tool. |
| tests/test_method_lab.py:121 | `assert not r or r[0]["calls"][0]["tool"] not in ("ad_check", "insights"), t` | Pin: `assert r and r[0]["calls"][0]["tool"] == <expected tool>` per prompt `t`. |
| tests/test_video_ads_chat.py:56 | `assert agent._attachment_plan(T("cut this into ads", atts=aud)) is None or ...[0]["calls"][0]["tool"] != "video_ads"` | Call once, keep the result, and pin: `assert plan is None` (an audio attachment never routes to video_ads) or pin the tool it does route to. |
| tests/test_video_ads_chat.py:62 | `assert AP.fast_plan("Launch the A/B hook test", 1, OWNER) is None or ...["tool"] != "video_ads_launch"` | Call once and pin the branch, as above. |
| tests/test_exec_social.py:92 | `assert AP.fast_plan("What should I post on Instagram ...", 1, OWNER) is None or ...` | Pin whether the fast planner answers this prompt; if it must, assert the tool; if it must not, `assert ... is None`. |
| tests/test_domains_agent.py:18 | `assert not da.candidates("MBang Haynes", "Fladlien", "Devin") or all(not da.PROTECTED.search(x) for x in da.candidates(...))` | `cands = da.candidates(...); assert cands and all(not da.PROTECTED.search(x) for x in cands)` (an empty list currently passes). |
| tests/test_growth_systems_t215.py:140 | `assert not G.latest() or "no-show" not in (G.latest()["trigger"] or "")` | The system was created above, so `latest()` must exist: `g = G.latest(); assert g and "no-show" not in (g["trigger"] or "")`. |
| tests/test_integration_hooks.py:89 | `assert st is None or set(st) == {"gen", "account"}` | `assert st is not None and set(st) == {"gen", "account"}` once the hook has run. |
| tests/test_followup_lifecycle.py:160 | `assert LF.state(fresh) is None or LF.state(fresh)["status"] == "open"` | Decide what a fresh lead has (no row, or an open row) and assert exactly that. |
| tests/test_followup_lifecycle.py:192 | `assert LF.state(a) is None or b == a and LF.state(b) is None` | Split into two plain assertions: `LF.state(a) is None` and whatever the second clause is meant to claim. |
| tests/test_content_engine.py:89 | `assert not db.q("SELECT name FROM sqlite_master WHERE name='ex_social_queue'") or ...` | Create the table in the fixture (or call the code path that does) and assert on its rows; a missing table currently passes. |
| tests/test_creative_cut.py:58 | `assert est["credits_per_job"] is None or est["credits_total"] == round(est["credits_per_job"] * 3, 2)` | Two cases: with a configured price `assert est["credits_per_job"] and est["credits_total"] == round(...)`; with none `assert est["credits_total"] is None`. |

### Acceptable implications (no change proposed)

| file:line | assertion |
|---|---|
| tests/test_audit_fixes2.py:78 | `assert not db.is_tenant_db() or "/tenants/" in str(db.path())` |
| tests/test_browser_service.py:108 | `assert p is None or "169.254" not in p["final_url"]` |
| tests/test_buyer_isolation.py:94 | `assert r.status_code == 401 or not r.json().get("user")` |
| tests/test_goal_scenarios.py:225 | `assert not TE.claims_unevidenced(e["summary"]) or e["kind"] == "outcome_verified"` |
| tests/test_task_events.py:189 | `assert not te.claims_unevidenced(e["summary"]) or e["kind"] == "outcome_verified", e` |
| tests/test_meaning_stream.py:56 | `assert not re.search(r"\bpeople who opted out\b", piece) or "do not contact" in piece` |
| tests/test_prospect_evidence.py:98-99 | `assert x["source_limitation"] in pf.LIMITATIONS or x["source_limitation"] is None` |
| tests/test_production_isolation.py:135 | `assert not (tmp_path / "d" / "demo.db").exists() or sqlite3.connect(...)...` |

### Flagged by the scan, cleared on reading

| file:line | what the scan saw | why it is fine |
|---|---|---|
| tests/test_flows.py:434-435 | `try: assert COUNT(ghl_contacts) == 0` / `except Exception as ex: assert "no such table" in str(ex)` | Not a swallow: a non-zero count raises AssertionError whose text lacks "no such table", so the handler's assert fails the test. |
| tests/test_hardening3.py:112, :150 | wrapper tests with no assert of their own | They pause the job workers and delegate to `_reaped_case()` / `_recovery_case()`, which hold the assertions. |
| tests/test_readiness_candidate.py:134 | `assert r.status_code in (200, 503) and ...` | Line 135 ties the code to the body: `(r.status_code == 200) == (b["reasons"] == [])`. |
| tests/test_scale1_kbstore.py:97 | `lambda *a, **k: asked.append(1) or True` | A monkeypatch stub, not an assertion; the test asserts on `asked` afterwards. |

Also reviewed and left out: the 12 `status_code in (401, 403, 404)`-style asserts (test_api_exec:52, test_attribution_v1:107, test_build1:72, test_buyer_isolation:70/73, test_demo_split:111, test_owner_command:32, test_owner_command_truth:43, test_provenance:72, test_tenant_isolation_matrix:130/133, test_usage_metering:88/89, test_viktor_office:24). Every member of those sets is a refusal, so a 200 fails them; they are loose about *which* refusal, not about whether access was refused.

### Unconditionally skipped or xfailed tests

None. Every `pytest.skip` in `tests/` sits under an `if` on host state, and the only `pytestmark` skips (`test_fix7_ad_stats.py:8`, `test_fix7_competitor.py:7`) are `skipif(not os.path.exists(PY))` on the member-computer venv. No `xfail` marks exist.

## Table 2: `/workspace` hits

Classes: (a) env/flag-overridable default, (b) hard-coded with no override, (c) read-only corpus/GrowthOps reference that opens nothing, (d) comment/docstring/help text/matching literal, n/a = route name. "config.py" says whether `operator_ai/config.py` owns the override. "read-only source" marks rows whose default points at the teaching corpus, the Grok Bot folders or GrowthOps live data.

| file:line | snippet | class | override | config.py | read-only source | note |
|---|---|---|---|---|---|---|
| operator_ai/config.py:32 | `KNOWLEDGE_STORE = Path(_env("OPERATOR_KNOWLEDGE_STORE", "/workspace/operator-ai/data/knowledge_store"))` | a | OPERATOR_KNOWLEDGE_STORE | yes (this is config.py; blank treated as unset) |  | Set by deploy/.env.template:25, docker-compose.yml:16/45, Dockerfile:13 and scripts/run_local_windows.ps1. TRANSCRIPTS_DIR/SOPS_DIR/COURSE_DIR/METHOD_FILE (lines 35-38) derive from it and each has its own env. |
| operator_ai/config.py:40 | comment: `never in /workspace/course or /sops` | d |  |  |  |  |
| operator_ai/config.py:42 | `KB_STORE_SOURCE = Path(_env("OPERATOR_KS_KB_SRC", "/workspace/operator-ai/data/kb"))` | a | OPERATOR_KS_KB_SRC | yes |  | Store sync side only (what the store ingests from); not set by deploy or the Windows runner, so `knowledge_store sync` off the box needs it. Duplicates knowledge_store.py:52. |
| operator_ai/knowledge_store.py:4 | docstring: `see /workspace/launch-e2e/KNOWLEDGE_STORE.md` | d |  |  |  | Evidence doc lives outside the repo. |
| operator_ai/knowledge_store.py:21 | `LIVE_ROOT = "/workspace/operator-ai"` | b |  | no |  | No override of its own; feeds the defaults at 22, 51, 52, 57 (each of which has its own env). Low risk: a repo-relative default (`Path(__file__).parents[1]`) would make the derived defaults valid on any host. |
| operator_ai/knowledge_store.py:22 | `ROOT = Path(os.environ.get("OPERATOR_KNOWLEDGE_STORE", f"{LIVE_ROOT}/data/knowledge_store"))` | a | OPERATOR_KNOWLEDGE_STORE | no (reads os.environ directly: a blank `KEY=` is NOT treated as unset, unlike config._env) |  | Same env as config.py:32 but a different fallback rule; `test_knowledge_store::test_production_defaults_read_from_store_view` probes this default and is Windows-excluded for that reason. |
| operator_ai/knowledge_store.py:49 | `_src("OPERATOR_KS_COURSE_SRC", "/workspace/course")` | a | OPERATOR_KS_COURSE_SRC | no | yes: authoritative teaching corpus (read-only; sync reads it, the app never does) | Default only matters when running `knowledge_store sync` off the box. |
| operator_ai/knowledge_store.py:50 | `_src("OPERATOR_KS_SOPS_SRC", "/workspace/sops")` | a | OPERATOR_KS_SOPS_SRC | no | yes: SOP corpus (read-only) |  |
| operator_ai/knowledge_store.py:51 (derived) | `_src("OPERATOR_KS_METHOD_SRC", f"{LIVE_ROOT}/operator_ai/method_data")` | a | OPERATOR_KS_METHOD_SRC | no |  | Not caught by a literal grep; the file is in this repo, so a repo-relative default would be exact. |
| operator_ai/knowledge_store.py:52 (derived) | `_src("OPERATOR_KS_KB_SRC", f"{LIVE_ROOT}/data/kb")` | a | OPERATOR_KS_KB_SRC | yes (config.py:42 reads the same env) |  |  |
| operator_ai/knowledge_store.py:54 | `_src("OPERATOR_KS_REFS_SRC", "/workspace/refs")` | a | OPERATOR_KS_REFS_SRC | no | yes: Kajabi/mbang_all raw originals written by Grok Bot (read-only) |  |
| operator_ai/knowledge_store.py:56 | `HAYNES_SRC = _src("OPERATOR_KS_HAYNES_SRC", "/workspace/haynes")` | a | OPERATOR_KS_HAYNES_SRC | no | yes: third-party crawl (read-only) |  |
| operator_ai/knowledge_store.py:57 (derived) | `LEGACY_SRC = _src("OPERATOR_KS_LEGACY_SRC", f"{LIVE_ROOT}/data/knowledge_dataset")` | a | OPERATOR_KS_LEGACY_SRC | no |  | Legacy dataset import only. |
| operator_ai/knowledge_store.py:891 | `tempfile.mkdtemp(prefix="ks_restore_", dir=os.environ.get("OPERATOR_KS_TMP", "/workspace/tmp"))` | a | OPERATOR_KS_TMP | no |  | Gap inside (a): `mkdtemp` raises on any host without `/workspace/tmp` unless `keep=` or the env is given; `tempfile.gettempdir()` would be a safe default. |
| operator_ai/knowledge_store.py:978 | `return m.group(1) if m else s.replace("/workspace/", "")` | d |  |  |  | Literal used to shorten a citation path, not a path the process opens. |
| operator_ai/agent.py:72 | `re.compile(r"(?:/workspace/)?\b(?:course/)?(?:transcripts\|sops)/[\w./-]+")` -> "built-in guide" | d |  |  |  | Redaction regex (leak guard); must keep the literal. |
| operator_ai/attribution.py:274 | `r"/workspace/[\w./-]*"` in `_ban_rx()` | d |  |  |  | Leak-guard regex; must keep the literal. |
| operator_ai/agentpc/sbin/apc_run.py:12 | docstring: sandbox mounts `no /workspace, /home, ...` | d |  |  |  | States the member-computer sandbox cannot see the box's /workspace; good. |
| operator_ai/beyond.py:132 | `STRATEGY_DIR = lambda: Path(os.environ.get("OPERATOR_LIVE_STRATEGY_DIR", "/workspace/strategy"))` | a | OPERATOR_LIVE_STRATEGY_DIR | no | owner strategy folder (owner-only, read-only) | Not set by deploy or Windows: `strategy_docs()` sees a missing dir and the owner view shows nothing. |
| operator_ai/call_review.py:19 | `WHISPER_PY = os.environ.get("WHISPER_PY", "/workspace/editor2/.venv/bin/python")` | a | WHISPER_PY | no |  | Box-specific venv; off the box the transcription path is simply unavailable. |
| operator_ai/voice_agent.py:23-24 | `WHISPER_PY = os.environ.get("WHISPER_PY") or next((c for c in ("/workspace/editor2/.venv/bin/python", "/workspace/.venv_whisper/bin/python", "/workspace/.whisper_venv/bin/python", "/workspace/.venv-whisper/bin/python") if os.path.exists(c)), "/workspace/editor2/.venv/bin/python")` | a | WHISPER_PY | no |  | Env wins, but the four probed fallbacks are box layout baked into app code (b-flavoured). One documented env default would do. |
| operator_ai/funnel_qa.py:1 | docstring: `/workspace/launch-e2e/funnelpro/STANDARDS.md` | d |  |  |  | Evidence doc outside the repo. |
| operator_ai/kb_sources.py:33 | comment: `/workspace/refs/mbang_all/ (read-only, written by Grok Bot)` | d |  |  |  |  |
| operator_ai/kb_sources.py:37 | `urls=["file:///workspace/refs/mbang_all/"]` (owner_notes corpus) | c |  |  | yes: provenance URL for the read-only owner folder | Metadata string only (explicitly allowed by test_knowledge_store.ALLOW_LITERALS); nothing opens it. |
| operator_ai/live_data.py:4-8 | docstring listing the five live files under /workspace | d |  |  |  |  |
| operator_ai/live_data.py:21 | `TRACKER = lambda: _p("OPERATOR_LIVE_TRACKER", "/workspace/growthops/data/lead_tracker.csv")` | a | OPERATOR_LIVE_TRACKER | no | yes: GrowthOps lead tracker, real people's data, owner-only, read-only | Client tenants get `/nonexistent/owner-only` regardless of env. Not set by deploy/Windows -> outreach views read as empty. |
| operator_ai/live_data.py:22 | `SEND_LOG = lambda: _p("OPERATOR_LIVE_SEND_LOG", "/workspace/outreach_v4/send_log.csv")` | a | OPERATOR_LIVE_SEND_LOG | no | yes: outreach_v4 send log (read-only) |  |
| operator_ai/live_data.py:23 | `DOSSIERS = lambda: _p("OPERATOR_LIVE_DOSSIERS", "/workspace/outreach_v4/dossiers")` | a | OPERATOR_LIVE_DOSSIERS | no | yes: outreach_v4 dossiers (fit score only is read) |  |
| operator_ai/live_data.py:24 | `SKOOL = lambda: _p("OPERATOR_LIVE_SKOOL", "/workspace/skool_level_log.csv")` | a | OPERATOR_LIVE_SKOOL | no | yes: community metrics (read-only) |  |
| operator_ai/live_data.py:25 | `PAUSE = lambda: _p("OPERATOR_LIVE_PAUSE", "/workspace/DM_PAUSE.flag")` | a | OPERATOR_LIVE_PAUSE | no | yes: GrowthOps pause flag (presence only) |  |
| operator_ai/live_data.py:89 | `ACCOUNTS = lambda: _p("OPERATOR_LIVE_ACCOUNTS", "/workspace/outreach_v4/accounts.json")` | a | OPERATOR_LIVE_ACCOUNTS | no | yes: outreach_v4 (read-only) |  |
| operator_ai/live_data.py:90 | `ASSIGN = lambda: _p("OPERATOR_LIVE_ASSIGN", "/workspace/outreach_v4/prospect_assignment.csv")` | a | OPERATOR_LIVE_ASSIGN | no | yes: outreach_v4 (read-only) |  |
| operator_ai/live_guard.py:30 | `roots = [os.environ.get("OPERATOR_LIVE_ROOT", "/workspace/operator-ai") + "/data"]` | a | OPERATOR_LIVE_ROOT (+ OPERATOR_LIVE_DATA_DIRS) | no |  | Safety guard that refuses writes into the live data dir from a staging process. Off the box the default root does not exist, so the guard protects nothing unless OPERATOR_LIVE_ROOT is set to the real data dir. |
| operator_ai/live_ops.py:13 | `Path(os.environ.get("OPERATOR_LIVE_STRATEGY", "/workspace/strategy/offer_and_bio_2026-10-18.md"))` | a | OPERATOR_LIVE_STRATEGY | no | owner strategy doc (owner-only, read-only) | Client tenants get `/nonexistent/owner-only`. |
| operator_ai/mbang_method.py:3 | docstring: `/workspace/course/transcripts or /workspace/sops` | d |  |  |  |  |
| operator_ai/vslfunnel.py:18 | docstring: `Spec: /workspace/launch-e2e/vslfunnel/SPEC.md` | d |  |  |  | Spec lives outside the repo. |
| operator_ai/youtube_mac.py:3 | docstring: tarballs land in `/workspace/refs/youtube_mac/` | d |  |  |  |  |
| operator_ai/youtube_mac.py:23 | `SRC_DIR = Path(os.environ.get("OPERATOR_YT_MAC_DIR", "/workspace/refs/youtube_mac"))` | a | OPERATOR_YT_MAC_DIR | no | yes: Mac caption-tarball drop folder (read-only to us) |  |
| operator_ai/api_office.py:124,126,128; api_usage.py:56,62,82; api_v5.py:189,194,197,202,206; app.py:107 | route paths `/workspace-data...`, `/api/owner/workspaces...`, `/api/workspace...` | n/a |  |  |  | 12 grep hits that are HTTP route names (the product's workspace concept), not filesystem paths. Listed so the raw grep count reconciles. |
| scripts/build_method.py:2 | docstring: originals in `/workspace/course`, `/workspace/sops` are never read here | d |  |  |  |  |
| scripts/build_method.py:8 | `VIEW = os.environ.get("OPERATOR_KNOWLEDGE_STORE", "/workspace/operator-ai/data/knowledge_store") + "/views/current"` | a | OPERATOR_KNOWLEDGE_STORE (then MBANG_COURSE_DIR / MBANG_SOPS_DIR) | same env name as config.py, read directly |  | Reads the store view, as the datacenter rule requires. |
| scripts/buyer_click.py:10 | `LEAK = re.compile(r"...\|/workspace/course\|transcripts/\|OWNERONLY", re.I)` | d |  |  |  | Leak-guard regex in a QA script; keep the literal. |
| scripts/capmap_seed.py:3 | usage docstring: `python scripts/capmap_seed.py /workspace/launch-e2e/capmap/inventory.json` | d |  |  |  | Positional argument example, no default in code. |
| scripts/cycle_e2e.py:27 | `sys.path.insert(0, "/workspace/operator-ai")` | b |  | no |  | Hard-coded import root; `str(Path(__file__).resolve().parents[1])` is the drop-in fix. Script is a box-only E2E driver. |
| scripts/export_clean.sh:9 | `DST=${EXPORT_DST:-/workspace/operator-ai-push}; TOOLS=${SCAN_TOOLS:-/home/box/tools/scan}` | a | EXPORT_DST (and SCAN_TOOLS) | n/a (shell) |  |  |
| scripts/health_until_0930.sh:3 | `LOG=/workspace/strategy/MBANG_PITCH/health_log.txt` | b |  | n/a (shell) |  | One-off box cron script (also hard-codes an ngrok hostname); not runnable anywhere else. |
| scripts/health_until_0930.sh:8 | `/workspace/operator-ai/scripts/ensure_running.sh` | b |  | n/a (shell) |  | Same script; absolute path to a sibling script instead of `$(dirname "$0")`. |
| scripts/kb_altcopy_job.sh:6 | `WPY="${WHISPER_PY:-/workspace/.venv_whisper/bin/python}"` | a | WHISPER_PY | n/a (shell) |  | Logs and exits 1 if the venv is missing. |
| scripts/kb_guest_job.sh:7 | `WPY="${WHISPER_PY:-/workspace/.venv_whisper/bin/python}"` | a | WHISPER_PY | n/a (shell) |  |  |
| scripts/kb_guest_job.sh:8 | `[ -x "$WPY" ] \|\| WPY=/workspace/.whisper_venv/bin/python` | b |  | n/a (shell) |  | Second fallback is hard-coded and bypasses the env value when the first path is missing. |
| scripts/kb_ingest_hormozi_feed.py:3 | usage docstring: `--feed /workspace/topnames_feeds/hormozi.json` | d |  |  |  |  |
| scripts/kb_ingest_hormozi_feed.py:46 | `ap.add_argument("--feed", default="/workspace/topnames_feeds/hormozi.json")` | a | CLI flag `--feed` (no env var) | no | yes: third-party feed folder (read-only) | Override is a flag, not an env var; fine for a one-off ingest script. |
| scripts/kb_ingest_kajabi.py:3,12,13 | docstring: source `/workspace/refs/mbang_kajabi/`, dedup against `/workspace/sops` and `/workspace/course` | d |  |  |  |  |
| scripts/kb_ingest_kajabi.py:22 | `SRC = Path(os.environ.get("OPERATOR_KAJABI_DIR", "/workspace/refs/mbang_kajabi"))` | a | OPERATOR_KAJABI_DIR | no | yes: Kajabi raw folder written by Grok Bot (read-only; the portal is never touched) |  |
| scripts/kb_ingest_kajabi.py:171 | `note="same Google Doc already indexed from /workspace/sops"` | d |  |  |  | Message text written into the ingest report, not a path that is opened. |
| scripts/kb_ingest_mbang_all.py:1,5,11,13 | docstring: `/workspace/refs/mbang_all/`, `/workspace/course/rulebook.md`, `/workspace/sops` | d |  |  |  |  |
| scripts/kb_ingest_mbang_all.py:20 | `SRC = Path(os.environ.get("OPERATOR_MBANG_ALL_DIR", "/workspace/refs/mbang_all"))` | a | OPERATOR_MBANG_ALL_DIR | no | yes: owner notes folder written by Grok Bot (read-only) |  |
| scripts/kb_ingest_mbang_all.py:23 | `KAJABI_SUMMARY = Path(os.environ.get("OPERATOR_KAJABI_SUMMARY", "/workspace/refs/mbang_kajabi/reports/FINAL_SUMMARY.md"))` | a | OPERATOR_KAJABI_SUMMARY | no | yes: Kajabi report (read-only) | `tests/test_content_policy.py:211` skips when it is absent. |
| scripts/kb_podcast_job.sh:7 | `WPY="${WHISPER_PY:-/workspace/editor2/.venv/bin/python}"` | a | WHISPER_PY | n/a (shell) |  |  |
| scripts/kb_rebuild_now.sh:3 | `cd /workspace/operator-ai` | b |  | n/a (shell) |  | One-off rebuild script; `cd "$(dirname "$0")/.."` as the sibling scripts do. |
| scripts/kb_topnames_queue.py:3 | usage docstring: `--feeds /workspace/topnames_feeds` | d |  |  |  |  |
| scripts/kb_topnames_queue.py:57 | `ap.add_argument("--feeds", default="/workspace/topnames_feeds")` | a | CLI flag `--feeds` (no env var) | no | yes: third-party feed folder (read-only) |  |
| scripts/kb_youtube_mac_cron.sh:3 | comment: the Mac routine drops tarballs into `/workspace/refs/youtube_mac/` | d |  |  |  | Comment only, so it is not in the ratchet list; the code path comes from youtube_mac.py (OPERATOR_YT_MAC_DIR). |
| scripts/knowledge_dataset.py:10-11 | docstring: `/workspace/course/transcripts`, `/workspace/sops` | d |  |  |  |  |
| scripts/knowledge_dataset.py:21 | `REPO = HERE.parents[1] if (HERE.parents[1] / "operator_ai").is_dir() else Path("/workspace/operator-ai")` | b |  | no |  | Checkout-relative first, box path only as a fallback; harmless in practice. Legacy dataset tool superseded by knowledge_store (LEGACY_SRC). |
| scripts/knowledge_dataset.py:22 | `ROOT = Path(os.environ.get("KD_ROOT", "/workspace/operator-ai/data/knowledge_dataset"))` | a | KD_ROOT | no |  |  |
| scripts/knowledge_dataset.py:24 | `"transcripts": Path(os.environ.get("KD_TRANSCRIPTS", "/workspace/course/transcripts"))` | a | KD_TRANSCRIPTS | no | yes: teaching corpus (read-only) |  |
| scripts/knowledge_dataset.py:25 | `"sops": Path(os.environ.get("KD_SOPS", "/workspace/sops"))` | a | KD_SOPS | no | yes: SOP corpus (read-only) |  |
| scripts/load_1k.py:8 | usage docstring: `OPERATOR_DATA_DIR=/workspace/w6-data` | d |  |  |  | Example invocation; the script itself takes OPERATOR_URL/OPERATOR_DATA_DIR from env. |
| scripts/load_launch.py:4 | usage docstring: `OPERATOR_DATA_DIR=/workspace/launch-stage-data` | d |  |  |  | As above. |
| scripts/mbang_shots.py:26 | `main(sys.argv[1], sys.argv[2] if len(sys.argv) > 2 else "/workspace/strategy/MBANG_PITCH/redesign")` | a | positional argv[2] (no env var) | no |  | Screenshot output folder for the pitch; CLI-overridable. |
| scripts/method_eval.py:17 | `VIEW = os.environ.get("OPERATOR_KNOWLEDGE_STORE", "/workspace/operator-ai/data/knowledge_store") + "/views/current"` | a | OPERATOR_KNOWLEDGE_STORE | same env name as config.py, read directly |  |  |
| scripts/method_eval.py:43 | `if f.startswith("sops/"): return os.path.exists("/workspace/" + f)` | b |  | no | yes: checks the raw SOP originals, not the store view | Hard-coded and inconsistent with line 44 (which uses VIEW). Off the box every `sops/` cite is reported missing. Fix: `os.path.exists(VIEW + "/" + f)`. |
| scripts/method_eval.py:45 | `if f.startswith("course/"): return os.path.exists("/workspace/" + f)` | b |  | no | yes: raw course originals | Same as line 43; `course/` cites are reported missing off the box. |
| scripts/method_src.py:3 | docstring: `file under /workspace/course or /workspace/sops` | d |  |  |  | Docstring, but counted by the ratchet because only `#` lines are skipped. |
| scripts/public_prod.sh:11 | `URL_MD=/workspace/strategy/MBANG_PITCH/PUBLIC_DEMO_URL.md` | b |  | n/a (shell) |  | Box-only public-tunnel script (also `/home/box/tools/tunnels`). The other paths in it are `$ROOT`-relative. |
| scripts/public_prod.sh:66 | echo text: ``password in `/workspace/operator-ai/data/live_owner_password.txt` `` | d |  |  |  | Printed help text. Stale: the real file is `$ROOT/data/live_owner_password.txt` (line 12), so the message is wrong on any other checkout path. |
| scripts/voice_mine.py:17 | `glob.glob(os.environ.get("OPERATOR_KNOWLEDGE_STORE", "/workspace/operator-ai/data/knowledge_store") + "/views/current" + "/course/transcripts/*.txt")` | a | OPERATOR_KNOWLEDGE_STORE | same env name as config.py, read directly |  |  |
| scripts/voice_mine.py:45 | same expression as line 17 | a | OPERATOR_KNOWLEDGE_STORE | same |  |  |
| scripts/webinar_e2e.py:20 | `json.load(open(f"/workspace/webinar-stage-data/webinars/{eid}/people.json"))` | b |  | no |  | Staging E2E driver reading the staging data dir directly; should take OPERATOR_DATA_DIR (the server's) instead. |
| deploy/ (all files) | no filesystem `/workspace` hit | none |  |  |  | Only the product word `workspace` in .env.template:43 and README.md:26/81. `tests/test_release_prep.py::test_no_hardcoded_store_paths_in_deploy_and_release_scripts` and `::test_scripts_store_path_ratchet` both pass here (run read-only today). |

## Five most important findings

1. `scripts/method_eval.py:43` and `:45` are the only places that open the raw teaching corpus (`/workspace/sops/...`, `/workspace/course/...`) directly and with no override, bypassing the store view that line 44 and the rest of the datacenter-v1 code use. Off the box every `sops/` and `course/` cite is reported missing, so the method eval cannot be trusted on Windows until it reads `VIEW + "/" + f`.
2. `operator_ai/live_guard.py:30` is a safety guard (refuse writes into live data from staging) whose default root `/workspace/operator-ai/data` does not exist on any other host, so the guard is inert unless `OPERATOR_LIVE_ROOT` is set; neither `deploy/` nor `scripts/run_local_windows.ps1` sets it.
3. `operator_ai/knowledge_store.py:22` reads `OPERATOR_KNOWLEDGE_STORE` with `os.environ.get`, while `config.py:32` reads the same variable through `_env` (blank = unset). A `.env` carrying `OPERATOR_KNOWLEDGE_STORE=` would give the app one store path and the store module another. `knowledge_store.py:891` has the same shape with `/workspace/tmp`: `mkdtemp` fails on any host without that directory unless `OPERATOR_KS_TMP` or `keep=` is passed.
4. Three tests pass with no assertion at all (`test_higgsfield_only.py:44`, `:54`, `test_lock_interprocess.py:67`); two of them are the "allowed" half of the Higgsfield-only provider guard, so a guard that silently stopped raising would still be reported green on that half.
5. Seven asserts accept both success and refusal (`in (200, 403)` and similar). The ones that matter for safety claims are `test_flows.py:598` ("a coach's tap never publishes": the status set accepts the publish; only the next line catches it), `test_studio.py:69` (a 400/409 passes with the guardrail row unchecked) and `test_spend_guard.py:319` (a replayed approval that ran twice would still leave `daily_budget == new`, so the replay-idempotence claim is not actually tested by that line).
