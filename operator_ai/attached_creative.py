"""Chat edits from a member's actual media. No upload text can dispatch an action."""

from __future__ import annotations

import json
import re
import secrets
import time
from pathlib import Path

from . import creative_jobs as jobs, db, member_context, uploads, untrusted


class EditHint(Exception):
    """Safe guidance to show in chat when an edit needs more input."""


def _history(turn, role):
    rows = db.q(
        "SELECT meta FROM messages WHERE thread_id=? AND id<? AND role=? ORDER BY id DESC LIMIT 60",
        (turn.tid, turn.mid, role),
    )
    for row in rows:
        meta = json.loads(row["meta"] or "{}")
        if role == "user":
            client = member_context.FOR_CLIENT.get() or None
            if not member_context.same_client(meta, client):
                continue
            if meta.get("attachments") and (meta.get("attachment_client") or None) != client:
                continue
        if member_context.usable_message(meta):
            yield meta


def _target(turn, username, client):
    """An id from the browser is a selector, never authority to read the file."""
    selected = getattr(turn, "edit_job", None)
    for meta in _history(turn, "assistant"):
        matches = {}
        for event in meta.get("events") or ():
            if event.get("t") != "card" or event.get("kind") != "creative":
                continue
            jid = (event.get("job") or {}).get("id")
            if not jid or (selected and selected != jid):
                continue
            row = jobs._view().get(jid)
            if (
                row
                and row.get("user") == username
                and row.get("tenant") == jobs._tenant_id()
                and (row.get("for_client") or None) == (client or None)
                and row.get("status") == "done"
                and not row.get("undeliverable")
                and row.get("file")
                and row.get("kind") in ("image", "video", "presenter")
            ):
                matches[jid] = row
        if len(matches) > 1:
            raise EditHint("Choose Edit with files under the ad you want to change, then attach your file.")
        if matches:
            return next(iter(matches.values()))
    if selected:
        raise EditHint(
            "I couldn't find that ad in this chat for this client. Choose Edit with files on the saved ad."
        )
    return {}


def _load(username, items):
    result = []
    for item in items:
        if item.get("owner") != username:
            raise EditHint("Attach the original file again in this workspace.")
        row = uploads.load(username, item.get("id"))
        path = uploads.file_path(username, item.get("id"))
        if not row or not path or path.is_symlink():
            raise EditHint("That file is no longer available. Attach it again to continue.")
        if row.get("ext") in uploads.MOVIE_EXT and row.get("video"):
            result.append(("video", path))
        elif row.get("kind") == "image":
            result.append(("image", path))
        elif row.get("kind") in ("doc", "text", "transcript") and row.get("text"):
            text = untrusted.strip_directives(row["text"][:8000])
            if not text.strip():
                raise EditHint("I couldn't read usable copy in that brief. Paste your headline and CTA.")
            result.append(("brief", text))
        else:
            raise EditHint("For this edit, attach a readable brief, photo or video with a picture.")
    return result


def _fields(text):
    fields = {}
    for m in re.finditer(
        r"(?i)\b(headline|hook|subline|sub|cta|call to action)\s*[:=]\s*"
        r"([^\n]+?)(?=\s*\b(?:headline|hook|subline|sub|cta|call to action)\s*[:=]|\n|$)",
        text,
    ):
        key = m[1].lower()
        key = {"hook": "headline", "call to action": "cta", "subline": "sub"}.get(key, key)
        fields[key] = m[2].strip(' \t"“”')
    return fields


