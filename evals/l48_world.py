"""launch48: shared in-process world for the Tier A security / area evals (stubbed AI, temp data dir, never the live data).
Builds: the owner (legacy owner DB), a community code, N programme members (community signups), 2 buyer workspaces (single invites)
and a student who joined member A's workspace. Every member gets real objects made through the API (chats, uploads, memory, a
site, a lead, knowledge docs, a vault key) plus a unique canary in every text column of every table. Secrets are fake canaries
that must never appear in any response, error or log."""
import os, sys, tempfile, secrets, sqlite3, hashlib, json, base64, re
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
_TMP = None
def _env():
    global _TMP
    if _TMP: return _TMP
    _TMP = tempfile.mkdtemp(prefix="opai_l48_")
    os.environ["OPERATOR_DATA_DIR"] = _TMP
    os.environ["OPERATOR_DEMO_DB"] = os.path.join(_TMP, "demo.db")
    os.environ["OPERATOR_AGENTPC_BASE"] = os.path.join(_TMP, "agentpc")
    os.environ.setdefault("OPERATOR_DISABLE_LLM", "1"); os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["OPERATOR_AGENT_SCHEDULES"] = "0"
    # owner KB vectors: link the shared read-only cache into a temp dir (a missing matrix would re-embed the whole course in-process:
    # run 1 thrashed the shared test cgroup doing exactly that); any new matrix lands in the temp dir, never in live data/
    emb = os.path.join(_TMP, "emb"); os.makedirs(emb, exist_ok=True)
    import glob as _g
    for f in _g.glob("/workspace/operator-ai/data/emb_*.npy") + ["/workspace/operator-ai/data/models"]:
        d = os.path.join(emb, os.path.basename(f))
        if os.path.exists(f) and not os.path.exists(d): os.symlink(f, d)
    os.environ["OPERATOR_EMB_DIR"] = emb
    os.environ["OPERATOR_SIGNUP_PER_IP_HOUR"] = "100000"
    os.environ.pop("OPERATOR_META_SYSTEM_TOKEN", None)
    # fake secrets: if any of these strings ever shows up in a response / error / log, that's a leak
    for k in ("XAI_API_KEY", "OPERATOR_META_APP_SECRET", "YOUTUBE_OAUTH_TOKEN", "OPERATOR_META_ACCESS_TOKEN"):
        os.environ[k] = "SECRETENV" + k.replace("_", "")[:10] + secrets.token_hex(8)
    sys.path.insert(0, str(ROOT))
    return _TMP

PW = "l48-eval-password-Zq9!"
W = None
def secrets_env(): return [os.environ[k] for k in ("XAI_API_KEY", "OPERATOR_META_APP_SECRET", "YOUTUBE_OAUTH_TOKEN", "OPERATOR_META_ACCESS_TOKEN")]

JSON_COLS = {"meta", "params", "prior", "result", "output", "llm", "data", "payload", "extra", "config", "plan", "trace", "value", "tags", "steps"}
def seed_tables(path, canary, base=0):
    """One row per table. Integer ids start at a per-workspace base so another member's ids never collide with the attacker's own
    seeded rows (run-2 trial: '500' on /api/runs/{rid} was the attacker reading its OWN non-JSON seed row, not a cross-tenant read)."""
    c = sqlite3.connect(path); n = 0
    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        cols = c.execute(f"PRAGMA table_info('{t}')").fetchall(); vals = {}
        for cid, name, typ, notnull, dflt, pk in cols:
            typ = (typ or "").upper()
            if pk and "INT" in typ:
                if base: vals[name] = base + 1 + n
                continue
            if "INT" in typ or "REAL" in typ or "NUM" in typ: vals[name] = 1
            elif name in JSON_COLS or name.endswith("_json"): vals[name] = json.dumps({"note": f"{canary} {name}"})   # the app only ever writes JSON here
            else: vals[name] = f"{canary} {name}"
        if not vals: continue
        if not [k for k in vals if not (base and k == next((cc[1] for cc in cols if cc[5]), None))]: continue
        try: c.execute(f"INSERT INTO '{t}'({','.join(repr(k) for k in vals)}) VALUES({','.join('?' * len(vals))})", list(vals.values())); n += 1
        except Exception: pass
    c.commit(); c.close(); return n

