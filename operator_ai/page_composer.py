"""Editable landing stories. Keep rendering, owner edits and read-only previews on the same code path."""
import base64
import copy
import hashlib
import io
import json
import re
from pathlib import Path

from fastapi import HTTPException

from . import design_system as DS, funnel_studio as studio, freeform_page as free

# No generated HTML, remote CSS or visitor-controlled markup in these sections.
FORMATS = {
    "atlas": "Photo essay", "desk": "Interactive demo", "letter": "Open letter",
    "agenda": "Workshop programme", "selector": "Choose a path",
    "freeform": "Custom composition",
    "dialogue": "Conversation", "folio": "Magazine", "poster": "Poster", "fieldbook": "Workbook",
    "planner": "Calculator", "spotlight": "Spotlight", "index": "Index",
}
STORIES = tuple(FORMATS)[:6]
BLOCKS = ("offer", "method", "audience", "faq", "note")
ORDERS = {
    "freeform": free.START,
    "atlas": ["method", "offer", "audience", "faq"],
    "desk": ["offer", "method", "faq", "audience"],
    "letter": ["audience", "method", "offer", "faq"],
    "agenda": ["method", "audience", "offer", "faq"],
    "selector": ["offer", "method", "audience", "faq"],
}
FIELDS = {"brand": 48, "eyebrow": 120, "headline": 160, "sub": 240, "cta": 80, "apply_head": 160}
MIME = "data:image/jpeg;base64,"
MARKER = 'src="data:image/jpeg;base64,__SELECTED_PHOTO__"'


def suggest(c, ask, report, scope=None):
    """Explicit brief wins. Existing pages are untouched until edited."""
    direction = str(ask or "")
    for rx, choice in ((r"open letter|sales letter|long.form|manifesto", "letter"),
                       (r"full.bleed|photo essay|photo led|lookbook|portfolio site", "atlas"),
                       (r"choose (?:a|your) path|guided choice|product finder|quiz funnel", "selector"),
                       (r"(?:workshop|event) (?:programme|program|schedule)|course syllabus|agenda layout", "agenda"),
                       (r"product demo|software demo|interactive demo|comparison tool", "desk")):
        if re.search(rx, direction, re.I):
            return choice
    if re.search(r"editorial|poster|brutalist|minimal|swiss|magazine|luxury|journal|bold typography|index layout|directory|interactive calculator|calculator first|chat demo|conversation first|centered|centred|workbook|spotlight|curriculum first", direction, re.I):
        return c["composition"]
    signals = (report or {}).get("patterns", [])[:3]
    current = c["composition"]
    mode = c["experience"]
    if re.search(r"workshop|retreat|masterclass|festival|class series", direction, re.I):
        choices = ["agenda", "poster", "fieldbook", "folio", "index"]
    elif mode == "appointments":
        choices = ["desk", "dialogue", "planner", "spotlight"]
    elif mode in ("practice", "learning"):
        choices = ["agenda", "selector", "fieldbook", "folio", "poster", "index"]
    else:
        choices = ["letter", "selector", "folio", "index", "spotlight", "poster"]
    # Keep the offer's relevant interaction while changing how visitors encounter it.
    preferred = {"comparison":"selector", "lessons":"agenda", "calculator":"planner",
                 "walkthrough":"dialogue", "process":"index"}
    evidence = [preferred[k] for k in signals if k in preferred and preferred[k] in choices]
    offset = c["flow"] % len(choices)
    ordered = evidence + choices[offset:offset+1] + ([current] if current in choices else []) + choices
    candidates = list(dict.fromkeys(ordered))
    if scope:
        return _rotate(scope, candidates)
    return candidates[0]


