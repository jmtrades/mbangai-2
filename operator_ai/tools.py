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

GROUP = re.compile(r"(?:\s*\[(?:[SE]\d+)(?:\s*[,;]\s*[SE]\d+)*\])+")
def prune_citations(text, ev, rel=0.5, floor=0.12):
    """Per-claim citation pruning: for each claim (the text since the previous citation group, within one line), keep only the refs
    whose passage actually shares the claim's content words: score >= max(floor, rel * best). The best-matching ref is always kept.
    Raises citation precision without dropping support: the judge and the student see the passage that states the claim."""
    from .index import tokens
    toks = {e["ref"]: set(tokens(e.get("quote", ""))) for e in ev}
    out_lines = []
    for line in (text or "").split("\n"):
        out, last = [], 0
        for m in GROUP.finditer(line):
            claim = set(tokens(line[last:m.start()]))
            refs = [r.strip() for g in REF.findall(m.group(0)) for r in re.split(r"[,;]", g)]
            refs = list(dict.fromkeys(r for r in refs if r in toks))
            if len(refs) > 1 and len(claim) >= 3:
                sc = {r: len(claim & toks[r]) / len(claim) for r in refs}
                best = max(sc.values())
                written = {e["ref"] for e in ev if str(e.get("doc_id", "")).startswith(("sop:", "pdf:"))}   # SOPs are the canonical written source
                refs = [r for r in refs if sc[r] >= max(floor, rel * best) or (r in written and sc[r] >= floor)] or [max(sc, key=sc.get)]
            out.append(line[last:m.start()]); out.append(" " + "".join(f"[{r}]" for r in refs) if refs else "")
            last = m.end()
        out.append(line[last:]); out_lines.append("".join(out))
    return "\n".join(out_lines)
