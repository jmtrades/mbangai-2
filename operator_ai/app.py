"""MBang AI web app (FastAPI; internal package name operator_ai). Own port (8850), own data dir. No sends: messages are drafts; external-system writes go through
the action gate (mock adapters by default; real Meta mode is hard-off and allowlist-empty)."""
from . import plurals as _pl
import asyncio, json, os, socket, threading, time
from pathlib import Path
from fastapi import FastAPI, HTTPException, Body, Depends, Request, Response
from fastapi.responses import HTMLResponse, JSONResponse
from . import config, db, index, corpus, llm, guardrails, seed, auth, jobs, pipeline, actions, settings, evaluation
from . import validate as V
from .runtime import launch as _launch, scrub, scrub_ref
from .member_surface import rebuilt as _rebuilt   # a rewritten answer keeps every header, repeated Set-Cookie lines included

def ai_budget():
    """Approved AI token budget (settings.ai_token_budget, default 0 = no AI spend approved). Not editable via /api/settings."""
    try: return int(settings.get("ai_token_budget", 0) or 0)
    except (TypeError, ValueError): return 0
launch = _launch   # the AI budget gate itself lives in llm._off(): with budget 0 no thread can reach xAI
from .agents import coach, reviewer, sales, onboarding, accountability, fulfilment, ads_ops, webinar_ops
from .adapters import ads as ads_mod
from .rubrics import RUBRICS

from contextlib import asynccontextmanager


async def _boot_io(work):
    # Keep the container's liveness socket responsive during schema, index and disk work.
    # A thread cannot be cancelled halfway through migration. Join it before shutdown.
    task = asyncio.create_task(asyncio.to_thread(work))
    try:
        return await asyncio.shield(task)
    except asyncio.CancelledError:
        await task
        raise


@asynccontextmanager
async def lifespan(application):
    from . import request_log
    try:
        await _boot_io(_start)
        _browser_api.start_internal_listener(application)
        await _threads()
        request_log.start_buffer()
        yield
    finally:
        _stop_background()
        await asyncio.to_thread(request_log.stop_buffer)


from . import workspace_limits
app = FastAPI(title=config.BRAND, lifespan=lifespan, dependencies=[Depends(workspace_limits.guard)])
STATIC = Path(__file__).parent / "static"
STATE = {"started": time.time(), "embeddings": "loading"}

def _stop_background():
    """Linux review of b789e869, item 8: when the app goes down, its background work goes down with it. The timer loops end at their
    next wake (operator_ai/shutdown.py), live chat turns halt at their next step (what they wrote is kept; marked stopped) and the job
    workers stop taking jobs. Nothing new calls out from this process after this."""
    from . import shutdown as _sd
    _sd.request()
    try: jobs.stop()
    except Exception: pass

def _start():
    from . import shutdown as _sd0; _sd0.reset()   # a start after a stop in the same process: the loops below may run again
    # The demo seed (fictional students, leads, staff, ads, calls) only ever writes to the demo database; the real owner's
    # database gets the schema and the shared, locked workers, never demo rows (db.py, 21 Oct 21:07 order).
    from . import leader as _leader0, live_ops as _lo0
    with db.use(db.DEMO_DB):
        db.init()
        if _lo0.production() or __import__("operator_ai.public_edge", fromlist=["x"]).public_host(): pass   # launch v2 CP-01: no pitch demo on the public host either; section 17: production never seeds the fictional pitch demo (seed, story cache, 2,000-student load cohort)
        elif _leader0.try_acquire() or __import__("os").environ.get("OPERATOR_LEADER", "auto") == "off":   # demo seeding: leader only
            seed.seed()
            if settings.get("demo_story"):
                from . import demo_story; demo_story.drop_demo_cache(force=False)   # a cached demo digest from before the reset shows the old cohort
            if not settings.get("demo_story"): pipeline.seed_scale()   # once the demo is reset to the small cohort, the 2,000-student load test is not re-added
    from . import api_v3
    for p in db.each():
        with db.use(p):
            from . import schema as _schema; _schema.init_bound(full=False)
    __import__("operator_ai.api_v5", fromlist=["init"]).init()
    __import__("operator_ai.api_mbang", fromlist=["init"]).init()
    try:
        from . import schema as _schema; _schema.init_clients()   # buyer workspaces: same tables, each in its own database
    except Exception as e: print("client workspace init:", type(e).__name__, e)
    bg_index = index_in_background()
    if bg_index: _INDEX_BUILD.update(state="building", error=None, since=time.time())   # audit 596 item 28: the port opens first; /ready says "building index"
    else:
        index.get_index(); _INDEX_BUILD.update(state="ready", error=None, since=time.time())
    try:   # member computers: sessions orphaned by the last restart become failed/runtime_lost_restart now, never 'running'
        from .agentpc import browser_session as _bsn; _bsn.MANAGER.reconcile_restart()
    except Exception as e: print("browser session reconcile:", type(e).__name__, e)
    def _background():   # ent-v1: exactly ONE worker process runs these (operator_ai/leader.py), so nothing fires twice
        with db.use(db.DEMO_DB): jobs.start(int(settings.get("llm_concurrency", 12)))   # the job queue only serves the demo burst/load test
        if __import__("os").environ.get("OPERATOR_AGENT_SCHEDULES", "1") != "0":
            from . import agent_schedules; agent_schedules.start()   # chat-made schedules: in-app delivery only, never email/SMS
            from . import goals as _goals; _goals.start_ticker()     # goal runs / swarms: resumable, approval-gated, nothing sends
            _start_ops_worker()   # api_ops: lifecycle drafts, EOD completeness, retention checks (drafts/approval queue only, never sends)
        try: _auto_dial.start_scheduler()   # Auto-dial scheduler: inert (logs only) until a workspace's CRM calling is ready and the platform switch is on
        except Exception as e: print("autodial scheduler:", type(e).__name__)
        api_v3.start_scheduler()   # §12 parity build: channels, chat, workers/triggers, connectors, MCP, owner console
        from . import upkeep as _upkeep; _upkeep.start()   # P9 addendum O3: daily backup, weekly archive restore drill, daily store verify (no cron on Render)
        from . import ops_alerts as _ops_alerts; _ops_alerts.start(_sys_metrics)   # G4: push alerts (off until OPERATOR_ALERT_WEBHOOK / _EMAIL)
        _flows_api._start_worker()   # automation approvals use the same leader as schedules
        _leader.start_heartbeat(jobs.alive)   # audit fix: followers read the leader's job-worker count (metrics.system alert)
        try:
            from . import deploy_checks
            deploy_checks.start()
        except Exception:
            print("provider-check startup unavailable", flush=True)
        try:
            from . import commas_setup
            commas_setup.start()
            from . import commas_billing, release_proof
            commas_billing.start_recovery()
            release_proof.start()
        except Exception:
            print("commas-setup startup unavailable", flush=True)
    from . import leader as _leader
    _leader.when_leader(_background)
    def warm():
        if bg_index and not _build_index_now(): return   # no index: nothing to embed (and /ready says why)
        # Offline suite (OPERATOR_DISABLE_LLM): do not boot-load the embedding model. That thread opens a socket and the
        # suite then fails whichever test is running. A test that searches still loads a model that is already on disk.
        if os.environ.get("OPERATOR_DISABLE_LLM") == "1" or getattr(socket, "_opai_net_guard", False):
            STATE["embeddings"] = "unavailable (disabled); BM25-only"
            return
        try:
            from . import embeddings
            embeddings.vectors(build=True); embeddings.search("warm up", k=1); STATE["embeddings"] = "ready"
        except Exception as e:
            STATE["embeddings"] = f"unavailable ({type(e).__name__}); BM25-only"
    threading.Thread(target=warm, name="index-build" if bg_index else "embeddings-warm", daemon=True).start()

# Audit of 596beae5, item 28. A fresh production start built the index inside the startup handler: the port stayed closed for about
# four minutes, and deploy/systemd/operator-ai-health.timer (first check 3 min after boot, restart after 4 missed /health answers 30 s
# apart) restarted the service at about five, so a cold box could loop. In production the build now runs on its own thread: the port
# opens at once, /health answers (liveness), and /ready answers 503 "building index" until the index is there. A request that needs
# the index before then waits for it (index._OWNER_LK), as it always did. Outside production the start still waits for the index (the
# tests and local scripts rely on it). On Render the same background build is used, and the service Health Check Path is /ready
# (render.yaml), so the previous instance keeps the traffic until this one answers 200. Opening the port with no health check path
# would send members to an instance that is still building.
_INDEX_BUILD = {"state": "idle", "error": None, "since": None}
def index_in_background():
    """True when the startup index load runs on a thread. OPERATOR_INDEX_BACKGROUND=1 / 0 forces it on / off; unset: on in
    production (OPERATOR_ENV=production|prod|live), including Render. On Render the Health Check Path is /ready."""
    v = (os.environ.get("OPERATOR_INDEX_BACKGROUND") or "").strip().lower()
    if v in ("1", "true", "on", "yes"): return True
    if v in ("0", "false", "off", "no"): return False
    from . import live_ops as _lo
    # Render included. The port opens at once (/health answers, /ready stays 503 "building index"). The service
    # Health Check Path must be /ready (render.yaml) so traffic stays on the previous instance until this one is ready.
    return _lo.production()
def index_build_state():
    out = dict(_INDEX_BUILD)
    if out["state"] == "building" and out.get("since"): out["for_s"] = int(time.time() - out["since"])
    return out
INDEX_BUILD_MAX_S = max(30, int(os.environ.get("OPERATOR_INDEX_BUILD_MAX_S", "600") or 600))
def _build_index_now():
    started = time.time()
    try:
        index.get_index()
        if time.time() - started > INDEX_BUILD_MAX_S:
            _INDEX_BUILD.update(state="failed", error="Timeout")
            print("index build failed: Timeout", flush=True); return False
        _INDEX_BUILD.update(state="ready", error=None); return True
    except Exception as e:
        _INDEX_BUILD.update(state="failed", error=type(e).__name__)
        print("index build failed:", type(e).__name__, e, flush=True); return False

def _db_for(request):
    """Which database this request belongs to: the session (cookie / x-session) or MCP bearer token decides. Demo sign-in always
    uses the demo database; everything else (owner login, webhooks, public pages) defaults to the real one."""
    if not db.split(): return db.DB
    path = request.url.path
    if path == "/api/auth/login": return db.DB
    t = request.cookies.get("opai_session") or request.headers.get("x-session")
    if t:
        for p in (db.DB, db.DEMO_DB):
            with db.use(p):
                try:
                    if db.q("SELECT 1 FROM sessions WHERE token=?", (db.tok_hash(t),), one=True): return p
                except Exception: pass
    ah = request.headers.get("authorization") or ""
    if path == "/mcp" and ah.lower().startswith("bearer "):
        from . import mcp_server
        h = mcp_server._h(ah.split(None, 1)[1].strip())
        for p in (db.DB, db.DEMO_DB):
            with db.use(p):
                try:
                    if db.q("SELECT 1 FROM mcp_tokens WHERE token_hash=?", (h,), one=True): return p
                except Exception: pass
    return db.DB

from .connectors import NeedsLogin as _NeedsLogin
@app.exception_handler(_NeedsLogin)
async def _needs_login(request, exc): return JSONResponse({"detail": str(exc), "needs_login": True}, status_code=409)

# ---- client (buyer) workspaces on the main door ----
# A buyer's session token is "T.<tenant>.<random>": the request is bound to THAT tenant's own database (and nothing else) for its
# lifetime, and only the paths below exist for it (deny by default). The owner's database, his course KB, his live data and his
# pitch tools are not reachable from a client session at all. Owner / demo sessions are unchanged.
CLIENT_ALLOW = ("/api/me", "/api/support", "/api/ad-safety", "/api/agentpc", "/api/oauth", "/api/auth/logout", "/api/auth/reset", "/api/auth/login", "/api/config", "/api/door", "/api/health", "/api/accountability", "/api/actions", "/api/audit",
                "/api/calls", "/api/checkin", "/api/clients", "/api/coach", "/api/coaching", "/api/critique", "/api/dashboard", "/api/deck",
                "/api/diagnostic", "/api/fulfilment", "/api/guardrail", "/api/inbox", "/api/integrations", "/api/leads", "/api/onboarding",
                "/api/outreach", "/api/profile", "/api/projects", "/api/queue", "/api/review", "/api/runs", "/api/sales", "/api/search",
                "/api/settings", "/api/students", "/api/studio", "/api/threads", "/api/uploads", "/api/webinar", "/api/workers",
                "/api/skills", "/api/memories", "/api/voice", "/api/prefill", "/api/crm", "/api/ads", "/api/corpus", "/api/owner/personality",
                "/api/owner/alerts", "/api/owner/connections", "/api/v3/status", "/api/builder", "/api/workspace", "/api/tenant", "/api/channels/status", "/api/help", "/api/mbang", "/api/usage", "/api/credits", "/api/office")
CLIENT_ALLOW = CLIENT_ALLOW + ("/api/ops", "/api/browser", "/api/flows")   # member workspaces: their own ops data and their own embedded browser
CLIENT_ALLOW = CLIENT_ALLOW + ("/api/auth/sessions/revoke-others", "/api/progress")   # fix 13 Nov: the sidebar's "Sign out other devices" and task progress
CLIENT_ALLOW = CLIENT_ALLOW + ("/api/autodial",)   # t991u: a member workspace's own Auto-dial settings and call log
CLIENT_ALLOW = CLIENT_ALLOW + ("/api/journey", "/api/practice", "/api/avatar-call", "/video-call")   # video call with MBang (avatar_call.py): programme members only (the module checks)
CLIENT_ALLOW = CLIENT_ALLOW + ("/api/video-links", "/api/sending", "/api/autopilot")   # L-09: Settings consent + sending, Autopilot rules (own workspace)
CLIENT_ALLOW = CLIENT_ALLOW + ("/api/security", "/api/operator")   # master e3: a member's own two-factor sign-in   # P9 #10/#12: the member's own journey + check-in targets, and objection/script practice
CLIENT_ALLOW = CLIENT_ALLOW + ("/api/membership", "/api/billing/whop", "/api/billing/commas")   # t909u: the member's own membership state and the Join links
CLIENT_ALLOW = CLIENT_ALLOW + ("/api/auth/link",)   # C-16: the door checks an emailed link (read-only) even when a session cookie is present
CLIENT_DENY = ("/api/ops/errors", "/api/ops/grok-parity", "/api/profile/demo", "/api/profile/from-sources", "/api/voice/clone", "/api/settings/live")
SAMPLE_READONLY = ("/api/owner/connections", "/api/owner/personality", "/api/settings", "/api/integrations")
import re as _re0
_re_ch = _re0.compile(r"/api/channels/(telegram|slack|email|sms|whatsapp)/(messages|link)")
def client_path_ok(path):
    if path == "/api/legal/business": return True   # public footer only, no legal administration routes
    if path.startswith("/api/channels/") and path.endswith("/simulate"): return True
    if _re_ch.fullmatch(path): return True   # the tenant's own simulated channel threads + link codes (tenant DB only)
    if path == "/preview" or path.startswith("/preview/"): return True   # the built web UI (static files only; lazy chunks load after sign-in)
    if any(path == d or path.startswith(d + "/") for d in CLIENT_DENY): return False
    return any(path == a or path.startswith(a + "/") or path.startswith(a + "?") for a in CLIENT_ALLOW)
def client_tenant_for(tok):
    from . import tenancy
    if not isinstance(tok, str) or not tok.startswith("T.") or len(tok) > 200: return None
    parts = tok.split(".", 2)
    if len(parts) != 3: return None
    t = tenancy.get(parts[1])
    return t if t and t.get("kind") == "client" and t.get("status") == "active" else None

import re as _re
_NAME_NET = [(_re.compile(r"(?<=/api/)mbang(?=[/?#\"]|$)"), "assistant"),   # links inside JSON keep working via the neutral /api/assistant alias
             (_re.compile(r'(?<=")mbang(?=")'), "assistant"),               # the AI-chat feature key in /api/me (web maps it back to ASK_FEATURE)
             (_re.compile(r"\bm[\s-]?bang(?=_)", _re.I), "programme"),   # internal ids like mbang_ai (no word break before "_")
             (_re.compile(r"\bM[\s-]?Bang(?:'s)?\b(?!\s+AI\b)", _re.I), "the programme"), (_re.compile(r"\b(?:Haynes|Fladlien|Devin)\b", _re.I), "the author"),   # addendum s.1: the product name "MBang AI" passes
             (_re.compile(r"\b(?:course/transcripts|sops)/[\w.-]+\.(?:txt|md)\b"), "built-in guide"),
             (_re.compile(r"\bJunior's\b"), "the workspace owner's"), (_re.compile(r"\bJunior\b"), "the workspace owner")]
_NET_HINTS = ("bang", "haynes", "fladlien", "devin", "transcripts/", "sops/", "junior")
_NAME_NET_PROG = [r for i, r in enumerate(_NAME_NET) if i != 3]   # t216u: programme members see "MBang" (MBang AI, MBang's method); outside authors/paths/Junior still go
def client_scrub_text(s, prog=None, keep=None):
    """Names net for model-written text. t961u: spans the member typed or an executor card carries (keep, plus this turn's) are shielded."""
    from . import member_data_guard as _mdg
    if "bang" in s.lower():
        spans = set(keep or ()) | _mdg.current()
        if spans: return _mdg.guarded(lambda x: _client_scrub_text(x, prog), s, spans)
    return _client_scrub_text(s, prog)

def _client_scrub_text(s, prog=None):
    low = s.lower()
    if not any(h in low for h in _NET_HINTS): return s     # fast path: nothing any rule could match (all rules need one of these)
    from .runtime import OWN_HOST   # our own tunnel hostnames (published member links) stay intact
    hosts = []
    def _keep(m): hosts.append(m.group(0)); return f"opaihost{len(hosts) - 1}x"
    s = OWN_HOST.sub(_keep, s)
    for nm in _own_names():   # K-12: the workspace's own name (typed by its owner, e.g. "MBANG-TEST Clinic") is never scrubbed
        if nm in s: s = s.replace(nm, _keep(_re.match(r"[\s\S]+", nm)))
    if prog is None:
        try:
            from . import tenancy as _tq
            prog = _tq.is_programme()
        except Exception: prog = False
    for rx, rep in (_NAME_NET_PROG if prog else _NAME_NET): s = rx.sub(rep, s)
    return _re.sub(r"opaihost(\d+)x", lambda m: hosts[int(m.group(1))] if int(m.group(1)) < len(hosts) else m.group(0), s) if hosts else s

def _own_names():
    try:
        from . import tenancy as _tq
        cur = _tq.current(); t = cur if isinstance(cur, dict) else (_tq.get(cur) if cur else None)
        nm = str((t or {}).get("name") or "").strip()
        return [nm] if len(nm) >= 3 and any(h in nm.lower() for h in _NET_HINTS) else []
    except Exception: return []

def member_json_text(s, prog=None):
    """Member-workspace JSON: owner/author names (client_scrub_text), then vendors, env names and hf ids (whitelabel, master I-4), then the
    one-voice net (voice_net, t918u: no person / lesson / model credit in a member's assistant text)."""
    from . import whitelabel as _wl, voice_net as _vn, member_data_guard as _mdg
    keep = _mdg.spans_from_json_text(s)   # t961u: the member's typed messages and executor cards inside this very body keep their own words
    out = _wl.json_text(client_scrub_text(s, prog, keep))
    try:
        import json as _j
        if _vn._HINT.search(out) or "\\u00eb" in out.lower():   # cheap test first (JSON may escape the e-diaeresis in the owner's first name)
            o = _j.loads(out); c = _vn.clean_obj(o)
            if c != o: out = _j.dumps(c, ensure_ascii=False)
    except Exception: pass
    return out

async def _meter(request: Request, call_next):
    """Usage metering (operator_ai/usage.py). Registered BEFORE _bind_db so it runs inside the workspace binding. Gives the request a
    holder that auth fills with the signed-in user, counts each successful state-changing API request as one api_action, and
    refuses new changes once a workspace is over its daily api_action limit (429, plain message)."""
    from . import usage as _um
    path = request.url.path; mut = request.method in ("POST", "PUT", "PATCH", "DELETE") and path.startswith(("/api/", "/t/")) \
        and not path.startswith(("/api/auth/", "/api/signup", "/api/join", "/api/health")) and "/webhooks/" not in path
    ten = None
    if mut and path.startswith("/t/"):
        from . import tenancy as _tn
        ten = _tn.get(path.split("/")[2] if len(path.split("/")) > 2 else "")
    tok, _h = _um.begin()
    try:
        if mut:
            try:
                def _chk():
                    if ten:
                        from . import tenancy as _tn
                        with _tn.use(ten): _um.check("api_action")
                    else: _um.check("api_action")
                await asyncio.to_thread(_chk)   # sync SQLite off the event loop (contextvars are copied)
            except _um.OutOfCredits as e: return JSONResponse(_credits_body(e), status_code=402)
            except _um.UsageLimit as e: return JSONResponse({"detail": str(e), "limit": e.kind}, status_code=429)
            if path.startswith("/api/") and "json" in (request.headers.get("content-type") or "")                     and int(request.headers.get("content-length") or 0) <= 200_000:
                from . import credits as _crk   # F-002: the wallet reads 'out', so keep what the member sent for after a top-up
                if await asyncio.to_thread(_crk.state) == "out":
                    try: _crk.keep_request_inputs(path, json.loads((await request.body()) or b"null"))
                    except ValueError: pass
        resp = await call_next(request)
        if path.startswith("/api/"):
            from . import credits as _cr
            st = await asyncio.to_thread(_cr.state)
            if st: resp.headers["X-Credits"] = st          # 'low' / 'out': the UI shows the balance banner + top-up button
        if mut and resp.status_code < 400:
            def _rec():
                if ten:
                    from . import tenancy as _tn
                    with _tn.use(ten): _um.record("api_action", 1, f"{request.method} {path[:100]}")
                else: _um.record("api_action", 1, f"{request.method} {path[:100]}")
            await asyncio.to_thread(_rec)
        return resp
    finally: _um.end(tok)

import re as _re_mod
_re_browser_input = _re_mod.compile(r"^/api/browser/sessions/[^/]+/input/?$")

def _start_ops_worker(every=300):
    """Leader-only ops_worker loop (api_ops): at most every 5 minutes; drafts and approval-queue rows only."""
    import threading, traceback as _tb
    from . import shutdown as _sd
    def loop():
        while not _sd.wait(every):   # ends when the app shuts down
            try:
                from . import ops_worker; ops_worker.tick()
            except Exception: _tb.print_exc()
    threading.Thread(target=loop, daemon=True, name="ops-worker").start()

