"""In-house ad studio: when Higgsfield can't render (no credits, daily cap, no key, failed), MBang AI still hands back a finished ad.

No AI image/video model is involved: the ad is laid out from the written copy (hook, headline, offer, proof-free bullets, CTA) in
designed HTML/CSS templates with real typefaces, rendered by headless Chrome to PNG, and for video frame-by-frame into a 9:16
kinetic-type MP4 with burned-in captions (ffmpeg). Every output is labelled "made in-house" in the chat, never passed off as Higgsfield.
Copy rules: no income figures, results, testimonials, guarantees or scarcity; no real person's name."""
import contextvars
import html
import re
import shutil
import subprocess
import tempfile
from pathlib import Path

from . import creatives as C

from .chrome_bin import path as _chrome_path
CHROME = _chrome_path()   # /usr/bin/google-chrome on Linux (unchanged); Chrome/Edge install path on Windows
SIZES = {"1:1": (1080, 1080), "4:5": (1080, 1350), "9:16": (1080, 1920)}
VIDEO_SIZES = {"9:16": (1080, 1920), "1:1": (1080, 1080), "4:5": (1080, 1350), "16:9": (1920, 1080)}
def _seed(jid): return int("".join(ch for ch in str(jid) if ch.isdigit())[-6:] or 0)
from . import ad_design as D
LEGACY_LAYOUTS = ("bold", "editorial", "checklist", "hook")   # v1 text cards, kept renderable for old jobs
LAYOUTS = D.LAYOUTS                                          # v2 direct-response layouts (ad_design.py)
LAYOUT_NAMES = {"feature": "Brand feature", "editorial": "Editorial", "bold": "Bold dark", "checklist": "Checklist", "hook": "Hook card", **D.LAYOUT_NAMES}
_CLAIMS = re.compile(r"(\$|£|€)\s?\d[\d,.]*(?:\s*[kKmM]\b)?(\s*(-|–|to)\s*(\$|£|€)?\s?\d[\d,.]*(?:\s*[kKmM]\b)?)?(\s*(/|a|per)\s*(months?|mo|years?|yr|weeks?)\b)?|"
                     r"\bguarantee[ds]?\b|\btestimonial|\bonly \d+ (spots|places|seats)\b|\blimited (spots|places|seats)\b|\bresults? in \d+", re.I)
_NAMES = re.compile(r"\b(m-?bang|haynes|fladlien|devin)\b", re.I)
_SWEAR = re.compile(r"\b(bull)?sh[i1]t\w*|\bf[u*]ck\w*|\bcrap\b|\bdamn\b|\bbollocks\b|\b(half-)?arse[ds]?\b", re.I)

def offer_price(match, price):
    """Exempt only the supplied price, never a new amount, range or cadence."""
    if not match[1] or match[2]: return False
    phrase = match[0].strip().rstrip(".,")
    key = lambda s: re.sub(r"(?i)(?:/|a |per )\s*mo(?:nth)?\b", "/month", s).replace(" ", "").replace(",", "").lower()
    return bool(re.fullmatch(re.escape(key(phrase)) + r"(?:/month|/year|/week)?", key(str(price or ""))))


def clean(s, n=200, *, price=""):
    from . import told_numbers, guardrails
    s = told_numbers.spoken_prices(str(s or ""), str(price or ""))
    def approved(m):
        return m[0] if offer_price(m, price) else ""
    s = _SWEAR.sub("", _NAMES.sub("", _CLAIMS.sub(approved, s)))
    s = guardrails.ROI_PROMISE.sub("", guardrails.LIFT.sub("", s))
    s = re.sub(r"\b(No|no)\s*([.!?]|$)", "", s)
    s = re.sub(r"\s+", " ", s).strip(" -–,.;:") if s else ""
    if len(s) > n: s = (s[:n + 1].rsplit(" ", 1)[0] if " " in s[:n + 1] else s[:n]).rstrip(" -–,;:")   # cut at a word, never mid-word
    if len(s) > 2 and s[0] in "\"“'" and s[-1] in "\"”'" and s.count(s[0]) <= 2: s = s[1:-1].strip()   # a line wrapped in quotes reads as a fake testimonial
    if s.count("“") != s.count("”"): s = s.replace("“", "").replace("”", "")
    if s.count('"') % 2: s = s.replace('"', "")
    return s.strip()


_HEALTH = re.compile(r"\b(?:lose|losing|drop|dropping|shed|burn|melt|torch)\b[^.!?\n]{0,15}\b(?:fat|weight|belly|pounds|lbs|kg|kilos|stone|inches)\b"
                     r"|\b(?:fix|fixes|sort|sorts|change|changes|solve|solves)\b[^.!?\n]{0,20}\b(?:in|within)\s+(?:a|one|two|three|four|five|six|seven|eight|ten|twelve|\d+)\s+(?:days?|weeks?|months?)\b", re.I)
def _health_flag(x):
    """Rendered ad lines follow the same Meta personal-health / outcome rules as the written ads (mbang._outcome, BEFORE_AFTER)."""
    try:
        from . import mbang
        return bool(_HEALTH.search(x or "") or mbang._outcome(x) or mbang.BEFORE_AFTER.search(x))
    except Exception: return False

def public_label(value, limit=60):
    """Keep the trading name intact when it comes from a selected client."""
    from . import member_context
    if member_context.FOR_CLIENT.get():
        return clean(str(value or ""), limit)
    return clean(re.sub(r"^\s*DEMO(?:\s+|\s*[-:–]\s*)", "", str(value or "")), limit)


def default_copy(offer="the programme", niche="business owners", req=""):
    """When only a name is confirmed, frame buyer questions, never invent the answers."""
    offer = public_label(offer) or "The Programme"
    niche = public_label(niche, 42) or "business owners"
    if _health_flag(offer) or SLOP.search(offer):
        offer = "The Programme"
    if _health_flag(niche) or SLOP.search(niche):
        niche = "business owners"
    named = not D.GENERIC.match(offer)
    title = offer[0].upper() + offer[1:] if named else "One clear plan, built around your week."
    topics = ("What does it cover?", "What do I need to start?", "How much time should I allow?")
    if named:
        if re.search(r"\b(pilates|yoga|dance|fitness|boxing)\b", offer, re.I):
            topics = ("What does a session look like?", "Do I need any equipment?", "Can I start as a beginner?")
        elif re.search(r"\b(bookkeeping|accounting|audit|audits|tax)\b", offer, re.I):
            topics = ("Which records should I bring?", "What period should they cover?", "What happens after the review?")
        elif re.search(r"\b(webinar|workshop|masterclass)\b", offer, re.I):
            topics = ("Which topics are covered?", "Can I bring a question?", "Is there a replay?")
    action = "Get the plan" if re.search(r"coach|fitness|consult", offer, re.I) else "See details"
    benefit = "Find a training routine that fits your week." if re.search(r"fitness|pilates|yoga|boxing", offer, re.I) else (
        "Choose a practical next step for your goals." if action == "Get the plan" else f"See how {offer} fits your needs.")
    reason = f"Is {offer} right for me?" if named and len(offer) <= 38 else "What should I ask before I start?"
    lead = "Three questions to ask before you start" if named else "There's a simpler way."
    return {"eyebrow": f"For {niche}", "headline": title, "highlight": "",
            "sub": benefit, "bullets": list(topics), "cta": action, "offer": offer,
            "hook_lines": [title, lead, *topics, action],
            "vo": " ".join([title.rstrip(".") + ".", *topics, action + "."]),
            "pain": reason, "old_way": [] if named else ["Scope unclear", "Preparation unknown", "Time left open"],
            "steps": [{"t": t, "d": ""} for t in topics]}


# Copy gate (fix 13 Nov, P2): stock ad phrases a member's ad must not lead with. A line containing one falls back to the base copy;
# in the voice-over only the offending sentence is dropped.
SLOP = re.compile(r"\bstop guessing\b|\bgame[- ]?changer\b|\bunlock (?:your|the)\b|\bnext level\b|\bsecret sauce\b|\bskyrocket\w*|"
                  r"\bin today'?s fast-paced\b|\btake (?:it|your \w+) to the next\b", re.I)

def _deslop_vo(v):
    return " ".join(s for s in re.split(r"(?<=[.!?])\s+", v or "") if s and not SLOP.search(s)).strip()

