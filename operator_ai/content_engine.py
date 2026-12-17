"""Package 36: content calendar, repurposing and social publishing (teaching basis S25, sops/social_media_content.txt 12, 47-99, 100-142,
174-227: "every post is strategic", a few genuinely good clips beat ten weak ones, check the render AFTER rendering, articles exist before
their links are advertised, cadence the team can actually keep).

Pillars come from the member's CURRENT pipeline objections (recorded ones: objection tracker rows, call-review drills, anything the member
lists), the assets they actually own (hosted pages, saved deliverables, media they registered as theirs) and their stated tone of voice.
Repurposed items resolve to a real owned asset or they are BLOCKED (never "watched" or "rendered" from a text fixture: every clip draft
says a person must check the render). Cadence adapts to the member's hours/editor/long-form supply. Publishing is NOT done here: calendar
items are drafts in the approval queue; actual posting goes through areas/social_meta + areas/social_schedule, which stay gated and check
consent, the connection's generation and the cancel state before anything fires."""
from __future__ import annotations
from . import plurals as _pl
import datetime as dt, json, re, secrets, time
from zoneinfo import ZoneInfo
from . import db

Z = ZoneInfo("Europe/London")
TEACHING_BASIS = "S25"
ASSET_KINDS = ("video", "audio", "image", "article", "page", "deliverable")
RIGHTS_OK = ("owned", "licensed")
FORMATS_LIGHT = ["Text post", "Single image", "Carousel"]
FORMATS_CLIPS = ["Clip (30-60s)", "Clip (1-3 min)", "Preview clip"]
NO_MEDIA_NETS = ("facebook", "linkedin")

# ------------------------------------------------------------------ owned assets (member-registered media + what the app built for them)
def _init():
    db.x("""CREATE TABLE IF NOT EXISTS content_assets(id INTEGER PRIMARY KEY AUTOINCREMENT, owner TEXT, kind TEXT, title TEXT, ref TEXT, rights TEXT,
            rights_evidence TEXT, duration_s REAL, created REAL)""")

def _owner(user): return user["username"] if isinstance(user, dict) else str(user or "owner")
def _s(v, n=120): return re.sub(r"\s+", " ", str(v or "")).strip()[:n]

def register_asset(user, kind, title, ref, rights="owned", rights_evidence="", duration_s=None):
    """A piece of media the member says is theirs (a recorded talk, a podcast episode, a photo set). Rights are the member's statement;
    anything not owned/licensed is refused, and an unknown-rights asset is never repurposed."""
    _init()
    if kind not in ASSET_KINDS: raise ValueError(f"kind must be one of {ASSET_KINDS}")
    if rights not in RIGHTS_OK: raise ValueError("Only media you own or have a licence for can be repurposed. Rights: owned | licensed.")
    if rights == "licensed" and len(_s(rights_evidence, 200)) < 6: raise ValueError("Licensed media needs a note of the licence (who granted it, when).")
    title, ref = _s(title, 120), _s(ref, 500)
    if not title or not ref: raise ValueError("An asset needs a title and a file path or https link.")
    aid = db.x("INSERT INTO content_assets(owner,kind,title,ref,rights,rights_evidence,duration_s,created) VALUES(?,?,?,?,?,?,?,?)",
               (_owner(user), kind, title, ref, rights, _s(rights_evidence, 200), float(duration_s) if duration_s else None, time.time()))
    return {"id": f"media:{aid}", "kind": kind, "title": title, "ref": ref, "rights": rights, "duration_s": duration_s, "inspected": False}

def revoke_asset(user, asset_id, reason):
    """A withdrawn licence or a change of mind. The asset stays on record as revoked, so every later draft from it stops; pending drafts naming it are withdrawn."""
    _init(); why = _s(reason, 200)
    if not why: raise ValueError("Say why the rights ended.")
    m = re.fullmatch(r"media:(\d+)", str(asset_id))
    if not m: raise ValueError("Only registered media can be revoked.")
    r = db.q("SELECT * FROM content_assets WHERE id=? AND owner=?", (int(m.group(1)), _owner(user)), one=True)
    if not r: raise KeyError("asset not found")
    db.x("UPDATE content_assets SET rights='revoked', rights_evidence=? WHERE id=?", (f"revoked {int(time.time())}: {why}", r["id"]))
    pending = 0
    for q in db.q("SELECT id FROM queue WHERE status='pending' AND meta LIKE ?", (f'%"{asset_id}"%',)):
        db.decide(q["id"], "rejected", by=_owner(user), note="media rights revoked"); pending += 1
    db.audit(_owner(user), "content_asset_revoked", str(asset_id), why[:200])
    return {"id": asset_id, "rights": "revoked", "pending_drafts_withdrawn": pending}

