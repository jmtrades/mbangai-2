"""Notion through the public integration (oauth_connect PROV["notion"]). The member shares the target page or database with the
MBang AI integration in Notion (Share -> Connections); without that Notion answers 404 and we say so.
  create_page     a page under a shared page, or a row in a shared database (write gate)
  append          add paragraph blocks to a page (write gate)
  query_database  read rows of a shared database (no gate: read only)
  search          titles and links of the shared pages and databases, optionally by title words (no gate: read only)
  read_page       the text of one shared page, found by its title words (no gate: read only)
Every call sends Notion-Version (OPERATOR_NOTION_VERSION, default in oauth_connect.NOTION_VERSION_DEFAULT). Practice never calls Notion."""
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.notion.com/v1"

def _ver():
    from .. import oauth_connect as oc
    return oc.env("OPERATOR_NOTION_VERSION") or oc.NOTION_VERSION_DEFAULT

def _H(ctx):
    h = {"Notion-Version": _ver()}
    if ctx["mode"] == "live": h["Authorization"] = f"Bearer {ctx['conn'].get('token')}"
    return h

def _t(c):
    j = hub.Http("notion", "live").req("GET", f"{API}/users/me", headers={"Authorization": f"Bearer {c['token']}", "Notion-Version": _ver()}) or {}
    return (True, "Notion connected" + (f" ({c.get('workspace_name')})" if c.get("workspace_name") else "")) if j.get("id") else (False, "Notion didn't answer for this token")

connections.CONN.setdefault("notion", dict(label="Notion", rows=[], login="Your Notion workspace",
    how="Press Connect, pick the pages to share with MBang AI. Later pages: open the page in Notion, Share -> Connections -> MBang AI.",
    fields=[F("token", "Access token (filled in by Connect)"), F("workspace_id", "Workspace id", required=False),
            F("workspace_name", "Workspace name", required=False), F("bot_id", "Integration bot id", required=False)], test=_t))

def _id(p, k):
    v = str(p.get(k) or "").strip().replace("-", "")
    if len(v) < 32: raise hub.ExError(f"Missing or invalid Notion {k.replace('_', ' ')}.", "Copy the id from the page or database link (the 32 characters at the end).", "invalid")
    return v[-32:]

def _rich(text): return [{"type": "text", "text": {"content": str(text)[:2000]}}]
def _paras(text): return [{"object": "block", "type": "paragraph", "paragraph": {"rich_text": _rich(x)}} for x in str(text or "").split("\n\n") if x.strip()][:100]

def run_create(h, p, ctx):
    title = str(p.get("title") or "").strip()
    if not title: raise hub.ExError("A Notion page needs a title.", "Add a title and ask again.", "invalid")
    if p.get("database_id"):
        props = {str(p.get("title_property") or "Name"): {"title": _rich(title)}}
        for k, v in (p.get("properties") or {}).items():
            if isinstance(v, dict): props[k] = v                                   # already Notion-shaped (select, date, number...)
        body = {"parent": {"database_id": _id(p, "database_id")}, "properties": props}
    else:
        body = {"parent": {"page_id": _id(p, "page_id")}, "properties": {"title": {"title": _rich(title)}}}
    kids = _paras(p.get("text"))
    if kids: body["children"] = kids
    j = h.req("POST", f"{API}/pages", headers=_H(ctx), json_body=body) or {}
    return {"page_id": j.get("id"), "link": j.get("url"), "title": title}

def run_append(h, p, ctx):
    kids = _paras(p.get("text"))
    if not kids: raise hub.ExError("Nothing to add.", "Give the text to append.", "invalid")
    j = h.req("PATCH", f"{API}/blocks/{_id(p, 'page_id')}/children", headers=_H(ctx), json_body={"children": kids}) or {}
    first = next((b.get("id") for b in j.get("results") or [] if isinstance(b, dict) and b.get("id")), None)   # Notion answers with the new blocks: the read-back looks the first one up
    return {"appended_blocks": len(kids), **({"block_id": first} if first else {})}

def _same(a, b): return bool(a) and str(a).replace("-", "").lower() == str(b).replace("-", "").lower()

def verify_create(h, p, res, ctx):
    """Phase H: read the page (or database row) back from Notion before chat says it was created."""
    pid = str(res.get("page_id") or "")
    j = h.req("GET", f"{API}/pages/{pid}", headers=_H(ctx)) or {}
    if not _same(j.get("id"), pid) or j.get("archived") or j.get("in_trash"): raise hub.ExError("Notion doesn't show that page.", "Check the parent page or database in Notion.", "not_found")
    return {"link": j.get("url") or res.get("link")}

