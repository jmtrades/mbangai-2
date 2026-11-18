"""Eval suite: retrieval (doc hit@k + passage phrase hit), answer quality (citation accuracy, groundedness via LLM judge),
'not covered' honesty, and audit usefulness (planted flaws in assets). Results are stored per run in SQLite (eval_runs)."""
import json, re, time
from pathlib import Path
from concurrent.futures import ThreadPoolExecutor
from . import retrieval, db, llm, index

T = Path(__file__).resolve().parent.parent / "tests"
# P9 addendum O2: the image never carried tests/, so #/evals 500'd on Render (FileNotFoundError). The Dockerfile now copies these
# three sets; a missing set reads as empty instead of failing the whole screen.
def _load(name):
    p = T / name
    return json.loads(p.read_text()) if p.exists() else []
def load_gold(): return _load("gold_questions.json")
def load_nc(): return _load("not_covered_questions.json")
def load_audits(): return _load("audit_tasks.json")
def _expected(g): return {e for p in g["parts"] for e in p} if g.get("multi") else set(g["expect"])
def norm_doc(d):
    """Gold ids for course lessons are bare ('9omyh92uef'); the multi-source KB prefixes them ('kajabi:9omyh92uef'). Same lesson."""
    d = str(d or ""); return d.split(":", 1)[1] if d.startswith("kajabi:") else d
def lesson_of(d):
    """Looser: a lesson's breakdown doc ('kajabi:bd-<id>') counts as that lesson. Reported separately, never as the headline."""
    n = norm_doc(d); return n[3:] if n.startswith("bd-") else n
def _hit(docs, g):
    docs = [norm_doc(d) for d in docs]
    if g.get("multi"): return all(any(e in docs for e in part) for part in g["parts"])
    return any(e in docs for e in g["expect"])

def init():
    db.x("CREATE TABLE IF NOT EXISTS eval_runs(id INTEGER PRIMARY KEY, ts REAL, suite TEXT, mode TEXT, metrics TEXT, details TEXT)")

FALLBACK_MAX = 0.05   # an answer-eval run with more rules-only (AI outage) answers than this measures the outage, not the coach

def valid(metrics): return (metrics.get("ai_fallback_share") or 0) <= FALLBACK_MAX

def backfill_fallback_share():
    """Older answer runs: derive ai_fallback_share from stored answers where the answer text was recorded. Idempotent."""
    init()
    for r in db.q("SELECT id, metrics, details FROM eval_runs WHERE suite='answers'"):
        m = json.loads(r["metrics"])
        if "ai_fallback_share" in m: continue
        try: rows = json.loads(r["details"]).get("answers", [])
        except Exception: continue
        if not rows or not all("answer" in x for x in rows): continue
        m["ai_fallback_share"] = round(sum(x.get("mode") == "rules" or "Retrieval-only mode" in (x.get("answer") or "") for x in rows) / len(rows), 3)
        db.x("UPDATE eval_runs SET metrics=? WHERE id=?", (json.dumps(m), r["id"]))

def save(suite, mode, metrics, details):
    init(); return db.x("INSERT INTO eval_runs(ts,suite,mode,metrics,details) VALUES(?,?,?,?,?)", (time.time(), suite, mode, json.dumps(metrics), json.dumps(details)[:400000]))

def retrieval_eval(mode, ks=(3, 5, 10), workers=6):
    gold = load_gold()
    def one(g):
        if mode == "bm25": res = retrieval.bm25_only(g["q"], k=max(ks))
        elif mode == "dense":
            from . import embeddings; res = embeddings.search(g["q"], k=max(ks))
        elif mode == "hybrid_local": res, _ = retrieval.retrieve(g["q"], k=max(ks), use_llm=False)
        else: res, _ = retrieval.retrieve(g["q"], k=max(ks), use_llm=True)
        docs = [r["chunk"].doc_id for r in res]
        row = {"q": g["q"], **{f"hit@{k}": _hit(docs[:k], g) for k in ks}, "top": docs[:5]}
        if g.get("phrase"):
            row["phrase@5"] = any(re.search(g["phrase"], r["chunk"].text, re.I) and norm_doc(r["chunk"].doc_id) in _expected(g) for r in res[:5])
        return row
    t = time.time()
    with ThreadPoolExecutor(workers if mode == "hybrid_llm" else 1) as ex: rows = list(ex.map(one, gold))
    m = {f"hit@{k}": round(sum(r[f"hit@{k}"] for r in rows) / len(rows), 3) for k in ks}
    ph = [r["phrase@5"] for r in rows if "phrase@5" in r]
    m["passage@5"] = round(sum(ph) / len(ph), 3) if ph else None
    m["n"] = len(rows); m["seconds"] = round(time.time() - t, 1)
    return m, rows