def owned_assets(user, extra=None):
    """Everything the member can legitimately repurpose: registered media, the hosted pages this app built for them, saved deliverables."""
    _init(); out = []
    for r in db.q("SELECT * FROM content_assets WHERE owner=? ORDER BY id DESC LIMIT 100", (_owner(user),)):
        out.append({"id": f"media:{r['id']}", "kind": r["kind"], "title": r["title"], "ref": r["ref"], "rights": r["rights"], "duration_s": r["duration_s"], "inspected": False})
    try:
        from . import sites
        for s in sites.mine(user) if isinstance(user, dict) else []:
            out.append({"id": f"site:{s['slug']}", "kind": "page", "title": s["title"], "ref": s["url"], "rights": "owned", "site_kind": s.get("kind")})
    except Exception: pass
    try:
        from . import mbang
        for d in mbang.deliverables(_owner(user), limit=30):
            if d.get("skill") == "content": continue   # a calendar is not source material for the next calendar
            out.append({"id": f"deliv:{d['id']}", "kind": "deliverable", "title": d["title"], "ref": f"/api/mbang/deliverables/{d['id']}", "rights": "owned"})
    except Exception: pass
    for a in extra or []:
        if isinstance(a, dict) and a.get("id") and a.get("title"): out.append({"rights": "owned", "inspected": False, **a})
    seen, uniq = set(), []
    for a in out:
        if a["id"] in seen: continue
        seen.add(a["id"]); uniq.append(a)
    return uniq

def find_asset(assets, aid):
    for a in assets or []:
        if a.get("id") == aid: return a
    return None

# ------------------------------------------------------------------ recorded objections (real ones only, each with a source)
OBJ_COLS = ("objection", "exact_words", "said", "text")

def collect_objections(user, extra=None, limit=6):
    out, seen = [], set()
    def add(text, src):
        t = _s(text, 160)
        if not t or t.lower() in seen or t.lower() in ("other", "none", "n/a"): return
        seen.add(t.lower()); out.append({"text": t, "source": src})
    for o in extra or []:
        add(o["text"] if isinstance(o, dict) else o, (o.get("source") if isinstance(o, dict) else None) or "member: listed objection")
    try:
        from . import sites
        for s in sites.mine(user) if isinstance(user, dict) else []:
            if s.get("kind") != "tool" or "objection" not in (s.get("title") or "").lower(): continue
            f = sites.root() / s["slug"] / "submissions.jsonl"
            if not f.exists(): continue
            for ln in f.read_text().splitlines()[-200:]:
                try: row = json.loads(ln)
                except Exception: continue
                row = row.get("data") if isinstance(row.get("data"), dict) else row
                words = row.get("exact_words") or ""
                add(words or row.get("objection"), "objection tracker: " + (f"'{_s(row.get('objection'), 40)}'" if row.get("objection") and words else "row"))
    except Exception: pass
    try:
        # addendum-1 item 8: only objections from THIS member's own real call reviews. The old query read every drill in the
        # database (practice calls, other people's reviews), so test objections turned up in a member's calendar.
        if db.q("SELECT name FROM sqlite_master WHERE name='drills'") and db.q("SELECT name FROM sqlite_master WHERE name='calls'"):
            who = _owner(user); staff = isinstance(user, dict) and user.get("role") in ("owner", "coach")
            sql = ("SELECT d.objection objection, COUNT(DISTINCT d.call_id) n FROM drills d JOIN calls c ON c.id=d.call_id WHERE "
                   + ("1=1" if db.is_demo_db() else "COALESCE(c.demo,1)=0") + ("" if staff else " AND (c.reviewed_by=? OR c.rep=?)")
                   + " GROUP BY d.objection ORDER BY n DESC LIMIT 5")
            for r in db.q(sql, () if staff else (who, who)):
                add({"think": "I need to think about it", "price": "It's too expensive right now", "partner": "I need to ask my partner", "time": "I don't have the time",
                     "trust": "How do I know this works?"}.get(r["objection"], r["objection"]), f"call reviews: {_pl.n(r['n'], 'call')}")
    except Exception: pass
    return out[:limit]

