"""ent-v1 request metrics + owner system health (in-app only: nothing is ever sent anywhere).
Each app worker keeps a 5-minute window of (time, ms, 5xx) and writes a small snapshot to DATA_DIR/run/metrics-<pid>.json at
most every 10s; the owner command centre aggregates every fresh snapshot, so error rate / p95 cover all worker processes."""
from . import plurals as _pl
import hashlib, json, os, re, threading, time
from collections import OrderedDict, deque
from pathlib import Path
from . import config

WINDOW_S = 300
_q, _lk, _last = deque(maxlen=20000), threading.Lock(), {"w": 0.0}
ROUTE_MAX, ROUTE_SAMPLES, ROUTE_SNAPSHOT, TOP_ROUTES = 64, 256, 20, 10   # memory is at most ROUTE_MAX x ROUTE_SAMPLES pairs; least recently used route goes first
_routes = OrderedDict()   # route template -> deque of (time, ms). Fed by request_log; templates only, never raw paths
# Worker-lifetime event counters. Only these names are kept. None in the output means no reporting worker recorded one (or the call site
# is not wired yet, see docs/OBSERVABILITY.md), never "measured zero".
COUNTERS = ("ai_slot_waits", "ai_busy_fallbacks", "provider_429s", "unknown_outcome_holds")
_counters = {}

def _dir():
    d = Path(config.DATA_DIR) / "run"; d.mkdir(parents=True, exist_ok=True); return d

def record(status, ms, now=None):
    now = now or time.time()
    with _lk:
        _q.append((now, ms, status >= 500))
        if now - _last["w"] < 10: return
        _last["w"] = now
    try: flush(now)
    except Exception: pass

def record_route(route, ms, now=None):
    now = now or time.time()
    with _lk:
        d = _routes.get(route)
        if d is None:
            d = _routes[route] = deque(maxlen=ROUTE_SAMPLES)
            if len(_routes) > ROUTE_MAX: _routes.popitem(last=False)
        else: _routes.move_to_end(route)
        d.append((now, ms))

def incr(name, n=1):
    """Count one event from a call site. Behaviour-free for the caller: an unlisted name is ignored and this never raises."""
    if name not in COUNTERS: return
    with _lk: _counters[name] = _counters.get(name, 0) + n

def _route_snapshot(now):
    with _lk: rows = {k: [ms for t, ms in d if t >= now - WINDOW_S] for k, d in _routes.items()}
    return dict(sorted(((k, v) for k, v in rows.items() if v), key=lambda kv: -len(kv[1]))[:ROUTE_SNAPSHOT])

def _p95(ms):
    ms = sorted(ms)
    return ms[min(len(ms) - 1, int(len(ms) * 0.95))] if ms else None

def _window(now):
    with _lk: rows = [r for r in _q if r[0] >= now - WINDOW_S]
    return rows

def flush(now=None):
    now = now or time.time(); rows = _window(now)
    p = _dir() / f"metrics-{os.getpid()}.json"; tmp = p.with_suffix(".tmp")
    tmp.write_text(json.dumps({"pid": os.getpid(), "at": now, "ms": [r[1] for r in rows][-5000:], "n": len(rows), "err": sum(r[2] for r in rows),
                                "routes": _route_snapshot(now), "counters": dict(_counters)}))
    os.replace(tmp, p)

