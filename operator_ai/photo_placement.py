"""Explicit member photo placement in a draft. Never publish or infer testimonial consent.

The *only* input is an already validated upload belonging to the signed-in user.
A bounded re-encoded still is copied into the target, never an upload URL, path,
original file metadata or a link granting access to the rest of the workspace.
"""

from __future__ import annotations

import base64
import hashlib
import io
import os
from pathlib import Path
import re
import secrets
import threading

from fastapi import HTTPException
from PIL import Image, ImageOps

from . import sites, uploads

_LOCK = threading.RLock()
_COPY = threading.BoundedSemaphore(1)
_DIGEST = re.compile("[0-9a-f]{64}")


class PlacementError(ValueError):
    pass


def _file(folder, digest):
    if not isinstance(digest, str) or not _DIGEST.fullmatch(digest):
        raise PlacementError(
            "The photo reference is missing. Attach the original again."
        )
    path = Path(folder) / ("picture-" + digest + ".jpg")
    if path.is_symlink():
        raise PlacementError("Please attach the original photo again.")
    return path


def _copy(who, fid, folder):
    row = uploads.load(who, fid)
    path = uploads.file_path(who, fid)
    if not row or row.get("kind") != "image" or not path:
        raise PlacementError("Choose an uploaded photo in this workspace.")
    with _COPY, Image.open(path) as source:
        from . import upload_photo

        upload_photo._bounds(source)
        im = ImageOps.exif_transpose(source)
        im.thumbnail((1440, 1440), Image.Resampling.LANCZOS)
        canvas = Image.new("RGB", im.size, "white")
        im = im.convert("RGBA")
        canvas.paste(im, mask=im.getchannel("A"))
        for q in (88, 78, 68, 58):
            buf = io.BytesIO()
            canvas.save(buf, "JPEG", quality=q, optimize=True)
            b = buf.getvalue()
            if len(b) <= 310_000:
                break
        if len(b) > 310_000:
            raise PlacementError("Export a smaller photo and try again.")
    key = hashlib.sha256(b).hexdigest()
    dest = _file(folder, key)
    if not dest.exists():
        _atomic(dest, b)
    return key


def _atomic(path, b):
    tmp = path.with_name(".photo-" + secrets.token_hex(10))
    try:
        tmp.write_bytes(b)
        os.replace(tmp, path)
    finally:
        tmp.unlink(missing_ok=True)


def data(m, slot):
    key = (m.get("member_photos") or {}).get(str(slot))
    if not key:
        return ""
    try:
        b = _file(sites._dir(m["slug"]), key).read_bytes()
        if len(b) <= 310_000 and hashlib.sha256(b).hexdigest() == key:
            return "data:image/jpeg;base64," + base64.b64encode(b).decode("ascii")
    except (OSError, PlacementError, HTTPException):
        pass
    return ""


def tag(m, slot):
    src = data(m, slot)
    if not src:
        return ""
    return (
        f'<img data-member-photo="{int(slot)}" alt="" src="{src}" '
        'style="display:block;width:auto;max-width:100%;height:auto;max-height:min(42vh,390px);object-fit:contain;margin:1.2rem auto;border-radius:12px">'
    )


def page(m, pg, html):
    if pg != m["pages"][0]:
        return html
    pic = tag(m, 0)
    if not pic:
        return html
    return re.sub(r"</h1\s*>", lambda match: match[0] + pic, html, count=1, flags=re.I)


def _render(m, slot):
    from . import vslfunnel as v, webinarrun as w

    ctx = {"utm": {}, "reg": None}
    if slot:
        return w._slide_html(m["slides"][slot - 1], slot - 1, len(m["slides"]), m)
    if m["kind"] == w.KIND:
        return w.render(m, "register", ctx)
    if m["kind"] == v.KIND:
        return v.render_page(m, "watch", ctx)
    pg = m["pages"][0]
    f = sites._dir(m["slug"]) / "engine" / f"{pg}.html"
    if m.get("engine") and pg in ("register", "confirm") and f.is_file():
        return page(m, pg, f.read_text(encoding="utf-8"))
    return page(
        m,
        pg,
        sites.finish(m, sites._render_as_site(m, pg, lambda p: f"/s/{m['slug']}/{p}")),
    )


