"""First-class Video Ad styles: presets, custom member direction, storyboards, and character continuity.

Member-facing labels never name a renderer. Planning is local and spends nothing.
"""
from __future__ import annotations

import re

ASPECTS = ("9:16", "16:9", "1:1")
MIN_SECONDS = 15
MAX_SECONDS = 180
BEAT_MIN = 1.5
BEAT_MAX = 5.0
GEN_MIN = 5
GEN_MAX = 15

STYLES = {
    "3d_animated_story": {
        "id": "3d_animated_story",
        "label": "3D animated story",
        "hint": "Cinematic 3D animated narrative with a dramatic hook, a multi-scene arc, and one consistent protagonist.",
        "character": True,
        "fast_cut": True,
        "dialogue": True,
        "captions_default": True,
        "treatment": "animation",
    },
    "ugc_presenter": {
        "id": "ugc_presenter",
        "label": "UGC presenter",
        "hint": "A realistic AI presenter talking to camera, like a handheld social clip.",
        "character": True,
        "fast_cut": False,
        "dialogue": True,
        "captions_default": True,
        "treatment": "cinematic",
    },
    "hybrid_story_to_lifestyle": {
        "id": "hybrid_story_to_lifestyle",
        "label": "Story to lifestyle",
        "hint": "A 3D animated story that turns into a live-action lifestyle montage.",
        "character": True,
        "fast_cut": True,
        "dialogue": True,
        "captions_default": True,
        "treatment": "animation",
    },
    "cinematic_product_demo": {
        "id": "cinematic_product_demo",
        "label": "Cinematic product demo",
        "hint": "High-production B-roll with a clear product and offer showcase.",
        "character": False,
        "fast_cut": False,
        "dialogue": False,
        "captions_default": True,
        "treatment": "cinematic",
    },
    "podcast_interview": {
        "id": "podcast_interview",
        "label": "Podcast interview",
        "hint": "Podcast or street-interview dialogue clips with two speakers.",
        "character": True,
        "fast_cut": False,
        "dialogue": True,
        "captions_default": True,
        "treatment": "animation",
    },
    "fast_cut_montage": {
        "id": "fast_cut_montage",
        "label": "Fast-cut montage",
        "hint": "Rapid 1–2 second kinetic shots with bold hook and call-to-action captions.",
        "character": False,
        "fast_cut": True,
        "dialogue": False,
        "captions_default": True,
        "treatment": "cinematic",
    },
    "custom": {
        "id": "custom",
        "label": "Custom style",
        "hint": "Any look you describe: animation, live action, mixed, or something new.",
        "character": True,
        "fast_cut": True,
        "dialogue": True,
        "captions_default": True,
        "treatment": "auto",
    },
}

_INFER = (
    ("hybrid_story_to_lifestyle", re.compile(
        r"\b(?:hybrid|story to lifestyle|animated.{0,40}(?:live[- ]action|lifestyle)|lifestyle montage)\b", re.I)),
    ("3d_animated_story", re.compile(
        r"\b(?:3d|pixar|animated story|animated narrative|cartoon story|zero[- ]to[- ]hero)\b", re.I)),
    ("ugc_presenter", re.compile(
        r"\b(?:ugc|talking[- ]head|presenter|spokesperson|selfie[- ]style)\b", re.I)),
    ("podcast_interview", re.compile(
        r"\b(?:podcast|street interview|interview style|two[- ]person interview)\b", re.I)),
    ("fast_cut_montage", re.compile(
        r"\b(?:fast[- ]cut|montage|kinetic|rapid cuts?)\b", re.I)),
    ("cinematic_product_demo", re.compile(
        r"\b(?:product demo|cinematic product|b[- ]roll|showcase)\b", re.I)),
    ("custom", re.compile(r"\b(?:custom style|in the style of my description)\b", re.I)),
)

_STORY_ROLES = (
    ("hook", "Open on a dramatic visual hook that stops the scroll."),
    ("problem", "Show the problem in the protagonist's world."),
    ("discovery", "Reveal the offer as the turning point."),
    ("transformation", "Show the change after the offer is in use."),
    ("cta", "Close on the invitation and a clean end frame."),
)

_BANNED = re.compile(
    r"\b(?:Higgsfield|Kling|Claude|GPT|Grok|Anthropic|OpenAI|xAI)\b",
    re.I,
)


def catalog():
    """Member-facing style list. No renderer names."""
    return [
        {"id": row["id"], "label": row["label"], "hint": row["hint"],
         "character": row["character"], "fast_cut": row["fast_cut"]}
        for row in STYLES.values()
    ]


def clamp_aspect(aspect, default="9:16"):
    a = str(aspect or default).strip()
    return a if a in ASPECTS else default


def clamp_seconds(seconds, default=15):
    try:
        n = int(seconds)
    except (TypeError, ValueError):
        n = int(default)
    return max(MIN_SECONDS, min(MAX_SECONDS, n))


