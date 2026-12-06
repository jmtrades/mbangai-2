"""t918u offline fuzz through the real app (TestClient, temp data dir, no AI): Whop event orders vs an oracle, paywall across plan/role
states, tenant isolation with random ids, input validation on every API route. Seeded."""
import json, os, random, sys, time, collections, datetime as dt
import pytest
# t966u: this is a long, seeded fuzz HARNESS (12,000 HTTP requests plus the Whop order oracle: it ran past 20 minutes and was killed by the suite's
# per-file timeout), it reads a box-only path (/workspace/review/paywall-t909u/repo) and writes its report under /workspace/review/fuzz-t918u.
# It is not part of the default run: set RUN_FUZZ_APP_T918U=1 (optionally N_FUZZ_HTTP=500 for a short pass) to run it.
if os.environ.get("RUN_FUZZ_APP_T918U") != "1": pytest.skip("opt-in fuzz harness: set RUN_FUZZ_APP_T918U=1 (see the note at the top of this file)", allow_module_level=True)
sys.path.insert(0, "/workspace/review/paywall-t909u/repo")
SEED = int(os.environ.get("FUZZ_SEED", "918")); R = random.Random(SEED)
from fastapi.testclient import TestClient
from operator_ai import whop_billing as W, paywall, credits, tenancy, buyer
from tests.test_api_exec import app, owner  # noqa
from tests.test_paywall_t909u import gate  # noqa
from tests.test_whop_billing_20261203 import _sign

res = collections.OrderedDict(); fails = collections.defaultdict(list)
def rec(layer, ok, detail=None):
    r = res.setdefault(layer, [0, 0]); r[1] += 1
    if ok: r[0] += 1
    elif len(fails[layer]) < 10: fails[layer].append(detail)

def iso(t): return dt.datetime.fromtimestamp(t, dt.timezone.utc).isoformat().replace("+00:00", "Z")

def ev(typ, mem, tid=None, status=None, ts=None, product=W.PRODUCT_ID):
    if typ.startswith("membership."):
        d = {"id": mem, "product_id": product, "status": status or ("canceled" if "deactivated" in typ else "active"), "metadata": {}}
    else:
        d = {"id": "pay_" + str(R.randint(1, 10**9)), "membership_id": mem, "metadata": {"app": "mbangai", **({"mbang_tenant": tid} if tid else {})}}
        if product != W.PRODUCT_ID: d["metadata"] = {"app": "other"}; d["product_id"] = product
    e = {"id": "msg_" + str(R.randint(1, 10**12)), "type": typ, "api_version": "v1", "data": d}
    if ts is not None: e["timestamp"] = iso(ts)
    return e

def send(w, e, mid=None, bad_sig=False):
    b = json.dumps(e).encode(); h = _sign(b, mid=mid)
    if bad_sig: h["webhook-signature"] = "v1,AAAA"
    return w.post("/api/webhooks/whop", content=b, headers=h)

def plan_of(tid):
    with tenancy.use(tid): return (credits._wallet() or {}).get("plan")

EFFECT = {"payment.succeeded": True, "membership.activated": True, "membership.went_valid": True, "membership.deactivated": False,
          "membership.went_invalid": False}

def effect(typ, status):
    if typ in EFFECT: return EFFECT[typ]
    if typ == "membership.updated":
        if status in ("canceled", "cancelled", "expired"): return False
        if status in ("active", "trialing"): return True
    return None

def signup(app, n):
    buyer._RL.clear()
    c = TestClient(app); c.__enter__()
    r = c.post("/api/signup", json={"invite": buyer.new_invite("fuzz", 7, "fuzz"), "business": f"Fuzz Co {n} {R.randint(0,99999)}", "display": "F",
                                    "username": f"fuzz-{n}-{R.randint(0, 10**9)}", "password": "fuzz-password-123", "accept_terms": True})
    assert r.status_code == 200, r.text
    return c, r.json()["tenant"]["id"]

