"""EDITOR role: structured scorecard (rubric, scores, specific line edits) for copy, creatives and funnels, plus an improved revision.
Uses critique.score/critique.run; AI rewrites only within the workspace's critique token budget (never reset here)."""
from __future__ import annotations
import re
from .. import critique, llm
from . import core

RUBRIC = [("Hook", r"^.{0,140}(\?|you|your|stop|still|how|why)", "First line speaks to the reader or asks a question"),
          ("Clarity", None, "Sentences under ~20 words on average"),
          ("Specificity", r"\d|step|minute|day|week", "Concrete numbers, steps or timeframes"),
          ("Single CTA", r"book|call|click|register|reply|learn more|apply", "One clear call to action"),
          ("Compliance", None, "No income claims, guarantees or fake testimonials"),
          ("Reader focus", None, "More 'you' than 'we/I'")]

def _avg_len(t):
    s = [x for x in re.split(r"[.!?]\s", t) if x.strip()]; return sum(len(x.split()) for x in s) / max(1, len(s))

def scorecard(text):
    rows, edits = [], []
    for name, rx, desc in RUBRIC:
        if name == "Clarity": sc = 5 if _avg_len(text) <= 16 else 3 if _avg_len(text) <= 22 else 1
        elif name == "Compliance": sc = 1 if (core.CLAIMS.search(text) or core.FAKE_PROOF.search(text) or core.RESULT_CLAIM.search(text)) else 5
        elif name == "Hook": first = next((l for l in text.splitlines() if l.strip()), ""); sc = 2 if re.match(r"\s*(?:we|our|i)\b", first, re.I) else 5 if re.search(rx, first, re.I) else 3
        elif name == "Reader focus":
            y = len(re.findall(r"\byou(?:r)?\b", text, re.I)); w = len(re.findall(r"\b(?:we|i|our|my)\b", text, re.I)); sc = 5 if y >= w else 3 if y * 2 >= w else 1
        else: sc = 5 if re.search(rx, text, re.I | re.M) else 2
        rows.append((name, sc, desc))
    for line in [l for l in text.splitlines() if l.strip()][:40]:
        if len(line.split()) > 28: edits.append((line[:90], "Split into two sentences; keep one idea per line"))
        if re.search(r"\b(very|really|just|basically|actually)\b", line, re.I): edits.append((line[:90], "Cut filler words (very/really/just/basically/actually)"))
        if core.CLAIMS.search(line) or core.RESULT_CLAIM.search(line): edits.append((line[:90], "Remove the income/guarantee claim; describe the process instead"))
        if re.search(r"\b(?:act now|only \d+ left|last chance)\b", line, re.I): edits.append((line[:90], "Drop pressure language unless the deadline is real"))
    try: cs = critique.score(text)
    except Exception: cs = {"score": None, "passed": None, "failing": []}
    return rows, edits[:12], cs

def _rules_revise(text):
    out = []
    for line in text.splitlines():
        l = re.sub(r"\b(very|really|just|basically|actually)\s+", "", line, flags=re.I)
        if core.CLAIMS.search(l) or core.RESULT_CLAIM.search(l):   # drop the whole claim sentence, not just the word
            l = " ".join("Here's how it works: [your 3-step process; no promised results]." if (core.CLAIMS.search(x) or core.RESULT_CLAIM.search(x)) else x
                         for x in re.split(r"(?<=[.!?])\s+", l))
        l = re.sub(r"\b(?:amazing|incredible|insane|life-changing)\s+", "", l, flags=re.I)
        l = re.sub(r"^We are (?:so |very )?excited to (?:announce|share)\s+", "Introducing ", l.strip(), flags=re.I)
        l = re.sub(r"\b(?:act now|last chance)\b[!.]?", "", l, flags=re.I)
        if len(l.split()) > 28 and ", " in l: i = l.find(", ", len(l) // 2); l = l[:i] + ".\n" + l[i + 2:].capitalize() if i > 0 else l
        out.append(l)
    t = "\n".join(out).strip()
    if not re.search(r"book|call|click|register|reply|learn more|apply|join|sign up|message", t, re.I): t += "\n\n**Next step:** book a call."
    return t

def review(text, kind="auto", token_budget=None):
    rows, edits, cs = scorecard(text)
    budget = 0
    try:
        from .. import settings
        budget = int(token_budget if token_budget is not None else (settings.get("critique_token_budget", 0) or 0))
    except Exception: budget = 0
    def rewriter(t, failing):
        try:
            out, u = llm.chat("Improve this marketing copy. Fix only the listed problems. Keep the facts. No income claims, guarantees or fake testimonials. Return the full revised copy as plain text.",
                              f"PROBLEMS: {failing}\n\nCOPY:\n{t[:5000]}", max_tokens=1500)
            return str(out), int((u or {}).get("total_tokens", 0) if isinstance(u, dict) else 0)
        except Exception: return _rules_revise(t), 0
    revised = _rules_revise(text)
    via = "rules"
    try:
        r = critique.run(revised, kind, rewriter=rewriter if budget > 0 else None, token_budget=budget)
        if isinstance(r, dict) and r.get("text"): revised = r["text"]; via = "ai+rules" if budget > 0 else "rules"
    except Exception: pass
    rows2, _, cs2 = scorecard(revised)
    total = sum(s for _, s, _ in rows); total2 = sum(s for _, s, _ in rows2)
    md = (f"# Editor scorecard\n\n**Score:** {total}/{5 * len(rows)} -> **{total2}/{5 * len(rows2)}** after revision" +
          (f" (playbook critique {cs.get('score')} -> {cs2.get('score')})" if cs.get("score") is not None else "") + f". Revision made by {via}" +
          ("" if budget > 0 else " (AI rewrite budget is 0, so the rules editor did it)") + ".\n\n## Rubric\n" + core.table([(n, f"{s}/5", d) for n, s, d in rows], ["Criterion", "Score", "What good looks like"]) +
          "\n\n## Line edits\n" + (core.table(edits, ["Line", "Edit"]) if edits else "No line-level problems found.") + "\n\n## Revised version\n\n" + revised)
    return md, {"before": total, "after": total2, "max": 5 * len(rows), "edits": len(edits), "via": via}