def resolve(style=None, custom=None, text=None):
    """Return a style id. Unknown values fall back to inference, then cinematic demo."""
    raw = str(style or "").strip().lower().replace("-", "_").replace(" ", "_")
    aliases = {
        "3d": "3d_animated_story", "animated": "3d_animated_story", "animation": "3d_animated_story",
        "ugc": "ugc_presenter", "presenter": "ugc_presenter",
        "hybrid": "hybrid_story_to_lifestyle", "lifestyle": "hybrid_story_to_lifestyle",
        "cinematic": "cinematic_product_demo", "product": "cinematic_product_demo",
        "podcast": "podcast_interview", "interview": "podcast_interview",
        "montage": "fast_cut_montage", "fast_cut": "fast_cut_montage",
        "custom": "custom",
    }
    if raw in STYLES:
        return raw
    if raw in aliases:
        return aliases[raw]
    inferred = infer(text or custom or "")
    if inferred:
        return inferred
    if str(custom or "").strip():
        return "custom"
    return None


def infer(text):
    blob = str(text or "")
    for sid, rx in _INFER:
        if rx.search(blob):
            return sid
    return None


def spec(style):
    return dict(STYLES.get(style) or STYLES["cinematic_product_demo"])


def needs_character(style):
    return bool(spec(style).get("character"))


def wants_fast_cut(style):
    return bool(spec(style).get("fast_cut"))


def captions_default(style, aspect):
    if clamp_aspect(aspect) == "9:16":
        return True
    return bool(spec(style).get("captions_default"))


def clean_text(text, n=400):
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    t = _BANNED.sub("", t)
    return t[:n].strip()


def character_prompt(brief, style, custom=None):
    look = {
        "3d_animated_story": "Original cinematic 3D animated protagonist, appealing stylized features, consistent wardrobe, full-body three-quarter view, studio lighting, plain backdrop.",
        "hybrid_story_to_lifestyle": "Original cinematic 3D animated protagonist who can later appear in a live-action lifestyle world, consistent wardrobe, three-quarter view, plain backdrop.",
        "ugc_presenter": "Original fictional adult presenter, natural skin, casual wardrobe, looking at camera, simple indoor background, no logos.",
        "podcast_interview": "Original fictional adult interview guest, distinctive wardrobe, seated, three-quarter view, plain backdrop.",
        "custom": "Original fictional protagonist matching the member's described style, consistent wardrobe, three-quarter view, plain backdrop.",
    }.get(style, "Original fictional protagonist, consistent wardrobe, three-quarter view, plain backdrop.")
    extra = clean_text(custom or "", 180)
    subject = clean_text(brief, 280)
    return clean_text(f"{look} Offer context: {subject}. {extra} No text, no logos, no real people.", 700)


def _split_seconds(total, n):
    n = max(1, int(n))
    total = max(n, int(total))
    base, rem = divmod(total, n)
    return [base + (1 if i < rem else 0) for i in range(n)]


def _roles_for(style, seconds):
    if style == "fast_cut_montage":
        n = max(5, min(12, int(round(seconds / 2.0))))
        return [("beat", f"Kinetic shot {i + 1}: a crisp visual beat of the offer in motion.") for i in range(n)]
    if style == "ugc_presenter":
        return [
            ("hook", "Presenter opens with a direct hook to camera."),
            ("problem", "Presenter names the everyday problem."),
            ("cta", "Presenter delivers the invitation to camera."),
        ]
    if style == "podcast_interview":
        return [
            ("hook", "Host asks a sharp opening question."),
            ("problem", "Guest describes the problem in one beat."),
            ("discovery", "Host and guest land on the offer."),
            ("cta", "Guest closes with the invitation."),
        ]
    if style == "cinematic_product_demo":
        return [
            ("hook", "Open on a cinematic product detail."),
            ("demo", "Show the product or offer in use."),
            ("cta", "Hold on the finished result and invitation."),
        ]
    if style == "hybrid_story_to_lifestyle":
        return list(_STORY_ROLES[:4]) + [
            ("montage", "Transition into a live-action luxury lifestyle montage of the result."),
            ("cta", "Close on the invitation over the lifestyle end frame."),
        ]
    return list(_STORY_ROLES)


def _dialogue_for(style, role, brief, index):
    offer = clean_text(brief, 80) or "this offer"
    lines = {
        "hook": f"Wait. This changes how {offer} feels.",
        "problem": "The old way kept slowing everything down.",
        "discovery": f"Then {offer} made the next step obvious.",
        "transformation": "Now the work looks the way it should.",
        "montage": "This is the life the offer is built for.",
        "cta": "Get started below.",
        "demo": f"Here is {offer}, up close.",
        "beat": f"{offer}.",
    }
    if style == "podcast_interview":
        speaker = "A" if index % 2 == 0 else "B"
        return speaker, lines.get(role, lines["cta"])
    if style in ("ugc_presenter", "3d_animated_story", "hybrid_story_to_lifestyle", "custom"):
        return "A", lines.get(role, lines["cta"])
    return "", lines.get(role, "")


