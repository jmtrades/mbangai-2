"""Dropbox through OAuth (oauth_connect PROV["dropbox"], PKCE, offline). Access tokens last 4 hours and refresh before use.
  list_folder  list a folder (read)
  upload       save a text file (write gate; never overwrites: Dropbox renames on conflict)
  share_link   make a view-only shared link (write gate)
Practice never calls Dropbox."""
import json
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.dropboxapi.com/2"
CONTENT = "https://content.dropboxapi.com/2"

def _H(ctx): return {"Authorization": f"Bearer {ctx['conn'].get('token')}"} if ctx["mode"] == "live" else {}

def _t(c):
    j = hub.Http("dropbox", "live").req("POST", f"{API}/users/get_current_account", headers={"Authorization": f"Bearer {c['token']}"}) or {}
    return (True, f"Dropbox account {j.get('email')} connected") if j.get("account_id") else (False, "Dropbox didn't return your account")

connections.CONN.setdefault("dropbox", dict(label="Dropbox", rows=[], login="Your Dropbox account",
    how="Press Connect and allow MBang AI to use your Dropbox files.", fields=[F("token", "Access token (filled in by Connect)")], test=_t))

def _path(p, root_ok=False):
    v = str(p.get("path") or "").strip()
    if root_ok and v in ("", "/"): return ""
    if not v.startswith("/") or ".." in v.split("/"): raise hub.ExError("Give a Dropbox path that starts with '/'.", "For example /Clients/Sam/notes.txt (no '..').", "invalid")
    return v.rstrip("/")

def run_list(h, p, ctx):
    j = h.req("POST", f"{API}/files/list_folder", headers=_H(ctx), json_body={"path": _path(p, root_ok=True), "limit": 100}) or {}
    return {"entries": [{"name": e.get("name"), "path": e.get("path_display"), "type": e.get(".tag")} for e in j.get("entries") or []]}

def run_upload(h, p, ctx):
    path = _path(p); text = p.get("content")
    if not isinstance(text, str): raise hub.ExError("Nothing to upload.", "Give the file's text content.", "invalid")
    arg = {"path": path, "mode": "add", "autorename": True, "mute": False}
    hdr = {**_H(ctx), "Dropbox-API-Arg": json.dumps(arg), "Content-Type": "application/octet-stream"}
    j = h.req("POST", f"{CONTENT}/files/upload", headers=hdr, data=text.encode("utf-8")) or {}
    return {"path": j.get("path_display"), "id": j.get("id")}

def run_share(h, p, ctx):
    j = h.req("POST", f"{API}/sharing/create_shared_link_with_settings", headers=_H(ctx),
              json_body={"path": _path(p), "settings": {"requested_visibility": "public", "audience": "public", "access": "viewer"}}) or {}
    return {"url": j.get("url")}

def practice(method, url, body):
    if url.endswith("/get_current_account"): return {"account_id": "dbid:practice", "email": "practice@example.invalid"}
    if url.endswith("/list_folder"): return {"entries": [{".tag": "folder", "name": "Practice", "path_display": "/Practice"}]}
    if url.endswith("/upload"): return {"path_display": "/Practice/file.txt", "id": "id:practice"}
    return {"url": "https://www.dropbox.com/s/practice"}

_NO_READ = "Dropbox answers every lookup through a POST request, and the read-back check only ever sends GET."
hub.area("dropbox", "Dropbox", "dropbox", {
    "list_folder": {"gate": None, "run": run_list, "describe": lambda p: f"List Dropbox folder {p.get('path') or '/'} (read only)"},
    "upload": {"gate": "write", "run": run_upload, "no_verify": _NO_READ, "describe": lambda p: f"Save {p.get('path')} to Dropbox"},
    "share_link": {"gate": "write", "run": run_share, "no_verify": _NO_READ, "describe": lambda p: f"Make a view-only Dropbox link for {p.get('path')}"},
}, practice, live_note="Uploads never overwrite: Dropbox renames on conflict. Creating and updating things in your own account runs straight away; anything sent to other people waits for your approval.", test=_t)
