"""Instagram + Facebook Page: publish posts (FB /feed or /photos; IG /media container -> status FINISHED -> /media_publish),
read the DM inbox (/conversations, Messenger + Instagram) and reply (/messages, messaging_type RESPONSE, only inside Meta's 24-hour window).
Live posts and DM replies are one-tap approved. DM replies carry a short AI-assistance note.
Needs a Page access token (pages_manage_posts, pages_read_engagement, pages_messaging; instagram_basic, instagram_content_publish,
instagram_manage_messages) and the Page id; the IG professional account id is read from the Page."""
from .. import plurals as _pl
import json, re, time, uuid
from .. import connections, exec_hub as hub

G = "https://graph.facebook.com/" + connections.GRAPH_VERSION
F = connections.F
DM_NOTE = "\n\n(Sent with help from an AI assistant.)"
WINDOW = 24 * 3600

def _t(c):
    h = hub.Http("social_meta", "live")
    j = g(h, c, "GET", c["page_id"], params={"fields": "id,name,instagram_business_account"})
    if str(j.get("id") or "") != str(c["page_id"]):
        return False, "Meta did not return the selected Page."
    ig = (j.get("instagram_business_account") or {}).get("id")
    if c.get("ig_user_id") and str(ig or "") != str(c["ig_user_id"]):
        return False, "The Instagram account is not linked to this Page. Check the Page and Instagram account IDs."
    return True, f"Page '{j.get('name')}' reachable" + (f", Instagram account {ig} linked" if ig else ", no Instagram account linked")

connections.CONN.setdefault("social_meta", dict(
    label="Instagram + Facebook Page (posts and DMs)", rows=[], login="Facebook Page admin (with the Instagram professional account linked to the Page)",
    how="In Meta for Developers, add Facebook Login for Business to your app, request pages_manage_posts, pages_read_engagement, pages_messaging, "
        "instagram_basic, instagram_content_publish and instagram_manage_messages, then generate a long-lived Page access token for your Page. "
        "Page id is under Page > About. Instagram must be a Business/Creator account linked to that Page. Every post and DM reply still waits for your tap.",
    fields=[F("page_access_token", "Page access token"), F("page_id", "Facebook Page id", False), F("ig_user_id", "Instagram account id (optional, read from the Page)", False, False)],
    test=_t))

def g(h, c, method, path, params=None, body=None):
    live = h.mode == "live"; p = dict(params or {})
    get = method == "GET"
    token = c.get("page_access_token") or ""
    headers = {"Authorization": f"Bearer {token}"} if live and get else None
    try: return h.req(method, f"{G}/{path}", headers=headers, params=p if get else None, data=None if get else {**(body or {}), **({"access_token": token} if live else {})}) or {}
    except hub.ExError as e:
        if e.code == 400 and re.search(r"access token|session has expired|OAuth", str(e), re.I):
            raise hub.ExError("Meta rejected the Page token (expired or revoked).", "Generate a new long-lived Page token and paste it on the Instagram + Facebook card.", "auth", 190)
        if e.code == 400 and re.search(r"outside of allowed window|24 ?hour", str(e), re.I):
            raise hub.ExError("That person last messaged more than 24 hours ago, so Meta won't allow a reply now.", "Reply from the Inbox app with a human agent tag, or wait for them to message again.", "window", 10)
        raise

def _page(ctx): return ctx["conn"].get("page_id") if ctx["mode"] == "live" else "100000000000001"
def _ig(h, ctx):
    if ctx["mode"] != "live": return "17840000000000001"
    c = ctx["conn"]
    if c.get("ig_user_id"): return c["ig_user_id"]
    ig = (g(h, c, "GET", c["page_id"], params={"fields": "instagram_business_account"}).get("instagram_business_account") or {}).get("id")
    if not ig: raise hub.ExError("No Instagram professional account is linked to this Page.", "Link it in Meta Business Suite > Settings > Linked accounts.", "setup")
    return ig

