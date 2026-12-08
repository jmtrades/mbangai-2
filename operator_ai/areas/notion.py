"""Notion through the public integration (oauth_connect PROV["notion"]). The member shares the target page or database with the
MBang AI integration in Notion (Share -> Connections); without that Notion answers 404 and we say so.
  create_page     a page under a shared page, or a row in a shared database (write gate)
  append          add paragraph blocks to a page (write gate)
  query_database  read rows of a shared database (no gate: read only)
  search          titles and links of the shared pages and databases, optionally by title words (no gate: read only)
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
    h.req("PATCH", f"{API}/blocks/{_id(p, 'page_id')}/children", headers=_H(ctx), json_body={"children": kids})
    return {"appended_blocks": len(kids)}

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

def practice(method, url, body):
    if url.endswith("/users/me"): return {"object": "user", "id": "PRACTICE", "type": "bot"}
    if url.endswith("/search"): return {"results": [{"object": "page", "id": "PRACTICE-PAGE", "url": "https://www.notion.so/practice-only",
                                                      "properties": {"title": {"type": "title", "title": [{"plain_text": "Practice page"}]}}}], "has_more": False}
    if url.endswith("/pages"): return {"id": "PRACTICE-PAGE", "url": "https://www.notion.so/practice-only"}
    if url.endswith("/children"): return {"results": []}
    if url.endswith("/query"): return {"results": [{"id": "PRACTICE-ROW", "url": "https://www.notion.so/practice-row"}], "has_more": False}
    return {}

hub.area("notion", "Notion", "notion", {
    "create_page": {"gate": "write", "run": run_create, "describe": lambda p: f"Create the Notion {'database row' if p.get('database_id') else 'page'} '{p.get('title')}'"},
    "append": {"gate": "write", "run": run_append, "describe": lambda p: "Add text to a Notion page"},
    "query_database": {"gate": None, "run": run_query, "describe": lambda p: "Read rows from a Notion database (read only)"},
    "search": {"gate": None, "run": run_search, "describe": lambda p: "Find pages you shared in Notion (read only)"},
}, practice, live_note="Writes only to pages and databases you shared with MBang AI in Notion. Creating and updating things in your own account runs straight away; anything sent to other people waits for your approval.", test=_t)