# ------------------------------------------------------------------ pillars tied to objections, assets and voice
def objection_why(source):
    """The member-facing reason for an objection pillar (addendum-1 item 8: the calendar showed the raw record label,
    'recorded objection (call reviews: 3 call(s))'). `source` stays on the objection as the internal record of where it came from."""
    src = str(source or "")
    m = re.match(r"call reviews: (\d+)", src)
    if m:
        n = int(m.group(1))
        return "a buyer raised this on one of your sales calls" if n == 1 else f"buyers raised this on {n} of your sales calls"
    if src.startswith("objection tracker"): return "it is logged in your objection tracker"
    return "you told me your buyers say this"

def voice_of(prof):
    tone = _s((prof or {}).get("tone") or (prof or {}).get("voice"), 80)
    return tone or "plain, direct, first person"

def pillars_for(prof, objections, assets, limit=6):
    """Each pillar says WHY it exists (the objection it answers, the asset it shows, the invite it makes). No generic filler pillar is
    added while a real objection or asset is still unused."""
    prof = prof or {}; offer = _s(prof.get("offer"), 90) or "the offer"; who = _s(prof.get("avatar"), 70) or "the people you help"
    out = []
    for o in objections or []:
        out.append({"key": "objection", "label": f"Answer: \"{o['text']}\"", "why": objection_why(o.get("source")), "objection": o["text"], "asset": None})
    media = [a for a in assets or [] if a.get("kind") in ("video", "audio")]
    for a in media[:2]:
        out.append({"key": "repurpose", "label": f"Clips from: {a['title']}", "why": "your own long-form recording", "asset": a["id"]})
    for a in [a for a in assets or [] if a.get("kind") in ("page", "deliverable", "article")][:2]:
        out.append({"key": "asset", "label": f"Show the work: {a['title']}", "why": "an asset you already own", "asset": a["id"]})
    out.append({"key": "teach", "label": f"Teach one thing about {offer} for {who}", "why": "what your buyer is searching for", "asset": None})
    out.append({"key": "invite", "label": "Invite: one next step", "why": "every post ends with one next step", "asset": None})
    for p in out: p["voice"] = voice_of(prof)
    return out[:max(2, limit)]

# ------------------------------------------------------------------ cadence that the member can keep
def cadence(resources):
    """posts/week and allowed formats from what the member actually has. Fewer, better posts when hours are short (S25: quality > quantity)."""
    r = resources or {}
    hours = float(r.get("hours_per_week") or 2); editor = bool(r.get("editor")); long_form = int(r.get("long_form_per_week") or 0)
    if hours < 2: per_week, fmts, note = 2, FORMATS_LIGHT[:2], "two posts a week: that's what fits in under two hours, and it beats a daily stream that stops in week 3"
    elif hours < 5: per_week, fmts, note = 3, FORMATS_LIGHT, "three a week on your own time"
    else: per_week, fmts, note = (5 if editor else 4), FORMATS_LIGHT, ("five a week with your editor cutting clips" if editor else "four a week solo")
    clips = bool(long_form) and (editor or hours >= 5)
    if clips: fmts = fmts + FORMATS_CLIPS
    return {"per_week": per_week, "formats": fmts, "clips": clips, "editor": editor, "hours_per_week": hours, "long_form_per_week": long_form,
            "note": note + ("; clips only from recordings you own and only after someone watches the render" if clips else "; no clips until there's a recording and someone to cut it")}

