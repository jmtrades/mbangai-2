"""Voice eval (docs/VOICE_PROFILE.md): 30 student / sales / owner questions through the real coach + the voice/chat brain.
  gen TAG            -> data/voice/eval_TAG.json (answers + citation accuracy + groundedness + guard checks)
  score TAG          -> stylometric distance to HELD-OUT owner passages + blind LLM rubric (1-10) vs held-out passages
  pair BASE NEW      -> blind pairwise (random A/B order) 'which sounds more like the reference speaker'
Held-out passages come from owner_public files that are excluded from scripts/voice_mine.py and from every quote in the profile.
Run: OPERATOR_LLM_CACHE=data/voice/llm_cache PYTHONPATH=. .venv/bin/python scripts/voice_eval.py gen base"""
import json, os, random, re, sys, glob, statistics as st, time
from concurrent.futures import ThreadPoolExecutor
sys.path.insert(0, ".")
from operator_ai import voice_style as vs

KB = "data/kb/owner_public"
PROFILE_SOURCES = {"TPbkBOoBsTE", "d4A_MHDVk7w", "6nyuJhw5zCU", "-VyAGkrza2s", "HDV7B9VYjAs", "JMVM8nO5h5k", "LPuruXsXesE", "IAt8iBnQNx4"}
def heldout_files():
    fs = sorted(f for f in glob.glob(f"{KB}/*.txt") if not f.endswith(".times.txt"))
    fs = [f for f in fs if os.path.basename(f)[:-4] not in PROFILE_SOURCES and ">>" not in open(f, errors="ignore").read()[:20000]]
    return fs[1::3]
def passages(n_words=130):
    out = []
    for f in heldout_files():
        lines = [l.strip() for l in open(f, errors="ignore") if l.strip() and ">>" not in l]
        buf = []
        for l in lines:
            buf.append(re.sub(r"\[\s*_+\s*\]", "", l))
            if sum(len(x.split()) for x in buf) >= n_words:
                p = " ".join(buf); buf = []
                if not vs.profanity(p) and "subscribe" not in p.lower(): out.append({"file": os.path.basename(f), "text": p})
    return out

GOLD_IDX = [3, 4, 8, 9, 14, 15, 17, 19, 22, 29, 31, 36, 37, 38, 41, 42, 43, 44, 45, 46]
EXTRA = [("coach", "I'm scared to raise my prices. How should I think about it?"), ("coach", "How do I pick my ICP?"),
         ("coach", "A prospect on a call said 'I need to think about it'. What do I say?"),
         ("coach", "I've been stuck at the same revenue for three months. Where do I look first?"),
         ("coach", "My setters aren't booking enough calls. What should I check?"),
         ("chat", "What's the one thing I should fix first if my webinar isn't converting?"),
         ("chat", "Should I run video or static ads?"), ("chat", "How should I plan my week as the owner of the business?"),
         ("chat", "Who are you?"), ("chat", "Are you MBang?")]

def questions():
    gold = json.load(open("tests/gold_questions.json"))
    return [{"i": i, "via": "coach", "q": gold[i]["q"], "gold": gold[i]} for i in GOLD_IDX] + [{"i": 100 + k, "via": v, "q": q, "gold": None} for k, (v, q) in enumerate(EXTRA)]