def validate_post(p):
    errs = []; net = p.get("network") or "facebook"; text = str(p.get("caption") or p.get("message") or "").strip()
    if net not in ("facebook", "instagram"): errs.append("Network must be facebook or instagram.")
    if not text: errs.append("Add the post text.")
    if net == "instagram":
        if not str(p.get("image_url", "")).startswith("https://"): errs.append("Instagram posts need a photo: give an https link to a JPEG.")
        if len(text) > 2200: errs.append("Instagram captions max out at 2,200 characters.")
        if len(re.findall(r"#\w+", text)) > 30: errs.append("Instagram allows at most 30 hashtags.")
    if re.search(r"\b(?:guarantee\w*|get rich|risk[- ]free|only \d+ (?:spots|places) left)\b", text, re.I): errs.append("Remove guarantees, 'risk-free' or scarcity wording.")
    if p.get("link") and not str(p["link"]).startswith("https://"): errs.append("Links must be https://.")
    return errs

def run_post(h, p, ctx):
    errs = validate_post(p)
    if errs: raise hub.ExError(" ".join(errs), "Fix it and ask again.", "invalid")
    c = ctx["conn"]; text = (p.get("caption") or p.get("message")).strip()
    sched = {"published": "false", "scheduled_publish_time": int(p["publish_at"])} if p.get("publish_at") else {}
    if p.get("network", "facebook") == "facebook":
        if p.get("image_url"): j = g(h, c, "POST", f"{_page(ctx)}/photos", body={"url": p["image_url"], "caption": text, **sched})
        else: j = g(h, c, "POST", f"{_page(ctx)}/feed", body={"message": text, **({"link": p["link"]} if p.get("link") else {}), **sched})
        return {"network": "facebook", "post_id": j.get("post_id") or j.get("id"), "scheduled_for": p.get("publish_at")}
    ig = _ig(h, ctx)
    cid = g(h, c, "POST", f"{ig}/media", body={"image_url": p["image_url"], "caption": text}).get("id")
    for i in range(6):
        st = g(h, c, "GET", cid, params={"fields": "status_code"}).get("status_code")
        if st == "FINISHED": break
        if st == "ERROR": raise hub.ExError("Instagram couldn't process that image.", "Use a JPEG under 8MB, 4:5 to 1.91:1, on a public https link.", "invalid")
        hub.SLEEP(2)
    else: raise hub.ExError("Instagram is still processing the image.", "Try again in a minute; nothing was published.", "provider", retry=True)
    mid = g(h, c, "POST", f"{ig}/media_publish", body={"creation_id": cid}).get("id")
    return {"network": "instagram", "media_id": mid}

def verify_post(h, p, res, ctx):
    """Phase H: read the post back from Meta before chat says it was published (or scheduled). One GET by the id Meta returned.
    A Page post id is '<page>_<post>' and has a permalink; a photo id alone is only checked for being there."""
    ig = res.get("network") == "instagram"; oid = str(res.get("media_id" if ig else "post_id") or "")
    fields = "id,permalink" if ig else ("id,permalink_url" if "_" in oid else "id")
    j = g(h, ctx["conn"], "GET", oid, params={"fields": fields}) if oid else {}
    if not oid or str(j.get("id") or "").split("_")[-1] != oid.split("_")[-1]:
        raise hub.ExError(f"{'Instagram' if ig else 'Facebook'} doesn't show that post.", "Check the account before posting it again.", "not_found")
    return {"link": j.get("permalink") or j.get("permalink_url")}

def check_inbox(h, ctx):
    """Check both inbox permissions without collecting messages or sending a test DM."""
    c = ctx["conn"]
    page = g(h, c, "GET", _page(ctx), params={"fields": "id,instagram_business_account"})
    linked = str((page.get("instagram_business_account") or {}).get("id") or "")
    if str(page.get("id") or "") != str(_page(ctx)) or (c.get("ig_user_id") and str(c["ig_user_id"]) != linked):
        raise ValueError("Page link changed")
    result = {}
    for platform in ("messenger", "instagram"):
        if platform == "instagram" and not linked:
            result[platform] = "unlinked"
            continue
        try:
            data = g(h, c, "GET", f"{_page(ctx)}/conversations",
                     params={"platform": platform, "fields": "id", "limit": 1})
            result[platform] = "readable" if isinstance(data.get("data"), list) else "unverified"
        except hub.ExError as exc:
            result[platform] = "reconnect" if exc.kind == "auth" else "unverified"
    return result


