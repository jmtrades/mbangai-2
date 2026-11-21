#!/usr/bin/env python3
"""G6: load test for a STAGING copy (same Render plan as production). Never point it at production: it refuses the public hosts.

What it does: M virtual members (default 50) sign in with test accounts on the staging service and, for S seconds (default 300), read
the member pages with think time. Optional heavy steps run alongside: chat turns (--chat N members) and any extra POST steps you list
in a mix file (e.g. 5 builds and 3 page captures; the request shapes change with the app, so they live in the file, not here).
While it runs it polls /readyz (signed-in owner, if given) for free memory and disk, so the report has the lowest free memory seen.

Report (stdout JSON, and --out file): per step n / p50 / p95 / max ms, status codes, 5xx count, the lowest memory available, and a
verdict: PASS when non-AI GET p95 < 3000 ms, 5xx < 1 % and memory never under 200 MB.

  OPERATOR_LOAD_TARGET=staging OPERATOR_STAGING_USERS=users.json python scripts/load_staging.py \\
      --base https://<staging-service>.onrender.com --members 50 --seconds 300 --chat 10 --mix mix.json --out load_report.json

  users.json : [{"username": "load1@example.invalid", "password": "..."}, ...]   (test accounts on STAGING only; reused round-robin)
  mix.json   : [{"name": "build", "method": "POST", "path": "/api/...", "json": {...}, "members": 5, "every_s": 60}, ...]
  OPERATOR_STAGING_OWNER / OPERATOR_STAGING_OWNER_PASSWORD (optional): owner login on staging, for the /readyz memory poll.

Chat turns and builds use AI on staging only if AI is switched on there; with AI off they measure the app path, not the model.
Credentials are read from env/files and never printed."""
import argparse, asyncio, json, os, random, sys, time
from urllib.parse import urlsplit

REFUSE = {"mbangai.com", "www.mbangai.com"}
PAGES = ["/api/me", "/api/usage", "/api/credits", "/api/queue", "/api/mbang/agent/threads", "/api/mbang/goals", "/api/mbang/agent/notifications", "/health"]


def q(v, f): return round(sorted(v)[max(0, int(f * len(v)) - 1)]) if v else None


def refuse_reason(base):
    host = (urlsplit(base).hostname or "").lower()
    extra = {h.strip().lower() for h in (os.environ.get("OPERATOR_LOAD_REFUSE_HOSTS") or "").split(",") if h.strip()}
    if not host: return "no host in --base"
    if host in REFUSE | extra: return f"{host} is production: this script never runs there"
    if os.environ.get("OPERATOR_LOAD_TARGET") != "staging": return "set OPERATOR_LOAD_TARGET=staging to confirm the target is a staging copy"
    return None


def _users():
    p = os.environ.get("OPERATOR_STAGING_USERS")
    if p:
        with open(p, encoding="utf-8") as f: us = json.load(f)
        return [u for u in us if u.get("username") and u.get("password")]
    u, pw = os.environ.get("OPERATOR_STAGING_USER"), os.environ.get("OPERATOR_STAGING_PASSWORD")
    return [{"username": u, "password": pw}] if u and pw else []


class Stats:
    def __init__(self): self.lat, self.codes = {}, {}
    def add(self, step, ms, code):
        self.lat.setdefault(step, []).append(ms); c = self.codes.setdefault(step, {}); c[code] = c.get(code, 0) + 1
    def report(self):
        out = {}
        for k, v in self.lat.items():
            codes = self.codes[k]
            out[k] = {"n": len(v), "p50_ms": q(v, .5), "p95_ms": q(v, .95), "max_ms": round(max(v)), "codes": {str(c): n for c, n in codes.items()},
                      "server_errors": sum(n for c, n in codes.items() if not isinstance(c, int) or c >= 500)}
        return out


