"""Run one batch of the question bank against the live site as the TEST member, spend-capped.

    python qa/bank/run_bank.py --session <session.json> --batch 1 --out <dir outside the repo>
    python qa/bank/run_bank.py --session <session.json> --ids ids.txt --out <dir>        # re-run chosen items

Safety rails (all enforced here, not left to the caller):
  - only the test member in the test workspace (ACCOUNT / WORKSPACE below); anything else aborts before the first message;
  - at most 5 requests in flight; chats are created with X-Operator-Test: 1 so they stay out of the member's numbers and library;
  - it only ever TYPES chat messages. It never approves a card, never confirms a cost prompt, never publishes, sends or connects;
  - it stops when credits used reach --max-credits, when 5xx responses pass 0.5% (after a 60 s pause and re-check), on HTTP 402,
    or when /health reports a different sha than at the start (a deploy landed mid-run);
  - results are appended one JSON line per item, so a stopped run resumes where it left off (same --out).
Output: <out>/results.jsonl, <out>/run.json (sha, balances before/after, credits used, counts, timings)."""
import argparse, json, os, sys, threading, time, urllib.error, urllib.request, uuid
from concurrent.futures import ThreadPoolExecutor

ACCOUNT, WORKSPACE = "recalltouchai@gmail.com", "test-s-business-e296"
HERE = os.path.dirname(os.path.abspath(__file__))
MAX_CONC = 5

import socket
_GAI, _DNS = socket.getaddrinfo, {}
def _cached_gai(host, port, *a, **kw):
    """Resolve each host once per run: a slow or flaky local resolver must not look like a slow or failing site."""
    k = (host, port, a, tuple(sorted(kw.items())))
    if k not in _DNS: _DNS[k] = _GAI(host, port, *a, **kw)
    return _DNS[k]
socket.getaddrinfo = _cached_gai

class Client:
    def __init__(self, session_path):
        s = json.load(open(session_path, encoding="utf-8")); self.base = s["base"].rstrip("/")
        self.cookie = "; ".join(f"{c['name']}={c['value']}" for c in s["cookies"])
        self.csrf = next((c["value"] for c in s["cookies"] if c["name"] == "opai_csrf"), "")
    def call(self, method, path, body=None, timeout=60, test=True):
        h = {"User-Agent": "Mozilla/5.0 (qa-bank-runner)", "Cookie": self.cookie, "Accept": "application/json"}
        data = None
        if method != "GET":
            h.update({"Content-Type": "application/json", "X-CSRF-Token": self.csrf, "Origin": self.base})
            if test: h["X-Operator-Test"] = "1"
            data = json.dumps(body if body is not None else {}).encode()
        t0 = time.monotonic()
        try:
            with urllib.request.urlopen(urllib.request.Request(self.base + path, data=data, headers=h, method=method), timeout=timeout) as r:
                code, raw, hdr = r.status, r.read(), dict(r.headers)
        except urllib.error.HTTPError as e: code, raw, hdr = e.code, e.read(), dict(e.headers)
        except Exception as e: return 0, {"_error": type(e).__name__ + ": " + str(e)[:200]}, {}, int((time.monotonic() - t0) * 1000)
        try: js = json.loads(raw.decode("utf-8", "replace"))
        except Exception: js = {"_raw": raw.decode("utf-8", "replace")[:600]}
        return code, js, hdr, int((time.monotonic() - t0) * 1000)

def slim_meta(meta):
    m = dict(meta or {}); ev = [e for e in (m.get("events") or []) if isinstance(e, dict) and e.get("t") != "delta"]
    m["events"] = ev[:60]
    return json.loads(json.dumps(m, default=str)[:60000]) if len(json.dumps(m, default=str)) <= 60000 else {"_truncated": True, "status": m.get("status"), "credits": m.get("credits"), "event_types": [e.get("t") for e in ev][:200]}

