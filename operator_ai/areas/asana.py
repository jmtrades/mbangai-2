"""Asana through OAuth (oauth_connect PROV["asana"], PKCE). Access tokens last an hour and refresh before use.
  list_workspaces  the workspaces this grant can see (read)
  create_task      add a task to a project or workspace (write gate)
  comment          comment on a task (write gate)
Practice never calls Asana."""
from .. import connections, exec_hub as hub

F = connections.F
API = "https://app.asana.com/api/1.0"

def _H(ctx): return {"Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else {}

def _t(c):
    d = (hub.Http("asana", "live").req("GET", f"{API}/users/me", headers={"Authorization": f"Bearer {c['token']}"}) or {}).get("data") or {}
    return (True, f"Asana account {d.get('email') or d.get('name')} connected") if d.get("gid") else (False, "Asana didn't return your account")

connections.CONN.setdefault("asana", dict(label="Asana", rows=[], login="Your Asana account",
    how="Press Connect and allow MBang AI to work in Asana.", fields=[F("token", "Access token (filled in by Connect)")], test=_t))

def _gid(v, what):
    v = str(v or "").strip()
    if not v.isdigit(): raise hub.ExError(f"Missing or invalid Asana {what} id.", f"Asana ids are numbers (from the {what}'s URL).", "invalid")
    return v

def run_ws(h, p, ctx):
    j = h.req("GET", f"{API}/workspaces", headers=_H(ctx)) or {}
    return {"workspaces": [{"gid": w.get("gid"), "name": w.get("name")} for w in j.get("data") or []]}

def run_task(h, p, ctx):
    name = str(p.get("name") or "").strip()
    if not name: raise hub.ExError("A task needs a name.", "Give the task a short title.", "invalid")
    d = {"name": name}
    if p.get("project_id"): d["projects"] = [_gid(p["project_id"], "project")]
    elif p.get("workspace_id"): d["workspace"] = _gid(p["workspace_id"], "workspace")
    else: raise hub.ExError("Which Asana project?", "Give a project id (or a workspace id).", "invalid")
    if p.get("notes"): d["notes"] = str(p["notes"])
    if p.get("due_on"): d["due_on"] = str(p["due_on"])
    if p.get("assignee"): d["assignee"] = str(p["assignee"])
    j = (h.req("POST", f"{API}/tasks", headers=_H(ctx), json_body={"data": d}) or {}).get("data") or {}
    return {"task_id": j.get("gid"), "url": j.get("permalink_url")}

def run_comment(h, p, ctx):
    text = str(p.get("text") or "").strip()
    if not text: raise hub.ExError("The comment is empty.", "Write what to say on the task.", "invalid")
    j = (h.req("POST", f"{API}/tasks/{_gid(p.get('task_id'), 'task')}/stories", headers=_H(ctx), json_body={"data": {"text": text}}) or {}).get("data") or {}
    return {"comment_id": j.get("gid")}

def practice(method, url, body):
    if url.endswith("/users/me"): return {"data": {"gid": "1", "name": "Practice", "email": "practice@example.invalid"}}
    if url.endswith("/workspaces"): return {"data": [{"gid": "100", "name": "Practice workspace"}]}
    if url.endswith("/stories"): return {"data": {"gid": "200"}}
    return {"data": {"gid": "300", "permalink_url": "https://app.asana.com/0/0/300"}}

hub.area("asana", "Asana", "asana", {
    "list_workspaces": {"gate": None, "run": run_ws, "describe": lambda p: "List the Asana workspaces MBang AI can use (read only)"},
    "create_task": {"gate": "write", "run": run_task, "describe": lambda p: f"Create Asana task '{p.get('name')}'"},
    "comment": {"gate": "write", "run": run_comment, "describe": lambda p: f"Comment on Asana task {p.get('task_id')}"},
}, practice, live_note="Each write waits for your approval.", test=_t)