def _rotate(scope, candidates):
    """Remember layout IDs only. Concurrent builds in the same account choose in turn."""
    from contextlib import closing
    import sqlite3
    from . import db, swallowed
    key = hashlib.sha256(json.dumps(scope).encode()).hexdigest()
    try:
        with closing(db.conn()) as conn, conn:
            conn.execute("CREATE TABLE IF NOT EXISTS funnel_recent_layouts(scope TEXT PRIMARY KEY, recent TEXT)")
            conn.execute("BEGIN IMMEDIATE")
            row = conn.execute("SELECT recent FROM funnel_recent_layouts WHERE scope=?", (key,)).fetchone()
            recent = json.loads(row[0]) if row else []
            choice = next(k for k in candidates if k not in recent[:min(3, len(candidates)-1)])
            recent = [choice] + [k for k in recent if k != choice][:2]
            conn.execute("INSERT OR REPLACE INTO funnel_recent_layouts VALUES(?,?)", (key, json.dumps(recent)))
            return choice
    except (sqlite3.Error, ValueError, TypeError) as exc:
        swallowed.note("page_composer.rotation", exc)
        return candidates[0]


def revision(m):
    return hashlib.sha256(json.dumps([m.get(k) for k in ("slug", "copy", "design", "published", "archived", "unpublished_at", "edits")],
                                     sort_keys=True, default=str).encode()).hexdigest()[:24]


def _supported(m):
    c = m.get("copy") or {}
    if m.get("archived") or m.get("kind") != "vsl" or not c.get("landing") or c.get("video") or "watch" not in m.get("pages", []):
        raise ValueError("Choose a landing page. Video and webinar funnels have their own editors.")


def _photo_path(slug, key):
    from . import sites
    if not re.fullmatch("[a-f0-9]{32}", str(key)):
        raise ValueError("Choose a photo uploaded for this page.")
    return Path(sites._dir(slug)) / "photos" / (key + ".jpg")


def upload(m, raw):
    from . import upload_guard, sites
    from PIL import Image, ImageOps
    _supported(m)
    if not 0 < len(raw) <= 6_000_000:
        raise ValueError("Choose a JPEG, PNG or WebP under 6 MB.")
    try:
        upload_guard.check(raw)
        with Image.open(io.BytesIO(raw), formats=["JPEG", "PNG", "WEBP"]) as im:
            if im.width * im.height > 20_000_000 or min(im.size) < 180:
                raise ValueError()
            im.draft("RGB", (1800, 1800))
            im.thumbnail((1800, 1800))
            pic = ImageOps.exif_transpose(im).convert("RGB")
            pic.info.clear()
            out = io.BytesIO()
            pic.save(out, "JPEG", quality=87, optimize=True)
    except Exception:
        raise ValueError("Use a valid JPEG, PNG or WebP at least 180 pixels on both sides and under 20 megapixels.") from None
    data = out.getvalue()
    key = hashlib.sha256(data).hexdigest()[:32]
    path = _photo_path(m["slug"], key)
    with sites._LOCK:
        path.parent.mkdir(exist_ok=True)
        if not path.exists():
            if len(list(path.parent.glob("*.jpg"))) >= 24:
                raise ValueError("This page already has 24 photos. Pick one from the library.")
            import tempfile
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as tmp:
                tmp.write(data)
            Path(tmp.name).replace(path)
    return {"photo": key}


def _photo(m, key):
    if not key:
        return ""
    path = _photo_path(m["slug"], key)
    if not path.is_file():
        raise ValueError("This photo is unavailable for this page. Choose another image.")
    return MIME + base64.b64encode(path.read_bytes()).decode("ascii")


def finish(m, h):
    if MARKER not in h:
        return h
    try:
        url = _photo(m, m["copy"].get("photo"))
    except (ValueError, OSError, HTTPException):
        url = ""
    return h.replace(MARKER, f'src="{url}"' if url else "hidden")


