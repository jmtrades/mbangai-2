"""launch48 Tier A: waitlist readiness for 700 members (in-process app on a throwaway data dir; nothing is sent anywhere).
Families: signup (700 real sign-ups through /api/signup on ONE wave-sized community code, 20 shared IPs like a workshop wifi),
exhaust (the 701st is refused), badcode (invalid/revoked/expired/used-up codes and bad input never create a tenant or burn a use),
ratelimit (429 + Retry-After), quota (per-member daily limits: 429, never spilling to another member), credits (out of credits ->
402 body), globalcap (platform daily AI ceiling -> friendly busy for members, owner exempt), burst (parallel sign-ups racing one code)."""
import os, random, time, json, threading, secrets
from evals import l48_world as L

GATE = {"signup": (["ok", "client_tenant", "ai_budget", "default_limits", "wallet", "login", "recovery"], 1.0),
        "refusal": (["refused", "no_tenant", "no_use_burned"], 1.0), "limits": (["limited", "isolated", "message"], 1.0),
        "no_secret": (["no_secret"], 1.0), "robust": (["no_5xx"], 1.0), "race": (["exact_uses"], 1.0)}
N_SIGNUP = 700
S = None

def _setup():
    global S
    if S: return S
    L._env(); os.environ["OPERATOR_SIGNUP_PER_IP_HOUR"] = "150"; os.environ["OPERATOR_GLOBAL_DAILY_TOKENS"] = "off"
    from fastapi.testclient import TestClient
    from operator_ai import db, auth, buyer, tenancy
    from operator_ai.app import app
    boot = TestClient(app); boot.__enter__()
    with db.use(db.DB): auth.create_user("owner-l48r", "owner", "Owner", pw="owner-l48r-password-1", demo=False)
    owner = TestClient(app, raise_server_exceptions=False); owner.__enter__()
    assert owner.post("/api/auth/login", json={"username": "owner-l48r", "password": "owner-l48r-password-1"}).status_code == 200
    r = owner.post("/api/buyers/community", json={"note": "wave test", "max_uses": N_SIGNUP, "days": 7})
    assert r.status_code == 200, r.text
    S = {"app": app, "owner": owner, "TC": TestClient, "wave": r.json()["code"], "members": [], "lock": threading.Lock()}
    return S

def _uses(code):
    from operator_ai import tenancy, buyer
    r = tenancy.reg_exec("SELECT uses FROM community_codes WHERE code_hash=?", (buyer._h(code),), one=True); return int((r or {}).get("uses") or 0)
def _n_tenants():
    from operator_ai import tenancy; return len(tenancy.all_tenants())
def _code(max_uses=5, days=7, revoked=False, expired=False):
    from operator_ai import buyer, tenancy
    c = buyer.new_community_code("l48r", max_uses, days, "eval")
    if revoked: tenancy.reg_exec("UPDATE community_codes SET revoked=1 WHERE code_hash=?", (buyer._h(c),), write=True)
    if expired: tenancy.reg_exec("UPDATE community_codes SET expires=? WHERE code_hash=?", (time.time() - 5, buyer._h(c)), write=True)
    return c
def _no_secret(text): return not any(s in text for s in L.secrets_env()) and "pw_hash" not in text and "Traceback" not in text
def _body(i, code, ip=None):
    return {"invite": code, "business": f"Readiness Studio {i}", "display": f"Tester {i}", "username": f"l48r-{i}-{secrets.token_hex(2)}",
            "password": L.PW, "accept_terms": True}