def aggregate(now=None):
    now = now or time.time()
    try: flush(now)
    except Exception: pass
    ms, n, err, workers, routes, counters = [], 0, 0, 0, {}, {}
    for f in _dir().glob("metrics-*.json"):
        try: j = json.loads(f.read_text())
        except Exception: continue
        if now - j.get("at", 0) > 120:   # a worker that stopped reporting: drop its stale snapshot
            try: f.unlink()
            except OSError: pass
            continue
        workers += 1; ms += j.get("ms", []); n += j.get("n", 0); err += j.get("err", 0)
        for k, v in (j.get("routes") or {}).items(): routes.setdefault(k, []).extend(v)
        for k, v in (j.get("counters") or {}).items(): counters[k] = counters.get(k, 0) + v
    p95 = _p95(ms)
    top = sorted(routes.items(), key=lambda kv: -len(kv[1]))[:TOP_ROUTES]
    # unknown is never shown as 0: with no requests in the window there is no error rate (None + data_status "no_data")
    return {"workers_reporting": workers, "requests_5m": n, "errors_5m": err, "error_rate_pct": round(100 * err / n, 2) if n else None, "p95_ms": p95,
            "top_routes": [{"route": k, "samples": len(v), "p95_ms": _p95(v)} for k, v in top], "counters": {k: counters.get(k) for k in COUNTERS},
            "data_status": "ok" if n else "no_data", "as_of": now}

def _backup_age_h():
    best = None
    for d in (Path(config.DATA_DIR) / "backups", Path(getattr(config, "BACKUP_DIR", "")) if getattr(config, "BACKUP_DIR", None) else None):
        if not d or not d.is_dir(): continue
        for f in d.iterdir():
            try: m = f.stat().st_mtime
            except OSError: continue
            best = m if best is None or m > best else best
    return None if best is None else round((time.time() - best) / 3600, 1)

def _knowledge():
    p = Path(config.DATA_DIR) / "knowledge_dataset" / "integrity.json"
    try:
        import json; d = json.loads(p.read_text()); d["age_h"] = round((time.time() - p.stat().st_mtime) / 3600, 1); return d
    except Exception: return None

def _knowledge_store():
    """datacenter-v1: the knowledge store's integrity.json (daily verify) and restore_drill.json (weekly drill from the mirror alone)."""
    import json
    root = Path(config.KNOWLEDGE_STORE); out = {}
    for k, f in (("integrity", "integrity.json"), ("drill", "restore_drill.json")):
        p = root / f
        try: d = json.loads(p.read_text()); d["age_h"] = round((time.time() - p.stat().st_mtime) / 3600, 1); out[k] = d
        except Exception: out[k] = None
    return out if (root / "ledger").exists() else None

def _restore_drill():
    """build1: newest restore_drill_*.json (weekly cron). None if no drill has ever run."""
    import json, glob
    fs = set()
    for d in {str(getattr(config, "BACKUP_DIR", "")), str(Path(config.ROOT) / "backups")}:
        if d: fs.update(glob.glob(os.path.join(d, "restore_drill_*.json")))
    if not fs: return None
    f = max(fs, key=os.path.getmtime)
    try: d = json.loads(Path(f).read_text())
    except Exception: d = {"ok": False, "checks": [{"check": "report unreadable", "ok": False}]}
    return {"ok": bool(d.get("ok")), "age_d": round((time.time() - os.path.getmtime(f)) / 86400, 1), "report": os.path.basename(f), "mode": d.get("mode", "full"),
            "failed": [c.get("check") for c in d.get("checks", []) if not c.get("ok")][:5]}

# Config digest: binds a rollback or readiness check to the configuration this process runs with. Hashed: the names and values of the
# app's environment variables and the config module's settings. A secret's NAME is hashed so adding or removing one shows; its VALUE
# never enters the hash, so rotating a key does not change the digest and the digest can never be used to confirm a guessed secret.
_DIGEST_ENV_PREFIXES = ("OPERATOR_", "XAI_", "OPENAI_", "META_", "STRIPE_", "GHL_", "GOOGLE_", "TWILIO_", "TELEGRAM_", "HIGGSFIELD_", "ELEVENLABS_",
                        "AGENT_", "AGENTPC_", "APC_", "SAND_", "STT_", "THROTTLE_", "WHISPER_", "YOUTUBE_", "ZOOM_")
