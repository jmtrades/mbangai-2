"""w5 (C) Research: goal -> search queries -> read the best public pages (guarded browser service) -> a summary with [n] citations.

Read-only: it searches and reads public pages only (SSRF guard, robots.txt, per-host pacing and the tenant's page budget all apply via
browser_service). Nothing is posted or sent. Without an LLM it still works: queries come from the goal's keywords and the summary is
extractive (the sentences that best match the goal, each cited)."""
import json
import re
import time
from . import browser_service as bs

STOP = set("a an and are as at be best by can do does for from get how i in into is it me my of on or our please research find look up tell "
           "the their them there these this to us using what when where which who why will with you your about give some show".split())

def _search(q, n): return bs.search(q, n)

def keywords(text, k=8):
    words = [w for w in re.findall(r"[a-z0-9][a-z0-9'+-]{1,}", (text or "").lower()) if w not in STOP]
    seen = []
    for w in words:
        if w not in seen: seen.append(w)
    return seen[:k]

def expand(goal, n=3):
    """Up to n search queries for the goal (LLM when available, else keyword variants)."""
    goal = re.sub(r"\s+", " ", goal or "").strip()[:300]
    if not goal: raise bs.BrowseError("Tell me what to research.", "input")
    from . import llm
    if llm.available():
        try:
            r = bs.ask_llm("Turn the research goal into short, distinct web search queries. JSON {\"queries\": [..]}, at most %d." % n, goal, json_mode=True, max_tokens=200)
            qs = [re.sub(r"\s+", " ", str(q)).strip()[:150] for q in r.get("queries", []) if str(q).strip()]
            if qs: return qs[:n]
        except Exception: pass
    kw = keywords(goal)
    qs = [" ".join(kw[:7]) or goal[:150]]
    if len(kw) > 3: qs.append(" ".join(kw[:4]) + " guide")
    if len(kw) > 2: qs.append(" ".join(kw[:3]) + " examples")
    return qs[:n]

SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])")

def _extract(goal, sources, k=6):
    kw = set(keywords(goal, 12)); scored = []
    for s in sources:
        sents = [x.strip() for line in s["text"].splitlines() for x in SENT.split(line)]
        for i, sent in enumerate(sents[:600]):
            if not (40 <= len(sent) <= 320) or len(sent.split()) < 7 or not re.search(r"[a-z]", sent): continue
            hits = len(kw & set(keywords(sent, 40)))
            if hits: scored.append((hits - i * 0.002, s["n"], sent))
    scored.sort(reverse=True); out, seen = [], set()
    for _, n, sent in scored:
        key = sent[:60].lower()
        if key in seen: continue
        seen.add(key); out.append(f"- {sent} [{n}]")
        if len(out) >= k: break
    return "\n".join(out) or "I read the pages but nothing matched the goal closely enough to quote; see the sources below."

def summarise(goal, sources):
    from . import llm
    if sources and llm.available():
        ctx = "\n\n".join(f"[{s['n']}] {s['title']} ({s['url']})\n{s['text'][:3500]}" for s in sources)
        try:
            out = bs.ask_llm("You are a careful research assistant. Answer the goal ONLY from the numbered sources. Cite every claim with [n]. "
                           "Use short bullet points then one line 'Bottom line:'. If the sources don't cover something, say so. "
                           "Never invent numbers, results, testimonials or income claims.", f"Goal: {goal}\n\nSources:\n{ctx}", max_tokens=900)
            if re.search(r"\[\d+\]", out or ""): return out.strip(), "llm"
        except Exception: pass
    return _extract(goal, sources), "extractive"

BROWSER_WAIT_S = 15

def run(goal, max_sources=4, per_query=5, shots=True, tenant=None, on_step=None, search=None):
    """Returns {goal, queries, results, sources[{n,title,url,snippet,text,shots,wall}], summary, mode, skipped[], blocked[]}."""
    step = on_step or (lambda *a: None); search = search or _search
    t0 = time.time(); queries = expand(goal); results, seen = [], set()
    step("search", f"Searching: {' | '.join(queries)}")
    for q in queries:
        try: hits = search(q, per_query)
        except Exception as e: step("search", f"Search failed for '{q}': {e}"); continue
        for h in hits:
            u = h["url"].split("#")[0]
            if u in seen: continue
            seen.add(u); results.append({**h, "query": q})
    sources, skipped, blocked = [], [], []
    def read_all(reader):
        for h in results:
            if len(sources) >= max_sources: break
            try:
                step("read", f"Reading {h['url'][:90]}")
                p = reader(h["url"], shots and len(sources) < 2)
            except bs.BrowseError as e:
                skipped.append({"url": h["url"], "why": str(e)})
                if e.kind == "budget": break
                continue
            if p.get("wall") or len(p.get("text", "")) < 200:
                skipped.append({"url": h["url"], "why": p.get("wall") or "too little readable text"}); continue
            sources.append({"n": len(sources) + 1, "title": p.get("title") or h["title"], "url": p.get("final_url") or h["url"], "snippet": h.get("snippet", ""),
                            "text": p["text"][:8000], "shots": p.get("shots") or {}, "wall": p.get("wall")})
    if results:
        try:
            with bs.Session(tenant, max_pages=max_sources + 3, wait_s=BROWSER_WAIT_S) as s:
                read_all(lambda u, sh: s.read(u, shots=sh, phone=False)); blocked = list(s.blocked)
        except bs.BrowseError as e:
            if e.kind != "busy": raise
            # every browser is in use (launch-day load): still answer with citations, reading the pages as plain HTML (no JS, no screenshots)
            step("read", "All browsers are busy, so I'm reading the sources as plain pages instead")
            def plain(u, sh):
                try: return bs.fetch(u, tenant)
                except bs.BrowseError: raise
                except Exception as x: raise bs.BrowseError(f"Couldn't read that page ({type(x).__name__}).", "fetch")
            read_all(plain)
    summary, mode = summarise(goal, sources) if sources else ("I couldn't read any of the search results (see skipped).", "none")
    return {"goal": goal, "queries": queries, "results": results[:15], "sources": sources, "summary": summary, "mode": mode,
            "skipped": skipped, "blocked": blocked[:20], "secs": round(time.time() - t0, 1)}