def norm_copy(c, base=None, *, price=""):
    """Clamp LLM copy to safe, layout-sized pieces; anything missing falls back to the base copy."""
    b = base or default_copy()
    c = c if isinstance(c, dict) else {}
    # A second normalisation runs just before export. Never pad a short,
    # confirmed brief with generic benefits, invented problems or a second CTA.
    grounded = bool(c.get("grounded") or b.get("grounded"))
    out = {"grounded": True} if grounded else {}
    price = price or (c.get("verified_price", "") if base is None else "")
    if price: out["verified_price"] = price
    from functools import partial
    safe_field = partial(clean, price=price)

    def entries(key):
        seq = c.get(key)
        return seq if isinstance(seq, (list, tuple)) else []

    for k, n in (("eyebrow", 48), ("headline", 90), ("highlight", 24), ("sub", 150), ("cta", 34), ("offer", 60), ("vo", 420)):
        v = safe_field(c.get(k), n)
        if k == "vo": v = _deslop_vo(v)
        out[k] = v if v and (k in ("offer", "highlight") or not _health_flag(v)) and not SLOP.search(v) else b[k]
    def phrases(key, limit):
        for item in entries(key):
            if not isinstance(item, str) or SLOP.search(item) or _health_flag(item):
                continue
            text = safe_field(item, 160 if grounded else limit)
            if text:
                yield text

    bl = list(phrases("bullets", 52))
    out["bullets"] = (bl + b["bullets"])[:3]
    hl = list(phrases("hook_lines", 46))
    out["hook_lines"] = hl[:7] if len(hl) >= 4 else b["hook_lines"]
    bb = default_copy() if "pain" not in b else b
    out["pain"] = safe_field(c.get("pain"), 60) or bb["pain"]
    ow = [safe_field(x, 40) for x in entries("old_way") if isinstance(x, str) and safe_field(x, 40)]
    out["old_way"] = [] if c.get("old_way") == [] else (ow + bb["old_way"])[:3]
    st = []
    for x in entries("steps"):
        if isinstance(x, dict) and safe_field(x.get("t"), 34): st.append({"t": safe_field(x.get("t"), 34), "d": safe_field(x.get("d"), 60)})
        elif isinstance(x, str) and safe_field(x, 34): st.append({"t": safe_field(x, 34), "d": ""})
    out["steps"] = (st + bb["steps"])[:3] if len(st) >= 2 else [{"t": t, "d": d["d"]} for t, d in zip(out["bullets"], bb["steps"])] if bl else bb["steps"]
    if grounded:
        out["bullets"] = list(dict.fromkeys(bl + (b["bullets"] if b.get("grounded") else [])))[:3]
        out["steps"] = []
        for text in out["bullets"]:
            # Split the instruction across title and detail without dropping the last words.
            head = safe_field(text, 34)
            out["steps"].append({"t": head, "d": text[len(head):].lstrip(" ,;:.-")})
        out["old_way"] = []
        cuts = hl or [out["headline"], *out["bullets"]]
        out["hook_lines"] = list(dict.fromkeys(t for t in cuts if t != out["cta"]))[:5] + [out["cta"]]
    if out["highlight"].lower() not in out["headline"].lower():
        words = [w for w in re.findall(r"[A-Za-z']{4,}", out["headline"])]
        out["highlight"] = max(words, key=len) if words else ""
    return out

def brief_copy(profile, base):
    """A client-supplied example is stronger than invented benefits in an offline draft."""
    def line(value, limit):
        raw = str(value or "").strip()
        if not raw or _health_flag(raw) or SLOP.search(raw) or "://" in raw:
            return ""
        return clean(raw, limit, price=profile.get("price"))

    def parts(key):
        items = re.split(r"\s*(?:;|→|->|•|\n)\s*", str(profile.get(key) or ""))
        return [x for x in (line(item, 160) for item in items) if x]

    offer = public_label(line(profile.get("offer"), 60))
    audience = public_label(line(profile.get("avatar"), 40), 40)
    if not offer or D.GENERIC.match(offer):
        return base
    method = parts("mechanism")
    items = parts("deliverables")
    pain = line(profile.get("pain"), 60)
    question = line(profile.get("objections"), 60).split("?")[0] if "?" in str(profile.get("objections")) else ""
    cta = line(profile.get("funnel"), 34) or "Get the plan"
    if re.search(r"\b(?:free\s+)?DEMO\b", cta):
        cta = "See details"
    headline = (question + "?") if question else (pain if pain.endswith("?") else offer)
    sub = offer if headline != offer else ""
    for point in method or items or [audience or offer]:
        candidate = ". ".join(x for x in (sub, point) if x)
        if len(candidate) > 150:
            break
        sub = candidate
    sub = sub or audience or offer
    facts = list(dict.fromkeys(method + items + [x for x in [pain, audience] if x and x != headline]))[:3]
    cuts = list(dict.fromkeys([headline] + method + items + [offer]))[:5]
    if len(cuts) < 3 and audience:
        cuts.insert(0, audience)
    cuts = [x for x in cuts if x != cta] + [cta]
    c = {**base, "grounded": True, "offer": offer, "headline": headline, "sub": sub,
         "eyebrow": audience or line(profile.get("niche"), 40) or offer,
         "pain": pain or headline, "cta": cta, "bullets": facts, "hook_lines": cuts,
         "vo": " ".join(s if s.endswith("?") else s + "." for s in cuts),
         "steps": [{"t": clean(t, 34), "d": ""} for t in facts]}
    result = norm_copy(c, c, price=profile.get("price"))
    if not line(profile.get("funnel"), 34):
        result["default_action"] = True
    # Keep complete, checked phrases for multi-image sets. The model cannot
    # add evidence to these lists. Do not turn a truncated line into a quote.
    def distinct(key):
        raw = re.split(r"\s*(?:;|→|->|•|\n)\s*", str(profile.get(key) or ""))
        lines = (line(x, 100) for x in raw if 0 < len(x.strip()) <= 90)
        return list(dict.fromkeys(filter(None, lines)))[:5]

    campaign = dict(steps=distinct("mechanism"), items=distinct("deliverables"),
                    questions=[x for x in distinct("objections") if x.endswith("?")])
    if len(campaign["steps"]) > 1 or campaign["questions"]:
        result["campaign"] = campaign
    return result