async def _idem_mw(request: Request, call_next):
    """agentichard-v1: Idempotency-Key on every mutating /api/ and /t/ request. Registered after _meter, so it runs OUTSIDE metering
    (a replay doesn't spend the member's quota) and inside _bind_db (keys live in the caller's own workspace DB, scoped by session).
    First request runs; a repeat with the same key + body gets the stored answer (Idempotent-Replay: true); a repeat while the first is
    still running gets 409 in_progress; the same key with a different body gets 422. 5xx answers are not stored (a retry runs again)."""
    key = request.headers.get("idempotency-key") or ""
    if key and _re_browser_input.match(request.url.path):   # typed browser input can carry a password: never hash/store its body
        return JSONResponse({"detail": "Idempotency-Key is not accepted on browser input.", "code": "idempotency_not_allowed"}, status_code=400)
    if not key or request.method not in ("POST", "PUT", "PATCH", "DELETE") or not request.url.path.startswith(("/api/", "/t/")):
        return await call_next(request)
    from . import action_safety as _AS
    import hashlib as _hl
    if not _AS.KEY_RX.match(key):
        return JSONResponse({"detail": "Idempotency-Key must be 8-128 letters, digits, '-', '_', '.', ':'.", "code": "bad_idempotency_key"}, status_code=400)
    raw = await request.body()
    who = request.cookies.get("opai_session") or request.headers.get("x-session") or request.headers.get("authorization") or \
        ("anon:" + __import__("operator_ai.buyer", fromlist=["client_ip"]).client_ip(request))   # G2: trusted-hop IP, not forgeable XFF
    k = _AS.idem_scope(key, _hl.sha256(who.encode()).hexdigest(), request.method, request.url.path)
    fp = _hl.sha256(raw or b"").hexdigest()
    st, row = await asyncio.to_thread(_AS.idem_begin, k, fp)
    if st == "mismatch":
        return JSONResponse({"detail": "This Idempotency-Key was already used for a different request. Use a new key for a new action.", "code": "idempotency_mismatch"}, status_code=422)
    if st == "busy":
        return JSONResponse({"detail": "That's still being done from your first tap. Give it a moment; it won't run twice.", "code": "in_progress", "retry": True}, status_code=409)
    if st in ("stale", "unknown"):   # Package 41: a first try that went quiet or died mid-flight is held, never silently redone
        return JSONResponse({"detail": "Your first tap on this may still have gone through, so it was not run again. Check the result before trying with a new key.", "code": "outcome_unknown", "retry": False}, status_code=409)
    if st == "replay":
        if row.get("body") is None:
            return JSONResponse({"detail": "That was already done. Refresh to see the result; it didn't run again.", "code": "already_done"}, status_code=409, headers={"Idempotent-Replay": "true"})
        return Response(row["body"], status_code=row.get("code") or 200, media_type=row.get("ctype") or "application/json", headers={"Idempotent-Replay": "true"})
    try: resp = await call_next(request)
    except BaseException:
        await asyncio.to_thread(_AS.idem_abort, k); raise
    ct = resp.headers.get("content-type", "")
    if resp.status_code in (401, 402, 403, 409, 429):   # refusals/limits: the next try runs fresh
        await asyncio.to_thread(_AS.idem_abort, k); return resp
    if resp.status_code >= 500:   # Package 41: a crash after the request may have had an effect; keep the key as unknown (held), never a blind retry
        await asyncio.to_thread(_AS.idem_finish, k, resp.status_code, b"", ct); return resp
    if "json" not in ct:
        await asyncio.to_thread(_AS.idem_finish, k, resp.status_code, b"", ct); await asyncio.to_thread(lambda: db.x("UPDATE idem_keys SET body=NULL WHERE k=?", (k,)))
        return resp
    chunks = [c async for c in resp.body_iterator]; body = b"".join(c if isinstance(c, bytes) else c.encode() for c in chunks)
    await asyncio.to_thread(_AS.idem_finish, k, resp.status_code, body, ct)
    return _rebuilt(resp, body)

class _WhenApplicable:
    """Avoid a task and response stream for layers that have no work on this request.

    The original dispatch runs unchanged on matching requests, including its
    own checks. Scope is evaluated inside the tenant and path bindings.
    """
    def __init__(self, app, *, applies, dispatch):
        from starlette.middleware.base import BaseHTTPMiddleware
        self.app = app
        self.applies = applies
        self.wrapped = BaseHTTPMiddleware(app, dispatch=dispatch)

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http" and self.applies(scope):
            return await self.wrapped(scope, receive, send)
        return await self.app(scope, receive, send)


# Only skip the usage holder for read-only, built frontend files. All
# workspace resolution, entitlements and the private entry gate still run.
app.add_middleware(
    _WhenApplicable,
    applies=lambda scope: not (scope["method"] in ("GET", "HEAD") and scope["path"].startswith("/preview/")),
    dispatch=_meter,
)


def _has_idempotency_key(scope):
    # Even read requests to the browser-input route reject this header.
    return any(name.lower() == b"idempotency-key" for name, value in scope["headers"])


app.add_middleware(_WhenApplicable, applies=_has_idempotency_key, dispatch=_idem_mw)

from .connections import ConnValueError as _ConnValueError
from .action_safety import ActionError as _ActionError
@app.exception_handler(_ActionError)
async def _action_error(request, exc):
    if exc.internal:
        try: db.audit("system", "action_error", request.url.path[:120], f"{exc.code}: {exc.internal[:300]}")
        except Exception: pass
    return JSONResponse(exc.body(), status_code=exc.status)
@app.exception_handler(_ConnValueError)
async def _conn_value(request, exc): return JSONResponse({"detail": str(exc)}, status_code=400)

from .usage import UsageLimit as _UsageLimit, OutOfCredits as _OutOfCredits
def _credits_body(e):
    """F-002 / M-1: one 402 body everywhere: the plain message, the one button (paid-plan list until paid plans open) and the
    resume token when the member's inputs were kept. A frozen (disputed) workspace keeps its own message."""
    from . import credits as _cr, usage as _us
    msg = str(e) if isinstance(e, _us.PaymentsFrozen) else _cr.OUT_MSG
    return {"detail": msg, "message": msg, "code": "out_of_credits", "kind": e.kind, "balance": e.balance, "cost": e.cost,
            "resume_token": getattr(e, "resume_token", "") or "", "button": _cr.out_button(),
            "topup": {"action": "POST /api/credits/topup", "page": "/credits", "button": "Top up credits"}}
@app.exception_handler(_OutOfCredits)
async def _out_of_credits(request, exc): return JSONResponse(_credits_body(exc), status_code=402)
from .copy_gate import AIWritingOff as _AIWritingOff
@app.exception_handler(_AIWritingOff)   # stress test 12 Nov: AI off or failed -> a plain error, never template copy
async def _ai_writing_off(request, exc): return JSONResponse({"detail": str(exc), "code": "ai_writing_off"}, status_code=503)
from . import cost_confirm as _CC
@app.exception_handler(_CC.ConfirmCost)   # Phase 2: 100+ credit actions wait for the member's "Go ahead" (CostPreview in the web app)
async def _confirm_cost(request, exc): return JSONResponse(exc.body(), status_code=409)
@app.exception_handler(_CC.PriceUnavailable)
async def _price_unavailable(request, exc):
    return JSONResponse(
        {"detail": "We couldn't check the credit cost right now. Please try again shortly.",
         "code": "price_unavailable"},
        status_code=503, headers={"Cache-Control": "no-store"})


class _CostHeader:
    """Keep confirmation local to one HTTP request, including streaming responses."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        from starlette.datastructures import Headers
        values = Headers(scope=scope).getlist(_CC.HEADER)
        token = _CC.set_header(values[0] if len(values) == 1 else None)
        try:
            return await self.app(scope, receive, send)
        finally:
            _CC.reset(token)


app.add_middleware(_CostHeader)

@app.exception_handler(_UsageLimit)
async def _usage_limit(request, exc): return JSONResponse({"detail": str(exc), "limit": exc.kind}, status_code=429)
@app.exception_handler(OverflowError)   # launch48: an id too big for SQLite ("/api/uploads/9999…9") is simply not found, not a 500
async def _overflow(request, exc): return JSONResponse({"detail": "Not found"}, status_code=404)
@app.exception_handler(OSError)   # t972u: a path piece longer than the filesystem allows (/fx/fonts/<300 chars>.woff2) is not found, not a 500; any other OSError is still an unhandled error
async def _oserror(request, exc):
    import errno
    if getattr(exc, "errno", None) == errno.ENAMETOOLONG: return JSONResponse({"detail": "Not found"}, status_code=404)
    return await _unhandled(request, exc)

# Unhandled errors: one line per crash in data/logs/errors.jsonl (path, workspace, type, short message, ref; never bodies or
# headers), and the user gets a plain message with the ref instead of a bare "Internal Server Error". Owner reads /api/ops/errors.
ERR_LOG = config.DATA_DIR / "logs" / "errors.jsonl"
@app.exception_handler(Exception)
async def _unhandled(request, exc):
    import secrets as _sec, traceback as _tb
    from . import storage_guard as _stg   # audit 596 item 15: a disk-full error raised outside the guard (an outer middleware) is still 507
    if _stg.is_full_error(exc): return _stg.response()
    ref = _sec.token_hex(4)
    try:
        ERR_LOG.parent.mkdir(parents=True, exist_ok=True)
        fr = _tb.extract_tb(exc.__traceback__)[-1:] if exc.__traceback__ else []
        from . import request_log as _rl
        rec = {"ts": time.time(), "ref": ref, "method": request.method, "path": request.url.path[:200],
               "who": "member" if (request.headers.get("x-session") or request.cookies.get("opai_session") or "").startswith("T.") else "owner/staff",
               "type": type(exc).__name__, "msg": str(exc)[:300], "at": f"{os.path.basename(fr[0].filename)}:{fr[0].lineno}" if fr else ""}
        with open(ERR_LOG, "a") as f: f.write(json.dumps(_rl.scrub_error_record(rec)) + "\n")
    except Exception: pass
    from . import ops_alerts as _oa; _oa.capture_exception(exc, request.method, request.url.path)   # G4: off unless OPERATOR_SENTRY_DSN; scrubbed, no bodies
    from . import public_site as _ps
    if _ps.wants_html(request): return _ps.error_page(500, ref)   # launch D6: a branded page for a browser, never a stack trace
    return JSONResponse({"detail": f"Something went wrong on our side. It's logged (ref {ref}); please try again.", "ref": ref}, status_code=500)

from . import input_types as _input_types; _input_types.install(app)   # audit 596 item 21: a wrong-type JSON body is a 422, never a 500 (real bugs still 500 + logged)

from starlette.exceptions import HTTPException as _StarletteHTTP
@app.exception_handler(_StarletteHTTP)
async def _http_error(request, exc):
    """Launch D6: a browser asking for a page that doesn't exist gets the branded 404; API and every other client keep FastAPI's JSON."""
    from . import public_site as _ps
    if exc.status_code in (401, 403) and _ps.wants_browser_error(request) and request.url.path.startswith(("/api/owner/", "/owner")):
        return _ps.owner_area_page(exc.status_code)
    if exc.status_code in (401, 403) and _ps.wants_html(request):
        detail = exc.detail if isinstance(exc.detail, str) else (exc.detail or {}).get("detail") or "This isn't available."
        return _ps.browser_or_json(request, exc.status_code, str(detail))
    if exc.status_code == 404 and _ps.wants_html(request):
        if request.url.path.startswith(("/s/", "/p/", "/a/")): return _ps.hosted_unavailable()
        return _ps.error_page(404)
    from fastapi.exception_handlers import http_exception_handler
    return await http_exception_handler(request, exc)

@app.get("/api/ops/errors")
def ops_errors(limit: int = 100, u=Depends(auth.require("console"))):
    try: lines = ERR_LOG.read_text().splitlines()[-max(1, min(500, limit)):]
    except FileNotFoundError: lines = []
    out = []
    for l in reversed(lines):
        try:
            from . import request_log as _rl
            out.append(_rl.scrub_error_record(json.loads(l)))
        except Exception: pass
    return {"errors": out, "count": len(out), "file": "data/logs/errors.jsonl"}

_SEC_HTML = {"X-Frame-Options": "SAMEORIGIN", "Referrer-Policy": "strict-origin-when-cross-origin",
             "Permissions-Policy": "camera=(), microphone=(self), geolocation=()", "X-Content-Type-Options": "nosniff"}

class _SecurityHeaders:
    """Apply the header policy once at response start, including on streams and redirects."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            return await self.app(scope, receive, send)
        from starlette.datastructures import MutableHeaders
        request = Request(scope)
        host = (request.headers.get("host") or "").split(":")[0].lower()

        async def start(message):
            if message["type"] == "http.response.start":
                headers = MutableHeaders(scope=message)
                if message["status"] >= 300:
                    headers.setdefault("Content-Security-Policy",
                                       "default-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; frame-ancestors 'self'")
                elif headers.get("content-type", "").lower().startswith(("application/json", "text/plain")):
                    headers.setdefault("Content-Security-Policy", "default-src 'none'; frame-ancestors 'none'")
                for name, value in _SEC_HTML.items():
                    headers.setdefault(name, value)
            await send(message)

        if host.endswith(".onrender.com") and request.url.path not in ("/health", "/healthz", "/ready", "/readyz"):
            from fastapi.responses import RedirectResponse
            query = ("?" + request.url.query) if request.url.query else ""
            redirect = RedirectResponse("https://mbangai.com" + request.url.path + query, status_code=301)
            return await redirect(scope, receive, start)
        return await self.app(scope, receive, start)


app.add_middleware(_SecurityHeaders)


class _FirstResponseMetrics:
    """Measure until the response starts, including for long-running chat streams."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("path", "").startswith(("/assets/", "/static/")):
            return await self.app(scope, receive, send)
        from . import metrics
        start = time.perf_counter()
        recorded = False

        async def forward(message):
            nonlocal recorded
            if message["type"] == "http.response.start" and not recorded:
                recorded = True
                metrics.record(message["status"], int((time.perf_counter() - start) * 1000))
            await send(message)

        try:
            return await self.app(scope, receive, forward)
        finally:
            if not recorded:
                metrics.record(500, int((time.perf_counter() - start) * 1000))


app.add_middleware(_FirstResponseMetrics)

from . import source_names as _srcnames   # J7/D12: owner setting show_source_names (neutral labels on owner-only source pages when false)
app.add_middleware(_WhenApplicable, applies=lambda scope: _srcnames.applies(scope["path"]), dispatch=_srcnames.middleware)   # registered before _bind_db, so it runs inside the bound database
from . import member_surface as _msurface   # L-07: member workspaces get the member-safe view of every /api/* body (no internal labels)
app.add_middleware(_WhenApplicable, applies=lambda scope: scope["path"].startswith("/api/"), dispatch=_msurface.middleware)

@app.get("/api/owner/command/env")
def owner_env(u=Depends(auth.require("usage_admin"))):   # P2: names present/missing per connector; never values
    from . import env_selfcheck as _es, tenancy as _tn
    if _tn.is_client(): raise HTTPException(403, "Not available in this workspace")
    return _es.summary()

@app.get("/api/owner/command/system")
def owner_system(u=Depends(auth.require("usage_admin"))):
    from . import metrics as _mx, tenancy as _tn
    if _tn.is_client(): raise HTTPException(403, "Not available in this workspace")   # owner only; member workspaces never see it
    return _mx.system(_sys_metrics())

_PROTECTED = ("/api/", "/mcp", "/t/", "/docs", "/redoc", "/openapi.json", "/classic", "/preview", "/video-call")
def _page(limit, offset=0, top=500, default=100):
    """sweep t981u: (limit, offset) for a list route, clamped. A huge or negative limit (SQLite reads LIMIT -1 as "everything") used to
    return a whole table in one answer."""
    try: lim = int(limit)
    except (TypeError, ValueError): lim = default
    try: off = int(offset)
    except (TypeError, ValueError): off = 0
    return max(1, min(lim, top)), max(0, off)
@app.middleware("http")
async def _bind_db(request: Request, call_next):
    t = request.cookies.get("opai_session") or request.headers.get("x-session") or ""
    path = request.url.path
    # Shared /s and /p pages must run in the workspace that owns the slug, including for signed-out visitors.
    # Otherwise a published webinar renders from site.json (global files) but registrations land in the owner DB.
    if path.startswith(("/s/", "/p/")):
        try:
            from . import sites as _sites, tenancy as _tn
            pub = _sites.tenant_for_public_path(path)
        except Exception:
            pub = None
        if pub and pub.get("status") == "active":
            try:
                with _tn.use(pub):
                    resp = await call_next(request)
                    if path.startswith("/s/") and resp.status_code == 200 and "text/html" in (resp.headers.get("content-type") or ""):
                        return await _public_page_brand(resp)
                    return resp
            except _tn.TenantError:
                pass
    if isinstance(t, str) and t.startswith("T.") and path not in ("/api/auth/login", "/api/owner/view-as/end") and not path.startswith(("/api/signup", "/api/join", "/api/auth/sample", "/api/auth/reset", "/api/auth/link", "/api/auth/google")):   # a stale T. cookie must not block a password reset link
        def _lookup():
            ten = client_tenant_for(t)
            if not ten: return None, None
            from . import tenancy as _tn          # the token must be a live session INSIDE that workspace, else it's anonymous
            with _tn.use(ten):
                return ten, db.session_live(t)   # 5s cache, cleared on any sign-out (db.sessions_changed)
        ten, live = await asyncio.to_thread(_lookup)   # sync SQLite off the event loop
        from . import view_as as _va   # master P1-11: the owner's "view as member" session reads, never writes, and ends on time
        if ten and live and _va.is_view(t):
            if _va.expired(t):
                from . import public_site as _ps
                return _ps.browser_or_json(request, 401, "The read-only view has ended. Start it again from Members.")
            if _va.blocked(t, request.method, path):
                from . import public_site as _ps
                return _ps.browser_or_json(request, 403, _va.READ_ONLY.format(name=ten.get("name") or ten["id"]))
        if ten and live and not _va.is_view(t):   # t909u paywall: a member workspace without a paid plan gets only the account basics and the way to pay
            from . import paywall as _pw
            if not _pw.member_may(path, request.method) and not _mail_link(request):
                _paid = await asyncio.to_thread(_pw.tenant_paid, ten)
                if not _paid: return _pw.refuse(request, ten, unknown=_paid is None)
        if ten:
            if not live:
                ten = None
                if path in ("/api/me", "/api/config", "/api/health"):
                    tok = db.bind(db.DB)
                    try: return await call_next(request)
                    finally: db.unbind(tok)
        if path.startswith(_PROTECTED):
            if not ten:
                from . import public_site as _ps
                return _ps.browser_or_json(request, 401, "Your session has ended. Sign in again.")
            # launch48: a client session may use its OWN /t/<tid>/... door (report, leads, bookings); other tenants stay denied
            if path.startswith("/t/"):
                own = f"/t/{ten['id']}"
                if path != own and not path.startswith(own + "/"):
                    from . import public_site as _ps
                    return _ps.browser_or_json(request, 403, "Not available in your workspace")
            elif not client_path_ok(path) or path.rstrip("/") in __import__("operator_ai.api_member_areas", fromlist=["CLIENT_ALWAYS"]).CLIENT_ALWAYS:
                from . import api_member_areas as _ma   # fix 13 Nov: an advertised area answers with its real data or one honest note
                al = _ma.alias_for(path, request.method)
                if al and al[0] and client_path_ok(al[0]):
                    request.scope["path"] = al[0]; request.scope["raw_path"] = al[0].encode(); path = al[0]
                elif al:
                    return JSONResponse(_ma.honest_body(path, al[1]), status_code=200)
                elif path.startswith("/api/owner/"):
                    from . import public_site as _ps
                    return _ps.browser_or_json(request, 403, "This is the platform owner's console, not part of your workspace. Your own settings are under Settings.", owner=True)
                else:
                    from . import public_site as _ps
                    return _ps.browser_or_json(request, 403, "Not available in your workspace")
            if ten and ten["id"] == "sample-studio" and request.method not in ("GET", "HEAD") and path.startswith(SAMPLE_READONLY):
                from . import public_site as _ps
                return _ps.browser_or_json(request, 403, "This is the shared sample workspace: settings, keys and voice are read-only here. Create your own workspace to change them.")
        if not ten:
            tok = db.bind(db.DB)
            try: return await call_next(request)
            finally: db.unbind(tok)
        from . import tenancy
        from . import sample_scope as _ss
        _svt = _ss.SV.set(_ss.visitor_for(t) if ten.get("id") == _ss.SAMPLE_TID else None)   # each sample visitor sees only their own builds
        try:
          with tenancy.use(ten):
            resp = await call_next(request)
            if "application/json" in (resp.headers.get("content-type") or ""):   # safety net: no owner or outside-author names reach a buyer
                body = b"".join([c async for c in resp.body_iterator])
                # The registry lookup and protected-value reads are blocking
                # SQLite work. One offload preserves the tenant context and
                # the ordering of every pass without blocking other sockets.
                txt = await asyncio.to_thread(_member_body, body)
                return _rebuilt(resp, txt, "application/json")
            return resp
        finally: _ss.SV.reset(_svt)
    tok = db.bind(_db_for(request))
    try:
        resp = await call_next(request)
        if t and path.startswith("/api/") and "application/json" in (resp.headers.get("content-type") or "") and await asyncio.to_thread(_student_session, t):
            return await _student_json(resp)   # attribution-v1: students on the owner workspace get the same JSON safety net as member workspaces
        if path.startswith("/s/") and resp.status_code == 200 and "text/html" in (resp.headers.get("content-type") or ""):
            return await _public_page_brand(resp)   # audit 596 item 12: a public page never names the course platform or an outside author
        return resp
    finally: db.unbind(tok)

def _member_body(body):
    from . import attribution, tenancy
    raw = body.decode("utf-8", "ignore")
    programme = tenancy.is_programme()
    raw, keep = _msurface.mask(raw)
    if attribution.needs_pass(raw):
        raw = attribution.member_text(raw)
    raw = attribution.no_lessons_json_text(raw)
    txt = member_json_text(raw, programme)
    return _msurface.unmask(txt, keep).encode()


_ROLE_CACHE = {}   # token -> (role, expires); 30 s, so a sign-out or role change lands quickly
def _student_session(t):
    """True when this owner-workspace session belongs to a student-role user (cheap, cached)."""
    if not isinstance(t, str) or not t or len(t) > 200: return False
    now = time.time(); hit = _ROLE_CACHE.get(t)
    if hit and hit[1] > now: return hit[0] == "student"
    try:
        from . import auth as _au
        r = db.q("SELECT u.role FROM sessions s JOIN users u ON u.id=s.user_id WHERE s.token=? AND s.created>?", (db.tok_hash(t), now - _au.SESSION_TTL), one=True)
    except Exception: return False
    role = (r or {}).get("role") or ""
    if len(_ROLE_CACHE) > 5000: _ROLE_CACHE.clear()
    _ROLE_CACHE[t] = (role, now + 30)
    return role == "student"

async def _public_page_brand(resp):
    """Audit 596 item 12: /s/<slug>/ pages are read by the public, so the J7 owner setting never applies to them. Only a page that
    carries one of the names is rewritten (whole phrases, brand_copy.public_html); every other page passes through byte for byte."""
    from . import brand_copy as _bc
    body = b"".join([c async for c in resp.body_iterator])
    try:
        raw = body.decode("utf-8")
        out = _bc.public_html(raw)
        if out != raw: body = out.encode("utf-8")
    except Exception: pass
    return _rebuilt(resp, body)

async def _student_json(resp):
    from . import attribution as _at
    body = b"".join([c async for c in resp.body_iterator]); raw = body.decode("utf-8", "ignore")
    def _clean(x):
        x = _at.member_text(x) if _at.needs_pass(x) else x
        x = _at.no_lessons_json_text(x)   # live-fixes-4
        return member_json_text(x, True)   # programme member: MBang stays, outside authors / paths / owner name / vendors go
    txt = _clean(raw) if len(raw) < 20000 else await asyncio.to_thread(_clean, raw)
    return _rebuilt(resp, txt.encode(), "application/json")

# Register these exact, frequently requested paths before the large feature
# routers. They still use the application dependencies and every middleware.
@app.get("/preview/{path:path}", include_in_schema=False)
def _preview_file(path: str, request: Request):
    return preview(path, request)


@app.get("/api/me")
def me(request: Request):
    u = auth.current(request)
    if not u: return {"user": None, "features": []}   # stress test 12 Nov: a signed-out visitor learns nothing (no role list, no demo flag)
    feats = sorted(f for f in auth.ACCESS if auth.allowed(u, f))   # Live: real owner only; pitch-demo features: demo accounts only
    feats = ["assistant" if f == "mbang" else f for f in feats]   # v5 G1.12: the neutral id on the wire (the app maps it back: App.tsx load)
    pub = {k: v for k, v in u.items() if k not in ("session", "token", "sid", "csrf")}   # launch FINAL A-5: the session token never goes into JSON
    out = {"user": pub, "features": feats, "roles": auth.ROLES, "demo_mode": False}   # launch v2 CP-01: no demo sign-in exists
    from . import view_as as _va
    _vi = _va.info((request.cookies.get("opai_session") or request.headers.get("x-session")) if request is not None else None)
    if _vi: out["view_as"] = _vi   # master P1-11: the app shows "Viewing as <workspace> (read-only)"
    from . import tenancy
    if tenancy.is_client():
        ten = tenancy.current()
        out["tenant"] = {"id": ten["id"], "name": ten["name"], "sample": bool(settings.get("sample_workspace", False)), "programme": tenancy.is_programme()}
        try:
            from . import paywall as _pw
            out["membership"] = _pw.status(ten)   # t909u: the app shows the paywall when this is not active
        except Exception: out["membership"] = {"required": True, "active": False}
    try:   # addendum c87a9f85 P1-3: the member app shows money in the member's own currency (ISO code; "" when not set, never guessed)
        from . import member_context, workers
        cur = str((member_context.profile(u.get("username")) or {}).get("currency") or "").upper()
        if cur not in workers.SYMBOL:   # C-14: not set on the profile -> the workspace currency (the one Credits shows), never ""
            from . import credits as _cr
            cur = str(_cr.currency() or "").upper()
        out["currency"] = cur if cur in workers.SYMBOL else ""
    except Exception: out["currency"] = ""
    return out


@app.get("/api/clients")
def clients(u=Depends(auth.require("fulfilment"))):
    """Client fulfilment data (fix-all P0-1). The signed-in member's own clients (client_profiles, the My clients page) each with their
    build board (fulfilment_state: tasks, state, deliverable links). The legacy academy `clients` table is shown only outside member
    workspaces, so a member never sees another business's records or "No client records" while My clients lists theirs."""
    from . import client_memory as CM, client_build as CB, tenancy
    t = tenancy.current(); member = bool(t) and t.get("kind") == "client"
    out = []
    try:
        mine = CM.list_clients(u)
        boards = CB.boards([c["name"] for c in mine], u)
    except Exception as exc:
        raise HTTPException(503, "We couldn't load your clients. Please try again.") from exc
    for c in mine:
        b = boards[c["name"]]
        out.append({"id": c["id"], "name": c["name"], "niche": c.get("profile", {}).get("niche", {}).get("user", ""), "offer": c.get("offer") or "", "student": "", "source": "my_clients",
                    "website": c.get("website"), "board": {"tasks": b.get("tasks") or [], "summary": b.get("summary") or {}}})
    if not member:
        try: out += [{**r, "source": "academy"} for r in db.q("SELECT c.*, s.name student FROM clients c JOIN students s ON s.id=c.student_id LIMIT 50")]
        except Exception: pass
    return out


