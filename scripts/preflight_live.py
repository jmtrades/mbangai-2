"""Go-live preflight: checks every prerequisite for (1) the box itself, (2) Meta Ads + lead webhooks, (3) Google Calendar
bookings and (4) a hosted HTTPS deploy, for the owner workspace and every tenant, and prints exactly what is missing.

Read-only and offline: no call to Meta, Google, xAI or any outside host; nothing is changed, sent or switched.
Never prints a secret: vault fields and env values are reported as set / not set only. Does not open the secrets file
or data/live_owner_password.txt (only checks they exist and are private).
Usage: .venv/bin/python scripts/preflight_live.py [--json] [--env deploy/.env] [--base http://127.0.0.1:8850]
Exit code: 0 = nothing missing for go-live, 1 = something is missing (listed), 2 = preflight itself failed."""
import json, os, shutil, stat, subprocess, sys, time, urllib.request
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
os.environ.setdefault("OPERATOR_DISABLE_LLM", "1")      # importing the app modules must never reach a model
from operator_ai import config, settings, connections, tenancy, db
from operator_ai.live import meta, gcal

ARGS = sys.argv[1:]
def arg(name, default):
    return ARGS[ARGS.index(name) + 1] if name in ARGS else default
BASE = arg("--base", "http://127.0.0.1:" + os.environ.get("OPERATOR_PORT", "8850"))
ENVF = Path(arg("--env", str(ROOT / "deploy/.env")))
OUT = []        # {"area", "item", "ok", "detail", "kind"}  kind: need = blocks go-live, info = by design / FYI

def add(area, item, ok, detail="", kind="need"): OUT.append({"area": area, "item": item, "ok": bool(ok), "detail": detail, "kind": kind})

def private(p):
    try: return not (p.stat().st_mode & (stat.S_IRWXG | stat.S_IRWXO))
    except FileNotFoundError: return None

def env_file(p):
    """KEY=VALUE names only; values are kept in memory to judge 'set' / https / 1 and never printed."""
    d = {}
    if p.exists():
        for line in p.read_text().splitlines():
            line = line.strip()
            if line and not line.startswith("#") and "=" in line:
                k, v = line.split("=", 1); d[k.strip()] = v.strip().strip('"').strip("'")
    return d

def box():
    A = "1. Box / app"
    try:
        r = json.loads(urllib.request.urlopen(BASE + "/ready", timeout=20).read())
        add(A, "app answers /ready", r.get("ready"), f"db={r.get('db')} index={r.get('index')} embeddings={r.get('embeddings')} llm={r.get('llm')}")
        add(A, "AI model reachable", r.get("llm") in ("connected", "checking"), f"llm={r.get('llm')} (checking = no probe since restart; open the app once)", "info")
    except Exception as e:
        add(A, "app answers /ready", False, f"{BASE}/ready: {type(e).__name__}")
    wd = ROOT / "data/watchdog.pid"
    alive = wd.exists() and subprocess.run(["kill", "-0", wd.read_text().strip()], capture_output=True).returncode == 0
    add(A, "watchdog running", alive, "scripts/ensure_running.sh starts it; cron re-runs it every minute")
    try: cron = subprocess.run(["crontab", "-l"], capture_output=True, text=True).stdout
    except FileNotFoundError: cron = ""   # no cron on this machine: the entries below just report missing
    add(A, "cron: watchdog entry", "# operator-ai watchdog" in cron)
    add(A, "cron: KB snapshot entry", "kb_snapshot.sh" in cron, "", "info")
    bk = sorted((ROOT / "backups").glob("data_*.tgz"), key=lambda p: p.stat().st_mtime)
    age = (time.time() - bk[-1].stat().st_mtime) / 3600 if bk else None
    add(A, "recent DB backup (< 7h)", age is not None and age < 7, f"newest {age:.1f}h old" if age is not None else "no backups yet")
    free = shutil.disk_usage(config.DATA_DIR).free / 1e9
    add(A, "disk free > 5 GB", free > 5, f"{free:.1f} GB free")
    sf = Path(config.SECRETS_FILE)
    add(A, "secrets file present and private (0600)", private(sf), "content not read" if sf.exists() else "missing")
    add(A, "data/secrets vault dir private", private(ROOT / "data/secrets"), "", "need")
    pw = ROOT / "data/live_owner_password.txt"
    add(A, "live owner account created", pw.exists() and bool(db.q("SELECT 1 FROM users WHERE role='owner' LIMIT 1", one=True)),
        "password file exists (not read); owner user in operator.db")
    try:
        bud = int(settings.get("ai_token_budget", 0) or 0)
        add(A, "AI token budget approved (live workspace)", bud > 0, f"{bud} tokens", "info")
    except Exception as e:
        add(A, "AI token budget readable", False, type(e).__name__)