def write_copy(kind, req, context, offer, niche, profile=None):
    """LLM writes the ad copy; deterministic copy if the LLM is off. Returns (copy, used_ai)."""
    from . import member_context
    client = member_context.FOR_CLIENT.get()
    if client:
        # The saved profile may also contain pending research. Use only the
        # confirmed fields and the user's current brief in a client render.
        profile = dict(profile or {})
        labels = {"offer": "offer", "audience": "avatar", "opening problem": "pain", "show this method": "mechanism",
                  "call to action": "funnel", "deliverables": "deliverables", "scene": "messaging", "voice": "tone"}
        for item in str(req or "").splitlines():
            label, _, value = item.partition(":")
            if label.strip().lower() in labels and value.strip():
                profile[labels[label.strip().lower()]] = value.strip()[:160]
        offer, niche = profile.get("offer"), profile.get("avatar") or profile.get("niche")
        context = {k: v for k, v in profile.items() if v}
    if kind == "carousel" and client and not profile.get("funnel"):
        profile = {**profile, "funnel": "Learn more"}
    base = brief_copy(profile or {}, default_copy(offer, niche, req))

    def fallback():
        if client and (not base.get("grounded") or not base["bullets"]):
            raise RenderFailed("needs_brief", "Add the offer and an audience, method or deliverable in My clients, then make the ad again.")
        return base, False
    from . import llm
    if not (llm.available() or llm._proxied()): return fallback()
    sysm = ("You write ONE paid-social ad in the specific business's voice. Choose one reason to buy supported by the brief. "
            "Use concrete objects, actions and words from this buyer's world. Make the benefit visible. Use short lines, "
            "call out the reader's real problem, name the mechanism, one clear next step. British spelling. Rules: no swearing, no income figures or money amounts, no results, "
            "no body-change or weight-loss promises and no before/after wording (Meta personal-health policy: never 'lose fat', 'dad bod', 'transformation', 'in 6 weeks you will'), "
            "no testimonials, no guarantees, no scarcity or countdowns, no real person's name, no emoji. Return JSON: "
            '{"eyebrow": "who it is for, max 5 words", "headline": "max 9 words, the hook", "highlight": "ONE word from the headline to colour", '
            '"sub": "max 16 words, what they get", "bullets": ["3 items, max 6 words each"], "cta": "max 4 words", "offer": "offer name", '
            '"hook_lines": ["5-6 lines for a 12-second kinetic-text video, max 6 words each, the last is the CTA"], '
            '"vo": "a 12-second voice-over script, max 32 words", '
            '"pain": "the call-out hook naming the reader\'s problem, max 8 words, often a question", '
            '"old_way": ["3 things they do now that do not work, max 5 words each"], '
            '"steps": [{"t": "3 steps of the mechanism, max 4 words", "d": "what that step does, max 8 words"}]}')
    try:
        from . import member_method
        guidance = member_method.writer_notes(kind if kind in ("video", "image") else "ads", req)
        if (profile or {}).get("structure_guidance"):
            sysm += " " + str(profile["structure_guidance"])[:480]
        out, _ = member_method.writer_chat(guidance, sysm, f"OFFER: {offer}\nAUDIENCE: {niche}\nBUSINESS PROFILE: {str(context or '')[:1500]}\nUSER ASKED: {str(req)[:600]}",
                          json_mode=True, max_tokens=800, temperature=0.7)
        if not isinstance(out, dict) or not out.get("headline"):
            return fallback()
        if client and not base.get("grounded"):
            # A written brief can still carry all the information without a saved profile.
            # An incomplete response must never inherit the generic programme.
            if not all(out.get(k) for k in ("offer", "sub", "eyebrow", "cta", "bullets", "hook_lines", "vo")):
                return fallback()
            out = {**out, "grounded": True}
        result = norm_copy(out, base, price=(profile or {}).get("price"))
        if client and (not result["bullets"] or any(result[k] == default_copy()[k] for k in ("headline", "vo", "cta", "sub") if not base.get("grounded"))):
            return fallback()
        if base.get("campaign") and result.get("offer") == base.get("offer"):
            result["campaign"] = base["campaign"]
        return result, True
    except Exception:
        return fallback()

# ---------------- templates ----------------
E = html.escape

def _words(t, hl=""):
    out, done = [], False
    for w in str(t).split():
        x = f"<span class='wd'>{E(w)}</span>"
        if hl and not done and re.sub(r"\W", "", w).lower() == hl.lower(): x = f"<em class='wd'>{E(w)}</em>"; done = True
        out.append(x)
    return " ".join(out)

def _headline_html(c):
    return _words(c["headline"], re.sub(r"\W", "", c.get("highlight") or ""))

BASE_CSS = """
*{margin:0;padding:0;box-sizing:border-box}
html,body{width:%(w)dpx;height:%(h)dpx;overflow:hidden}
body{font-family:'Inter',sans-serif;-webkit-font-smoothing:antialiased;text-rendering:geometricPrecision}
.ad{position:relative;width:%(w)dpx;height:%(h)dpx;overflow:hidden;display:flex;flex-direction:column}
.fit{overflow:hidden}
"""

def _tpl(layout, c, w, h):
    tall = h / w
    pad = 84 if tall < 1.5 else 96
    css = BASE_CSS % {"w": w, "h": h}
    bullets = "".join(f"<li><span class='tick'>&#10003;</span>{E(b)}</li>" for b in c["bullets"])
    if layout == "editorial":
        css += f"""
body{{background:#f4f1e9;color:#15140f}}
.ad{{padding:{pad}px;background:radial-gradient(120% 80% at 100% 0%,#fbe3d6 0%,rgba(251,227,214,0) 55%),#f4f1e9}}
.top{{display:flex;justify-content:space-between;align-items:center;font:600 22px 'Inter';letter-spacing:.16em;text-transform:uppercase;color:#6c6a61}}
.dot{{display:inline-block;width:12px;height:12px;border-radius:50%;background:#e4521b;margin-right:14px;vertical-align:1px}}
.rule{{height:2px;background:#15140f;margin:{int(pad*0.45)}px 0 {int(pad*0.6)}px}}
.hl{{flex:1;min-height:0;font-family:'Instrument Serif',serif;font-weight:400;line-height:.98;letter-spacing:-.02em;font-size:150px}}
.hl em{{font-style:italic;color:#e4521b}}
.sub{{font:400 34px/1.35 'Inter';color:#3b3a33;max-width:860px;margin-top:28px}}
.foot{{display:flex;align-items:center;justify-content:space-between;margin-top:{int(pad*0.6)}px;gap:24px}}
.cta{{background:#15140f;color:#f4f1e9;font:600 32px 'Inter';padding:30px 46px;border-radius:999px;white-space:nowrap}}
.cta b{{color:#e4521b;margin-left:12px}}
.offer{{font:600 24px 'Inter';letter-spacing:.08em;text-transform:uppercase;color:#6c6a61;text-align:right}}
"""
        body = f"""<div class='ad'><div class='top'><span><span class='dot'></span>{E(c['eyebrow'])}</span><span>{E(c['offer'])}</span></div>
<div class='rule'></div><div class='hl fit' data-min='64' data-max='210'><div class='in'>{_headline_html(c)}</div></div><p class='sub'>{E(c['sub'])}</p>
<div class='foot'><span class='cta'>{E(c['cta'])}<b>&rarr;</b></span></div></div>"""
    elif layout == "bold":
        css += f"""
body{{background:#0e0d0a;color:#f6f3ea}}
.ad{{padding:{pad}px;background:radial-gradient(90% 60% at 85% 15%,rgba(228,82,27,.55) 0%,rgba(228,82,27,0) 60%),radial-gradient(70% 50% at 0% 100%,rgba(255,190,120,.16) 0%,rgba(0,0,0,0) 60%),#0e0d0a}}
.ad:after{{content:'';position:absolute;inset:0;background-image:radial-gradient(rgba(255,255,255,.05) 1px,transparent 1px);background-size:6px 6px;pointer-events:none}}
.tag{{align-self:flex-start;border:2px solid rgba(246,243,234,.5);border-radius:999px;padding:14px 26px;font:600 22px 'Inter';letter-spacing:.14em;text-transform:uppercase}}
.hl{{flex:1;min-height:0;display:flex;align-items:center;font-family:'Anton',sans-serif;text-transform:uppercase;line-height:1.02;font-size:190px;letter-spacing:.005em;margin:44px 0}}
.hl em{{font-style:normal;color:#0e0d0a;background:#ff6a2b;padding:0 .12em;box-decoration-break:clone;-webkit-box-decoration-break:clone}}
.sub{{font:500 34px/1.35 'Inter';color:#d9d4c7;max-width:880px}}
.bar{{margin-top:{int(pad*0.55)}px;display:flex;align-items:center;justify-content:space-between;background:#f6f3ea;color:#0e0d0a;border-radius:22px;padding:30px 40px}}
.bar .c{{font:700 34px 'Inter'}} .bar .o{{font:600 22px 'Inter';letter-spacing:.1em;text-transform:uppercase;color:#6c6a61}}
.arrow{{display:inline-grid;place-items:center;width:64px;height:64px;border-radius:50%;background:#ff6a2b;color:#0e0d0a;font:700 34px 'Inter';margin-left:18px}}
"""
        body = f"""<div class='ad'><span class='tag'>{E(c['eyebrow'])}</span><div class='hl fit' data-min='80' data-max='280'><div class='in'>{_headline_html(c)}</div></div>
<p class='sub'>{E(c['sub'])}</p><div class='bar'><span class='o'>{E(c['offer'])}</span><span class='c'>{E(c['cta'])}<span class='arrow'>&rarr;</span></span></div></div>"""
    elif layout == "checklist":
        css += f"""
body{{background:#e9e4d8;color:#15140f}}
.ad{{padding:{int(pad*0.8)}px;background:#e9e4d8}}
.card{{flex:1;display:flex;flex-direction:column;background:#fffdf8;border-radius:36px;padding:{pad}px;box-shadow:0 30px 70px rgba(21,20,15,.14),0 0 0 2px rgba(21,20,15,.06)}}
.ey{{font:700 22px 'Inter';letter-spacing:.16em;text-transform:uppercase;color:#e4521b}}
.hl{{font-family:'Archivo Black','Inter',sans-serif;font-size:96px;line-height:1.02;letter-spacing:-.025em;margin:26px 0 0;flex:1;min-height:0}}
.hl em{{font-style:normal;color:#e4521b;text-decoration:underline;text-decoration-thickness:.1em;text-underline-offset:.08em;text-decoration-color:#ffc9a8}}
ul{{list-style:none;padding-top:24px}}
li{{display:flex;align-items:center;gap:26px;font:600 38px/1.25 'Inter';padding:26px 0;border-top:2px dashed #ddd7c8}}
.eyr{{display:flex;justify-content:space-between;gap:20px}} .of{{font:600 22px 'Inter';letter-spacing:.12em;text-transform:uppercase;color:#8a877c;text-align:right}}
.tick{{flex:none;display:grid;place-items:center;width:58px;height:58px;border-radius:16px;background:#15140f;color:#fffdf8;font-size:30px}}
.cta{{margin-top:34px;display:flex;justify-content:space-between;align-items:center;background:#e4521b;color:#fff;border-radius:22px;padding:30px 38px;font:700 34px 'Inter';white-space:nowrap;gap:24px}}
.cta small{{font:600 22px 'Inter';letter-spacing:.1em;text-transform:uppercase;opacity:.85}}
"""
        body = f"""<div class='ad'><div class='card'><div class='eyr'><span class='ey'>{E(c['eyebrow'])}</span><span class='of'>{E(c['offer'])}</span></div><div class='hl fit' data-min='54' data-max='190'><div class='in'>{_headline_html(c)}</div></div>
<ul>{bullets}</ul><div class='cta'><span>{E(c['cta'])}</span><span>&rarr;</span></div></div></div>"""
    else:  # hook
        hook = c["hook_lines"][0] if c.get("hook_lines") else c["headline"]
        css += f"""
body{{background:#1b2a24;color:#f3efe4}}
.ad{{padding:{pad}px;background:linear-gradient(160deg,#20342c 0%,#132019 100%)}}
.q{{font-family:'DM Serif Display',serif;font-size:260px;line-height:.6;color:#e4a35b;height:120px}}
.hk{{flex:1;min-height:0;font-family:'DM Serif Display',serif;font-size:118px;line-height:1.02;letter-spacing:-.01em;margin-top:10px}}
.ans{{border-top:2px solid rgba(243,239,228,.25);padding-top:{int(pad*0.6)}px}}
.ey{{font:600 22px 'Inter';letter-spacing:.16em;text-transform:uppercase;color:#e4a35b}}
.hl{{font:600 50px/1.18 'Inter';margin-top:18px;letter-spacing:-.01em}}
.hl em{{font-style:normal;color:#e4a35b}}
.cta{{margin-top:36px;display:inline-flex;align-items:center;gap:18px;background:#f3efe4;color:#132019;border-radius:999px;padding:28px 44px;font:700 32px 'Inter'}}
"""
        body = f"""<div class='ad'><div class='q'>&ldquo;</div><div class='hk fit' data-min='60' data-max='240'><div class='in'>{_words(hook)}</div></div>
<div class='ans'><span class='ey'>{E(c['offer'])}</span><div class='hl fit' data-min='34' data-max='66' style='max-height:{int(h*0.2)}px'><div class='in'>{_headline_html(c)}</div></div>
<span class='cta'>{E(c['cta'])} &rarr;</span></div></div>"""
    return f"<!doctype html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{body}</body></html>"