@app.get("/api/settings")
def get_settings(u=Depends(auth.require("settings"))): return settings.form_values(u)


@app.api_route("/health", methods=["GET", "HEAD"])   # F-110: uptime monitors probe with HEAD (was 405)
async def health():
    from . import readiness as _rd
    c = _rd.candidate()   # cached after the first call: no git/db work on the hot path
    # audit 596 item 22: the marker's file path is the absolute data directory of this server; an anonymous probe never gets it
    persist = {k: v for k, v in _rd.persistence_marker().items() if k != "path"}
    return {"ok": True, "uptime_s": int(time.time() - STATE["started"]), "sha": c.get("sha"), "sha_source": c.get("source"),
            "persist": persist}   # async: answers even when the threadpool is busy (watchdog liveness)


@app.api_route("/healthz", methods=["GET", "HEAD"])   # F-110: uptime monitors probe with HEAD (was 405)
async def healthz():   # liveness: async, no db, answers even when the threadpool is saturated; names the running candidate
    from . import leader as _ld, readiness as _rd
    return _rd.health_report(time.time() - STATE["started"], _ld.role())


@app.api_route("/ready", methods=["GET", "HEAD"])   # bot-fix: uptime monitors probe with HEAD (was 405)
async def ready_route():   # P0-07: answers on the event loop from the last "ready"; only a miss computes in the threadpool
    bl = _ready_blockers()
    if bl:
        _READY.update(at=0.0, body=None)   # a cached "ready" from before the gate closed is never served after it opens again
        return JSONResponse(_blocked_answer(bl), status_code=503)
    r = _ready_cached()
    if r is not None: return r
    from starlette.concurrency import run_in_threadpool
    code, body = await run_in_threadpool(_ready_compute)
    return JSONResponse(body, status_code=code)


# Exact settings dependencies are among the first reads on workspace entry.
from . import api_office as _office_api
app.include_router(_office_api.router)   # Today, pulse, plan my day, suggestions, usage, playbooks, rules, pipeline, finance, exports (office.py)
from . import autonomy as _autonomy
app.include_router(_autonomy.router)   # launch v2 CP-03: autonomy setup, standing approval, kill switch
from . import api_v3 as _v3
app.include_router(_v3.router)
from . import tenant_app as _tenant_app
_tenant_app.mount(app)   # /t/<tenant>/...: isolated per-tenant workspaces (operator_ai/tenancy.py)
from . import api_v4 as _v4
app.include_router(_v4.router)
from . import api_v5 as _v5
app.include_router(_v5.router)
from . import api_member_areas as _areas
app.include_router(_areas.router)   # fix 13 Nov: member leads (create), follow-up drafts, honest area aliases
from . import api_mbang as _mb
app.include_router(_mb.router)   # Ask MBang AI: the command bar, the cycle skills and the Deliverables library
from . import api_agent as _agent
app.include_router(_agent.router)   # chat-first agent: threads, messages, SSE stream (agent.py)
from . import member_practice as _practice
app.include_router(_practice.router)   # P9 #12: member objection/script practice (drills, roast, rehearsal, openers), member-scoped
from . import mfa as _mfa
app.include_router(_mfa.router)
from . import view_as as _view_as
app.include_router(_view_as.router)
from . import judgement as _judgement; app.include_router(_judgement.router)   # JI-05: owner-editable Autopilot judgement defaults
from . import analytics as _analytics; app.include_router(_analytics.router)   # JI-06: cookieless public page counts (off unless OPERATOR_ANALYTICS=self)
from . import video_links as _vlinks; app.include_router(_vlinks.router)   # MASTER_ALL JI-07: the Settings consent tick-box
from . import operator_brain as _operator_brain; app.include_router(_operator_brain.router)   # addendum c87a9f85 OB-1..OB-9: the operator brain   # master P1-11: owner "view as member" (read-only, audited)   # master e3: Settings -> Security, two-factor sign-in (TOTP + recovery codes)
from . import member_accountability as _macc
app.include_router(_macc.router)   # B14: AI accountability reply to the member's own check-in, through the coach route (one charge, guards)
from . import api_video as _video
app.include_router(_video.router)   # video ad pipeline: hook cuts, crops, captions, lengths (video_ads.py)
from . import api_meta as _meta
app.include_router(_meta.router)   # Connect Meta + run ads (meta_ads.py): connect, select, approve, results, pause, scale
from . import api_goals as _goals_api
app.include_router(_goals_api.router)   # autonomous goal runs + swarm team board (goals.py)
from . import api_agentpc as _apc
app.include_router(_apc.router)   # agentpc-v1: each member's own sandboxed computer (files, tasks, quotas, owner settings)
from . import api_exec as _exec
app.include_router(_exec.router)   # executor hub: Google/TikTok ads, email, social, GHL, booking, Stripe, Sheets, notify, publish
from . import api_ads as _ads
app.include_router(_ads.router)   # ads analysis (ads_analysis.py): run, read, one-tap gated fixes, demo thumbnails
from . import api_methodlab as _methodlab
app.include_router(_methodlab.router)   # methodgap-v1: hooks, headlines, ad compliance, persona, market stage, DM audit, SOP, prompt library
from . import api_clients as _clients
app.include_router(_clients.router)   # per-user client memory (client_memory.py): add/remove/profile/notes/research
from . import api_brand as _brand
app.include_router(_brand.router)   # brand kit (brand_kit.py): the member's look, their own images, public-page research
from . import api_oauth as _oauth
app.include_router(_oauth.router)   # one-click OAuth connect for every executor area (oauth_connect.py)
from . import buyer as _buyer
from . import member_onboard as _onboard
app.include_router(_onboard.router)   # ux1: one short guided onboarding saved to the member profile (member_onboard.py)
app.include_router(_buyer.router)   # buyer sign-up, join codes, sample workspace, setup wizard, own knowledge, team, plan
from . import google_signin as _gsi
app.include_router(_gsi.router)   # F-011: Continue with Google (member sign-in / sign-up)
from . import sites as _sites, app_logins as _app_logins
app.include_router(_app_logins.router)   # before sites: /s/<slug>/login must not match /s/<slug>/{page}
app.include_router(_sites.router)
from . import build_kit as _build_kit
app.include_router(_build_kit.router)   # build1: download pack (zip of pages + docs) and /p/k<slug>/ live preview for every built funnel / tool
from . import system_builder as _system_builder
app.include_router(_system_builder.router)   # system-builder: private downloads + previews of files built from chat
from . import domain_routes as _domain_routes   # domains-v1: domain agent + autonomous funnels (/api/mbang/domains, /d/<domain>/)
app.include_router(_domain_routes.router)
from . import api_custom_domains as _api_custom_domains
app.include_router(_api_custom_domains.router)   # launch B: members' own domains (state machine, approval cards)
from . import api_usage as _usage_api
app.include_router(_usage_api.router)   # usage metering views + owner-set limits (usage.py)
from . import library_licences as _liblic
app.include_router(_liblic.router)   # F-020: owner Library licences + per-source kill switch (member method layer)
from . import owner_command as _owner_cmd
app.include_router(_owner_cmd.router)   # owner command centre: live cross-workspace view (owner only, cached per workspace)
from . import owner_analytics as _owner_an; app.include_router(_owner_an.router)   # owner-analytics: sign-ups, activity, usage, AI cost, revenue (owner only)
from . import design_gallery as _design_gallery; app.include_router(_design_gallery.router)   # perf1216 s5: the owner's design gallery (DEMO pages, variety scores)
from . import support as _support
app.include_router(_support.router)   # attribution-v1: member help requests + the owner's one support queue (support.py)
import operator_ai.webinar_system as _webinar
app.include_router(_webinar.router)   # webinar system: plan/build/run, evergreen watch room, ics, deck (webinar_system.py)
import operator_ai.webinar_ops as _webinar_ops
app.include_router(_webinar_ops.router)   # OAB-57 P1: attendance, leavers, no-show triage (drafts only)
from . import api_credits as _credits_api
app.include_router(_credits_api.router)   # credits billing: balance, top-ups, owner plans/packs/rates (credits.py)
from . import whop_billing as _whop_billing
from . import commas_billing as _commas_billing
app.include_router(_commas_billing.router)
app.include_router(_whop_billing.router)   # 3 Dec 2026: Whop embedded checkout for the membership + signed webhook (whop_billing.py)
from . import paywall as _paywall; app.include_router(_paywall.router)   # t909u: /membership (plain paywall page) and /api/membership
from . import legal as _legal
from . import public_pages as _public_pages
app.include_router(_public_pages.router)   # 13 Nov: /pricing, /about, /contact (public business info, no login)
app.include_router(_legal.router)   # public /privacy, /terms, /data-deletion + Meta data-deletion callback (app review)
from . import public_site as _public_site
app.include_router(_public_site.router)   # launch D: /robots.txt, /sitemap.xml, /favicon.ico and the root icons, manifest, OG image
from . import growth_systems as _growth
app.include_router(_growth.router)   # t215u: follow-up systems (sequence, CRM config, CSV export, webhook)
from . import vslfunnel as _vslfunnel
app.include_router(_vslfunnel.router)   # vslfn: done-for-you VSL funnel (intake, hosted pages, lead inbox, QA gate, publish)
from . import webinarrun as _webinarrun
from . import paused_builds as _paused_builds
app.include_router(_paused_builds.router)   # Phase 2: Go ahead / Cancel on a build's cost card (chat, Start/Ask, goals, Credits page)
app.include_router(_webinarrun.router)   # webrun: done-for-you webinar (registration, confirmation, room, replay, reminder drafts, attendance, QA gate)
from . import api_browser as _browser_api, api_audio as _audio_api, api_ops as _ops_api
_browser_api.install(app); app.include_router(_browser_api.router)   # embedded member browser with takeover/hand-back (api_browser.py)
app.include_router(_audio_api.router)   # voice audio sessions (api_audio.py)
from . import api_calls as _calls_api
app.include_router(_calls_api.router)   # member-to-agent voice and video calls (api_calls.py)
app.include_router(_ops_api.router)   # routes for previously unrouted build modules (api_ops.py)
from . import api_flows as _flows_api
from . import avatar_call as _avatar_call; app.include_router(_avatar_call.router)
from . import auto_dial as _auto_dial; app.include_router(_auto_dial.router)   # t991u: standing-approval Auto-dial for the AI setters (never dials; guardrails in code)   # video call with MBang: labelled AI avatar page + gate (avatar_call.py)
from . import member_sender as _member_sender; app.include_router(_member_sender.router)   # d1 GA-01: Settings > Sending, owner switch, unsubscribe
app.include_router(_flows_api.router)   # automation flows: triggers, nodes, enrolment, history (api_flows.py)
R = auth.require

import logging as _lg, re as _re_tok
_TOK_RX = _re_tok.compile(r"((?:token|code|state|session|key)=)[^&\s\"]+", _re_tok.I)
class _NoTokenAccessLog(_lg.Filter):
    """Audit LD-18: sign-up / reset tokens (and any token-like query value) never reach the access log."""
    def filter(self, rec):
        try:
            if isinstance(rec.args, tuple) and len(rec.args) >= 3 and isinstance(rec.args[2], str) and "=" in rec.args[2]:
                a = list(rec.args); a[2] = _TOK_RX.sub(lambda m: m.group(1) + "[redacted]", a[2]); rec.args = tuple(a)
        except Exception: pass
        return True
_lg.getLogger("uvicorn.access").addFilter(_NoTokenAccessLog())
RUN_ROLE_AGENTS = {"setter": {"sales", "webinar_ops"}, "closer": {"sales", "webinar_ops"}}   # runs their own tabs launch
def _run(rid):
    r = db.q("SELECT * FROM runs WHERE id=?", (rid,), one=True)
    if not r: raise HTTPException(404, "run not found")
    for k in ("trace", "output", "input", "llm"): r[k] = json.loads(r[k]) if r.get(k) else None
    return _clean_saved_answer(r)

def _clean_saved_answer(r):
    """Answers saved before the 03:11 order could open with "The course material doesn't cover this". Users never see that
    wording now, so saved coach/chat answers go through the same no-refusal + human-typing pass on read."""
    import re
    from . import voice_style, tenancy
    o = r.get("output")
    if r.get("agent") in ("coach", "chat", "voice") and isinstance(o, dict) and isinstance(o.get("answer"), str) and o["answer"]:
        a0 = o["answer"]
        a = voice_style.human(a0)
        if not re.sub(r"(?:\[S?\d+\]|\s|[.,;:])+", "", a):   # nothing left but citation refs
            a = voice_style.NEUTRAL_NO_ANSWER if tenancy.is_client() else voice_style.NO_ANSWER
        else:   # Package 03: the read-time clean-up never drops a negation, opt-out, condition, price or retention rule of the saved answer
            try:
                from . import meaning_guard
                a = meaning_guard.preserve_final(a0, a, hold="soften", rescrub=voice_style.human)
            except Exception: pass
        o["answer"] = re.sub(r"^\s*(?:\[S?\d+\])+\s*", "", a)
    return r

def _classic(): return (STATIC / "index.html").read_text(encoding="utf-8").replace("{{BRAND}}", config.brand())   # platform chrome: the product name (addendum s.1), not the editable business-brand setting
# P0-04: the classic page is one file with an inline script and inline handlers, so its policy allows inline script but nothing off this origin.
_CLASSIC_CSP = "default-src 'self'; img-src 'self' data: blob:; media-src 'self' blob:; style-src 'self' 'unsafe-inline'; script-src 'self' 'unsafe-inline'; connect-src 'self'; frame-ancestors 'self'"
def _anon(request):
    """Phase 4 (door_gate): no live session on this request (the middleware has already bound the right workspace database)."""
    if request is None: return False
    try: return auth.current(request) is None
    except Exception: return True

_MAIL_TOKEN = _re.compile(r"^(SU|PR)-[A-Za-z0-9_-]{20,200}$")
def _mail_link(request):
    """True for /?token=SU-... or /?token=PR-... (the link in the sign-up and password-reset emails)."""
    try: return bool(request is not None and request.url.path == "/" and _MAIL_TOKEN.match(request.query_params.get("token") or ""))
    except Exception: return False
def _workspace_updating():
    """A partial release must never open the classic demo or expose build details."""
    return HTMLResponse(
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        '<title>Workspace temporarily unavailable</title></head><body><main>'
        '<h1>Your workspace is temporarily unavailable</h1>'
        '<p>Wait a few seconds and reload this page.</p><p><a href="/">Try again</a></p>'
        '</main></body></html>',
        status_code=503,
        headers={"Cache-Control": "private, no-store", "Vary": "Cookie", "Retry-After": "5",
                 "X-Robots-Tag": "noindex", "Referrer-Policy": "no-referrer",
                 "Content-Security-Policy": "default-src 'none'; base-uri 'none'; frame-ancestors 'none'"},
    )


@app.get("/", include_in_schema=False)
def home(request: Request = None):
    """Only the explicit, access-controlled /classic/ route can serve the old interface."""
    from . import door_gate as _dg, public_site as _ps_home
    try:
        if not (WEB_DIST / "index.html").is_file() or not _dg.built(WEB_DIST):
            return _workspace_updating()
        mail = _mail_link(request)
        visitor = _anon(request)
        if visitor and not mail and _ps_home.public_index(request):
            # Only index the public landing page. Do not cache it across sessions.
            root = WEB_DIST.resolve(strict=True)
            page = (root / "door.html").resolve(strict=True)
            if not page.is_relative_to(root):
                return _workspace_updating()
            h = page.read_text(encoding="utf-8").replace('<meta name="robots" content="noindex" />', '<meta name="robots" content="index,follow" />')
            headers = {k: v for k, v in _PREVIEW_HEADERS.items() if k != "X-Robots-Tag"}
            headers["Vary"] = "Cookie"
            return HTMLResponse(h, headers=headers)
        return preview("door.html" if visitor or mail else "", request)
    except (OSError, RuntimeError, UnicodeError):
        return _workspace_updating()


def _classic_ok(request):
    """C2 (248be6d9 retest): the legacy UI (demo roles, DEMO DATA banner) is for the platform owner only: a signed-in, non-demo owner
    of the platform workspace. Everyone else (logged out, members, member workspaces) gets a plain 404. Local/dev runs are unchanged."""
    from . import tenancy as _tn, public_edge as _pe
    if not _pe.public_host(): return True
    if _tn.is_client(): return False
    u = auth.current(request)
    return bool(u and u.get("role") == "owner" and not u.get("demo"))
@app.get("/classic", include_in_schema=False)
def classic_redirect(request: Request):
    from fastapi.responses import RedirectResponse
    if not _classic_ok(request): raise HTTPException(404, "Not found")
    return RedirectResponse("/classic/")
@app.get("/classic/", response_class=HTMLResponse, include_in_schema=False)
def classic(request: Request):
    if not _classic_ok(request): raise HTTPException(404, "Not found")
    return HTMLResponse(_classic(), headers={"Content-Security-Policy": _CLASSIC_CSP})

