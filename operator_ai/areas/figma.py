"""Figma through OAuth 2 + PKCE (oauth_connect PROV["figma"]; developers.figma.com/docs/rest-api, checked 10 Nov 2026).
Honest limit: Figma's REST API cannot draw or generate design content. It can read files, render (export) nodes as images, post
comments and attach dev resources (links) to nodes. Variables and file duplication are Enterprise-only and not requested.
  get_file          a file's name, pages and last edit (read)
  export_nodes      render nodes as PNG/JPG/SVG/PDF; Figma returns temporary image links (read)
  post_comment      comment on a file; collaborators are notified (send gate)
  add_dev_resource  attach a link (spec, ticket, code) to a node for developers (write gate)
Practice never calls out."""
import re
from .. import connections, exec_hub as hub

F = connections.F
API = "https://api.figma.com/v1"
FMTS = ("png", "jpg", "svg", "pdf")


def _H(ctx):
    if ctx["mode"] != "live": return {}
    token = str(ctx["conn"].get("token") or "")
    header = {"X-Figma-Token": token} if token.startswith("figd_") else {"Authorization": "Bearer " + token}
    return {**header, "Content-Type": "application/json"}


def _key(p):
    k = str(p.get("file_key") or "").strip()
    m = re.search(r"figma\.com/(?:file|design|board|proto)/([A-Za-z0-9]{10,40})", k)
    k = m.group(1) if m else k
    if not re.fullmatch(r"[A-Za-z0-9]{10,40}", k): raise hub.ExError("Give the Figma file link or file key.", "", "invalid")
    return k


def _nodes(p):
    ids = p.get("node_ids") or p.get("node_id") or []
    ids = [ids] if isinstance(ids, str) else list(ids)
    ids = [str(i).strip().replace("-", ":") for i in ids if str(i).strip()][:50]
    if not ids or not all(re.fullmatch(r"[0-9]+:[0-9]+(;[0-9]+:[0-9]+)*", i) for i in ids):
        raise hub.ExError("Give the node ids, like 12:34.", "It's in the link after node-id=.", "invalid")
    return ids


def _t(c):
    j = hub.Http("figma", "live").req("GET", f"{API}/me", headers=_H({"mode": "live", "conn": c})) or {}
    return (True, f"Figma account {j.get('handle') or j.get('email')} connected") if j.get("id") else (False, "Figma didn't confirm the account")


connections.CONN.setdefault("figma", dict(label="Figma", rows=[], login="Your Figma account",
    how="Press Connect and allow MBang AI in Figma.", fields=[F("token", "Access token (filled in by Connect)")], test=_t))


def run_file(h, p, ctx):
    j = h.req("GET", f"{API}/files/{_key(p)}", headers=_H(ctx), params={"depth": 1}) or {}
    pages = [{"id": c.get("id"), "name": c.get("name")} for c in ((j.get("document") or {}).get("children") or [])][:50]
    return {"name": j.get("name"), "last_modified": j.get("lastModified"), "pages": pages}


def run_export(h, p, ctx):
    fmt = str(p.get("format") or "png").lower()
    if fmt not in FMTS: raise hub.ExError(f"Format must be one of: {', '.join(FMTS)}.", "", "invalid")
    try: scale = min(4.0, max(0.01, float(p.get("scale") or 1)))
    except (TypeError, ValueError): scale = 1.0
    j = h.req("GET", f"{API}/images/{_key(p)}", headers=_H(ctx), params={"ids": ",".join(_nodes(p)), "format": fmt, "scale": scale}) or {}
    if j.get("err"): raise hub.ExError(f"Figma couldn't render that: {str(j['err'])[:160]}", "", "provider")
    return {"images": j.get("images") or {}, "format": fmt, "note": "Figma's image links expire after about 30 days."}


def run_comment(h, p, ctx):
    msg = str(p.get("message") or "").strip()
    if not msg: raise hub.ExError("Write the comment.", "", "invalid")
    body = {"message": msg[:5000]}
    if p.get("node_id"): body["client_meta"] = {"node_id": _nodes({"node_ids": [p["node_id"]]})[0], "node_offset": {"x": 0, "y": 0}}
    j = h.req("POST", f"{API}/files/{_key(p)}/comments", headers=_H(ctx), json_body=body) or {}
    return {"comment_id": j.get("id"), "file_key": _key(p)}


def run_dev(h, p, ctx):
    url = str(p.get("url") or "").strip()
    if not re.fullmatch(r"https://[^\s]{4,2000}", url): raise hub.ExError("Give an https link.", "", "invalid")
    res = {"name": str(p.get("name") or url)[:200], "url": url, "file_key": _key(p), "node_id": _nodes({"node_ids": [p.get("node_id") or ""]})[0]}
    j = h.req("POST", f"{API}/dev_resources", headers=_H(ctx), json_body={"dev_resources": [res]}) or {}
    made = j.get("links_created") or []
    if j.get("errors") and not made: raise hub.ExError(f"Figma refused: {str((j['errors'][0] or {}).get('error'))[:160]}", "", "provider")
    return {"dev_resource_id": (made[0] or {}).get("id") if made else None, "node_id": res["node_id"]}


def verify_comment(h, p, res, ctx):
    """Phase H: the file's comments must hold the new comment before chat says it was posted."""
    cid = str(res.get("comment_id") or "")
    j = h.req("GET", f"{API}/files/{_key(p)}/comments", headers=_H(ctx)) or {}
    if not cid or not any(str(c.get("id") or "") == cid for c in j.get("comments") or [] if isinstance(c, dict)):
        raise hub.ExError("Figma doesn't show that comment.", "Open the file and check its comments.", "not_found")
    return {}


def verify_dev(h, p, res, ctx):
    """Phase H: the node's dev resources must hold the new link before chat says it was attached."""
    rid = str(res.get("dev_resource_id") or "")
    j = h.req("GET", f"{API}/files/{_key(p)}/dev_resources", headers=_H(ctx), params={"node_ids": str(res.get("node_id") or "")}) or {}
    if not rid or not any(str(d.get("id") or "") == rid for d in j.get("dev_resources") or [] if isinstance(d, dict)):
        raise hub.ExError("Figma doesn't show that dev resource.", "Open the node in Dev Mode and check its links.", "not_found")
    return {}


def practice(method, url, body):
    if "/images/" in url: return {"images": {"1:2": "https://figma-alpha-api.s3.amazonaws.com/images/practice.png"}}
    if url.endswith("/comments"): return {"id": "9001"}
    if url.endswith("/dev_resources"): return {"links_created": [{"id": "dr-practice"}]}
    if "/files/" in url: return {"name": "Practice file", "lastModified": "2026-11-10T00:00:00Z", "document": {"children": [{"id": "0:1", "name": "Page 1"}]}}
    return {}


hub.area("figma", "Figma", "figma", {
    "get_file": {"gate": None, "run": run_file, "describe": lambda p: f"Read Figma file {p.get('file_key')} (read only)"},
    "export_nodes": {"gate": None, "run": run_export, "describe": lambda p: f"Export Figma nodes as {str(p.get('format') or 'png').upper()} (read only)"},
    "post_comment": {"gate": "send", "run": run_comment, "verify": verify_comment, "describe": lambda p: f"Comment on Figma file {p.get('file_key')}: {str(p.get('message') or '')[:80]}"},
    "add_dev_resource": {"gate": "write", "run": run_dev, "verify": verify_dev, "describe": lambda p: f"Attach {p.get('url')} to Figma node {p.get('node_id')}"},
}, practice, live_note="Figma's API can read, export, comment and attach dev links; it can't draw designs.", test=_t)