def scene_prompt(scene, style, brief, custom=None, character=False):
    look = {
        "3d_animated_story": "Cinematic 3D animated feature look, expressive faces, rich lighting, consistent protagonist.",
        "hybrid_story_to_lifestyle": (
            "Live-action cinematic lifestyle footage, natural light, premium locations."
            if scene.get("role") in ("montage", "cta") and scene.get("live_action")
            else "Cinematic 3D animated feature look, consistent protagonist."
        ),
        "ugc_presenter": "Handheld UGC framing, fictional presenter speaking to camera, natural room light.",
        "cinematic_product_demo": "High-production commercial B-roll, precise product detail, motivated camera move.",
        "podcast_interview": "Podcast or street-interview framing, two fictional speakers, natural conversation.",
        "fast_cut_montage": "Kinetic commercial shot, bold composition, one clear action.",
        "custom": clean_text(custom or "Match the member's described visual style.", 180),
    }.get(style, "Premium social ad footage.")
    hold = "Keep the same protagonist, wardrobe, colours and lighting as the reference." if character else "Keep lighting and palette consistent."
    return clean_text(
        f"{look} {scene.get('direction') or ''} Offer: {clean_text(brief, 220)}. {hold} "
        "No on-screen text, no logos, no real people.",
        850,
    )


def storyboard(style, brief, seconds=15, aspect="9:16", custom=None, hook=None, cta=None):
    """A timed multi-scene plan with dialogue, captions, generation clips, and fast-cut beats."""
    style = resolve(style, custom, brief) or "cinematic_product_demo"
    seconds = clamp_seconds(seconds)
    aspect = clamp_aspect(aspect)
    roles = _roles_for(style, seconds)
    lengths = _split_seconds(seconds, len(roles))
    scenes = []
    t = 0.0
    for i, ((role, direction), dur) in enumerate(zip(roles, lengths)):
        speaker, line = _dialogue_for(style, role, brief, i)
        live = style == "hybrid_story_to_lifestyle" and role in ("montage", "cta")
        scene = {
            "n": i + 1,
            "role": role,
            "seconds": int(dur),
            "start": round(t, 2),
            "direction": direction,
            "speaker": speaker,
            "line": line,
            "caption": clean_text(line or direction, 72),
            "live_action": live,
        }
        scene["prompt"] = scene_prompt(scene, style, brief, custom, character=needs_character(style) and not live)
        scenes.append(scene)
        t += dur
    hook_text = clean_text(hook or (scenes[0]["caption"] if scenes else "Watch this"), 48)
    cta_text = clean_text(cta or "GET STARTED BELOW", 40)
    clips = generation_clips(scenes)
    beats = fast_cut_beats(scenes) if wants_fast_cut(style) else [
        {"scene": s["n"], "seconds": float(s["seconds"]), "start": s["start"]} for s in scenes
    ]
    script = " ".join(s["line"] for s in scenes if s.get("line"))
    return {
        "style": style,
        "label": spec(style)["label"],
        "custom": clean_text(custom or "", 240),
        "aspect": aspect,
        "seconds": seconds,
        "hook": hook_text,
        "cta": cta_text,
        "character": needs_character(style),
        "fast_cut": wants_fast_cut(style),
        "dialogue": bool(spec(style).get("dialogue")),
        "scenes": scenes,
        "clips": clips,
        "beats": beats,
        "script": script,
        "captions": captions_default(style, aspect),
    }


def generation_clips(scenes):
    """Map story scenes onto generation clips of 5–15 seconds."""
    clips = []
    for scene in scenes:
        left = max(GEN_MIN, int(scene["seconds"]))
        # Keep the planned story length for the edit; generate at least GEN_MIN so the quality gate can pass.
        planned = int(scene["seconds"])
        while left > 0:
            take = min(GEN_MAX, left)
            if take < GEN_MIN:
                take = GEN_MIN
            clips.append({
                "scene": scene["n"],
                "seconds": take,
                "planned": planned,
                "prompt": scene["prompt"],
                "role": scene["role"],
                "live_action": bool(scene.get("live_action")),
                "line": scene.get("line") or "",
            })
            left -= take
            planned = 0
    return clips


def fast_cut_beats(scenes, beat=2.0):
    """Split each scene into crisp 1.5–5s visual beats."""
    beat = min(BEAT_MAX, max(BEAT_MIN, float(beat)))
    out = []
    t = 0.0
    for scene in scenes:
        left = float(scene["seconds"])
        while left > 0.05:
            take = min(beat, left)
            if left - take > 0 and left - take < BEAT_MIN:
                take = left
            if take > BEAT_MAX:
                take = BEAT_MAX
            out.append({"scene": scene["n"], "seconds": round(take, 2), "start": round(t, 2)})
            t += take
            left -= take
    return out


def public_board(board):
    if not board:
        return None
    keep = ("style", "label", "custom", "aspect", "seconds", "hook", "cta", "character",
            "fast_cut", "dialogue", "script", "captions")
    out = {k: board.get(k) for k in keep}
    out["scenes"] = [
        {k: s.get(k) for k in ("n", "role", "seconds", "caption", "speaker", "line")}
        for s in board.get("scenes") or []
    ]
    return out
