"""Run the 3 top-names demo questions through the real coach path (owner tenant, AI budget on). Prints answer + cited layers."""
import json, re, sys, time
from operator_ai.agents import coach
from operator_ai import kb_sources, layers
QS = ["How do I use looping and tonality to handle 'I need to think about it' on a sales call?",
      "How do I find and qualify prospects for my agency before I start outreach?",
      "How do I make my offer more valuable without dropping the price?"]
NAMES = re.compile(r"belfort|tai\b|lopez|gadzhi|iman\b|hormozi|brunson|kennedy|mbang|haynes|fladlien|devin|wolf of wall|clickfunnels|acquisition\.com|magnetic marketing|straight line", re.I)
out = []
for q in (QS if len(sys.argv) < 2 else [QS[int(sys.argv[1])]]):
    t = time.time(); r = coach.run(q)
    s = json.dumps(r, default=str)
    cites = r.get("citations") or r.get("sources") or []
    out.append({"q": q, "secs": round(time.time() - t, 1), "answer": r.get("answer"), "citations": cites,
                "name_hits": sorted(set(m.lower() for m in NAMES.findall(s))), "full": r})
    print(json.dumps(out[-1], indent=1, default=str)[:6000]); sys.stdout.flush()
json.dump(out, open("qa/topnames_demo_q.json", "w"), indent=1, default=str)
