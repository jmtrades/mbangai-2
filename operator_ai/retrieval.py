"""Hybrid retrieval.
  1. Decompose: multi-part questions are split into sub-questions (xAI; heuristic fallback), each with keyword query variants.
  2. Recall: per sub-question, BM25 over every query variant + local dense embeddings (bge-small, CPU), fused with
     reciprocal-rank fusion (RRF). Garbled transcripts are down-weighted (x0.5), partial x0.85, SOP text x1.1.
  3. Rerank: xAI picks and orders the best passages from the fused pool per sub-question (fallback: fused order).
  4. Merge: round-robin across sub-questions so every part of the question is represented."""
import json, re
from collections import defaultdict
from . import config, index, corpus, llm

RRF_K = 60
BROAD = re.compile(r"\b(what (?:are|is)|rules?|explain|overview|how does|how do(?:es)? .* work|walk me through|steps? (?:of|for|in)|structure of|break ?down)\b", re.I)
_DOCIX = None

def _doc_texts():
    out = {}
    from . import tenancy
    sumdir = config.COURSE_DIR / "summaries" if not tenancy.is_client() else None
    for d in corpus.list_documents():
        txt = d["title"] + " " + d["title"]
        try:
            if sumdir and d["kind"] == "transcript" and (sumdir / f"{d['doc_id']}.md").exists():
                txt += " " + (sumdir / f"{d['doc_id']}.md").read_text(errors="ignore")[:4000]
            else:
                txt += " " + open(d["path"], errors="ignore").read()[:3000]
        except Exception:
            pass
        out[d["doc_id"]] = txt
    return out

class _C:  # minimal chunk-like object for the doc-level index
    def __init__(self, i, t): self.id = i; self.doc_id = i; self.title = ""; self.text = t; self.kind = "doc"; self.quality = "ok"

def doc_index():
    global _DOCIX
    from . import tenancy
    if tenancy.is_client(): return index.Index([_C(k, v) for k, v in _doc_texts().items()])   # own material only, small: built per call
    if _DOCIX is None:
        _DOCIX = index.Index([_C(k, v) for k, v in _doc_texts().items()])
    return _DOCIX

def heuristic_split(q):
    """'X?, and Y?' / 'X, and how do I Y' -> parts. Conservative: only splits on clear second question clauses."""
    parts = [p.strip() for p in re.split(r"\?\s*(?:and\s+|also\s+)?|,\s*and\s+(?=(?:what|how|which|when|why|should|do|does|can|is)\b)|;\s*", q, flags=re.I) if len(p.strip().split()) >= 3]
    return parts if len(parts) > 1 else [q]

def decompose(q, use_llm=True):
    if use_llm and llm.available():
        try:
            out, _ = llm.chat("Split a student's question about a marketing/sales course into its separate sub-questions (1-3; most questions have 1). "
                              "For each give 3 short keyword search queries using course jargon where natural (VSL, webinar, opt-in, no-show, show rate, setter, closer, "
                              "hammer them, thunder dome, venus fly trap, bottleneck analysis, financial model, confirmation page, application form). "
                              "JSON: {\"parts\":[{\"sub\":\"...\",\"queries\":[\"..\",\"..\",\"..\"]}]}", q, json_mode=True, max_tokens=400)
            parts = [{"sub": p.get("sub") or q, "queries": [x for x in p.get("queries", []) if isinstance(x, str)][:4]} for p in out.get("parts", []) if isinstance(p, dict)]
            if parts: return parts[:3], "llm"
        except Exception as e:   # launch v2: any failure (not just LLMError) falls back to the rules split; the answer still comes
            if not isinstance(e, llm.LLMError): print(f"[retrieval] decompose fell back to rules: {type(e).__name__}", flush=True)
    return [{"sub": s, "queries": []} for s in heuristic_split(q)], "heuristic"

