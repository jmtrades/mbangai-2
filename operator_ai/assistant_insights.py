"""methodgap-v1 (owner only): what members ask the assistant, where it had no lesson to cite, and what content to make next.

report(days) -> top topics, most-asked questions, the knowledge-gap queue (answers that had no lesson behind them; coaching memory rows
without 'Lessons:'), and content ideas built from the questions. Read-only over the tenant DB; never shows member identities beyond
a count, never sends anything."""
from . import plurals as _pl
import re, time
from collections import Counter
from . import db

VERSION = "assistant_insights@1"
TOPICS = [("ads", r"\b(?:ads?|meta|facebook|instagram|tiktok|campaign|cpm|ctr|roas|cpa|creative|targeting|budget)\b"), ("funnel", r"\b(?:funnel|landing|page|opt.?in|vsl|webinar|application)\b"),
          ("sales", r"\b(?:sales|close|closing|call|setter|objection|dm|booking|show rate)\b"), ("offer", r"\b(?:offer|price|pricing|package|guarantee)\b"),
          ("copy", r"\b(?:copy|hook|headline|script|email|caption)\b"), ("content", r"\b(?:content|post|youtube|reel|organic)\b"),
          ("ops", r"\b(?:sop|hire|team|system|automation|process)\b"), ("ai", r"\b(?:ai|chatgpt|prompt|gpt|automation)\b"), ("numbers", r"\b(?:kpi|metric|numbers|track|dashboard|report)\b")]
STOP = set("the a an to of and or for in on my me i is it how what do can you with this that be are we our your should why when which does get".split())

def _norm(q): return re.sub(r"\s+", " ", re.sub(r"[^a-z0-9 ?]", " ", (q or "").lower())).strip()

def _sig(q): return " ".join(sorted({w for w in re.findall(r"[a-z]{3,}", q.lower()) if w not in STOP})[:8])

def report(days=30, limit=20):
    since = time.time() - days * 86400
    try: rows = db.q("SELECT m.text, t.username FROM messages m JOIN threads t ON t.id=m.thread_id WHERE m.role='user' AND m.created>=? ORDER BY m.created DESC LIMIT 5000", (since,))
    except Exception: rows = []
    qs = [(r["text"] or "").strip() for r in rows if r["text"] and len(r["text"].split()) >= 3]
    users = len({r["username"] for r in rows})
    topics = Counter(t for q in qs for t, rx in TOPICS if re.search(rx, q, re.I))
    groups = {}
    for q in qs:
        s = _sig(q)
        if s: groups.setdefault(s, []).append(q)
    top_q = sorted(groups.values(), key=len, reverse=True)[:limit]
    try: cr = db.q("SELECT text, updated FROM member_memory WHERE kind='coaching' AND updated>=? ORDER BY updated DESC LIMIT 2000", (since,))
    except Exception: cr = []
    gaps = Counter()
    for r in cr:
        t = r["text"] or ""
        if "Lessons:" in t: continue
        m = re.search(r'you asked "(.+?)"', t)
        if m: gaps[_norm(m.group(1))[:160]] += 1
    ideas = [{"hook": f"The question {('members' if len(g) > 1 else 'a member')} keep asking: {g[0][:90].rstrip('?')}?", "answers": g[0][:160], "asked": len(g),
              "format": "short video + checklist" if len(g[0].split()) < 14 else "walkthrough video"} for g in top_q[:10]]
    return {"version": VERSION, "days": days, "questions": len(qs), "members": users, "topics": topics.most_common(),
            "top_questions": [{"question": g[0][:200], "times": len(g)} for g in top_q],
            "knowledge_gaps": [{"question": q, "times": n} for q, n in gaps.most_common(limit)],
            "content_ideas": ideas,
            "note": "Knowledge gaps are questions answered without a lesson to cite; add a lesson or SOP for the top ones."}

def markdown(r):
    L = [f"## Assistant insights: last {r['days']} days", "", f"{r['questions']} questions from {_pl.n(r['members'], 'member')}.", "", "**Topics**"]
    L += [f"- {t}: {n}" for t, n in r["topics"]] or ["- none yet"]
    L += ["", "**Most asked**"] + ([f"- ({x['times']}×) {x['question']}" for x in r["top_questions"][:10]] or ["- none yet"])
    try:
        from . import attribution as _at
        _member = _at.hide_lessons()
    except Exception: _member = True
    L += ["", "**Questions without a full answer yet**" if _member else "**Knowledge gaps (no lesson to cite)**"] + ([f"- ({x['times']}×) {x['question']}" for x in r["knowledge_gaps"][:10]] or ["- none: every answer was covered" if _member else "- none: every answer had a lesson behind it"])
    L += ["", "**Content ideas**"] + ([f"- {i['hook']} ({i['format']})" for i in r["content_ideas"]] or ["- none yet"])
    return "\n".join(L) + "\n"