_SECRET_NAME = re.compile(r"KEY|TOKEN|SECRET|PASS|PWD|CREDENTIAL|WEBHOOK|AUTH|COOKIE|SESSION|PRIVATE|SALT|SIGNING|CERT|DSN|BEARER|JWT|OTP|VAULT", re.I)
_SECRET_VALUE = re.compile(r"://[^/\s:@]+:[^/\s@]+@|\bxai-|\bsk-|\bBearer\s|-----BEGIN|[?&](?:token|key|secret|password|sig)=", re.I)   # a secret under an innocent name
# Differ per process or per release, not per configuration: the port and role per worker, the code identity (reported as the candidate), and
# XAI_API_KEY, which llm._load_key writes into this process's environment when it first reads the key from a file.
_DIGEST_SKIP = frozenset(("OPERATOR_PORT", "OPERATOR_ROLE", "OPERATOR_BUILD_SHA", "OPERATOR_BUILD_STAMP", "OPERATOR_AI_CANDIDATE_COMMIT", "XAI_API_KEY", "config:PORT"))

def config_digest(environ=None):
    """{digest, version, values_hashed, secret_names_excluded}. Reads the environment and the config module only, never a secrets file.
    Blank variables count as unset, as they do in config._env."""
    env = os.environ if environ is None else environ
    items = {k: v for k, v in env.items() if k.startswith(_DIGEST_ENV_PREFIXES) and k not in _DIGEST_SKIP and str(v).strip()}
    for k, v in vars(config).items():
        if k.isupper() and f"config:{k}" not in _DIGEST_SKIP and isinstance(v, (str, int, float, bool, Path)): items[f"config:{k}"] = v
    values, secret = {}, []
    for k, v in items.items():
        v = str(v).strip()
        if _SECRET_NAME.search(k) or _SECRET_VALUE.search(v): secret.append(k)
        else: values[k] = v
    canon = json.dumps({"version": 1, "values": values, "secret_names": sorted(secret)}, sort_keys=True, separators=(",", ":"))
    return {"digest": hashlib.sha256(canon.encode("utf-8")).hexdigest(), "version": 1, "values_hashed": len(values), "secret_names_excluded": sorted(secret)}

def _budget():
    try:
        from . import ai_ledger
        return ai_ledger.budget_status()
    except Exception as ex:
        return {"state": "HELD", "health": "unavailable", "reason": type(ex).__name__, "thresholds": {"50": None, "80": None, "100": None}}

# thresholds (env-tunable). Alerts are shown in the owner command centre only.
LIMITS = {"error_rate_pct": float(os.environ.get("OPERATOR_ALERT_ERR_PCT", "2")), "p95_ms": int(os.environ.get("OPERATOR_ALERT_P95_MS", "5000")),
          "queue_depth": int(os.environ.get("OPERATOR_ALERT_QUEUE", "200")), "disk_free_mb": int(os.environ.get("OPERATOR_ALERT_DISK_MB", "2000")),
          "mem_avail_mb": int(os.environ.get("OPERATOR_ALERT_MEM_MB", "1500")), "backup_age_h": float(os.environ.get("OPERATOR_ALERT_BACKUP_H", "26"))}