FIT_JS = """async () => { await document.fonts.ready;
  // Largest type size that fills the box: binary search between data-min and data-max on the inner block.
  for (const el of document.querySelectorAll('.fit')) {
    const inn = el.querySelector('.in') || el;
    let lo = parseFloat(el.dataset.min || 40), hi = parseFloat(el.dataset.max || 220);
    const ok = (s) => { inn.style.fontSize = s + 'px';
      const words = [...inn.querySelectorAll('.wd')];
      return inn.scrollHeight <= el.clientHeight + 1 && inn.scrollWidth <= el.clientWidth + 1 && words.every(w => w.offsetWidth <= el.clientWidth); };
    // Only split a word when it cannot fit even at the minimum size.
    if (!ok(lo)) {
      inn.style.overflowWrap = 'anywhere';
      if (!ok(lo)) continue;
    }
    for (let i = 0; i < 18; i++) { const m = (lo + hi) / 2; if (ok(m)) lo = m; else hi = m; }
    ok(Math.floor(lo));
  }
  const ad = document.querySelector('.ad'); return ad.scrollHeight <= ad.clientHeight + 4; }"""

LAUNCH_ARGS = ["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--disable-crash-reporter", "--disable-breakpad", "--no-zygote",
               "--disable-background-networking", "--disable-component-update", "--disable-domain-reliability", "--disable-sync",
               "--metrics-recording-only", "--no-first-run", "--disable-extensions", "--no-pings"]
LAST_LAUNCH_ERROR = {"text": None, "at": None}

def _chrome_env():
    """Fix 13 Nov v2 (Chrome crashed while starting on Render): the app user (uid 10001) has HOME=/app, which it can't write, and
    Chromium dies at start when it can't create its profile/crashpad dirs. Give it a private writable HOME + XDG dirs."""
    import os, tempfile
    base = Path(tempfile.gettempdir()) / f"opai-chrome-{os.getuid() if hasattr(os, 'getuid') else 0}"
    for sub in ("home", "config", "cache", "data"): (base / sub).mkdir(parents=True, exist_ok=True)
    env = dict(os.environ)
    env.update({"HOME": str(base / "home"), "XDG_CONFIG_HOME": str(base / "config"), "XDG_CACHE_HOME": str(base / "cache"), "XDG_DATA_HOME": str(base / "data")})
    return env

def _browser(pw):
    """Launch headless Chromium. Tries the binary chrome_bin found, then Playwright's own bundled build; keeps the real launch
    error (no secrets, trimmed) for the owner's diagnosis (scripts/chrome_check.py, /api/agentpc/capabilities)."""
    import time as _t
    env = _chrome_env(); errs = []
    for kw in ({"executable_path": CHROME} if CHROME else None, {}):
        if kw is None: continue
        try:
            b = pw.chromium.launch(args=LAUNCH_ARGS, env=env, timeout=45000, **kw)
            LAST_LAUNCH_ERROR.update(text=None, at=_t.time()); return b
        except Exception as e:
            errs.append(f"{'bundled' if not kw else 'chrome_bin'}: {type(e).__name__}: {str(e).splitlines()[0][:300] if str(e) else ''}")
    LAST_LAUNCH_ERROR.update(text=" | ".join(errs)[:900], at=_t.time())
    raise RuntimeError("browserType.launch failed: " + " | ".join(errs)[:900])

def render_images(copy, jobs, out_dir=None, kit=None):
    """jobs: [(layout, aspect, filename)] -> list of written paths. One browser for all of them. kit: ad_design.kit() (palette, images)."""
    copy = norm_copy(copy) if not copy.get("steps") else copy
    return _render_batch([(copy, layout, aspect, name) for layout, aspect, name in jobs], out_dir, kit)


def _capture(pg, **options):
    """Retry a transient Chromium surface miss on this exact card or paused frame.

    Keep the same page, output path and timestamp. Never repeat the order or
    swallow a missing browser, bad clip, timeout or persistent capture error.
    """
    from playwright.sync_api import Error

    for delay in (80, 160):
        try:
            return pg.screenshot(**options)
        except Error as exc:
            if "Page.captureScreenshot): Unable to capture screenshot" not in str(exc):
                raise
            pg.wait_for_timeout(delay)
    return pg.screenshot(**options)


def _render_batch(cards, out_dir, kit):
    """Use one browser per order, including multi-card carousels."""
    k = kit or dict(D.DEFAULT, images={}, name="")
    from playwright.sync_api import sync_playwright
    out_dir = Path(out_dir or C.FILES); out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    with sync_playwright() as pw:
        b = _browser(pw)
        try:
            for copy, layout, aspect, name in cards:
                w, h = SIZES[aspect]
                pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
                doc = D.feature(copy, k, w, h) if layout == "feature" else (
                    D.tpl(layout, copy, k, w, h) if layout in D.LAYOUTS else _tpl(layout, copy, w, h))
                pg.set_content(doc, wait_until="load")
                pg.evaluate(FIT_JS)
                p = out_dir / name
                _capture(pg, path=str(p), type="png", clip={"x": 0, "y": 0, "width": w, "height": h})
                pg.close(); paths.append(p)
        finally:
            b.close()
    return paths

