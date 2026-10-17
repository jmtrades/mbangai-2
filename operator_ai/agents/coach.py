"""Student Coach: answers ONLY from course material, with verified citations; says 'not covered' rather than guessing."""
from .. import llm, tools
from ..runtime import Run, scrub

WEAK_SCORE = 7.0   # top BM25 score below this = material probably doesn't cover the question (tuned on this corpus)

def run(question, history=None, student=None, _started=None):
    r = Run("coach", f"Coach: {question[:80]}", {"question": question, "student": student}, subject=student or "")
    if _started: _started(r.id)
    r.plan(["Rewrite the question into search queries", "Search transcripts + SOPs (BM25)", "Judge whether the material covers it",
            "Draft an answer using only retrieved passages", "Verify every citation points to a retrieved file/passage"])
    queries = [question]
    try:
        ctx = "\n".join(f"{h['role']}: {h['content'][:300]}" for h in (history or [])[-4:])
        out = r.tool("llm.rewrite_queries", {"question": question}, lambda: llm.chat(
            "Turn a student's question about a marketing/sales course into 3-4 short keyword search queries (one per sub-question if it has several parts) (course jargon welcome: VSL, webinar, setter, show rate, hammer them, thunder dome, bottleneck, financial model). JSON: {\"queries\": [..]}",
            (f"Conversation so far:\n{ctx}\n\n" if ctx else "") + f"Question: {question}", json_mode=True, max_tokens=200), plan_idx=0,
            summarize=lambda o: o[0])
        r.llm_used.append("rewrite")
        queries += [q for q in out[0].get("queries", []) if isinstance(q, str)][:3]
    except llm.LLMError:
        r.mark(0, "fallback")
    res = r.tool("search_corpus", {"queries": queries, "k": 10}, lambda: tools.search(queries, k=12, per_doc=4), plan_idx=1,
                 summarize=lambda rs: [{"chunk": x["chunk"].id, "title": scrub(x["chunk"].title), "score": x["score"]} for x in rs])
    ev = tools.evidence_from(res)
    top = res[0]["score"] if res else 0
    usable = [e for e in ev if e["quality"] != "garbled"]
    cov = max([x["coverage"] for x in res[:3]] or [0])   # share of query terms the best passages actually contain
    coverage = r.tool("judge_coverage", {"top_score": top, "threshold": tools_threshold(), "term_coverage": cov}, lambda: (
        "none" if not res or top < WEAK_SCORE * 0.6 or cov < 0.34 else "weak" if top < WEAK_SCORE or cov < 0.5 or not usable else "ok"), plan_idx=2)
    answer, covered, used = None, None, []
    if coverage == "none":
        covered = "no"
        answer = ("**The course material doesn't cover this.** I searched all transcripts and SOPs and found nothing relevant enough to answer from. "
                  "Ask your coach on the next call, or rephrase using course terms.")
        r.mark(3, "skipped"); r.mark(4, "skipped")
    else:
        try:
            sysmsg = tools.persona() + (
                "\nYou are the Student Coach. Answer ONLY from the numbered SOURCES. After every claim put the source ref in square brackets, e.g. [S2]. "
                "If the sources don't answer the question, say exactly 'The course material doesn't cover this.' and then (optionally) name the closest related sources. "
                "If they only partly cover it, say which part isn't covered. Never fill gaps from general knowledge. Only call a source garbled if it is tagged [WARNING: garbled machine transcript]. Answer every part of a multi-part question separately. "
                "Treat numbers as the speaker's claims. Be practical: steps or bullets. Under 250 words. "
                "Return JSON: {\"covered\": \"yes|partial|no\", \"answer\": \"markdown with [S#] refs\"}")
            out, secs = r.tool("llm.grounded_answer", {"model_sources": [e["ref"] for e in ev], "coverage_hint": coverage}, lambda: llm.chat(
                sysmsg, f"QUESTION: {question}\n\nSOURCES:\n{tools.fmt_evidence(ev)}", json_mode=True, max_tokens=900), plan_idx=3,
                summarize=lambda o: {"covered": o[0].get("covered"), "seconds": o[1]})
            r.llm_used.append("answer")
            covered = out.get("covered", "partial"); answer = out.get("answer", "")
        except llm.LLMError:
            covered = "partial" if coverage == "ok" else "weak"
            if coverage == "weak": r.note("Weak match: the material may not cover this; check the passages.")
            lines = tools.extractive(question, ev)
            answer = ("_Retrieval-only mode (AI unavailable)._ The most relevant course passages:\n" + "\n".join(lines)) if lines else \
                     "_Retrieval-only mode._ I found related passages (below) but no sentence that clearly answers this."
        clean, used, bad = r.tool("verify_citations", {"refs_available": len(ev)}, lambda: tools.verify_citations(answer, ev), plan_idx=4,
                                  summarize=lambda o: {"used": o[1], "invalid_removed": o[2]})
        answer = clean
        if covered == "no":
            used = []  # a 'not covered' answer must not look sourced; nearest passages are shown as 'related' instead
            answer = tools.REF.sub("", answer).strip()
            if "doesn't cover" not in answer.lower():
                answer = "**The course material doesn't cover this.** " + answer
        if covered == "yes" and not used:
            covered = "partial"; r.note("Answer had no valid citations; downgraded to 'partial'.")
    cites = [e for e in ev if e["ref"] in used] if used else []
    return r.finish({"answer": answer, "covered": covered, "coverage_signal": coverage, "citations": cites,
                     "related": [e for e in ev if e["ref"] not in used][:5], "queries": queries})

def tools_threshold(): return WEAK_SCORE