# ---- health ----
def _live_status():
    """Live switches for /ready (owner database). Meta stays 'mock' until every gate is open; all OFF by default."""
    from .live import meta as _meta, gcal as _gcal
    from . import tenancy as _ten
    try: mg, cg = _meta.gates(), _gcal.gates()
    except Exception: mg, cg = {"ok": False, "allowlist_size": len(ads_mod.ALLOWLIST)}, {"ok": False}
    try: nt = len(_ten.all_tenants())
    except Exception: nt = None
    return {"ads_adapter": "meta" if mg["ok"] else "mock", "meta_allowlist_size": mg.get("allowlist_size", 0),
            "live_meta_enabled": settings.get("live_meta_enabled", False) is True, "live_calendar_enabled": settings.get("live_calendar_enabled", False) is True,
            "calendar": "google" if cg["ok"] else "local", "tenants": nt, **_ad_write_state()}
def _ad_write_state():
    """honesty1: whether ad writes are actually possible (Meta read-only setting + platform kill switch). Reads only; no Meta call."""
    out = {"meta_read_only": True, "ad_writes_frozen": True}
    try: out["meta_read_only"] = bool(_meta_read_only())
    except Exception: pass
    try:
        from . import spend_guard as _sg; out["ad_writes_frozen"] = bool(_sg.frozen())
    except Exception: pass
    return out
def _meta_read_only():
    from .live import meta as _meta
    return _meta.read_only()
def _job_workers():
    """honesty1: (job workers, source). Job workers run only in the leader process, so a follower answering /ready, /api/jobs or
    the command centre reports the LEADER's count from its fresh heartbeat (not its own 0). A stale or missing heartbeat is 0."""
    from . import leader as _ld
    if _ld.role() == "leader" or _ld.is_leader(): return jobs.alive(), "self"
    try:
        c = _ld.cluster()
        fresh = c.get("leader_held") and c.get("hb_age_s") is not None and c["hb_age_s"] <= _ld.HB_STALE_S
        if fresh and c.get("leader_job_workers") is not None: return int(c["leader_job_workers"]), "leader"
        return 0, "leader_stale"
    except Exception: return jobs.alive(), "self"
_READY = {"at": 0.0, "body": None}
# Launch day P0-11 (NEW-28): a follower that read the leader's heartbeat as stale dropped its good cached "ready" and recomputed a
# 503. The heartbeat is written every HB_S (15 s) and is stale after HB_STALE_S (60 s), so one late write on a busy leader, or one
# unreadable read of the file, flipped /ready. A late heartbeat from a leader that still HOLDS THE LOCK (the kernel releases it when
# the process dies) is a blip: the cached answer keeps being served, marked workers_source "leader_stale", while the heartbeat is at
# most LEADER_BLIP_GRACE_S past stale and the cached answer is younger than LEADER_BLIP_CACHE_S (nothing can refresh it meanwhile).
# Past either limit, or with the lock released, it is the 503 it always was (AG-35).
LEADER_BLIP_GRACE_S = 60
LEADER_BLIP_CACHE_S = 120
def _leader_blip(src, age):
    """True when a stale-leader reading should not cost a cached 'ready' of this age."""
    if src != "leader_stale" or _READY["body"] is None or age > LEADER_BLIP_CACHE_S: return False
    try:
        from . import leader as _ld
        if _ld.role() == "leader" or _ld.is_leader(): return False   # only a follower reads someone else's heartbeat
        c = _ld.cluster(); hb = c.get("hb_age_s")
        return bool(c.get("leader_held")) and (hb is None or hb <= _ld.HB_STALE_S + LEADER_BLIP_GRACE_S)
    except Exception: return False
def _blip_answer(hit, age):
    return JSONResponse({**hit, "workers_source": "leader_stale", "age_s": round(age, 1)}, status_code=200)
# P0-07 / C-24 / v4 B3: probes never wait on their slow checks. Once an answer exists it is served at once, at ANY age (live: the first
# /ready after a 5 minute idle recomputed inline, 3.6-4.6 s); when it is older than its window a background thread refreshes it
# (stale-while-revalidate). Only the refresh is time-limited: one running longer than PROBE_HARD_S no longer blocks the next one. A
# refresh that finds the box not ready clears the cache, so the next probe computes and says so.
PROBE_HARD_S = 60
# Corrections 67849aa4 (B3 stale serve): "any age" has a ceiling. A wedged refresh thread must not let a worker report ready for as
# long as it hangs. _PENDING[name] is when a refresh was first asked for and has not yet RETURNED. A cached answer older than
# PROBE_MAX_AGE_S whose refresh has been outstanding for longer than PROBE_STALE_GRACE_S is answered 503 "stale". An idle box is not
# a wedged one: the first probe after a long quiet spell still gets the cached 200 (with its age_s) and starts the refresh, which
# normally answers in a few seconds.
PROBE_MAX_AGE_S = max(60, int(os.environ.get("OPERATOR_PROBE_MAX_AGE_S", "600") or 600))
PROBE_STALE_GRACE_S = 30
_REFRESHING = {}
_PENDING = {}
def _refresh_bg(name, fn, *a):
    with _REFRESH_L:
        _PENDING.setdefault(name, time.time())
        if name in _REFRESHING and time.time() - _REFRESHING[name] < PROBE_HARD_S: return
        _REFRESHING[name] = time.time()
    import contextvars as _cv
    ctx = _cv.copy_context()   # the same workspace binding as the probe that asked (a member's /api/health stays that member's)
    def run():
        done = False
        try: ctx.run(fn, *a); done = True
        except Exception:
            __import__("logging").getLogger("operator_ai.ready").warning("probe refresh %s failed", name, exc_info=True)
        finally:
            with _REFRESH_L:
                _REFRESHING.pop(name, None)
                if done: _PENDING.pop(name, None)   # it answered (ready or not); a refresh that raised or hangs stays outstanding
    threading.Thread(target=run, name=f"probe-refresh-{name}", daemon=True).start()
def _probe_stale(name, age):
    """None, or the 503 for a cached probe answer past the ceiling whose refresh is not coming back."""
    if age <= PROBE_MAX_AGE_S: return None
    since = _PENDING.get(name)
    if since is None or time.time() - since <= PROBE_STALE_GRACE_S: return None
    return JSONResponse({"ready": False, "status": "stale", "age_s": round(age, 1),
                         "reason": f"the last check is {int(age)} s old and its refresh has not answered for {int(time.time() - since)} s"}, status_code=503)
_REFRESH_L = threading.Lock()
# Audit of 596beae5 (items 15, 24, 28): gates read on EVERY /ready call, before the cache and before any slow check. Each is cheap (a
# flag, one statvfs, two environment reads) and none touches the index or the database, so the answer is immediate on a box that is
# still building its index or has a full disk. First match is the `status`; every match is in `reasons`.
TEST_SWITCHES = ("OPERATOR_DRAFT_PREVIEW_OPEN", "OPERATOR_LLM_STUB")   # test / load-test switches that must never be on in production
def _ready_blockers():
    out = []
    b = index_build_state()
    if b["state"] == "building":
        out.append(("building_index", f"building index: the knowledge index is still being built after this start ({b.get('for_s', 0)} s so far). "
                                      "The app is up and /health answers; /ready turns 200 when the build is done."))
    elif b["state"] == "failed":
        out.append(("index_failed", f"the knowledge index failed to build at start ({b.get('error')}); see the service log, fix the cause and restart"))
    try:
        from . import storage_guard as _sg
        why = _sg.low_reason()
        if why: out.append(("storage_low", why))
    except Exception: pass
    try:
        from . import live_ops as _lo
        if _lo.production():
            on = [n for n in TEST_SWITCHES if (os.environ.get(n) or "").strip() == "1"]
            if on: out.append(("test_switch_on", "test switch on in production: " + ", ".join(on) + " must be unset (it opens draft previews "
                               "to anyone / swaps the real model for a canned one). Remove it from the environment and restart."))
    except Exception: pass
    return out
def _blocked_answer(bl):
    st = {}
    try:
        from . import storage_guard as _sg; st = {"storage": _sg.state()}
    except Exception: pass
    return {"ready": False, "status": bl[0][0], "reason": " | ".join(r for _, r in bl), "reasons": [r for _, r in bl],
            "blocked_by": [c for c, _ in bl], "index_build": index_build_state()["state"], **st}
def _ready_code(hit):
    """Status follows the cached body. A later file or test may replace the body without the code field; the body's ready flag is the answer."""
    return 200 if (hit or {}).get("ready", True) else 503

def _ready_hit_response(hit, age, jw, src):
    return _probe_stale("ready", age) or JSONResponse({**hit, "workers": jw, "workers_source": src, "age_s": round(age, 1)}, status_code=_ready_code(hit))

def _ready_cached():
    hit = _READY["body"]; age = time.time() - _READY["at"]
    if hit is not None and age < 0:   # the clock moved backwards: a cached "ready" must not be served forever
        _READY.update(at=0.0, body=None); hit = None
    if hit is not None:   # v4 B3: any age
        try: jw, src = _job_workers()
        except Exception: jw, src = 0, "error"
        if jw > 0 or _ready_code(hit) != 200:
            if age >= 5: _refresh_bg("ready", _ready_compute)
            return _ready_hit_response(hit, age, jw, src)   # a cached not-ready (pointer files) is served at once; the refresh is background
        if _leader_blip(src, age): return _blip_answer(hit, age)   # P0-11: a late heartbeat, not a lost leader
        _READY.update(at=0.0, body=None)
    return None
def ready():
    """C-05 / B-5: readiness is the PROCESS's, never the caller's. A signed-in member's request is bound to their own database and
    (empty) index, which made /ready 503 for every member; the checks now run with no tenant bound (the platform database and the
    owner index). P0-07: served from the last "ready" answer while a background refresh runs (route: ready_route)."""
    bl = _ready_blockers()
    if bl:
        _READY.update(at=0.0, body=None); return JSONResponse(_blocked_answer(bl), status_code=503)
    hit = _READY["body"]; age = time.time() - _READY["at"]
    if hit is not None and age < 0:   # the clock moved backwards: a cached "ready" must not be served forever
        _READY.update(at=0.0, body=None); hit = None
    if hit is not None:   # v4 B3: any age
        # P0-06 / AG-35: a cached "ready" is served only while the job-worker source is still fresh (a cheap heartbeat read). A stale
        # leader makes this call recompute: workers 0, not ready, not cached.
        try: jw, src = _job_workers()
        except Exception: jw, src = 0, "error"
        if jw > 0 or _ready_code(hit) != 200:
            if age >= 5: _refresh_bg("ready", _ready_compute)
            return _ready_hit_response(hit, age, jw, src)
        if _leader_blip(src, age): return _blip_answer(hit, age)   # P0-11: a late heartbeat, not a lost leader
        _READY.update(at=0.0, body=None)
    code, body = _ready_compute()
    return JSONResponse(body, status_code=code)
def _ready_compute():
    from . import tenancy as _tn
    bl = _ready_blockers()   # also on the background refresh: a gate that closed since the last answer clears the cached "ready"
    if bl:
        _READY.update(at=0.0, body=None); return 503, _blocked_answer(bl)
    tok = _tn._CUR.set(None); dtok = db.bind(__import__("pathlib").Path(db.DB))
    try:
        jw, src = _job_workers()
        checks = {"db": bool(db.q("SELECT 1 x", one=True)), "index": index.get_index().N > 0, "workers": jw, "workers_source": src,
                  "embeddings": STATE["embeddings"], "llm": llm.ready_state(), **_live_status()}   # audit 596 item 26: disabled (config) | no_key | unreachable | ...
    finally: db.unbind(dtok); _tn._CUR.reset(tok)
    try:
        from . import storage_guard as _sg; checks["storage"] = _sg.state()   # audit 596 item 15: free space is part of the answer
    except Exception: checks["storage"] = {"ok": None}
    try:   # R13 / B6: LFS payloads still pointer files (git lfs install never ran) are said plainly, with the fix, and are not "ready"
        from . import lfs_check as _lfs
        _ls = _lfs.state()
        checks["lfs"] = {k: _ls[k] for k in ("required", "pointers", "missing", "filters_installed", "ok")}
        if _ls.get("message"): checks["lfs"]["message"] = _ls["message"]
        # review of 5f971863, item 15: one word for the store's hydration (the cheap form of scripts/ks_hydration_check.py)
        checks["ks_hydration"] = "pointer_files" if _ls.get("pointers") else "missing_files" if _ls.get("missing") else "ok"
    except Exception:
        _ls = {}
        checks["ks_hydration"] = "unknown"
    # A missing required file is just as unusable as a Git LFS pointer. A stale
    # worker heartbeat may be tolerated only while the library remains healthy.
    library_ok = checks["ks_hydration"] == "ok" and _ls.get("ok") is True
    ok = checks["db"] and checks["index"] and checks["workers"] > 0 and library_ok
    if not library_ok:
        checks["reason"] = _ls.get("message") or "Could not verify the required knowledge files."
    if not ok and checks["db"] and checks["index"] and library_ok:
        hit = _READY["body"]; age = time.time() - _READY["at"]
        if hit is not None and _leader_blip(src, age):
            return 200, {**hit, "workers_source": "leader_stale", "age_s": round(age, 1)}   # the cache and its age are left as they are
    code = 200 if ok else 503
    body = {"ready": ok, **checks}
    # A not-ready answer caused by incomplete files is cached too: the next probe serves it at once and refreshes in the
    # background (C-24). A not-ready answer because the leader is gone is not cached, so the next call recomputes (P0-11).
    if ok or not library_ok: _READY.update(at=time.time(), body=body, code=code)
    else: _READY.update(at=0.0, body=None, code=503)
    return code, body
def _sys_metrics():
    """Box disk/memory, job queue depth and this process's role (ent-v1 /readyz and the owner command centre tiles)."""
    import shutil as _sh, os as _os
    from . import leader as _ld
    out = {"pid": _os.getpid(), "role": _ld.role(), "threads": threading.active_count()}
    try: du = _sh.disk_usage(str(config.DATA_DIR)); out["disk_free_mb"] = du.free // 2**20; out["disk_used_pct"] = round(100 * du.used / du.total, 1)
    except Exception: out["disk_free_mb"] = None
    try:
        mi = {l.split(":")[0]: int(l.split()[1]) for l in open("/proc/meminfo") if l.split(":")[0] in ("MemAvailable", "MemTotal")}
        out["mem_avail_mb"] = mi["MemAvailable"] // 1024; out["mem_total_mb"] = mi["MemTotal"] // 1024
    except Exception: out["mem_avail_mb"] = None
    try: out["queue_depth"] = (db.q("SELECT COUNT(*) n FROM jobs WHERE status IN ('queued','running')", one=True) or {}).get("n", 0)
    except Exception: out["queue_depth"] = None
    out["job_workers"], out["job_workers_source"] = _job_workers()   # honesty1: one leader-aware count for every tile
    try: out["cluster"] = _ld.cluster()   # audit fix: the cluster view (leader lock + heartbeat)
    except Exception: pass
    return out
READY_MIN_DISK_MB = int(os.environ.get("OPERATOR_READY_MIN_DISK_MB", "500"))
READY_MIN_MEM_MB = int(os.environ.get("OPERATOR_READY_MIN_MEM_MB", "300"))
_READYZ = {"at": 0.0, "body": None}   # C-24: a 200 is cached for 5 s; a 503 is never cached
def _readyz_compute():
    from . import readiness as _rd
    m = _sys_metrics()
    try: dbok = bool(db.q("SELECT 1 x", one=True))
    except Exception: dbok = False
    return _rd.ready_report(m, dbok, app=app)
@app.api_route("/readyz", methods=["GET", "HEAD"])   # bot-fix: uptime monitors probe with HEAD (was 405)
async def readyz():   # section 17: exact candidate, configuration (secret NAMES only), unavailable capabilities; 503 + reasons when not ready
    # C-24: async so a cached answer never waits for a threadpool slot behind page requests; the work runs in the pool only on a miss
    hit = _READYZ["body"]; age = time.time() - _READYZ["at"]
    if hit is not None:   # P0-07 / v4 B3: serve the last 200 at any age, refresh it in the background once it's 5 s old
        if age >= 5: _refresh_bg("readyz", _readyz_refresh)
        return _probe_stale("readyz", age) or JSONResponse({**hit, "age_s": round(age, 1)}, status_code=200)
    from starlette.concurrency import run_in_threadpool
    code, body = await run_in_threadpool(_readyz_compute)
    _READYZ.update(at=time.time(), body=body if code == 200 else None)
    return JSONResponse(body, status_code=code)
def _readyz_refresh():
    code, body = _readyz_compute()
    _READYZ.update(at=time.time(), body=body if code == 200 else None)
@app.get("/api/door")
def door():   # the locked public front door (public_proxy) answers this itself with public=true; direct/local access gets false
    return {"public": False}

_API_HEALTH = {}   # c87 E-18: the readiness payload (index size, model status) is cached per workspace for 15 s; uptime monitors use /healthz
def _health_detail_allowed(request):
    """Audit of 596beae5, item 22. In production (OPERATOR_ENV=production, or the public host) the ledger state, the cap, the chunk
    count and the model state are for the signed-in platform owner only; everyone else gets {"ok": true}. Outside production the full
    body is unchanged (local development and the test suite read it)."""
    from . import live_ops as _lo, public_edge as _pe
    if not (_lo.production() or _pe.public_host()): return True
    try: return _pe._platform_owner(request)
    except Exception: return False
@app.api_route("/api/health", methods=["GET", "HEAD"])   # bot-fix: HEAD probes
async def api_health(request: Request = None):   # C-24: async; a cache hit answers on the event loop, a miss computes in the threadpool
    from . import tenancy as _tn
    if request is not None and not _health_detail_allowed(request): return {"ok": True}   # no session cookie = no database read (public_edge does the same check)
    key = ((_tn.current() or {}).get("id") or "main"); hit = _API_HEALTH.get(key)
    if hit:   # P0-07 / v4 B3: serve the last answer at any age; refresh in the background once it's 15 s old
        if time.time() - hit[0] >= 15: _refresh_bg(f"api_health:{key}", _api_health_compute, key)
        return dict(hit[1])
    from starlette.concurrency import run_in_threadpool
    return await run_in_threadpool(_api_health_compute, key)
def _api_health_compute(key):
    out = {"ok": True, "brand": settings.get("brand"), "chunks": index.get_index().N, "llm": "available" if llm.available() else "unavailable", "ai": llm.status(), "embeddings": STATE["embeddings"]}   # c87 P2-3: no model id
    _API_HEALTH[key] = (time.time(), out); return dict(out)

# ---- auth ----
def _set_session_cookie(resp, t, remember=True):   # ux1: "keep me signed in" off -> a browser-session cookie
    resp.set_cookie("opai_session", t, httponly=True, samesite="lax", secure=auth.COOKIE_SECURE, max_age=int(auth.SESSION_TTL) if remember else None)
@app.post("/api/auth/login")
def login(request: Request, resp: Response, p: dict = Body(...)):
    username, password = p.get("username", ""), p.get("password", "")
    if not isinstance(username, str) or not isinstance(password, str) or not username or not password or len(username) > 200 or len(password) > 500:
        raise HTTPException(400, "Enter your email (or username) and password")
    username = username.strip()
    if username.lower() != username:   # ux1: members' sign-in names are stored lower-case; "Jane@Shop.com " must still work
        from . import tenancy as _tn
        if _tn.login_tenant(username.lower()): username = username.lower()
    remember = p.get("remember", True) is not False
    from .buyer import client_ip
    ip = client_ip(request)   # the real visitor behind the public proxy, so one member's typos can't lock everyone out
    dev = request.cookies.get(auth.DEVICE_COOKIE)   # a device this account has signed in on before is not shut out by someone else's wrong guesses
    wait = auth.throttled(ip, username, dev)
    if wait: raise HTTPException(429, auth.locked_msg(wait), headers={"Retry-After": str(wait)})
    from . import tenancy, mfa
    code = p.get("code") if isinstance(p.get("code"), str) and len(p.get("code") or "") <= 40 else None
    ten = tenancy.login_tenant(username)   # a buyer (client workspace) account: sign in inside that workspace only
    import contextlib
    client = bool(ten and ten.get("kind") == "client" and ten.get("status") == "active")
    with (tenancy.use(ten) if client else contextlib.nullcontext()):
        u, need = mfa.gate_login(username, password, code)   # master e3: a right password on a two-factor account still needs the code
        t = auth._session(u, f"T.{ten['id']}." if client else "") if u else None
    if not t and need:
        if code: auth.note_failure(ip, username, dev)   # a wrong code counts toward the same lockout as a wrong password
        raise HTTPException(401, mfa.WRONG_CODE if code else mfa.NEED_CODE, headers={"X-MFA-Required": "1"})   # sweep: a rejected code says so
    if not t:
        auth.note_failure(ip, username, dev); raise HTTPException(401, "Wrong username or password")
    auth.clear_failures(ip, username, dev, signin=True); auth.note_success(ip, username); _set_session_cookie(resp, t, remember)
    kd = auth.remember_device(username, dev)   # only after the whole sign-in (password and any code) succeeded
    if kd:   # "keep me signed in" off (a shared computer): the mark goes when the browser closes, like the session
        resp.set_cookie(auth.DEVICE_COOKIE, kd, httponly=True, samesite="lax", secure=auth.COOKIE_SECURE, max_age=auth.DEVICE_TTL if remember else None)
    return {"ok": True}
@app.post("/api/auth/logout")
def logout(request: Request, resp: Response):
    auth.end_session(request.cookies.get("opai_session") or request.headers.get("x-session")); resp.delete_cookie("opai_session", httponly=True, samesite="lax", secure=auth.COOKIE_SECURE)   # C15: same flags as login
    return {"ok": True}
@app.post("/api/auth/sessions/revoke-others")
def revoke_other_sessions(request: Request):
    u = auth.current(request)
    if not u: raise HTTPException(401, "Sign in first")
    n = auth.end_other_sessions(u["id"], request.cookies.get("opai_session") or request.headers.get("x-session"))
    db.audit(u["username"], "signed_out_other_devices", u["username"], f"{_pl.n(n, 'session')} ended")
    return {"ok": True, "ended": n}
@app.get("/api/config")
def cfg():
    out = {"brand": settings.get("brand"), "rubrics": {k: v["label"] for k, v in RUBRICS.items()}, "lead_questions": sales.QUESTIONS}
    from . import tenancy as _tn
    if not _tn.is_client(): out.update(llm=llm.available(), ads_mode=ads_mod.MODE)   # L-07 / E-27: members get no model state
    return out