# ---------------- motion ad ----------------
def _motion_kit(kit):
    """Normalize both renderers to the same readable, client-specific palette."""
    k = dict(kit or {})
    for key in ("accent", "ink", "paper"):
        value = str(k.get(key) or "")
        k[key] = D._hex(D._rgb(value)) if D._HEX.fullmatch(value) else D.DEFAULT[key]
    if D.contrast(k["ink"], k["paper"]) < 4.5:
        k["paper"] = D.on(k["ink"], "#000000")
    if D.contrast(k["ink"], k["accent"]) < 4.5:
        tint = D.shade(k["accent"], l=.77 if D.lum(k["ink"]) < .18 else .22)
        k["accent"] = tint if D.contrast(tint, k["ink"]) >= 4.5 else k["paper"]
    return k


def _photo_timeline(c, dur):
    """Give the demonstration time to read. Keep the invitation and action together."""
    title = c["headline"]
    detail = c["sub"].removeprefix(c["offer"] + ". ")
    end = c["offer"] + ". " + c["cta"]
    if detail in (title, c["offer"]):
        detail = next((x for x in c["bullets"] if x not in (title, c["offer"])), "")
    if not detail or len(detail.split()) > max(12, dur * 1.6):
        return []
    weights = [max(4, len(line.split())) for line in (title, detail, end)]
    first = dur * weights[0] / sum(weights)
    last = dur - dur * weights[2] / sum(weights)
    return [(0, first, title), (first, last, detail), (last, dur, end)]


def _photo_film(c, k, w, h, dur, fonts, timeline):
    """A photographic edit. The picture and title change on the same frame as the corresponding caption."""
    landscape = w > h
    scenes = []
    for i, (start, stop, line) in enumerate(timeline):
        photo = k["frames"][i]
        call = f"<p>{E(c['cta'])} &#8594;</p>" if i == 2 else ""
        words = E(c["offer"] if i == 2 else line).replace("-", "&#8209;")
        scenes.append(
            f"<section class='shot s{i}' style='--start:{start:.6f}s;--length:{stop-start:.6f}s'>"
            f"<div class='picture'><img src='{E(photo)}' alt=''></div>"
            f"<article><small>{E(k.get('name') or c['eyebrow'])}</small>"
            f"<div class='copy'><div class='ln'>{words}</div></div>{call}</article></section>")
    css = f"""
    *{{margin:0;box-sizing:border-box}}
    body{{background:{k['ink']};font-family:Text,sans-serif;overflow:hidden}}
    .shot{{position:absolute;inset:0;display:grid;grid-template-rows:51% 49%;background:{k['ink']};
        color:{k['paper']};visibility:hidden;animation:cut var(--length) steps(1) var(--start)}}
    .shot:last-of-type{{animation-fill-mode:forwards}}
    .picture{{overflow:hidden}}img{{display:block;object-fit:cover;width:100%;height:100%}}
    .s1{{grid-template-rows:46% 54%;background:{k['paper']};color:{k['ink']}}}
    .s2{{grid-template-rows:50% 50%}}
    article{{min-height:0;min-width:0;padding:5vh 8vw 10vh;display:flex;flex-direction:column}}
    small{{font-weight:700;font-size:3.2vmin;letter-spacing:.05em;overflow:hidden;
        text-overflow:ellipsis;white-space:nowrap;flex:none}}
    .copy{{display:flex;align-items:center;flex:1;min-height:0;min-width:0}}
    .ln{{font:700 9vmin/1.06 Display,sans-serif;width:100%;letter-spacing:-.025em;text-wrap:balance;
        animation:reveal .29s ease-out var(--start) both}}
    p{{border-top:.18vmin solid {k['accent']};padding-top:1.6vh;font-weight:700;font-size:4.2vmin;color:{k['accent']};
        animation:reveal .28s ease-out calc(var(--start) + .35s) both}}
    .clock{{position:fixed;bottom:0;height:.55vmin;left:0;width:100%;background:{k['accent']};transform-origin:left;
        animation:measure {dur}s linear both}}
    @keyframes cut{{0%,100%{{visibility:visible}}}}
    @keyframes reveal{{from{{opacity:.25;transform:translateY(1.1vh)}}to{{opacity:1;transform:none}}}}
    @keyframes measure{{from{{transform:scaleX(0)}}to{{transform:scaleX(1)}}}}
    """
    if landscape:
        css += """.shot{grid-template-columns:50% 50%;grid-template-rows:100%}
        article{padding:12vh 5vw}.s1 article{order:-1}.ln{font-size:8vmin}"""
    elif h / w < 1.45:
        css += "article{padding:3vh 8vw 5vh}.ln{font-size:7.6vmin}"
    else:
        css += "article{padding:3.6vh 9vw 16vh}"
    return ("<!doctype html><html><head><meta charset='utf-8'><style>" + "".join(fonts) + css +
            "</style></head><body>" + "".join(scenes) + "<div class='clock'></div></body></html>"), timeline


