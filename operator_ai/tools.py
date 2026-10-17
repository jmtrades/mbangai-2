"""Shared agent tools: corpus search, evidence formatting, citation verification, extractive fallback."""
import re
from . import config, index
from .runtime import scrub

def persona():
    return (f"You are {config.BRAND}, a white-label AI operator for a growth-operator training programme. You are NOT any real person: never claim to be, "
            "or speak as, a named individual (no course authors, no Jeremy Haynes, no one). Never make income claims or guarantees, never invent "
            "testimonials, proof, results or scarcity. Figures that appear in course material are the speaker's own claims or illustrations, not "
            "benchmarks: label them that way. Plain British English, direct, no hype, no swearing.")

def evidence_from(results, prefix="S", start=1):
    ev = []
    for n, r in enumerate(results, start):
        c = r["chunk"]
        ev.append({"ref": f"{prefix}{n}", "chunk_id": c.id, "doc_id": c.doc_id, "kind": c.kind, "title": scrub(c.title),
                   "file": c.path.replace("/workspace/", ""), "path": c.path, "lines": f"{c.line_start}-{c.line_end}",
                   "quality": c.quality, "score": r["score"], "quote": scrub(c.text[:900])})
    return ev

def search(queries, k=8, doc_ids=None, kinds=None, per_doc=3):
    ix = index.get_index(); best = {}
    for qq in queries:
        for r in ix.search(qq, k=k, doc_ids=doc_ids, kinds=kinds):
            cid = r["chunk"].id
            if cid not in best or r["score"] > best[cid]["score"]: best[cid] = r
    res = sorted(best.values(), key=lambda r: -r["score"])
    out, per = [], {}
    for r in res:
        d = r["chunk"].doc_id
        if per.get(d, 0) >= per_doc: continue
        per[d] = per.get(d, 0) + 1; out.append(r)
        if len(out) >= k: break
    return out

def fmt_evidence(ev, maxc=900):
    lines = []
    for e in ev:
        q = " [WARNING: garbled machine transcript]" if e["quality"] == "garbled" else " [partially garbled transcript]" if e["quality"] == "partial" else ""
        lines.append(f"[{e['ref']}] {e['kind'].upper()} '{e['title']}' ({e['file']} lines {e['lines']}){q}\n{e['quote'][:maxc]}")
    return "\n\n".join(lines)

REF = re.compile(r"\[((?:[SE]\d+)(?:\s*[,;]\s*[SE]\d+)*)\]")
XREF = re.compile(r"\[(X\d+)\]")
def verify_external(text, ext):
    """Keep [X#] only if it is a real external snippet; external refs are never verified against the course."""
    valid = {e["ref"] for e in ext or []}
    return XREF.sub(lambda m: m.group(0) if m.group(1) in valid else "", text or "")
def verify_citations(text, ev):
    """Return (clean_text, used_refs, invalid_refs). Unknown refs are stripped from the text."""
    valid = {e["ref"] for e in ev}; used, bad = [], []
    def rep(m):
        refs = [r.strip() for r in re.split(r"[,;]", m.group(1))]
        keep = [r for r in refs if r in valid]
        bad.extend(r for r in refs if r not in valid)
        for r in keep:
            if r not in used: used.append(r)
        return f"[{', '.join(keep)}]" if keep else ""
    return REF.sub(rep, text or ""), used, bad

def sentences(t): return [s.strip() for s in re.split(r"(?<=[.!?])\s+", t) if 30 < len(s.strip()) < 400]

def extractive(question, ev, n=4):
    """Retrieval-only answer: pick the sentences that overlap most with the question, each cited."""
    qt = set(index.tokens(question, expand=True)); picks = []
    for e in ev[:5]:
        if e["quality"] == "garbled": continue
        for s in sentences(e["quote"]):
            ov = len(qt & set(index.tokens(s)))
            if ov: picks.append((ov, s, e["ref"]))
    picks.sort(key=lambda p: -p[0]); seen = set(); out = []
    for ov, s, ref in picks:
        if s in seen: continue
        seen.add(s); out.append(f"- \"{s}\" [{ref}]")
        if len(out) >= n: break
    return out
