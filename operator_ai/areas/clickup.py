"""ClickUp through OAuth (oauth_connect PROV["clickup"]). ClickUp OAuth tokens don't expire; sent as a Bearer token.
  list_workspaces  the workspaces (teams) this grant can see (read)
  list_lists       every list in those workspaces, with its space/folder (read)
  create_task      add a task to a list (write gate)
  comment          comment on a task (write gate)
  update_task      change a task's name, status, priority or assignees (write gate)
  create_list      add a list to a folder or space (write gate)
Practice never calls ClickUp."""
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.clickup.com/api/v2"

def _H(ctx): return {"Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else {}

def _t(c):
    u = (hub.Http("clickup", "live").req("GET", f"{API}/user", headers={"Authorization": f"Bearer {c['token']}"}) or {}).get("user") or {}
    return (True, f"ClickUp account {u.get('email') or u.get('username')} connected") if u.get("id") else (False, "ClickUp didn't return your account")

connections.CONN.setdefault("clickup", dict(label="ClickUp", rows=[], login="Your ClickUp account",
    how="Press Connect and choose the workspaces MBang AI may use.", fields=[F("token", "Access token (filled in by Connect)")], test=_t))

def _id(p, k, what):
    v = str(p.get(k) or "").strip()
    if not v or not v.replace("-", "").replace("_", "").isalnum(): raise hub.ExError(f"Missing or invalid ClickUp {what} id.", f"Give the {what} id from its ClickUp URL.", "invalid")
    return v

def run_teams(h, p, ctx):
    j = h.req("GET", f"{API}/team", headers=_H(ctx)) or {}
    return {"workspaces": [{"id": t.get("id"), "name": t.get("name")} for t in j.get("teams") or []]}

def run_task(h, p, ctx):
    name = str(p.get("name") or "").strip()
    if not name: raise hub.ExError("A task needs a name.", "Give the task a short title.", "invalid")
    body = {"name": name[:500]}
    if p.get("description"): body["markdown_description"] = str(p["description"])
    if p.get("due_ms"): body["due_date"] = int(p["due_ms"])
    if p.get("assignees"): body["assignees"] = [int(a) for a in p["assignees"]]
    if p.get("tags"): body["tags"] = [str(t) for t in p["tags"]]
    if p.get("priority"): body["priority"] = int(p["priority"])
    j = h.req("POST", f"{API}/list/{_id(p, 'list_id', 'list')}/task", headers=_H(ctx), json_body=body) or {}
    return {"task_id": j.get("id"), "url": j.get("url")}

def verify_task(h, p, res, ctx):
    """Phase H: read the task back from ClickUp before chat says it was created."""
    tid = str(res.get("task_id") or "")
    j = h.req("GET", f"{API}/task/{tid}", headers=_H(ctx)) or {}
    if str(j.get("id") or "") != tid: raise hub.ExError("ClickUp doesn't show that task.", "Check the list.", "not_found")
    return {"link": j.get("url") or res.get("url")}

def run_comment(h, p, ctx):
    text = str(p.get("text") or "").strip()
    if not text: raise hub.ExError("The comment is empty.", "Write what to say on the task.", "invalid")
    j = h.req("POST", f"{API}/task/{_id(p, 'task_id', 'task')}/comment", headers=_H(ctx), json_body={"comment_text": text, "notify_all": bool(p.get("notify_all"))}) or {}
    return {"comment_id": j.get("id")}

def verify_comment(h, p, res, ctx):
    """Phase H: the task's latest comments must hold the new comment before chat says it was posted."""
    cid = str(res.get("comment_id") or "")
    j = h.req("GET", f"{API}/task/{_id(p, 'task_id', 'task')}/comment", headers=_H(ctx)) or {}
    if not cid or not any(str(c.get("id") or "") == cid for c in j.get("comments") or [] if isinstance(c, dict)):
        raise hub.ExError("ClickUp doesn't show that comment.", "Check the task's comments.", "not_found")
    return {}

def run_update(h, p, ctx):
    body = {}
    for k in ("name", "status"):
        if p.get(k): body[k] = str(p[k])
    if p.get("priority"): body["priority"] = int(p["priority"])
    if p.get("description"): body["markdown_description"] = str(p["description"])
    add, rem = [int(a) for a in p.get("assign") or []], [int(a) for a in p.get("unassign") or []]
    if add or rem: body["assignees"] = {"add": add, "rem": rem}
    if not body: raise hub.ExError("Nothing to change on the task.", "Give a new name, status, priority or assignees.", "invalid")
    j = h.req("PUT", f"{API}/task/{_id(p, 'task_id', 'task')}", headers=_H(ctx), json_body=body) or {}
    return {"task_id": j.get("id"), "status": (j.get("status") or {}).get("status") if isinstance(j.get("status"), dict) else j.get("status")}

def run_list(h, p, ctx):
    name = str(p.get("name") or "").strip()
    if not name: raise hub.ExError("A list needs a name.", "Give the list a short name.", "invalid")
    parent = f"folder/{_id(p, 'folder_id', 'folder')}" if p.get("folder_id") else f"space/{_id(p, 'space_id', 'space')}"
    j = h.req("POST", f"{API}/{parent}/list", headers=_H(ctx), json_body={"name": name}) or {}
    return {"list_id": j.get("id")}

def verify_update(h, p, res, ctx):
    """Phase H: read the task back from ClickUp. A wrong or missing id is "not there". The right task without the new status is only
    "not double-checked" (an automation may move a task straight after the write), never "not there"."""
    tid = str(res.get("task_id") or "")
    j = h.req("GET", f"{API}/task/{tid}", headers=_H(ctx)) or {}
    if str(j.get("id") or "") != tid: raise hub.ExError("ClickUp doesn't show that task.", "Check the list.", "not_found")
    st = (j.get("status") or {}).get("status") if isinstance(j.get("status"), dict) else j.get("status")
    if p.get("status") and str(st or "").strip().lower() != str(p["status"]).strip().lower():
        raise hub.ExError("ClickUp shows the task, but not with that status.", "Check the task in ClickUp.", "provider", retry=True)
    return {"link": j.get("url")}

def verify_list(h, p, res, ctx):
    """Phase H: read the list back from ClickUp before chat says it was created."""
    lid = str(res.get("list_id") or "")
    j = h.req("GET", f"{API}/list/{lid}", headers=_H(ctx)) or {}
    if str(j.get("id") or "") != lid: raise hub.ExError("ClickUp doesn't show that list.", "Check the folder or space.", "not_found")
    return {}

def run_lists(h, p, ctx):
    """t1035u (11 Dec): every list this grant can see (workspace -> space -> folderless lists and folder lists), so "add a task in
    ClickUp" can find the list by name instead of asking for a pasted link. Read only; at most 3 workspaces, 10 spaces, 50 lists."""
    out = []
    for t in ((h.req("GET", f"{API}/team", headers=_H(ctx)) or {}).get("teams") or [])[:3]:
        for s in ((h.req("GET", f"{API}/team/{_id(t, 'id', 'workspace')}/space", headers=_H(ctx), params={"archived": "false"}) or {}).get("spaces") or [])[:10]:
            sid = _id(s, "id", "space")
            for l in (h.req("GET", f"{API}/space/{sid}/list", headers=_H(ctx), params={"archived": "false"}) or {}).get("lists") or []:
                out.append({"id": l.get("id"), "name": l.get("name"), "where": s.get("name")})
            for f in (h.req("GET", f"{API}/space/{sid}/folder", headers=_H(ctx), params={"archived": "false"}) or {}).get("folders") or []:
                for l in f.get("lists") or []: out.append({"id": l.get("id"), "name": l.get("name"), "where": f"{s.get('name')} / {f.get('name')}"})
            if len(out) >= 50: break
        if len(out) >= 50: break
    return {"lists": [x for x in out if x.get("id")][:50]}

def practice(method, url, body):
    if method == "GET" and url.endswith("/space"): return {"spaces": [{"id": "9100", "name": "Practice space"}]}
    if method == "GET" and url.endswith("/list"): return {"lists": [{"id": "9200", "name": "Practice list"}]}
    if method == "GET" and url.endswith("/folder"): return {"folders": []}
    if url.endswith("/user"): return {"user": {"id": 1, "username": "practice", "email": "practice@example.invalid"}}
    if url.endswith("/team"): return {"teams": [{"id": "9000", "name": "Practice workspace"}]}
    if url.endswith("/comment"): return {"id": "practice-comment"}
    if url.endswith("/list"): return {"id": "practice-list"}
    if method == "PUT": return {"id": "practice-task", "status": {"status": (body or {}).get("status") or "open"}}
    return {"id": "practice-task", "url": "https://app.clickup.com/t/practice-task"}

hub.area("clickup", "ClickUp", "clickup", {
    "list_workspaces": {"gate": None, "run": run_teams, "describe": lambda p: "List the ClickUp workspaces MBang AI can use (read only)"},
    "list_lists": {"gate": None, "run": run_lists, "describe": lambda p: "List the ClickUp lists MBang AI can use (read only)"},
    "create_task": {"gate": "write", "run": run_task, "verify": verify_task, "describe": lambda p: f"Create ClickUp task '{p.get('name')}' in list {p.get('list_id')}"},
    "comment": {"gate": "write", "run": run_comment, "verify": verify_comment, "describe": lambda p: f"Comment on ClickUp task {p.get('task_id')}"},
    "update_task": {"gate": "write", "run": run_update, "verify": verify_update, "describe": lambda p: f"Update ClickUp task {p.get('task_id')}"},
    "create_list": {"gate": "write", "run": run_list, "verify": verify_list, "describe": lambda p: f"Create ClickUp list '{p.get('name')}'"},
}, practice, live_note="Works only in the workspaces you granted. Creating and updating things in your own account runs straight away; anything sent to other people waits for your approval.", test=_t)
