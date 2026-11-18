#!/usr/bin/env python3
"""FINAL B7: a short, READ-ONLY production load test for an off-peak window, for Junior to approve and run. Never run by Claude.
N virtual members (default 50) share ONE signed-in session of the TEST workspace and hit a fixed list of GET pages for S seconds
(default 300) with think time. No sign-ups, no accounts, no POST except the single sign-in, no AI call (no coach/chat route), no send.
Stops early when 5xx > 2 % or p95 > 10 s. Prints one JSON summary.

  OPERATOR_LOAD_OK=junior-approved OPERATOR_E2E_USER=<test login> OPERATOR_E2E_PASSWORD=<pw> \\
    python scripts/load_prod_readonly.py --base https://mbangai.com --users 50 --seconds 300

The login is read from env and never printed. Run it from your own machine (not the Render shell: the edge rate limit treats one IP as
one visitor, so expect some 429s; those are counted separately and are not failures)."""
import argparse, asyncio, json, os, random, sys, time

PAGES = ["/api/me", "/api/coach/status", "/api/usage", "/api/credits", "/api/queue", "/api/mbang/agent/threads", "/api/mbang/goals",
         "/api/mbang/agent/notifications", "/health"]
FORBIDDEN = ("/api/coach", "/api/chat", "/api/mbang/agent/turn", "/api/review", "/api/webinar", "/api/signup")

def q(v, f): return round(sorted(v)[max(0, int(f * len(v)) - 1)]) if v else None

async def run(base, users, seconds, user, pw):
    import httpx
    async with httpx.AsyncClient(base_url=base, timeout=30) as c:
        r = await c.post("/api/auth/login", json={"username": user, "password": pw})
        if r.status_code != 200: return {"error": f"sign-in failed: HTTP {r.status_code}"}
        cookies = dict(c.cookies)
    lat, codes, stop = [], {}, {"why": None}
    t_end = time.time() + seconds
    async def vu(i):
        async with httpx.AsyncClient(base_url=base, timeout=30, cookies=cookies) as c:
            while time.time() < t_end and not stop["why"]:
                path = random.choice(PAGES)
                assert not any(path == f or path.startswith(f + "/") for f in FORBIDDEN)
                t = time.perf_counter()
                try: code = (await c.get(path)).status_code
                except Exception as e: code = type(e).__name__
                lat.append((time.perf_counter() - t) * 1000); codes[code] = codes.get(code, 0) + 1
                n = sum(codes.values()); bad = sum(v for k, v in codes.items() if not (isinstance(k, int) and k < 500))
                if n >= 100 and bad / n > 0.02: stop["why"] = f"stopped: {bad}/{n} server errors (>2%)"
                if n >= 100 and (q(lat, .95) or 0) > 10000: stop["why"] = "stopped: p95 over 10 s"
                await asyncio.sleep(random.uniform(1.0, 4.0))
    await asyncio.gather(*(vu(i) for i in range(users)))
    n = sum(codes.values()); bad = sum(v for k, v in codes.items() if not (isinstance(k, int) and k < 500))
    return {"base": base, "users": users, "seconds": seconds, "requests": n, "p50_ms": q(lat, .5), "p95_ms": q(lat, .95),
            "max_ms": round(max(lat)) if lat else None, "codes": {str(k): v for k, v in codes.items()}, "server_errors": bad,
            "rate_limited_429": codes.get(429, 0), "ai_spend_usd": 0, "verdict": "PASS" if n and not stop["why"] and bad == 0 else "FAIL",
            **({"stopped": stop["why"]} if stop["why"] else {})}

def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--base", default="https://mbangai.com")
    ap.add_argument("--users", type=int, default=50); ap.add_argument("--seconds", type=int, default=300)
    a = ap.parse_args(argv)
    if os.environ.get("OPERATOR_LOAD_OK") != "junior-approved": sys.exit("refusing: set OPERATOR_LOAD_OK=junior-approved (Junior's go-ahead, off-peak)")
    if not (1 <= a.users <= 100 and 10 <= a.seconds <= 600): sys.exit("refusing: users 1-100, seconds 10-600")
    user, pw = os.environ.get("OPERATOR_E2E_USER", ""), os.environ.get("OPERATOR_E2E_PASSWORD", "")
    if not (user and pw): sys.exit("refusing: set OPERATOR_E2E_USER and OPERATOR_E2E_PASSWORD (the TEST workspace login)")
    out = asyncio.run(run(a.base.rstrip("/"), a.users, a.seconds, user, pw))
    print(json.dumps(out, indent=1))
    return 0 if out.get("verdict") == "PASS" else 1

if __name__ == "__main__":
    sys.exit(main())
