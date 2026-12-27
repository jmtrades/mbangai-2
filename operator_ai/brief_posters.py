"""Type-led campaign drafts for a supplied brief without usable photography.

Compose in the same editable units as the other creative sets. Keep complete
statements from the brief, never replace an uploaded photograph with a graphic.
"""
from __future__ import annotations

import re
from pathlib import Path

from . import ad_design as colour, cta_dest, deck_design as deck

NAMES = {
    "masthead": "Cover story",
    "column": "Sidebar",
    "specimen": "Type study",
    "broadsheet": "Field notes",
    "bordered": "Invitation",
    "fold": "Folded card",
    "rhythm": "Pattern study",
    "inset": "Window",
}


def _public(text):
    # The workspace badge belongs in the editor, never on customer artwork.
    return re.sub(r"^DEMO(?:\s*[:|–—-]\s*|\s+|$)", "", str(text or "").strip())


def _distinct(lines):
    seen = set()
    for raw in lines:
        if not isinstance(raw, str):
            continue
        text = " ".join(_public(raw).split())
        key = text.casefold().strip(" .?!")
        if key and key not in seen and not deck.JUNK.search(text):
            seen.add(key)
            yield text


def concepts(copy, seed, nonce):
    """Choose a reading order from the actual material, then vary the art direction."""
    if not copy.get("grounded"):
        return {}
    facts = copy.get("campaign")
    if not isinstance(facts, dict):
        facts = {}

    def entries(seq):
        return seq if isinstance(seq, (tuple, list)) else ()

    steps = list(_distinct([*entries(facts.get("steps")), *entries(copy.get("bullets"))]))
    offer = _public(copy.get("offer"))
    points = list(_distinct([*entries(facts.get("questions")), copy.get("headline"), *steps, *entries(facts.get("items"))]))
    if len(points) < 3 or not offer:
        return {}
    # One point per design, rotating through the brief on a repeat request.
    offset = nonce % len(points)
    points = points[offset:] + points[:offset]
    order = sorted(NAMES, key=lambda name: deck._seed(seed, name))
    choices = {}
    subject = " ".join([offer, str(copy.get("eyebrow") or ""), *points])
    motif = _subject(subject) if not nonce else ""
    for i, point in enumerate(points[:len(order)]):
        eligible = list(order)
        if point.endswith("?"):
            eligible.sort(key=lambda k: k not in ("masthead", "inset", "fold"))
        elif len(point) > 60:
            eligible.sort(key=lambda k: k not in ("broadsheet", "masthead", "specimen"))
        elif point == offer:
            eligible.sort(key=lambda k: k not in ("bordered", "rhythm", "column"))
        key = _COVER.get(motif, eligible[0]) if i == 0 else eligible[0]
        order.remove(key)
        supporting = [s for s in steps if s.casefold().strip(".") != point.casefold().strip(".")]
        if point != offer and offer not in supporting:
            supporting.insert(0, offer)
        choices[key] = (point, supporting, deck._seed(seed, key, i), motif if i == 0 else "")
    return choices


# Draw only objects named or strongly implied by the brief. Each one has
# its own safe area, measured in slide units, for all three export sizes.
_COVER = {"weights": "rhythm", "shelf": "inset", "arch": "column",
          "journal": "specimen", "files": "masthead", "paper": "fold"}


def _subject(text):
    for pattern, motif in (
        (r"workouts?|barbells?|weightlifting|strength training|lifting weights", "weights"),
        (r"skin ?care|cosmetics?|serums?|moisturisers?|moisturizers?", "shelf"),
        (r"architecture|architectural|real estate|properties|property", "arch"),
        (r"traders?|trading|journals?|notebooks?", "journal"),
        (r"shortlist|files?|portfolios?|prospecting|pipeline", "files"),
        (r"signature|delegation|paperwork|contracts?|proposals?", "paper"),
    ):
        if re.search(r"\b(?:" + pattern + r")\b", text, re.I):
            return motif
    return ""


