"""Narrow chat requests with explicit duration, placement or a saved image."""
import contextvars
import re

STILLS = contextvars.ContextVar("stills_only", default=None)   # the static_spec of the request being built (agent.t_build -> full_build)


def stills_only(items, count=None):
    """An ad package for a still-image request: no video cards, and only as many as were asked for."""
    stills = [x for x in items or [] if (x or {}).get("kind") != "video"]
    return stills[:count] if count else stills


def static_spec(text):
    t = " ".join((text or "").lower().split())
    if re.search(r"\brender options?\b", t):
        return None
    if not re.search(r"\b(?:make|design|create|generate|render|build|produce|give me|i (?:need|want))\b", t):
        return None
    positive = re.sub(r"\b(?:without|no|not a|instead of)\s+(?:a\s+)?(?:video|motion|reel)s?\b", "", t)
    if re.search(r"\b(?:video|motion|reel)s?\b|\b(?:do not|don't|never)\s+(?:make|create|generate|render)\b", positive):
        return None
    found = re.search(r"\b(?:(static|still|image)\s+(?:(?:meta|facebook|instagram|image|feed|single|paid|social)\s+){0,3}ads?|ad images?)\b", t)
    if not found or re.match(r"\s+(?:copy|ideas?|concepts?|prompts?|hooks?|scripts?|captions?)\b", t[found.end():]):
        return None
    # Prices, dimensions and placement ratios aren't quantities.
    prefix = re.sub(r"[$£€]\s*[\d,.]+[km]?|\b\d+\s*[:x×]\s*\d+\b", "", t[:found.start()])
    counts = re.findall(r"\b(\d+|one|two|three|four|five|six)\b(?![.,]\d)", prefix)
    value = counts[-1] if counts else ("3" if found[0].endswith("s") else "1")
    count = int(value) if value.isdigit() and len(value)<3 else (0 if value.isdigit() else "zero one two three four five six".split().index(value))
    aspect = re.search(r"\b(4:5|9:16|1:1|16:9)\b",t)
    return {"count": max(1,min(count,6)), "aspect": aspect[0] if aspect else "4:5"}


def animate(text):
    return bool(re.fullmatch(r"(?:please )?animate (?:this|the last|that) (?:image|photo|picture)"
                             r"(?: (?:for |into (?:a )?)?\d{1,2}[- ]?(?:s|seconds?)(?: (?:clip|video))?)?[.! ]*",
                             text.strip(), re.I))


def order(text):
    """Optional comparison and selection, with no endpoint names in either direction."""
    if not text or len(text) > 180:
        return None
    parsed = re.fullmatch(
        r"(?:(show(?: me)? render options (?:for|to)) )?(.+?)(?: using render option (\d{1,3}))?[.! ]*",
        text.strip(), re.I)
    if not parsed:
        return None
    show, phrase, number = parsed.groups()
    command = phrase.lower()
    if not (show or number) and re.fullmatch(
            r"(?:please )?(?:make|create|generate|render)(?: me)? (?:a )?15[- ]?(?:seconds?|s) "
            r"4k (?:video ad|film|video)(?: (?:in )?16:9)?(?: with sound)?", command):
        return {"mode": "text_video", "kind": "video", "command": phrase,
                "compare": False, "number": None, "cinema_4k": True}
    if animate(command):
        mode = "animate"
    elif re.fullmatch(r"make (?:a )?variation of (?:this|the last) video", command):
        mode = "video_reference"
    elif command == "use this image as a style reference for a video":
        mode = "reference"
    elif command == "transition between my last two images":
        mode = "keyframes"
    elif re.fullmatch(r"make (?:a |an )?(?:static|image) ad", command) and (show or number):
        mode = "static"
    elif re.fullmatch(
            r"(?:please )?(?:make|create|generate|render)(?: me)? (?:a |an )?\d{1,3}[- ]?(?:minutes?|mins?|seconds?|secs?|s)"
            r" (?:vsl|video sales letter|video ad)(?: (?:with|without) sound)?", command):
        mode = "text_video"
    else:
        return None
    return {"mode": mode, "kind": "image" if mode == "static" else "video",
            "command": phrase, "compare": bool(show), "number": int(number) if number else None}


