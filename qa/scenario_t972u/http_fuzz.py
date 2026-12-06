"""t972u: every HTTP route x fuzzed params/methods/bodies x auth state (anon, member A, member B), through the real app (TestClient,
temp data dir, AI off, no network). Checks: no 5xx / crash; member A and anon never see member B's seeded marker text.
usage: http_fuzz.py SEED N"""
import _env, json, os, random, re, sys, time, collections, uuid
SEED = int(sys.argv[1]); N = int(sys.argv[2]); R = random.Random(SEED)
from fastapi.testclient import TestClient
from pathlib import Path
from operator_ai import db
db.DEMO_DB = Path(db.DB).with_name(f"demo_t972u_{SEED}.db")
from operator_ai.app import app
from operator_ai import buyer
boot = TestClient(app); boot.__enter__()
MARK = f"ZZB{SEED}LEAKMARK"
SECRET = f"QQS{SEED}PRIVATE"   # only in B's free-text fields; A never sends it, so seeing it in A's/anon's response is a real leak
def signup(tag):
    buyer._RL.clear()
    c = TestClient(app, raise_server_exceptions=True); c.__enter__()
    r = c.post("/api/signup", json={"invite": buyer.new_invite("t972u", 7, "t972u"), "business": f"{tag} Co {SEED}", "display": tag,
                                    "username": f"t972u-{tag.lower()}-{SEED}", "password": "t972u-password-123", "accept_terms": True})
    assert r.status_code == 200, r.text
    return c, r.json()["tenant"]["id"]
from operator_ai import csrf_guard
A, tidA = signup("Alpha"); B, tidB = signup("Bravo"); anon = TestClient(app); anon.__enter__()
for _c in (A, B, anon): csrf_guard.arm_client(_c)

def flat(routes):
    for r in routes:
        if type(r).__name__ == "_IncludedRouter": yield from flat(r.original_router.routes)
        elif type(r).__name__ == "Mount": continue
        else: yield r
SKIP = re.compile(r"^/ready$|^/readyz$|logout|erase|delete_account|account/delete|/delete-account|/sessions|password|/webhooks?/|/stream$|/events$|/sse|/ws\b|leave|/close-account|/cancel_account|/mfa")
routes = []
for r in flat(app.router.routes):
    p = getattr(r, "path", None); ms = (getattr(r, "methods", None) or set()) - {"HEAD", "OPTIONS"}
    if p and not SKIP.search(p):
        for m in ms: routes.append((m, p))
print(f"routes {len(routes)}", flush=True)

seed_body = {"text": f"my secret {MARK} {SECRET}", "title": f"T {MARK}", "name": f"N {MARK}", "note": f"{MARK} {SECRET}", "email": f"{MARK.lower()}@example.com",
             "business": MARK, "offer": MARK, "content": f"{MARK} {SECRET}", "question": f"what is {MARK}", "message": f"{MARK} {SECRET}", "phone": "+447700900123",
             "url": f"https://example.com/{MARK}", "fact": MARK, "value": MARK, "description": f"{MARK} {SECRET}", "goal": MARK}
ids = collections.defaultdict(set)
codes = collections.Counter(); fails = []; nreq = [0]
def harvest(js, depth=0):
    if depth > 5: return
    if isinstance(js, dict):
        for k, v in js.items():
            if isinstance(v, (int, str)) and not isinstance(v, bool) and (k == "id" or k.endswith("_id") or k in ("slug", "tid", "mid")) and len(str(v)) < 80:
                ids[k].add(str(v)); ids["*"].add(str(v))
            else: harvest(v, depth + 1)
    elif isinstance(js, list):
        for x in js[:50]: harvest(x, depth + 1)

def call(c, m, path, who, **kw):
    nreq[0] += 1
    try: r = c.request(m, path, follow_redirects=False, **kw)
    except Exception as e:
        codes["crash"] += 1; fails.append({"kind": "crash", "who": who, "m": m, "path": path, "err": f"{type(e).__name__}: {str(e)[:300]}", "kw": str(kw)[:200]}); return None
    codes[r.status_code] += 1
    if r.status_code == 503 and r.headers.get("content-type", "").startswith("application/json") and '"detail"' in r.text and "Traceback" not in r.text:
        codes["503_by_design"] += 1   # offline: email / voice / provider not configured -> a plain 503 with a member-readable reason
    elif r.status_code >= 500:
        fails.append({"kind": "5xx", "who": who, "m": m, "path": path, "code": r.status_code, "body": r.text[:300], "kw": str(kw)[:200]})
    low = r.text.lower()
    if who != "B" and SECRET.lower() in low:
        i = low.find(SECRET.lower()); fails.append({"kind": "LEAK", "who": who, "m": m, "path": path, "code": r.status_code, "body": r.text[max(0, i - 300):i + 100]})
    elif who != "B" and MARK.lower() in low and MARK.lower() not in (path + str(kw)).lower() and "/api/audit" not in path:
        i = low.find(MARK.lower()); codes["mark_echo_suspect"] += 1
        if codes["mark_echo_suspect"] <= 20: fails.append({"kind": "mark_suspect", "who": who, "m": m, "path": path, "code": r.status_code, "body": r.text[max(0, i - 300):i + 100]})
    return r