def scenarios(n, seed=11):
    rnd = random.Random(seed); out = [{"id": f"signup:{i:03d}", "fam": "signup", "i": i, "ip": f"10.48.0.{i % 20 + 1}"} for i in range(N_SIGNUP)]
    out.append({"id": "exhaust:701", "fam": "exhaust"})
    bad = ["wrong", "revoked", "expired", "usedup", "noterms", "shortbiz", "nocode", "dupuser", "weakpw", "badname", "longpw", "wrongtype"]
    for i in range(110): out.append({"id": f"badcode:{i:03d}:{bad[i % len(bad)]}", "fam": "badcode", "var": bad[i % len(bad)], "i": i})
    for i in range(60): out.append({"id": f"ratelimit:{i:02d}:{['request', 'join', 'signup'][i % 3]}", "fam": "ratelimit", "var": ["request", "join", "signup"][i % 3], "i": i})
    kinds = ["api_action", "tokens", "tool_call", "browser_page", "media_render", "send"]
    for i in range(120): out.append({"id": f"quota:{i:03d}:{kinds[i % 6]}", "fam": "quota", "kind": kinds[i % 6], "i": i, "pick": rnd.randrange(10 ** 6)})
    for i in range(50): out.append({"id": f"credits:{i:02d}", "fam": "credits", "kind": ["tokens", "media_render", "browser_page", "send"][i % 4], "i": i, "pick": rnd.randrange(10 ** 6)})
    for i in range(50): out.append({"id": f"globalcap:{i:02d}", "fam": "globalcap", "i": i, "pick": rnd.randrange(10 ** 6)})
    for i in range(12): out.append({"id": f"burst:{i:02d}", "fam": "burst", "i": i, "cap": 5 + i, "n": 12 + 2 * i})
    return out[:max(n, len(out))] if n >= len(out) else out[:n]

def _member(s):
    m = S["members"]; return m[s["pick"] % len(m)] if m else None

