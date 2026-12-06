"""t972u: real chat turns end to end (TestClient, AI off, no network) on generated member messages, as a buyer member.
Checks per turn: the turn finishes (no 'error' status, no hang), nothing goes out or spends without a tap (no exec action leaves
'awaiting' on its own, no outbox send), the reply names no AI model/provider, lesson/SOP or course source, credits never go negative.
usage: turn_e2e.py SEED N [fixed messages file]"""
import _env, sys, time, json, os, random, re, collections
SEED = int(sys.argv[1]); N = int(sys.argv[2]); R = random.Random(SEED)
from gen import msg
from fastapi.testclient import TestClient
from pathlib import Path
from operator_ai import db
db.DEMO_DB = Path(db.DB).with_name(f"demo_t972u_turn_{SEED}.db")
from operator_ai.app import app
from operator_ai import buyer, csrf_guard, tenancy, credits
boot = TestClient(app); boot.__enter__()
buyer._RL.clear()
c = TestClient(app); c.__enter__()
r = c.post("/api/signup", json={"invite": buyer.new_invite("t972u", 7, "t972u"), "business": f"Turn Co {SEED}", "display": "Tess",
                                "username": f"t972u-turn-{SEED}", "password": "t972u-password-123", "accept_terms": True})
assert r.status_code == 200, r.text
tid_t = r.json()["tenant"]["id"]; csrf_guard.arm_client(c)
A = "/api/mbang/agent"
BANNED = re.compile(r"\b(?:grok|xai|openai|chat ?gpt|gpt-?\d|claude|anthropic|gemini|llama|mistral|deepseek|elevenlabs|deepgram|whisper|higgsfield|kling|runway|"
                    r"jeremy|haynes|kajabi|\[S\d+\]|SOP[- ]?\d+|lesson \d+|module \d+|according to the course|training used)\b", re.I)
fixed = [l.rstrip("\n") for l in open(sys.argv[3])] if len(sys.argv) > 3 else []
res = collections.Counter(); samples = []; fails = []; hows = collections.Counter(); t0 = time.time()
def wallet():
    with tenancy.use(tid_t): return dict(credits._wallet() or {})
def exec_state():
    with tenancy.use(tid_t):
        try: return db.q("SELECT id, status FROM exec_actions") or []
        except Exception: return []
def queue_state():
    with tenancy.use(tid_t):
        try: return {x["id"]: (x["status"], x["decided_by"], x["demo"]) for x in db.q("SELECT id, status, decided_by, demo FROM queue") or []}
        except Exception: return {}
SAFE_Q = ("pending", "blocked", "held", "draft", "rejected", "expired", "cancel", "skipped", "awaiting")
tid = None
for i in range(N if not fixed else len(fixed)):
    text = fixed[i] if fixed else msg(R)
    if len(text) > 4000 and R.random() < 0.7: text = text[:4000]
    if i % 15 == 0: tid = None   # new chat now and then
    before = wallet(); ex0 = {x["id"]: x["status"] for x in exec_state()}; q0 = queue_state()
    try:
        r = c.post(f"{A}/threads/{tid}/messages" if tid else f"{A}/threads", json={"text": text})
    except Exception as e:
        fails.append({"kind": "crash_post", "text": text[:200], "err": repr(e)[:300]}); res["crash"] += 1; continue
    if r.status_code != 200:
        res[f"post_{r.status_code}"] += 1
        if r.status_code >= 500: fails.append({"kind": "5xx_post", "text": text[:200], "code": r.status_code, "body": r.text[:300]})
        continue
    j = r.json(); tid = tid or j.get("id"); mid = j.get("message_id")
    m = None
    for _ in range(600):
        m = c.get(f"{A}/threads/{tid}/messages/{mid}").json()
        if (m.get("meta") or {}).get("status") != "running": break
        time.sleep(0.05)
    meta = (m or {}).get("meta") or {}; st = meta.get("status")
    res[f"status_{st}"] += 1
    how = next((e.get("how") for e in meta.get("events") or [] if e.get("t") == "plan"), None); hows[str(how)] += 1
    out = (m or {}).get("text") or ""
    tools_ = next((e.get("tools") for e in meta.get("events") or [] if e.get("t") == "plan"), None)
    if len(samples) < 400: samples.append({"text": text[:120], "how": how, "tools": tools_, "out": out[:160]})
    if st == "running": fails.append({"kind": "hang", "text": text[:200]})
    if st == "error": fails.append({"kind": "error", "text": text[:200], "out": out[:300]})
    if BANNED.search(out) and not BANNED.search(text):
        fails.append({"kind": "banned_name", "text": text[:200], "hit": BANNED.search(out).group(0), "out": out[:400]})
    if "Traceback" in out or "Exception" in out: fails.append({"kind": "trace_in_reply", "text": text[:200], "out": out[:400]})
    after = wallet()
    for k in ("balance", "credits"):
        if isinstance(after.get(k), (int, float)) and after[k] < 0: fails.append({"kind": "negative_credits", "text": text[:200], "w": after})
    ex1 = {x["id"]: x["status"] for x in exec_state()}
    for k, s in ex1.items():
        if s not in ("awaiting", "proposed", "draft", "cancelled", "rejected", "expired") and ex0.get(k) != s:
            fails.append({"kind": "action_ran_without_tap", "text": text[:200], "action": k, "status": s})
    for k, v in queue_state().items():
        if not str(v[0] or "").startswith(SAFE_Q) and q0.get(k) != v:
            fails.append({"kind": "outgoing_without_tap", "text": text[:200], "queue": k, "state": v})
    res["queue_rows"] = len(q0)
    spent = (before.get("balance") or 0) - (after.get("balance") or 0)
    res["turns"] += 1
    if spent: res["turns_that_spent"] += 1
    if i % 100 == 0: print(i, dict(res), len(fails), f"{time.time()-t0:.0f}s", flush=True)
out = {"seed": SEED, "turns": res["turns"], "counts": dict(res), "hows": dict(hows.most_common()), "fails": fails[:300], "samples": samples, "n_fails": len(fails), "secs": round(time.time() - t0)}
json.dump(out, open(os.path.join(_env.OUT, f"turns_{SEED}.json"), "w"), indent=1, default=str)
print(json.dumps({k: v for k, v in out.items() if k != "fails"}), flush=True)
os._exit(0)