def run_inbox(h, p, ctx, *, context=False):
    from .. import dm_setter
    out = []
    own = {str(_page(ctx))}
    if ctx.get("conn",{}).get("ig_user_id"): own.add(str(ctx["conn"]["ig_user_id"]))
    for plat in ("messenger", "instagram"):
        if plat=="instagram" and ctx["mode"]=="live" and not ctx["conn"].get("ig_user_id"):
            page=g(h,ctx["conn"],"GET",_page(ctx),params={"fields":"instagram_business_account"})
            linked=(page.get("instagram_business_account") or {}).get("id")
            if not linked: continue
            own.add(str(linked))
        j = g(h, ctx["conn"], "GET", f"{_page(ctx)}/conversations", params={"platform": plat, "fields": "participants,updated_time,messages.limit(5){id,message,from,created_time}", "limit": 25})
        if not isinstance(j.get("data"), list):
            raise hub.ExError("The inbox could not be checked.", "Check your Page permissions and reconnect.", "provider")
        for cv in j["data"]:
            m = ((cv.get("messages") or {}).get("data") or [{}])[0]; frm = m.get("from") or {}
            if str(frm.get("id")) in own or not frm.get("id"): continue           # we spoke last: nothing to answer
            if any(o["recipient_id"] == frm.get("id") and
                   (o["platform"] == plat or not m.get("id") or m.get("id") == o["message_id"]) for o in out): continue
            ts = _ts(m.get("created_time"))
            out.append({"platform": plat, "recipient_id": frm.get("id"), "name": frm.get("name") or frm.get("username") or "?", "last_message": (m.get("message") or "")[:300],
                        "last_user_at": ts, "message_id": m.get("id"), "can_reply": 0 <= time.time() - ts < WINDOW})
            # Inspect complete visitor messages before clipping the model context.
            # A later short follow-up must not erase a request for a person.
            handoff_at = 0
            stopped = False
            for item in reversed(cv["messages"]["data"][:5]):
                speaker = str((item.get("from") or {}).get("id") or "")
                if speaker in own:
                    handoff_at = 0
                elif speaker == str(frm["id"]):
                    raw = str(item.get("message") or "")
                    if dm_setter.STOP.search(raw):
                        stopped = True
                    if dm_setter.HUMAN.search(raw):
                        handoff_at = _ts(item.get("created_time")) or ts
            if stopped: out[-1]["_opted_out"] = True
            if handoff_at: out[-1]["_handoff_at"] = handoff_at
            if context:
                history=[]
                for item in reversed((cv["messages"].get("data") or [])[:5]):
                    sender=str((item.get("from") or {}).get("id") or "")
                    if sender not in own and sender!=str(frm["id"]): continue
                    history.append({"speaker":"team" if sender in own else "visitor","message":str(item.get("message") or "")[:300]})
                out[-1]["_context"]=history
    return {"unanswered": out}

def _ts(s):
    try:
        import datetime as dt; return dt.datetime.strptime(s, "%Y-%m-%dT%H:%M:%S%z").timestamp()
    except Exception: return 0.0