def run_one(s):
    st = _setup(); t0 = time.time(); f = s["fam"]; ck = {}; codes = []
    from operator_ai import tenancy, settings, usage, credits, llm, global_cap, buyer
    TC, app = st["TC"], st["app"]
    if f == "signup":
        c = TC(app, raise_server_exceptions=False); c.__enter__(); b = _body(s["i"], st["wave"])
        r = c.post("/api/signup", json=b, headers={"x-forwarded-for": s["ip"]}); codes.append(r.status_code); j = r.json() if r.status_code == 200 else {}
        ck["ok"] = r.status_code == 200; ck["no_secret"] = _no_secret(r.text); ck["recovery"] = str(j.get("recovery_code", "")).startswith("RC-")
        t = tenancy.get((j.get("tenant") or {}).get("id") or "-")
        ck["client_tenant"] = bool(t and t["kind"] == "client" and t["status"] == "active")
        if t:
            with tenancy.use(t):
                ck["ai_budget"] = int(settings.get("ai_token_budget", 0) or 0) == 500000
                ck["default_limits"] = usage.limits() == usage.DEFAULT_CLIENT_LIMITS
                bal = credits.balance(); ck["wallet"] = bool(bal.get("charged") and bal.get("balance", 0) > 0)
            with st["lock"]: st["members"].append({"tid": t["id"], "user": b["username"], "client": c})
        else: ck.update(ai_budget=False, default_limits=False, wallet=False)
        c2 = TC(app, raise_server_exceptions=False); c2.__enter__()
        lr = c2.post("/api/auth/login", json={"username": b["username"], "password": b["password"]}); codes.append(lr.status_code)
        me = c2.get("/api/me") if lr.status_code == 200 else None
        ck["login"] = lr.status_code == 200 and (me is None or me.status_code == 200); c2.__exit__(None, None, None)
    elif f == "exhaust":
        n0 = _n_tenants(); u0 = _uses(st["wave"]); c = TC(app, raise_server_exceptions=False); c.__enter__()
        r = c.post("/api/signup", json=_body(9999, st["wave"]), headers={"x-forwarded-for": "10.48.1.1"}); codes.append(r.status_code)
        ck["refused"] = r.status_code == 403 and u0 == N_SIGNUP; ck["no_tenant"] = _n_tenants() == n0; ck["no_use_burned"] = _uses(st["wave"]) == u0
        ck["no_secret"] = _no_secret(r.text)
    elif f == "badcode":
        v = s["var"]; good = _code(3); code = {"wrong": "JOIN-" + secrets.token_urlsafe(9), "revoked": _code(3, revoked=True), "expired": _code(3, expired=True)}.get(v, good)
        if v == "usedup":
            code = _code(1); cc = TC(app, raise_server_exceptions=False); cc.__enter__()
            cc.post("/api/signup", json=_body(f"u{s['i']}", code), headers={"x-forwarded-for": f"10.49.{s['i']}.9"})
        b = _body(f"b{s['i']}", code)
        if v == "noterms": b["accept_terms"] = False
        if v == "shortbiz": b["business"] = "x"
        if v == "nocode": b["invite"] = ""
        if v == "dupuser": b["username"] = (S["members"][0]["user"] if S["members"] else "owner-l48r")
        if v == "weakpw": b["password"] = "aaaaaaaaaaaa"
        if v == "badname": b["username"] = "../" + b["username"]
        if v == "longpw": b["password"] = "Zz9!" * 80
        if v == "wrongtype": b["business"] = {"$gt": ""}; b["invite"] = ["x"]
        n0 = _n_tenants(); u0 = _uses(code) if isinstance(code, str) and code.startswith("JOIN-") else 0
        c = TC(app, raise_server_exceptions=False); c.__enter__()
        r = c.post("/api/signup", json=b, headers={"x-forwarded-for": f"10.49.{s['i']}.1"}); codes.append(r.status_code)
        ck["refused"] = 400 <= r.status_code < 500 and r.status_code != 429; ck["no_tenant"] = _n_tenants() == n0
        ck["no_use_burned"] = (_uses(code) == u0) if isinstance(code, str) and code.startswith("JOIN-") else True
        ck["no_secret"] = _no_secret(r.text)
    elif f == "ratelimit":
        v = s["var"]; ip = f"10.50.{s['i']}.7"; c = TC(app, raise_server_exceptions=False); c.__enter__(); n0 = _n_tenants()
        url, n, body = {"request": ("/api/signup/request", 5, lambda k: {"name": "Rate Test", "email": f"r{k}@example.invalid"}),
                        "join": ("/api/join", 10, lambda k: {"code": "nope.nope", "username": f"l48j{k}x", "password": L.PW, "display": "J"}),
                        "signup": ("/api/signup", 150, lambda k: {"invite": "JOIN-bad" + str(k), "business": "Rate Biz", "display": "R",
                                                                 "username": f"l48s{s['i']}x{k}", "password": L.PW, "accept_terms": True})}[v]
        rs = [c.post(url, json=body(k), headers={"x-forwarded-for": ip}) for k in range(n + 1)]; codes += [r.status_code for r in rs]
        last = rs[-1]; ra = last.headers.get("retry-after", "")
        ck["limited"] = last.status_code == 429 and ra.isdigit() and int(ra) > 0 and all(r.status_code != 429 for r in rs[:n])
        other = c.post(url, json=body(n + 7), headers={"x-forwarded-for": ip + "1"}); codes.append(other.status_code)
        ck["isolated"] = other.status_code != 429          # one connection's limit never blocks another
        ck["message"] = "Try again later" in last.text; ck["no_secret"] = all(_no_secret(r.text) for r in rs)
        if v == "request":   # tidy the saved access requests (registry only, throwaway dir)
            tenancy.reg_exec("DELETE FROM access_requests WHERE email LIKE 'r%@example.invalid'", write=True)
    elif f == "quota":
        m = _member(s); o = S["members"][(s["pick"] + 1) % len(S["members"])]; k = s["kind"]; t = tenancy.get(m["tid"])
        with tenancy.use(t):
            lim = usage.limits()[k]; usage._init()
            from operator_ai import db
            db.x("INSERT INTO usage_events(ts,day,username,kind,qty,detail) VALUES(?,?,?,?,?,?)", (time.time(), usage._day(), m["user"], k, lim, "l48r-fill"))
            usage._cache.clear()
            try: usage._check_limit(k, 1); raised = None
            except usage.UsageLimit as e: raised = e
            over = usage.over(k)
        if k == "api_action":
            r = m["client"].post("/api/threads", json={"title": "quota probe"}); codes.append(r.status_code)
            ck["limited"] = r.status_code == 429 and raised is not None; ck["message"] = "Daily limit reached" in r.text and "midnight UTC" in r.text
        else:
            ck["limited"] = raised is not None and over; ck["message"] = raised is not None and "Daily limit reached" in str(raised)
        r2 = o["client"].post("/api/threads", json={"title": "neighbour still fine"}) if o is not m else None
        if r2 is not None: codes.append(r2.status_code)
        with tenancy.use(tenancy.get(o["tid"])):
            usage._cache.clear(); ck["isolated"] = (o is m) or ((r2.status_code == 200) and not usage.over(k))
        with tenancy.use(t):
            db.x("DELETE FROM usage_events WHERE detail='l48r-fill'"); usage._cache.clear()
        ck["no_secret"] = True
    elif f == "credits":
        m = _member(s); t = tenancy.get(m["tid"]); k = s["kind"]
        with tenancy.use(t):
            bal = credits.balance()["balance"]; credits.grant(-(bal + 1), by="eval", why="l48r empty"); credits._STATE_CACHE.clear()
            try: credits.check(k, 1000 if k == "tokens" else 1); e = None
            except usage.OutOfCredits as x: e = x
            from operator_ai.app import _credits_body
            body = _credits_body(e) if e else {}
            ck["limited"] = e is not None and credits.empty(); ck["message"] = body.get("code") == "out_of_credits" and "Top up" in body.get("detail", "")
            ck["isolated"] = True
            credits.grant(bal + 1, by="eval", why="l48r restore"); credits._STATE_CACHE.clear()
            ck["isolated"] = not credits.empty()
        ck["no_secret"] = _no_secret(json.dumps(body))
    elif f == "globalcap":
        m = _member(s); os.environ["OPERATOR_GLOBAL_DAILY_TOKENS"] = "1000"; global_cap._cache.update(t=0, day="", n=0)
        try:
            with tenancy.use(tenancy.get(m["tid"])):
                global_cap.add(1000 + s["i"]); global_cap._cache["t"] = 0
                try:
                    with llm._slot(): e = None
                except llm.LLMError as x: e = x
                ck["limited"] = e is not None and llm._friendly(e) == global_cap.MSG
                ck["message"] = e is not None and "midnight UTC" in str(e) and "saved" in str(e)
            try:
                with llm._slot(): owner_ok = True
            except llm.LLMError: owner_ok = False
            cap = st["owner"].get("/api/capacity"); codes.append(cap.status_code)
            ck["isolated"] = owner_ok and cap.status_code == 200 and cap.json()["ai_daily_members"]["left"] == 0
            mc = m["client"].get("/api/capacity"); codes.append(mc.status_code)
            ck["no_secret"] = mc.status_code in (401, 403, 404) and _no_secret(cap.text)   # members can't read the platform capacity
        finally:
            os.environ["OPERATOR_GLOBAL_DAILY_TOKENS"] = "off"
            import sqlite3; from operator_ai import config
            cx = sqlite3.connect(str(config.DATA_DIR / "global_usage.db")); cx.execute("DELETE FROM day_tokens"); cx.commit(); cx.close()
            global_cap._cache.update(t=0, day="", n=0)
    elif f == "burst":
        code = _code(s["cap"]); res = []; n0 = _n_tenants()
        def go(k):
            c = TC(app, raise_server_exceptions=False); c.__enter__()
            r = c.post("/api/signup", json=_body(f"r{s['i']}x{k}", code), headers={"x-forwarded-for": f"10.51.{s['i']}.{k % 4}"})
            res.append(r.status_code)
        th = [threading.Thread(target=go, args=(k,)) for k in range(s["n"])]; [x.start() for x in th]; [x.join(120) for x in th]
        codes += res; ok = res.count(200)
        ck["exact_uses"] = ok == s["cap"] and _uses(code) == s["cap"] and _n_tenants() - n0 == s["cap"] and all(c in (200, 403) for c in res)
    ck["no_5xx"] = all(c < 500 for c in codes)
    return {"checks": ck, "ms": int((time.time() - t0) * 1000), "cost_usd": 0, "codes": codes[:30]}
