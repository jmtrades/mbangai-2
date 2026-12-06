# ruff: noqa: B023, F401  -- harness: closures run inside the loop iteration that defines them; imports register modules
"""t972u: sign-up, sign-in, sessions and password reset through the real app (TestClient, temp data dir, offline).
- sign-up with generated usernames / emails / passwords (unicode, confusables, case, spaces, long): only 200/400/403/409, never 5xx;
  a stored sign-in name is always lower-case ASCII
- racing sign-ups for one name (double click): exactly one account, no 5xx, the login row points at a workspace that has that user
- sign-in with case/space variants, wrong passwords, unicode; session cookies tampered (other workspace prefix, truncated, random): 401
- recovery-code reset: wrong codes refused, the old code stops working after a reset, sessions signed out
usage: auth_fuzz.py SEED N"""
import os
os.environ["OPERATOR_SIGNUP_PER_IP_HOUR"] = "1000000"; os.environ["OPERATOR_SIGNUP_DAILY_CAP"] = "1000000"; os.environ["OPERATOR_LOGIN_FAILS_PER_IP"] = "1000000"
import _env, sys, json, random, re, threading, collections, uuid, traceback
SEED, N = int(sys.argv[1]), int(sys.argv[2]); R = random.Random(SEED)
def _signed_in(r):   # /api/me answers 200 {"user": null} when signed out (a generated name like "null" matched the text before)
    try: return bool((r.json() or {}).get("user"))
    except Exception: return False
from fastapi.testclient import TestClient
from pathlib import Path
from operator_ai import db
db.DEMO_DB = Path(db.DB).with_name(f"demo_t972u_auth_{SEED}.db")
from operator_ai.app import app
from operator_ai import buyer, tenancy, auth
boot = TestClient(app); boot.__enter__()
res = collections.Counter(); fails = []
def F(kind, **d):
    if len(fails) < 200: fails.append({"kind": kind, **d})
def inv(): return buyer.new_invite("t972u", 7, "t972u")
def rnd_name():
    base = R.choice(["sam", "jo.smith", "a_b-c", "x" * 39, "x" * 41, "ab", "Sam", "SAM", "sam ", " sam", "s\u200bam", "ｓａｍ", "sаm", "admin", "owner-x", "demo1",
                     "sample", "über", "名字", "o'brien", "a@b.co", "Jane@Shop.com", "jane@shop", "jane@@shop.com", "jane@shop.c", "j+tag@shop.com",
                     "jane@xn--80ak6aa92e.com", "jane@mailinator.com", "a" * 64 + "@x.com", "a" * 65 + "@x.com", "", " ", "null", "<b>x</b>", "1;--", "../x"])
    return base + (str(R.randint(0, 10 ** 6)) if R.random() < 0.7 and base.strip() else "")
