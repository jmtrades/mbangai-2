"""Opener / sign-off variety: no stock 'Listen. ... Let's go.' frame on every answer, never the same opener twice in a row."""
import json, os, re
from operator_ai import voice_style as vs

BASE = ("Listen. Your show rate isn't a reminder problem, it's a framing problem. Here's how you need to see it: the call is the product. [S2]\n\n"
        "So what you want to do is: 1. Add a confirmation video. [S1] 2. Text them the day before. [S3]\n\nYour move today: record the video. Let's go.")

def _variants(n=40):
    return [vs.vary_frame(BASE.replace("framing", f"framing ({i})"), "test") for i in range(n)]

def test_openers_vary_and_never_repeat_consecutively():
    outs = _variants()
    firsts = [re.match(r"(Look|Listen|Okay|You know what|Simple|The thing is|Honestly)\b", o) for o in outs]
    named = [f.group(1) if f else None for f in firsts]
    assert all(not (a and a == b) for a, b in zip(named, named[1:]))
    assert sum(o.startswith("Listen.") for o in outs) < len(outs) * 0.3
    assert len(set(named)) >= 4

def test_closers_vary_and_content_and_citations_kept():
    outs = _variants()
    assert sum(o.endswith("Let's go.") for o in outs) < len(outs) * 0.3
    for o in outs:
        assert all(r in o for r in ("[S1]", "[S2]", "[S3]")) and "confirmation video" in o
        assert "Listen. Look" not in o and "Let's go. That's" not in o

def test_identity_and_short_answers_untouched():
    ident = vs.identity_answer("MBang AI")
    assert vs.vary_frame(ident) == ident.strip()
    assert vs.vary_frame("Short one. [S1]") == "Short one. [S1]"

def test_eval_answers_lose_the_listen_lets_go_template():
    p = "data/voice/eval_v6.json"
    if not os.path.exists(p): return
    rows = json.load(open(p))["rows"]
    outs = [vs.vary_frame(r["answer"], "eval") for r in rows]
    assert sum(o.startswith("Listen") for o in outs) <= len(outs) * 0.2
    assert sum(o.rstrip().endswith("Let's go.") for o in outs) <= len(outs) * 0.25
