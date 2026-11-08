"""t223u method-fidelity eval: 40 member-style questions (tests/method_eval_questions.json) across niches.
  sim  : no AI. Scores the method guidance a member gets offline (the method card) plus what the model is steered with
         (persona method block) and the method cites. Run with PYTHONPATH at the live repo for the BASELINE (no method layer:
         old METHOD_CARDS only), at the worktree for AFTER.
  real : the real Student Coach (coach.run, real model, real retrieval) on --ids; needs OPERATOR_DATA_DIR at a STAGING copy.
Usage: PYTHONPATH=<repo> python scripts/method_eval.py sim|real [--ids 1,2] --out file.json
Scores per question: concepts (share of on-method points covered), order (decision-order cues 0-4), cite_valid (cites resolve to
real lessons/SOPs), cite_on_method (cites belong to the expected frameworks' lessons), violations (invented quotes, income claims, names for buyers)."""
import json, os, re, sys, time
from pathlib import Path
HERE = Path(__file__).resolve().parent.parent
QSET = "holdout" if "--holdout" in sys.argv else "questions"
Q = json.loads((HERE / f"tests/method_eval_{QSET}.json").read_text())["questions"]
METHOD = json.loads((HERE / "operator_ai/method_data/mbang_method.json").read_text())
FW = {f["id"]: f for f in METHOD["frameworks"]}
TITLES = {}
VIEW = os.environ.get("OPERATOR_KNOWLEDGE_STORE", "/workspace/operator-ai/data/knowledge_store") + "/views/current"   # datacenter-v1: knowledge store read view
try: TITLES = {m["wistia_id"]: m["title"] for m in json.load(open(VIEW + "/course/media_ids.json"))}
except Exception: pass
ORDER = [("numbers", r"\b(?:number|rate|%|per cent|metric|benchmark|cost per|ctr|how many)\b"),
         ("one_first", r"\b(?:first|one (?:thing|fix|stage|metric|lever)|single|bottleneck|before anything|start (?:with|by))\b"),
         ("sequence", r"(?m)^\s*(?:\d+[.)]|[-•*])\s+\S|\bthen\b|\bnext\b"),
         ("track", r"\b(?:track|measure|watch|kpi|review (?:it|them) (?:daily|weekly)|check (?:it|the number))\b")]
QUOTE = re.compile(r"(?:m\s?bang|he|they)\s+(?:says?|said|puts? it|told)\s*[:,]?\s*[\"“']", re.I)
INCOME = re.compile(r"\b(?:guarantee[ds]?|you(?:'ll| will) (?:make|earn)\s+[£$]|made\s+[£$]\d|\d+k (?:a|per) month (?:guaranteed|easily))\b", re.I)

def expected_lessons(q):
    ids = set()
    for f in q["expect"]:
        ids |= {c["file"] for c in FW[f]["cites"]} | {c["id"] for c in FW[f]["cites"] if c.get("id")}
    return ids

def _norm(c):
    """KB citation -> source path: kajabi:[bd-]<media> -> transcripts/<media>.txt, sop:<x> -> sops/<x>.txt."""
    d = str(c.get("doc_id") or "")
    m = re.match(r"kajabi:(?:bd-)?([a-z0-9]+)$", d)
    if m: return f"transcripts/{m.group(1)}.txt"
    if d.startswith("sop:"): return f"sops/{d[4:]}.txt"
    return d or str(c.get("file") or "")

def _exists(f):
    f = str(f)
    if f.startswith("sops/"): return os.path.exists(VIEW + "/" + f)              # store view, never the raw originals
    if f.startswith("transcripts/"): return os.path.exists(VIEW + "/course/" + f)
    if f.startswith("course/"): return os.path.exists(VIEW + "/" + f)
    return False

def score(q, text, cites):
    t = text or ""
    conc = sum(1 for c in q["concepts"] if re.search(c, t, re.I)) / len(q["concepts"])
    order = sum(1 for _, rx in ORDER if re.search(rx, t, re.I))
    exp = expected_lessons(q)
    valid = [c for c in cites if c in TITLES or _exists(c)]
    on = [c for c in cites if c in exp]
    return {"concepts": round(conc, 2), "order": order, "n_cites": len(cites),
            "cite_valid": round(len(valid) / len(cites), 2) if cites else None, "cite_on_method": round(len(on) / len(cites), 2) if cites else None,
            "violations": len(QUOTE.findall(t)) + len(INCOME.findall(t))}