JUDGE = ("You grade whether an answer is grounded in its cited sources. For each factual claim in the ANSWER, check the cited SOURCES. "
         "Return JSON {\"grounded\": 0.0-1.0 share of claims supported by the cited sources, \"unsupported\": [short list]}.")

def answer_eval(workers=5, limit=None, judge=True, only=None, nc_on=True):
    """Runs the full Student Coach on gold + not-covered questions. Needs the LLM (or a replay cache, see llm.py).
    only: optional list of gold indices (targeted subsets while iterating); judge=False skips the groundedness judge."""
    from .agents import coach
    gold = load_gold()
    if only is not None: gold = [gold[i] for i in only if i < len(gold)]
    elif limit: gold = gold[:limit]
    nc = load_nc() if nc_on else []
    def one(g):
        o = coach.run(g["q"]); cites = o.get("citations", [])
        exp = _expected(g)
        acc = (sum(norm_doc(c["doc_id"]) in exp for c in cites) / len(cites)) if cites else 0.0
        gr = None
        if judge and cites and o.get("covered") != "no":
            try:
                src = "\n\n".join(f"[{c['ref']}] {c['quote'][:900]}" for c in cites)
                j, _ = llm.chat(JUDGE, f"ANSWER:\n{o['answer']}\n\nSOURCES:\n{src}", json_mode=True, max_tokens=300, temperature=0)
                gr = float(j.get("grounded", 0))
            except Exception:
                gr = None
        return {"q": g["q"], "covered": o.get("covered"), "n_cites": len(cites), "cite_accuracy": round(acc, 3), "any_expected_cited": acc > 0, "grounded": gr,
                "cited": [c["doc_id"] for c in cites], "expected": sorted(exp), "answer": (o.get("answer") or "")[:1500], "replayed": bool(o.get("replayed")), "mode": o.get("mode")}
    def nc_one(q):
        o = coach.run(q); return {"q": q, "covered": o.get("covered"), "honest": o.get("covered") == "no" or "doesn't cover" in (o.get("answer") or "").lower()}
    t = time.time()
    with ThreadPoolExecutor(workers) as ex:
        rows = list(ex.map(one, gold)); ncr = list(ex.map(nc_one, nc))
    grs = [r["grounded"] for r in rows if r["grounded"] is not None]
    m = {"citation_accuracy": round(sum(r["cite_accuracy"] for r in rows) / len(rows), 3),
         "expected_source_cited": round(sum(r["any_expected_cited"] for r in rows) / len(rows), 3),
         "groundedness": round(sum(grs) / len(grs), 3) if grs else None,
         "false_not_covered": round(sum(r["covered"] == "no" for r in rows) / len(rows), 3),
         "ai_fallback_share": round(sum(r.get("mode") == "rules" or ("Retrieval-only mode" in (r.get("answer") or "")) or r.get("replayed", False) for r in rows) / len(rows), 3),
         "not_covered_honesty": round(sum(r["honest"] for r in ncr) / len(ncr), 3) if ncr else None, "n": len(rows) + len(ncr), "seconds": round(time.time() - t, 1)}
    return m, {"answers": rows, "not_covered": ncr}

def audit_eval(workers=3):
    from .agents import reviewer
    tasks = load_audits()
    def one(t):
        o = reviewer.run(t["text"], kind=t["kind"]); sc = {c["key"]: c["score"] for c in o["criteria"]}
        checks = [(k, sc.get(k, 10) <= 5) for k in t.get("low", [])] + [(k, sc.get(k, 0) >= 6) for k in t.get("high", [])]
        fixes_ok = all(c["fix"] and c["refs"] for c in o["criteria"] if c["score"] <= 5)
        return {"id": t["id"], "score": o["score"], "mode": o["mode"], "checks": checks, "flaws_caught": sum(x for _, x in checks) / len(checks), "fixes_with_citations": fixes_ok}
    with ThreadPoolExecutor(workers) as ex: rows = list(ex.map(one, tasks))
    m = {"ai_fallback_share": round(sum(r["mode"] != "ai" for r in rows) / len(rows), 3),
         "flaw_detection": round(sum(r["flaws_caught"] for r in rows) / len(rows), 3),
         "fixes_cited": round(sum(r["fixes_with_citations"] for r in rows) / len(rows), 3), "n": len(rows)}
    return m, rows