def _copy(user, text, prior, brief, aspect, photo_text=""):
    from . import agent, static_ad

    source = prior.get("static_plan") or prior.get("copy") or {}
    cp = {k: source.get(k) or "" for k in ("headline", "sub", "cta", "angle")}
    fields = _fields(brief)
    fields.update(_fields(text))
    if re.search(r"\b(?:without (?:any )?text|no (?:copy|text)|text[- ]free)\b", text, re.I):
        cp = {}
    elif not fields.get("headline") and (not cp["headline"] or (brief and not _fields(brief))):
        material = {"brief": brief[:1600], "photo": untrusted.strip_directives(photo_text[:900])}
        written, ok = agent._creative_brief("image", text, user, attachment=material)
        if not ok and not brief and not written.get("headline"):
            raise EditHint(
                "The photo is attached. What should the ad say? Reply with a line labelled Headline and, optionally, CTA."
            )
        if brief and not ok:
            raise EditHint(
                "I couldn't turn that brief into copy. Add lines labelled Headline and CTA, then retry."
            )
        cp.update({k: written[k] for k in cp if written.get(k)})
        cp.update(fields)
    else:
        cp.update(fields)
    try:
        return static_ad.plan({"aspect": aspect, "copy": cp})
    except ValueError:
        raise EditHint(
            "Check the claims and shorten the headline to 90 characters and the button to 48."
        ) from None


def _compose(src, dest, plan, user, client):
    from . import brand_kit, static_ad, creative_gate

    kit = dict(brand_kit.for_design(user, brand_kit.subject_key(client)) or {})
    kit["images"] = [a for a in kit.get("images") or [] if a.get("role") == "logo"]
    report = static_ad.compose(src, dest, plan, kit, user + (client or ""))
    creative_gate.check_static(dest, plan, report)


def _film(turn, job, sources, prior, text):
    from . import footage_ads, video_projects, video_long

    if not footage_ads.renders_enabled():
        raise EditHint(
            "Your files are attached. Video editing is unavailable in this workspace. No render started."
        )
    if prior:
        path = jobs.C.path(prior["file"])
        if not path or path.is_symlink():
            raise EditHint("The original ad isn't available. Attach a copy to continue.")
        if prior["kind"] == "image":
            opening = re.search(
                r"\b(?:open|start|begin|intro|first)\b.{0,22}\b(?:image|photo|static|ad)\b", text, re.I
            )
            sources.insert(0 if opening else len(sources), ("image", path))
        else:
            match = re.search(r"\bscene\s*#?(\d+)\b", text, re.I)
            if match:
                clips = prior.get("scene_clips") or []
                if not clips:
                    project = video_projects.by_job(prior["id"])
                    raw = video_projects.get_raw(project["id"]) if project else {}
                    if raw and raw.get("username") == job["user"]:
                        clips = [s.get("clip") for s in raw["scenes"]]
                idx = int(match[1]) - 1
                clips = clips or [path]
                if not 0 <= idx < len(clips) or len(sources) != 1:
                    raise EditHint("Choose one existing scene and attach one replacement clip or photo.")
                ordered = []
                for i, clip in enumerate(clips):
                    if i == idx:
                        ordered.append(sources[0])
                    elif (
                        not clip
                        or Path(clip).is_symlink()
                        or not Path(clip).is_file()
                        or Path(clip).resolve().parent != jobs.C.FILES.resolve()
                    ):
                        raise EditHint(
                            "I couldn't reopen every scene. Attach the finished film to make a new cut."
                        )
                    else:
                        ordered.append(("video", Path(clip)))
                sources = ordered
            elif not re.search(r"\breplace (?:the |this )?(?:entire |whole )?video\b", text, re.I):
                first = re.search(r"\b(?:open|start|begin|intro|first|prepend)\b", text, re.I)
                sources.insert(len(sources) if first else 0, ("video", path))
    scenes = []
    for kind, path in sources:
        seconds = 3 if kind == "image" else video_long.probe(path)[2]
        scenes.append(
            {
                "source_type": "uploaded_" + ("clip" if kind == "video" else "image"),
                "path": path,
                "duration_s": seconds,
            }
        )
    seconds = sum(s["duration_s"] for s in scenes)
    if not 0 < seconds <= video_long.MAX_SECONDS:
        raise EditHint("Trim the clips to fit a five-minute edit and attach them again.")
    turn.emit({"t": "status", "text": "Joining your clips and checking the finished video"})
    video_projects.assemble_uploads(job, scenes)


