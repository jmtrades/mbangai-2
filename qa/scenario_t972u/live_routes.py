"""t972u: list parameter-free GET routes for the gentle live sweep (read-only names only)."""
import _env  # noqa: F401
import re, json
from operator_ai.app import app
def flat(rs):
    for r in rs:
        if type(r).__name__ == "_IncludedRouter": yield from flat(r.original_router.routes)
        elif type(r).__name__ == "Mount": continue
        else: yield r
BAD = re.compile(r"run|sync|refresh|probe|test|check|connect|oauth|callback|start|send|publish|export|download|logout|stream|events|backup|import|webhook|"
                 r"verify|generate|render|preview|poll|kick|trigger|cron|tick|retry|scan|crawl|fetch|warm|seed|reset|delete|erase|ops/|owner|admin|debug|metrics|grok", re.I)
ps = sorted({r.path for r in flat(app.router.routes) if "GET" in (getattr(r, "methods", None) or set()) and "{" not in r.path and not BAD.search(r.path)})
print(json.dumps(ps), flush=True)
import os; os._exit(0)