async def run(a):
    import httpx
    st, users, mem, stop = Stats(), _users(), {"min_avail_mb": None, "samples": 0}, time.time() + a.seconds
    if not users: return {"error": "no staging test accounts: set OPERATOR_STAGING_USERS (file) or OPERATOR_STAGING_USER/_PASSWORD"}
    mix = json.load(open(a.mix, encoding="utf-8")) if a.mix else []

    async def call(c, step, method, path, **kw):
        t = time.perf_counter()
        try: r = await c.request(method, path, **kw); code = r.status_code
        except Exception as e: code = type(e).__name__
        st.add(step, (time.perf_counter() - t) * 1000, code)

    async def client(i):
        u = users[i % len(users)]
        c = httpx.AsyncClient(base_url=a.base, timeout=60)
        r = await c.post("/api/auth/login", json={"username": u["username"], "password": u["password"]})
        st.add("sign_in", r.elapsed.total_seconds() * 1000, r.status_code)
        return c if r.status_code == 200 else None

    async def member(i):
        c = await client(i)
        if not c: return
        heavy = [m for m in mix if i < int(m.get("members", 0))]
        nxt = {m["name"]: time.time() + random.uniform(0, 10) for m in heavy}
        chat = i < a.chat; nchat = time.time() + random.uniform(0, 20)
        async with c:
            while time.time() < stop:
                await call(c, "page_read", "GET", random.choice(PAGES))
                if chat and time.time() >= nchat:
                    await call(c, "chat_turn", "POST", "/api/mbang/agent/threads", json={"text": "Load test: give me one tip on follow-ups."}); nchat = time.time() + 60
                for m in heavy:
                    if time.time() >= nxt[m["name"]]:
                        await call(c, m["name"], m.get("method", "POST"), m["path"], json=m.get("json")); nxt[m["name"]] = time.time() + float(m.get("every_s", 60))
                await asyncio.sleep(random.uniform(1.0, 4.0))

    async def poll():
        ow, pw = os.environ.get("OPERATOR_STAGING_OWNER"), os.environ.get("OPERATOR_STAGING_OWNER_PASSWORD")
        async with httpx.AsyncClient(base_url=a.base, timeout=30) as c:
            if ow and pw: await c.post("/api/auth/login", json={"username": ow, "password": pw})
            while time.time() < stop:
                try:
                    j = (await c.get("/readyz")).json(); v = ((j.get("system") or j).get("mem_avail_mb") if isinstance(j, dict) else None)
                    if isinstance(v, (int, float)):
                        mem["samples"] += 1; mem["min_avail_mb"] = v if mem["min_avail_mb"] is None else min(mem["min_avail_mb"], v)
                except Exception: pass
                await asyncio.sleep(5)

    t0 = time.time()
    await asyncio.gather(poll(), *(member(i) for i in range(a.members)))
    rep = st.report(); reads = rep.get("page_read") or {}
    total = sum(s["n"] for s in rep.values()) or 1; errs = sum(s["server_errors"] for s in rep.values())
    reasons = []
    if not reads or (reads["p95_ms"] or 0) >= 3000: reasons.append(f"non-AI read p95 {reads.get('p95_ms')} ms (target < 3000)")
    if errs / total >= 0.01: reasons.append(f"5xx/errors {errs} of {total}")
    if mem["min_avail_mb"] is not None and mem["min_avail_mb"] < 200: reasons.append(f"memory fell to {mem['min_avail_mb']} MB available")
    return {"target": urlsplit(a.base).hostname, "members": a.members, "seconds": round(time.time() - t0), "steps": rep, "memory": mem,
            "verdict": "PASS" if not reasons else "FAIL", "reasons": reasons,
            "note": "memory is from /readyz (needs the owner login); Render's own Metrics tab shows peak RSS and any OOM restarts"}


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", required=True); ap.add_argument("--members", type=int, default=50); ap.add_argument("--seconds", type=int, default=300)
    ap.add_argument("--chat", type=int, default=0); ap.add_argument("--mix"); ap.add_argument("--out")
    a = ap.parse_args(argv)
    why = refuse_reason(a.base)
    if why: print(json.dumps({"refused": why})); return 2
    rep = asyncio.run(run(a))
    s = json.dumps(rep, indent=1); print(s)
    if a.out:
        with open(a.out, "w", encoding="utf-8") as f: f.write(s)
    return 0 if rep.get("verdict") == "PASS" else 1


if __name__ == "__main__":
    sys.exit(main())