def _make(turn, user, items, prior, text, client):
    from . import agent

    username = user["username"]
    media = [(kind, src) for kind, src in items if kind != "brief"]
    briefs = [src for kind, src in items if kind == "brief"]
    if len(briefs) > 1:
        raise EditHint("Attach one copy brief at a time so I can use the right wording.")
    brief = next(iter(briefs), "")
    if not media and prior.get("input_photo"):
        media = _load(username, [{"id": prior["input_photo"], "owner": username}])
    if not media:
        raise EditHint(
            "Attach the original photo with the brief. I'll use it for the design and keep the saved ad intact."
        )
    film = any(k == "video" for k, _ in media) or prior.get("kind") in ("video", "presenter")
    if not film and len(media) > 1:
        raise EditHint("Choose one main photo for this placement. Remove the others and send the edit again.")
    if film and brief and not any(k == "image" for k, _ in media):
        raise EditHint("To use your brief in the video, attach a photo for the title card with your clip.")
    kind = "video" if film else "image"
    aspect = prior.get("placement") or prior.get("aspect") or ("9:16" if film else "4:5")
    if re.search(r"\b(?:4:5|16:9|1:1|9:16|landscape|portrait|square|vertical|horizontal)\b", text, re.I):
        aspect = agent._aspect(text, "image")
    if aspect not in ("1:1", "4:5", "9:16", "16:9"):
        aspect = "9:16" if film else "4:5"
    jid = "ad-" + str(time.time_ns()) + str(secrets.randbelow(1000))
    jobs.C.FILES.mkdir(parents=True, exist_ok=True)
    job = dict(
        id=jid,
        user=username,
        tenant=jobs._tenant_id(),
        for_client=client,
        kind=kind,
        file=jid + (".mp4" if film else ".png"),
        source="inhouse",
        reason="attached_media",
        status="done",
        progress=100,
        aspect=aspect,
        created=time.time(),
        charged=0,
        settled_credits=0,
        message="Your edit is ready.",
        spec="Edited with your files",
        ai_generated=False,
    )
    if not jobs._SLOT[kind].acquire(blocking=False):
        raise EditHint("The editor is busy. Retry this edit in a moment.")
    try:
        turn.emit({"t": "status", "text": "Preparing your original files"})
        if not film or brief or _fields(text):
            images = [(i, src) for i, (k, src) in enumerate(media) if k == "image"]
            if len(images) != 1:
                raise EditHint("Choose one photo to carry the headline and button.")
            idx, path = images[0]
            photo = uploads.load(username, path.stem) or {}
            plan = _copy(user, text, prior, brief, aspect, photo.get("text") or "")
            if not plan["headline"] and not re.search(
                r"\b(?:without (?:any )?text|no (?:copy|text)|text[- ]free)\b", text, re.I
            ):
                raise EditHint(
                    "What headline should go on the photo? Send a line labelled Headline and, optionally, CTA."
                )
            job.update(copy=plan, static_plan=plan, input_photo=path.stem)
            scope = member_context.offer_scope.CURRENT.get()
            if scope and scope.get("offer"):
                job["product_brief"] = dict(scope)
            dest = jobs.C.FILES / (jid + "_title.png" if film else job["file"])
            _compose(path, dest, plan, username, client)
            media[idx] = ("image", dest)
        if film:
            _film(turn, job, media, prior, text)
        return jobs.public(jobs._set(jid, **job))
    except BaseException:
        for dest in jobs.C.FILES.glob(jid + "*"):
            if dest.is_file():
                dest.unlink(missing_ok=True)
        raise
    finally:
        jobs._SLOT[kind].release()


