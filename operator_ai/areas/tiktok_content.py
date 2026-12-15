"""TikTok organic posting through Login Kit + Content Posting API (oauth_connect PROV["tiktok_content"]; separate from TikTok Ads).
Sandbox keys by default (OPERATOR_TIKTOK_CONTENT_MODE=sandbox): OPERATOR_TIKTOK_SANDBOX_CLIENT_KEY/_SECRET; production keys
(OPERATOR_TIKTOK_CONTENT_CLIENT_KEY/_SECRET) only when the mode is production. Production is NOT approved yet: until TikTok's app
review passes, Direct Post only allows SELF_ONLY (private) posts, and the card says so.
  list_videos      the member's recent videos (read)
  send_to_inbox    TikTok pulls a video from a link into the member's TikTok inbox as a draft to finish in the app (send gate)
  direct_post      publish a video straight to the profile, after reading the creator's allowed privacy levels (send gate)
  post_status      check a publish id (read)
Video links must be on a URL prefix verified in the TikTok app (PULL_FROM_URL). Practice never calls out."""
import re
from .. import connections, exec_hub as hub

F = connections.F
API = "https://open.tiktokapis.com/v2"


def _H(ctx):
    if ctx["mode"] != "live": return {}
    return {"Authorization": f"Bearer {ctx['conn'].get('token')}", "Content-Type": "application/json; charset=UTF-8"}


def _url(p):
    u = str(p.get("video_url") or "").strip()
    if not re.fullmatch(r"https://[^\s]{4,2000}", u): raise hub.ExError("Give a public https link to the video.", "It must be on a URL prefix verified in the TikTok app.", "invalid")
    return u


def _ok(j):
    e = (j or {}).get("error") or {}
    if isinstance(e, dict) and e.get("code") not in (None, "", "ok"):
        raise hub.ExError(f"TikTok refused: {str(e.get('message') or e.get('code'))[:200]}", "Check the video link and the app's approved scopes.", "provider")
    return (j or {}).get("data") or {}


def _t(c):
    j = hub.Http("tiktok_content", "live").req("GET", f"{API}/user/info/", headers={"Authorization": f"Bearer {c['token']}"}, params={"fields": "open_id,display_name"}) or {}
    u = ((j.get("data") or {}).get("user") or {})
    return (True, f"TikTok account {u.get('display_name') or u.get('open_id')} connected") if u.get("open_id") else (False, "TikTok didn't confirm the account")


connections.CONN.setdefault("tiktok_content", dict(label="TikTok posting", rows=[], login="Your TikTok account",
    how="Press Connect and allow MBang AI to post to your TikTok.",
    fields=[F("token", "Access token (filled in by Connect)"), F("open_id", "TikTok user id (filled in by Connect)", secret=False, required=False)], test=_t))


def run_list(h, p, ctx):
    j = h.req("POST", f"{API}/video/list/", headers=_H(ctx), params={"fields": "id,title,share_url,create_time"}, json_body={"max_count": 20}) or {}
    return {"videos": [{"id": v.get("id"), "title": v.get("title"), "link": v.get("share_url")} for v in (_ok(j).get("videos") or [])][:20]}


def run_inbox(h, p, ctx):
    j = h.req("POST", f"{API}/post/publish/inbox/video/init/", headers=_H(ctx), json_body={"source_info": {"source": "PULL_FROM_URL", "video_url": _url(p)}}) or {}
    return {"publish_id": _ok(j).get("publish_id"), "where": "TikTok inbox (finish and post in the app)"}


def run_direct(h, p, ctx):
    url = _url(p)
    info = _ok(h.req("POST", f"{API}/post/publish/creator_info/query/", headers=_H(ctx), json_body={}) or {})
    allowed = info.get("privacy_level_options") or ["SELF_ONLY"]
    want = str(p.get("privacy") or "SELF_ONLY").upper()
    if want not in allowed:
        raise hub.ExError(f"TikTok only allows {', '.join(allowed)} for this account right now.",
                          "Until MBang AI passes TikTok's app review, posts can only be private (SELF_ONLY).", "scope")
    post = {"title": str(p.get("caption") or "")[:2200], "privacy_level": want, "disable_comment": bool(p.get("disable_comment")),
            "disable_duet": bool(p.get("disable_duet")), "disable_stitch": bool(p.get("disable_stitch"))}
    j = h.req("POST", f"{API}/post/publish/video/init/", headers=_H(ctx), json_body={"post_info": post, "source_info": {"source": "PULL_FROM_URL", "video_url": url}}) or {}
    return {"publish_id": _ok(j).get("publish_id"), "privacy": want, "creator": info.get("creator_nickname")}


def run_status(h, p, ctx):
    pid = str(p.get("publish_id") or "").strip()
    if not re.fullmatch(r"[A-Za-z0-9_.~-]{6,100}", pid): raise hub.ExError("Give the publish id.", "", "invalid")
    d = _ok(h.req("POST", f"{API}/post/publish/status/fetch/", headers=_H(ctx), json_body={"publish_id": pid}) or {})
    return {"publish_id": pid, "status": d.get("status"), "reason": d.get("fail_reason") or None}


def practice(method, url, body):
    ok = {"error": {"code": "ok"}}
    if url.endswith("/video/list/"): return {"data": {"videos": [{"id": "7000", "title": "Practice", "share_url": "https://www.tiktok.com/@practice/video/7000"}]}, **ok}
    if url.endswith("/creator_info/query/"): return {"data": {"privacy_level_options": ["SELF_ONLY"], "creator_nickname": "practice"}, **ok}
    if url.endswith("/init/"): return {"data": {"publish_id": "v_pub_practice01"}, **ok}
    if url.endswith("/status/fetch/"): return {"data": {"status": "PUBLISH_COMPLETE"}, **ok}
    return ok


# Phase H: TikTok reports on a publish id only through post/publish/status/fetch/, which is a POST, so a read-back (GETs only) cannot be made.
NO_VERIFY = "TikTok only reports on a publish through a POST status request, and a read-back may only send GETs."
hub.area("tiktok_content", "TikTok posting", "tiktok_content", {
    "list_videos": {"gate": None, "run": run_list, "describe": lambda p: "Read your recent TikTok videos (read only)"},
    "send_to_inbox": {"gate": "send", "run": run_inbox, "no_verify": NO_VERIFY, "describe": lambda p: f"Send {p.get('video_url')} to your TikTok inbox as a draft"},
    "direct_post": {"gate": "send", "run": run_direct, "no_verify": NO_VERIFY, "describe": lambda p: f"Post to TikTok ({str(p.get('privacy') or 'SELF_ONLY').upper()}): {str(p.get('caption') or '')[:80]}"},
    "post_status": {"gate": None, "run": run_status,"describe": lambda p: f"Check TikTok post {p.get('publish_id')}"},
}, practice, live_note="Organic posting, not ads. Until TikTok approves the app, posts can only be private (SELF_ONLY).", test=_t)