def verify_append(h, p, res, ctx):
    """Phase H: read the first added block back from Notion before chat says the text was added."""
    bid = str(res.get("block_id") or "")
    if not bid: return hub.NO_CHECK   # Notion's answer named no block: nothing to look up, so nothing is claimed
    j = h.req("GET", f"{API}/blocks/{bid}", headers=_H(ctx)) or {}
    if not _same(j.get("id"), bid) or j.get("archived") or j.get("in_trash"): raise hub.ExError("Notion doesn't show that text on the page.", "Open the page in Notion and check the end of it.", "not_found")
    return {}

def run_query(h, p, ctx):
    body = {"page_size": min(int(p.get("limit") or 25), 100)}
    if isinstance(p.get("filter"), dict): body["filter"] = p["filter"]
    j = h.req("POST", f"{API}/databases/{_id(p, 'database_id')}/query", headers=_H(ctx), json_body=body) or {}
    return {"rows": [{"id": r.get("id"), "url": r.get("url")} for r in j.get("results") or []], "more": bool(j.get("has_more"))}

def _title_of(r):
    if r.get("object") == "database": parts = r.get("title") or []
    else: parts = next((v.get("title") or [] for v in (r.get("properties") or {}).values() if isinstance(v, dict) and v.get("type") == "title"), [])
    return "".join(str(x.get("plain_text") or (x.get("text") or {}).get("content") or "") for x in parts if isinstance(x, dict)).strip() or "Untitled"

def run_search(h, p, ctx):
    """Pages and databases shared with the integration, by title (read only). An empty query lists what is shared."""
    q = str(p.get("query") or "").strip()[:200]
    body = {"page_size": min(max(int(p.get("limit") or 25), 1), 50)}
    if q: body["query"] = q
    j = h.req("POST", f"{API}/search", headers=_H(ctx), json_body=body) or {}
    rows = [{"title": _title_of(r), "type": "database" if r.get("object") == "database" else "page", "url": r.get("url"), "id": r.get("id")}
            for r in j.get("results") or [] if isinstance(r, dict) and not r.get("archived") and not r.get("in_trash")]
    what = f" matching \"{q}\"" if q else " shared with MBang AI"
    if rows: say = f"{len(rows)}{'+' if j.get('has_more') else ''} in Notion{what}: " + ", ".join(r["title"] for r in rows[:8]) + ("…" if len(rows) > 8 else "") + "."
    else: say = f"Nothing in Notion{what}. I only see pages you shared with MBang AI (in Notion: open the page, Share, Connections, MBang AI)."
    return {"pages": rows, "more": bool(j.get("has_more")), "say": say}

_PREFIX = {"heading_1": "# ", "heading_2": "## ", "heading_3": "### ", "bulleted_list_item": "- ", "numbered_list_item": "- ", "quote": "> ", "callout": "> "}

def _block_line(b):
    t = str(b.get("type") or ""); d = b.get(t) if isinstance(b.get(t), dict) else {}
    txt = "".join(str(x.get("plain_text") or (x.get("text") or {}).get("content") or "") for x in d.get("rich_text") or [] if isinstance(x, dict)).strip()
    if t in ("child_page", "child_database"): txt = f"[{'Sub-page' if t == 'child_page' else 'Database'}: {str(d.get('title') or 'Untitled').strip()}]"
    if not txt: return ""
    if t == "to_do": return ("[x] " if d.get("checked") else "[ ] ") + txt
    return _PREFIX.get(t, "") + txt

def _best(pages, q):
    """The page the words point at: the exact title, then a title holding every word, then Notion's own first match."""
    ql = q.lower().strip(); ws = [w for w in ql.split() if len(w) > 1]
    for test in (lambda t: t == ql, lambda t: ql and ql in t, lambda t: ws and all(w in t for w in ws)):
        for r in pages:
            if test(r["title"].lower()): return r
    return pages[0]

def _short(lines, limit=900):
    """The page in brief, from its own words only: every heading, and the first line under each (or the opening lines when it has none)."""
    out, take = [], True
    for ln in lines:
        if ln.startswith("#"): out.append(ln.lstrip("# ").strip() + ":"); take = True
        elif take: out.append("  " + ln[:220] + ("…" if len(ln) > 220 else "")); take = False
    if not any(x.endswith(":") for x in out): out = [ln[:220] + ("…" if len(ln) > 220 else "") for ln in lines[:6]]
    txt = "\n".join(out)
    return txt[:limit].rstrip() + ("…" if len(txt) > limit else "")