def resources_from_text(text, prof=None):
    t = (text or "").lower(); r = {}
    m = re.search(r"(\d+(?:\.\d+)?)\s*(?:hours?|hrs?)\s*(?:a|per|/)\s*week", t)
    if m: r["hours_per_week"] = float(m.group(1))
    if re.search(r"\b(?:have|got|with)\s+(?:an?\s+)?(?:video\s+)?editor\b", t): r["editor"] = True
    if re.search(r"\bno\s+(?:video\s+)?editor\b|\bmyself\b|\bon my own\b|\bsolo\b", t): r["editor"] = False
    m = re.search(r"(\d+|one|two|three)\s+(?:long[\s-]form|podcasts?|recordings?|videos?|episodes?)\s*(?:a|per|/)\s*week", t)
    if m: r["long_form_per_week"] = {"one": 1, "two": 2, "three": 3}.get(m.group(1), int(m.group(1)) if m.group(1).isdigit() else 1)
    for k in ("hours_per_week", "editor", "long_form_per_week"):
        if k not in r and (prof or {}).get(f"content_{k}") is not None: r[k] = (prof or {})[f"content_{k}"]
    return r

# ------------------------------------------------------------------ concrete drafts: scripts and clips
def script_for(pillar, prof, network="instagram"):
    """A hook / body / CTA draft the member can record or post as-is. Objection pillars answer the real objection; teach pillars teach;
    nothing promises an outcome."""
    prof = prof or {}; offer = _s(prof.get("offer"), 90) or "the programme"; who = _s(prof.get("avatar"), 60) or "people I work with"
    res = _s(prof.get("result"), 90) or "the result they came for"; me = _s(prof.get("business_name"), 50) or "us"
    k = pillar.get("key"); rnd = int(pillar.get("round") or 0)   # t976u: the same 4 hooks were repeated word for word every week of a 30-day calendar
    if k == "demonstration":
        from .teaching_example import lesson
        plan = lesson(offer, prof.get("mechanism") or offer, who, res)
        beat = plan.beats[rnd % 3]
        angle = _s(pillar.get("angle"), 80)
        prompt = [plan.question, plan.opening, f"{plan.title} — {offer}"][rnd % 3]
        return {"hook": f"{angle} · {prompt}" if angle else prompt,
                "body": f"{beat[0]}. {beat[2]}",
                "cta": [f"Which part would you try first with {offer}?", plan.bring, f"What would you ask {me} about {offer}?"][rnd % 3]}
    if k == "objection":
        ob = pillar["objection"]
        return {"hook": f"\"{ob}\" I hear this a lot. Here's what's usually behind it.",
                "body": f"When someone tells me \"{ob.lower().rstrip('.')}\", it's rarely about the words. It's usually one of three things: they can't see the first step, "
                        f"they've been burned before, or the timing feels wrong. So I don't argue. I show the first step, I say what the work actually looks like with {offer}, "
                        f"and I say plainly who it isn't for.", "cta": f"If that's where you are, reply 'first step' and I'll send you the one-page outline. No call needed."}
    if k == "repurpose":
        return {"hook": f"From my recording \"{pillar['label'].split(': ', 1)[-1]}\": the one moment people asked me to repeat.",
                "body": "Cut the 30-60 seconds where the point lands (a story, a number explained, a question answered). One idea per clip. Captions on. "
                        "If only one clip from the whole recording is genuinely good, post one.", "cta": "Full recording linked when it's published.",
                "clip_notes": "Find the key point or micro-moment; cut; captions under 20% of the frame; WATCH THE RENDER before approving."}
    if k == "asset":
        thing = re.sub(r"^(?:Website|Booking page|Landing page|Opt-in page|Sales page|Webinar|Web app|VSL)\s*:\s*", "", pillar['label'].split(': ', 1)[-1]).strip() or "this"
        hooks = [f"I built this for {who}: {thing}.", f"A look inside {thing}, and why I made it this way.",
                 f"What {who} get when they open {thing}.", f"The thing I use with clients before anything else: {thing}."]
        return {"hook": hooks[rnd % len(hooks)],
                "body": f"Here's what it does and who it's for. Not a pitch: it's the actual thing we use with clients working towards {res}.",
                "cta": "Want the link? Reply 'link' and I'll send it to you."}
    if k == "invite":
        hooks = [f"One next step for {who}.", "If this week's posts sounded familiar, start here.", f"Not sure where you stand with {offer}? Here's a 10-minute check.",
                 "The easiest way to see if this is for you."]
        return {"hook": hooks[rnd % len(hooks)], "body": f"If you've read this far, you probably recognise the problem. The next step isn't a call: it's a 10-minute look at where you are with {offer}.",
                "cta": "Reply 'look' and I'll send the short questionnaire."}
    hooks = [f"One thing most {who} get wrong about {res}.", f"The mistake I see most often with {res}, and the fix.",
             f"Stop doing this if you want {res}.", f"A 5-minute change that makes {res} easier this week."]
    return {"hook": hooks[rnd % len(hooks)], "body": f"Here's the mistake, why it happens, and what I'd do instead this week with {offer}. Specific, no theory.",
            "cta": f"Save this and try it before Friday. Questions in the comments, I answer every one. - {me}"}