def _art(s, motif, x, y, width, height, ink, bg, accent):
    """Make vector artwork with the same editable shapes in every export."""
    def shape(a, b, w, h, fill=ink, r=0):
        s.rect(x + a*width, y + b*height, w*width, h*height, fill, r=r)
    if motif == "weights":
        shape(0, .46, 1, .08)
        for pos in (.14, .80):
            for dx, top in ((-.07, .19), (0, .03), (.07, .19)):
                shape(pos+dx, top, .06, 1-2*top, ink, 5)
        for pos in (.32, .60):
            shape(pos, .46, .08, .08, accent)
    elif motif == "shelf":
        for pos, wide, high, cap in ((.11,.23,.4,.10),(.41,.18,.76,.16),(.67,.18,.58,.29)):
            neck = wide if wide>.2 else .08
            shape(pos+(wide-neck)/2, .94-high-cap, neck, cap-.02, ink, 2)
            shape(pos, .94-high, wide, high, ink, 7)
            shape(pos+.016, .94-high*.72, wide-.032, high*.43, bg)
            shape(pos+.048, .94-high*.54, wide-.096, .018, ink)
        shape(.02, .96, .96, .016)
    elif motif == "arch":
        for step in range(4):
            dx = step*.10
            color = (ink, bg, accent, bg)[step]
            shape(dx, .12+dx*.60, 1-dx*2, .88-dx*.60, color, width/2-dx*width)
            shape(dx, .12+dx*.60+width/(2*height), 1-dx*2, .88-dx*.60-width/(2*height), color)
        shape(.49, .36, .02, .64, ink)
    elif motif == "journal":
        for pos in (.1,.51):
            shape(pos, .04, .39, .9, ink, 6)
            for j in range(5):
                shape(pos+.06, .22+.12*j, .27, .02, bg)
        shape(.75,.04,.04,.96,accent)
    elif motif == "files":
        for i, fill in enumerate((ink,accent,bg)):
            shape(.04+i*.31, .06+i*.24, .27, .32, fill, 6)
            shape(.04, .23+i*.24, .90, .28, fill, 6)
        shape(.04,.95,.90,.025,ink)
    elif motif == "paper":
        for i in range(3):
            pos = .04+i*.09
            shape(pos,pos,.68,.70,bg,3)
            shape(pos+.02,pos+.02,.64,.66,ink,2)
        for i in range(3):
            shape(.33,.42+i*.10, .44 if i < 2 else .23, .025, bg)