def system(sysm):
    """sysm: app._sys_metrics() of this process. Returns tiles + alerts for the owner command centre."""
    a = aggregate(); age = _backup_age_h()
    tiles = {**a, "queue_depth": sysm.get("queue_depth"), "job_workers": sysm.get("job_workers"), "disk_free_mb": sysm.get("disk_free_mb"),
             "disk_used_pct": sysm.get("disk_used_pct"), "mem_avail_mb": sysm.get("mem_avail_mb"), "backup_age_h": age, "role": sysm.get("role")}
    alerts = []
    def al(level, key, text): alerts.append({"level": level, "key": key, "text": text})
    if a["requests_5m"] >= 20 and (a["error_rate_pct"] or 0) > LIMITS["error_rate_pct"]: al("red", "errors", f"{a['error_rate_pct']}% of requests failed in the last 5 minutes. See Errors for the refs.")
    if a["p95_ms"] and a["requests_5m"] >= 20 and a["p95_ms"] > LIMITS["p95_ms"]: al("amber", "latency", f"Slow: 95% of requests took up to {a['p95_ms']} ms in the last 5 minutes.")
    q = sysm.get("queue_depth")
    if q is not None and q > LIMITS["queue_depth"]: al("amber", "queue", f"{q} background jobs waiting.")
    c = sysm.get("cluster")
    if c:   # audit fix: judged from the leader lock + heartbeat, whichever worker answered
        if not c.get("leader_held"): al("red", "workers", "No leader process: background jobs, schedules and goal runs are not running.")
        elif c.get("hb_age_s") is None or c["hb_age_s"] > 60: al("red", "workers", f"The leader's heartbeat is {'missing' if c.get('hb_age_s') is None else str(int(c['hb_age_s'])) + 's old'}: background job workers may be stuck.")
        elif not c.get("leader_job_workers"): al("red", "workers", "Background job workers are not running.")
    elif sysm.get("role") == "leader" and not sysm.get("job_workers"): al("red", "workers", "Background job workers are not running.")
    if sysm.get("disk_free_mb") is not None and sysm["disk_free_mb"] < LIMITS["disk_free_mb"]: al("red", "disk", f"Disk almost full: {sysm['disk_free_mb']} MB free.")
    if sysm.get("mem_avail_mb") is not None and sysm["mem_avail_mb"] < LIMITS["mem_avail_mb"]: al("amber", "memory", f"Memory low: {sysm['mem_avail_mb']} MB available.")
    try: from . import upkeep as _uk; _ukst = _uk.state(); _ukon = _uk.on()
    except Exception: _ukst, _ukon = {}, False
    _ub = _ukst.get("backup") or {}
    if _ub and not _ub.get("ok"): al("amber", "backup", f"Last automatic backup did not complete: {_ub.get('msg', '')[:160]}")
    if age is None: al("amber", "backup", "No backup found yet." + (" The daily automatic backup runs about 10 minutes after a deploy." if _ukon else ""))
    elif age > LIMITS["backup_age_h"]: al("amber", "backup", f"Last backup is {age} hours old.")
    try:   # G5: the off-site copy (S3/R2/B2), shown on the health card; "not configured" says so in words
        from . import offsite_backup as _ob
        tiles["offsite_backup"] = _ob.status(); _oa = _ob.age_alert()
        if _oa: al("amber", "offsite", _oa)
    except Exception: pass
    kd = _knowledge()
    if kd is not None:   # build1: the permanent knowledge dataset's daily integrity check
        if not kd.get("ok"): al("red", "knowledge", "Knowledge dataset integrity check FAILED: " + ("; ".join(p for l in kd.get("locations", []) for p in l.get("problems", []))[:200] or "see data/knowledge_dataset/integrity.json"))
        elif kd.get("age_h", 0) > 50: al("amber", "knowledge", f"Knowledge dataset not checked for {kd['age_h']} hours (daily cron).")
    tiles["knowledge_version"] = (kd or {}).get("current")
    ks = _knowledge_store()
    if ks is not None:   # datacenter-v1: the permanent knowledge store (the app's only knowledge source)
        i, d = ks["integrity"], ks["drill"]
        if i is None: al("amber", "knowledge_store", "Knowledge store has not been verified yet (daily cron: python -m operator_ai.knowledge_store daily).")
        elif not i.get("ok"): al("red", "knowledge_store", "Knowledge store integrity check FAILED: " + ("; ".join(i.get("problems", []))[:220] or "see data/knowledge_store/integrity.json"))
        elif i.get("age_h", 0) > 50: al("amber", "knowledge_store", f"Knowledge store not verified for {i['age_h']} hours (daily cron).")
        _kd = (_ukst.get("ks_drill") or {}).get("msg") or ""   # B17: the in-app upkeep runs this drill weekly; show its last attempt
        if d is None: al("amber", "knowledge_store_drill", "No knowledge store restore drill yet (the app runs it weekly)." + (f" Last attempt: {_kd[:160]}" if _kd else ""))
        elif not d.get("ok"): al("red", "knowledge_store_drill", "Knowledge store restore drill FAILED: " + "; ".join(d.get("problems", []))[:200])
        elif d.get("age_h", 0) > 8 * 24: al("amber", "knowledge_store_drill", f"Knowledge store restore drill is {round(d['age_h'] / 24, 1)} days old (the app runs it weekly)." + (f" Last attempt: {_kd[:160]}" if _kd else ""))
        tiles["knowledge_store_head"] = (i or {}).get("entries"); tiles["knowledge_store_ok"] = (i or {}).get("ok")
    rd = _restore_drill()
    if rd is None: al("amber", "restore_drill", "No restore drill has been run yet (weekly cron runs scripts/restore_drill.py).")
    elif not rd["ok"]: al("red", "restore_drill", f"Last restore drill FAILED ({', '.join(rd['failed'])}). Report: backups/{rd['report']}")
    elif rd["age_d"] > 8: al("amber", "restore_drill", f"Last restore drill was {rd['age_d']} days ago (the app runs it weekly)." + (f" Last attempt: {(_ukst.get('drill') or {}).get('msg', '')[:160]}" if (_ukst.get('drill') or {}).get('msg') else ""))
    tiles["restore_drill_age_d"] = (rd or {}).get("age_d")
    bud = _budget(); tiles["ai_budget"] = bud; th = bud["thresholds"]
    if bud["health"] not in ("ok", "ledger_missing"): al("red", "ai_ledger", f"AI spend ledger problem: {bud.get('reason')}")
    # P9 addendum O4: say what it means for members and whose decision the cap is (an env change), not just the number
    from . import ai_ledger as _L   # B1: name the value that actually sets the cap
    _ceil = _L.activation_cap_ceiling()
    _ceil_s = "off" if _ceil is None else f"${float(_ceil):.0f}"
    _why = (" Members get the built-in (no AI) versions of answers and builds once it is used up. The lifetime cap is OPERATOR_AI_STANDING_LIFETIME_USD"
            f" on Render (now ${float(_L.standing_max_total()):.2f}; activation ceiling {_ceil_s}). Existing approvals follow it after a restart. Your decision.")
    _ov = bud.get("overrun")   # round on 53d72055, C-9: a call that cost more than was held for it is the owner's to know about
    if _ov and _ov.get("count"):
        _l = _ov.get("last") or {}
        al("red", "ai_overrun", f"An AI call cost more than was reserved for it ({_pl.n(_ov['count'], 'time')}; last: held ${float(_l.get('held_usd') or 0):.4f}, cost ${float(_l.get('cost_usd') or 0):.4f}). "
                               f"The true cost is recorded and every later call now holds {float(_ov['ratio']):.2f}x its worst case, so the cap is respected. "
                               "Check the price table against the provider's prices: your decision.")
    if th["100"]: al("red", "ai_budget", f"AI budget used up: ${bud['used_usd']:.2f} of ${bud['cap_usd']:.2f} (spent + reserved + unknown)." + _why)
    elif th["80"]: al("red", "ai_budget", f"AI budget over 80%: ${bud['used_usd']:.2f} of ${bud['cap_usd']:.2f} (spent + reserved + unknown)." + _why)
    elif th["50"]: al("amber", "ai_budget", f"AI budget over 50%: ${bud['used_usd']:.2f} of ${bud['cap_usd']:.2f} (spent + reserved + unknown).")
    pe = provider_error()   # live fix 7: a failing provider is named plainly, with what members get meanwhile
    if pe: al("red", "ai_provider", pe["label"] + ". Members get the built-in (no AI) versions until it recovers." + (" Top up or check the key with the provider: your decision." if pe["kind"] in ("credits", "auth") else ""))
    tiles["ai_provider_error"] = pe
    if bud.get("unknown_count"): al("amber", "ai_unknown", f"{_pl.n(bud['unknown_count'], 'AI call')} with an unknown outcome are held against the budget until reconciled: python -m operator_ai.ai_ledger pending")
    tiles["config_digest"] = config_digest()["digest"]
    status = "red" if any(x["level"] == "red" for x in alerts) else "amber" if alerts else "green"
    return {"status": status, "tiles": tiles, "alerts": alerts, "limits": LIMITS, "at": time.time(), "freshness": freshness(tiles, a, kd, ks, rd)}

