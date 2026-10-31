"""W6 load model for 1,000 daily users (GOAL F). Assumption, stated plainly: 1,000 DAU, about 10% active in the peak hour, and each
active user makes about 1 request every 5 s while active. That works out to roughly 20 req/s at peak, and the bursts below run at
2x and 5x that rate. Each virtual user signs up their own DEMO buyer workspace (invite codes are minted locally), then reads
/api/me, /api/dashboard, /api/queue, /api/usage, /api/mbang/exec/areas and /api/search.

Safety: refuses to run against the live ports (8850 and 8860) and refuses to start while the 1-minute load is above the number of
CPUs, unless FORCE=1 is set. Run it under nice:
    nice -n 15 env OPERATOR_URL=http://127.0.0.1:8881 OPERATOR_DATA_DIR=/workspace/w6-data .venv/bin/python scripts/load_1k.py
The data dir must be the one the target server uses (the script mints invite codes there). No LLM or provider calls are made."""
import asyncio, json, os, statistics, sys, time
import httpx
BASE = os.environ.get("OPERATOR_URL", "http://127.0.0.1:8881")
if any(p in BASE for p in (":8850", ":8860")) or "ngrok" in BASE: sys.exit("refusing: never load-test live")
if os.getloadavg()[0] > (os.cpu_count() or 4) and not os.environ.get("FORCE"): sys.exit(f"box load {os.getloadavg()[0]:.1f} > {os.cpu_count()} CPUs: try later")
USERS = int(os.environ.get("VUSERS", "40")); BURSTS = [(20, 30), (40, 30), (100, 20)]   # (req/s target, seconds)
PATHS = ["/api/me", "/api/dashboard", "/api/queue", "/api/usage", "/api/mbang/exec/areas", "/api/search?q=how%20to%20fix%20no-shows"]

async def mk_user(i):
    from operator_ai import buyer
    c = httpx.AsyncClient(base_url=BASE, timeout=30, headers={"x-forwarded-for": f"10.99.{i // 250}.{i % 250 + 1}"})   # loopback-only header: one signup bucket per virtual user
    r = await c.post("/api/signup", json={"invite": buyer.new_invite("load-test", 1, "DEMO load test"), "business": f"DEMO Load Co {i}",
                                          "display": f"DEMO user {i}", "username": f"demo-load-{int(time.time())}-{i}", "password": "demo-load-password-1", "accept_terms": True})
    return c if r.status_code == 200 else (await c.aclose()) or None

async def burst(users, rps, secs):
    lat, errs, codes = {p: [] for p in PATHS}, 0, {}
    async def one(k):
        nonlocal errs
        p = PATHS[k % len(PATHS)]; c = users[k % len(users)]; t = time.perf_counter()
        try: r = await c.get(p); codes[r.status_code] = codes.get(r.status_code, 0) + 1; ok = r.status_code == 200
        except Exception as e: codes[type(e).__name__] = codes.get(type(e).__name__, 0) + 1; ok = False
        lat[p].append((time.perf_counter() - t) * 1000); errs += (not ok)
    tasks, t0, k = [], time.perf_counter(), 0
    while time.perf_counter() - t0 < secs:
        tasks.append(asyncio.create_task(one(k))); k += 1; await asyncio.sleep(1 / rps)
    await asyncio.gather(*tasks); el = time.perf_counter() - t0
    allv = sorted(x for v in lat.values() for x in v)
    q = lambda v, f: round(sorted(v)[max(0, int(f * len(v)) - 1)]) if v else None
    return {"target_rps": rps, "achieved_rps": round(k / el, 1), "n": k, "p50_ms": q(allv, .5), "p95_ms": q(allv, .95), "errors": errs, "codes": codes,
            "per_path_p95_ms": {p: q(v, .95) for p, v in lat.items()}, "load1_after": round(os.getloadavg()[0], 1)}

async def main():
    sys.path.insert(0, os.getcwd())
    users = [u for u in await asyncio.gather(*(mk_user(i) for i in range(USERS))) if u]
    if not users: sys.exit("no virtual users could sign up")
    out = {"ts": time.time(), "base": BASE, "virtual_users": len(users), "cpus": os.cpu_count(), "load1_before": round(os.getloadavg()[0], 1), "bursts": []}
    for rps, secs in BURSTS:
        if os.getloadavg()[0] > 2 * (os.cpu_count() or 4) and not os.environ.get("FORCE"): out["stopped"] = "box load too high"; break
        out["bursts"].append(await burst(users, rps, secs)); await asyncio.sleep(10)
    for u in users: await u.aclose()
    print(json.dumps(out, indent=1)); json.dump(out, open("qa/load_1k_latest.json", "w"), indent=1)
asyncio.run(main())