def form(m):
    from . import sites
    _supported(m)
    c, d = m["copy"], m.get("design") or {}
    layout = c.get("composition") or "letter"
    model = {k: c.get(k) or "" for k in FIELDS}
    model.update({k: list(c.get(k) or []) for k in ("bullets", "how", "for_who", "faq")})
    model["responses"] = list(c.get("responses") or c["bullets"])
    defaults = DS.PAIR.get(d.get("pair"))
    model.update({"structure":free.settings(c),
                  "headingFace":d.get("head_font","") if defaults and defaults[1]!=d.get("head_font") else "",
                  "bodyFace":d.get("body_font","") if defaults and defaults[3]!=d.get("body_font") else "",
                  "layout": layout, "mode": d.get("mode", "light"), "accent": d.get("accent", "#2255aa"),
                  "font": d.get("pair", "editorial"), "button": d.get("cta", "pill"), "photo": c.get("photo", ""),
                  "focus": c.get("focus", 50), "alt": c.get("alt", ""), "note": c.get("note", ""), "note_title": c.get("note_title", ""),
                  "order": c.get("sections") or ORDERS.get(layout, ORDERS["letter"]), "revision": revision(m)})
    directory = sites._dir(m["slug"]) / "photos"
    photos = [f.stem for f in sorted(directory.glob("*.jpg"), key=lambda p: p.stat().st_mtime, reverse=True)
              if re.fullmatch("[a-f0-9]{32}", f.stem)][:24]
    return {"model":model, "faces":DS.FONTS, "hasCalculator":c.get("experience") in ("appointments","learning","practice"),
            "openings":free.OPEN, "treatments":free.TREAT, "orders": ORDERS, "live": sites.is_live(m), "photos": photos,
            "layouts": {k: v for k, v in FORMATS.items() if k != "planner" or c.get("experience") != "service"},
            "fonts": {k: DS.FONTS[v[1]] + " + " + DS.FONTS[v[3]] for k,v in DS.PAIR.items()}, "buttons": DS.CTAS}


def _text(value, limit, old=None):
    from . import sites
    if not isinstance(value, str) or len(value) > max(limit, len(str(old or ""))):
        raise ValueError(f"Keep each line within {limit} characters.")
    if value == old:
        return value
    if sites._BAD_CLAIM.search(value):
        raise ValueError("Remove unsupported claims, pricing or countdown pressure before saving.")
    return sites._clean(value, limit) if value.strip() else ""