@app.get("/api/corpus")
def corpus_stats(request: Request):
    if _anon(request): raise HTTPException(401, "Sign in first.")   # launch FINAL A-5: no internal stats to logged-out visitors
    st = corpus.stats()
    if (auth.current(request) or {}).get("role") == "owner": return st
    from . import source_names   # v5 G1.12: corpus ids and labels can carry a course-brand name; non-owners get neutral ones
    return source_names.neutral(st)
@app.get("/api/kb")
def kb_status(u=Depends(R("settings"))):
    """Owner-only: extended KB per corpus, the third-party switch, and the real method sources (never shown to students)."""
    from . import kb_sources
    st = corpus.kb_stats()
    for cid, meta in kb_sources.CORPORA.items():
        st[cid].update(method_internal=meta["method_internal"], author=meta["author"], source=meta["source"])
    from . import provenance
    from collections import Counter
    prov = Counter(d.get("provenance") or provenance.UNCONFIRMED for d in corpus.list_documents())
    return {"third_party_public_enabled": config.KB_THIRD_PARTY_PUBLIC, "corpora": st,
            # provenance (owner-only): which material MBang has confirmed as his own; basis per named method (open question, SPEC §10)
            "provenance": {"documents": dict(prov), "methods": [{"key": k, "label": v[1], "provenance": v[2], "basis": v[3]} for k, v in provenance.METHODS.items()]},
            "note": "licence_pending = third-party public material, live since Junior switched it on (21 Oct 13:10); paid or student-facing use is pending clearance by MBang or Junior. Students only ever see neutral method labels."}
@app.get("/api/owner/notes")
def owner_notes(q: str = "", k: int = 5, u=Depends(R("settings"))):
    """Owner-only: search the visibility=owner_only docs (the private 1-1 call notes). They are never in the shared index, so
    students, coaches, setters and closers can't retrieve, cite or open them; only this owner endpoint reads them."""
    from . import kb_sources
    docs = [d for d in kb_sources.list_documents(include_owner_only=True) if d.get("visibility") == kb_sources.OWNER_ONLY]
    qt = set(index.tokens(q)) if q else set()
    hits = []
    for d in docs:
        for c in corpus.chunk_document(d):
            sc = len(qt & set(index.tokens(c.text))) if qt else 0
            hits.append((sc, c))
    hits.sort(key=lambda x: -x[0])
    db.audit(u["username"], "owner_notes_read", "owner_only", q[:100])
    from . import server_paths as _sp   # audit 596 item 22: a title or a note that quotes a server path shows the file name, never the host's folders
    return _sp.scrub_host_paths({"visibility": "owner_only", "docs": [d["title"] for d in docs],
            "results": [{"title": c.title, "lines": f"{c.line_start}-{c.line_end}", "score": sc, "text": c.text} for sc, c in hits[:max(1, min(k, 20))]]})
SOURCE_MAX_LINES = 60   # F-140: one read shows at most this many lines, even for the owner

@app.get("/api/source")
def source(doc: str = "", start: int = 1, end: int = 0, u=Depends(R("source"))):
    """One corpus document by its doc_id, for owner-workspace staff only (F-140: logged out 401, member workspaces 403).
    Callers never send or receive a server path."""
    allowed = {d["doc_id"]: d for d in corpus.list_documents()}   # only switched-on corpora are servable
    if doc not in allowed: raise HTTPException(403, "not a corpus file")
    path = allowed[doc]["path"]
    lic = allowed[doc].get("licence_status", "owner")
    lines = open(path, errors="ignore").read().splitlines(); start = max(1, start); end = end or start + 30
    end = max(start, min(end, start + SOURCE_MAX_LINES - 7))   # the 3 lines of context either side count towards the 60
    lo, hi = max(1, start - 3), min(len(lines), end + 3)
    from . import knowledge_store as _ks
    shown = _ks.display_path(path, outside_view=allowed[doc].get("title") or doc)
    return {"path": shown, "from": lo, "to": hi, "highlight": [start, end], "lines": [scrub_ref(l, lic) for l in lines[lo - 1:hi]]}

# ---- agents ----
COACH_PER_WS = max(1, int(os.environ.get("OPERATOR_COACH_RUNS_PER_WORKSPACE", "2")))   # Launch ONE A-14 / NR-90
COACH_BUSY = "I'm still working on your last two questions. I'll start this one in a moment."
_COACH_RUNS, _COACH_L = {}, threading.Lock()

def _coach_slot():
    from . import tenancy as _tn
    t = _tn.current(); k = (t or {}).get("id") or "owner"
    with _COACH_L:
        if _COACH_RUNS.get(k, 0) >= COACH_PER_WS: raise HTTPException(429, COACH_BUSY, headers={"Retry-After": "5"})
        _COACH_RUNS[k] = _COACH_RUNS.get(k, 0) + 1
    done = []
    def release():   # idempotent: the run's own finally and a failed launch may both call it
        with _COACH_L:
            if done: return
            done.append(1); _COACH_RUNS[k] = max(0, _COACH_RUNS.get(k, 1) - 1)
    return release

def _coach_gated(release, *a, **kw):
    try: return coach.run(*a, **kw)
    finally: release()

@app.get("/api/coach/still/{token}")
def api_coach_still(token: str, u=Depends(R("coach"))):
    """visual 16 Nov: a programme-library still on the sources card. The token is sealed by this server (no path / id / hash in
    clear); the still is re-checked (licence switch, show_ok, brand flags, banned marks, sha256) on every fetch. 404 otherwise."""
    from . import visual_knowledge as _vk
    got = _vk.serve_still(token[:200])
    if not got: raise HTTPException(404, "Not found")
    return Response(got[0], media_type=got[1], headers={"Cache-Control": "private, max-age=3600", "X-Content-Type-Options": "nosniff"})

@app.post("/api/coach")
def api_coach(p: dict = Body(...), u=Depends(R("coach"))):
    question = V.s(p, "question", maxlen=4000).strip()
    if not question: raise HTTPException(400, "Type a question first")
    from . import control_intent as _ci
    if _ci.parse(question):   # L-01: pause / stop / resume typed in the coach box are free at any balance, no model call
        return {"run_id": launch(_ci.run_as_answer, question, u["username"]), "ai": "on"}
    from . import identity_q as _iq
    if _iq.is_identity(question):   # C-10 / N-1: identity questions get the fixed answer, free, no model call
        return {"run_id": launch(_iq.run_as_answer, question, u["username"]), "ai": "on"}
    from . import credits as _crq; _crq.require("coach_answer")   # F-002: 0 credits -> 402 with the M-1 message, never a template answer
    history = V.l(p, "history")
    no_budget = llm.budget_zero()   # A1: the ledger's gate (activation or standing approval), not a hidden per-workspace setting
    release = _coach_slot()
    try: rid = launch(_coach_gated, release, question, history, u["username"], no_budget=no_budget)
    except Exception: release(); raise
    if no_budget: ai = "DEMO pass on the owner's budget" if __import__("operator_ai.demo_ai", fromlist=["on"]).on() else "off (budget 0)"
    else: ai = "on" if _coach_ai_state()["on"] else "off (AI spending not approved)"
    return {"run_id": rid, "ai": ai}

COACH_AI_OFF = "AI answers are paused right now. You can still ask a question, but the guidance may be shorter."
def _coach_ai_state():
    """P6: on only when a real member call could actually go out now (budget set AND the spend ledger would let it through).
    The member never sees the ledger's reason (it names the provider); the owner reads it on the spend page."""
    if llm.budget_zero(): return {"on": False, "message": COACH_AI_OFF}
    why = llm.spend_block_reason("chat")
    if not why:
        if llm._meter_over():   # t930u: the daily token meter can turn writing off while the spend ledger still says on
            return {"on": False, "message": "AI answers are paused for today: this workspace has reached today's usage limit.", "paused": "meter"}
        return {"on": True, "message": None}
    from . import ai_ledger as _al   # FINAL B1: a cap hit says "paused, back tomorrow" plainly
    return {"on": False, "message": _al.member_pause_message(why) or COACH_AI_OFF, **({"paused": "today"} if _al.member_pause_message(why) == _al.PAUSE_TODAY else {})}

@app.get("/api/owner/ai-health")
def api_health_owner(u=Depends(R("settings"))):
    """D8: the owner Plan page's AI status and model. They read '…' forever: on the public host /api/health is cut to {ok} (public_edge),
    so the page needs its own signed-in route. No secrets, no model call."""
    st = llm.ai_state("chat")
    return {"ai": {"on": bool(st["on"]), "label": "On" if st["on"] else (st.get("reason") or "Off")},   # c87 P2-3: no model id on any page
            "llm": "available" if st["on"] else "unavailable"}
@app.get("/api/coach/status")
def api_coach_status(u=Depends(R("coach"))):
    return _coach_ai_state()
@app.post("/api/review")
def api_review(p: dict = Body(...), u=Depends(R("review"))):
    text = V.s(p, "text", maxlen=60000)
    kind = V.s(p, "kind", "auto", maxlen=40) or "auto"
    from . import review_input as _ri
    link, fetched = _ri.link_of(text), None
    if link:   # retest 29b01706 #4/#5 (G15/G16): review what is AT the link; a link that can't be opened is never scored or charged
        try: fetched = _ri.resolve(link)
        except _ri.Unfetchable as e:
            db.audit(u["username"], "review_unfetchable", (link or "")[:120], e.reason or "unfetchable")
            from . import credits as _crn; _crn.no_charge("Work review: the link couldn't be opened")   # G18: said in the history
            raise HTTPException(422, e.msg)   # no run, nothing scored, 0 credits; the page shows this line as it is
        text = fetched["text"]
        if kind == "auto" and fetched["kind"] == "video":
            # t985u: a call recording (Fathom, Read.ai, Zoom, Grain, Gong, or any video whose words are a two-sided conversation) is
            # reviewed as a sales call; it used to be scored as a VSL script.
            from . import rubrics as _rb
            kind = "sales_call" if (_rb.is_call(text) or _re.search(r"(?i)//(?:[\w-]+\.)*(?:fathom\.video|fathom\.ai|read\.ai|zoom\.us|grain\.com|gong\.io)/", link or "")) else "vsl"
    if len(text.strip()) < 20 or _ri.words(_ri.URL.sub(" ", text)) < _ri.MIN_WORDS:   # G16: under 15 real words: ask for the work, no run
        raise HTTPException(400, f"Paste more of the work to review: at least {_ri.MIN_WORDS} words of copy, or a link to the page or video. Nothing was charged.")
    from . import credits as _crq; _crq.require("ad_review")   # F-002
    out = {"run_id": launch(reviewer.run, text, kind, u["username"], **({"source": fetched["url"]} if fetched else {}))}   # P1-2: a fetched page
    if fetched: out["fetched"] = {"url": fetched["url"], "kind": fetched["kind"], "title": fetched.get("title") or "", "words": fetched["words"]}
    return out
@app.post("/api/sales/qualify")
def api_sales(p: dict = Body(...), u=Depends(R("sales"))):
    if p.get("lead_id"):
        l = db.q("SELECT * FROM leads WHERE id=?", (V.i(p, "lead_id", lo=1),), one=True)
        if not l: raise HTTPException(404, "lead not found")
        p = {"id": l["id"], "name": l["name"], "email": l["email"], "source": l["source"], "message": l["message"], "answers": json.loads(l["answers"] or "{}"), "demo": l["demo"]}
    elif not V.s(p, "name", maxlen=200).strip(): raise HTTPException(400, "Lead name required")
    else: V.scalars(p, ("name", "email", "source", "message"), maxlen=5000)
    return {"run_id": launch(sales.run, p)}
@app.post("/api/onboarding")
def api_onb(p: dict = Body(...), u=Depends(R("onboarding"))):
    V.scalars(p, ("name", "email", "offer", "niche", "goal", "monthly_goal", "start", "coach"), maxlen=2000)
    if not V.s(p, "name").strip(): raise HTTPException(400, "Student name required")
    return {"run_id": launch(onboarding.run, p)}
@app.post("/api/accountability")
def api_acc(p: dict = Body(default={}), u=Depends(R("accountability"))): return {"run_id": launch(accountability.run, V.i(p, "limit", lo=1, hi=10000))}


def _fulfilment_client(u, source, client_id):
    """Resolve an exact, active client. Do not use the conversational fuzzy name matcher."""
    from . import client_memory, tenancy
    if source == "my_clients":
        client_memory._init()
        row = db.q("SELECT id, name, profile FROM client_profiles WHERE owner=? AND id=? AND status='active'",
                   (u["username"], client_id), one=True)
    elif source == "academy" and not tenancy.is_client():
        row = db.q("SELECT id,name FROM clients WHERE id=?", (client_id,), one=True)
    else:
        row = None
    if not row or str(row["id"]) != client_id:
        raise HTTPException(404, "That client isn't available. Refresh your client list.")
    return row


@app.get("/api/fulfilment/latest")
def latest_fulfilment(client_id: str, source: str, u=Depends(auth.require("fulfilment"))):
    client = _fulfilment_client(u, source, client_id)
    # New packs are bound to an immutable profile ID. For pre-ID work,
    # use the saved name only when there is one unambiguous match.
    legacy = False
    if source == "my_clients":
        names = db.q("SELECT owner FROM client_profiles WHERE name=? LIMIT 2", (client["name"],))
        legacy = len(names) == 1 and names[0]["owner"] == u["username"]
    else:
        legacy = len(db.q("SELECT id FROM clients WHERE name=? LIMIT 2", (client["name"],))) == 1
    row = db.q("""
        SELECT id FROM runs WHERE agent='fulfilment' AND status='done'
          AND json_valid(output) AND json_valid(input)
          AND ((json_extract(input,'$.client_id')=? AND json_extract(input,'$.client_source')=?)
            OR (? AND subject=? AND json_extract(input,'$.name')=? AND json_type(input,'$.client_id') IS NULL))
        ORDER BY id DESC LIMIT 1""", (client_id, source, legacy, client["name"], client["name"]), one=True)
    if not row:
        return None
    run = run_detail(row["id"], u)
    # Never return the original request, prompts, trace, or retrieved evidence.
    # The view needs the saved assumptions and the public sections of the pack.
    result = {k: run.get(k) for k in ("id", "agent", "title", "status", "started", "finished")}
    saved = run.get("input") or {}
    figures = saved.get("model") if isinstance(saved, dict) else None
    if isinstance(figures, dict):
        from .client_forecast import DEFAULTS
        result["input"] = {"model": {k: v for k, v in figures.items() if k in DEFAULTS and isinstance(v, (float, int))}}
    output = run.get("output")
    if not isinstance(output, dict):
        raise HTTPException(503, "This saved pack could not be opened. Please try again.")
    result["output"] = {k: output[k] for k in ("model", "pack", "queued", "report_id", "fallback") if k in output}
    diagnosis = output.get("bottleneck")
    if isinstance(diagnosis, dict) and diagnosis.get("next_step"):
        result["output"]["bottleneck"] = {k: diagnosis.get(k) for k in ("stages", "bottleneck", "next_step")}
    # The badge uses only whether the saved build used writing. Do not expose provider names.
    result["llm"] = ["writing"] if run.get("llm") else []
    return result


@app.post("/api/fulfilment")
def api_ful(p: dict = Body(...), u=Depends(R("fulfilment"))):
    V.scalars(p, ("name", "email", "offer", "niche", "goal", "monthly_goal", "price", "start"), maxlen=4000)
    if "client_id" in p or "client_source" in p:
        key = V.s(p, "client_id", maxlen=128, required=True)
        profile = _fulfilment_client(u, V.s(p, "client_source", maxlen=25), key)
        if p.get("name") != profile["name"]:
            raise HTTPException(409, "This client changed. Refresh before building the pack.")
        p = {**p, "client_id": key}
        if "profile" in profile:
            from . import client_pack
            try:
                saved = json.loads(profile["profile"] or "{}")
            except ValueError:
                saved = None
            if not isinstance(saved, dict):
                raise HTTPException(503, "The saved brief is unavailable. Please check this client in My clients.")
            for field in client_pack.FIELDS:
                p.pop(field, None)
            p.update(client_pack.confirmed(saved))
    try:
        p = fulfilment.validated(p)
    except ValueError as exc:
        raise HTTPException(422, str(exc)) from exc
    return {"run_id": launch(fulfilment.run, p)}
# ---- diagnostic engine + self-critique (SPEC_MBANG_v2 M2/M3): deterministic, zero AI calls ----
def _with_sources(o):
    """Add a doc_id to every benchmark/rule citation whose file is a live corpus document, so the UI can open the line through /api/source."""
    from . import diagnostic
    allowed = {d["path"]: d["doc_id"] for d in corpus.list_documents()}
    def walk(x):
        if isinstance(x, dict):
            if x.get("file") and x.get("line") and "quote" in x:
                p = str(diagnostic._src(x["file"]))
                if p in allowed: x["doc_id"] = allowed[p]
            for v in x.values(): walk(v)
        elif isinstance(x, list):
            for v in x: walk(v)
        return x
    return walk(o)
@app.get("/api/diagnostic/demo")
def diag_demo(u=Depends(R("diagnostic"))):
    from . import diagnostic, live_ops, tenancy
    if tenancy.is_client():   # P9 #7: a member starts blank (their own numbers); never the owner's tracker-shaped prefill or the DEMO set
        return {"label": "Start with your own numbers.", "demo": False, "outbound": {}}
    if live_ops.real(): return live_ops.prefill("diagnostic")      # real owner: their own funnel, never the DEMO set
    return diagnostic.DEMO_INPUT
@app.get("/api/diagnostic/prefill")
def diag_prefill(u=Depends(R("diagnostic"))):
    """Numbers already on file (profile, check-ins, CRM, calls). The form stays editable. Never the demo set."""
    from . import bottleneck_scan
    try:
        scan = bottleneck_scan.gather(u)
        return bottleneck_scan.form_input(scan)
    except Exception:
        return {"demo": False, "label": "Start with your own numbers.", "outbound": {}, "webinar": {}, "ads": {}, "sources": [], "asks": []}
@app.get("/api/owner/web-self-test")
def web_self_test(u=Depends(R("owner"))):
    """Owner-only: recent link fetches and the browser pool. No query strings, tokens, or page text."""
    if u.get("role") != "owner":
        raise HTTPException(403, "owner only")
    from . import browser_pool, web_fetch
    return {"ok": True, "pool": browser_pool.status(), "recent": web_fetch.recent()}
@app.post("/api/diagnostic")
def api_diag(p: dict = Body(...), u=Depends(R("diagnostic"))):
    from . import diagnostic
    if not any(isinstance(p.get(k), dict) and p.get(k) for k in ("outbound", "webinar", "ads")):
        raise HTTPException(400, "Send at least one of outbound / webinar / ads with numbers")
    for k in ("outbound", "webinar", "ads", "economics"):
        if k in p and not isinstance(p[k], dict):
            raise HTTPException(400, "Enter a set of numbers for each funnel.")
    for group, keys in (("outbound", ("sent","opened","quality_conversation","link_sent","booked","showed","closed")),
                        ("webinar", ("page_visitors","registrations","attendees","sales")),
                        ("ads", ("impressions","clicks","spend","leads","booked_calls","purchases","cash_collected","target_cpl","target_cpa"))):
        section = p.get(group, {})
        for field in keys:
            if section.get(field) not in (None, "") and diagnostic._num(section,field) is None:
                raise HTTPException(400, "Check "+field.replace("_"," ")+". Use non-negative numbers and whole counts.")
    out = diagnostic.diagnose(p)
    if any(row.get("invalid") and row["key"] in ("close_rate","show_rate","ctr","optin_rate","webinar_show_rate","webinar_close_rate") for row in out["unknowns"]["stages"]):
        raise HTTPException(400, "A later count exceeds its starting count. Use the same group and dates for each step.")
    db.audit(u["username"], "diagnostic", "demo" if out["demo"] else "input", f"bottleneck={(out['bottleneck'] or {}).get('key')}")
    return _with_sources(out)
@app.post("/api/critique")
def api_critique(p: dict = Body(...), u=Depends(R("critique"))):
    from . import critique
    text = V.s(p, "text", maxlen=60000).strip()
    if len(text) < 10: raise HTTPException(400, "Paste the draft (10+ characters)")
    cap = min(int(settings.get("critique_max_rewrites", critique.MAX_REWRITES)), critique.MAX_REWRITES)
    budget = int(settings.get("critique_token_budget", 0))   # 0 = no AI budget approved: rewrite slots stay inactive
    out = critique.run(text, V.s(p, "kind", "auto", maxlen=40) or "auto", rewriter=None, max_rewrites=cap, token_budget=budget)
    out["ai"] = {"on": bool(_coach_ai_state()["on"]), "used": False}   # G32: the one member-AI gate; this check itself never calls AI or charges
    if out["status"] == "needs_human":
        db.audit(u["username"], "critique_needs_human", out["kind"], "; ".join(f["label"] for f in out["failing"])[:500])
    out = _with_sources(out)
    if u["role"] != "owner":   # v5 G1.2
        from . import brand_rule
        out = brand_rule.member_obj(out)
    return out
# ---- M5 part 1: student coaching mode (line-level fixes, zero AI) ----
@app.get("/api/coaching/demo")
def api_coaching_demo(u=Depends(R("coaching"))):
    from . import coaching, live_ops, tenancy
    if tenancy.is_client():   # P8 #5: a member gets the kinds list for the Coaching page, never the owner's live data or examples
        return {"label": "Paste your own draft.", "kinds": coaching.KINDS, "examples": []}
    if live_ops.real(): return {**live_ops.prefill("coaching"), "kinds": coaching.KINDS}
    return {"label": coaching.DEMO_LABEL, "kinds": coaching.KINDS, "examples": [{"kind": k, "label": f"DEMO · {coaching.KINDS[k]}", "text": t} for k, t in coaching.DEMOS.items()]}
@app.post("/api/coaching")
def api_coaching(p: dict = Body(...), u=Depends(R("coaching"))):
    from . import coaching, critique
    text = V.s(p, "text", maxlen=100000).strip()
    if len(text) < 10: raise HTTPException(400, "Paste your draft (10+ characters)")
    if len(text) > 20000: raise HTTPException(400, "Too long: paste one asset at a time (20,000 characters max)")
    cap = min(int(settings.get("critique_max_rewrites", critique.MAX_REWRITES)), critique.MAX_REWRITES)
    out = coaching.review(text, V.s(p, "kind", "auto", maxlen=40) or "auto", max_rewrites=cap, token_budget=int(settings.get("critique_token_budget", 0)))
    db.audit(u["username"], "coaching_review", out["kind"], f"score={out['score']} fixes={len(out['line_fixes'])} demo={bool(p.get('demo'))}")
    out = _with_sources(out)
    def neutral(x):   # internal folder names never reach the student UI; the cite keeps title, timestamp, line and quote
        if isinstance(x, dict): return {k: (v.replace("refs/mbang_kajabi/", "kajabi/") if k == "file" and isinstance(v, str) else neutral(v)) for k, v in x.items()}
        if isinstance(x, list): return [neutral(v) for v in x]
        return x
    out = neutral(out)
    if u["role"] != "owner":   # v5 G1.2: no person or course-platform name in a non-owner's coaching review (labels, titles, file folders)
        from . import brand_rule
        out = brand_rule.member_obj(out)
    return out