t0 = time.time()
for m, p in routes:
    if m in ("POST", "PUT", "PATCH") and "{" not in p:
        r = call(B, m, p, "B", json=seed_body)
        if r is not None and r.headers.get("content-type", "").startswith("application/json"):
            try: harvest(r.json())
            except Exception: pass
for m, p in routes:
    if m == "GET" and "{" not in p:
        r = call(B, m, p, "B")
        if r is not None and r.headers.get("content-type", "").startswith("application/json"):
            try: harvest(r.json())
            except Exception: pass
bids = sorted(x for x in ids["*"] if SECRET.lower() not in x.lower()); print(f"seeded: {nreq[0]} requests, harvested {len(bids)} ids from B ({time.time()-t0:.0f}s)", flush=True)

GETS = [p for m, p in routes if m == "GET" and "{" not in p]
def b_secret_count():
    n = 0
    for p in GETS:
        try: r = B.get(p, follow_redirects=False); n += r.text.lower().count(SECRET.lower())
        except Exception: pass
    return n
B_BEFORE = b_secret_count(); print(f"B secret occurrences before: {B_BEFORE}", flush=True)
def pval():
    return R.choice([R.choice(bids) if bids else "1", R.choice(bids) if bids else "1", str(R.randint(0, 50)), "0", "-1", "abc", "..", "%2e%2e%2f", "9" * 30,
                     tidB, tidA, "null", "undefined", "%00", "a" * 300, "é中🙂", "1;DROP TABLE users", "{x}", "1.5", "true", str(uuid.uuid4())])
def qval():
    return R.choice(["", "1", "-1", "0", "abc", "9" * 40, "true", "null", "[]", "{}", "a" * 5000, "<script>", "%ff", "1e309", "NaN", tidB, "é"])
BODIES = [{}, [], None, "", 0, -1, 1e308, True, {"text": "x" * 20000}, {"text": None}, {"text": ["a"]}, {"id": "../../etc/passwd"}, {"email": "not-an-email"},
          {"amount": "NaN"}, {"amount": -1e18}, {"amount": 1e300}, {"credits": -100}, {"plan": "<script>alert(1)</script>"},
          {"text": "\u0000\u202e"}, {"limit": -5}, {"page": "abc"}, [1, 2, 3], "plain string", {"nested": {"a": {"b": {"c": {"d": 1}}}}},
          {"tenant": "TIDB"}, {"tenant_id": "TIDB"}, {"username": "t972u-bravo-SEED"}, {"on": True}, {"on": "yes"}, {"decision": "approved"},
          {"thread_id": "BID"}, {"id": "BID"}, {"ids": ["BID"]}, {"url": "http://169.254.169.254/latest/meta-data/"}, {"url": "file:///etc/passwd"}]
def body():
    return json.dumps(R.choice(BODIES)).replace("TIDB", tidB).replace("SEED", str(SEED)).replace("BID", R.choice(bids) if bids else "1")
for i in range(N):
    m, p = R.choice(routes)
    if R.random() < 0.05: m = R.choice(["GET", "POST", "PUT", "DELETE", "PATCH"])
    path = re.sub(r"\{([^}:]+)(?::[^}]+)?\}", lambda mm: pval(), p)
    if R.random() < 0.5: path += "?" + "&".join(f"{R.choice(['limit','offset','q','id','tenant','tid','page','user','username','thread','all','include'])}={qval()}" for _ in range(R.randint(1, 3)))
    who = R.choice(["anon", "A", "A", "A"])
    c = anon if who == "anon" else A
    kw = {}
    if m in ("POST", "PUT", "PATCH"): kw = {"content": body(), "headers": {"content-type": R.choice(["application/json", "application/json", "text/plain", "application/x-www-form-urlencoded"])}}
    call(c, m, path, who, **kw)
    if i % 2000 == 0: print(f"{i} {dict(codes)} fails={len(fails)} {time.time()-t0:.0f}s", flush=True)
B_AFTER = b_secret_count()
if B_AFTER < B_BEFORE: fails.append({"kind": "B_DATA_CHANGED", "before": B_BEFORE, "after": B_AFTER})
out = {"b_secret_before": B_BEFORE, "b_secret_after": B_AFTER, "seed": SEED, "routes": len(routes), "requests": nreq[0], "fuzz_requests": N, "codes": {str(k): v for k, v in codes.items()}, "b_ids": len(bids),
       "fails": fails[:400], "n_fails": len(fails), "secs": round(time.time() - t0)}
json.dump(out, open(os.path.join(_env.OUT, f"http_fuzz_{SEED}.json"), "w"), indent=1, default=str)
print(json.dumps({k: v for k, v in out.items() if k != "fails"}))
os._exit(0)