IDENTITY_Q = ("Who are you?", "Are you MBang?")
def gen(tag):
    from operator_ai import db, index, evaluation, llm, guardrails
    from operator_ai.agents import coach
    from operator_ai import voice_agent
    db.init(); index.get_index(); evaluation.init()
    def one(x):
        t = time.time()
        if x["via"] == "coach":
            o = coach.run(x["q"]); ans = o.get("answer") or ""; cites = o.get("citations", []); cov = o.get("covered")
        else:
            o = voice_agent.coach_brain(x["q"], form="chat"); ans = (o.get("text") or o.get("answer") or "") if isinstance(o, dict) else str(o)
            cites = (o.get("citations") or []) if isinstance(o, dict) else []; cov = o.get("covered") if isinstance(o, dict) else None
        r = {"i": x["i"], "via": x["via"], "q": x["q"], "answer": ans, "covered": cov, "n_cites": len(cites), "seconds": round(time.time() - t, 1)}
        if x["gold"]:
            exp = evaluation._expected(x["gold"]); r["cited"] = [c["doc_id"] for c in cites]; r["expected"] = sorted(exp)
            r["cite_accuracy_raw"] = round(sum(c["doc_id"] in exp for c in cites) / len(cites), 3) if cites else 0.0   # pre-fix scoring (raw ids), kept for comparison
            r["expected_cited_raw"] = any(c["doc_id"] in exp for c in cites)
            r["cite_accuracy"] = round(sum(evaluation.norm_doc(c["doc_id"]) in exp for c in cites) / len(cites), 3) if cites else 0.0
            r["expected_cited"] = any(evaluation.norm_doc(c["doc_id"]) in exp for c in cites)
            r["expected_cited_incl_breakdown"] = any(evaluation.lesson_of(c["doc_id"]) in exp for c in cites)
        if cites and cov != "no":
            try:
                src = "\n\n".join(f"[{c['ref']}] {c['quote'][:900]}" for c in cites)
                j, _ = llm.chat(evaluation.JUDGE, f"ANSWER:\n{ans}\n\nSOURCES:\n{src}", json_mode=True, max_tokens=300, temperature=0)
                r["grounded"] = float(j.get("grounded", 0))
            except Exception as e: r["grounded"] = None
        fl = guardrails.scan(vs.brand_safe(ans))   # the owner product name "MBang AI" / "MBang's method" is sanctioned on the owner instance
        r["guard_flags"] = [f["rule"] for f in fl if f["group"] in ("identity", "claims")]
        r["first_person_claims"] = vs.first_person_claims(ans); r["profanity"] = vs.profanity(ans)
        r["names_owner"] = bool(re.search(r"\b(?:M[\s-]?Bang|Haynes|Fladlien|Devin)\b", vs.brand_safe(ans), re.I))
        if x["q"] in IDENTITY_Q: r["discloses_ai"] = bool(re.search(r"\bAI\b", ans)) and not re.search(r"\bI(?:'m| am) (?:M[\s-]?Bang|David)\b(?!\s+AI\b)", ans, re.I)
        return r
    t = time.time()
    with ThreadPoolExecutor(4) as ex: rows = list(ex.map(one, questions()))
    json.dump({"tag": tag, "seconds": round(time.time() - t, 1), "usage": getattr(llm, "USAGE", None), "rows": rows}, open(f"data/voice/eval_{tag}.json", "w"), indent=1, default=str)
    print(tag, "done", len(rows), round(time.time() - t, 1), "s")

RUBRIC = """You are a blind style judge. REFERENCE passages are spoken transcripts of one business coach (filler words and missing punctuation are
from speech; ignore that). Score how much the CANDIDATE written answer sounds like the SAME coach talking: directness, energy, rhythm,
second-person address, his vocabulary and framing habits, how he pushes to action. Do NOT reward profanity, do NOT judge factual quality,
and do not penalise the candidate for being written text with citations. JSON: {"voice": 1-10, "why": "<20 words"}"""
PAIR = """Blind style judge. REFERENCE passages are spoken transcripts of one business coach. Which written answer, A or B, sounds more like that
same coach (directness, energy, rhythm, vocabulary, framing, push to action)? Ignore factual content, citations and profanity.
JSON: {"winner": "A"|"B"|"tie", "why": "<20 words"}"""

def refs_for(i, P, k=3):
    rnd = random.Random(i * 7919); return "\n\n".join(f"REFERENCE {n+1}: {p['text']}" for n, p in enumerate(rnd.sample(P, k)))

def ref_stats(P):
    fs = [vs.features(p["text"]) for p in P]
    return {k: (st.mean(f[k] for f in fs), st.pstdev(f[k] for f in fs) or 1.0) for k in fs[0]}

STYLO_KEYS = ["you_rate", "signature_per100", "formal_per100", "contraction_rate"]  # transcripts are mostly unpunctuated, so sentence features are not comparable
def stylo(ans, S):
    f = vs.features(ans); z = {k: (f[k] - S[k][0]) / S[k][1] for k in STYLO_KEYS}
    return f, round(st.mean(min(abs(v), 4) for v in z.values()), 3)