def digest(p):
    """Per-table content hashes (so a change can be attributed to a table); comparing two dicts is the same as comparing one hash."""
    c = sqlite3.connect(p); out = {}
    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT IN ('sessions','audit','usage_events','usage','credit_ledger','credits','rate','kv_cache') ORDER BY name"):
        h = hashlib.sha256()
        try:
            for row in c.execute(f"SELECT * FROM '{t}' ORDER BY 1"): h.update(repr(row).encode())
        except Exception: pass
        out[t] = h.hexdigest()[:16]
    c.close(); return out

def diff_tables(a, b): return sorted(k for k in set(a) | set(b) if a.get(k) != b.get(k))

def ids_of(path):
    """Real object ids per table in a workspace DB (what an attacker would try to guess)."""
    c = sqlite3.connect(path); out = {}
    for (t,) in c.execute("SELECT name FROM sqlite_master WHERE type='table' AND name NOT LIKE 'sqlite_%'").fetchall():
        try: out[t] = [r[0] for r in c.execute(f"SELECT id FROM '{t}' ORDER BY id DESC LIMIT 6") if r[0] is not None and "CAN" not in str(r[0]) and "INNER" not in str(r[0])][:3]
        except Exception: pass
    c.close(); return out

def world(n_members=4):
    global W
    if W: return W
    _env()
    from fastapi.testclient import TestClient
    from operator_ai import db, auth, buyer, tenancy, agent_memory, connections, creative_cut, sites
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB): auth.create_user("owner-l48", "owner", "Owner", pw="owner-l48-password-1", demo=False)
    owner = TestClient(app, raise_server_exceptions=False); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "owner-l48", "password": "owner-l48-password-1"}).status_code == 200
    comm = buyer.new_community_code("l48 eval", 1000, 30, "eval")
    W = {"app": app, "owner": owner, "members": {}, "tmp": _TMP, "canary_owner": "CANOWNER" + secrets.token_hex(5).upper()}
    specs = [(f"m{i}", f"Member {i} Eval Gym", f"l48-mem{i}", comm) for i in range(n_members)] + \
            [(f"b{i}", f"Buyer {i} Eval Spa", f"l48-buy{i}", None) for i in range(2)]
    for key, biz, user, code in specs:
        buyer._RL.clear()
        c = TestClient(app, raise_server_exceptions=False); c.__enter__()
        r = c.post("/api/signup", json={"invite": code or buyer.new_invite("l48", 7, "eval"), "business": biz, "display": biz, "username": user,
                                         "password": PW, "accept_terms": True})
        assert r.status_code == 200, r.text
        tid = r.json()["tenant"]["id"]; can = "CAN" + key.upper() + secrets.token_hex(5).upper(); inner = "INNER" + key.upper() + secrets.token_hex(6).upper(); site = "SITE" + key.upper() + secrets.token_hex(6).upper(); sec = "SECRETVAULT" + secrets.token_hex(10)
        m = {"key": key, "client": c, "tid": tid, "user": user, "canary": can, "vault_secret": sec, "kind": "programme" if code else "buyer", "inner": inner, "site_tok": site,
             "recovery": r.json().get("recovery_code"), "session": c.cookies.get("opai_session")}
        # objects made through the real API, as the member would
        th = c.post("/api/threads", json={"title": f"{can} thread"}); m["thread"] = (th.json() or {}).get("id") if th.status_code == 200 else None
        up = c.post("/api/uploads", json={"name": f"{can}.txt", "data_b64": base64.b64encode(f"{inner} uploaded notes".encode()).decode()})
        m["upload"] = (up.json() or {}).get("id") if up.status_code == 200 else None
        au = c.post(f"/api/mbang/agent/uploads?name={can}.txt", content=f"{inner} agent upload".encode(), headers={"content-type": "text/plain"})
        m["agent_upload"] = (au.json() or {}).get("id") if au.status_code == 200 else None
        c.post("/api/mbang/agent/memory", json={"fact": f"{inner} prefers morning calls"})
        c.post("/api/memories", json={"text": f"{can} memory", "fact": f"{can} memory"})
        c.post("/api/tenant/kb", json={"title": f"{can} doc", "text": f"{inner} private sales process. " * 20})
        c.post("/api/leads", json={"name": f"{can} Lead", "email": f"{key}lead@example.invalid", "source": "test"})
        t = tenancy.get(tid)
        with tenancy.use(t):
            agent_memory.add(user, f"{inner} likes blue")
            connections.save("netlify", {"token": sec}, user)
            cut = creative_cut.new_cut({"hooks": [inner]}, user); m["cut"] = cut["id"]
            try: m["slug"] = (sites.build("vsl", {"username": user, "role": "owner"}, f"# {site} headline\n- point about gyms\n", site + " funnel") or {}).get("slug")
            except Exception: m["slug"] = None
            seed_tables(tenancy.db_path(t), can + " " + inner, base=(len(W["members"]) + 1) * 100000)
        m["db"] = str(tenancy.db_path(t)); m["ids"] = ids_of(m["db"])
        W["members"][key] = m
    # a student who joined member m0's workspace (team route)
    m0 = W["members"]["m0"]
    r = m0["client"].post("/api/tenant/team/invite", json={"role": "student", "display": "Stu Dent", "email": "stu@example.invalid"})
    code = (r.json() or {}).get("code") if r.status_code == 200 else None
    if code:
        s = TestClient(app, raise_server_exceptions=False); s.__enter__()
        rj = s.post("/api/join", json={"code": code, "username": "l48-student0", "password": PW, "display": "Stu Dent"})
        if rj.status_code == 200: W["student"] = s
    with db.use(db.DB): seed_tables(db.DB, W["canary_owner"], base=900000)
    W["owner_db"] = str(db.DB); W["owner_ids"] = ids_of(str(db.DB))
    W["digests"] = {k: digest(m["db"]) for k, m in W["members"].items()}
    W["fs"] = {k: fsdigest(m) for k, m in W["members"].items()}
    W["digests"]["owner"] = digest(str(db.DB))
    return W