def run_read(h, p, ctx):
    """8 Dec: "pull the launch plan from my Notion" / "summarise my Notion page about X" read the page itself (read only).
    Finds the page by its title words (or takes page_id), reads its top-level blocks, and words the answer. No words: the list, as search."""
    q = str(p.get("query") or "").strip()[:200]
    if not q and not p.get("page_id"): return run_search(h, p, ctx)
    also = []
    if p.get("page_id"): page = {"id": _id(p, "page_id"), "title": str(p.get("title") or "that page"), "url": p.get("url") or ""}
    else:
        j = h.req("POST", f"{API}/search", headers=_H(ctx), json_body={"page_size": 25, "query": q}) or {}
        found = [{"title": _title_of(r), "type": "database" if r.get("object") == "database" else "page", "url": r.get("url"), "id": r.get("id")}
                 for r in j.get("results") or [] if isinstance(r, dict) and r.get("id") and not r.get("archived") and not r.get("in_trash")]
        pages = [r for r in found if r["type"] == "page"]
        if not pages:
            if found: return {"found": len(found), "say": f"\"{q}\" in your Notion is a database, not a page: " + ", ".join(r["title"] for r in found[:5]) + ". Ask me to read its rows and paste its link."}
            return {"found": 0, "say": f"Nothing in Notion matching \"{q}\". I only see pages you shared with MBang AI (in Notion: open the page, Share, Connections, MBang AI)."}
        page = _best(pages, q); also = [r["title"] for r in pages if r["id"] != page["id"]][:5]
    lines, cur, more = [], None, False
    for _ in range(3):   # up to 300 top-level blocks
        j = h.req("GET", f"{API}/blocks/{str(page['id']).replace('-', '')}/children", headers=_H(ctx), params={"page_size": 100, **({"start_cursor": cur} if cur else {})}) or {}
        lines += [x for x in (_block_line(b) for b in j.get("results") or [] if isinstance(b, dict)) if x]
        cur = j.get("next_cursor"); more = bool(j.get("has_more") and cur)
        if not more: break
    from .. import untrusted
    lines = [x for x in (untrusted.strip_directives(ln).strip() for ln in lines) if x]
    text = "\n".join(lines); words = len(text.split())
    name = f"**{page['title']}**"; link = f" [Open it in Notion]({page['url']})" if page.get("url") else ""
    tail = (f"\n\nI read the closest match. Also matching \"{q}\": " + ", ".join(also) + ".") if also else ""
    if not text: say = f"I opened {name} in your Notion but it has no text I can read (it may hold only sub-pages, files or embeds).{link}{tail}"
    elif str(p.get("mode") or "") == "summary":
        say = f"{name} in your Notion, in short ({words} words on the page{', first part' if more else ''}):\n\n{_short(lines)}\n\n{link.strip()}{tail}"
    else:
        cut = text[:2400].rstrip()
        say = f"{name} from your Notion ({words} words{', first part' if more or len(text) > 2400 else ''}):\n\n{cut}{'…' if len(text) > 2400 else ''}\n\n{link.strip()}{tail}"
    return {"title": page["title"], "url": page.get("url"), "page_id": page["id"], "words": words, "text": text[:6000], "say": say}

def practice(method, url, body):
    if url.endswith("/users/me"): return {"object": "user", "id": "PRACTICE", "type": "bot"}
    if url.endswith("/search"): return {"results": [{"object": "page", "id": "PRACTICE-PAGE", "url": "https://www.notion.so/practice-only",
                                                      "properties": {"title": {"type": "title", "title": [{"plain_text": "Practice page"}]}}}], "has_more": False}
    if url.endswith("/pages"): return {"id": "PRACTICE-PAGE", "url": "https://www.notion.so/practice-only"}
    if url.endswith("/children"): return {"results": []}
    if url.endswith("/query"): return {"results": [{"id": "PRACTICE-ROW", "url": "https://www.notion.so/practice-row"}], "has_more": False}
    return {}

hub.area("notion", "Notion", "notion", {
    "create_page": {"gate": "write", "run": run_create, "verify": verify_create, "describe": lambda p: f"Create the Notion {'database row' if p.get('database_id') else 'page'} '{p.get('title')}'"},
    "append": {"gate": "write", "run": run_append, "verify": verify_append, "describe": lambda p: "Add text to a Notion page"},
    "query_database": {"gate": None, "run": run_query, "describe": lambda p: "Read rows from a Notion database (read only)"},
    "search": {"gate": None, "run": run_search, "describe": lambda p: "Find pages you shared in Notion (read only)"},
    "read_page": {"gate": None, "run": run_read, "describe": lambda p: "Read a page you shared in Notion (read only)"},
}, practice, live_note="Writes only to pages and databases you shared with MBang AI in Notion. Creating and updating things in your own account runs straight away; anything sent to other people waits for your approval.", test=_t)