# ---- M4 webinar chain: DEMO student, templates from the owner's material, drafts to the queue, static previews only ----
@app.post("/api/chain/webinar")
def api_chain(p: dict = Body(default={}), u=Depends(R("chain"))):
    from . import webinar_chain
    st = {k: v for k, v in V.d(p, "student").items() if k in webinar_chain.DEMO_STUDENT and k not in ("demo", "label")}
    from . import live_ops
    if live_ops.real():   # real owner: the chain runs on the owner's own offer (offer doc + Live), drafts to the real queue
        return {"run_id": launch(webinar_chain.run, {**live_ops.chain_student(), **st, "demo": False}, by=u["username"])}
    return {"run_id": launch(webinar_chain.run, {**st, "demo": True}, by=u["username"])}
@app.get("/api/chain/preview/{name}")
def chain_preview(name: str, u=Depends(R("chain"))):
    import re as _re
    from . import webinar_chain
    if not _re.fullmatch(r"\d+_(registration_page|thank_you_page)\.html", name): raise HTTPException(404, "no such preview")
    f = webinar_chain.preview_dir() / name
    if not f.exists(): raise HTTPException(404, "no such preview")
    return HTMLResponse(f.read_text(), headers={"Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; img-src data:", "X-Robots-Tag": "noindex"})
@app.post("/api/ads/run")
def api_ads(p: dict = Body(default={}), u=Depends(R("ads"))): return {"run_id": launch(ads_ops.run, None, V.s(p, "brief", maxlen=8000) or None, _ads_mode(p))}
def _ads_mode(p):
    m = V.s(p, "mode", "diagnose", maxlen=20) or "diagnose"
    if m not in ("diagnose", "propose", "build"): raise HTTPException(422, "mode must be diagnose, propose or build")
    return m
@app.get("/api/ads/account")
def ads_account(u=Depends(R("ads"))):
    from . import live_ops, connections
    if live_ops.real():   # real owner: no practice account in the real data; the live account needs the Meta login
        st = connections.status("meta_ads")[0]
        return {"account": None, "objects": [], "mode": "needs_login", "needs": st["needs"], "connection": st,
                "note": "The practice ad account lives in the pitch demo only. Add the Meta key in Connections; reads are insights-only."}
    a = ads_mod.get_adapter()
    created = {json.loads(x["result"]).get("id") for x in db.q("SELECT result FROM actions WHERE system='ads' AND op LIKE 'create_%' AND status='executed' AND result IS NOT NULL")}
    objs = [{**o, "origin": "created by agent (PAUSED on create)" if o["id"] in created else "existing DEMO campaign"} for o in a.list_objects()]
    return ads_mod.practice_payload({"account": a.account(), "objects": objs, "mode": ads_mod.MODE, "allowlist": sorted(ads_mod.ALLOWLIST)}, a.name == "mock")   # G26
@app.post("/api/demo/reset")
def demo_reset(u=Depends(R("demo"))):
    """Owner-only: reset the fictional DEMO workspace to a clean, believable story (no AI calls; old DEMO drafts archived, history kept)."""
    from . import demo_story
    out = demo_story.clean_story(u["username"], backup=demo_story.backup_db())
    _DASH.pop(str(db.path()), None)   # the cohort changed: re-score on the next dashboard read
    return out
@app.post("/api/ads/practice/reset")
def ads_practice_reset(u=Depends(R("ads"))):
    """Owner-only reset of the PRACTICE (mock) account. Refuses on anything but the mock adapter. Pending go-live items are archived, history kept."""
    from . import live_ops
    if live_ops.real(): raise HTTPException(403, "Pitch demo only: the practice ad account is not in your real workspace")
    a = ads_mod.get_adapter()
    if a.name != "mock": raise HTTPException(400, "Reset is only available on the practice (mock) account")
    out = a.reset_practice()
    db.x("UPDATE actions SET status='superseded' WHERE system='ads' AND adapter='mock' AND status IN ('awaiting_approval','approved')")
    db.x("UPDATE queue SET status='archived_demo' WHERE kind='ads-change' AND status IN ('pending','blocked_guardrail')")
    db.audit(u["username"], "ads_practice_reset", a.account_id, f"practice account restored to {out['objects']} seeded DEMO objects; pending go-live items archived")
    return out
_WEB_NUM = {"registrants": (0, 1_000_000, int), "days_left": (0, 365, int), "daily_registrations": (0, 100_000, float), "show_rate": (0, 1, float),
            "stay_to_pitch": (0, 1, float), "apply_rate": (0, 1, float), "length_min": (5, 600, int)}
def _web_input(p):
    """perfect-v1: Webinar ops input is checked before a run starts (junk like {"text": 5} used to start a run on defaults)."""
    if not isinstance(p, dict): raise HTTPException(422, "body must be a JSON object")
    out = {}
    for k, (lo, hi, cast) in _WEB_NUM.items():
        v = p.get(k)
        if v in (None, ""): continue
        if isinstance(v, bool): raise HTTPException(422, f"{k} must be a number")
        try: v = cast(float(v))
        except (TypeError, ValueError): raise HTTPException(422, f"{k} must be a number")
        if k in ("show_rate", "stay_to_pitch", "apply_rate") and 1 < v <= 100: v = v / 100   # "25" typed as a percent
        if not (lo <= v <= hi): raise HTTPException(422, f"{k} must be between {lo} and {hi}")
        out[k] = v
    if p.get("mode") not in (None, "", "method", "scratch"): raise HTTPException(422, "mode must be method or scratch")
    if p.get("mode"): out["mode"] = p["mode"]
    if p.get("revise_run") not in (None, ""):
        try: out["revise_run"] = int(p["revise_run"])
        except (TypeError, ValueError): raise HTTPException(422, "revise_run must be a run id")
    for k, n in (("title", 200), ("attendees_csv", 2_000_000), ("instructions", 800)):
        v = p.get(k)
        if v is None: continue
        if not isinstance(v, str): raise HTTPException(422, f"{k} must be text")
        if v.strip(): out[k] = v.strip()[:n] if k in ("title", "instructions") else v[:n]
    return out
@app.post("/api/webinar")
def api_web(p: dict = Body(default={}), u=Depends(R("webinar"))):
    from . import live_ops
    w = _web_input(p if p is not None else {})
    return {"run_id": launch(webinar_ops.run, w or ({} if live_ops.real() else {"title": "DEMO webinar"}))}
@app.post("/api/demo/run")
def api_demo(u=Depends(R("demo"))): return {"run_id": launch(pipeline.demo_run)}

@app.get("/api/runs")
def runs(agent: str = "", limit: int = 50, students: bool = False, subject: str = "", u=Depends(R("coach"))):
    """students=1: only questions asked by students (live asks and the replayed DEMO story), not answer-eval probes or owner tests."""
    limit, _ = _page(limit, default=50)
    extra = sorted(RUN_ROLE_AGENTS.get(u["role"], set()))   # same rule as can_see_run (detail)
    mine = "" if u["role"] in ("owner", "coach") else " AND (subject=?" + (f" OR agent IN ({','.join('?' * len(extra))})" if extra else "") + ")"
    args = ([agent] if agent else []) + ([u["username"], *extra] if mine else []) + [limit]
    who = " AND (subject LIKE 'student%' OR subject=?)" if students else ""   # B12: a member's own questions count too (subject = their username)
    if students: args.insert(-1, u["username"])
    if subject: who += " AND subject=?"; args.insert(-1, subject)
    return db.q("SELECT id,agent,title,subject,status,started,finished,llm,CASE WHEN json_valid(input) THEN json_extract(input,'$.student') END asked_by,"
                " CASE WHEN json_valid(input) THEN json_extract(input,'$.replayed_from') END replayed_from FROM runs WHERE 1=1"
                + (" AND agent=?" if agent else "") + mine + who + " ORDER BY id DESC LIMIT ?", args)
def can_see_run(u, r):
    """Owner and coaches see every run. Everyone else sees runs they asked (subject = their username) plus, for setters and
    closers, the sales/webinar runs their tabs launch. Students see only their own."""
    if u["role"] in ("owner", "coach"): return True
    return (r.get("subject") or "") == u["username"] or r.get("agent") in RUN_ROLE_AGENTS.get(u["role"], set())
# F-022 / NR-78: what a member may receive for a coach answer. Search queries, provenance, coverage, method notes, excluded passages,
# memory flags, labels, citations and the model list stay in the saved run for the owner's audit only.
MEMBER_ANSWER_KEYS = ("answer", "mode", "replayed", "status", "cost_credits", "actions", "_run_id", "stills", "ai", "fallback", "fallback_label", "files", "title", "file_build")   # P9 #3   # P8 #2: sealed still URLs only
MEMBER_RUN_KEYS = ("id", "agent", "title", "status", "started", "finished", "subject", "replayed_from")
MEMBER_DENY_KEYS = ("queries", "provenance", "coverage_signal", "method", "excluded", "unsourced_figures", "best_practice", "memory", "general_advice",
                    "label", "citations", "covered", "launch_state", "launch_reason", "missing_env", "vendor", "provider", "model", "llm", "trace")
def member_run_view(r):
    if not isinstance(r, dict) or r.get("agent") != "coach": return r
    out = r.get("output")
    if isinstance(out, dict):
        keep = {k: out[k] for k in MEMBER_ANSWER_KEYS if k in out}
        if isinstance(keep.get("answer"), str):
            from . import attribution as _atl; keep["answer"] = _atl.no_lessons_text(keep["answer"])   # live-fixes-4: no marker or provenance line in a member's coach answer
        if "stills" in keep:   # P8 #2: only our own sealed /api/coach/still/<token> URLs (brand re-checked on every fetch)
            from . import attribution as _at
            keep["stills"] = [x for x in (keep["stills"] if isinstance(keep["stills"], list) else []) if _at._still_ok(x)][:2]
            if not keep["stills"]: keep.pop("stills")
        rel = [x for x in (out.get("related") or []) if isinstance(x, str)][:4]   # plain follow-up suggestions only, never source passages
        if rel: keep["related"] = rel
        out = keep
    inp = r.get("input") if isinstance(r.get("input"), dict) else {}
    return {**{k: r.get(k) for k in MEMBER_RUN_KEYS if k in r}, "input": {k: inp[k] for k in ("question", "original_question") if k in inp}, "output": out}

RUN_STALE_S = int(os.environ.get("OPERATOR_RUN_STALE_S") or 1800)
@app.get("/api/runs/{rid}")
def run_detail(rid: int, u=Depends(R("coach"))):
    r = _run(rid)
    # t985u: a run cut off by a restart stayed "running" for ever, so the page polling it never stopped. After RUN_STALE_S with no
    # finish it is settled as an error (once), and the page shows its normal "didn't finish" message.
    if r and r.get("status") == "running" and time.time() - float(r.get("started") or 0) > RUN_STALE_S:
        if db.xn("UPDATE runs SET status='error', finished=? WHERE id=? AND status='running'", (time.time(), rid)):
            db.audit("system", "run_interrupted", f"run:{rid}", str(r.get("agent") or "")[:40])
        r = _run(rid)
    if not can_see_run(u, r): raise HTTPException(404, "run not found")   # 404, not 403: don't confirm another user's run exists
    from . import agent, attribution
    if agent._member_facing(u): return member_run_view(r)   # F-022: a member's coach answer is an allow-list; other runs go through the member filter as before
    return attribution.drop_source_paths(r)   # runs saved earlier carry them too, so this is done on read

# ---- burst + jobs ----
@app.post("/api/burst")
def api_burst(p: dict = Body(default={}), u=Depends(R("burst"))):
    n = max(1, min(1000, int(p.get("n", 500)))); return pipeline.burst(n, bool(p.get("use_ai", True)) and ai_budget() > 0)
@app.get("/api/burst/{batch}")
def api_burst_status(batch: str, u=Depends(R("burst"))): return pipeline.burst_report(batch)
@app.get("/api/jobs")
def api_jobs(u=Depends(R("dashboard"))):
    return {"counts": {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM jobs GROUP BY status")}, "workers": _job_workers()[0],
            "batches": db.q("SELECT batch, COUNT(*) n, MIN(created) started FROM jobs GROUP BY batch ORDER BY started DESC LIMIT 10")}

# ---- approval queue + actions ----
def queue_lane_ok(row, role):
    """perf1216 s6: the lane GET /api/queue shows each role, as one rule for the by-id routes too. A setter, closer or coach could
    read, rewrite, approve or reject a draft from another lane by its number."""
    kind, agent = str(row.get("kind") or ""), str(row.get("agent") or "")
    if role == "setter": return agent == "sales" and (kind == "reply" or kind.startswith("follow-up"))
    if role == "closer": return agent in ("sales", "webinar_ops") and (kind == "booking" or agent == "webinar_ops")
    if role == "coach": return agent in ("onboarding", "accountability", "fulfilment")
    return True

def _queue_user(qid: int, u=Depends(R("queue"))):
    row = db.q("SELECT kind, agent FROM queue WHERE id=?", (qid,), one=True)
    if row and not queue_lane_ok(row, u["role"]):
        from . import spend_guard as _SG
        if _SG.owner_only_kind(row["kind"]): return u          # the route's own owner-only refusal answers, with its own words
        raise HTTPException(403, "This item is not in your queue. The workspace owner, or the role it belongs to, decides it.")
    return u

def lead_lane_ok(row, role):
    """The routing GET /api/leads applies: setters work new and setter-routed leads, closers work closer-routed leads."""
    st = str(row.get("status") or "")
    if st == "suggested": return True          # found-for-you prospects are listed apart from the routed leads, for every leads role
    if role == "setter": return not st.startswith("routed:") or st.startswith("routed:setter")
    if role == "closer": return st.startswith("routed:closer")
    return True

def lead_user(lid: int, u=Depends(R("leads"))):
    row = db.q("SELECT status FROM leads WHERE id=?", (lid,), one=True)
    if row and not lead_lane_ok(row, u["role"]): raise HTTPException(404, "not found")
    return u

@app.get("/api/queue")
def queue(status: str = "", limit: int = 100, offset: int = 0, u=Depends(R("queue"))):
    kinds = {"setter": ("sales",), "closer": ("sales", "webinar_ops"), "coach": ("onboarding", "accountability", "fulfilment")}.get(u["role"])
    limit, offset = _page(limit, offset)
    where, args = [], []
    if u["role"] == "setter": where.append("(kind='reply' OR kind LIKE 'follow-up%')")          # setters work first replies + follow-ups
    if u["role"] == "closer": where.append("(kind='booking' OR agent='webinar_ops')")          # closers work bookings + webinar hand-offs
    from . import live_ops
    if live_ops.real() and not db.is_tenant_db(): where.append("COALESCE(demo,0)=0")            # row 36: the real queue only (owner DB). Audit fix: in a member's own workspace DB, items marked demo (e.g. a workspace named "Demo...") still show, with the DEMO pill
    if status: where.append("status=?"); args.append(status)
    else: where.append("status!='archived_demo'")
    if kinds: where.append(f"agent IN ({','.join('?' * len(kinds))})"); args += list(kinds)
    # sweep t981u: with no status filter, items still waiting for a decision come first. The page asks for the newest 300; once a workspace
    # had more than 300 newer decided items, an older item still waiting for approval never appeared and could not be approved.
    first = "" if status else f"CASE WHEN status IN ({','.join('?' * len(db.OPEN))}) THEN 0 ELSE 1 END, "
    rows = db.q("SELECT * FROM queue" + (" WHERE " + " AND ".join(where) if where else "") + f" ORDER BY {first}id DESC LIMIT ? OFFSET ?",
                args + ([] if status else list(db.OPEN)) + [limit, offset])
    from . import recipients as _rcp
    for r in rows:
        r["meta"] = json.loads(r["meta"] or "{}")
        if r.get("status") in db.OPEN and _rcp.problem(r):   # audit 596beae5 item 3: the card says so and Approve is disabled
            r["needs_recipient"] = True; r["approve_disabled"] = True; r["approve_disabled_reason"] = _rcp.NEEDS
    return rows
QUEUE_REVISE_SYS = ("You revise one draft message or asset that is waiting for human approval. Apply the member's instruction and return JSON only: "
    '{"body": "<the full revised draft>", "summary": "<one short line on what changed>"}. Keep the same recipient, purpose, facts, names, links and placeholders '
    "like {first name}. Never invent results, income figures, testimonials, guarantees, deadlines or scarcity; never claim to be a real named person; "
    "plain English, no hype. If the instruction asks for something the rules forbid, apply the rest and say so in summary.")
@app.post("/api/queue/{qid}/revise")
def queue_revise(qid: int, p: dict = Body(...), u=Depends(_queue_user)):
    """Customise with AI (t208u): rewrite a pending draft from a free-text instruction. It stays a pending draft (approval-gated); the earlier text is kept."""
    _input_types.text_fields(p, "instruction")   # audit 596 item 21: a list / number here was turned into text by str(); it is a 422
    instr = str(p.get("instruction") or "").strip()[:800]
    if not instr: raise HTTPException(400, "Tell me what to change, e.g. 'shorter and warmer, one question at the end'.")
    item = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    if not item: raise HTTPException(404)
    if item["status"] not in ("pending", "blocked_guardrail"): raise HTTPException(400, "Only drafts that are still waiting can be changed.")
    if item["kind"] in ("ex-setter-call", "ex-social_meta"):
        raise HTTPException(409, "This approval is for the original request. Reject it to start over.")
    if item["kind"].endswith("-change") or item["kind"] == "calendar-invite": raise HTTPException(400, "This is a system change, not a message, so it can't be rewritten.")
    if llm.budget_zero() or not (llm.available() or llm._proxied()): raise HTTPException(503, "AI is unavailable right now, so nothing was changed. Your draft is untouched; try again in a minute.")
    try:
        out, _secs = llm.chat(QUEUE_REVISE_SYS, f"INSTRUCTION: {instr}\nSUBJECT: {item.get('subject') or ''}\nDRAFT:\n{(item.get('body') or '')[:6000]}", json_mode=True, temperature=0.4, max_tokens=1800)
        o = json.loads(out) if isinstance(out, str) else out
        nb = str((o or {}).get("body") or "").strip()
    except Exception as e:
        raise HTTPException(503, "AI didn't answer this time, so nothing was changed. " + (llm.friendly(e) if hasattr(llm, "friendly") else ""))
    if not nb or nb == (item.get("body") or "").strip(): raise HTTPException(503, "AI didn't produce a change this time, so nothing was changed. Try rewording the instruction.")
    from .agent import _clean_keep_refs
    try: nb = _clean_keep_refs(nb, "outreach") or nb
    except Exception: pass
    meta = json.loads(item["meta"] or "{}")
    vs = meta.get("versions") or []; vs.append({"at": time.time(), "body": item.get("body") or "", "by": u["username"], "instruction": instr}); meta["versions"] = vs[-10:]
    meta["ai_revised"] = {"instruction": instr, "summary": str((o or {}).get("summary") or "")[:300], "at": time.time()}
    if db.xn("UPDATE queue SET body=?, meta=? WHERE id=? AND status IN ('pending','blocked_guardrail')", (nb, json.dumps(meta), qid)) == 0:   # decided while AI was rewriting:
        raise HTTPException(409, "This was approved or rejected while I was rewriting it, so I left it exactly as it was decided.")   # the approved text never changes
    db.audit(u["username"], "queue_ai_revise", str(qid), instr[:200])
    r = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True); r["meta"] = json.loads(r["meta"] or "{}")
    return r
def _delivery_fn(r):
    """The ONE delivery step an approved queue item gets (None when the app only marks it ready). Each is still behind its own gate.
    Phase 1: approved EMAIL drafts from the member agents (delivery_bridge.AGENTS) go through exec_hub email_send: live with the
    member's connected provider, labelled practice otherwise, never to demo/example addresses; other channels are not sent yet:
    channels_ext is live only with the box switch ON + vault keys (else mock); kb_bulk/ghl only apply after this approval;
    Instagram/outreach/booking-ladder is the mock adapter only (never email, never live Meta)."""
    meta = r.get("meta") or {}
    if r["agent"] == "operator_brain" and (meta.get("brain") or {}).get("op"):   # OB-4: the approved account change, read back
        from . import operator_brain; return "account change", operator_brain.deliver
    if r["agent"] in ("telegram", "slack", "email", "sms", "whatsapp", "webchat"):
        from . import channels_ext; return "message", channels_ext.deliver
    if r["agent"] == "kb_import":
        from . import kb_bulk; return "notes import", kb_bulk.apply
    if r["agent"] in ("ghl", "voice_setter"):
        from .adapters import ghl; return "CRM change", ghl.apply
    if r["agent"] in ("sales", "booking_ladder", "lead_rescue") and (meta.get("outreach_loop") or meta.get("channel") == "instagram" or meta.get("ladder")
                                                                     or meta.get("rescue") or (r.get("channel") or "").startswith("instagram")):
        from . import outreach_loop; return "Instagram DM (mock)", outreach_loop.deliver_instagram_mock
    from . import delivery_bridge   # Phase 1: approved email drafts from the member agents go out through exec_hub email_send (gated, read back)
    if delivery_bridge.applies(r): return delivery_bridge.kind(r), delivery_bridge.deliver_email   # Phase 1: email, sms, calendar, crm
    return None, None