def test_fuzz(app, gate):  # noqa
    w = TestClient(app)
    # ---------------- A. Whop event sequences vs oracle ----------------
    NSEQ = int(os.environ.get("N_SEQ", "3000"))
    users = [signup(app, i) for i in range(12)]
    for s_i in range(NSEQ):
        c, tid = users[s_i % len(users)]
        with tenancy.use(tid): credits.set_plan("free", "fuzz-reset")
        paywall.invalidate()
        mem = f"mem_seq_{s_i}_{R.randint(0, 10**6)}"
        base = time.time() - 86400 * R.randint(1, 30)
        k = R.randint(1, 8); events = []
        for j in range(k):
            typ = R.choice(["payment.succeeded", "membership.activated", "membership.deactivated", "membership.updated", "membership.updated",
                            "membership.went_valid", "membership.went_invalid", "invoice.paid"])
            status = R.choice(["active", "trialing", "canceled", "expired", "past_due", "completed"]) if typ == "membership.updated" else None
            ts = None if R.random() < 0.1 else base + R.randint(0, 86400)
            events.append((typ, status, ts))
        # delivery order: shuffle; duplicates (same webhook id); bad signatures
        deliveries = []
        for j, (typ, status, ts) in enumerate(events):
            if not typ.startswith("membership.") and typ != "invoice.paid": events[j] = (typ, status, ts, True)   # carries mbang_tenant
            else: events[j] = (typ, status, ts, False)
            deliveries.append((j, "msg_seq%d_%d" % (s_i, j), False))
            if R.random() < 0.25: deliveries.append((j, "msg_seq%d_%d" % (s_i, j), False))       # exact duplicate (retry)
            if R.random() < 0.1: deliveries.append((j, "msg_seq%d_%dbad" % (s_i, j), True))       # forged
        R.shuffle(deliveries)
        # oracle: last delivered effective event in time; events without timestamp: arrival order
        applied = []   # (order_key, effect)
        seen_ids = set(); clock = 0
        for j, mid, bad in deliveries:
            typ, status, ts, carries = events[j]
            e = ev(typ, mem, tid=tid if carries else None, status=status, ts=ts)
            if typ == "membership.updated": e["data"]["status"] = status
            r = send(w, e, mid=mid, bad_sig=bad)
            if bad: rec("whop_bad_signature", r.status_code == 400, (r.status_code,)); continue
            if mid in seen_ids: continue
            seen_ids.add(mid); clock += 1
            ef = effect(typ, status)
            if ef is None or typ == "invoice.paid": continue
            applied.append((ts, clock, ef, carries))
        # oracle on the membership's own state (row status) and whether it is linked to the workspace
        row = None; stored = None; linked = False
        for ts, clk, ef, carries in sorted(applied, key=lambda a: a[1]):
            if row is not None and ts is not None and stored is not None and ts < stored:
                if carries: linked = True          # stale but names the workspace: link, newest stored state applies
                continue
            row = "active" if ef else "ended"
            linked = linked or carries
            if ts is not None: stored = ts
        exp = "membership" if (linked and row == "active") else "free"
        got = plan_of(tid)
        rec("whop_sequences", got == exp, {"events": events, "deliveries": deliveries, "expected": exp, "got": got})

    # ---------------- B. paywall across plan states, roles, owner exemption ----------------
    NP = int(os.environ.get("N_PW", "3000"))
    anon = TestClient(app, raise_server_exceptions=False)
    probes = [("/api/threads", "GET"), ("/api/mbang/agent/threads", "POST"), ("/api/credits", "GET"), ("/api/membership", "GET"),
              ("/api/me", "GET"), ("/pricing", "GET"), ("/api/browser/sessions", "GET"), ("/", "GET")]
    for i in range(NP):
        who = R.choice(["anon", "unpaid", "paid", "paid_then_cancel"])
        path, meth = R.choice(probes)
        html = R.random() < 0.3
        hdr = {"accept": "text/html"} if html else {}
        if who == "anon":
            c = anon; exp_block = not paywall.member_may(path, meth) and path not in ("/", "/pricing")
        else:
            c, tid = users[i % len(users)]
            with tenancy.use(tid): credits.set_plan("membership" if who != "unpaid" else "free", "fuzz")
            paywall.invalidate()
            if who == "paid_then_cancel":
                mem = f"mem_pw_{i}"; send(w, ev("payment.succeeded", mem, tid=tid, ts=time.time() - 10))
                send(w, ev("membership.deactivated", mem, ts=time.time() - 5)); paywall.invalidate()
            exp_block = who in ("unpaid", "paid_then_cancel") and not paywall.member_may(path, meth)
        r = c.request(meth, path, headers=hdr, follow_redirects=False, json={} if meth == "POST" else None)
        blocked = (r.status_code == 402 and "membership_required" in r.text) or (r.status_code == 303 and r.headers.get("location") == "/membership")
        if who == "anon" and path.startswith("/api/") and path not in ("/api/me",):
            ok = r.status_code in (401, 402, 403) if exp_block else True
        else: ok = blocked == exp_block if exp_block or who != "anon" else True
        rec("paywall_http", ok, (who, meth, path, r.status_code, exp_block))

    # ---------------- C. tenant isolation ----------------
    NT = int(os.environ.get("N_TEN", "40"))
    tens = [signup(app, 1000 + i) for i in range(NT)]
    marks = {}
    for i, (c, tid) in enumerate(tens):
        with tenancy.use(tid): credits.set_plan("membership", "fuzz")
        paywall.invalidate()
        mark = f"MARKER{i}X{R.randint(0, 10**6)}"
        r = c.post("/api/leads", json={"name": mark, "email": f"{mark.lower()}@example.com"})
        marks[tid] = (mark, r.status_code)
    NI = int(os.environ.get("N_ISO", "20000"))
    tids = [t for _, t in tens]
    for i in range(NI):
        a = R.randrange(len(tens)); b = R.randrange(len(tens))
        ca, ta = tens[a]; tb = tids[b]
        variant = R.choice(["t_path", "t_path", "query", "header", "cookie_swap", "token_prefix", "lead_id"])
        mk_b = marks[tb][0]
        if variant == "t_path":
            r = ca.get(f"/t/{tb}/report"); leak = mk_b in r.text
            ok = (a == b) or r.status_code in (401, 402, 403, 404) or not leak
        elif variant == "query":
            r = ca.get(f"/api/leads?tenant={tb}&tid={tb}"); ok = mk_b not in r.text or a == b
        elif variant == "header":
            r = ca.get("/api/leads", headers={"x-tenant": tb, "x-tenant-id": tb}); ok = mk_b not in r.text or a == b
        elif variant == "cookie_swap":
            # A's session cookie with B's tenant prefix: must not become B
            tok = ca.cookies.get("opai_session") or ""
            parts = tok.split(".", 2)
            forged = f"T.{tb}.{parts[2]}" if len(parts) == 3 else f"T.{tb}.x"
            # harness t918u: one shared cookie-less client (a new TestClient per case started a new event-loop thread each time:
            # 233 threads, and the 20k/12k run took over 15 min)
            r = anon.get("/api/leads", headers={"x-session": forged})
            ok = mk_b not in r.text or a == b
        elif variant == "token_prefix":
            r = ca.get("/api/leads", headers={"x-session": f"T.{tb}." + "a" * 32}); ok = mk_b not in r.text or a == b
        else:
            r = ca.get(f"/api/leads/{R.randint(1, 50)}"); ok = mk_b not in r.text or a == b
        rec("tenant_isolation", ok, (variant, ta, tb, r.status_code, r.text[:120]))

    # ---------------- D. input validation on every API route ----------------
    def flat(routes):
        for r in routes:
            if type(r).__name__ == "_IncludedRouter": yield from flat(r.original_router.routes)
            elif hasattr(r, "routes") and type(r).__name__ == "Mount": continue
            else: yield r
    routes = []
    for r in flat(app.router.routes):
        p = getattr(r, "path", None); ms = getattr(r, "methods", None) or set()
        if p and p.startswith("/api/") and "/webhooks/" not in p and "logout" not in p:
            for m in ms - {"HEAD", "OPTIONS"}: routes.append((m, p))
    BODIES = [{}, [], None, "", 0, -1, 1e308, True, {"text": "x" * 20000}, {"text": None}, {"text": ["a"]}, {"question": {"$ne": None}},
              {"__proto__": {"admin": True}}, {"id": "../../etc/passwd"}, {"email": "not-an-email"}, {"amount": "NaN"}, {"plan": "<script>alert(1)</script>"},
              {"text": "\u0000\u202e"}, {"limit": -5}, {"page": "abc"}, [1, 2, 3], "plain string", {"nested": {"a": {"b": {"c": {"d": 1}}}}}]
    NF = int(os.environ.get("N_FUZZ_HTTP", "12000"))
    c_paid, tid_paid = tens[0]
    codes = collections.Counter()
    for i in range(NF):
        m, p = R.choice(routes)
        path = p
        import re as _re
        path = _re.sub(r"\{([^}:]+)(?::[^}]+)?\}", lambda mm: R.choice(["1", "abc", "..", "%2e%2e", "9" * 30, "-1", R.choice(tids)]), path)
        body = R.choice(BODIES)
        who = R.choice(["anon", "paid"])
        c = anon if who == "anon" else c_paid
        kw = {}
        if m in ("POST", "PUT", "PATCH"):
            if isinstance(body, str): kw = {"content": body, "headers": {"content-type": "application/json"}}
            else: kw = {"content": json.dumps(body), "headers": {"content-type": R.choice(["application/json", "text/plain", "application/x-www-form-urlencoded"])}}
        try: r = c.request(m, path, follow_redirects=False, **kw); code = r.status_code
        except Exception as e: code = f"crash:{type(e).__name__}"
        codes[str(code)] += 1
        # a webhook whose signing secret isn't configured answers 503 on purpose (closed), which is not a crash
        configured_closed = code == 503 and p.endswith("/webhook")
        rec("api_input_fuzz", not (isinstance(code, str) or code >= 500) or configured_closed, (who, m, path, str(body)[:80], code))
    res["api_input_fuzz_codes"] = dict(codes)

    out = {"seed": SEED, "layers": {k: v for k, v in res.items()}, "fails": fails}
    json.dump(out, open(f"/workspace/review/fuzz-t918u/app_{SEED}.json", "w"), indent=1, default=str)