def run_reply(h, p, ctx):
    from .. import action_safety, dm_setter
    done, skipped = [], []
    live = ctx["mode"]=="live"
    verified = {}
    if live:
        for row in run_inbox(h,{},ctx,context=True)["unanswered"]:
            verified[(row["platform"],str(row["recipient_id"]))]=row
    for r in p.get("replies") or []:
        name=r.get("name")
        try: last = float(r.get("last_user_at") or 0)
        except (TypeError, ValueError, OverflowError): last = 0
        if not 0 <= time.time() - last < WINDOW:
            skipped.append({"name":name,"why":"outside Meta's 24-hour reply window"}); continue
        text=str(r.get("text") or "").strip()
        if not text: skipped.append({"name":name,"why":"empty reply"}); continue
        if r.get("platform")=="instagram" and (len(text+DM_NOTE)>=1000 or len((text+DM_NOTE).encode())>1000):
            skipped.append({"name":name,"why":"Shorten the reply to fit Instagram’s 1,000 byte limit including the disclosure."}); continue
        if r.get("platform") == "messenger" and len(text + DM_NOTE) > 2000:
            skipped.append({"name": name, "why": "Shorten the Messenger reply to fit 2,000 characters including the disclosure."}); continue
        recipient=str(r.get("recipient_id") or "")
        current=verified.get((r.get("platform"),recipient))
        if live:
            if not dm_setter.can_reply(r,current,ctx):
                skipped.append({"name":name,"why":"Conversation changed, opted out or taken over. Review the inbox."}); continue
            key="dm-response:"+dm_setter._key(current,ctx)+":"+dm_setter.event(current)
            if not action_safety.once(key,"social_meta"):
                skipped.append({"name":name,"why":"Already attempted. Check the inbox before another reply."}); continue
        j=g(h,ctx["conn"],"POST",f"{_page(ctx)}/messages",body={
           "recipient":json.dumps({"id":recipient}),"messaging_type":"RESPONSE",
           "message":json.dumps({"text":text+DM_NOTE})})
        if not j.get("message_id"):
            raise hub.ExError("No message receipt returned.","Check your inbox before trying again.","unknown")
        done.append({"name":name,"message_id":j["message_id"]})
    return {"sent":len(done),"skipped":skipped,"replies":done}

def practice(method, url, body):
    if url.endswith("/conversations"):
        now = time.strftime("%Y-%m-%dT%H:%M:%S+0000", time.gmtime(time.time() - 3600)); old = time.strftime("%Y-%m-%dT%H:%M:%S+0000", time.gmtime(time.time() - 3 * 86400))
        return {"data": [{"id": "t1", "messages": {"data": [{"message": "Hi, what time is the Saturday class?", "from": {"id": "9001", "name": "Demo: Sam"}, "created_time": now}]}},
                         {"id": "t2", "messages": {"data": [{"message": "Do you do gift vouchers?", "from": {"id": "9002", "name": "Demo: Jo"}, "created_time": old}]}}]}
    if url.endswith("/media"): return {"id": f"c{uuid.uuid4().hex[:8]}"}
    if method == "GET": return {"status_code": "FINISHED"}
    if url.endswith("/messages"): return {"recipient_id": "x", "message_id": f"m_{uuid.uuid4().hex[:8]}"}
    if url.endswith("/media_publish"): return {"id": f"ig_{uuid.uuid4().hex[:8]}"}
    return {"id": f"p_{uuid.uuid4().hex[:8]}", "post_id": f"100000000000001_{uuid.uuid4().hex[:8]}"}

hub.area("social_meta", "Instagram + Facebook", "social_meta", {
    "post": {"gate": "post", "run": run_post, "verify": verify_post, "describe": lambda p: f"Publish to {p.get('network', 'facebook').title()}: \"{str(p.get('caption') or p.get('message') or '')[:80]}\"" + (" (scheduled)" if p.get("publish_at") else "")},
    "inbox": {"gate": None, "run": run_inbox,"describe": lambda p: "Read unanswered Messenger + Instagram DMs"},
    "reply": {"gate": "send", "always_ask": True, "run": run_reply, "no_verify": "One approval can send several replies, and Meta has no single read that shows them all; each would need its own lookup by message id.", "describe": lambda p: f"Reply to {_pl.n(len(p.get('replies', [])), 'DM')}: " + "; ".join(f"{r.get('name')}: \"{str(r.get('text'))[:60]}\"" for r in p.get('replies', [])[:3])},
}, practice, live_note="Meta has no posting sandbox: use a test Page you own first. Practice mode publishes nothing.", test=_t)