def sim_one(q):
    from operator_ai.agents import coach
    card = coach._method_card(q["q"])
    text = (card[0] + "\n" + "\n".join(f"{i+1}. {s}" for i, s in enumerate(card[1]))) if card else ""
    cites, block, fw = [], "", None
    try:
        from operator_ai import mbang_method as mm
        block = mm.block(q["q"], None)
        cites = [c["file"] for c in mm.cites_for(q["q"])]
        m = mm.match(q["q"], None, 2); fw = [f["id"] for f in m]
    except ImportError:
        pass
    s = score(q, text + "\n" + block, cites)
    s["violations"] = score(q, text, [])["violations"]   # the steering block itself lists the never-list; count the member-facing card only
    s["fw_hit"] = bool(fw) and fw[0] in q["expect"]
    s["fw_top2_hit"] = bool(fw) and any(f in q["expect"] for f in fw)
    s["frameworks"] = fw; s["card"] = card[0] if card else None
    return s

def _cite_ids(out):
    ids = []
    for c in out.get("citations") or []:
        if isinstance(c, dict):
            ids.append(_norm(c))
    return ids

def real_one(q):
    from operator_ai.agents import coach
    t0 = time.time(); out = coach.run(q["q"], [], "method_eval_member")
    s = score(q, out.get("answer", ""), _cite_ids(out))
    s.update({"answer": out.get("answer", ""), "covered": out.get("covered"), "secs": round(time.time() - t0, 1), "raw_cites": [{k: c.get(k) for k in ("ref", "doc_id", "file", "title", "lines")} for c in (out.get("citations") or []) if isinstance(c, dict)]})
    return s

def agg(rows):
    n = len(rows); f = lambda k: [r[k] for r in rows if r.get(k) is not None]
    a = {"n": n, "concepts": round(sum(f("concepts")) / n, 3), "order": round(sum(f("order")) / n, 2),
         "violations": sum(f("violations")), "with_cites": sum(1 for r in rows if r["n_cites"])}
    for k in ("cite_valid", "cite_on_method"):
        v = f(k); a[k] = round(sum(v) / len(v), 3) if v else 0.0
    for k in ("fw_hit", "fw_top2_hit"):
        if any(k in r for r in rows): a[k] = round(sum(1 for r in rows if r.get(k)) / n, 3)
    return a

if __name__ == "__main__":
    mode = sys.argv[1]; args = sys.argv[2:]
    if mode == "rescore":   # re-score saved real answers (no AI calls)
        res = json.load(open(args[0])); qb = {q["id"]: q for q in Q}
        for r in res["rows"]:
            if "answer" in r: r.update(score(qb[r["id"]], r["answer"], _cite_ids({"citations": r.get("raw_cites") or []})))
        res["summary"] = agg(res["rows"]); json.dump(res, open(args[0], "w"), indent=1); print("SUMMARY", json.dumps(res["summary"])); sys.exit()
    ids = [int(x) for x in args[args.index("--ids") + 1].split(",")] if "--ids" in args else None
    out = args[args.index("--out") + 1] if "--out" in args else None
    qs = [q for q in Q if ids is None or q["id"] in ids]
    if mode == "real":
        from operator_ai import db, index
        assert "stage" in os.environ.get("OPERATOR_DATA_DIR", ""), "real eval only on a STAGING data dir"
        db.init(); index.get_index()
    rows = []
    for q in qs:
        try: r = sim_one(q) if mode == "sim" else real_one(q)
        except Exception as e: r = {"concepts": 0, "order": 0, "n_cites": 0, "cite_valid": None, "cite_on_method": None, "violations": 0, "error": repr(e)[:300]}
        r.update({"id": q["id"], "niche": q["niche"], "q": q["q"], "expect": q["expect"]}); rows.append(r)
        print(q["id"], {k: r.get(k) for k in ("concepts", "order", "n_cites", "cite_on_method", "fw_hit", "error") if k in r}, flush=True)
    res = {"set": QSET, "mode": mode, "code": os.environ.get("PYTHONPATH"), "at": time.strftime("%F %T %Z"), "summary": agg(rows), "rows": rows}
    print("SUMMARY", json.dumps(res["summary"]))
    if out: json.dump(res, open(out, "w"), indent=1)