def _video_html(c, w=1080, h=1920, dur=12.0, kit=None):
    k = _motion_kit(kit)
    bg, fg, accent_colour = k["ink"], k["paper"], k["accent"]
    fonts = []
    for family, field, default in (("Display", "head_font", "archivo"), ("Text", "body_font", "inter")):
        uri = D._font_uri(k.get(field) or default)
        if uri: fonts.append(f"@font-face{{font-family:{family};src:url({uri});font-weight:100 900}}")
    if k.get("frames") and len(k["frames"]) == 3:
        timeline = _photo_timeline(c, dur)
        if timeline:
            return _photo_film(c, k, w, h, dur, fonts, timeline)
    lines = (c.get("hook_lines") or [])[:6]
    n = len(lines)
    seg = (dur - 3.4) / max(1, n - 1)          # last ~3.4 s is the end card
    scenes, caps = [], []
    for i, ln in enumerate(lines[:-1]):
        t0 = i * seg
        words = "".join(f"<span class='w' style='animation-delay:{t0 + 0.08 + k*min(.11, max(0, seg-.65)/max(1, len(ln.split()))):.2f}s'>{E(wd)}</span> " for k, wd in enumerate(ln.split()))
        accent = " acc" if i % 2 else ""
        scenes.append(f"<div class='sc{accent}' style='animation:scene {seg:.2f}s linear {t0:.2f}s both'><div class='ln'>{words}</div></div>")
        caps.append((t0, t0 + seg, ln))
    t_end = dur - 3.4
    bl = "".join(f"<li style='animation-delay:{t_end + 0.7 + k*0.25:.2f}s'><b>&#10003;</b>{E(x)}</li>" for k, x in enumerate(c["bullets"]))
    caps.append((t_end, dur, lines[-1] if lines else c["cta"]))
    cap_html = "".join(f"<div class='cap' style='animation:cap {b-a:.2f}s linear {a:.2f}s both'>{E(t)}</div>" for a, b, t in caps)
    css = f"""
*{{margin:0;padding:0;box-sizing:border-box}} html,body{{width:{w}px;height:{h}px;overflow:hidden;background:{bg}}}
body{{font-family:'Text',sans-serif,sans-serif;color:{fg};-webkit-font-smoothing:antialiased}}
.bg{{position:absolute;inset:-10%;background:radial-gradient(60% 40% at 80% 20%,{accent_colour}33,transparent 70%),radial-gradient(60% 40% at 10% 90%,{accent_colour}20,transparent 70%),{bg};animation:drift {dur}s linear 0s both}}
.grain{{position:absolute;inset:0;background-image:radial-gradient(rgba(255,255,255,.05) 1px,transparent 1px);background-size:6px 6px}}
.prog{{position:absolute;left:60px;right:60px;top:70px;height:8px;border-radius:9px;background:{fg}44;overflow:hidden}}
.prog i{{display:block;height:100%;background:{accent_colour};transform-origin:left;animation:prog {dur}s linear 0s both}}
.brand{{position:absolute;top:110px;left:60px;font:600 26px 'Text',sans-serif;letter-spacing:.16em;text-transform:uppercase;color:{fg}}}
.sc{{position:absolute;inset:0;display:flex;align-items:center;padding:0 80px;opacity:0}}
.ln{{font-family:'Display',sans-serif;text-transform:uppercase;font-size:168px;line-height:.98}}
.acc .ln{{color:{accent_colour}}}
.w{{display:inline-block;opacity:0;transform:translateY(60px) scale(.92);animation:pop .42s cubic-bezier(.2,.9,.2,1.2) both}}
.end{{position:absolute;inset:0;display:flex;flex-direction:column;justify-content:center;padding:0 80px;opacity:0;animation:fadein .5s ease-out {t_end:.2f}s both}}
.end .ey{{font:600 28px 'Text',sans-serif;letter-spacing:.16em;text-transform:uppercase;color:{accent_colour}}}
.end .hl{{font-family:'Display',sans-serif;text-transform:uppercase;font-size:118px;line-height:1;margin-top:20px}} .end .hl em{{font-style:normal;color:{accent_colour}}}
.end ul{{list-style:none;margin-top:46px}}
.end li{{font:600 42px 'Text',sans-serif;padding:16px 0;display:flex;gap:22px;align-items:center;opacity:0;animation:slide .45s ease-out both}}
.end li b{{display:grid;place-items:center;width:56px;height:56px;border-radius:14px;background:{accent_colour};color:{bg};font-size:30px}}
.cta{{margin-top:56px;align-self:flex-start;background:{fg};color:{bg};border-radius:999px;padding:34px 54px;font:800 44px 'Text',sans-serif;opacity:0;animation:slide .5s ease-out {t_end+1.6:.2f}s both,pulse 1.2s ease-in-out {t_end+2.2:.2f}s 2}}
.cap{{position:absolute;left:60px;right:60px;bottom:180px;text-align:center;font:700 44px/1.25 'Text',sans-serif;padding:22px 30px;border-radius:20px;background:rgba(0,0,0,.62);opacity:0}}
@keyframes scene{{0%{{opacity:0;transform:scale(1.04)}}6%{{opacity:1;transform:scale(1)}}88%{{opacity:1}}100%{{opacity:0;transform:scale(.97)}}}}
@keyframes pop{{to{{opacity:1;transform:none}}}}
@keyframes fadein{{to{{opacity:1}}}}
@keyframes slide{{from{{opacity:0;transform:translateX(-40px)}}to{{opacity:1;transform:none}}}}
@keyframes pulse{{50%{{transform:scale(1.05)}}}}
@keyframes cap{{0%{{opacity:0}}4%{{opacity:1}}96%{{opacity:1}}100%{{opacity:0}}}}
@keyframes prog{{from{{transform:scaleX(0)}}to{{transform:scaleX(1)}}}}
@keyframes drift{{from{{transform:translate(0,0) rotate(0)}}to{{transform:translate(-3%,2%) rotate(4deg)}}}}
"""
    css += "".join(fonts) + """
.ln,.hl{font-weight:800;overflow-wrap:anywhere;letter-spacing:-.035em}
.w{max-width:100%;overflow-wrap:anywhere}
.cap{bottom:5%;color:white;overflow-wrap:anywhere;background:rgba(0,0,0,.8)}
.sc,.end{top:18%;bottom:22%}
.end li b{flex-shrink:0}
.cta{max-width:96%;overflow-wrap:anywhere}
.brand{right:60px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
@media(max-height:1400px){
 .prog{top:42px}.brand{top:76px}.end li{font-size:32px;padding:7px 0}
 .end li b{width:42px;height:42px}.end ul{margin-top:22px}
 .cta{margin-top:25px;padding:20px 32px;font-size:36px}
 .cap{font-size:34px;padding:14px 20px}.end .hl{font-size:82px}
}
"""
    css += {
        "editorial": ".ln,.end .hl{text-transform:none;font-weight:500;line-height:1.08}.cta{border-radius:4px}.w{transform:translateY(25px)}",
        "minimal-frame": ".grain{inset:26px;border:2px solid currentColor;background:none}.ln{text-align:center;width:100%;text-transform:none}",
        "soft-round": ".ln{text-transform:none;text-align:center;width:100%}.sc{border-radius:90px;background:rgba(128,128,128,.1)}",
        "sticker": ".ln{transform:rotate(-4deg)}.acc .w{background:" + accent_colour + ";color:" + bg + ";border-radius:.1em;padding:0 .08em}",
        "underline": ".acc .ln{text-decoration:underline;text-underline-offset:.08em}.cta{border-radius:0}",
        "bold-type": ".ln{font-weight:900;line-height:.94}.cta{border-radius:6px}.w{transform:translateX(-60px)}",
    }.get(k.get("style"), "")
    body = (f"<div class='bg'></div><div class='grain'></div><div class='prog'><i></i></div><div class='brand'>{E(k.get('name') or c['offer'])}</div>{''.join(scenes)}"
            f"<div class='end'><span class='ey'>{E(c['eyebrow'])}</span><div class='hl'>{_headline_html(c)}</div><ul>{bl}</ul><span class='cta'>{E(c['cta'])} &rarr;</span></div>{cap_html}")
    return f"<!doctype html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{body}</body></html>", caps

def _srt(caps):
    def ts(t): ms = int(round(t * 1000)); return f"{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}"
    return "\n".join(f"{i}\n{ts(a)} --> {ts(b)}\n{t}\n" for i, (a, b, t) in enumerate(caps, 1))

def render_video(copy, name, out_dir=None, dur=12.0, fps=24, size=(1080, 1920), kit=None):
    """Kinetic-type 9:16 MP4 (H.264, yuv420p, faststart) + .srt captions. Returns (mp4_path, srt_path)."""
    from playwright.sync_api import sync_playwright
    out_dir = Path(out_dir or C.FILES); out_dir.mkdir(parents=True, exist_ok=True)
    w, h = size
    doc, caps = _video_html(copy, w, h, dur, kit=kit)
    tmp = Path(tempfile.mkdtemp(prefix="ihv_"))
    try:
        with sync_playwright() as pw:
            b = _browser(pw)
            try:
                pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
                pg.set_content(doc, wait_until="load")
                pg.evaluate("""async () => {
                    await document.fonts.ready;
                    document.getAnimations().forEach(a => a.pause());
                    for (const node of document.querySelectorAll('.ln,.hl')) {
                        const parent = node.parentElement;
                        let size = parseFloat(getComputedStyle(node).fontSize);
                        const limit = parent.clientHeight * (node.matches('.hl') ? .36 : .84);
                        while (size > 32 && (node.offsetHeight > limit || node.scrollWidth > node.clientWidth + 2)) {
                            node.style.fontSize = (size -= 4) + 'px';
                        }
                    }
                    const end = document.querySelector('.end');
                    if (!end) return;
                    const height = [...end.children].reduce((sum, el) =>
                        sum + el.offsetHeight + parseFloat(getComputedStyle(el).marginTop), 0);
                    if (height > end.clientHeight) end.style.transform = 'scale(' + end.clientHeight / height + ')';
                }""")
                for f in range(int(dur * fps)):
                    t = f / fps * 1000
                    pg.evaluate("t => document.getAnimations().forEach(a => { a.currentTime = t; })", t)
                    _capture(pg, path=str(tmp / f"f{f:05d}.jpg"), type="jpeg", quality=92)
            finally:
                b.close()
        mp4 = out_dir / f"{name}.mp4"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-framerate", str(fps), "-i", str(tmp / "f%05d.jpg"),
                        "-c:v", "libx264", "-preset", "medium", "-crf", "19", "-pix_fmt", "yuv420p", "-movflags", "+faststart", "-threads", "2", str(mp4)],
                       check=True, timeout=300)
        srt = out_dir / f"{name}.srt"; srt.write_text(_srt(caps))
        return mp4, srt
    finally:
        shutil.rmtree(tmp, ignore_errors=True)

def want_secs(text, default=12.0):
    """The length the person asked for ('a 10 second video', '15s reel'), clamped to 8-30 s; 12 s if they didn't say."""
    m = re.search(r"\b(\d{1,2})\s*-?\s*(?:seconds?|secs?|s)\b", str(text or ""), re.I)
    return float(min(30, max(8, int(m.group(1))))) if m else float(default)