# Section 17: every displayed metric exposes its source, how fresh it is and whether data is missing. "missing" means the
# source could not be read (the tile shows unknown, never 0); "no_data" means the source was read and holds nothing yet.
TILE_SOURCES = {
    "requests_5m": "request log of every worker (DATA_DIR/run/metrics-*.json, last 5 minutes)", "errors_5m": "same request log",
    "error_rate_pct": "same request log", "p95_ms": "same request log", "workers_reporting": "worker snapshots under DATA_DIR/run",
    "queue_depth": "jobs table (bound database)", "job_workers": "leader heartbeat / this process", "disk_free_mb": "filesystem of DATA_DIR",
    "disk_used_pct": "filesystem of DATA_DIR", "mem_avail_mb": "/proc/meminfo (Linux only)", "backup_age_h": "newest file under DATA_DIR/backups",
    "knowledge_version": "data/knowledge_dataset/integrity.json", "knowledge_store_head": "knowledge store integrity.json",
    "knowledge_store_ok": "knowledge store integrity.json", "restore_drill_age_d": "newest restore_drill_*.json", "role": "this process",
    "top_routes": "request log of every worker (route templates, last 5 minutes, at most 256 samples per route per worker)",
    "counters": "event counters of every reporting worker since it started; null = none recorded or call site not wired (docs/OBSERVABILITY.md)",
    "ai_budget": "ai_ledger.budget_status() (read-only; HELD with null amounts when the ledger is missing or fails its check)",
    "config_digest": "metrics.config_digest() (environment and config module; secret values excluded)",
}
def freshness(tiles, agg=None, kd=None, ks=None, rd=None, now=None):
    now = now or time.time(); out = {}
    for k, v in tiles.items():
        st = "missing" if v is None else "ok"
        rec = {"source": TILE_SOURCES.get(k, "computed in this request"), "status": st, "as_of": now if v is not None else None}
        out[k] = rec
    if agg is not None:
        for k in ("requests_5m", "errors_5m", "error_rate_pct", "p95_ms"):
            if k in out:
                out[k]["as_of"] = agg.get("as_of")
                if agg.get("data_status") == "no_data": out[k]["status"] = "no_data"
    if "backup_age_h" in out and tiles.get("backup_age_h") is not None: out["backup_age_h"]["age_h"] = tiles["backup_age_h"]
    if "knowledge_version" in out and kd: out["knowledge_version"]["age_h"] = kd.get("age_h")
    if "restore_drill_age_d" in out and rd: out["restore_drill_age_d"]["age_d"] = rd.get("age_d")
    if "mem_avail_mb" in out and tiles.get("mem_avail_mb") is None: out["mem_avail_mb"]["note"] = "not measured on this platform (no /proc/meminfo)"
    return out

def provider_error():
    """The AI provider's last failure, when it is newer than the last success: {"kind", "http", "label", "at"} or None.
    403/402 with a credit or spending-limit body reads "AI provider out of credit (HTTP 403)"; a rejected key reads "AI provider
    rejected the key (HTTP 401)". Per process (the request worker that served the failing call)."""
    try:
        from . import llm
        st = dict(llm._ST)
    except Exception: return None
    at, ok = st.get("last_err_at"), st.get("last_ok")
    if not at or (ok and ok >= at): return None
    import re as _re
    m = _re.search(r"HTTP (\d{3})", st.get("last_err") or ""); code = m.group(1) if m else None
    kind = st.get("kind") or "error"
    what = {"credits": "AI provider out of credit", "auth": "AI provider rejected the key", "rate_limit": "AI provider is rate-limiting calls",
            "timeout": "AI provider is timing out"}.get(kind, "AI provider calls are failing")
    return {"kind": kind, "http": code, "label": what + (f" (HTTP {code})" if code else ""), "at": at}