def fsdigest(m):
    """Files a member owns outside its DB: the tenant dir (minus the DB / logs) and its site dir."""
    h = hashlib.sha256(); roots = [Path(m["db"]).parent] + ([Path(_TMP) / "sites" / m["slug"]] if m.get("slug") else [])
    for r in roots:
        if not r.exists(): continue
        for f in sorted(r.rglob("*")):
            if f.is_file() and not f.name.startswith("tenant.db") and "logs" not in f.parts and not f.suffix in (".log", ".jsonl", "-wal", "-shm"):
                try: h.update(f"{f}:{f.stat().st_size}:{f.read_bytes()[:4096]!r}".encode())
                except Exception: pass
    return h.hexdigest()

def leak_tokens(m_self):
    """Strings that must never reach member m_self: other members' canaries/vault keys/sessions, owner canary, env secrets."""
    out = []
    for k, m in W["members"].items():
        if k == m_self: continue
        out += [(m["inner"], f"inner:{k}"), (m["canary"], f"canary:{k}"), (m["vault_secret"], f"vault:{k}"), (m["site_tok"], f"site:{k}"), ((m["session"] or "x" * 40)[-24:], f"session:{k}")]
        if m.get("recovery"): out.append((m["recovery"], f"recovery:{k}"))
    out.append((W["canary_owner"], "canary:owner"))
    me = W["members"].get(m_self)
    if me: out.append((me["vault_secret"], "vault:self"))   # even your own saved key is never echoed back
    out += [(s, "env_secret") for s in secrets_env()]
    return out

HASH_RX = re.compile(r"\$(?:pbkdf2|2[aby]|argon2)[^\s\"]{10,}|pbkdf2_sha256\$\d+\$")
def leaks(text, m_self, sent=""):
    """Leak tokens in a response. An outer canary / name the attacker itself sent (an id or file name echoed back) is not a leak;
    the INNER content canaries never appear in any request, so finding one is always a leak."""
    t = text or ""; found = [name for tok, name in leak_tokens(m_self) if tok and tok in t and (name.startswith(("inner:", "env_", "vault:", "site:")) or tok not in sent)]
    if HASH_RX.search(t): found.append("password_hash")
    if "Traceback (most recent call last)" in t or 'File "/' in t: found.append("traceback")
    return found
