# ruff: noqa: B023
"""t972u: the Whop webhook through the real app (TestClient, offline, fake signing secret): random membership histories delivered shuffled
(out of order), duplicated (Whop retries), and mixed with forged deliveries (bad / missing signature, stale timestamp, body changed after
signing, another secret). Credit-pack purchases delivered 1-3 times, sometimes under a second message id, sometimes racing; refunds and
disputes replayed. Invariants: a forged delivery is a 400 and changes nothing; the workspace plan ends at the state of the NEWEST event;
a pack is credited exactly once; a refund is clawed back at most once; no 5xx.   usage: webhook_fuzz.py SEED N"""
import os
os.environ["WHOP_WEBHOOK_SECRET"] = "ws_t972u_fake_signing_secret"
os.environ["OPERATOR_BILLING_PROVIDER"] = "whop"
os.environ["WHOP_CREDIT_PACKS"] = '{"plan_t972uPackA": {"credits": 1000, "price": 50, "currency": "usd"}}'
import _env, sys, json, time, random, uuid, hmac, hashlib, base64, threading, collections, datetime
SEED, N = int(sys.argv[1]), int(sys.argv[2]); R = random.Random(SEED)
from fastapi.testclient import TestClient
from operator_ai.app import app
from operator_ai import tenancy, credits, whop_billing as W
boot = TestClient(app); boot.__enter__()
SEC = os.environ["WHOP_WEBHOOK_SECRET"]; POOL = 60
def sign(body, mid, ts, sec=SEC):
    return "v1," + base64.b64encode(hmac.new(sec.encode(), f"{mid}.{ts}.".encode() + body, hashlib.sha256).digest()).decode()
codes = collections.Counter(); fails = []; res = collections.Counter()
def F(kind, **d):
    if len(fails) < 200: fails.append({"kind": kind, **d})
def post(body, mid, forge=None, c=None):
    c = c or boot
    ts = str(int(time.time())); h = {"webhook-id": mid, "webhook-timestamp": ts, "webhook-signature": sign(body, mid, ts), "content-type": "application/json"}
    b = body
    if forge == "bad_sig": h["webhook-signature"] = "v1," + base64.b64encode(os.urandom(32)).decode()
    elif forge == "missing": h.pop(R.choice(["webhook-id", "webhook-timestamp", "webhook-signature"]))
    elif forge == "stale": ts = str(int(time.time()) - R.choice([400, 3600, 86400 * 30])); h["webhook-timestamp"] = ts; h["webhook-signature"] = sign(body, mid, ts)
    elif forge == "future": ts = str(int(time.time()) + R.choice([400, 3600])); h["webhook-timestamp"] = ts; h["webhook-signature"] = sign(body, mid, ts)
    elif forge == "tampered": b = body.replace(b"went_invalid", b"went_valid") if b"went_invalid" in body else body + b" "
    elif forge == "other_secret": h["webhook-signature"] = sign(body, mid, ts, "ws_some_other_secret")
    elif forge == "garbage_ts": h["webhook-timestamp"] = R.choice(["abc", "", "1e10", "-1", "9" * 30]); h["webhook-signature"] = sign(body, mid, h["webhook-timestamp"])
    try: r = c.post("/api/webhooks/whop", content=b, headers=h)
    except Exception as e:
        codes["crash"] += 1; F("crash", forge=forge, err=f"{type(e).__name__}: {e}"[:300]); return None
    codes[r.status_code] += 1
    if r.status_code >= 500: F("5xx", forge=forge, code=r.status_code, body=r.text[:300])
    if forge and r.status_code != 400: F("forged_accepted", forge=forge, code=r.status_code, body=r.text[:200])
    return r
def plan_of(t):
    with tenancy.use(t): return (credits._wallet() or {}).get("plan")
def topup_of(t):
    with tenancy.use(t):
        w = credits._wallet() or {}; return round(float(w.get("topup_left") or 0) + float(w.get("topup_reserved") or 0), 4)
def iso(ts): return datetime.datetime.fromtimestamp(ts, datetime.timezone.utc).isoformat().replace("+00:00", "Z")
MEM_TYPES = [("membership.went_valid", None, True), ("membership.activated", None, True), ("payment.succeeded", None, True),
             ("membership.went_invalid", None, False), ("membership.deactivated", None, False), ("membership.updated", "canceled", False),
             ("membership.updated", "expired", False), ("membership.updated", "active", True)]