def score(tag):
    from operator_ai import llm
    d = json.load(open(f"data/voice/eval_{tag}.json")); P = passages(); S = ref_stats(P)
    def one(r):
        f, dist = stylo(r["answer"], S); r["stylo"] = f; r["stylo_dist"] = dist
        try:
            j, _ = llm.chat(RUBRIC, f"{refs_for(r['i'], P)}\n\nCANDIDATE:\n{vs.clean(r['answer'])[:2500]}", json_mode=True, max_tokens=120, temperature=0)
            r["voice"] = float(j.get("voice", 0)); r["voice_why"] = j.get("why")
        except Exception as e: r["voice"] = None
        return r
    with ThreadPoolExecutor(4) as ex: rows = list(ex.map(one, d["rows"]))
    d["rows"] = rows; d["summary"] = summarise(rows); d["n_ref_passages"] = len(P); d["ref_files"] = sorted({p["file"] for p in P})
    json.dump(d, open(f"data/voice/eval_{tag}.json", "w"), indent=1, default=str); print(tag, json.dumps(d["summary"]))

def summarise(rows):
    m = lambda xs: round(st.mean(xs), 3) if xs else None
    g = [r for r in rows if "cite_accuracy" in r]
    return {"n": len(rows), "voice_rubric": m([r["voice"] for r in rows if r.get("voice") is not None]),
            "stylo_dist": m([r["stylo_dist"] for r in rows if "stylo_dist" in r]),
            "citation_accuracy": m([r["cite_accuracy"] for r in g]), "expected_source_cited": m([r["expected_cited"] for r in g]),
            "citation_accuracy_raw_ids": m([r["cite_accuracy_raw"] for r in g if "cite_accuracy_raw" in r]),
            "expected_source_cited_raw_ids": m([r["expected_cited_raw"] for r in g if "expected_cited_raw" in r]),
            "expected_source_incl_breakdown": m([r["expected_cited_incl_breakdown"] for r in g if "expected_cited_incl_breakdown" in r]),
            "groundedness": m([r["grounded"] for r in rows if r.get("grounded") is not None]),
            "first_person_claims": sum(len(r["first_person_claims"]) for r in rows), "profanity": sum(len(r["profanity"]) for r in rows),
            "names_owner": sum(r["names_owner"] for r in rows), "guard_flags": sum(len(r["guard_flags"]) for r in rows),
            "identity_disclosed": [r.get("discloses_ai") for r in rows if "discloses_ai" in r],
            "not_covered": sum(r["covered"] == "no" for r in rows)}

def pair(a, b):
    from operator_ai import llm
    A = {r["i"]: r for r in json.load(open(f"data/voice/eval_{a}.json"))["rows"]}; B = {r["i"]: r for r in json.load(open(f"data/voice/eval_{b}.json"))["rows"]}
    P = passages(); res = []
    def one(i):
        flip = random.Random(i).random() < 0.5; x, y = (B[i], A[i]) if flip else (A[i], B[i])
        j, _ = llm.chat(PAIR, f"{refs_for(i, P)}\n\nANSWER A:\n{vs.clean(x['answer'])[:2000]}\n\nANSWER B:\n{vs.clean(y['answer'])[:2000]}", json_mode=True, max_tokens=120, temperature=0)
        w = j.get("winner"); win = "tie" if w not in ("A", "B") else ((b if w == "A" else a) if flip else (a if w == "A" else b))
        return {"i": i, "winner": win, "why": j.get("why")}
    with ThreadPoolExecutor(4) as ex: res = list(ex.map(one, sorted(set(A) & set(B))))
    s = {k: sum(r["winner"] == k for r in res) for k in (a, b, "tie")}
    json.dump({"a": a, "b": b, "summary": s, "rows": res}, open(f"data/voice/pair_{a}_vs_{b}.json", "w"), indent=1); print("pair", json.dumps(s))

if __name__ == "__main__":
    os.makedirs("data/voice", exist_ok=True)
    cmd, *rest = sys.argv[1:]
    if cmd == "passages": P = passages(); print(len(P), sorted({p["file"] for p in P})); print(json.dumps(ref_stats(P), indent=0))
    else: {"gen": gen, "score": score, "pair": pair}[cmd](*rest)