class RenderFailed(Exception):
    """An in-house render that delivered no file: a short error type and a plain sentence for the member (no paths, no secrets)."""
    def __init__(self, code, text):
        self.code, self.text = code, text
        super().__init__(f"{code}: {text}")


def explain(e):
    """(error type, plain sentence) for why a render failed. Never a server path, never a key."""
    from . import usage as _um
    if isinstance(e, RenderFailed): return e.code, e.text
    if isinstance(e, _um.PaymentsFrozen): return "payments_paused", "Paid actions are paused while a card dispute is open, so no render was made. Nothing was charged."
    if isinstance(e, _um.OutOfCredits):
        return "out_of_credits", f"Not enough credits for a render ({getattr(e, 'cost', 0):g} needed, {getattr(e, 'balance', 0):g} left). Nothing was charged."
    if isinstance(e, _um.UsageLimit): return "daily_limit", "Today's render limit for this workspace is reached. It resets at midnight UTC. Nothing was charged."
    m = f"{type(e).__name__} {e}"
    if "Executable doesn't exist" in m or "no Chrome" in m or isinstance(e, FileNotFoundError) and "chrom" in m.lower():
        return "renderer_missing", "This server has no headless browser to lay the ad out."
    if "ffmpeg" in m.lower() or isinstance(e, subprocess.CalledProcessError): return "video_encode", "The video encoder on this server failed."
    if "Target page, context or browser has been closed" in m or "browserType.launch" in m or "Browser closed" in m:
        return "renderer_launch", "The ad designer's browser crashed while starting."
    if isinstance(e, subprocess.TimeoutExpired) or "Timeout" in type(e).__name__: return "render_timeout", "The render took too long and was stopped."
    if isinstance(e, MemoryError): return "out_of_memory", "The server ran out of memory while rendering."
    return "render_error", f"Unexpected error while rendering ({type(e).__name__})."


def chrome_ok():
    """Headless Chrome present on this host (chrome_bin found a binary)? Without it the ad goes straight to the Pillow/ffmpeg layout."""
    import os
    return bool(CHROME) and os.path.isfile(CHROME)


def make(kind, aspect, copy, jid, layout=None, dur=12.0, user=None, kit=None, research=None):
    """Render the in-house ad for a job id. Image: the requested size in the lead layout, plus the other sizes and layouts as variants.
    Layouts are ranked on the structure of the market's live winning ads; imagery and colours come from the person's own uploads and site.
    Billing (fix 13 Nov): the render's credits are HELD first and spent only when a file is delivered; any failure gives them back.
    If headless Chrome is missing or fails, the plainer Pillow/ffmpeg layout (inhouse_basic) still delivers, labelled."""
    from . import usage as _um
    try:
        with _um.hold("media_render", 1, f"inhouse {kind} {jid}"):
            out = _make(kind, aspect, copy, jid, layout, dur, user, kit, research)
            dup = duplicate_of(out.get("file"), jid)
            if dup: raise _Duplicate(out, dup)   # same bytes as an ad this workspace already paid for: give the hold back
            return out
    except _Duplicate as d:   # fix 13 Nov v2: never bill twice for identical bytes; deliver it, labelled, at no charge
        return {**d.out, "charged": 0, "duplicate_of": d.dup,
                "spec": (d.out.get("spec") or "") + " · identical to an ad you already have, so it wasn't charged"}


class _Duplicate(Exception):
    def __init__(self, out, dup): self.out, self.dup = out, dup; super().__init__("duplicate render")


def _sha(p):
    import hashlib
    try: return hashlib.sha256(Path(p).read_bytes()).hexdigest()
    except OSError: return None


def duplicate_of(name, jid):
    """The id of an earlier delivered job in THIS workspace whose file has the same bytes, else None."""
    if not name: return None
    h = _sha(Path(C.FILES) / name)
    if not h: return None
    try:
        from . import creative_jobs as CJ
        cur = CJ._load(); me = (cur.get(jid) or {}).get("tenant")
        for oid, o in cur.items():
            if oid == jid or o.get("status") != "done" or not o.get("file") or o.get("tenant") != me: continue
            if o.get("sha256") == h or (not o.get("sha256") and _sha(Path(C.FILES) / o["file"]) == h): return oid
    except Exception: return None
    return None


SLIDES = contextvars.ContextVar("inhouse_carousel_slides", default=0)   # v5 P1-4: the number of slides the member asked for; 0 = not said


def _exact(slides, n):
    """Exactly n cards: the cover and the end card count. Spare points are joined onto the cards that stay (the type shrinks to fit); a short set
    gets more cards from the copy's own words, and is left short when there are none."""
    if not 2 <= n <= 12 or len(slides) == n: return slides
    cover, mid, end = slides[0], list(slides[1:-1]), slides[-1]; want = n - 2
    if len(mid) > want:
        if want:
            groups = [mid[i::want] for i in range(want)]
            mid = [{**g[0], "headline": ". ".join(str(x["headline"]).strip().rstrip(".") for x in g), "pain": ". ".join(str(x["pain"]).strip().rstrip(".") for x in g)} if len(g) > 1 else g[0] for g in groups]
        else: mid = []
    base = mid[-1] if mid else {**cover, "highlight": "", "sub": "", "bullets": [], "cta": "", "old_way": []}
    used = {str(x.get("headline") or "").strip().casefold() for x in (cover, *mid, end)}
    more = [str(x).strip() for k in ("sub", "pain", "new_way", "old_way", "hook_lines", "vo", "offer") for x in (lambda v: v if isinstance(v, (list, tuple)) else re.split(r"(?<=[.!?])\s+", str(v or "")))(cover.get(k))]
    for t in more:
        if len(mid) >= want: break
        if len(t.split()) >= 2 and t.casefold() not in used: used.add(t.casefold()); mid.append({**base, "headline": t[:160], "pain": t[:160]})
    for i, x in enumerate(mid, 1):
        x = mid[i - 1] = {**x, **({"sequence": (i, len(mid))} if x.get("sequence") else {"eyebrow": f"{i} / {len(mid)}"})}
    return [cover, *mid, end]


def carousel_slides(copy, n=0):
    return _exact(_carousel_slides(copy), n or SLIDES.get())


def _carousel_slides(copy):
    """Cover (the headline), one card per point (bullets, then the hook lines), and a CTA end card: 3-7 slides, all from the copy.

    Mid-cards set `pain` to the point as well as `headline`: the in-house callout layout (used for every
    carousel slide) paints `pain` as the hook, so a headline-only change used to render five identical PNGs."""
    # The opening and closing lines are already rendered on their own slides.
    seen = {str(copy.get(k) or "").strip().casefold() for k in ("headline", "cta", "pain")}
    pts = []
    for line in (copy.get("bullets") or []) + (copy.get("hook_lines") or [])[1:]:
        key = str(line or "").strip().casefold()
        if key and key not in seen:
            pts.append(line)
            seen.add(key)
        if len(pts) == 5:
            break
    slides = [{**copy, "eyebrow": copy.get("eyebrow") or ""}]  # keep bullets on the cover so "the new way" is not empty
    for i, p in enumerate(pts, 1):
        slides.append({**copy, "eyebrow": f"{i} / {len(pts)}", "headline": p, "pain": p, "highlight": "", "sub": "",
                       "bullets": [], "cta": "", "old_way": []})
    end_h = copy.get("cta") or copy.get("headline")
    if copy.get("grounded"):
        # Single-message cards. Never show empty comparison columns or an empty action pill.
        for index, slide in enumerate(slides[1:], 1):
            slide["sub"] = copy["offer"]
            slide["sequence"] = (index, len(pts))
        slides.append({**copy, "headline": copy["offer"], "sub": copy["sub"], "highlight": "", "eyebrow": copy["eyebrow"]})
        slides[0].update(cta="", sub=copy["offer"] if copy["headline"] != copy["offer"] else copy["eyebrow"])
        detail = copy["sub"].removeprefix(copy["offer"] + ". ")
        slides[-1].update(closing=True, sub=detail if detail != copy["offer"] else "")
        return slides
    slides.append({**copy, "eyebrow": copy.get("offer") or "", "headline": end_h, "pain": end_h or copy.get("pain"),
                   "highlight": "", "bullets": copy.get("bullets") or []})
    return slides