class Run:
    def __init__(self, cl, a):
        self.cl, self.a = cl, a; self.lock = threading.Lock(); self.stop = None
        self.n = self.n5xx = self.nreq = self.nnet = 0; self.out = open(os.path.join(a.out, "results.jsonl"), "a", encoding="utf-8")
    def req(self, *args, **kw):
        code, js, hdr, ms = self.cl.call(*args, **kw)
        if code == 0 and args[0] == "GET":   # a network error on our side of a read: one retry, and never counted as a server 5xx
            time.sleep(2); code, js, hdr, ms = self.cl.call(*args, **kw)
        with self.lock:
            self.nreq += 1
            if code >= 500: self.n5xx += 1
            if code == 0: self.nnet += 1
        return code, js, hdr, ms
    def turn(self, tid, text):
        """Post one member message and wait for the reply. Returns a dict; never approves or confirms anything."""
        cid = str(uuid.uuid4()); t0 = time.monotonic(); r = {"post": None}
        for attempt in range(4):
            if tid is None: code, js, hdr, ms = self.req("POST", "/api/mbang/agent/threads", {"text": text, "client_id": cid})
            else: code, js, hdr, ms = self.req("POST", f"/api/mbang/agent/threads/{tid}/messages", {"text": text, "client_id": cid})
            if code == 429 or (code == 409 and "Still" in json.dumps(js)): time.sleep(min(30, float(hdr.get("Retry-After") or 5) + attempt * 3)); continue
            break
        r.update({"post": code, "post_ms": ms})
        if code == 402: self.stop = "HTTP 402: the workspace is out of credits"
        if code != 200 or not js.get("message_id"):
            r.update({"status": "refused" if 400 <= code < 500 else "error", "body": js, "tid": tid}); return r
        tid = js.get("id") or tid; mid = js["message_id"]; r.update({"tid": tid, "mid": mid}); last = None; first_ms = None
        while time.monotonic() - t0 < self.a.turn_timeout:
            time.sleep(1.5)
            code, m, _, _ = self.req("GET", f"/api/mbang/agent/threads/{tid}/messages/{mid}")
            if code != 200: last = {"_poll": code, "body": m}; continue
            last = m
            if first_ms is None and (m.get("text") or "").strip(): first_ms = int((time.monotonic() - t0) * 1000)
            if (m.get("meta") or {}).get("status") != "running": break
        else:
            r.update({"status": "timeout", "ms": int((time.monotonic() - t0) * 1000), "text": (last or {}).get("text", ""), "meta": slim_meta((last or {}).get("meta"))}); return r
        meta = (last or {}).get("meta") or {}
        r.update({"status": meta.get("status") or "done", "ms": int((time.monotonic() - t0) * 1000), "first_ms": first_ms, "text": last.get("text") or "",
                  "role": last.get("role"), "credits": meta.get("credits"), "meta": slim_meta(meta)})
        return r
    def item(self, it):
        if self.stop: return
        tid, turns = None, []
        for text in it["turns"]:
            t = self.turn(tid, text); turns.append(t); tid = t.get("tid") or tid
            if t.get("status") in ("error", "timeout", "refused"): break
        row = {"id": it["id"], "category": it["category"], "sub": it["sub"], "tid": tid, "turns": turns, "at": time.strftime("%Y-%m-%dT%H:%M:%S")}
        with self.lock:
            self.out.write(json.dumps(row, ensure_ascii=False) + "\n"); self.out.flush(); self.n += 1; n = self.n
        if n % 10 == 0: self.guard()
    def guard(self):
        """Every 10 items: spend cap, 5xx rate, deploy check."""
        with self.lock:
            if self.stop: return
            rate = self.n5xx / max(1, self.nreq)
        if rate > 0.005 and self.nreq >= 200:
            time.sleep(60); code, _, _, _ = self.cl.call("GET", "/readyz")
            if code != 200 or self.n5xx / max(1, self.nreq) > 0.005: self.stop = f"5xx rate {rate:.2%} over 0.5%"; return
        code, h, _, _ = self.cl.call("GET", "/health")
        if code == 200 and h.get("sha") and h["sha"] != self.sha0: self.stop = f"live sha changed mid-run ({self.sha0[:8]} -> {h['sha'][:8]})"; return
        bal = balance(self.cl)
        if bal is not None and self.bal0 - bal >= self.a.max_credits: self.stop = f"credit cap reached ({self.bal0 - bal:.1f} >= {self.a.max_credits})"
        print(f"  {self.n} done | credits used {None if bal is None else round(self.bal0 - bal, 2)} | 5xx {self.n5xx}/{self.nreq} | net {self.nnet}", flush=True)