def _verified(m, slot, key):
    html = _render(m, slot)
    if not key:
        return f'data-member-photo="{slot}"' not in html
    src = data(m, slot)
    return bool(src and f'data-member-photo="{slot}"' in html and src in html)


def site(user, slug, slot, fid, *, thread=None, client=None):
    """Slot 0 is the first page. Positive numbers are one-based webinar slides."""
    from . import vslfunnel as v, webinarrun as w

    who = user["username"]
    if not re.fullmatch("[a-zA-Z0-9_-]{1,64}", str(slug)):
        raise HTTPException(404, "Draft not found")
    kind = sites._own(slug, user)["kind"]
    if kind not in (w.KIND, v.KIND, "vsl", "webinar", "landing", "optin", "sales"):
        raise PlacementError("Choose a funnel or webinar draft.")
    guard = {w.KIND: w._LOCK, v.KIND: v._LOCK}.get(kind, sites._LOCK)
    with _LOCK, guard:
        m = sites._own(slug, user)
        if m.get("username") != who or m.get("kind") != kind or m.get("archived"):
            raise HTTPException(404, "Draft not found")
        if thread is not None and (
            m.get("thread_id") != thread
            or (m.get("for_client") or None) != (client or None)
        ):
            raise PlacementError(
                "Open the draft in the right client’s chat and attach the photo there."
            )
        if m.get("published") or m.get("cancelled") or m.get("account_revoked"):
            raise PlacementError(
                "This page is no longer a draft. Open a private draft to change photos."
            )
        if slot < 0 or slot and (kind != w.KIND or slot > len(m["slides"])):
            raise PlacementError("Choose an existing slide number in the webinar.")
        folder = sites._dir(slug)
        old = (folder / "site.json").read_bytes()
        photos = m.setdefault("member_photos", {})
        if fid and len(photos) >= 24 and str(slot) not in photos:
            raise PlacementError(
                "This draft has 24 photos. Replace or remove a photo first."
            )
        key = _copy(who, fid, folder) if fid else ""
        if key:
            photos[str(slot)] = key
        elif not photos.pop(str(slot), None):
            raise PlacementError("This position has no added photo to remove.")
        if not _verified(m, slot, key):
            raise PlacementError(
                "That layout could not display the photo. The draft is unchanged."
            )
        if (folder / "site.json").read_bytes() != old:
            raise PlacementError(
                "This draft changed. Reopen it and try the edit again."
            )
        sites._save_site(folder / "site.json", m)
        try:
            saved = sites._own(slug, user)
            if (
                saved.get("member_photos", {}).get(str(slot)) or ""
            ) != key or not _verified(saved, slot, key):
                raise PlacementError(
                    "I couldn't verify that change. Reopen the draft and retry."
                )
        except Exception:
            _atomic(folder / "site.json", old)
            raise
    return saved


def deck(user, did, slot, fid, *, in_chat=False, client=None):
    from . import api_mbang, mbang, deck_design

    who = user["username"]
    try:
        doc = mbang.deliverable(did, who)
    except KeyError:
        raise HTTPException(404, "Deck not found") from None
    if doc.get("owner") != who:
        raise HTTPException(404, "Deck not found")
    _, folder = api_mbang._deck_dir(did, user)
    with deck_design.edit_lock(folder):
        st = deck_design._state(folder)
        if (
            not st
            or st.get("username") != who
            or (in_chat and (st.get("for_client") or None) != (client or None))
        ):
            raise PlacementError(
                "Choose your own deck in the correct client workspace."
            )
        cur = next(v for v in st["versions"] if v["n"] == st["current"])
        photos = dict(cur.get("photos") or {})
        if not 1 <= slot <= len(cur["geo"]):
            raise PlacementError("Choose a slide number in the saved deck.")
        if fid:
            photos[str(slot)] = _copy(who, fid, folder)
        elif not photos.pop(str(slot), None):
            raise PlacementError("There isn't an added photo on this slide.")
        # Make the new version from the current design, not a new generative request.
        st["pending_photos"] = photos
        built = deck_design._rebuild(st, cur["style"], cur.get("nonce", 0), folder)
        if built["issues"] or len(built["scenes"]) != len(cur["geo"]):
            raise PlacementError(
                "The text and photo won't fit safely on this slide. Shorten the slide or try another one."
            )
        names = ("deck.pptx", "deck.pdf", "deck.html", "design.json")
        old = {n: (folder / n).read_bytes() for n in names}
        try:
            n, _ = deck_design._save_version(
                folder, built, st.get("footer") or "", who, st
            )
            for name in names[:3]:
                if (folder / name).read_bytes() != (
                    folder / f"v{n}-{name}"
                ).read_bytes():
                    raise PlacementError(
                        "The download couldn't be verified. Retry the slide edit."
                    )
            if deck_design._state(folder)["current"] != n:
                raise PlacementError("I couldn't verify the saved slide. Try again.")
            return n
        except Exception:
            for name, b in old.items():
                _atomic(folder / name, b)
            raise