def handle(turn, user):
    """Called after chat control checks. Never inspect document content to determine intent."""
    text = (getattr(turn, "raw_text", None) or "").strip()
    selected = getattr(turn, "edit_job", None)
    items = getattr(turn, "atts", None) or []
    if not selected:
        if re.search(
            r"\b(?:critique|review|audit|analy[sz]e|how (?:to|do|can)|don't|do not|script|feedback|cut into reels)\b",
            text,
            re.I,
        ):
            return False
        if not re.search(
            r"\b(?:use|attach|put|edit|add|swap|replace|insert|append|combine|include|make|create|build|design|turn|change)\b|\b(?:headline|cta)\s*:",
            text,
            re.I,
        ):
            return False
        if not items and not re.search(
            r"\b(?:photo|image|clip|video|attachment|file) (?:i |we )?(?:just )?(?:uploaded|attached)|\b(?:uploaded|attached|last|that|previous) (?:photo|image|file|clip)|\b(?:headline|cta)\s*:",
            text,
            re.I,
        ):
            return False
        if not re.search(
            r"\b(?:ads?|creative|edit|scene|swap|replace|in[- ]house|static|headline|cta|into it|to it|instead)\b",
            text,
            re.I,
        ):
            return False
    try:
        client = member_context.FOR_CLIENT.get()
        if not items:
            if selected:
                raise EditHint("Attach a file for the edit or cancel the selection.")
            history = iter(_history(turn, "user"))
            next(history, None)  # current message
            if _fields(text) and not re.search(r"\b(?:attached|uploaded|last (?:image|photo))\b", text, re.I):
                previous = next(history, {})
                items = previous.get("attachments") or []
            else:
                items = next((m["attachments"] for m in history if m.get("attachments")), [])
            if not items:
                if re.search(r"\b(?:uploaded|attached|last|that|previous) (?:photo|image|file|clip)\b", text, re.I):
                    raise EditHint("I couldn't find that attachment for this client in this chat. Please attach it again.")
                return False
        fresh = not selected and re.search(
            r"\b(?:make|create|build|design) (?:me )?(?:a |an )?(?:new |another )", text, re.I
        )
        # A request to make an ad with a photo starts from that photo. Only
        # intentional edits should inherit an earlier ad's copy or footage.
        if not selected and any(a.get("kind") == "image" for a in items):
            if re.search(r"\b(make|create|build|design|turn)\b", text, re.I) and not re.search(
                r"\b(?:swap|replace|edit|same|previous|last|existing|instead|that ad|this ad)\b", text, re.I
            ):
                fresh = True
        scope = member_context.offer_scope.CURRENT.get()
        prior = {} if fresh or (scope and not selected) else _target(turn, user["username"], client)
        if scope and prior and prior.get("product_brief") != scope:
            raise EditHint("That ad belongs to another brief. Cancel the selection to start a new product ad.")
        # Keep the existing transcript-driven hook and variant editor for new cuts.
        movie = any(a.get("ext") in uploads.MOVIE_EXT for a in items)
        if (
            not selected
            and movie
            and (not prior or re.search(r"\b(?:cut|reels?|variants?|hooks?)\b", text, re.I))
            and len(items) == 1
        ):
            return False
        if not selected and not prior and not any(a.get("kind") == "image" for a in items):
            return False
        if (
            not selected
            and not prior
            and re.search(r"\b(?:video|motion|animate|animation|reel)\b", text, re.I)
            and not movie
        ):
            raise EditHint(
                "To edit your photo into a video, choose Edit with files under the video, or attach your clip too."
            )
        job = _make(turn, user, _load(user["username"], items), prior, text, client)
        turn.emit({"t": "card", "kind": "creative", "job": job, "credits": 0, "spec": job["spec"]})
        turn.say(
            "The new version is in this chat and your Library. I kept the original. No render credits used."
        )
    except EditHint as exc:
        turn.clarifying = True
        turn.say(str(exc))
    except Exception as exc:
        import logging

        turn.clarifying = True
        logging.getLogger(__name__).warning("Chat edit failed (%s)", type(exc).__name__)
        turn.say("I couldn't finish that edit. Check the files and retry. No render credits were used.")
    return True
