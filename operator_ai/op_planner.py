"""t941u: the general "do this in <tool>" path. A plain-language request about a connected tool becomes ONE existing exec_hub op with
its parameters (and, when an id is needed, one read op first to find it). Nothing here runs anything by itself: the caller proposes
the op through exec_hub.propose, so the gate (setup runs now; send/spend/post/change waits for the tap) is the hub's, never ours.

The parameter list of each op is read from its run function's source (p.get("x") / p["x"], one level into helpers it calls), so
every op any area module adds is reachable without a hand-written regex."""
import inspect, json, re, sys
from . import exec_hub as hub

_P = re.compile(r"""\bp(?:\.get\(\s*|\[\s*)["']([A-Za-z_][A-Za-z0-9_]{0,40})["']|\(\s*p\s*,\s*["']([A-Za-z_][A-Za-z0-9_]{0,40})["']""")
_CALL = re.compile(r"\b([A-Za-z_][A-Za-z0-9_]*)\([^()]*?(?:\bp\b|\{\*\*p)")
_LOOP = re.compile(r"\bfor\s+([A-Za-z_]\w*)\s+in\s+\(([^()]*)\)")
_CACHE = {}
SKIP_PARAMS = {"account", "was", "verbatim"}

def params(aid, op):
    """Sorted parameter names the op's run function reads from its payload."""
    k = (aid, op)
    if k in _CACHE: return _CACHE[k]
    out = set()
    try:
        fn = hub.AREAS[aid]["ops"][op].get("run")
        mod = sys.modules.get(getattr(fn, "__module__", ""), None)
        seen, todo, srcs = {fn}, [fn], []
        while todo and len(srcs) < 8:   # the run function and the helpers it hands the payload to (two levels is enough in practice)
            f = todo.pop(0)
            try: src = inspect.getsource(f)
            except (OSError, TypeError): continue
            srcs.append(src)
            for name in set(_CALL.findall(src)):
                g = getattr(mod, name, None)
                if callable(g) and g not in seen and getattr(g, "__module__", "") == getattr(mod, "__name__", ""): seen.add(g); todo.append(g)
        for s in srcs:
            out |= {a or b for a, b in _P.findall(s)}
            for var, tup in _LOOP.findall(s):   # for x in ("subject", "type"): if p.get(x) ...
                if re.search(rf"\bp(?:\.get\(\s*|\[\s*){var}\b", s): out |= set(re.findall(r"[\"']([A-Za-z_][A-Za-z0-9_]{0,40})[\"']", tup))
    except Exception: pass
    _CACHE[k] = sorted(out - SKIP_PARAMS)
    return _CACHE[k]

def catalog(aid):
    """[{op, what, params, needs_tap}] for the area, in a stable order."""
    hub.load_areas(); a = hub.AREAS[aid]; rows = []
    for op, o in a["ops"].items():
        try: what = o["describe"]({}).replace(" None", "").replace("''", "").strip()
        except Exception: what = op.replace("_", " ")
        try: g = hub.effective_gate(aid, op, {}, None)
        except Exception: g = o.get("gate")
        rows.append({"op": op, "what": what[:120], "params": params(aid, op), "reads": not o.get("gate"), "needs_tap": bool(g)})
    return rows

SYSTEM = ("You turn one request from a business owner into exactly one action in their connected tool, chosen ONLY from the list given. "
          "Reply with JSON only: {\"op\": <op name or null>, \"payload\": {<param>: <value>}, \"lookup\": null or {\"op\": <a read op from the list>, "
          "\"payload\": {...}, \"field\": <the payload param the found id goes into>, \"match\": <the name to look for>}, \"question\": <null or one short question>}. "
          "Rules: use only params listed for that op (a param named fields takes an object of the tool's own field names). Never invent ids: when the action "
          "needs an id the owner didn't give (lead_id, contact_id, deal id, base or list id), put the read op that lists or searches those things in lookup "
          "with the name the owner used. Dates as YYYY-MM-DD, times as ISO 8601 with Z. Money as a number in main units. If the request is a question about "
          "data, pick the read op. If nothing in the list can do it, op null and a question saying what you can do instead. Never add claims or content the owner "
          "didn't ask for.")

def plan(aid, text, chat=None):
    """{"op", "payload", "lookup", "question"} or None when no model is available / the answer isn't usable."""
    from . import llm
    chat = chat or (llm.chat if llm.available() else None)
    if not chat: return None
    cat = catalog(aid); label = hub.AREAS[aid]["label"]
    user = (f"Tool: {label}\nActions:\n" + "\n".join(f"- {c['op']}: {c['what']} | params: {', '.join(c['params']) or 'none'}"
                                                 + (" | read" if c["reads"] else "") for c in cat) + f"\n\nRequest: {text[:1500]}")
    try:
        raw = chat(SYSTEM, user, json_mode=True, temperature=0, max_tokens=600)
        j = json.loads(raw if isinstance(raw, str) else json.dumps(raw))
    except Exception:
        return None
    if not isinstance(j, dict): return None
    ops = {c["op"]: c for c in cat}
    op = j.get("op")
    if op is not None and op not in ops: return None
    pay = j.get("payload") if isinstance(j.get("payload"), dict) else {}
    if op:
        allowed = set(ops[op]["params"]) | {"fields"}
        pay = {k: v for k, v in pay.items() if k in allowed}
    lk = j.get("lookup") if isinstance(j.get("lookup"), dict) else None
    if lk and not (lk.get("op") in ops and ops[lk["op"]]["reads"] and isinstance(lk.get("field"), str)): lk = None
    if lk: lk = {"op": lk["op"], "payload": lk.get("payload") if isinstance(lk.get("payload"), dict) else {}, "field": lk["field"], "match": str(lk.get("match") or "")[:120]}
    q = j.get("question")
    return {"op": op, "payload": pay, "lookup": lk, "question": str(q)[:300] if q else None}

def rows_of(res):
    for v in (res or {}).values():
        if isinstance(v, list) and (not v or isinstance(v[0], dict)): return v
    return None

def pick(rows, match):
    """The one row whose name/title/email contains `match` (or the only row). None when it isn't exactly one."""
    rows = [r for r in rows or [] if isinstance(r, dict)]
    m = (match or "").strip().lower()
    if m:
        hit = [r for r in rows if m in " ".join(str(r.get(k) or "") for k in ("name", "title", "email", "display_name", "subject")).lower()]
        exact = [r for r in hit if m == str(r.get("name") or r.get("title") or "").strip().lower()]
        hit = exact or hit
    else: hit = rows
    return hit[0] if len(hit) == 1 else None

_LINK_KEYS = ("url", "link", "permalink", "web_url", "webViewLink", "html_url", "edit_url", "view_url", "share_url")
def link_of(res):
    """A link to the thing just created, when the provider gave one (https only)."""
    if not isinstance(res, dict): return None
    for k in _LINK_KEYS:
        v = res.get(k)
        if isinstance(v, str) and v.startswith("https://"): return v
    for v in res.values():
        if isinstance(v, dict):
            u = link_of(v)
            if u: return u
    return None
