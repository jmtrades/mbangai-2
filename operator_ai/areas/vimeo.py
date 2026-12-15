"""Vimeo through OAuth (oauth_connect PROV["vimeo"], scopes public private edit upload delete interact). Vimeo access tokens
do not expire (no refresh token); disconnect revokes with DELETE /tokens.
  list_videos     the member's recent videos (read)
  upload_video    Vimeo pulls a video from a public https link; it starts PRIVATE (write gate)
  edit_video      change title / description (write gate)
  publish_video   make a video public (send gate: anyone can then watch it)
  create_folder   a folder (Vimeo "project") (write gate)
  delete_video    delete a video (change gate; Vimeo can't undo it)
Practice never calls out."""
import re
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.vimeo.com"
ACCEPT = "application/vnd.vimeo.*+json;version=3.4"


def _H(ctx):
    if ctx["mode"] != "live": return {}
    return {"Authorization": f"Bearer {ctx['conn'].get('token')}", "Accept": ACCEPT, "Content-Type": "application/json"}


def _vid(p):
    v = str(p.get("video_id") or "").strip()
    if not v.isdigit(): raise hub.ExError("Give the Vimeo video id (the number in its link).", "", "invalid")
    return v


def _t(c):
    j = hub.Http("vimeo", "live").req("GET", f"{API}/me", headers={"Authorization": f"Bearer {c['token']}", "Accept": ACCEPT}) or {}
    return (True, f"Vimeo account {j.get('name')} connected") if j.get("uri") else (False, "Vimeo didn't confirm the account")


connections.CONN.setdefault("vimeo", dict(label="Vimeo", rows=[], login="Your Vimeo account",
    how="Press Connect and allow MBang AI in Vimeo.", fields=[F("token", "Access token (filled in by Connect)")], test=_t))


def run_list(h, p, ctx):
    j = h.req("GET", f"{API}/me/videos", headers=_H(ctx), params={"per_page": 25, "fields": "uri,name,link,privacy.view,status"}) or {}
    return {"videos": [{"id": str(v.get("uri") or "").rsplit("/", 1)[-1], "name": v.get("name"), "link": v.get("link"),
                        "privacy": (v.get("privacy") or {}).get("view"), "status": v.get("status")} for v in (j.get("data") or [])][:25]}


def run_upload(h, p, ctx):
    link = str(p.get("url") or "").strip()
    if not re.fullmatch(r"https://[^\s]{4,2000}", link): raise hub.ExError("Give a public https link to the video file.", "", "invalid")
    body = {"upload": {"approach": "pull", "link": link}, "name": str(p.get("title") or "Untitled")[:128],
            "description": str(p.get("description") or "")[:5000], "privacy": {"view": "nobody"}}
    j = h.req("POST", f"{API}/me/videos", headers=_H(ctx), json_body=body) or {}
    return {"video_id": str(j.get("uri") or "").rsplit("/", 1)[-1] or None, "link": j.get("link"), "privacy": "nobody",
            "upload_status": (j.get("upload") or {}).get("status")}


def run_edit(h, p, ctx):
    body = {k: str(p[s])[:lim] for k, s, lim in (("name", "title", 128), ("description", "description", 5000)) if p.get(s) not in (None, "")}
    if not body: raise hub.ExError("Give a new title or description.", "", "invalid")
    vid = _vid(p); h.req("PATCH", f"{API}/videos/{vid}", headers=_H(ctx), json_body=body)
    return {"video_id": vid, **body}


def run_publish(h, p, ctx):
    vid = _vid(p); h.req("PATCH", f"{API}/videos/{vid}", headers=_H(ctx), json_body={"privacy": {"view": "anybody"}})
    return {"video_id": vid, "privacy": "anybody"}


def run_folder(h, p, ctx):
    name = str(p.get("name") or "").strip()
    if not name: raise hub.ExError("Give the folder a name.", "", "invalid")
    j = h.req("POST", f"{API}/me/projects", headers=_H(ctx), json_body={"name": name[:128]}) or {}
    return {"folder_id": str(j.get("uri") or "").rsplit("/", 1)[-1] or None, "name": name}


def run_delete(h, p, ctx):
    vid = _vid(p); h.req("DELETE", f"{API}/videos/{vid}", headers=_H(ctx)); return {"video_id": vid, "deleted": True}


def _tail(j): return str((j or {}).get("uri") or "").rsplit("/", 1)[-1]


def verify_video(h, p, res, ctx):
    """Phase H: read the video back from Vimeo. A wrong or missing id is "not there". For publish_video (its result says 'anybody') the
    right video that is not shown as public yet is only "not double-checked", never "not there"."""
    vid = str(res.get("video_id") or "")
    j = h.req("GET", f"{API}/videos/{vid}", headers=_H(ctx), params={"fields": "uri,link,privacy.view"}) or {}
    if not vid or _tail(j) != vid: raise hub.ExError("Vimeo doesn't show that video.", "Check your Vimeo library.", "not_found")
    if res.get("privacy") == "anybody" and (j.get("privacy") or {}).get("view") != "anybody":
        raise hub.ExError("Vimeo shows the video, but not as public.", "Check the video's privacy in Vimeo.", "provider", retry=True)
    return {"link": j.get("link") or res.get("link")}


def verify_folder(h, p, res, ctx):
    """Phase H: read the folder back from Vimeo before chat says it was created."""
    fid = str(res.get("folder_id") or "")
    j = h.req("GET", f"{API}/me/projects/{fid}", headers=_H(ctx), params={"fields": "uri,link"}) or {}
    if not fid or _tail(j) != fid: raise hub.ExError("Vimeo doesn't show that folder.", "Check your Vimeo library.", "not_found")
    return {"link": j.get("link")}


def practice(method, url, body):
    if url.endswith("/me/videos") and method == "GET": return {"data": [{"uri": "/videos/1001", "name": "Practice video", "privacy": {"view": "nobody"}, "status": "available"}]}
    if url.endswith("/me/videos"): return {"uri": "/videos/1001", "link": "https://vimeo.com/1001", "upload": {"status": "in_progress"}}
    if url.endswith("/me/projects"): return {"uri": "/users/1/projects/2002"}
    return {}


hub.area("vimeo", "Vimeo", "vimeo", {
    "list_videos": {"gate": None, "run": run_list, "describe": lambda p: "Read your Vimeo videos (read only)"},
    "upload_video": {"gate": "write", "run": run_upload, "verify": verify_video, "describe": lambda p: f"Upload \"{p.get('title') or 'Untitled'}\" to Vimeo as a private video"},
    "edit_video": {"gate": "write", "run": run_edit, "verify": verify_video, "describe": lambda p: f"Edit Vimeo video {p.get('video_id')}"},
    "publish_video": {"gate": "send", "run": run_publish, "verify": verify_video, "describe": lambda p: f"Make Vimeo video {p.get('video_id')} public"},
    "create_folder": {"gate": "write", "run": run_folder, "verify": verify_folder, "describe": lambda p: f"Create the Vimeo folder \"{p.get('name')}\""},
    "delete_video": {"gate": "change", "run": run_delete, "no_verify": "The video is deleted, so there is nothing left to read back.", "describe": lambda p: f"Delete Vimeo video {p.get('video_id')} (can't be undone)"},
}, practice, live_note="Uploads start private. Making a video public waits for your approval.", test=_t)
