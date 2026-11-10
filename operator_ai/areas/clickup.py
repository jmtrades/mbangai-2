"""ClickUp through OAuth (oauth_connect PROV["clickup"]). ClickUp tokens don't expire; the header is the raw token (no "Bearer").
  list_workspaces  the workspaces (teams) this grant can see (read)
  create_task      add a task to a list (write gate)
  comment          comment on a task (write gate)
Practice never calls ClickUp."""
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.clickup.com/api/v2"

def _H(ctx): return {"Authorization": str(ctx["conn"].get("token") or "")} if ctx["mode"] == "live" else {}

def _t(c):
    u = (hub.Http("clickup", "live").req("GET", f"{API}/user", headers={"Authorization": c["token"]}) or {}).get("user") or {}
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

def run_comment(h, p, ctx):
    text = str(p.get("text") or "").strip()
    if not text: raise hub.ExError("The comment is empty.", "Write what to say on the task.", "invalid")
    j = h.req("POST", f"{API}/task/{_id(p, 'task_id', 'task')}/comment", headers=_H(ctx), json_body={"comment_text": text, "notify_all": bool(p.get("notify_all"))}) or {}
    return {"comment_id": j.get("id")}

def practice(method, url, body):
    if url.endswith("/user"): return {"user": {"id": 1, "username": "practice", "email": "practice@example.invalid"}}
    if url.endswith("/team"): return {"teams": [{"id": "9000", "name": "Practice workspace"}]}
    if url.endswith("/comment"): return {"id": "practice-comment"}
    return {"id": "practice-task", "url": "https://app.clickup.com/t/practice-task"}

hub.area("clickup", "ClickUp", "clickup", {
    "list_workspaces": {"gate": None, "run": run_teams, "describe": lambda p: "List the ClickUp workspaces MBang AI can use (read only)"},
    "create_task": {"gate": "write", "run": run_task, "describe": lambda p: f"Create ClickUp task '{p.get('name')}' in list {p.get('list_id')}"},
    "comment": {"gate": "write", "run": run_comment, "describe": lambda p: f"Comment on ClickUp task {p.get('task_id')}"},
}, practice, live_note="Works only in the workspaces you granted. Each write waits for your approval.", test=_t)