def _run_delivery(r, by):
    from . import action_safety as _AS
    if r.get("agent") == "setter_review" and r["kind"] == "internal-review":
        r["delivery"] = "Review acknowledged. No contact was made and no appointment was booked."
        r["delivery_ok"] = True
        return r
    if r["kind"] == "ex-setter-call":
        # The winning tap is the only dispatcher. A status read or retry never calls again.
        result = (r.get("meta") or {}).get("call_result") or {}
        r["delivery"] = result.get("detail") or "Call unconfirmed. Check your CRM log."
        r["delivery_ok"] = bool(result.get("ok"))
        r["delivery_retry"] = False
        return r
    label, fn = _delivery_fn(r)
    if r["kind"] == "calendar-book":   # one calendar port: db.decide already booked it (or re-proposed a taken slot); say exactly what happened
        from . import calendar_port as _CP
        r["delivery"], r["delivery_ok"] = _CP.delivery_text(r["id"]); r["delivery_retry"] = False; return r
    if fn is None:
        if r["kind"] == "brain-draft":   # NEW-02: the card said exactly this; nothing is published or sent by approving it
            from . import operator_brain as _OB; r["delivery"] = _OB.DRAFT_APPROVED; r["delivery_ok"] = True; return r
        r["delivery"] = ("Approved. Running now: the goal carries out exactly this change and reads it back; see Goals for the result." if r["kind"] == "goal-external-change"
                         else "Executed on the MOCK adapter (revertible in Actions).") if r["kind"].endswith("-change") else ("NOT SENT: this kind of item isn't sent by the app yet; your approved draft is ready for you to send yourself.")
        r["delivery_ok"] = True; return r
    if not _AS.once(f"deliver:queue:{r['id']}:{(r.get('meta') or {}).get('delivery_failed', {}).get('attempts', 0)}", by):   # each attempt runs once, even across workers
        r["delivery"] = "Already delivered from your first tap; not sent again."; r["delivery_ok"] = True; return r
    d = _AS.safe_deliver(r, fn, label, by)
    r["delivery"] = d["text"]; r["delivery_ok"] = d["ok"]
    if "sent" in d: r["delivery_sent"], r["delivery_state"] = d["sent"], d.get("state")
    if not d["ok"]: r["delivery_retry"] = d.get("retry", True)
    return r

@app.post("/api/queue/{qid}/decide")
def decide(qid: int, p: dict = Body(...), u=Depends(_queue_user)):
    from . import action_safety as _AS
    if p.get("decision") not in ("approved", "rejected"): raise HTTPException(400, "decision must be approved or rejected")
    item = db.q("SELECT kind FROM queue WHERE id=?", (qid,), one=True)
    from . import spend_guard as _SG
    if item and _SG.owner_only_kind(item["kind"]) and u["role"] != "owner": raise HTTPException(403, "Only the workspace owner can approve this: it sends, spends or changes a connected account")
    if item and p["decision"] == "approved":
        _full = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
        from . import recipients as _rcp
        if _full and _full.get("status") in db.OPEN and _rcp.problem(_full):   # audit 596beae5 item 3: nobody to send it to
            db.audit(u["username"], "approve_refused_no_recipient", f"queue:{qid}", str(_full.get("recipient") or "")[:80])
            raise HTTPException(409, _rcp.REFUSAL)
        if _full and _full.get("status") == "blocked_guardrail" and p.get("body") is None:   # item 13: a held item is not approvable as it stands
            _g = (json.loads(_full.get("meta") or "{}").get("guardrail") or {})
            from .guardrails import plain_flags as _pf
            _p = _pf(list(dict.fromkeys(f["rule"] for f in _g.get("flags") or [])))   # plain_flags returns one sentence ("Held: ..."), not a list
            _why = (_p if isinstance(_p, str) else "; ".join(_p)).removeprefix("Held: ") or "the copy rules flagged it"
            db.audit(u["username"], "approve_refused_guardrail", f"queue:{qid}", _why[:300])
            raise HTTPException(409, f"This draft is held by the copy rules, so it was not approved: {_why}. Edit the wording, then approve.")
    try:
        with _SG.human_tap(u, "queue", f"queue:{qid}"):   # this request IS the person's tap on this one card
            r = db.decide(qid, p["decision"], u["username"], p.get("note", ""), p.get("body"))
    except PermissionError as e: raise HTTPException(403, str(e))
    if not r: raise HTTPException(404)
    r["meta"] = json.loads(r["meta"] or "{}") if isinstance(r.get("meta"), str) else (r.get("meta") or {})
    if r.get("already_decided") and (p["decision"] == "rejected") != (r.get("status") == "rejected"):
        # round on 53d72055, D-1: approve after a reject (or reject after an approve) answered 200 with the item, as if it had worked
        _was = "rejected" if r.get("status") == "rejected" else "approved"
        raise HTTPException(409, f"This draft was already decided ({_was}), so nothing changed.")
    if r.get("already_decided"):   # double tap / retry of the SAME decision: the first decision stands and nothing runs again
        r["delivery"] = "Nothing new: this was already decided, so nothing ran again."; r["confirmation"] = _AS.confirm(r); return r
    if r["status"] == "approved": _run_delivery(r, u["username"])
    r["confirmation"] = _AS.confirm(r, {"ok": r.get("delivery_ok", True), "text": r.get("delivery") or "", "retry": r.get("delivery_retry", True)} if r["status"] == "approved" else None)
    return r

@app.post("/api/queue/{qid}/cancel-send")
def cancel_send(qid: int, u=Depends(_queue_user)):
    """Phase 1: cancel an approved email that is held until its send time (a 24 h / 1 h reminder). Nothing is sent after this."""
    from . import delivery_bridge
    if not db.q("SELECT id FROM queue WHERE id=?", (qid,), one=True): raise HTTPException(404)
    if not delivery_bridge.cancel_scheduled(qid, u["username"]): raise HTTPException(409, "Nothing is waiting to send for this item.")
    return {"ok": True, "detail": "Cancelled. This email won't be sent."}

@app.post("/api/queue/{qid}/cancel-booking")
def cancel_booking(qid: int, u=Depends(R("queue"))):
    """The rollback for an approved booking made through the calendar port: removes it from the calendar it was booked on. Owner only."""
    from . import calendar_port as _CP
    if u["role"] != "owner": raise HTTPException(403, "Only the workspace owner can cancel a booking.")
    if not db.q("SELECT id FROM queue WHERE id=?", (qid,), one=True): raise HTTPException(404)
    try: out = _CP.cancel_booking(qid, by=u["username"])
    except ValueError as e: raise HTTPException(409, str(e))
    return {"ok": True, "status": out["status"], "detail": "Cancelled. The booking was removed from the calendar."}

@app.get("/api/calendar/port")
def calendar_port_status(u=Depends(R("chat"))):
    """Which calendar bookings use right now (Google, GoHighLevel or the Demo calendar) and the next two free times read from it."""
    from . import calendar_port as _CP
    st = _CP.status(); st["practice"] = bool(st.pop("demo"))   # 'practice', not a demo flag: this is the workspace's own practice calendar, not seeded demo data
    def _row(s):
        d = s.as_dict(); d["practice"] = bool(d.pop("demo")); return d
    try: st["slots"] = [_row(s) for s in _CP.free_slots(n=2)]
    except Exception: st["slots"] = []; st["note"] = "The calendar couldn't be read just now, so no times are shown."
    return st

@app.post("/api/queue/{qid}/retry-delivery")
def retry_delivery(qid: int, u=Depends(_queue_user)):
    """Graceful recovery: one more delivery attempt for an APPROVED item whose delivery failed. Owner-only kinds stay owner-only.
    Never re-approves anything and never runs for pending/rejected items."""
    from . import action_safety as _AS, spend_guard as _SG
    r = db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True)
    if not r: raise HTTPException(404)
    if _SG.owner_only_kind(r["kind"]) and u["role"] != "owner": raise HTTPException(403, "Only the workspace owner can retry this.")
    r["meta"] = json.loads(r["meta"] or "{}")
    _AS.retry_allowed(r)
    db.audit(u["username"], "delivery_retry", f"queue:{qid}", f"attempt {(r['meta'].get('delivery_failed') or {}).get('attempts', 0) + 1}")
    _run_delivery(r, u["username"])
    r = {**r, **{k: v for k, v in db.q("SELECT * FROM queue WHERE id=?", (qid,), one=True).items() if k != "meta"}, "delivery": r["delivery"], "delivery_ok": r["delivery_ok"]}
    r["meta"] = json.loads(db.q("SELECT meta FROM queue WHERE id=?", (qid,), one=True)["meta"] or "{}")
    r["confirmation"] = _AS.confirm(r, {"ok": r["delivery_ok"], "text": r["delivery"]})
    return r
@app.get("/api/actions")
def list_actions(limit: int = 100, u=Depends(R("actions"))):
    lim = max(1, min(int(limit or 100), 500))
    rows = db.q("SELECT * FROM actions ORDER BY id DESC LIMIT ?", (lim,))
    for r in rows:
        for k in ("params", "prior", "result"):
            raw = r.get(k)
            if not raw: r[k] = None; continue
            try: r[k] = json.loads(raw)
            except Exception: r[k] = {"_unparsed": True}   # launch48: never 500 on a bad historical row
    return rows
@app.get("/api/ad-safety")
def ad_safety_status(u=Depends(R("ads"))):
    """hardening2: this workspace's ad-spend safety: kill switch, caps, what's used in the last 24h, and recent decisions."""
    from . import spend_guard as SG
    return {**SG.status(), "recent": SG.recent(30)}

@app.post("/api/actions/{aid}/rollback")
def rollback(aid: int, u=Depends(R("actions"))):
    try: return actions.rollback(aid, u["username"])
    except PermissionError as e: raise HTTPException(409, str(e))   # an undo that would raise spend or re-activate needs a fresh approval

@app.post("/api/guardrail/check")
def guard(p: dict = Body(...), u=Depends(R("chat"))): return guardrails.check(V.s(p, "text", maxlen=100000))   # Launch ONE A-5 / NR-92: signed-in only

# ---- students, check-ins, settings, evals, dashboard ----
def _member_self(u, student_id=0):
    """P9 #10: a member checking in on THEIR OWN business (client workspace, not a linked student, no student picked)."""
    from . import tenancy as _tq
    return _tq.is_client() and not (u["role"] == "student" and u.get("student_id")) and not student_id

@app.post("/api/checkin")
def checkin(p: dict = Body(...), u=Depends(R("checkin"))):
    if _member_self(u, p.get("student_id")):   # P9 #10: every member gets their own weekly check-in, stored in their workspace
        from . import member_journey as _mj
        try: row = _mj.checkin(u["username"], p)
        except ValueError as e: raise HTTPException(400, str(e))
        r = _mj.respond(u["username"]); st = _mj.status(u["username"])   # B14: the member's own targets, never a cohort risk score
        return {"ok": True, "checkin": row, "response": r, "next": r["next"], "status": st, "risk": {"risk": None, "level": "none", "flags": st["flags"], "trend": None}}
    sid = u.get("student_id") if u["role"] == "student" else V.i(p, "student_id", lo=1)
    if not sid: raise HTTPException(400, "Your account isn't linked to a student record yet. Ask your coach to link it, then check in." if u["role"] == "student" else "student_id required")
    if not db.q("SELECT 1 FROM students WHERE id=?", (sid,), one=True): raise HTTPException(404, "No student with that id in this workspace.")   # before any write: no orphan check-in, no 500
    import datetime as dt
    vals = [V.i(p, k, 0, lo=0, hi=1_000_000) for k in ("outreach", "calls_booked", "calls_shown", "clients")]
    if vals[2] > vals[1]: raise HTTPException(400, "Calls shown can't exceed calls booked")
    db.x("INSERT INTO checkins(student_id,week,outreach,calls_booked,calls_shown,clients,revenue,blockers,mood,demo) VALUES(?,?,?,?,?,?,?,?,?,?)",   # demo only in the demo database
         (sid, dt.date.today().isoformat(), *vals, 0, V.s(p, "blockers")[:500], max(1, min(5, V.i(p, "mood", 3) or 3)), int(db.is_demo_db())))
    db.x("UPDATE students SET last_checkin=? WHERE id=?", (dt.date.today().isoformat(), sid)); db.audit(u["username"], "checkin_submitted", f"student:{sid}")
    s = db.q("SELECT * FROM students WHERE id=?", (sid,), one=True)
    return {"ok": True, "risk": accountability.score_one(s, db.q("SELECT * FROM checkins WHERE student_id=? ORDER BY week DESC, id DESC", (sid,)))}
@app.get("/api/checkin")
def my_checkins(student_id: int = 0, u=Depends(R("checkin"))):
    """Recent check-ins + current risk. Students: their own only (student_id ignored). Owner/coach: any DEMO student."""
    if _member_self(u, student_id):   # P9 #10: the member's own history (a week with no check-in reads "no record", never 0)
        from . import member_journey as _mj
        hist = _mj.history(u["username"], 8)
        cks = [{**h, "calls_booked": h.get("booked"), "calls_shown": h.get("shown"), "clients": h.get("closed")} for h in hist]
        pr = _mj.profile(u["username"])
        return {"student": {"id": 0, "name": u.get("display") or u["username"], "niche": pr.get("niche") or "", "goal": pr.get("goal_90d") or "", "joined": "", "coach": None, "demo": 0},
                "checkins": cks, "weeks": _mj.weeks_view(u["username"], 6), "targets": _mj.targets(u["username"]), "next": _mj.next_action(u["username"]),
                "nudge": _mj.nudge(u["username"]), "self": True, "status": (st := _mj.status(u["username"])),
                "risk": {"risk": None, "level": "none", "flags": st["flags"], "trend": None}}   # B14: no "0/100 On track" for a member's own week
    sid = u.get("student_id") if u["role"] == "student" else student_id
    s = db.q("SELECT id,name,niche,goal,joined,coach,demo FROM students WHERE id=?", (sid,), one=True) if sid else None
    if not s and u["role"] == "student":   # account not linked to a student record (yet): an empty week, not an error screen
        return {"student": {"id": 0, "name": u.get("display") or u["username"], "niche": "", "goal": "", "joined": "", "coach": None, "demo": 0},
                "checkins": [], "risk": {"risk": 0, "level": "low", "flags": [], "trend": "flat"}, "unlinked": True}
    if not s: raise HTTPException(404, "student not found")
    cks = db.q("SELECT week,outreach,calls_booked,calls_shown,clients,mood,blockers FROM checkins WHERE student_id=? ORDER BY week DESC, id DESC LIMIT 8", (sid,))
    full = db.q("SELECT * FROM students WHERE id=?", (sid,), one=True)
    return {"student": s, "checkins": cks, "risk": accountability.score_one(full, db.q("SELECT * FROM checkins WHERE student_id=? ORDER BY week DESC, id DESC", (sid,)))}
@app.get("/api/journey")
def journey_get(u=Depends(R("checkin"))):
    """P9 #22: the member's stage (from their own evidence), the one next action and this week's targets."""
    from . import member_journey as _mj
    return {"stage": _mj.stage(u["username"]), "next": _mj.next_action(u["username"]), "targets": _mj.targets(u["username"]), "stages": _mj.STAGES}
@app.post("/api/journey/event")
def journey_event(p: dict = Body(...), u=Depends(R("checkin"))):
    """P9 #22/#25/#27: the member logs a real event (a booked or held call, a close with cash collected...). Never written by the AI."""
    from . import member_journey as _mj
    try: return _mj.log_event(u["username"], V.s(p, "kind", maxlen=40), V.s(p, "detail", maxlen=300), p.get("amount"), V.s(p, "currency", maxlen=8), V.s(p, "client", maxlen=120))
    except ValueError as e: raise HTTPException(400, str(e))
@app.post("/api/journey/stage")
def journey_stage(p: dict = Body(...), u=Depends(R("checkin"))):
    from . import member_journey as _mj
    try: return _mj.correct_stage(u["username"], V.s(p, "stage", maxlen=40), V.s(p, "why", maxlen=300))
    except ValueError as e: raise HTTPException(400, str(e))
@app.post("/api/journey/targets")
def journey_targets(p: dict = Body(...), u=Depends(R("checkin"))):
    from . import member_journey as _mj
    return _mj.set_targets(u["username"], p)
@app.post("/api/settings")
def put_settings(p: dict = Body(...), u=Depends(R("settings"))):
    allowed = set(settings.DEFAULTS) - settings.BOX_ONLY
    changes = {}
    for k, v in p.items():
        if k in settings.BOX_ONLY: raise HTTPException(403, f"{k} is a live switch: it is changed only on the box after Junior's direct yes")
        if k not in allowed: raise HTTPException(400, f"unknown setting {k}")
        if k == "brand" and (not isinstance(v, str) or not v.strip() or len(v) > 40 or guardrails.scan(v)): raise HTTPException(400, "Brand must be 1-40 chars and pass guardrails")
        if k in __import__("operator_ai.avatar_call", fromlist=["KEYS"]).KEYS: v = __import__("operator_ai.avatar_call", fromlist=["clean_setting"]).clean_setting(k, v)
        if k == "followup_cadence":   # G22
            from . import followup_cadence as _FC
            if not _FC.clean(v): raise HTTPException(400, "Follow-up days must be 1 to 6 whole days, each 1-90, in increasing order (e.g. [3, 7, 14])")
            v = list(_FC.clean(v))
        changes[k] = v
    return settings.save_form(u, changes)
@app.get("/api/evalset")
def evalset(u=Depends(R("evals"))):
    g = evaluation.load_gold()
    return {"gold": len(g), "multi": sum(1 for x in g if x.get("multi")), "tricky": sum(1 for x in g if "tricky" in x.get("tags", [])),
            "not_covered": len(evaluation.load_nc()), "audits": len(evaluation.load_audits()), "total": len(g) + len(evaluation.load_nc())}
@app.get("/api/evals")
def evals(u=Depends(R("evals"))):
    evaluation.init()
    out = []
    for r in db.q("SELECT id,ts,suite,mode,metrics FROM eval_runs ORDER BY id"):
        m = json.loads(r["metrics"]); ex = None
        if r["suite"] == "answers" and not evaluation.valid(m):
            ex = f"AI unavailable during part of this run (outage or credit limit): {round(m['ai_fallback_share'] * 100)}% of answers were rules-only, so it is excluded from scores and trend"
        out.append({**r, "metrics": m, "excluded": ex, "rescored": r["mode"].startswith("rescored")})
    return out

@app.get("/api/evals/visual")
def evals_visual(u=Depends(R("evals"))):
    """A8 (20 Nov): the paid visual evals run in the Render shell write $OPERATOR_DATA_DIR/evals/visual/*.json; show them here (owner only).
    Per run: id, time (UK), bars passed, score, spend, verdict and the failing rows. Read-only; no model call."""
    from pathlib import Path as _P
    import datetime as _dt, zoneinfo as _zi
    d = _P(config.DATA_DIR) / "evals" / "visual"
    runs = []
    for f in sorted(d.glob("*.json"), key=lambda p: p.stat().st_mtime, reverse=True)[:30] if d.is_dir() else []:
        try: res = json.loads(f.read_text(encoding="utf-8"))
        except Exception: continue
        if not isinstance(res, dict) or "bars" not in res: continue
        bars = {k: v for k, v in (res.get("bars") or {}).items() if isinstance(v, bool)}
        passed = sum(1 for v in bars.values() if v)
        rows = [r for r in (res.get("rows") or []) if isinstance(r, dict)]
        fail = [{"id": r.get("id"), "expect": r.get("expect"), "vision_calls": r.get("vision_calls"), "images": r.get("images")} for r in rows
                if (r.get("expect") == "vision" and r.get("vision_calls") != 1) or (r.get("expect") != "vision" and r.get("vision_calls")) or r.get("leak")]
        ts = _dt.datetime.fromtimestamp(f.stat().st_mtime, _zi.ZoneInfo("Europe/London")).strftime("%d %b %Y %H:%M")
        runs.append({"file": f.name, "run_id": res.get("run_id") or f.stem, "time_uk": ts, "bars": bars, "bars_passed": f"{passed}/{len(bars)}",
                     "score": round(100 * passed / max(1, len(bars))), "spend_usd": res.get("spend_usd"), "rows": len(rows),
                     "verdict": "PASS" if bars and passed == len(bars) else "FAIL", "failing_rows": fail[:12], "refused": res.get("refused")})
    return {"dir_exists": d.is_dir(), "runs": runs}