def balance(cl):
    code, c, _, _ = cl.call("GET", "/api/credits")
    return float(c.get("available", c.get("balance"))) if code == 200 and c.get("balance") is not None else None

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--session", required=True); ap.add_argument("--out", required=True)
    ap.add_argument("--bank", default=os.path.join(HERE, "bank_v1.jsonl"))
    ap.add_argument("--batch", type=int); ap.add_argument("--ids"); ap.add_argument("--limit", type=int, default=0)
    ap.add_argument("--conc", type=int, default=5); ap.add_argument("--max-credits", type=float, default=2500.0)
    ap.add_argument("--turn-timeout", type=float, default=300.0)
    a = ap.parse_args()
    if a.conc > MAX_CONC or a.conc < 1: sys.exit(f"--conc must be 1..{MAX_CONC}")
    if os.path.abspath(a.out).startswith(os.path.abspath(os.path.join(HERE, "..", ".."))): sys.exit("Choose an --out directory outside the repo (answers are member data).")
    os.makedirs(a.out, exist_ok=True)
    bank = [json.loads(l) for l in open(a.bank, encoding="utf-8")]
    if a.ids: want = {l.strip() for l in open(a.ids, encoding="utf-8") if l.strip()}; items = [i for i in bank if i["id"] in want]
    elif a.batch: items = [i for i in bank if i["batch"] == a.batch]
    else: sys.exit("Give --batch N or --ids FILE")
    done = set()
    rp = os.path.join(a.out, "results.jsonl")
    if os.path.exists(rp): done = {json.loads(l)["id"] for l in open(rp, encoding="utf-8") if l.strip()}
    items = [i for i in items if i["id"] not in done]
    if a.limit: items = items[:a.limit]
    cl = Client(a.session)
    code, me, _, _ = cl.call("GET", "/api/me"); u = (me.get("user") or {}) if code == 200 else {}
    if code != 200 or u.get("username") != ACCOUNT or (me.get("tenant") or {}).get("id") != WORKSPACE:
        sys.exit(f"Refusing to run: not signed in as the test member in the test workspace (HTTP {code}).")
    code, h, _, _ = cl.call("GET", "/health"); sha0 = h.get("sha", "?"); bal0 = balance(cl)
    if bal0 is None: sys.exit("Could not read the credit balance.")
    run = Run(cl, a); run.sha0, run.bal0 = sha0, bal0
    print(f"sha {sha0[:8]} | balance {bal0} | {len(items)} items to run ({len(done)} already done) | conc {a.conc} | credit cap {a.max_credits}", flush=True)
    t0 = time.time()
    with ThreadPoolExecutor(a.conc) as ex: list(ex.map(run.item, items))
    run.out.close(); time.sleep(5); bal1 = balance(cl); code, h, _, _ = cl.call("GET", "/health")
    info = {"sha_start": sha0, "sha_end": h.get("sha"), "balance_start": bal0, "balance_end": bal1, "credits_used": None if bal1 is None else round(bal0 - bal1, 4),
            "items_run": run.n, "requests": run.nreq, "http_5xx": run.n5xx, "network_errors_our_side": run.nnet, "stopped": run.stop, "seconds": int(time.time() - t0),
            "batch": a.batch, "conc": a.conc, "started": time.strftime("%Y-%m-%dT%H:%M:%S", time.localtime(t0))}
    runs = os.path.join(a.out, "run.json"); prev = json.load(open(runs, encoding="utf-8")) if os.path.exists(runs) else []
    json.dump(prev + [info], open(runs, "w", encoding="utf-8"), indent=1)
    print(json.dumps(info, indent=1))
    if run.stop: sys.exit(2)

if __name__ == "__main__":
    main()
