"""Launch-day load test: VUSERS (default 150) people sign up AT ONCE through the public proxy with one community code, browse the
app with think time, and LLM_USERS of them send a coach chat at the same moment and stream the answer (tests the LLM queue + busy
message). Every account is a DEMO workspace ("DEMO load ..."). Refuses live ports and ngrok. Run under nice against a staging copy:
  nice -n 10 env OPERATOR_URL=http://127.0.0.1:8882 OPERATOR_DATA_DIR=/workspace/launch-stage-data .venv/bin/python scripts/load_launch.py"""
import asyncio, json, os, random, re, sys, time
import httpx
BASE = os.environ.get("OPERATOR_URL", "http://127.0.0.1:8882")
if any(p in BASE for p in (":8850", ":8860")) or "ngrok" in BASE: sys.exit("refusing: never load-test live")
N = int(os.environ.get("VUSERS", "150")); LLM_USERS = int(os.environ.get("LLM_USERS", "0")); SECS = int(os.environ.get("BROWSE_SECS", "90"))
PAGES = ["/api/me", "/api/dashboard", "/api/queue", "/api/usage", "/api/mbang/agent/threads", "/api/credits", "/api/mbang/goals", "/api/mbang/agent/notifications"]
q = lambda v, f: round(sorted(v)[max(0, int(f * len(v)) - 1)]) if v else None

def stats(name, lat, codes):
    bad = {k: v for k, v in codes.items() if not (isinstance(k, int) and k < 500)}
    return {"phase": name, "n": len(lat), "p50_ms": q(lat, .5), "p95_ms": q(lat, .95), "max_ms": round(max(lat)) if lat else None, "codes": codes, "server_errors": sum(bad.values())}

async def main():
    from operator_ai import buyer
    code = buyer.new_community_code("DEMO load test", max_uses=N + 10, days=1, by="load-test")
    stamp = int(time.time()); users = []
    # phase 1: everyone signs up at once
    lat, codes = [], {}
    async def signup(i):
        c = httpx.AsyncClient(base_url=BASE, timeout=120, headers={"x-forwarded-for": f"10.77.{i // 250}.{i % 250 + 1}", "accept-encoding": "gzip"})
        t = time.perf_counter()
        try:
            r = await c.get("/"); m = re.search(r'src="(/[^"]+\.js)"', r.text)
            if m: await c.get(m.group(1))
            r = await c.post("/api/signup", json={"invite": code, "business": f"DEMO Load Co {i}", "display": f"DEMO user {i}",
                                                 "username": f"loadtest-{stamp}-{i}", "password": "demo-load-password-1", "accept_terms": True})
            codes[r.status_code] = codes.get(r.status_code, 0) + 1
            if r.status_code == 200:
                ck = re.search(r"opai_session=([^;]+)", r.headers.get("set-cookie", "")); c.headers["cookie"] = f"opai_session={ck.group(1)}" if ck else ""; users.append(c)   # cookie is Secure (https only); staging is http
            else: print("signup", r.status_code, r.text[:120]); await c.aclose()
        except Exception as e: codes[type(e).__name__] = codes.get(type(e).__name__, 0) + 1; await c.aclose()
        lat.append((time.perf_counter() - t) * 1000)
    t0 = time.perf_counter(); await asyncio.gather(*(signup(i) for i in range(N)))
    out = [stats("signup_all_at_once", lat, codes) | {"wall_s": round(time.perf_counter() - t0, 1), "load1": round(os.getloadavg()[0], 1)}]
    print(json.dumps(out[-1]), flush=True)
    # phase 2: browse with think time; phase 3 (overlapping): LLM wave
    lat, codes = [], {}
    async def browse(c):
        end = time.time() + SECS
        while time.time() < end:
            p = random.choice(PAGES); t = time.perf_counter()
            try: r = await c.get(p); codes[r.status_code] = codes.get(r.status_code, 0) + 1
            except Exception as e: codes[type(e).__name__] = codes.get(type(e).__name__, 0) + 1
            lat.append((time.perf_counter() - t) * 1000); await asyncio.sleep(random.uniform(1, 4))
    llm = {"n": 0, "ok": 0, "busy": 0, "err": [], "first_ms": [], "done_ms": []}
    async def chat(c, i):
        await asyncio.sleep(5); t = time.perf_counter(); llm["n"] += 1
        try:
            r = await c.post("/api/mbang/agent/threads", json={"text": "DEMO load test: give me one quick tip to get my first 3 coaching clients."})
            if r.status_code != 200: llm["err"].append(r.status_code); return
            tid, mid = r.json()["id"], r.json()["message_id"]; first = None; text = ""
            async with c.stream("GET", f"/api/mbang/agent/threads/{tid}/messages/{mid}/stream", timeout=300) as s:
                async for line in s.aiter_lines():
                    if not line.startswith("data:"): continue
                    if first is None: first = (time.perf_counter() - t) * 1000
                    e = json.loads(line[5:])
                    if e.get("t") == "final_text": text = e.get("text") or ""
                    if e.get("t") in ("done",): break
            if not text:
                m = (await c.get(f"/api/mbang/agent/threads/{tid}/messages/{mid}")).json(); text = m.get("text") or ""
            llm["first_ms"].append(first or 0); llm["done_ms"].append((time.perf_counter() - t) * 1000)
            if "busy" in text.lower(): llm["busy"] += 1
            elif len(text) > 40: llm["ok"] += 1
            else: llm["err"].append(text[:80])
        except Exception as e: llm["err"].append(type(e).__name__)
    t0 = time.perf_counter()
    await asyncio.gather(*(browse(c) for c in users), *(chat(c, i) for i, c in enumerate(users[:LLM_USERS])))
    out.append(stats("browse_with_think_time", lat, codes) | {"rps": round(len(lat) / (time.perf_counter() - t0), 1), "load1": round(os.getloadavg()[0], 1)})
    if LLM_USERS: out.append({"phase": "llm_wave", "n": llm["n"], "ok": llm["ok"], "busy_msg": llm["busy"], "errors": llm["err"][:10],
                              "first_event_p50_ms": q(llm["first_ms"], .5), "done_p50_ms": q(llm["done_ms"], .5), "done_p95_ms": q(llm["done_ms"], .95)})
    for c in users: await c.aclose()
    print(json.dumps(out, indent=1))
asyncio.run(main())
