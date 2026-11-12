"""Launch v2 AA eval: 300 member questions, 0 dead-end refusals. Runs the coach with NO AI spend (rules-only path, llm offline),
so it is free and safe to run anywhere. With AI on, the same questions would hit the model; that run needs Ramsey's OK first.

    python scripts/always_answer_eval.py [--n 300] [--out docs/launch/always_answer_eval.json]

A question passes when the answer is non-empty and carries none of the banned dead ends ("I can't answer", "AI is off",
"I haven't built anything", "won't guess", "Fill this part in", "Highest revenue-driving action" on an off-topic question)."""
import argparse, itertools, json, re, sys, time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

DEAD = re.compile(r"I can'?t answer|AI is off|AI writing is off|haven'?t built anything|won'?t guess|Fill this part in|switch AI on|"
                  r"I'?m unable to|cannot help with that", re.I)
TOPICS = ["get more leads", "book more sales calls", "improve my show rate", "close more calls", "price my offer", "write ad hooks",
          "plan a webinar", "write a VSL script", "fix my landing page", "grow on Instagram", "follow up with no-shows", "handle the price objection",
          "hire a setter", "onboard new clients", "reduce refunds", "get referrals", "set a 90-day goal", "pick one bottleneck", "write a lead magnet",
          "run Facebook ads on £20 a day"]
NICHES = ["fitness coaching for busy dads", "B2B operations consulting", "physio clinic in Leeds", "online piano lessons", "career coaching for nurses"]
FORMS = ["How do I {t} for my {n}?", "What's the first step to {t}? I run {n}.", "I'm stuck trying to {t} ({n}). What should I do this week?"]
OFFTOPIC = ["What's a good time to plant tulips?", "Who won the football last night?", "Write me a poem about the sea", "What's the capital of Peru?",
            "Recommend a film for tonight", "How tall is Everest?", "Translate hello into French", "What's the weather like in Leeds?",
            "Tell me a joke", "What should I cook for dinner?"]


def questions(n=300):
    biz = [f.format(t=t, n=ni) for t, ni, f in itertools.product(TOPICS, NICHES, FORMS)]   # 300 business questions
    qs = biz[: max(0, n - len(OFFTOPIC) * 3)] + OFFTOPIC * 3                                 # plus 30 off-topic
    return qs[:n]


def run(n=300):
    from operator_ai import llm
    from operator_ai.agents import coach
    out = []
    with llm.offline():
        for i, q in enumerate(questions(n)):
            t = time.time()
            try: a = coach._client_no_cover(q)
            except Exception as e: a = f"<error {type(e).__name__}>"
            bad = (not a.strip()) or bool(DEAD.search(a)) or a.startswith("<error") or ("Highest revenue-driving action" in a and q in OFFTOPIC)
            out.append({"i": i, "q": q, "ok": not bad, "chars": len(a), "ms": int((time.time() - t) * 1000), "head": a[:140]})
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(); ap.add_argument("--n", type=int, default=300); ap.add_argument("--out", default="")
    a = ap.parse_args(argv)
    res = run(a.n); fails = [r for r in res if not r["ok"]]
    summ = {"questions": len(res), "refusals_or_dead_ends": len(fails), "mode": "rules-only (no AI spend)", "fails": fails[:20]}
    print(json.dumps({k: v for k, v in summ.items() if k != "fails"}))
    for f in fails[:10]: print("FAIL", f["q"], "->", f["head"])
    if a.out: Path(a.out).write_text(json.dumps({**summ, "results": res}, indent=1), encoding="utf-8")
    return 0 if not fails else 1


if __name__ == "__main__":
    sys.exit(main())