@app.get("/api/handover")
def handover(u=Depends(R("handover"))):
    """Owner-facing 'day one' view: what each agent does for the programme, with live counts from the DEMO workspace. Counts only, no outcomes claimed."""
    ix = index.get_index(); docs = {}
    for kd, did in zip(index.column(ix, "kind"), index.column(ix, "doc_id")): docs.setdefault(kd, set()).add(did)
    one = lambda sql, a=(): (db.q(sql, a, one=True) or {}).get("n") or 0
    qn = lambda agent, st=None: one("SELECT COUNT(*) n FROM queue WHERE agent=?" + (" AND status=?" if st else " AND status!='archived_demo'"), (agent, st) if st else (agent,))
    leads = {r["s"]: r["n"] for r in db.q("SELECT CASE WHEN status LIKE 'routed:closer%' THEN 'closer' WHEN status LIKE 'routed:setter%' THEN 'setter' WHEN status LIKE 'routed:nurture%' THEN 'nurture' ELSE 'new' END s, COUNT(*) n FROM leads WHERE COALESCE(status,'')!='archived_demo' GROUP BY s")}
    sc = _scores()
    # Coach count = questions asked in the app (eval/test runs carry no student and are excluded).
    # Practice-account activity since the last practice reset only (reset = clean demo story); CRM bookkeeping and other accounts excluded.
    reset_at = (db.q("SELECT MAX(ts) t FROM audit WHERE action='ads_practice_reset'", one=True) or {}).get("t") or 0
    acts = {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM actions WHERE system='ads' AND adapter='mock' AND account LIKE 'act_DEMO%' AND created>? GROUP BY status", (reset_at,))} if db.q("SELECT name FROM sqlite_master WHERE name='actions'") else {}
    tot = db.q("SELECT SUM(calls_booked) b, SUM(calls_shown) s FROM checkins", one=True) or {}
    ev = {}
    for r in db.q("SELECT suite, mode, metrics FROM eval_runs ORDER BY id"):
        m = json.loads(r["metrics"])
        if r["suite"] == "answers" and not evaluation.valid(m): continue
        for k, v in m.items():
            if isinstance(v, (int, float)): ev[k] = {"v": v, "provisional": r["mode"].startswith("rescored")}
    return {"brand": settings.get("brand"), "demo_data": _demo_numbers(),
            "library": {"lessons": len(docs.get("transcript", ())), "sops": len(docs.get("sop", ())), "passages": ix.N},
            "coach": {"answered": one("SELECT COUNT(*) n FROM runs WHERE agent='coach' AND status='done' AND json_extract(input,'$.student') IS NOT NULL"), "hit5": ev.get("hit@5"), "nc": ev.get("not_covered_honesty") or ev.get("nc_honesty")},
            "sales": {"leads": sum(leads.values()), "closer": leads.get("closer", 0), "setter": leads.get("setter", 0), "nurture": leads.get("nurture", 0),
                      "replies_waiting": qn("sales", "pending"), "held_by_rules": qn("sales", "blocked_guardrail")},
            "onboarding": {"plans": one("SELECT COUNT(*) n FROM runs WHERE agent='onboarding' AND status='done'"), "waiting": qn("onboarding", "pending")},
            "accountability": {"students": len(sc), "high": sum(x["level"] == "high" for x in sc), "medium": sum(x["level"] == "medium" for x in sc),
                               "nudges_waiting": qn("accountability", "pending"), "calls_booked": tot.get("b") or 0, "show_rate": _rate(tot.get("s"), tot.get("b"))},
            "webinar": {"followups_waiting": qn("webinar_ops", "pending")},
            "ads": {"adapter": ads_mod.MODE, "executed": acts.get("executed", 0), "awaiting": acts.get("awaiting_approval", 0), "rolled_back": acts.get("rolled_back", 0)},
            "approvals": {"pending": one("SELECT COUNT(*) n FROM queue WHERE status='pending'"), "approved": one("SELECT COUNT(*) n FROM queue WHERE status IN ('approved','approved_edited')"),
                          "blocked": one("SELECT COUNT(*) n FROM queue WHERE status='blocked_guardrail'")}}
_DASH: dict = {}   # risk-score cache, keyed by the bound database so one workspace never reads another's cohort
def _demo_numbers():
    """The 'fictional demo cohort' banner: the owner app's demo cohort and the shared sample workspace, never a buyer's real workspace."""
    from . import tenancy
    t = tenancy.current()
    from . import live_ops   # never on the real owner database: its numbers are real, not a fictional cohort
    return (not tenancy.is_client() and not live_ops.real()) or (t or {}).get("id") == "sample-studio"
def _scores():
    c = _DASH.setdefault(str(db.path()), {"t": 0, "sc": None, "fp": None})
    # the cache also follows a cheap fingerprint of the roster and check-ins, so a new student or check-in shows at once (never a stale 0)
    f = db.q("SELECT (SELECT COUNT(*) FROM students) s, (SELECT MAX(id) FROM students) ms, (SELECT COUNT(*) FROM checkins) c, (SELECT MAX(id) FROM checkins) mc", one=True)
    fp = (f["s"], f["ms"], f["c"], f["mc"])
    if time.time() - c["t"] > 5 or c.get("fp") != fp: c["sc"], c["t"], c["fp"] = accountability.score_all(), time.time(), fp
    sc = c["sc"] or []
    from . import tenancy
    if tenancy.is_client():   # fix prompt v2: in a member's workspace a person with no check-ins has no risk yet (matches the accountability empty state)
        sc = [{**x, "risk": 0, "level": "none"} if "gap" in (x.get("codes") or []) and x.get("trend") is None and x.get("flags") == ["no check-ins yet"] else x for x in sc]
    return sc
@app.get("/api/accountability")
def acc_state(u=Depends(R("accountability"))):
    """Master I-10: GET was a 405. The empty state the screen already shows: risk counts, nothing sent; POST runs the check."""
    s = acc_summary(u)
    return {**s, "sent": 0, "message": "No check-ins yet, so nobody is flagged." if not s.get("students") else
            f"{s.get('high_risk', 0)} high risk and {s.get('medium_risk', 0)} medium risk. Nothing is sent to clients from here.",
            "run": "POST /api/accountability runs a fresh check; it drafts nudges for your approval and sends nothing."}
@app.get("/api/accountability/summary")
def acc_summary(u=Depends(R("accountability"))):
    """Cohort risk counts for the Accountability page (owner + coach). Real owner: their own weekly numbers (live_ops.accountability)."""
    from . import live_ops, tenancy as _tq
    if _tq.is_client():   # P9 #10: a member's own targets and actuals; never the owner's outreach/Skool targets
        from . import member_journey as _mj
        return _mj.summary(u["username"])
    if live_ops.real(): return live_ops.accountability()
    sc = _scores()
    return {"students": len(sc), "high_risk": sum(x["level"] == "high" for x in sc), "medium_risk": sum(x["level"] == "medium" for x in sc)}
def _rate(shown, booked):
    """Fix prompt v2: a rate is 0..1 (shown as 0-100%). More shows than bookings (a typo'd check-in) caps at 100%, never 1100%."""
    b = booked or 0
    return round(min(1.0, max(0.0, (shown or 0) / b)), 2) if b > 0 else 0.0
@app.get("/api/dashboard")
def dashboard(u=Depends(R("dashboard"))):
    sc = _scores()   # risk scoring over 2,000 students is cached for 5 s per workspace; counts below are always live
    # test_runs: load-test bursts and answer-eval probes, so screens can show real usage without them
    agents = db.q("SELECT agent, COUNT(*) runs, SUM(status='done') done, SUM(status='error') errors, MAX(started) last,"
                  " SUM(input LIKE '%burst DEMO%' OR (agent='coach' AND subject='')) test_runs FROM runs GROUP BY agent")
    qs = db.q("SELECT status, COUNT(*) n FROM queue GROUP BY status")
    tot = db.q("SELECT SUM(outreach) o, SUM(calls_booked) b, SUM(calls_shown) s, SUM(clients) c FROM checkins", one=True)
    leads = db.q("SELECT tier, COUNT(*) n FROM leads GROUP BY tier")
    acts = db.q("SELECT status, COUNT(*) n FROM actions GROUP BY status") if db.q("SELECT name FROM sqlite_master WHERE name='actions'") else []
    return {"brand": settings.get("brand"), "agents": agents, "queue": {r["status"]: r["n"] for r in qs},
            "students_top_risk": sorted([x for x in sc if x["risk"] > 0], key=lambda x: -x["risk"])[:25], "leads_by_tier": {(r["tier"] or "unscored"): r["n"] for r in leads},
            "actions": {r["status"]: r["n"] for r in acts},
            "kpis": {"students": len(sc), "high_risk": sum(x["level"] == "high" for x in sc), "medium_risk": sum(x["level"] == "medium" for x in sc),
                     "outreach_total": tot["o"] or 0, "calls_booked": tot["b"] or 0, "show_rate": _rate(tot["s"], tot["b"]), "clients_won": tot["c"] or 0, "demo_data": _demo_numbers()},
            "llm": llm.available(), "jobs": {r["status"]: r["n"] for r in db.q("SELECT status, COUNT(*) n FROM jobs GROUP BY status")},
            "cohort": settings.get("demo_story"), "scale_test": settings.get("scale_test")}
@app.get("/api/students")
def students(limit: int = 50, offset: int = 0, q: str = "", detail: bool = False, u=Depends(R("students"))):
    limit, offset = _page(limit, offset, default=50)
    rows = db.q("SELECT * FROM students WHERE name LIKE ? ORDER BY id LIMIT ? OFFSET ?", (f"%{q}%", limit, offset))
    if not detail: return rows
    # detail=1 (new UI): each student with risk, flags and their last 6 weekly check-ins, newest first (one query, no AI)
    from collections import defaultdict
    ch = defaultdict(list)
    ids = [r["id"] for r in rows]
    if ids:
        for c in db.q(f"SELECT student_id, week, outreach, calls_booked, calls_shown, clients, mood FROM checkins WHERE student_id IN ({','.join('?' * len(ids))}) ORDER BY week DESC, id DESC", ids):
            ch[c["student_id"]].append(c)
    T = settings.all_settings()
    return {"total": db.q("SELECT COUNT(*) n FROM students WHERE name LIKE ?", (f"%{q}%",), one=True)["n"],
            "rows": [{**r, **{k: v for k, v in accountability.score_one(r, ch[r["id"]], T).items() if k != "codes"}, "checkins": ch[r["id"]][:6]} for r in rows]}
@app.get("/api/leads")
def leads(limit: int = 25, offset: int = 0, q: str = "", u=Depends(R("leads"))):
    """Setters see new + setter-routed leads, closers see closer-routed leads, owner sees all. Search + pagination."""
    limit, offset = _page(limit, offset, default=25)
    where, args = ["(name LIKE ? OR message LIKE ? OR answers LIKE ?)", "COALESCE(status,'') NOT IN ('archived_demo', 'suggested')"], [f"%{q}%"] * 3   # JI-04: suggested leads list separately
    if u["role"] == "setter": where.append("(status NOT LIKE 'routed:%' OR status LIKE 'routed:setter%')")
    if u["role"] == "closer": where.append("status LIKE 'routed:closer%'")
    w = " WHERE " + " AND ".join(where)
    from . import lead_search as _LS
    rows = db.q("SELECT * FROM leads" + w + " ORDER BY id DESC LIMIT ? OFFSET ?", args + [limit, offset])
    for r in rows:   # MASTER_f630 LB-12: "Found on Instagram · why it fits" for prospects that lead search found
        try: r.update(_LS.lead_row_view(json.loads(r.get("answers") or "{}")))
        except Exception: pass
    return {"total": db.q("SELECT COUNT(*) n FROM leads" + w, args, one=True)["n"], "offset": offset, "limit": limit, "rows": rows}
@app.get("/api/audit")
def audit(limit: int = 200, u=Depends(R("audit"))):
    rows = db.q("SELECT * FROM audit ORDER BY id DESC LIMIT ?", (_page(limit, top=1000, default=200)[0],))
    for row in rows:
        if row["action"] == "setting_changed" and row["target"] not in settings._FORM | settings._OWNER:
            row["detail"] = ""
    return rows
@app.get("/api/search")
def search(q: str, u=Depends(R("coach"))):
    from . import retrieval
    res, info = retrieval.retrieve(q, k=8, use_llm=False)
    return {"info": info, "results": [{"chunk": r["chunk"].id, "title": scrub(r["chunk"].title), "via": r.get("via")} for r in res]}

# ---- M6: new React interface (web/): the default at / since 21 Oct 12:53 BST, also at /preview/ (its assets live under /preview/assets).
# The classic UI is the fallback at /classic/. ----
WEB_DIST = Path(__file__).resolve().parent.parent / "web" / "dist"
WEB_PUBLIC = Path(__file__).resolve().parent.parent / "web" / "public"
_PREVIEW_HEADERS = {"X-Robots-Tag": "noindex", "Cache-Control": "no-cache",
                    "Content-Security-Policy": "default-src 'self'; img-src 'self' data:; style-src 'self' 'unsafe-inline'; script-src 'self'; connect-src 'self'; frame-ancestors 'none'"}

def _preview_public_file(rel):
    """Logo, manifest and door script. The built copy wins; web/public is the source, so the paywall still has them before a build."""
    from . import door_gate as _dg
    if not rel or not _dg.DOOR_STATIC.match(rel): return None
    for root in (WEB_DIST, WEB_PUBLIC):
        try:
            f = (root / rel).resolve()
            f.relative_to(root.resolve())
        except (OSError, ValueError):
            continue
        if f.is_file(): return f
    return None

@app.get("/preview", include_in_schema=False)
def preview_redirect():
    from fastapi.responses import RedirectResponse
    return RedirectResponse("/preview/")
def preview(path: str = "", request: Request = None):
    from fastapi.responses import FileResponse
    from . import door_gate as _dg
    if path and "\x00" in path: raise HTTPException(404, "Not Found")
    pub = _preview_public_file(path or "")
    if path and _dg.DOOR_STATIC.match(path):
        if not pub: raise HTTPException(404, "Not Found")
        return FileResponse(pub, headers=dict(_PREVIEW_HEADERS))
    gate = request is not None
    if not (WEB_DIST / "index.html").is_file() or (gate and not _dg.built(WEB_DIST)):
        if not path or path in ("index.html", "door.html"):
            return _workspace_updating()
        raise HTTPException(404, "Not Found")
    try:
        root = WEB_DIST.resolve()
        f = (root / (path or "index.html")).resolve()
        if not f.is_relative_to(root):
            # Unknown SPA routes can fall back only when we can choose the
            # correct public/member entry. Never serve the resolved target.
            if not gate: raise HTTPException(404, "Not Found")
            f = root / "index.html"
        if not f.is_file():
            if path.startswith("assets/") and path.endswith(".css"):
                current = _dg.current_public_style(path, WEB_DIST)
                if not current:
                    raise HTTPException(404, "Not Found")
                from fastapi.responses import RedirectResponse
                return RedirectResponse("/preview/" + current, status_code=302, headers={"Cache-Control": "no-store"})
            f = root / "index.html"
        rel = f.relative_to(root).as_posix()
    except (OSError, RuntimeError, ValueError):
        raise HTTPException(404, "Not Found") from None
    if gate:
        anon = _anon(request) or _mail_link(request)
        if rel in ("index.html", "door.html"): f = root / ("door.html" if anon else "index.html")
        elif anon and not _dg.anon_may_load(rel):
            if "text/html" in (request.headers.get("accept") or "") and not rel.startswith(("assets/", "media/")):
                from fastapi.responses import RedirectResponse
                return RedirectResponse("/", 302)
            raise HTTPException(404, "Not Found")
    # Recheck the selected entry too. A symlink must not escape the build.
    try:
        f = f.resolve(strict=True)
        if not f.is_relative_to(root) or not f.is_file(): raise HTTPException(404, "Not Found")
    except (OSError, RuntimeError, ValueError):
        raise HTTPException(404, "Not Found") from None
    h = dict(_PREVIEW_HEADERS)
    # Chat plays authenticated speech responses from a temporary object URL.
    # Apply the exception to the selected member document only, never the door,
    # static files, script sources, fetch destinations or hosted customer pages.
    if gate and not anon and f == root / "index.html":
        h["Content-Security-Policy"] += "; media-src 'self' blob:"
    public = _dg.anon_may_load(rel)
    if not public:
        h.update({"Cache-Control": "private, no-cache", "Vary": "Cookie"})
    visibility = "public" if public else "private"
    if rel.startswith("assets/"):
        from .web_assets import bundle_response
        h["Cache-Control"] = f"{visibility}, max-age=31536000, immutable"
        return bundle_response(f, request, h)
    elif rel.startswith("media/"): h["Cache-Control"] = f"{visibility}, max-age=604800"
    return FileResponse(f, headers=h)

# Neutral alias: the web UI calls /api/assistant/... so no buyer ever sees the owner's name in a URL (network tab, image links).
# Registered last, so it runs first: the path is rewritten before the tenant/allow-list checks, which keep working on /api/mbang.
ASSIST_ROOT = "/api/assistant"
class _AssistAlias:
    """Rewrite only the ASGI path. Forward streaming and disconnect messages unchanged."""
    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            p = scope.get("path", "")
            target = None
            if p == ASSIST_ROOT or p.startswith(ASSIST_ROOT + "/"):
                target = "/api/mbang" + p[len(ASSIST_ROOT):]
            elif p == "/api/goals" or p.startswith("/api/goals/"):
                target = "/api/mbang/goals" + p[len("/api/goals"):]
            elif "//" in p:
                import re
                target = re.sub(r"/{2,}", "/", p) or "/"
            if target is not None:
                scope["path"] = target
                scope["raw_path"] = target.encode()
        return await self.app(scope, receive, send)


app.add_middleware(_AssistAlias)

# ---- launch capacity (1 Nov 2026): compress JSON/HTML/JS/CSS (SSE, images and video are skipped by Starlette), and give sync
# endpoints more worker threads than anyio's default 40 so 100+ members don't queue behind a few slow AI calls (those are capped
# separately in llm._slot).
from starlette.middleware.gzip import GZipMiddleware
app.add_middleware(GZipMiddleware, minimum_size=1024, compresslevel=6)
app.add_middleware(_domain_routes.HostRouter)   # registered funnel domain in Host -> that funnel at /
from . import edge_guard as _edge_guard; app.add_middleware(_edge_guard.EdgeGuard)   # G1: member pages sandboxed / pages domain; G9: HEAD on public pages
from . import live_ops as _live_ops_guard
_live_ops_guard.install_production_guard(app)   # section 17: seed/reset/sample/simulate routes answer 403 in production (outermost)
from . import storage_guard as _storage_guard; _storage_guard.install(app)   # audit 596 item 15: a full data disk is 507 "storage full", never 500 or a reset connection
from . import csrf_guard as _csrf_guard; _csrf_guard.install(app)   # P0-09: inside public_edge (its 403 gets HSTS) and the request log
from . import public_edge as _public_edge; _public_edge.install(app, config.BRAND)   # inside the request log (added before it), so edge refusals are logged too
from . import request_log as _request_log; app.add_middleware(_request_log.RequestLogMiddleware)   # one redacted JSON line per API request; added last so it wraps the guard too
# Audit 596 item 35 (FALLBACK ONLY, changes no handler above): after _unhandled has answered an unknown error with its JSON 500,
# Starlette raises the error again and uvicorn then closes the keep-alive connection ("a connection reset follows the fuzz 500s").
# This outermost layer logs that late re-raise and returns normally, so the 500 is the whole story and the connection stays open.
from . import quiet_500 as _quiet_500; _quiet_500.install(app)
from . import public_page_cache as _ppc; _ppc.install(app)   # t918u: outermost; anonymous / and /pricing served from an in-process copy
def _boot_warm():
    """v4 B3: warm the probe caches in each worker at boot, so the first /ready, /readyz, /api/health hit is already cached. On Render
    only, and never under pytest (like the footage sweeper and the connector probe below): every test sign-up with RENDER=true runs
    this startup, and three extra probe threads per sign-up slowed whole test files under parallel load."""
    if not os.environ.get("RENDER") or os.environ.get("PYTEST_CURRENT_TEST"): return False
    _refresh_bg("ready", _ready_compute); _refresh_bg("readyz", _readyz_refresh); _refresh_bg("api_health:main", _api_health_compute, "main")
    try:   # t936u: the owner's Members page read every workspace cold after each deploy (~1.4 s); warm its per-workspace cache in the background
        import threading as _thw
        def _warm_owner():
            import time as _tw; _tw.sleep(45)
            try:
                from . import owner_analytics as _oaw; _oaw.scans(); _oaw.ai_rows()
            except Exception: pass
        _thw.Thread(target=_warm_owner, daemon=True, name="owner-insights-warm").start()
    except Exception: pass
    return True
def _boot_workers():
    try:
        from . import console as _con
        _con.thaw_frozen_voice()
    except Exception: pass
    try:   # L-02: stored deliverables / queue cards with template-fallback text leave the member's view once (reversible, refunded)
        import threading as _th0; from . import outbound_filter as _of0
        _th0.Thread(target=__import__("contextvars").copy_context().run, args=(_of0.clean_all,), daemon=True).start()
    except Exception: pass
    try:
        from . import readiness as _rd; _rd.persistence_marker(boot=True)   # P1: redeploy-survival marker on the data disk
    except Exception: pass
    _boot_warm()
    try:   # 8 Dec (test_A02): the one-time imports, regex compiles and price/credit reads happen here, not in a member's first request
        from . import first_request_warm as _frw; _frw.warm_process(); _frw.start_background()
    except Exception: pass
    try:
        from . import env_selfcheck as _es; _es.log_startup()   # P2: names-only self-check in the log
    except Exception: pass
    try:   # P9 #6 / C1: Google sign-in self-check: switch, booleans and the redirect URI(s) to register (never the client id or secret)
        from . import google_signin as _gs0; __import__("logging").getLogger("operator_ai.google_signin").info("google sign-in: %s", _gs0.oauth_check())
    except Exception: pass
    try:   # FINAL A1: the licensed library (ads_library + visual notes) must be in the read view; say so loudly when it is not
        from . import library_licences as _ll; _h = _ll.library_health()
        __import__("logging").getLogger("operator_ai.library").log(30 if _h["problems"] else 20, "library health: %s", _h)
    except Exception as e: __import__("logging").getLogger("operator_ai.library").warning("library health failed: %s", e)
    try:   # R13 / B6: a checkout without `git lfs install` leaves pointer files in the store; say so at startup with the fix
        from . import lfs_check as _lfs0; _l = _lfs0.state(fresh=True)
        if _l.get("message"): __import__("logging").getLogger("operator_ai.library").warning("knowledge store LFS: %s", _l["message"])
        else: __import__("logging").getLogger("operator_ai.library").info("knowledge store LFS: %s required payload(s) present, none a pointer file", _l["required"])
    except Exception as e: __import__("logging").getLogger("operator_ai.library").warning("knowledge store LFS check failed: %s", e)
    def _footage_sweeper():   # launch FINAL A-1: on boot and every 5 minutes, refund renders a restart left stuck
        from . import footage_ads as _fa
        from . import shutdown as _sd
        while True:
            try:
                n = _fa.sweep_stuck()
                if n: __import__("logging").getLogger("operator_ai.footage").warning("footage sweep refunded %d stuck package(s)", n)
            except Exception as e: __import__("logging").getLogger("operator_ai.footage").warning("footage sweep failed: %s", e)
            if _sd.wait(300): return
    if not __import__("os").environ.get("PYTEST_CURRENT_TEST"):
        __import__("threading").Thread(target=_footage_sweeper, name="footage-sweeper", daemon=True).start()
    def _connector_probe():   # launch FINAL A-4: once per boot on Render, mark providers whose authorize page rejects our app
        try:
            from . import connector_states as _cs
            bad = {k: v for k, v in (_cs.probe_all() or {}).items() if v}
            if bad: __import__("logging").getLogger("operator_ai.connectors").warning("connector probe: %s", {k: v[0] for k, v in bad.items()})
            cc = _cs.creds_check_all()   # t939u: live credential check with the values on the server (error types only, never values)
            __import__("logging").getLogger("operator_ai.connectors").warning("connector creds check: %s", {k: f"{v['creds']}({v['error']})/{v['member_connect']}" for k, v in cc.items()})
        except Exception as e: __import__("logging").getLogger("operator_ai.connectors").warning("connector probe failed: %s", e)
    if __import__("os").environ.get("RENDER") and not __import__("os").environ.get("PYTEST_CURRENT_TEST"):
        __import__("threading").Thread(target=_connector_probe, name="connector-probe", daemon=True).start()

async def _threads():
    import anyio.to_thread
    await _boot_io(_boot_workers)
    anyio.to_thread.current_default_thread_limiter().total_tokens = int(__import__("os").environ.get("OPERATOR_THREADS", "120"))
@app.get("/api/capacity")
def capacity(u=Depends(auth.require("console"))):
    from . import global_cap
    return {"llm": llm.inflight(), "threads": int(__import__("os").environ.get("OPERATOR_THREADS", "120")), "ai_daily_members": global_cap.status()}

