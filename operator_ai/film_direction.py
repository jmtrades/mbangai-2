"""Resolve the client's film identity and direct each new concept independently."""

from functools import lru_cache
import hashlib
from pathlib import Path
import random
import re
from PIL import ImageFont

from . import brand_kit, design_system as design, member_context as mc

LAYOUTS = ("Open", "Centre", "Side rule", "Highlight", "Lower third", "End aligned")
ENTRIES = ("Fade", "Cut", "Rise", "Slide", "Dissolve")
SCALES = ("Compact", "Standard", "Large")
FONT_DIR = Path(__file__).parent / "static" / "fonts"
OPTIONS = {
    "head": design.FONTS,
    "body": design.FONTS,
    "layout": LAYOUTS,
    "entry": ENTRIES,
    "scale": SCALES,
}
# The camera brief is shared by the writer and the footage order. Keep entire
# clauses intact in the provider's prompt budget and avoid conflicting lenses.
DIRECTIONS = {
    "detail": (
        ("Raking side light", "an extreme detail", "a full reveal"),
        ("Moving reflections", "the reflected scene", "the actual object"),
        ("Soft window light", "the edge of the material", "a change in its surface"),
        (
            "Narrow backlight",
            "the outline against glass",
            "a highlight tracing the edge",
        ),
        ("Diffuse overhead light", "a material in motion", "the way it settles"),
    ),
    "process": (
        ("Available light", "a real obstacle", "the deciding step"),
        ("Even workshop light", "a tool already moving", "the detail it changes"),
        ("Strong natural shadows", "the finished work", "the step that explains it"),
        (
            "Low light across the bench",
            "a flaw seen in profile",
            "the same area after correction",
        ),
        (
            "Soft daylight",
            "the user's point of view",
            "what changes when the method is applied",
        ),
        ("Open shade", "two options side by side", "the difference that matters"),
        (
            "Overhead task light",
            "the parts laid out",
            "the first two pieces coming together",
        ),
    ),
    "rhythm": (
        ("Hard rim light", "motion entering the frame", "a precise stop"),
        ("Bright daylight", "a pause before motion", "the repeated movement"),
        ("High contrast light", "an off-axis close-up", "a wider matching shape"),
        ("Grazing sunlight", "the ground just before impact", "the rebound"),
        (
            "Late afternoon light",
            "a wide view of a moving subject",
            "its shadow keeping pace",
        ),
    ),
    "space": (
        ("Blue hour", "a view through a gap", "the complete space"),
        ("Low morning sun", "a wide establishing view", "a small lived-in detail"),
        ("Soft skylight", "a foreground silhouette", "a change of depth"),
        ("Afternoon sun", "the texture underfoot", "the route through the space"),
        ("Mixed practical lights", "a reflection in a doorway", "the room beyond it"),
    ),
}


def _named(value):
    name = re.sub("[^a-z0-9]", "", str(value).casefold())
    return next(
        (
            key
            for key, label in design.FONTS.items()
            if name in (key, re.sub("[^a-z0-9]", "", label.casefold()))
        ),
        None,
    )


def validate(raw):
    if not isinstance(raw, dict):
        raise ValueError("Choose a title treatment.")
    for key, values in OPTIONS.items():
        if not isinstance(raw.get(key), str) or raw[key] not in values:
            raise ValueError(
                "Choose a supported title font, layout, entrance and size."
            )
    return {k: raw[k] for k in OPTIONS}


