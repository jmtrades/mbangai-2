# ruff: noqa: B023, F401  -- harness: closures run inside the loop iteration that defines them; imports register modules
"""t972u: credits ledger under random concurrent operations (8 threads per workspace): reserve / commit / release (twice, crossed),
debit (tiny to huge), top-up grants, expiry and cycle rolls. Invariants after every round: verify_ledger ok (wallet == lots == ledger),
no negative lot except overdraft, balance never below zero, a hold pays out once, a committed hold never comes back.
usage: ledger_fuzz.py SEED WORKSPACES ROUNDS"""
import _env, sys, time, json, os, random, threading, uuid, collections, traceback
SEED, NWS, ROUNDS = int(sys.argv[1]), int(sys.argv[2]), int(sys.argv[3]); R = random.Random(SEED)
from operator_ai import tenancy, db, credits, credit_lots as L, price_book, usage
with db.use(db.DB): db.init()
KINDS = [k for k in (credits.config().get("rates") or {}).keys()][:30] or ["media_render", "answer", "send"]
PLANS = sorted((credits.config().get("plans") or {}).keys()) or ["free"]
ops = collections.Counter(); fails = []; checks = [0]
def rec_fail(kind, d):
    if len(fails) < 200: fails.append({"kind": kind, **d})
for w in range(NWS):
    t = f"lf{SEED}x{w}{uuid.uuid4().hex[:6]}"
    tenancy.provision(t, f"Ledger Fuzz {w} (TEST)", "client", owner_username=f"lf{w}", owner_password="correct-horse-battery-1")
    with tenancy.use(t):
        credits._wallet()
        if R.random() < 0.5: credits.set_plan(R.choice(PLANS))
    holds = []; paid = {}; hl = threading.Lock()
    def worker(seed):
        r = random.Random(seed)
        with tenancy.use(t):
            for _ in range(ROUNDS):
                op = r.choice(["reserve", "reserve", "commit", "release", "debit", "grant", "double", "wallet"])
                try:
                    if op == "reserve":
                        try: h = credits.reserve(r.choice(KINDS), r.choice([1, 1, 2, 5, 0.5, 1000]))
                        except usage.OutOfCredits: ops["reserve_refused"] += 1; continue
                        if h:
                            with hl: holds.append(h)
                    elif op in ("commit", "release", "double"):
                        with hl: h = r.choice(holds) if holds else None
                        if not h: continue
                        a = credits.commit(h) if op == "commit" else credits.release(h) if op == "release" else (credits.commit(h) or 0) + (credits.release(h) or 0)
                        if op == "release" and a:
                            with hl:
                                if paid.get(h) == "committed": rec_fail("released_after_commit", {"hold": h, "back": a})
                                if paid.get(h) == "released": rec_fail("released_twice", {"hold": h, "back": a})
                                paid[h] = "released"
                        if op == "commit" and a:
                            with hl:
                                if paid.get(h): rec_fail("commit_after_" + paid[h], {"hold": h})
                                paid[h] = "committed"
                    elif op == "debit": credits.debit(r.choice(KINDS), r.choice([1, 3, 0.01, 10 ** 6, 0]))
                    elif op == "grant":
                        if not credits._v2(): credits.grant(r.choice([1, 50, 1000, 0.5]), by="t972u")   # v1: no lots
                        else:
                            with L.txn() as c: L.grant(c, "topup", r.choice([1, 50, 1000, 0.5]), time.time() + r.choice([60, 86400 * 30, -1]), L.entry_id(t, "g", uuid.uuid4().hex))
                    else: credits._wallet(time.time() + r.choice([0, 0, 86400 * 31, 86400 * 400]))
                    ops[op] += 1
                except Exception as e:
                    rec_fail("exception", {"op": op, "err": f"{type(e).__name__}: {e}"[:300], "tb": traceback.format_exc()[-700:]})
    th = [threading.Thread(target=worker, args=(R.random(),)) for _ in range(8)]
    for x in th: x.start()
    for x in th: x.join()
    with tenancy.use(t):
        if credits._v2():   # v1 has no lots: verify_ledger is a v2 invariant
            v = L.verify_ledger(); checks[0] += 1
            if not v["ok"]: rec_fail("verify_ledger", {"ws": t, **v})
        w_ = db.q("SELECT allowance_left, topup_left FROM credit_wallet WHERE id=1", one=True)
        if (w_["allowance_left"] or 0) + (w_["topup_left"] or 0) < -0.001 and not db.q("SELECT 1 FROM credit_lots WHERE source='overdraft'", one=True):
            rec_fail("negative_balance", {"ws": t, **dict(w_)})
    if w % 10 == 0: print(w, dict(ops), len(fails), flush=True)
out = {"seed": SEED, "workspaces": NWS, "ops": dict(ops), "total_ops": sum(ops.values()), "verify_checks": checks[0], "fails": fails, "n_fails": len(fails)}
json.dump(out, open(os.path.join(_env.OUT, f"ledger_{SEED}.json"), "w"), indent=1, default=str)
print(json.dumps({k: v for k, v in out.items() if k != "fails"}), flush=True); os._exit(0)