def rnd_pw(): return R.choice(["t972u-password-123", "short", "", "a" * 201, "password123", "pässwörd-ünïcode-1", "🙂🙂🙂🙂🙂🙂🙂🙂🙂🙂", "        x       ", None, 12345678, ["x"]])
accounts = []
for i in range(N):
    buyer._RL.clear()
    v = R.choice(["signup", "signup", "race", "login", "session", "reset"])
    try:
        if v == "signup":
            c = TestClient(app); name = rnd_name(); pw = rnd_pw()
            body = {"invite": inv(), "business": R.choice(["Co", "", "é" * 90, "<script>", "Biz " + str(i)]), "display": R.choice(["Sam", "", "名", "x" * 200]),
                    "password": pw, "accept_terms": R.choice([True, True, False, "yes", None])}
            body["username" if R.random() < 0.6 else "email"] = name
            if R.random() < 0.5: body.update(display="Sam", password="t972u-password-123", accept_terms=True, business="Biz " + str(i)); pw = body["password"]
            r = c.post("/api/signup", json=body); res[f"signup_{r.status_code}"] += 1
            if r.status_code >= 500 or r.status_code not in (200, 400, 403, 409, 422): F("signup_status", code=r.status_code, body=body, text=r.text[:200])
            if r.status_code == 200:
                tid = r.json()["tenant"]["id"]
                stored = [x["username"] for x in tenancy.reg_exec("SELECT username FROM logins WHERE tid=?", (tid,)) or []]
                if not stored or any(s != s.lower() or not re.fullmatch(r"[a-z0-9._%+@-]+", s) for s in stored): F("stored_name", body=body, stored=stored)
                accounts.append({"u": stored[0] if stored else name, "pw": pw, "tid": tid, "rc": r.json().get("recovery_code"), "c": c})
        elif v == "race":
            name = f"race{SEED}x{i}" + R.choice(["", "@shop.com"]); out = []
            def go():
                c = TestClient(app)
                try: out.append(c.post("/api/signup", json={"invite": inv(), "business": "Race Co", "display": "R", "username": name, "password": "t972u-password-123", "accept_terms": True}).status_code)
                except Exception as e: out.append(f"EXC {type(e).__name__}: {e}"[:200])
            th = [threading.Thread(target=go) for _ in range(R.choice([2, 3, 4]))]; [x.start() for x in th]; [x.join() for x in th]
            n200 = sum(1 for o in out if o == 200); res["race_runs"] += 1
            rows = tenancy.reg_exec("SELECT * FROM logins WHERE username=?", (name,)) or []
            if n200 != 1 or any(isinstance(o, str) or (isinstance(o, int) and o >= 500) for o in out) or len(rows) != 1: F("signup_race", name=name, out=out, logins=len(rows))
            else:
                with tenancy.use(tenancy.login_tenant(name)):
                    if not db.q("SELECT 1 FROM users WHERE username=?", (name,), one=True): F("race_login_points_to_wrong_ws", name=name)
        elif v == "login" and accounts:
            a = R.choice(accounts); c = TestClient(app)
            u = R.choice([a["u"], a["u"].upper(), " " + a["u"] + " ", a["u"] + "\u200b", a["u"][:-1], a["u"].title()])
            pw = R.choice([a["pw"], a["pw"], "wrong-password-1", a["pw"] + " ", "", a["pw"].upper() if isinstance(a["pw"], str) else "x"])
            r = c.post("/api/auth/login", json={"username": u, "password": pw}); res[f"login_{r.status_code}"] += 1
            want_ok = pw == a["pw"] and u.strip().lower() == a["u"]
            if r.status_code >= 500: F("login_5xx", u=u, text=r.text[:200])
            elif r.status_code == 200 and not want_ok: F("login_should_fail", u=u, pw_variant=pw != a["pw"])
            elif want_ok and r.status_code not in (200, 429): F("login_should_work", u=u, code=r.status_code, text=r.text[:200])
            if r.status_code == 200:
                me = c.get("/api/me")
                if me.status_code != 200 or a["u"] not in me.text: F("me_after_login", code=me.status_code, text=me.text[:200])
        elif v == "session" and len(accounts) >= 2:
            a, b = R.sample(accounts, 2); tok = a["c"].cookies.get("opai_session") or ""
            mut = R.choice(["other_prefix", "trunc", "random", "empty", "double", "case"])
            if mut == "other_prefix" and tok.startswith("T."): t2 = "T." + b["tid"] + "." + tok.split(".", 2)[2]
            elif mut == "trunc": t2 = tok[:-3]
            elif mut == "random": t2 = "T." + a["tid"] + "." + uuid.uuid4().hex
            elif mut == "empty": t2 = ""
            elif mut == "double": t2 = tok + tok
            else: t2 = tok.swapcase()
            if t2 == tok: continue
            c = TestClient(app); c.cookies.set("opai_session", t2)
            r = c.get("/api/me"); res[f"session_{mut}_{r.status_code}"] += 1
            if r.status_code >= 500 or (r.status_code == 200 and _signed_in(r)): F("session_tamper", mut=mut, code=r.status_code, text=r.text[:200])
        elif v == "reset" and accounts:
            a = R.choice([x for x in accounts if x.get("rc")] or accounts)
            if not a.get("rc"): continue
            c = TestClient(app); good = R.random() < 0.5
            r = c.post("/api/auth/reset", json={"username": a["u"], "code": a["rc"] if good else R.choice(["", "x", a["rc"][:-1], a["rc"].lower(), "a" * 80]), "password": "t972u-newpass-456"})
            res[f"reset_{'good' if good else 'bad'}_{r.status_code}"] += 1
            if r.status_code >= 500: F("reset_5xx", text=r.text[:200])
            elif good and r.status_code == 200:
                old = a["rc"]; a["rc"] = r.json().get("recovery_code"); a["pw"] = "t972u-newpass-456"
                r2 = TestClient(app).post("/api/auth/reset", json={"username": a["u"], "code": old, "password": "t972u-other-789"})
                if r2.status_code == 200: F("old_recovery_code_still_works", u=a["u"])
                _me = a["c"].get("/api/me")
                if _me.status_code == 200 and _signed_in(_me): F("old_session_survived_reset", u=a["u"], text=_me.text[:200])
                a["c"] = c
            elif not good and r.status_code == 200: F("reset_bad_code_accepted", u=a["u"])
            elif good and r.status_code not in (200, 429): F("reset_good_refused", code=r.status_code, text=r.text[:200])
        res["cases"] += 1
    except Exception as e:
        F("exception", v=v, err=f"{type(e).__name__}: {e}"[:300], tb=traceback.format_exc()[-600:])
    if i % 500 == 0: print(i, dict(res), len(fails), flush=True)
out = {"seed": SEED, "cases": res["cases"], "counts": dict(res), "accounts": len(accounts), "fails": fails, "n_fails": len(fails)}
json.dump(out, open(os.path.join(_env.OUT, f"auth_{SEED}.json"), "w"), indent=1, default=str)
print(json.dumps({k: v for k, v in out.items() if k != "fails"}), flush=True); os._exit(0)