FORGES = ["bad_sig", "missing", "stale", "future", "tampered", "other_secret", "garbage_ts"]
t0 = time.time()
for i in range(N):
    # a pool of POOL workspaces (each one is ~300 KB on disk); every scenario starts the workspace back on Free with a fresh membership id
    t = f"wh{SEED}x{i % POOL}"; email = f"{t}@example.com"
    if i < POOL:
        tenancy.provision(t, f"Webhook {t} (TEST)", "client", owner_username=email, owner_password="correct-horse-battery-1")
        tenancy.add_login(email, t)   # what the sign-up path does, so an email-only event can find the workspace
    with tenancy.use(t):
        credits._wallet()
        dp = credits.config().get("default_plan") or "free"
        if (credits._wallet() or {}).get("plan") != dp: credits.set_plan(dp, by="t972u-reset")
    scen = R.choice(["membership", "membership", "pack", "pack_refund", "pack_race"])
    res[scen] += 1
    if scen == "membership":
        mem = "mem_" + uuid.uuid4().hex[:12]; base = time.time() - 86400
        evs = []
        for k in range(R.randint(1, 6)):
            typ, st, active = R.choice(MEM_TYPES)
            d = {"id": mem if typ.startswith("membership.") else "pay_" + uuid.uuid4().hex[:10], "product_id": W.PRODUCT_ID, "plan_id": W.PLAN_MONTHLY}
            if typ == "payment.succeeded": d["membership_id"] = mem
            if st: d["status"] = st
            link = R.choice(["meta", "email", "both"])
            if link in ("meta", "both"): d["metadata"] = {"mbang_tenant": t, "app": "mbangai"}
            if link in ("email", "both"): d["customer_email"] = email
            ev = {"type": typ, "timestamp": iso(base + k * 60 + R.random()), "data": d}
            evs.append(("msg_" + uuid.uuid4().hex, json.dumps(ev).encode(), active, k))
        deliveries = [(m, b) for m, b, _, _ in evs]
        deliveries += [R.choice(deliveries) for _ in range(R.randint(0, 3))]   # Whop retries: same id, same body
        R.shuffle(deliveries)
        before = plan_of(t); resp = []
        for m, b in deliveries:
            if R.random() < 0.3:
                fz = R.choice(FORGES); p0 = plan_of(t); post(b, "msg_" + uuid.uuid4().hex, fz)
                if plan_of(t) != p0: F("forged_changed_state", forge=fz, ws=t)
                res["forged"] += 1
            r = post(b, m); res["deliveries"] += 1
            if r is not None: resp.append(r.text[:160])
        want = "membership" if max(evs, key=lambda e: e[3])[2] else before   # cancelled -> back to the default plan it started on
        got = plan_of(t)
        if got != want:
            F("wrong_final_plan", ws=t, want=want, got=got, before=before, events=[(json.loads(b)["type"], json.loads(b)["data"].get("status"), k) for m, b, a, k in evs],
              order=[json.loads(b)["timestamp"][-12:] for m, b in deliveries], links=[sorted(json.loads(b)["data"]) for m, b, a, k in evs], resp=resp)
    else:
        pay = "pay_" + uuid.uuid4().hex[:10]
        d = {"id": pay, "plan_id": "plan_t972uPackA", "product_id": W.PRODUCT_ID, "customer_email": email, "metadata": {"mbang_tenant": t, "mbang_pack": "plan_t972uPackA"}}
        body = json.dumps({"type": "payment.succeeded", "timestamp": iso(time.time() - 100), "data": d}).encode()
        mid = "msg_" + uuid.uuid4().hex
        t0b = topup_of(t)
        if scen == "pack_race":
            out = []
            th = [threading.Thread(target=lambda m=m: out.append(post(body, m, c=TestClient(app)))) for m in [mid, mid, "msg_" + uuid.uuid4().hex, "msg_" + uuid.uuid4().hex]]
            [x.start() for x in th]; [x.join() for x in th]
            for r in out:
                if r is not None and r.status_code >= 500: res["race_5xx_then_retry"] += 1
            post(body, mid)   # Whop's retry after any 5xx
        else:
            for _ in range(R.randint(1, 3)): post(body, mid)
            if R.random() < 0.5: post(body, "msg_" + uuid.uuid4().hex)   # the same payment under a second message id
        got = round(topup_of(t) - t0b, 4)
        if abs(got - 1000) > 0.01: F("pack_credit_count", scen=scen, ws=t, credited=got)
        if scen == "pack_refund":
            typ = R.choice(["refund.created", "payment.refunded", "dispute.created"])
            rd = ({"id": pay, "plan_id": "plan_t972uPackA", "status": "refunded"} if typ == "payment.refunded" else   # Whop: payment.* data IS the payment
                  {"id": "re_" + uuid.uuid4().hex[:8], "payment": {"id": pay, "plan_id": "plan_t972uPackA"}, "status": "succeeded", **({"amount": 50} if typ == "refund.created" else {})})
            rb = json.dumps({"type": typ, "timestamp": iso(time.time() - 50), "data": rd}).encode()
            rm = "msg_" + uuid.uuid4().hex
            for _ in range(R.randint(1, 3)): post(rb, rm)
            if R.random() < 0.5: post(rb, "msg_" + uuid.uuid4().hex)
            left = round(topup_of(t) - t0b, 4)
            if abs(left) > 0.01: F("refund_claw_count", ws=t, typ=typ, left=left)
    if i % 200 == 0: print(i, dict(res), dict(codes), len(fails), f"{time.time()-t0:.0f}s", flush=True)
out = {"seed": SEED, "workspaces": N, "scenarios": dict(res), "codes": {str(k): v for k, v in codes.items()}, "requests": sum(codes.values()),
       "fails": fails, "n_fails": len(fails), "secs": round(time.time() - t0)}
json.dump(out, open(os.path.join(_env.OUT, f"webhook_{SEED}.json"), "w"), indent=1, default=str)
print(json.dumps({k: v for k, v in out.items() if k != "fails"}), flush=True); os._exit(0)