def draw(theme, copy, w, h, brand, kind, point, supporting, seed, motif=""):
    palette = theme["P"]
    deep, accent, soft = palette["band"], palette["accent"], palette["soft"]
    paper = palette["paper"] if theme["mode"] == "light" else "#fffaf1"
    field = {"masthead": paper, "column": deep, "specimen": accent,
             "broadsheet": soft, "bordered": paper, "fold": deep,
             "rhythm": paper, "inset": accent}[kind]
    canvas = deck._Slide(theme, field, w, h)
    margin = 34 + (seed % 4) * 3
    width = w - 2 * margin
    audience = copy.get("eyebrow")
    offer = _public(copy.get("offer"))
    name = _public(brand) or (_public(audience) if audience and audience != point else offer)
    logo = theme.get("logo")
    centered = kind in ("bordered", "inset")
    align = "c" if centered else "l"
    # Title boxes, supporting text and the action each have their own reserved
    # space. If a phrase cannot fit, the regular scene checker rejects the draft.
    def text(x, y, span, height, words, size, bg, role="body", pos="l", bold=False):
        if not words:
            return y
        head = role == "title"
        floor = 20 if head else 12
        sizes = tuple(range(max(size, floor), floor, -2)) + (floor,)
        return canvas.text(x, y, span, words, sizes, colour.on(bg), bg, head or bold, head,
                           align=pos, hmax=height, role=role)

    def lines(x, y, span, height, bg, count):
        """A rhythm of rules with no scale, quantities or suggested performance data."""
        unit = span / count
        for i in range(count):
            canvas.rect(x + i * unit, y, unit * (.2 + .6 * i / count), height, bg)

    x, y, span, bottom = margin, 98, width, h - 114
    bg = field
    label_bg = field
    action_bg = field
    action_x = margin
    action_span = width
    if motif == "files":
        _art(canvas, motif, margin-12, 79, width+24, h*.16, colour.on(paper), paper, accent)
        y = 96 + h*.16
        canvas.rect(0, h-90, w, 90, deep)
        action_bg = deep
    elif kind == "masthead":
        canvas.rect(margin, 80, width, 6, accent)
        canvas.rect(margin, 91, width, 1, accent)
        y = 106
        canvas.rect(0, h - 90, w, 90, deep)
        action_bg = deep
    elif kind == "column":
        rail = 153 if motif == "arch" else 88 if len(point) < 44 else 64
        canvas.rect(0, 0, rail, h, accent)
        if motif:
            _art(canvas, motif, 10, h*.10, rail-20, h*.9, colour.on(accent), accent, deep)
        else:
            lines(12, 0, rail - 24, h, colour.on(accent), 5 + seed % 7)
        x, span = rail + margin, width - rail
        action_x, action_span = x, span
    elif kind == "specimen":
        bar = round((.33 if motif else .22) * h)
        canvas.rect(0, 0, w, bar, deep)
        label_bg = deep
        if motif:
            _art(canvas, motif, margin, 72, width, bar-92, colour.on(deep), deep, accent)
        else:
            lines(margin, bar - 30, width, 16, colour.on(deep), 26 + seed % 27)
        y = bar + 22
    elif kind == "broadsheet":
        cut = int(h * .51)
        canvas.rect(0, 0, w, cut, paper)
        bg = label_bg = paper
        bottom = cut - 15
    elif kind == "bordered":
        canvas.rect(16, 16, w - 32, h - 32, paper, line=accent)
        canvas.rect(23, 23, w - 46, h - 46, paper, line=accent)
        canvas.rect(w / 2 - 20, 93, 40, 2, accent)
        x, span = margin + 15, width - 30
        y = 109
    elif kind == "fold":
        cut = int(h * .64)
        canvas.rect(0, cut, w, h - cut, accent)
        bottom, action_bg = cut - 20, accent
        if motif:
            _art(canvas, motif, w-177, cut+12, 156, h-cut-26, colour.on(accent), accent, deep)
            action_span = width-140
    elif kind == "rhythm":
        cut = int(.28 * h)
        canvas.rect(0, 0, w, cut, accent)
        label_bg = accent
        if motif:
            _art(canvas, motif, margin, 76, width, cut-96, colour.on(accent), accent, deep)
        else:
            lines(margin, 80, width, cut - 80, colour.on(accent), 8 + seed % 12)
        y = cut + 16
    elif motif == "shelf":
        cut = int(h * .39)
        canvas.rect(0, cut, w, h-cut, paper)
        _art(canvas, motif, margin+25, 76, width-50, cut-87, colour.on(accent), accent, deep)
        y, bg, action_bg = cut+14, paper, paper
    else:
        canvas.rect(22, 85, w - 44, h - 178, paper, r=round(w * .05))
        x, y, span, bg = margin + 12, 110, width - 24, paper

    if logo and Path(str(logo)).is_file():
        canvas.image(w / 2 - 66 if centered else x, 29, 132, 40, logo, label_bg, contain=True)
    elif name and name != point:
        text(x, 37, span, 35, name, 17, label_bg, "eyebrow", align, True)
    if kind in ("broadsheet", "fold"):
        mark = len(canvas.p)
        text(x, y, span, bottom - y, point, 56, bg, "title")
        _center(canvas, mark, y, bottom)
        rest = supporting[:2 if kind == "broadsheet" else 1]
        if rest:
            mark = len(canvas.p)
            space = h - 108 - cut
            row_h = space / len(rest)
            for i, value in enumerate(rest):
                sy = cut + 14 + row_h * i
                if kind == "broadsheet":
                    canvas.rect(x, sy, span, 1, colour.on(field))
                text(x, sy + 7, action_span, row_h - 11, value, 23, action_bg, "bullet", bold=i == 0)
            _center(canvas, mark, cut + 10, h - 99)
    else:
        mark = len(canvas.p)
        space = bottom - y
        detail = next((v for v in supporting if v != name), "")
        reserve = min(100, int(space * .33)) if detail else 0
        y2 = text(x, y, span, space - reserve, point, 69 if len(point) < 40 else 53, bg, "title", align)
        if detail:
            text(x, y2 + 17, span, reserve - 17, detail, 22, bg, pos=align)
        _center(canvas, mark, y, bottom)

    label = _public(copy.get("cta")) or "Learn more"
    if copy.get("default_action") and label == "Learn more":
        label = _suggest_action(offer)
    destination = cta_dest.pdf_uri(explicit=copy.get("cta_url") or copy.get("url"))
    button = kind in ("bordered", "column", "rhythm", "fold")
    ink = colour.on(action_bg)
    bx = action_x
    if button:
        action_span = min(action_span, max(155, deck._width(label, 17, True, theme["body_font"]) + 58))
        if centered:
            bx = (w - action_span) / 2
        canvas.rect(bx, h - 77, action_span, 44, ink, r=22 if centered else 1, role="cta", link=destination)
        text(bx + 10, h - 66, action_span - 20, 24, label, 17, ink, "cta", "c", True)
    else:
        canvas.rect(bx, h - 79, action_span, 54, action_bg, role="cta", link=destination)
        canvas.rect(bx, h - 78, action_span, 1, ink)
        text(bx, h - 60, action_span, 30, label, 18, action_bg, "cta", align, True)
    return {"p": canvas.p, "kind": kind, "illustration": motif, "bg": field, "w": w, "h": h, "notes": ""}


def _suggest_action(offer):
    for word in ("workshop", "lab", "class", "guide", "programme", "program", "session", "course", "viewing"):
        if re.search(r"\b" + word + r"\b", offer, re.I):
            return "Explore the " + word
    return "Explore " + offer if len(offer) <= 22 else "Learn more"


def _center(canvas, mark, start, end):
    group = canvas.p[mark:]
    if group:
        shift = max(0, (end - start - (max(p["y"] + p["h"] for p in group) - start)) / 2)
        for p in group:
            p["y"] += shift