def apply_deck_photos(deck, photos, folder):
    """Reflow only selected slides into separate type and photo columns."""
    from . import deck_design as d

    if not photos:
        return deck
    for position, key in photos.items():
        i = int(position) - 1
        if not 0 <= i < len(deck["scenes"]):
            raise PlacementError("Slide count changed. Restore the previous version.")
        sc = deck["scenes"][i]
        th = deck["theme"]
        palette = th["P"]
        bg = palette["paper"]
        s = d._Slide(th, bg)
        s.rect(42, 40, 62, 5, palette["accent"])
        s.text(
            42,
            60,
            503,
            sc["head"],
            (35, 31, 28, 24, 21, 18),
            palette["ink"],
            bg,
            True,
            True,
            hmax=132,
            role="title",
        )
        s.image(575, 36, 350, 468, _file(folder, key), bg, contain=True)
        points = sc["body"]
        cta = [p for p in sc["p"] if p.get("role") == "cta"]
        limit = 432 if cta else 492
        for size in (21, 19, 17, 15, 14, 13, 12):
            y = s.p[2]["y"] + s.p[2]["h"] + 20
            s.p = s.p[:4]
            for b in points:
                y = (
                    s.text(
                        42,
                        y,
                        506,
                        b,
                        size,
                        palette["ink"],
                        bg,
                        hmax=limit - y,
                        role="bullet",
                    )
                    + 12
                )
            if y <= limit:
                break
        if cta:
            # Keep the closing slide's original link and label together.
            offset = min(p["y"] for p in cta)
            s.p.extend({**p, "x": 42, "y": 446 + p["y"] - offset} for p in cta)
        s.text(
            42,
            504,
            400,
            f"{position} / {len(deck['scenes'])}",
            10,
            palette["ink"],
            bg,
            role="foot",
        )
        sc.update(p=s.p, bg=bg, kind="photo")
    deck["issues"] = d.check(deck["scenes"])
    deck["member_photos"] = dict(photos)
    return deck


def verify_exports(files, scenes, photos):
    from pptx import Presentation

    slides = Presentation(io.BytesIO(files["deck.pptx"])).slides
    sections = files["deck.html"].split(b'<section class="s"')
    for pos in photos:
        i = int(pos)
        pixels = next(p["_pic"][0] for p in scenes[i - 1]["p"] if p.get("_pic"))
        if not (
            pixels in files["deck.pdf"]
            and base64.b64encode(pixels) in sections[i].split(b"</section>", 1)[0]
            and any(
                sh.shape_type == 13 and sh.image.blob == pixels
                for sh in slides[i - 1].shapes
            )
        ):
            raise PlacementError(
                "The photo was missing from a download. The previous deck was kept."
            )


def change(user, target, slot, fid, **kwargs):
    """One contract for chat and the native file chooser."""
    if type(slot) is not int or not 0 <= slot <= 200 or not isinstance(target, str):
        raise PlacementError("Choose a valid slide or page.")
    if not isinstance(fid, str):
        raise PlacementError("Choose a photo.")
    if re.fullmatch(r"deck:[0-9]{1,15}", target):
        n = deck(
            user,
            int(target[5:]),
            slot,
            fid,
            in_chat=bool(kwargs),
            client=kwargs.get("client"),
        )
        return {"saved": True, "position": slot, "version": n}
    if not target.startswith("site:"):
        raise PlacementError("Choose a draft.")
    site(user, target[5:], slot, fid, **kwargs)
    return {"saved": True, "position": slot}


