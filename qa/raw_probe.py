import sys
from operator_ai import layers, tools
from operator_ai.agents import coach
orig = layers.clean_answer
def spy(s): print("RAW>>", s, "\n"); return orig(s)
layers.clean_answer = spy
for name in ("prune_citations", "consolidate_citations", "focus_citations"):
    f = getattr(tools, name)
    def w(a, ev, *x, _f=f, _n=name):
        o = _f(a, ev, *x)
        if o != a: print(f"{_n} changed:\n", o, "\n")
        return o
    setattr(tools, name, w)
r = coach.run(sys.argv[1])
print("EV enrichment refs:", [c.get("ref") for c in r.get("citations", []) if c.get("layer") == "enrichment"])