def recall(sub, queries, pool=24, doc_filter=None, dense=True):
    """RRF fusion of BM25 (every query variant) + local dense embeddings (sub-question + variants)."""
    from . import embeddings
    ix = index.get_index()
    ranks = defaultdict(float); best = {}; src = defaultdict(set)
    variants = [sub] + [x for x in queries if x]
    for v in variants:
        for rank, r in enumerate(ix.search(v, k=pool, doc_ids=doc_filter)):
            cid = r["chunk"].id; ranks[cid] += 1 / (RRF_K + rank); src[cid].add("bm25")
            if cid not in best: best[cid] = r
        if dense and embeddings.ready():
            for rank, r in enumerate(embeddings.search(v, k=pool, doc_filter=doc_filter)):
                cid = r["chunk"].id; ranks[cid] += 1 / (RRF_K + rank); src[cid].add("dense")
                if cid not in best: best[cid] = r
    for cid in ranks:
        c = best[cid]["chunk"]
        if c.quality == "garbled": ranks[cid] *= 0.5
        elif c.quality == "partial": ranks[cid] *= 0.85
        ranks[cid] *= index.source_weight(c) / (1.15 / 1.1 if c.kind == "sop" and getattr(c, "corpus", "course") != "kajabi" else 1.0)
    ordered = sorted(ranks, key=lambda c: -ranks[c])
    # Dominant-SOP widening: when the top 3 fused hits all come from ONE SOP and the question is broad ("what are the rules",
    # "what is", "how does it work"), the answer is that SOP's core section, which may not be among its 3 most keyword-dense chunks.
    # Allow that SOP up to 7 chunks and add its opening sections (where SOPs state purpose + core mechanic) to the pool for reranking.
    top_docs = [best[c]["chunk"].doc_id for c in ordered[:3]]
    dom = top_docs[0] if len(top_docs) == 3 and len(set(top_docs)) == 1 and best[ordered[0]]["chunk"].kind == "sop" else None
    cap = defaultdict(lambda: 3)
    if dom and BROAD.search(sub):
        cap[dom] = 7
        ix_ = index.get_index(); have = set(best)
        head = index.chunks_of(ix_, dom)[1:5]          # skip the title/credits chunk
        floor = ranks[ordered[2]]
        for i, c in enumerate(head):   # slot the core sections straight after the top 3 hits, in document order
            if c.id not in have: best[c.id] = {"score": 0.0, "coverage": 0.0, "chunk": c}
            ranks[c.id] = max(ranks.get(c.id, 0.0), floor - 1e-7 * (i + 1)); src[c.id].add("sop-core")
        ordered = sorted(ranks, key=lambda c: -ranks[c])
    out, per = [], defaultdict(int)
    for cid in ordered:
        r = best[cid]
        if per[r["chunk"].doc_id] >= cap[r["chunk"].doc_id]: continue
        per[r["chunk"].doc_id] += 1; out.append({**r, "rrf": round(ranks[cid], 5), "via": sorted(src[cid])})
        if len(out) >= pool: break
    return out

def rerank(sub, cands, keep=6, use_llm=True):
    if not (use_llm and llm.available()) or len(cands) <= keep:
        return cands[:keep], "fused-order"
    listing = "\n".join(f"[{i}] ({c['chunk'].kind}: {c['chunk'].title[:60]}{', garbled' if c['chunk'].quality == 'garbled' else ''}) {c['chunk'].text[:320]}" for i, c in enumerate(cands))
    try:
        out, _ = llm.chat("You rank course passages for answering a question. Prefer passages that directly state the rule/number/steps asked for; "
                          "prefer clean SOP text over garbled transcripts when equally relevant. JSON: {\"ranked\":[indices best first]} with up to "
                          f"{keep} indices; omit irrelevant ones.", f"QUESTION: {sub}\n\nPASSAGES:\n{listing}", json_mode=True, max_tokens=120, temperature=0)
        idx = [int(i) for i in out.get("ranked", []) if str(i).isdigit() and int(i) < len(cands)]
        if idx:
            # fuse LLM order with the hybrid order (RRF) so the reranker can promote but not bury strong lexical/dense hits
            sc = {i: 1 / (RRF_K + i) for i in range(len(cands))}
            for pos, i in enumerate(dict.fromkeys(idx)): sc[i] += 1 / (RRF_K + pos) * 1.5
            order = sorted(sc, key=lambda i: -sc[i])
            return [cands[i] for i in order[:keep]], "llm"
    except (llm.LLMError, ValueError, TypeError):
        pass
    return cands[:keep], "fused-order"

def retrieve(question, k=10, use_llm=True, doc_filter=None, trace=None, dense=True):
    """Returns (results, info). results: list of {score, chunk, part}. info: parts + modes for the agent trace."""
    parts, dmode = decompose(question, use_llm)
    per_part, modes = [], []
    for p in parts:
        qs = p["queries"] + ([question] if len(parts) == 1 and p["sub"] != question else [])
        cands = recall(p["sub"], qs, doc_filter=doc_filter, dense=dense)
        top, rmode = rerank(p["sub"], cands, keep=max(4, k // len(parts) + 2), use_llm=use_llm)
        per_part.append(top); modes.append(rmode)
    out, seen = [], set()
    for i in range(max((len(x) for x in per_part), default=0)):
        for pi, lst in enumerate(per_part):
            if i < len(lst) and lst[i]["chunk"].id not in seen:
                seen.add(lst[i]["chunk"].id); out.append({**lst[i], "part": pi})
    return out[:k], {"parts": [p["sub"] for p in parts], "queries": [p["queries"] for p in parts], "decompose": dmode, "rerank": modes, "dense": dense}

def bm25_only(question, k=10):
    return index.get_index().search(question, k=k)