def repurpose_item(asset_id, assets, pillar, prof, network):
    """A repurposed item resolves to a real owned asset or it is BLOCKED. Video/audio items are drafts whose render NOBODY has seen yet:
    inspected=False, and the item says so; nothing here claims to have watched anything."""
    a = find_asset(assets, asset_id)
    if not a: return {"status": "BLOCKED", "reason": f"asset {asset_id} is not in your owned assets (not found); I won't make up a clip from something I can't see", "asset": asset_id, "network": network}
    if a.get("rights") not in RIGHTS_OK: return {"status": "BLOCKED", "reason": f"'{a['title']}' has no recorded rights; only media you own or have a licence for gets repurposed", "asset": asset_id, "network": network}
    sc = script_for(pillar, prof, network)
    if a.get("kind") in ("video", "audio"):
        return {"status": "draft", "asset": asset_id, "asset_title": a["title"], "source_ref": a.get("ref"), "network": network, "format": "Clip (30-60s)", "script": sc,
                "inspected": False, "render": "not rendered: cut the clip from the source, then a person watches the render before this can be approved",
                "caption": f"{sc['hook']}\n\n{sc['body']}\n\n{sc['cta']}"}
    return {"status": "draft", "asset": asset_id, "asset_title": a["title"], "source_ref": a.get("ref"), "network": network, "format": "Single image", "script": sc,
            "inspected": False, "caption": f"{sc['hook']}\n\n{sc['body']}\n\n{sc['cta']}"}

# ------------------------------------------------------------------ companion articles: exist first, then link
def advertise_link(item, article):
    """S25 'you'll need to have posted on the other channels in order to get the links': a link is added to an item only when the
    companion article exists with a live https URL. Otherwise the item is BLOCKED for the link, and the caption carries no link."""
    if not article or article.get("status") not in ("published", "live") or not str(article.get("url") or "").startswith("https://"):
        return {**item, "link": None, "link_status": "BLOCKED", "link_reason": "companion article not published yet; no link advertised until it exists"}
    return {**item, "link": article["url"], "link_status": "ok", "caption": (item.get("caption") or "").rstrip() + f"\n\nFull write-up: {article['url']}"}