def _make_carousel(copy, jid, aspect, k):
    """Fix 13 Nov v2 (I-4): a real multi-card carousel, one PNG per slide (designed layout when Chrome runs, else the simple one)."""
    from . import inhouse_basic as B
    aspect = aspect if aspect in ("1:1", "4:5") else "1:1"
    slides = carousel_slides(copy); names = [f"{jid}_s{i}.png" for i in range(1, len(slides) + 1)]
    names[0] = f"{jid}.png"
    why = None if chrome_ok() else explain(RenderFailed("renderer_missing", "This server has no headless browser to lay the ad out."))
    paths = None
    if not why:
        layout = "feature" if copy.get("grounded") or not copy.get("old_way") else "callout"
        try: paths = _render_batch([(s, layout, aspect, n) for s, n in zip(slides, names)], C.FILES, k)
        except Exception as e: why = explain(e)
    if paths is None:
        paths = [B.render_images(s, [("basic", aspect, n)], C.FILES, kit=k, sizes=SIZES, seed=_seed(jid) + i)[0] for i, (s, n) in enumerate(zip(slides, names))]
    w, h = SIZES[aspect]
    return {"file": paths[0].name, "variants": [{"label": f"Slide {i}", "file": p.name, "aspect": aspect} for i, p in enumerate(paths[1:], 2)],
            "copy": copy, "layout": "carousel", "renderer": "basic" if why else "chrome", "renderer_note": why[1] if why else None, "aspect": aspect,
            "slides": len(paths), "spec": f"Made in-house · carousel · {len(paths)} slides · {w}×{h} PNG each" + (" · simple layout" if why else "")}


def _make(kind, aspect, copy, jid, layout=None, dur=12.0, user=None, kit=None, research=None):
    from . import inhouse_basic as B
    copy = norm_copy(copy)
    if kind == "carousel": return _make_carousel(copy, jid, aspect, kit or D.kit(user))
    why = None if chrome_ok() else explain(RenderFailed("renderer_missing", "This server has no headless browser to lay the ad out."))
    if kind == "video":
        dur = float(dur or 12.0)
        motion_kit = _motion_kit(kit or D.kit(user))
        timeline = _photo_timeline(copy, dur) if user and copy.get("grounded") else []
        if timeline and not why:
            from . import brand_kit
            try:
                _, visual = D.photo_story(brand_kit.active_design(user))
                if len(visual) == 3 and all(Path(path).stat().st_size <= 6_000_000 for path in visual.values()):
                    motion_kit["frames"] = [D._uri(visual[angle]) for angle in ("question", "demonstration", "invitation")]
            except OSError:
                pass  # An asset was removed while the order was being prepared.
        mp4 = srt = None
        vsize = VIDEO_SIZES.get(aspect, VIDEO_SIZES["9:16"])   # fix 13 Nov v2: a 1:1 video is 1:1, not the 9:16 cut
        if not why:
            try: mp4, srt = render_video(copy, jid, dur=dur, size=vsize, kit=motion_kit)
            except Exception as e: why = explain(e)
        if mp4 is None:
            try: mp4, srt = B.render_video(copy, jid, C.FILES, dur=dur, size=vsize, seed=_seed(jid), kit=motion_kit)
            except Exception as e:
                code, text = explain(e)
                raise RenderFailed(why[0] if why else code, (why[1] + " " if why else "") + "The simple video fallback failed too: " + text) from e
        edited = bool(not why and motion_kit.get("frames") and timeline)
        voice_text = " ".join(line if line.endswith((".", "?", "!")) else line + "." for _, _, line in timeline) if edited else copy.get("vo")
        vo = add_voiceover(mp4, voice_text or "", dur=dur)
        return {"file": mp4.name, "variants": [{"label": "Captions (.srt)", "file": srt.name}], "copy": copy, "secs": dur,
                "renderer": "basic" if why else "chrome", "renderer_note": why[1] if why else None,
                "spec": ("Made in-house · simple text-on-colour motion cut (the full motion designer isn't available on this server) · "
                         if why else "Made in-house · photo motion preview · " if edited else "Made in-house · kinetic-type motion ad · ") + f"{vsize[0]}×{vsize[1]} · {dur:g} s · captions burned in" + (" · neutral AI voice-over" if vo else " · silent"),
                "aspect": aspect if aspect in VIDEO_SIZES else "9:16"}
    aspect = aspect if aspect in SIZES else "4:5"
    order, note = D.research_order(research)
    k = kit or D.kit(user)
    lead = layout if layout in (*LAYOUTS, "feature") else D.lead_layout(copy, k, order, note)
    others = [a for a in SIZES if a != aspect]
    w, h = SIZES[aspect]
    if not why:
        if k.get("client"):
            order = D.client_layouts(order, note)
            if lead not in order: lead = order[0]
        alts = [l for l in order if l != lead]
        jobs = [(lead, aspect, f"{jid}.png")] + [(lead, a, f"{jid}_{a.replace(':', 'x')}.png") for a in others] + [(l, aspect, f"{jid}_{l}.png") for l in alts]
        try:
            paths = render_images(copy, jobs, kit=k)
            var = [{"label": f"{LAYOUT_NAMES[l]} · {a}", "file": p.name, "aspect": a} for (l, a, _), p in zip(jobs[1:], paths[1:])]
            used = [x for x in ("logo", "headshot", "photo") if (k.get("images") or {}).get(x)]
            bits = [f"Made in-house · {LAYOUT_NAMES[lead]} layout · {w}×{h} PNG + 1:1, 4:5, 9:16",
                    "brand colours from your website" if k.get("source") == "website" else "client palette" if k.get("client") else "house palette (add your website to your profile for your brand colours)",
                    ("your " + " + ".join(used)) if used else "art drawn in-house (upload a logo or headshot to use your own)"]
            return {"file": paths[0].name, "variants": var, "copy": copy, "layout": lead, "modelled_on": note, "renderer": "chrome",
                    "spec": " · ".join(bits) + (f". {note}" if note else "")}
        except Exception as e:
            why = explain(e)
    jobs = [("basic", aspect, f"{jid}.png")] + [("basic", a, f"{jid}_{a.replace(':', 'x')}.png") for a in others]
    try: paths = B.render_images(copy, jobs, C.FILES, kit=k, sizes=SIZES, seed=_seed(jid))
    except Exception as e:
        code, text = explain(e)
        raise RenderFailed(why[0], why[1] + " The simple image fallback failed too: " + text) from e
    var = [{"label": f"Simple layout · {a}", "file": p.name, "aspect": a} for (_, a, _n), p in zip(jobs[1:], paths[1:])]
    return {"file": paths[0].name, "variants": var, "copy": copy, "layout": "basic", "renderer": "basic", "renderer_note": why[1],
            "spec": f"Made in-house · simple layout from your copy (the full ad designer isn't available on this server right now) · {w}×{h} PNG + the other two sizes"}


def add_voiceover(mp4, text, dur=12.0):
    """Neutral TTS voice-over (never a cloned voice) muxed under the motion ad. Returns True if added; the silent cut stays if TTS is unavailable."""
    if not str(text).strip(): return False
    try:
        from . import voice
        audio, mime = voice.tts(text)
    except Exception:
        return False
    mp4 = Path(mp4); tmp = mp4.with_suffix(".vo." + ("wav" if "wav" in mime else "mp3")); out = mp4.with_suffix(".av.mp4")
    try:
        tmp.write_bytes(audio)
        r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(tmp)], capture_output=True, text=True, timeout=30)
        a = float((r.stdout or "0").strip() or 0)
        if a <= 0 or a > 1.3 * (dur - 0.6):
            return False  # Never cut off the final instruction or CTA to fit the time slot.
        tempo = max(1.0, a / (dur - 0.6))
        af = f"adelay=300|300,atempo={tempo:.3f},apad,afade=t=out:st={dur-0.5}:d=0.5"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-i", str(tmp), "-filter:a", af, "-t", str(dur), "-map", "0:v", "-map", "1:a",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)], check=True, timeout=120)
        out.replace(mp4); return True
    except Exception:
        return False
    finally:
        tmp.unlink(missing_ok=True); out.unlink(missing_ok=True)