def request(text):
    if not text or len(text) > 180:
        return None
    from . import dm_reply   # v5 P0-2: a pasted message never orders a picture or a clip
    if dm_reply.about_a_message(text) and not dm_reply.orders_media(text):
        return None
    stills = static_spec(text)
    # A single explicitly requested image uses the ordinary image tool.
    # Static campaigns (including a single static Meta placement) use ad-set composition.
    if stills and stills["count"] == 1 and re.search(r"(?i)\b(?:an?|one|1) (?:(?:image|still) ad|ad image)\b", text):
        return {"tool": "creative", "kind": "image", "prompt": text, "aspect": stills["aspect"]}
    if stills:
        return {"tool": "build", "skill": "ads", "request": text}
    spec = order(text)
    if spec:
        return {"tool": "creative", "kind": spec["kind"], "prompt": text}
    return None


DIRECTIONS = {
    "animate": "Animate the supplied image with a slow camera move and natural motion. Preserve the subject, lighting and composition.",
    "reference": "Use the supplied image as a style reference. Match its colour, texture and light in an original scene.",
    "video_reference": "Use the supplied clip as a reference. Create a new variation with the same subject and pacing.",
    "keyframes": "Start on the first image and move smoothly to the second, with a continuous camera move.",
}


def thread_references(user, thread_id, mode):
    """Only unambiguous, delivered media in this chat and the active client."""
    from . import agent, creative_jobs, member_context
    if not thread_id or mode not in DIRECTIONS:
        return []
    kind = "video" if mode == "video_reference" else "image"
    media = [row for row in agent.library(user)
             if row.get("type") == "creative" and row.get("kind") == kind
             and str(row.get("thread_id")) == str(thread_id)]
    count = 2 if mode == "keyframes" else 1
    if len(media) < count:
        return []
    for row in media[:count]:
        if (not row.get("message_id") or row.get("status") != "done"
                or row.get("aspect") not in ("9:16", "16:9", "1:1")
                or row["aspect"] != media[0]["aspect"]
                or sum(r["message_id"] == row["message_id"] for r in media) != 1
                or not creative_jobs.can_reference(row["id"], user["username"], member_context.FOR_CLIENT.get())):
            return []
    return list(reversed(media[:count]))


def choices(spec, seconds, aspect):
    """Only quote registered adapters with the requested input role, length and placement."""
    from . import higgsfield_registry as registry
    video_ref = spec["mode"] == "video_reference"
    mode = "reference" if video_ref else spec["mode"]
    if spec["kind"] == "video" and not 3 <= seconds <= 15:
        return []
    paths = registry.ranking(spec["kind"], mode, seconds or 1, aspect, premium=True,
                             with_audio=registry.requests_audio(spec["command"]), video_input=video_ref)
    if mode == "keyframes":
        paths = [p for p in paths if registry.ENTRIES[p]["capabilities"][0] in ("animate", "keyframes")]
    return paths


def menu(spec, options, seconds, aspect):
    from . import higgsfield_registry as registry
    if not options:
        return "No matching render option. Try a five-second vertical clip or a square image. Nothing was charged."
    lines = [f"Choose a render for {aspect}" + (f" · {seconds} seconds" if seconds else "") + "."]
    for i, path in enumerate(options, 1):
        row = registry.ENTRIES[path]
        quote = registry.quote(path, seconds or 1)
        resolutions = row["fields"].get("resolution", {}).get("enum", [])
        size = next((value for value in ("1080p", "2k", "4k", "720p") if value in resolutions), "")
        if row.get("mode") in ("4k", "4k_i2v"):
            size = "4K"
        info = [f"Option {i}", size, f'{quote["credits"]:g} credits']
        if spec["kind"] == "video" and "native_audio" in row["capabilities"] and row.get("mode") not in ("std", "std_i2v"):
            info.insert(-1, "with sound" if registry.requests_audio(spec["command"]) else "sound available")
        lines.append(" · ".join(x for x in info if x))
    lines.append(f'For example, type “{spec["command"]} using render option 1”. You’ll review the cost before anything starts.')
    return "\n\n".join(lines)
