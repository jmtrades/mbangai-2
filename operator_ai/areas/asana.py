"""Asana through OAuth (oauth_connect PROV["asana"], PKCE). Access tokens last an hour and refresh before use.
  list_workspaces  the workspaces this grant can see (read)
  create_task      add a task to a project or workspace (write gate)
  comment          comment on a task (write gate)
  update_task      change a task's name, notes, due date, assignee or completion (write gate)
  create_project   add a project to a workspace or team (write gate)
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

def run_update(h, p, ctx):
    d = {k: str(p[k]) for k in ("name", "notes", "due_on", "assignee") if p.get(k)}
    if "completed" in p: d["completed"] = bool(p["completed"])
    if not d: raise hub.ExError("Nothing to change on the task.", "Give a new name, notes, due date, assignee or completed.", "invalid")
    j = (h.req("PUT", f"{API}/tasks/{_gid(p.get('task_id'), 'task')}", headers=_H(ctx), json_body={"data": d}) or {}).get("data") or {}
    return {"task_id": j.get("gid"), "completed": j.get("completed")}

def verify_task(h, p, res, ctx):
    """Phase H: read the task back from Asana before chat says it was created."""
    tid = str(res.get("task_id") or "")
    j = (h.req("GET", f"{API}/tasks/{tid}", headers=_H(ctx), params={"opt_fields": "gid,permalink_url"}) or {}).get("data") or {}
    if str(j.get("gid") or "") != tid: raise hub.ExError("Asana doesn't show that task.", "Check the project.", "not_found")
    return {"link": j.get("permalink_url") or res.get("url")}

def verify_update(h, p, res, ctx):
    """Phase H: read the task back from Asana. A wrong or missing id is "not there"; the right task that does not show the new
    completion yet is only "not double-checked" (a rule may change it straight after the write)."""
    tid = str(res.get("task_id") or "")
    j = (h.req("GET", f"{API}/tasks/{tid}", headers=_H(ctx), params={"opt_fields": "gid,permalink_url,completed"}) or {}).get("data") or {}
    if str(j.get("gid") or "") != tid: raise hub.ExError("Asana doesn't show that task.", "Check the project.", "not_found")
    if "completed" in p and bool(j.get("completed")) != bool(p["completed"]):
        raise hub.ExError("Asana shows the task, but not with that change.", "Check the task in Asana.", "provider", retry=True)
    return {"link": j.get("permalink_url")}

def verify_project(h, p, res, ctx):
    """Phase H: read the project back from Asana before chat says it was created."""
    pid = str(res.get("project_id") or "")
    j = (h.req("GET", f"{API}/projects/{pid}", headers=_H(ctx), params={"opt_fields": "gid,permalink_url"}) or {}).get("data") or {}
    if str(j.get("gid") or "") != pid: raise hub.ExError("Asana doesn't show that project.", "Check the workspace.", "not_found")
    return {"link": j.get("permalink_url") or res.get("url")}

def run_project(h, p, ctx):
    name = str(p.get("name") or "").strip()
    if not name: raise hub.ExError("A project needs a name.", "Give the project a short name.", "invalid")
    d = {"name": name}
    if p.get("team_id"): d["team"] = _gid(p["team_id"], "team")
    if p.get("workspace_id"): d["workspace"] = _gid(p["workspace_id"], "workspace")
    if "team" not in d and "workspace" not in d: raise hub.ExError("Which Asana workspace?", "Give a workspace id (and a team id for organisations).", "invalid")
    if p.get("notes"): d["notes"] = str(p["notes"])
    j = (h.req("POST", f"{API}/projects", headers=_H(ctx), json_body={"data": d}) or {}).get("data") or {}
    return {"project_id": j.get("gid"), "url": j.get("permalink_url")}

def practice(method, url, body):
    if url.endswith("/users/me"): return {"data": {"gid": "1", "name": "Practice", "email": "practice@example.invalid"}}
    if url.endswith("/workspaces"): return {"data": [{"gid": "100", "name": "Practice workspace"}]}
    if url.endswith("/stories"): return {"data": {"gid": "200"}}
    if url.endswith("/projects"): return {"data": {"gid": "400", "permalink_url": "https://app.asana.com/0/400"}}
    if method == "PUT": return {"data": {"gid": "300", "completed": ((body or {}).get("data") or {}).get("completed", False)}}
    return {"data": {"gid": "300", "permalink_url": "https://app.asana.com/0/0/300"}}

hub.area("asana", "Asana", "asana", {
    "list_workspaces": {"gate": None, "run": run_ws, "describe": lambda p: "List the Asana workspaces MBang AI can use (read only)"},
    "create_task": {"gate": "write", "run": run_task, "verify": verify_task, "describe": lambda p: f"Create Asana task '{p.get('name')}'"},
    "comment": {"gate": "write", "run": run_comment, "no_verify": "Reading a comment back needs Asana's stories:read permission, which Connect does not ask for.", "describe": lambda p: f"Comment on Asana task {p.get('task_id')}"},
    "update_task": {"gate": "write", "run": run_update, "verify": verify_update, "describe": lambda p: f"Update Asana task {p.get('task_id')}"},
    "create_project": {"gate": "write", "run": run_project, "verify": verify_project, "describe": lambda p: f"Create Asana project '{p.get('name')}'"},
}, practice, live_note="Creating and updating things in your own account runs straight away; anything sent to other people waits for your approval.", test=_t)