def identity(user, facts, brief, avoid="", *, saved=None, used=()):
    name = mc._who(user)
    kit = brand_kit.active_design(name, facts)
    label = facts.get("business_name") or kit.get("name") or ""
    # The seed stays private. Two client profiles with identical briefs can
    # select different typography without sending personal identifiers out.
    from . import tenancy

    workspace = (tenancy.current() or {}).get("id", "")
    seed = hashlib.sha256(
        f"{workspace}|{name}|{mc.FOR_CLIENT.get()}|{label}".encode()
    ).hexdigest()
    brand_rng = random.Random(seed)
    look = " ".join(
        str(x or "")
        for x in (facts.get("brand_style"), kit.get("vibe"), facts.get("tone"))
    )
    style = (
        "Editorial"
        if re.search(
            r"luxury|editorial|serif|understated|refined",
            re.sub(r"sans[- ]?serif", "sans", look, flags=re.I),
            re.I,
        )
        else "Bold"
        if re.search(r"bold|sport|high.energy|electric|playful", look, re.I)
        else "Clean"
    )
    accent = re.search(r"#[0-9a-fA-F]{6}\b", look)
    accent = accent[0] if accent else (kit.get("colours") or {}).get("accent")
    colors = design.generate(facts, brand=seed, named_colour=accent)
    fonts = kit.get("fonts") or {}
    heading = _named(fonts.get("heading"))
    body = _named(fonts.get("body"))
    if not heading:
        heading = next(
            (
                key
                for key, title in design.FONTS.items()
                if re.search(r"\b" + re.escape(title) + r"\b", look, re.I)
            ),
            None,
        )
    # A member's choice in their last film is the default for this
    # client only. A supported typeface in the current kit wins.
    if saved:
        heading = heading or _named(saved.get("head"))
        body = body or _named(saved.get("body"))
    serif = [
        k
        for k in design.FONTS
        if any(p[1] == k and p[2] == "serif" for p in design.PAIRS)
    ]
    # Missing art direction should not funnel every new studio into the
    # same few neutral pairs. Bias towards the profile match, retaining
    # complete, designed pairs and a stable identity across briefs.
    if (
        not heading
        and style == "Clean"
        and not facts.get("brand_style")
        and not kit.get("vibe")
    ):
        pairs = [pair for pair in design.PAIRS if pair[1] not in used] or design.PAIRS
        pair = brand_rng.choices(
            pairs,
            weights=[4 if pair[1] == colors["head_font"] else 1 for pair in pairs],
        )[0]
        heading = pair[1]
        body = body or pair[3]
        if pair[2] == "serif":
            style = "Editorial"
        elif pair[0] in ("expressive", "statement", "heavy", "direct", "grotesk"):
            style = "Bold"
    if style == "Editorial":
        head = heading or brand_rng.choice(serif)
        layouts, entries = ["Centre", "Open", "End aligned"], ["Dissolve", "Fade"]
    elif style == "Bold":
        head = heading or brand_rng.choice(
            ["archivo", "bricolage", "syne", "intertight", "spacegrotesk", "rubik"]
        )
        layouts, entries = (
            ["Highlight", "Side rule", "Lower third"],
            ["Cut", "Slide", "Rise"],
        )
    else:
        head = heading or colors["head_font"]
        layouts, entries = (
            ["Open", "Side rule", "Lower third", "End aligned"],
            ["Fade", "Rise", "Slide"],
        )
    if not heading and head in used:
        pool = (
            serif
            if style == "Editorial"
            else [key for key in design.FONTS if key not in serif]
        )
        remaining = [key for key in pool if key not in used]
        if remaining:
            head = brand_rng.choice(remaining)
    body = body or next(
        (p[3] for p in design.PAIRS if p[1] == head), colors["body_font"]
    )
    rng = random.Random(f"{seed}|{brief}|{avoid}")

    def alternative(key, options):
        return rng.choice(
            [v for v in options if v != (saved or {}).get(key)] or options
        )

    titles = dict(
        head=head,
        body=body,
        layout=alternative("layout", layouts),
        entry=alternative("entry", entries),
        scale="Large" if style == "Bold" else "Standard",
    )
    focus = " ".join((brief, facts.get("offer", ""), facts.get("niche", "")))
    category = next(
        (
            kind
            for pattern, kind in (
                (r"dance|tango|sport|athlet|gym|performance|running|boxing", "rhythm"),
                (r"property|architect|interior|hotel|tour|destination|travel", "space"),
                (
                    r"perfume|scent|fragrance|jewell?ery|watch|cosmetic|skin|texture|macro",
                    "detail",
                ),
            )
            if re.search(r"\b(?:" + pattern + ")", focus, re.I)
        ),
        "process",
    )
    light, start, end = rng.choice(DIRECTIONS[category])
    return dict(
        titles=titles,
        style=style,
        accent=accent if design._hexok(accent) else colors["accent"],
        direction=f"{light}. From {start} to {end}.",
        category=category,
    )


@lru_cache(maxsize=96)
def _data(key):
    # Reuse immutable font data only. A variable font's axes are mutable.
    if key not in design.FONTS:
        raise ValueError("Unknown typeface.")
    return (FONT_DIR / (key + ".woff2")).read_bytes()


def load_font(key, size, weight, text, fallback):
    import io

    try:
        font = ImageFont.truetype(io.BytesIO(_data(key)), size)
        try:
            axes = font.get_variation_axes()
        except OSError:
            axes = []
        if axes:
            font.set_variation_by_axes(
                [
                    max(a["minimum"], min(weight, a["maximum"]))
                    if a["name"] == b"Weight"
                    else a["default"]
                    for a in axes
                ]
            )
        # Web fonts are Latin subsets. Check non-ASCII glyphs and use the
        # server's broader font when the client writes in another script.
        if text.isascii():
            return font
        missing = bytes(font.getmask("\uffff"))
        if all(
            bytes(font.getmask(ch)) != missing
            for ch in set(text)
            if not ch.isascii() and not ch.isspace()
        ):
            return font
    except (OSError, ValueError):
        pass
    return ImageFont.truetype(fallback, size)
