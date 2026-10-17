"""External best practice (NOT course material). Loaded from research/external_best_practice.md; each '### X#' block is one
labelled snippet with its source URL. Agents must cite these as [X#] and label them 'external best practice'."""
import re
from pathlib import Path
F = Path(__file__).resolve().parent.parent / "research" / "external_best_practice.md"
def snippets(topic=None):
    if not F.exists(): return []
    out = []
    for m in re.finditer(r"^### (X\d+) \| ([^|\n]+)\| ([^\n]+)\n(.*?)(?=^### X\d+|\Z)", F.read_text(), re.S | re.M):
        ref, tags, url, body = m.group(1), m.group(2).strip().lower(), m.group(3).strip(), m.group(4).strip()
        if topic and not any(t in tags for t in topic.split(",")): continue
        out.append({"ref": ref, "tags": tags, "url": url, "text": body[:700], "label": "external best practice"})
    return out
def fmt(sn): return "\n\n".join(f"[{s['ref']}] EXTERNAL BEST PRACTICE ({s['url']}):\n{s['text']}" for s in sn)