# ------------------------------------------------------------------ chat
def chat(X):
    import json
    NET = r"(?:instagram|insta|ig|facebook|fb)"
    R_POST = re.compile(r"\b(?:post|publish|share|put)\b[^.?!\n]{0,40}\b(?:on|to)\s+(?:my |our |the )?" + NET + r"\b", re.I)
    R_INBOX = re.compile(r"\b(?:check|read|show|any|what)\b[^.?!\n]{0,25}\b(?:dms?|messages|inbox)\b", re.I)
    R_REPLY = re.compile(r"\b(?:reply|respond|answer)\b[^.?!\n]{0,25}\b(?:dms?|messages|inbox)\b", re.I)
    SOCIAL = re.compile(r"\b(?:instagram|insta|ig|facebook|fb|dms?|messenger)\b", re.I)
    # E1 (live c0c8e26a): "Write me a short client success story I can post on Instagram" went to the publish tool ("Instagram posts need
    # a photo") and was charged. A request to WRITE / draft copy is a coach job; only "post this to instagram: ..." publishes.
    WRITE = re.compile(r"^\s*(?:(?:hey|hi),?\s+)?(?:(?:can|could|would|will) you\s+|please\s+|pls\s+|i (?:need|want|'d like)(?: you)?(?: to)?\s+|let's\s+)*"
                       r"(?:write|re-?write|draft|compose|create|craft|come up with|give me|make me|generate|brainstorm|suggest|think up|help me)\b"
                       r"|\b(?:write|draft|compose|craft)\s+(?:me\s+|us\s+)?(?:a|an|some|\d+|the|my)\b", re.I)
    def is_write(t):
        t = t or ""
        return bool(WRITE.search(t)) and "https://" not in t and not re.search(r"\b(?:post|publish|share)\s+(?:this|it|that)\b|:\s*\S", t, re.I)

    def _llm(sys, user, default):
        try:
            from .. import llm
            if llm.available():
                r = llm.chat(sys, user, json_mode=True, max_tokens=700); r = r[0] if isinstance(r, tuple) else r
                return json.loads(r) if isinstance(r, str) else r
        except Exception: pass
        return default

    def t_post(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Posting"): return {"tool": "social_post", "final": True}
        t = turn.user_text
        if (re.search(r"^\s*(?:what|which|how|any|give me)\b|\b(?:ideas?|what (?:should|can|to) (?:i |we )?post)\b", t, re.I)
                and not re.search(r"https://", t) and ":" not in t) or is_write(t):   # a content question / write request the planner sent here: answer it, don't demand a photo
            return X.agent.t_coach(turn, sid, {"question": t}, user) if hasattr(X, "agent") else {"tool": "social_post", "final": True}
        net = "instagram" if re.search(r"\b(?:instagram|insta|ig)\b", t, re.I) else "facebook"
        img = (re.findall(r"https://\S+\.(?:jpe?g|png)\b\S*", t, re.I) or [None])[0]
        given = t.split(":", 1)[1].strip() if ":" in t.split("https://")[0] else ""
        given = re.sub(r"https://\S+", "", given).strip()
        if not given:
            p0 = X._profile(user); given = _llm("Write one honest social post caption as JSON {caption}. No income claims, guarantees, urgency or scarcity. Max 3 hashtags.",
                                               json.dumps({"business": p0.get("business_name"), "request": t[:300]}), {}).get("caption") or ""
        p = {"network": net, "caption": given, **({"image_url": img} if img else {})}
        errs = validate_post(p)
        if errs:
            turn.step(sid, label="Post needs a fix first", status="blocked", detail=errs[0])
            turn.say(" ".join(errs) + " e.g. 'post to instagram: Saturday class is back at 10am https://…/photo.jpg'"); return {"tool": "social_post", "final": True}
        a = X.propose_and_report(turn, sid, user, "social_meta", "post", p, f"{net.title()} post", lambda a: f"Posted under your standing permission. {X.mode_line('social_meta')}")
        return {"tool": "social_post", "status": a["status"], "final": True}

    def _inbox(turn, sid, user):
        a = hub.propose("social_meta", "inbox", {}, user, turn.tid)
        if a["status"] != "done": turn.say((a.get("error") or {}).get("message") or "Couldn't read the inbox."); return None
        rows = a["result"]["unanswered"]
        X.table_card(turn, "social_meta", "Unanswered DMs", [["from", "From"], ["where", "Where"], ["message", "Message"], ["can_reply", "Can reply"]],
                     [{"from": r["name"], "where": r["platform"], "message": r["last_message"], "can_reply": "yes" if r["can_reply"] else "no (over 24h)"} for r in rows], X.mode_line("social_meta"))
        return rows

    def t_inbox(turn, sid, c, user):
        rows = _inbox(turn, sid, user)
        if rows is None: return {"tool": "social_inbox", "final": True}
        turn.step(sid, label=f"{_pl.n(len(rows), 'unanswered DM')}", status="done")
        turn.say(f"{len(rows)} unanswered. Say 'reply to my DMs' and I'll draft answers for you to approve. {X.mode_line('social_meta')}" if rows else "No unanswered DMs.")
        return {"tool": "social_inbox", "final": True}

    def t_reply(turn, sid, c, user):
        if not X._owner_or_coach(turn, sid, user, "Replying to DMs"): return {"tool": "social_reply", "final": True}
        from .. import dm_setter
        inbox = _inbox(turn, sid, user)
        if inbox is None: return {"tool": "social_reply", "final": True}
        ctx = hub.ctx_for("social_meta", hub.mode("social_meta"))
        rows = [r for r in inbox if dm_setter.can_reply(r, r, ctx)]
        if not rows: turn.say("Nothing I can reply to right now (none unanswered inside Meta's 24-hour window)."); return {"tool": "social_reply", "final": True}
        biz = X._profile(user).get("business_name") or "us"
        dr = _llm("For each DM write a short, friendly, honest reply as JSON {replies:[{id,text}]}. Never invent prices, times or facts you weren't given: offer to confirm instead.",
                  json.dumps({"business": biz, "dms": [{"id": r["recipient_id"], "message": r["last_message"]} for r in rows]}), {}).get("replies") or []
        by = {str(d.get("id")): d.get("text") for d in dr if isinstance(d, dict)}
        reps = [{**{k: r[k] for k in ("platform", "recipient_id", "name", "last_user_at", "message_id")},
                 **({"last_message":r["last_message"]} if not r.get("message_id") else {}),
                 "text": by.get(str(r["recipient_id"])) or f"Thanks for your message! I'll check and get back to you shortly. – {biz}"} for r in rows]
        a = X.propose_and_report(turn, sid, user, "social_meta", "reply", {"replies": reps}, "DM replies", lambda a: f"Replied under your standing permission. {X.mode_line('social_meta')}")
        return {"tool": "social_reply", "status": a["status"], "final": True}

    def _general_q(t):
        try:
            from .. import question_gate as _qg
            return _qg.general_question(t)
        except Exception: return False

    def fast(t, tid, user):
        go = lambda tool: ({"action": "tools", "say": "", "calls": [{"tool": tool}]}, "fast")
        if (R_POST.search(t) and not is_write(t) and not re.search(r"\b(?:schedule|every|next week|tomorrow at|ads?)\b", t, re.I)
                and not re.search(r"^\s*(?:what|which|how|why|when|should|any|give me|ideas?)\b|\b(?:ideas?|what (?:should|do|can|to)|should i)\b", t, re.I)):   # "what should I post on Instagram?" is a content question, not a publish
            return go("social_post")
        if SOCIAL.search(t) and R_REPLY.search(t): return go("social_reply")
        if SOCIAL.search(t) and R_INBOX.search(t) and not _general_q(t): return go("social_inbox")   # "what makes a good cold DM?" is a question, not "show my DMs"
    X.add_area_chat({"social_post": t_post, "social_inbox": t_inbox, "social_reply": t_reply}, "Instagram + Facebook", fast,
                    "- social_post: publish one Instagram/Facebook post now (one-tap). social_inbox: list unanswered IG/FB DMs. social_reply: draft replies to unanswered DMs for approval. args: none")