def workspace(label, public_url):
    """Meta + Calendar gates for the currently bound workspace (owner or a tenant)."""
    st = {c["id"]: c for c in connections.status()}
    f = lambda cid: {x["id"]: x["set"] for x in st[cid]["fields"]}
    A = f"2. Meta Ads + lead webhooks [{label}]"
    g = meta.gates(); mf = f("meta_ads")
    add(A, "Meta system-user token in vault", mf["access_token"], "Business Settings > System users > token with ads_read (+ leads_retrieval, ads_management for paused drafts)")
    add(A, "Meta app secret in vault", mf["app_secret"], "signs webhooks + appsecret_proof")
    add(A, "ad account id in vault", mf["ad_account_id"], "act_...")
    add(A, "ad account on the allowlist", g.get("allowlist_size", 0) > 0, "box only: scripts/tenant_admin.py (needs Junior's yes)")
    add(A, "webhook verify token in vault", mf["verify_token"], "you choose it; paste the same value in the Meta app's Webhooks page")
    add(A, "Facebook Page id (lead forms)", mf["page_id"], "page that owns the lead forms", "info")
    add(A, "public HTTPS callback URL for Meta", bool(public_url), (public_url or "<https://your-domain>") + webhook_path(label))
    lt = (st["meta_ads"].get("last_test") or {})
    add(A, "read-only connection test passed", lt.get("ok"), "Connections > Meta > Test (only after the token is saved)")
    add(A, "switch live_meta_enabled", True, "ON" if settings.get("live_meta_enabled", False) is True else "OFF by design: flip only with Junior's yes (tenant_admin --juniors-yes)", "info")
    A = f"3. Google Calendar bookings [{label}]"
    cf = f("google_calendar")
    add(A, "OAuth client id in vault", cf["client_id"], "Google Cloud > OAuth client (Web), scopes calendar.events + calendar.freebusy")
    add(A, "OAuth client secret in vault", cf["client_secret"])
    add(A, "OAuth refresh token in vault", cf["refresh_token"], "consent once with the booking calendar's Google account")
    add(A, "calendar id set", cf["calendar_id"], "defaults to 'primary' if empty", "info")
    tz = settings.get("calendar_timezone", "") or ""
    add(A, "calendar timezone", True, tz or "Europe/London (default)", "info")
    blk = [str(x).lower() for x in (settings.get("calendar_blocked_attendees", []) or [])] + [x.lower() for x in getattr(gcal, "NEVER_INVITE", [])]
    add(A, "never-invite list covers Junior's addresses", all(e in blk for e in ("jmtrades1990@gmail.com", "juniorcontentai@gmail.com")), "built in", "info")
    lt = (st["google_calendar"].get("last_test") or {})
    add(A, "read-only connection test passed", lt.get("ok"), "Connections > Google Calendar > Test")
    add(A, "switch live_calendar_enabled", True, "ON" if settings.get("live_calendar_enabled", False) is True else "OFF by design: flip only with Junior's yes", "info")
    return f("hosting")

def webhook_path(label): return "/t/<tenant-id>/webhooks/meta" if label == "owner" else f"/t/{label}/webhooks/meta"

def hosting(public_url):
    A = "4. Hosted deploy (HTTPS)"
    e = env_file(ENVF)
    add(A, "deploy env file exists", ENVF.exists(), f"{ENVF.relative_to(ROOT) if ENVF.is_relative_to(ROOT) else ENVF} (copy deploy/.env.template)")
    if ENVF.exists(): add(A, "deploy env file private (0600)", private(ENVF))
    dom = e.get("OPERATOR_DOMAIN", "")
    add(A, "OPERATOR_DOMAIN set (a real domain)", bool(dom) and "." in dom and not dom.endswith(".example") and dom != "example.com", "needs a domain + DNS A/AAAA record to the server (registrar login)")
    add(A, "ACME_EMAIL set (Let's Encrypt notices)", "@" in e.get("ACME_EMAIL", ""))
    add(A, "OPERATOR_COOKIE_SECURE=1", e.get("OPERATOR_COOKIE_SECURE") == "1", "session cookies only over HTTPS")
    add(A, "XAI key provided to the server", bool(e.get("XAI_API_KEY")) or bool(e.get("OPERATOR_SECRETS_FILE")), "XAI_API_KEY or OPERATOR_SECRETS_FILE in the deploy env (value not shown)")
    add(A, "off-box backup target set", bool(e.get("OPERATOR_OFFSITE_BACKUP")), "rsync/rclone destination for backups/ (optional but recommended)", "info")
    add(A, "public URL saved in Connections > Hosting", bool(public_url), public_url or "not set")
    if public_url: add(A, "public URL is https://", public_url.startswith("https://"), public_url)
    add(A, "a server to run it on", False, "a VPS/host account is a paid item: needs Junior's OK (nothing bought)", "need")

def main():
    try:
        box()
        hp = workspace("owner", None)
        public_url = (connections.get("hosting", "public_base_url") or "") if hp.get("public_base_url") else ""   # URL, not a secret
        for t in tenancy.all_tenants():
            if t.get("status") != "active": add("tenants", f"tenant {t['id']}", True, f"status {t.get('status')}: skipped", "info"); continue
            with tenancy.use(t): workspace(t["id"], public_url)
        if not tenancy.all_tenants(): add("tenants", "client workspaces", True, "none provisioned yet (scripts/tenant_create.py)", "info")
        hosting(public_url)
    except Exception as e:
        print(f"preflight failed: {type(e).__name__}: {str(e)[:200]}"); return 2
    missing = [o for o in OUT if o["kind"] == "need" and not o["ok"]]
    if "--json" in ARGS:
        print(json.dumps({"checked": len(OUT), "missing": len(missing), "items": OUT}, indent=1)); return 1 if missing else 0
    area = None
    for o in OUT:
        if o["area"] != area: area = o["area"]; print(f"\n{area}")
        mark = "OK  " if o["ok"] else ("MISSING" if o["kind"] == "need" else "note")
        print(f"  [{mark:7}] {o['item']}" + (f"  ({o['detail']})" if o["detail"] else ""))
    print(f"\n{len(OUT)} checks, {len(missing)} missing for go-live." + ("" if missing else " Ready."))
    if missing:
        print("Still needed:"); [print(f"  - {o['area']}: {o['item']}") for o in missing]
    return 1 if missing else 0
sys.exit(main())
