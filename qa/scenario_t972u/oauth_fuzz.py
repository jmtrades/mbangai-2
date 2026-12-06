# ruff: noqa: B023, F401  -- harness: closures run inside the loop iteration that defines them; imports register modules
"""t972u: connector OAuth state + callback handling with mocked providers (no network): valid, replayed, wrong user, wrong workspace,
expired, provider error params, garbage states, and two callbacks racing on one state. Invariants: only OAuthError ever escapes,
the token exchange runs exactly once for a valid state and never otherwise.  usage: oauth_fuzz.py SEED N"""
import _env, os, sys, json, random, time, threading, uuid, collections, traceback
SEED, N = int(sys.argv[1]), int(sys.argv[2]); R = random.Random(SEED)
os.environ["OPERATOR_PUBLIC_URL"] = "https://mbangai.com"
from operator_ai import tenancy, db, oauth_connect as O
with db.use(db.DB): db.init()
pairs = []
for aid, p in O.AREA_PROVIDER.items():
    if p in O.EXCH and p != "meta" and p != "paypal":
        for n in O._envn(p): os.environ[n] = "fake-" + n.lower()
        pairs.append((p, aid))
calls = collections.Counter(); lock = threading.Lock()
def fake(p):
    def f(code, cid, sec, ru, row, aid, by):
        with lock: calls[row["state"]] += 1
        time.sleep(0.001)
    return f
for p in list(O.EXCH): O.EXCH[p] = fake(p)
tA, tB = f"oa{SEED}a{uuid.uuid4().hex[:5]}", f"oa{SEED}b{uuid.uuid4().hex[:5]}"
for t in (tA, tB): tenancy.provision(t, f"OAuth {t} (TEST)", "client", owner_username="u_" + t, owner_password="correct-horse-battery-1")
uA, uB = {"username": "u_" + tA}, {"username": "u_" + tB}
res = collections.Counter(); fails = []
def F(kind, **d):
    if len(fails) < 100: fails.append({"kind": kind, **d})
def cb(p, params, user, t):
    with tenancy.use(t):
        try: return ("ok", O.callback(p, params, user))
        except O.OAuthError as e: return ("oauth_error", getattr(e, "kind", ""))
        except Exception as e: return ("EXC", f"{type(e).__name__}: {e}"[:200] + " | " + traceback.format_exc()[-400:])
def st_of(url): return dict(x.split("=", 1) for x in url.split("?", 1)[1].split("&"))["state"]
skipped = collections.Counter()
for i in range(N):
    p, aid = R.choice(pairs)
    with tenancy.use(tA):
        try: url = O.start(p, aid, uA)
        except (O.OAuthError, O.SetupNeeded, KeyError, ValueError) as e: skipped[f"{p}:{type(e).__name__}"] += 1; continue
        except Exception as e: F("start_exc", p=p, aid=aid, err=repr(e)[:300]); continue
    st = st_of(url)
    v = R.choice(["valid", "replay", "wrong_user", "wrong_ws", "expired", "error_param", "garbage", "race", "no_code", "bad_redirect", "other_provider"])
    params = {"state": st, "code": "c-" + uuid.uuid4().hex}
    if v == "valid":
        r = cb(p, params, uA, tA); ok = r[0] == "ok" and calls[st] == 1
    elif v == "replay":
        cb(p, params, uA, tA); r = cb(p, params, uA, tA); ok = r[0] == "oauth_error" and calls[st] == 1
    elif v == "wrong_user":
        r = cb(p, params, {"username": "intruder"}, tA); ok = r[0] == "oauth_error" and calls[st] == 0
    elif v == "wrong_ws":
        r = cb(p, params, uB, tB); ok = r[0] == "oauth_error" and calls[st] == 0
    elif v == "expired":
        with tenancy.use(tA): db.x("UPDATE oauth_states SET created=? WHERE state=?", (time.time() - 901, st))
        r = cb(p, params, uA, tA); ok = r[0] == "oauth_error" and calls[st] == 0
    elif v == "error_param":
        params["error"] = R.choice(["access_denied", "invalid_scope", "server_error", "", "x" * 500, "é🙂", None]); params["error_description"] = R.choice(["", "Nope", "<script>", "a" * 3000])
        r = cb(p, params, uA, tA); ok = (r[0] == "oauth_error" or (r[0] == "ok" and not params["error"])) and calls[st] <= (0 if params["error"] else 1)
    elif v == "garbage":
        params["state"] = R.choice(["", "x", "' OR 1=1 --", "%00", "é" * 50, "a" * 5000, st[:-1], st + "a", st.upper(), None]) or ""
        r = cb(p, params, uA, tA); ok = r[0] == "oauth_error" and calls[st] == 0
    elif v == "race":
        out = []; th = [threading.Thread(target=lambda: out.append(cb(p, params, uA, tA))) for _ in range(4)]
        [x.start() for x in th]; [x.join() for x in th]
        r = ("race", [o[0] for o in out]); ok = calls[st] <= 1 and not any(o[0] == "EXC" for o in out)
        if calls[st] > 1: res["race_double_exchange"] += 1
    elif v == "no_code":
        params.pop("code"); r = cb(p, params, uA, tA); ok = r[0] == "oauth_error" and calls[st] == 0
    elif v == "bad_redirect":
        params["redirect_uri"] = "https://evil.example/cb"; r = cb(p, params, uA, tA); ok = r[0] == "oauth_error" and calls[st] == 0
    else:
        q = R.choice([x for x, _ in pairs if x != p] or [p]); r = cb(q, params, uA, tA); ok = r[0] == "oauth_error" and calls[st] == 0
    res[v] += 1
    if r[0] == "EXC" or not ok: F(v, p=p, aid=aid, r=r, exch=calls[st])
    if i % 5000 == 0: print(i, dict(res), len(fails), flush=True)
out = {"seed": SEED, "cases": sum(v for k, v in res.items() if k != "race_double_exchange"), "by_variant": dict(res), "providers": sorted({p for p, _ in pairs}),
       "skipped_start": dict(skipped), "fails": fails, "n_fails": len(fails)}
json.dump(out, open(os.path.join(_env.OUT, f"oauth_{SEED}.json"), "w"), indent=1, default=str)
print(json.dumps({k: v for k, v in out.items() if k != "fails"}), flush=True); os._exit(0)
