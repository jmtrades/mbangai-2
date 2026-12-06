"""t972u: every module-level regex in operator_ai against adversarial member text up to the 20,000-char message cap.
A pattern that takes > BUDGET seconds on one 20k input (or hangs) is a worker-freezing bug: one chat message blocks a thread."""
import _env, importlib, pkgutil, re, time, json, os, multiprocessing as mp
import operator_ai
BUDGET = float(os.environ.get("REDOS_BUDGET", "0.25"))
NMAX = int(os.environ.get("REDOS_N", "20000"))

def collect():
    pats, mods_ok, mods_bad = {}, 0, []
    for m in pkgutil.walk_packages(operator_ai.__path__, "operator_ai."):
        if any(s in m.name for s in (".tests", "mcp_server", "__main__")): continue
        try: mod = importlib.import_module(m.name); mods_ok += 1
        except BaseException as e: mods_bad.append((m.name, repr(e)[:120])); continue
        def add(v, where):
            if isinstance(v, re.Pattern) and isinstance(v.pattern, str): pats.setdefault((v.pattern, v.flags), where)
        for k, v in list(vars(mod).items()):
            add(v, f"{m.name}.{k}")
            if isinstance(v, (list, tuple, set, frozenset)):
                for i, x in enumerate(list(v)[:500]): add(x, f"{m.name}.{k}[{i}]")
            elif isinstance(v, dict):
                for kk, x in list(v.items())[:500]:
                    add(x, f"{m.name}.{k}[{kk!r}]")
                    if isinstance(x, (list, tuple)):
                        for i, y in enumerate(x[:50]): add(y, f"{m.name}.{k}[{kk!r}][{i}]")
            elif isinstance(v, type) and v.__module__ == m.name:
                for kk, x in list(vars(v).items()): add(x, f"{m.name}.{k}.{kk}")
    return pats, mods_ok, mods_bad

UNITS = ["a", "A", " ", "\t", "\n", "1", ".", "a ", "a.", "-", "/", "ab", "x@", "é", "🙂", "'", '"', "<a>", "http://a", "www.", "[S1]",
         "**", "#", "  a", "a\n", "a,", "1 ", "$1", "a1", "?", "a-", "Hi ", "I ", "my ", "the ", "to ", "and ", "\\", "%", ":", "_", "a b ", "1.", "1,0", "@a."]
def inputs(pat, n):
    words = list(dict.fromkeys(w.lower() for w in re.findall(r"[A-Za-z]{3,}", pat)))[:12]
    units = UNITS + [w + " " for w in words] + [w for w in words[:4]] + ["".join(words[:3]) + " "]
    for u in units:
        s = (u * (n // max(1, len(u)) + 1))[:n]
        yield s; yield s + "!\x00"

class _Q:   # synchronous pipe: a regex holding the GIL can't starve a feeder thread (mp.Queue lost the 'start' message)
    def __init__(self, conn): self.c = conn
    def put(self, x): self.c.send(x)
def child(items, n, conn):
    q = _Q(conn)
    for idx, (pat, flags) in items:
        q.put(("start", idx, None)); worst = (0.0, "")
        try: rx = re.compile(pat, flags)
        except Exception: q.put(("done", idx, (0.0, "compile-fail", 0))); continue
        k = 0
        for s in inputs(pat, n):
            t = time.perf_counter(); rx.search(s); d = time.perf_counter() - t; k += 1
            if d > worst[0]: worst = (d, repr(s[:12]))
        q.put(("done", idx, (worst[0], worst[1], k)))
    q.put(("end", None, None))

def run_stage(items, n, hang_s):
    """items: list of (idx, key). Returns {idx: (secs, sample, ncases)}, hung idx list."""
    res, hung = {}, []
    todo = list(items)
    while todo:
        rd, wr = mp.Pipe(duplex=False); p = mp.Process(target=child, args=(todo, n, wr), daemon=True); p.start()
        cur, last = None, time.time()
        while True:
            if not rd.poll(1):
                if time.time() - last > hang_s or not p.is_alive():
                    p.kill(); hung.append(cur if cur is not None else todo[0][0]); break
                continue
            kind, idx, val = rd.recv()
            last = time.time()
            if kind == "start": cur = idx
            elif kind == "done": res[idx] = val
            else: break
        p.join(1)
        todo = [it for it in todo if it[0] not in res and it[0] not in hung]
    return res, hung

if __name__ == "__main__":
    mp.set_start_method("fork")
    pats, ok, bad = collect()
    keys = list(pats); items = list(enumerate(keys))
    print(f"modules imported {ok}, failed {len(bad)}; distinct patterns {len(keys)}", flush=True)
    total = 0; report = {"modules_ok": ok, "modules_bad": bad, "patterns": len(keys), "stages": {}, "slow": [], "hung": []}
    flagged = {}
    # stage 1: short inputs catch exponential patterns (they hang at ~30 chars); stage 2: 2,000; stage 3: full cap for anything that was not instant
    cand = items
    for n, hang in ((40, 10), (2000, 20), (NMAX, 30)):
        res, hung = run_stage(cand, n, hang)
        cases = sum(v[2] for v in res.values()); total += cases
        report["stages"][n] = {"patterns": len(cand), "cases": cases, "hung": len(hung)}
        for h in hung: flagged[h] = {"n": n, "secs": f">{hang}", "where": pats[keys[h]], "pattern": keys[h][0][:300]}
        if n == NMAX:
            for i, v in res.items():
                if v[0] > BUDGET: flagged[i] = {"n": n, "secs": round(v[0], 3), "sample": v[1], "where": pats[keys[i]], "pattern": keys[i][0][:300]}
            break
        thr = 0.0005 if n == 40 else 0.002
        cand = [(i, keys[i]) for i, v in res.items() if v[0] > thr] if n == 2000 else [(i, keys[i]) for i, v in res.items()]
        print(f"stage n={n}: {cases} cases, {len(hung)} hung, next stage {len(cand)} patterns", flush=True)
    report["flagged"] = sorted(flagged.values(), key=lambda r: str(r["secs"]), reverse=True)
    report["total_cases"] = total
    os.makedirs(_env.OUT, exist_ok=True)
    json.dump(report, open(os.path.join(_env.OUT, "redos.json"), "w"), indent=1, default=str)
    print(f"total cases {total}; flagged {len(flagged)}")
    for r in report["flagged"][:60]: print(r["secs"], r["n"], r["where"], r["pattern"][:160])
