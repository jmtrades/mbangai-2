"""v5 P2-1: what the Deliverables page lists. A row that still holds an unfilled gap in its title or request ("[client name]") or a test
marker is left out, versions sit under the piece they came from, the same piece built twice is one row, and a search reads titles, requests
and stages. Nothing is deleted: every version still opens by its own link."""
import re

_GAP = re.compile(r"\[(?:client|your|insert|add|business|company|name|niche|offer|prospect|first|last|who it['\u2019]s for|recipient|price|date|rewrite|cut|slot)\b[^\]\n]{0,60}\](?!\()|\{\{?\s*\w+(?:[ _]\w+)*\s*\}?\}", re.I)
_TEST = re.compile(r"^\W*(?:demo\s+test|qa\s+test|smoke\s+test|test\s*:|e2e\b)|\bdo not use\b", re.I)
_VER = re.compile(r"\s*\((?:edit \d+|v\d+)\)\s*$", re.I)


def unfinished(d): return any(_GAP.search(str(d.get(k) or "")) or _TEST.search(str(d.get(k) or "")) for k in ("title", "request"))


def _key(d):
    return tuple(re.sub(r"\W+", " ", _VER.sub("", str(d.get(k) or ""))).strip().casefold() for k in ("skill", "title", "request")) + (str(d.get("built_for_client") or ""),)


def view(items, q="", show_all=False):
    """items newest first -> rows newest first; each row carries "versions": the older ones it stands for."""
    rows, by_root, by_key = [], {}, {}
    for d in items:
        if not show_all and unfinished(d): continue
        root, key = d.get("root") or d["id"], _key(d)
        head = by_root.get(root) or by_key.get(key)
        if head is None:
            head = {**d, "versions": []}; rows.append(head)
        else:
            head["versions"].append({"id": d["id"], "title": d.get("title"), "created": d.get("created"), "version": d.get("version") or 1})
        by_root[root] = head; by_key.setdefault(key, head)
    words = [w for w in re.split(r"\s+", str(q or "").casefold().strip()[:120]) if w]
    if not words: return rows
    hay = lambda d: " ".join([str(d.get(k) or "") for k in ("title", "request", "stage", "skill_title")] + [str(v.get("title") or "") for v in d["versions"]]).casefold()
    return [d for d in rows if all(w in hay(d) for w in words)]