def prepare(m, data):
    _supported(m)
    if not isinstance(data, dict) or data.get("revision") != revision(m):
        raise ValueError("This page has changed. Reopen the editor to review the latest version.")
    result = copy.deepcopy(m)
    c = result["copy"]
    for k, limit in FIELDS.items():
        c[k] = _text(data.get(k, ""), limit, c.get(k))
        if not c[k].strip() and k in ("headline", "brand", "sub", "cta"):
            raise ValueError("Enter a brand, headline, description and button label.")
    for k in ("bullets", "how", "for_who", "faq"):
        lines = data.get(k)
        before = c.get(k) or []
        if not isinstance(lines, list) or len(lines) > max(8, len(before)):
            raise ValueError("Use up to eight items in a section.")
        if k == "faq":
            if not all(isinstance(x, dict) for x in lines):
                raise ValueError("Enter a question and answer.")
            c[k] = [{f: _text(x.get(f), n, before[i].get(f) if i < len(before) else None)
                     for f,n in (("q", 160), ("a", 500))} for i,x in enumerate(lines)]
            if any(not (x["q"] and x["a"]) for x in c[k]):
                raise ValueError("Complete or remove empty questions.")
        else:
            c[k] = [_text(v, 260, before[i] if i < len(before) else None) for i, v in enumerate(lines)]
            if not c[k] or not all(c[k]):
                raise ValueError("Keep at least one complete item for each list.")
    responses = data.get("responses")
    if c.get("responses") or data.get("layout") == "selector":
        if not isinstance(responses, list) or len(responses) > 12:
            raise ValueError("Enter a response for each path.")
        c["responses"] = [_text(x, 360) for x in responses]
        if data.get("layout") == "selector" and any(not x for x in c["responses"]):
            raise ValueError("Complete each response or remove the empty line.")
    if c.get("highlight") and c["highlight"].lower() not in c["headline"].lower():
        c["highlight"] = ""
    for key, options in (("layout", FORMATS), ("font", DS.PAIR), ("button", DS.CTAS), ("mode", ("light","tinted","dark"))):
        if not isinstance(data.get(key), str) or data[key] not in options:
            raise ValueError("Choose an available style in the editor.")
    if data["layout"] == "planner" and c.get("experience") == "service":
        raise ValueError("Choose a layout that matches the tools available on your page.")
    if not re.fullmatch("#[a-fA-F0-9]{6}", str(data.get("accent"))):
        raise ValueError("Choose a valid accent colour.")
    sections = data.get("order")
    if (not isinstance(sections, list) or not sections or not all(k in BLOCKS for k in sections)
            or len(set(sections)) != len(sections)):
        raise ValueError("Choose at least one section. Each section can appear once.")
    c.update(composition=data["layout"], sections=sections, note=_text(data.get("note", ""), 700),
             note_title=_text(data.get("note_title", ""), 90), alt=_text(data.get("alt", ""), 160))
    if "note" in sections and not (c["note"] and c["note_title"]):
        raise ValueError("Give your custom section a title and text.")
    c["experience"] = c.get("experience") or studio.profile("", c)
    focus = data.get("focus", 50)
    if type(focus) is not int or not 0 <= focus <= 100:
        raise ValueError("Choose a focal point from 0 to 100.")
    c["focus"] = focus
    key = data.get("photo") or ""
    if key and (not isinstance(key, str) or not _photo_path(m["slug"], key).is_file()):
        raise ValueError("Choose a photo uploaded for this page.")
    c["photo"] = key
    if c["composition"]=="freeform":
        free.validate(c,data)
    result["brand"] = c["brand"]
    old = m.get("design") or {}
    if any(data[k] != old.get(f) for k,f in (("font","pair"),("button","cta"),("accent","accent"),("mode","mode"))):
        pins = {k: old[k] for k in ("hero", "surface", "backdrop", "archetype") if k in old}
        pins.update(pair=data["font"], mode=data["mode"], accent=data["accent"], cta=data["button"])
        result["design"] = DS.generate({}, c["brand"], lock=pins)
    if data.get("headingFace") or data.get("bodyFace") or "headingFace" in data:
        pair = DS.PAIR[data["font"]]
        result["design"] = free.typefaces(result["design"],data.get("headingFace") or pair[1],data.get("bodyFace") or pair[3])
    c["accent"] = result["design"]["accent"]
    return result


def images(m, user):
    """The editor can only suggest finished images from this user's matching client."""
    from . import creative_jobs, creatives, client_memory, tenancy
    _supported(m)
    if m.get("username") != user.get("username") or "for_client" not in m:
        return []
    client = m["for_client"] or ""
    if client and not client_memory.get(user, client):
        return []
    workspace = tenancy.current()["id"] if tenancy.is_client() else None
    result = []
    for j in sorted(creative_jobs._view().values(), key=lambda row: row.get("created") or 0, reverse=True):
        if (j.get("tenant") != workspace or j.get("user") != user["username"] or (j.get("for_client") or "") != client
                or j.get("status") != "done" or j.get("kind") != "image" or j.get("preview")):
            continue
        name = j.get("file") or ""
        if not re.fullmatch(r"(?:hf|ad-)\d+[\w.-]*\.(?:jpe?g|png|webp)", name, re.I):
            continue
        if workspace and not creative_jobs.owned_by_current(name):
            continue
        path = creatives.path(name)
        if path and path.stat().st_size <= 6_000_000:
            result.append(name)
        if len(result) >= 12:
            break
    return result