# ------------------------------------------------------------------ the calendar
def build_calendar(user, prof, days=14, networks=("instagram",), objections=None, assets=None, resources=None, now=None, queue=True, articles=None):
    """Scheduled DRAFTS: each row is a pillar with a reason, a concrete script, a format the member's resources allow, and either a resolved
    owned asset or no asset at all. Items whose asset doesn't resolve are BLOCKED rows (listed, never queued). Queue rows are drafts for
    approval; approving a draft does not publish it (publishing is a separate gated social_meta/social_schedule action)."""
    prof = prof or {}; nets = list(networks) or ["instagram"]; days = max(3, min(int(days or 14), 30))
    objections = collect_objections(user, extra=objections) if objections is None or any(not isinstance(o, dict) or "source" not in o for o in objections) else objections
    assets = owned_assets(user, extra=None) if assets is None else assets
    res = cadence(resources); pillars = pillars_for(prof, objections, assets)
    if not res["clips"]: pillars = [p for p in pillars if p["key"] != "repurpose"] or pillars
    now = now or dt.datetime.now(Z); start = (now + dt.timedelta(days=1)).replace(hour=9, minute=0, second=0, microsecond=0)
    weekdays = {2: (0, 3), 3: (0, 2, 4), 4: (0, 1, 3, 4), 5: (0, 1, 2, 3, 4)}[res["per_week"]]
    cid = "cal_" + secrets.token_hex(4); items, rows, blocked, qn, i = [], [], [], 0, 0
    arts = {a.get("for"): a for a in (articles or []) if isinstance(a, dict)}
    for d in range(days):
        at = start + dt.timedelta(days=d)
        if at.weekday() not in weekdays: continue
        p = {**pillars[i % len(pillars)], "round": i // len(pillars)}; i += 1
        for nw in nets:
            if p.get("asset"):
                it = repurpose_item(p["asset"], assets, p, prof, nw)
            else:
                sc = script_for(p, prof, nw)
                fmt = res["formats"][i % len(res["formats"][:3])]
                it = {"status": "draft", "asset": None, "network": nw, "format": fmt, "script": sc, "inspected": None, "caption": f"{sc['hook']}\n\n{sc['body']}\n\n{sc['cta']}"}
            it.update({"when": at.timestamp(), "when_label": at.strftime("%a %d %b %H:%M"), "pillar": p["label"], "why": p["why"], "voice": p["voice"], "calendar": cid,
                       "needs_media": nw not in NO_MEDIA_NETS and it.get("format") not in ("Text post",)})
            if p["key"] in ("asset", "repurpose") and p.get("asset") in arts: it = advertise_link(it, arts[p["asset"]])
            if it["status"] == "BLOCKED":
                blocked.append(it); rows.append([it["when_label"], nw.title(), f"{p['label']} · BLOCKED", it["reason"][:110]]); continue
            items.append(it); rows.append([it["when_label"], nw.title(), f"{p['label']} · {it['format']}", it["script"]["hook"][:110]])
            if queue:
                try:
                    db.enqueue(None, "content_calendar", "social_post", nw, f"{nw} feed", f"{nw.title()} {it['format'].lower()} · {it['when_label']} · {p['label'][:60]}", it["caption"],
                               {"prospect_facing": False, "scheduled_at": it["when"], "calendar": cid, "pillar": p["label"], "why": p["why"], "format": it["format"],
                                "asset": it.get("asset"), "inspected": it.get("inspected"), "needs_media": it["needs_media"], "link": it.get("link"),
                                "publish_note": "draft only: approving marks it ready; publishing is a separate Instagram + Facebook action with its own tap"},
                               demo=bool(db.is_demo_db())); qn += 1
                except Exception: pass
    return {"calendar": cid, "days": days, "networks": nets, "pillars": pillars, "cadence": res, "objections": objections, "assets_used": sorted({it["asset"] for it in items if it.get("asset")}),
            "items": items, "blocked": blocked, "rows": rows, "queued": qn, "teaching_basis": TEACHING_BASIS}

def calendar_markdown(cal):
    md = "# Content calendar\n\n" + f"Cadence: {cal['cadence']['per_week']} posts a week ({cal['cadence']['note']}).\n\n## Pillars (and why)\n" + \
         "\n".join(f"- {p['label']}: {p['why']}" for p in cal["pillars"]) + "\n\n| When | Network | Pillar / format | Hook |\n|---|---|---|---|\n" + \
         "\n".join("| " + " | ".join(str(c).replace("|", "/") for c in r) + " |" for r in cal["rows"])
    if cal["blocked"]: md += "\n\n## Blocked\n" + "\n".join(f"- {b['when_label']} {b['network']}: {b['reason']}" for b in cal["blocked"])
    md += "\n\n## Scripts\n" + "\n\n".join(f"**{it['when_label']} · {it['network'].title()} · {it['pillar']}**\n\nHook: {it['script']['hook']}\n\n{it['script']['body']}\n\nCTA: {it['script']['cta']}"
                                        + (f"\n\n_Clip notes: {it['script']['clip_notes']}_" if it["script"].get("clip_notes") else "") for it in cal["items"][:12])
    return md + "\n\nEvery row is a draft in the approval queue. Approving a draft does not publish it; publishing is a separate Instagram + Facebook action with its own tap."