def _targets(turn, slides, text):
    """No workspace-wide fallback. Multiple matching drafts require an explicit selection."""
    from . import attached_creative

    found = set()
    for meta in attached_creative._history(turn, "assistant"):
        events = meta.get("events") or []
        for event in events:
            if event.get("t") != "card":
                continue
            key = {
                "webinar_run": "webinar",
                "vsl_funnel": "funnel",
                "site": "site",
            }.get(event.get("kind"))
            x = event.get(key) if key else None
            if not isinstance(x, dict) or not x.get("slug"):
                continue
            if slides and key != "webinar":
                continue
            if re.search(r"\b(?:pptx|powerpoint|downloadable)\b", text, re.I):
                continue
            if re.search(r"\b(?:webinar|registration)\b", text, re.I) and (
                key == "funnel" or x.get("kind") == "vsl"
            ):
                continue
            if re.search(r"\bvsl\b", text, re.I) and (
                key == "webinar" or x.get("kind") == "webinar"
            ):
                continue
            found.add("site:" + x["slug"])
        if slides and not re.search(r"\b(?:room|hosted)\b", text, re.I):
            for d in list(meta.get("deliverables") or []) + [
                e for e in events if e.get("t") == "deliverable"
            ]:
                if d.get("deck") and d.get("id"):
                    found.add("deck:" + str(d["id"]))
    return found


_ACTION = re.compile(
    r"\b(?:add|put|place|insert|include|use|swap|change|replace|upload|attach|remove|delete|set|move|apply)\b",
    re.I,
)
_DEST = re.compile(
    r"\b(?:slides?|webinar|funnel|deck|pptx|powerpoint|landing page|registration page|sales page|vsl page|hero)\b",
    re.I,
)
_PIC = re.compile(r"\b(?:photos?|pictures?|images?|pics?|headshots?)\b", re.I)


