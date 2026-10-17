"""Async load test against the running app (default http://127.0.0.1:8850). Signs in as the DEMO owner, then hammers
/health, /api/dashboard (2,000-student risk scoring) and /api/search (hybrid retrieval, no LLM). Prints RPS + p50/p95 per endpoint."""
import asyncio, os, statistics, sys, time, json
import httpx
BASE = os.environ.get("OPERATOR_URL", "http://127.0.0.1:8850")
QS = ["thunder dome rules", "how to fix no-shows", "opt-in rate webinar", "speed to lead setter", "hammer them impressions per lead", "cold video pitch subject line"]
async def run(path_fn, n, conc, client):
    lat, errs = [], 0; sem = asyncio.Semaphore(conc)
    async def one(i):
        nonlocal errs
        async with sem:
            t = time.perf_counter()
            try:
                r = await client.get(path_fn(i)); ok = r.status_code == 200
            except Exception: ok = False
            lat.append((time.perf_counter() - t) * 1000); errs += (not ok)
    t0 = time.perf_counter(); await asyncio.gather(*(one(i) for i in range(n))); el = time.perf_counter() - t0
    lat.sort(); return {"n": n, "concurrency": conc, "rps": round(n / el, 1), "p50_ms": round(statistics.median(lat)), "p95_ms": round(lat[int(.95 * len(lat)) - 1]), "errors": errs}
async def main():
    async with httpx.AsyncClient(base_url=BASE, timeout=60) as c:
        await c.post("/api/auth/demo", json={"role": "owner"})
        out = {"health": await run(lambda i: "/health", 2000, 100, c),
               "dashboard": await run(lambda i: "/api/dashboard", 100, 10, c),
               "search": await run(lambda i: f"/api/search?q={QS[i % len(QS)]}", 300, 20, c)}
    print(json.dumps(out, indent=1))
    os.makedirs("docs", exist_ok=True); json.dump({"ts": time.time(), "base": BASE, **out}, open("docs/load_test_latest.json", "w"), indent=1)
asyncio.run(main())