def handle(turn, user):
    """An explicit edit is terminal even when unavailable. Never let it fall into ad generation."""
    from . import attached_creative, member_context

    text = (getattr(turn, "raw_text", None) or "").strip()
    if getattr(turn, "edit_job", None) or not (
        _ACTION.search(text) and _DEST.search(text)
    ):
        return False
    if re.search(
        r"\b(?:how (?:do|can|would|should)|should (?:i|we)|do not|don't|don’t|never|why|what if|explain|review|critique)\b",
        text,
        re.I,
    ):
        return False
    items = getattr(turn, "atts", None) or []
    if not (_PIC.search(text) or any(x.get("kind") == "image" for x in items)):
        return False
    if re.search(
        r"\b(?:make|write|create|design|build|generate|edit|cut|produce)\b[^.!?]{0,50}\b(?:ad|ads|video|script|email|carousel|post|advert)\b",
        text,
        re.I,
    ) and not re.search(
        r"\b(?:on|to|in|into) (?:my |our |the )?(?:slide|page|funnel|deck|landing|registration)",
        text,
        re.I,
    ):
        return False
    turn.discard_context = True
    turn.emit({"t": "plan", "how": "attachment", "tools": []})
    try:
        if re.search(
            r"\b(?:testimonial|proof|logo|background|banner|before and after|footer|checkout|thank.?you|confirmation|replay page|booking page|publish|go live)\b",
            text,
            re.I,
        ):
            raise PlacementError(
                "I can place a photo on one numbered slide or the opening page of a private draft. Nothing was changed or published. Which position should I use?"
            )
        if re.search(
            r"\b(?:make|create|build|generate)\b.{0,36}\b(?:funnel|webinar|deck|slides)\b",
            text,
            re.I,
        ):
            raise PlacementError(
                "Build the draft first. Then use Add photo on its card to choose the page or slide. I haven't changed another draft."
            )
        is_slide = bool(re.search(r"\b(?:slides?|deck|pptx|powerpoint)\b", text, re.I))
        slot = 0
        if is_slide:
            match = re.search(r"\bslide\s*(?:number\s*)?#?\s*(\d{1,3})\b", text, re.I)
            ordinal = re.search(
                r"\b(first|second|third|fourth|fifth|cover|title) slide\b", text, re.I
            )
            if match:
                slot = int(match[1])
            elif ordinal:
                slot = {
                    "first": 1,
                    "second": 2,
                    "third": 3,
                    "fourth": 4,
                    "fifth": 5,
                    "cover": 1,
                    "title": 1,
                }[ordinal[1].lower()]
            if not slot or re.search(
                r"\bslides\b|\d\s*(?:,|and|&|to|-)\s*(?:slide )?\d|\b(?:funnel|registration page)\b",
                text,
                re.I,
            ):
                raise PlacementError(
                    "Which single slide should use the photo? For example, say “Add the attached photo to slide 2”."
                )
        targets = _targets(turn, is_slide, text)
        if not targets:
            raise PlacementError(
                "I couldn't find a matching draft in this chat for this client. Open the draft and use Add photo there."
            )
        if len(targets) > 1:
            raise PlacementError(
                "More than one draft matches. Use Add photo on the specific draft so I don’t change the wrong one."
            )
        target = next(iter(targets))
        remove = bool(re.search(r"\b(?:remove|delete)\b", text, re.I))
        fid = ""
        if not remove:
            if not items and re.search(
                r"\b(?:attached|uploaded|previous|last|that|this)\b", text, re.I
            ):
                history = iter(attached_creative._history(turn, "user"))
                next(history, None)
                items = next(
                    (m["attachments"] for m in history if m.get("attachments")), []
                )
            if (
                len(items) != 1
                or items[0].get("kind") != "image"
                or items[0].get("owner") != user["username"]
            ):
                raise PlacementError(
                    "Attach one photo and tell me which slide or opening page should use it."
                )
            fid = items[0]["id"]
        elif items or re.search(
            r"\b(?:replace|instead|add|insert|swap|use|put)\b", text, re.I
        ):
            raise PlacementError(
                "To replace a photo, attach one new photo and say where to place it."
            )
        turn.step(
            "place",
            label="Checking the photo in your saved draft",
            tool="attachment",
            status="running",
        )
        if getattr(turn, "halt", False):
            from .agent import Stopped

            raise Stopped()
        result = change(
            user,
            target,
            slot,
            fid,
            thread=turn.tid,
            client=member_context.FOR_CLIENT.get(),
        )
    except Exception as exc:
        from .agent import Stopped

        if isinstance(exc, Stopped):
            raise
        turn.evidence.record("photo_placement", "fail")
        turn.step(
            "place",
            label="Photo change not confirmed",
            status="blocked",
            tool="attachment",
        )
        turn.clarifying = True
        turn.say(
            str(exc)
            if isinstance(exc, PlacementError)
            else "I couldn't verify the photo change. Reopen the draft and check it before retrying."
        )
        return True
    turn.evidence.record("photo_placement", "ok", {"position": slot, "removed": remove})
    turn.step("place", label="Saved draft checked", status="done", tool="attachment")
    label = f"slide {slot}" if slot else "the opening page"
    part = "Photo removed from" if remove else "Photo saved on"
    if result.get("version"):
        from . import agent

        d = agent._dl(int(target[5:]), user["username"])
        turn.deliverables.append(d)
        turn.emit({"t": "deliverable", **d})
        tail = "The PowerPoint, PDF and browser slides were checked. The previous version is still available."
    else:
        from . import webinarrun as w, vslfunnel as v

        m = sites._own(target[5:], user)
        if m["kind"] == w.KIND:
            card = {
                "kind": "webinar_run",
                "webinar": w.state(m, user),
                "photoPosition": slot,
            }
        elif m["kind"] == v.KIND:
            card = {"kind": "vsl_funnel", "funnel": v.state(m, user)}
        else:
            card = {"kind": "site", "site": sites.public(m)}
        turn.emit({"t": "card", **card})
        tail = "Open the updated preview below. Nothing was published."
    turn.say(f"{part} {label}. {tail}")
    return True
