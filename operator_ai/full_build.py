"""Full builds for the two 'build it for me' skills (Junior, 29 Oct 13:50): Webinar and Make ads produce the FINISHED assets, not a plan.

Flow (aim < 60s): one small 'spine' call fixes the shared decisions (title, promise, 3 secrets / the angles), then the parts are written
IN PARALLEL (ThreadPoolExecutor, the caller's tenant/db context and AI gates carried into every worker) and each part is noted on the run
trace as it lands, so Watch it work ticks through section by section.
- webinar: word-for-word presenter script (hook, story, 3 secrets, transition, offer stack, close, Q&A), a slide deck (one slide per beat:
  headline, body, speaker notes) saved as .pptx + .html, registration page copy, confirmation + reminder sequence, replay + follow-up.
- ads: angles, 3 complete ads per angle with hook / primary text / headline / description / CTA per placement, a video script with a
  shot list per angle, a creative brief per ad (image prompt that the Higgsfield generator can take), hooks bank and a test plan.
Same rules as every deliverable: [S#] only from the sources, no invented results / testimonials / income claims / fake scarcity,
placeholders for proof, AI-disclosed, never speaks as a real person. If any part fails, the rest still ships and the gap is labelled."""
from . import mbang_method as _mm
import contextvars
import json
import re
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from . import llm, tools, tenancy
from .config import DATA_DIR
from .runtime import scrub

FULL = {"webinar", "ads"}
FILES = DATA_DIR / "deliverable_files"
STYLE = ("STYLE (match the coaching structure): direct and plain-spoken; make a claim, give the reason, give a concrete example, "
         "check in with a short 'right?' now and then, then give the move. Short punchy lines. Use the existing frameworks only when they "
         "appear in the SOURCES, with [S#]. If THEIR BUSINESS gives a name, niche, offer, price or tone, write for exactly that business in that tone. ")
RULES = ("RULES: never invent results, testimonials, client names, income claims, guarantees or statistics. Omit missing details. "
         "Never use bracketed slots. No fake scarcity or false urgency (never 'limited spots', 'spots filling', 'before spots fill', 'only N left'). "
         "Describe the offer ONLY with what THEIR BUSINESS gives: never invent an offer length (weeks, months), a session cadence, templates, checklists, community or bonuses. "
         "Do not speak as MBang or any real person; omit the presenter name if unknown. British spelling. Cite [S#] only for lines that come from the SOURCES. ")

_GUIDANCE = contextvars.ContextVar("full_build_guidance", default=())


def _ctx_runner(guidance=()):
    """Carry the caller's contextvars (tenant, db) and llm thread gates (offline / demo proxy) into a worker thread."""
    ctx = contextvars.copy_context()
    ctx.run(_GUIDANCE.set, guidance)
    off, demo = getattr(llm._OFF, "on", False), getattr(llm._DEMO, "on", None)
    def run(fn, *a):
        def inner():
            llm._OFF.on, llm._DEMO.on = off, demo
            try: return fn(*a)
            finally: llm._OFF.on, llm._DEMO.on = False, None
        return ctx.copy().run(inner)
    return run

def _call(system, user, max_tokens, temperature=0.5):
    from . import member_method
    out, _ = member_method.writer_chat(_GUIDANCE.get(), system, user, json_mode=True, max_tokens=max_tokens, temperature=temperature)
    return out

def _secs(out):
    return [s for s in (out.get("sections") or []) if isinstance(s, dict) and str(s.get("body") or "").strip()]

# ---------------- webinar ----------------
W_SPINE = ("Return JSON: {\"title\": webinar title, \"promise\": one-line promise (no income figures), \"audience\": who it's for, "
           "\"big_belief\": the one belief the webinar installs, \"secrets\": [3 short names of the 3 teaching points, each a belief shift], "
           "\"offer_name\": .., \"offer_core\": one line on what they get, \"length_min\": 60-90}")
W_PARTS = [
    ("script_open", "Presenter script, part 1", 3200,
     "Write the WORD-FOR-WORD presenter script for: (1) 'Hook and promise (0:00-0:05)' - pattern interrupt, who it's for, the promise, why stay "
     "to the end, rules of the room; (2) 'Origin story and the big belief (0:05-0:15)' - an epiphany-bridge story only if supplied by "
     "the presenter, the old way vs the new way, the big belief. Every spoken line in full, stage directions in [brackets], "
     "timings in each heading. Return JSON {\"sections\": [{\"heading\": .., \"body\": markdown}]} (2 sections)."),
    ("script_teach", "Presenter script, part 2", 3800,
     "Write the WORD-FOR-WORD presenter script for the three teaching sections, one section each: 'Secret 1: <name> (0:15-0:27)', "
     "'Secret 2: <name> (0:27-0:39)', 'Secret 3: <name> (0:39-0:50)'. Each one breaks a false belief (the vehicle, internal, external), "
     "teaches the what not the full how, has a concrete example, a 'right?' check-in, a chat prompt, and a mini-close into the next. "
     "Return JSON {\"sections\": [{\"heading\": .., \"body\": markdown}]} (3 sections)."),
    ("script_close", "Presenter script, part 3", 3800,
     "Write the WORD-FOR-WORD presenter script for: 'Transition to the offer (0:50-0:53)', 'The offer stack (0:53-1:03)' (each component, what "
     "it does for them, price and bonuses only if supplied, risk reversal without guarantees of outcome), "
     "'The close (1:03-1:08)' (clear single call to action, deadline only if supplied), and 'Q&A: the 6 objections answered' (time, money, "
     "'will it work for me', 'I've tried before', partner/spouse, 'I need to think' - each answered in the presenter's words). "
     "Return JSON {\"sections\": [{\"heading\": .., \"body\": markdown}]} (4 sections)."),
    ("promo", "Registration, reminders and replay", 3600,
     "Write the promotion assets: 'Registration page copy' (headline, sub-headline, 3 bullets, who it's for/not for, form CTA, "
     "confirmed dates only), 'Confirmation page and email' (thank-you page copy that drives calendar add and show-up, plus the confirmation "
     "email: subject + body), 'Reminder sequence' (emails + SMS: day before, morning of, 1 hour, 15 minutes, 'we're live' - subject + body each), "
     "'Replay and follow-up sequence' (replay email, 2 follow-ups for attendees, 2 for no-shows, the last-call note only if a deadline was given). "
     "Return JSON {\"sections\": [{\"heading\": .., \"body\": markdown}]} (4 sections)."),
    ("deck", "Slide deck", 4000,
     "Write the slide deck: 20-26 slides, ONE slide per beat of the webinar in order (title, promise, who it's for, story beats, big belief, "
     "each secret's 2-3 slides, transition, each offer component, the stack, the CTA, Q&A). Return JSON {\"slides\": [{\"beat\": short section "
     "name, \"headline\": max 9 words, \"body\": [1-4 short bullets], \"notes\": speaker notes, 1-3 sentences}]}. No [S#] on slides."),
]

def pin_webinar_offer(spine, ctx_line, request):
    """The offer name is the member's, or a blank they still have to fill. Never a name the model made up."""
    spine = dict(spine or {})
    m = re.search(r"(?:^|[;\n])\s*offer:\s*([^;\n]+)", ctx_line or "", re.I)
    real = (m.group(1).strip() if m else "") or ""
    if not real:
        named = re.search(r"\b(?:i sell|we sell|my offer is|the offer is)\s+([^.\n]{3,120})", request or "", re.I)
        real = named.group(1).strip() if named else ""
    if real:
        spine["offer_name"] = real[:160]
        return spine
    invented = str(spine.get("offer_name") or "").strip()
    blob = f"{request or ''} {ctx_line or ''}".lower()
    if invented and invented.lower() not in blob:
        spine["offer_name"] = "[your offer]"
    return spine

def _w_spine(request, ctx_line, ev):
    sys = tools.persona("coach") + "\n\n" + STYLE + RULES + "\nTASK: decide the spine of a webinar for this business. " + W_SPINE
    return _call(sys, f"REQUEST: {request}\nTHEIR BUSINESS: {ctx_line or 'not given: omit unknowns'}\n\nSOURCES:\n{tools.fmt_evidence(ev[:6], 450)}", 600, 0.4)

def _w_part(spec, spine, request, ctx_line, ev):
    key, _label, mt, task = spec
    sys = tools.persona("coach") + "\n\n" + STYLE + RULES + "\nTASK: " + task
    user = (f"WEBINAR SPINE (keep to it exactly): {json.dumps(spine)[:1500]}\nREQUEST: {request}\nTHEIR BUSINESS: {ctx_line or 'not given: omit unknowns'}"
            f"\n\nSOURCES:\n{tools.fmt_evidence(ev, 500)}")
    return _call(sys, user, mt)

# ---------------- ads ----------------
A_SPINE = ("Return JSON: {\"title\": short package title, \"offer\": one line, \"audience\": who, \"angles\": [3 objects {\"name\": .., "
           "\"core_idea\": the belief or pain it hits, \"why\": one line, \"format\": \"static|video|carousel\"}]}")
PLACEMENTS = "Facebook/Instagram Feed (1:1 or 4:5), Instagram Stories/Reels (9:16), Facebook right column/desktop (1.91:1 headline-led)"

# Addendum 1 (t985u) item 5. Live: the image ad copy said "built these from the package spine angles" and "that's where I put the bulk of
# the spend". The plan the parts share was handed to the writer under our own working name, and nothing told it no campaign exists yet.
PLAN_LABEL = "AGREED PLAN (working notes for you only: never mention them, the plan, or how these ads were put together)"
NO_CAMPAIGN = ("\nNothing has been launched and no money has been spent: never write as if a campaign is running, as if you chose where the "
               "budget went, or as if there are results. Talk only about the ads and what the member does next.")

def _a_spine(request, ctx_line, ev):
    sys = tools.persona("copy") + "\n\n" + RULES + "\nTASK: pick 3 distinct ad angles to test for this offer (angles, not wording tweaks). "
    sys += ("Start with buyers already shopping for the outcome. For each angle choose a different supported reason to buy. "
            "Changing a hook, setting, presenter or colour alone does not count. Tie each reason to evidence in the brief. "
            "Use the course method: hook, reasons with a concrete demonstration, one specific next action. " + A_SPINE)
    return _call(sys, f"REQUEST: {request}\nTHEIR BUSINESS: {ctx_line or 'not given: omit unknowns'}\n\nSOURCES:\n{tools.fmt_evidence(ev[:6], 450)}", 600, 0.5)

def _a_angle(i, angle, spine, request, ctx_line, ev):
    sys = (tools.persona("copy") + "\n\n" + RULES +
           f"\nTASK: write the finished ads for ONE angle. 3 complete ads, each for a different placement ({PLACEMENTS}). For each ad give: "
           "name, placement, aspect (1:1|4:5|9:16|1.91:1), hook (first line that stops the scroll), primary_text (full ad body, line breaks, 60-150 words, "
           "placeholders for proof), headline (max 40 chars), description (max 30 chars), cta (Meta button e.g. Learn More / Apply Now / Sign Up / Book Now), "
           "and creative_brief {format, first_3_seconds (video only; leave out for static/carousel), visual, on_screen_text, image_prompt: a self-contained prompt for an image model: scene, "
           "style, lighting, composition, on-image headline text in quotes; no people's faces, no logos, no real people}. "
           "Anchor every placement in a scene this audience recognises, with a visible demonstration of this buying reason. "
           "Use the same concrete next action throughout. No generic offices, text-only slides or imaginary proof. "
           f"Then ONE {60 if i % 2 else 30}-second video script unless the user specified a duration. "
           "Give a timed shot list (shot, on-screen text, voiceover line) and a caption. The first shot must stand alone as a "
           "five-second clip: start on a physical detail in motion. Then show why it matters. In longer cuts address a real objection "
           "in the buyer's words. End on the offer's one next step. Use at most two spoken words per second. "
           "Return JSON {\"ads\": [..3..], \"video\": {\"title\": .., \"length_s\": n, \"shots\": [{\"t\": \"0-3s\", \"shot\": .., \"on_screen\": .., \"vo\": ..}], \"caption\": ..}}")
    user = (f"{PLAN_LABEL}: {json.dumps(spine)[:1200]}\nTHIS ANGLE ({i}): {json.dumps(angle)[:500]}\nREQUEST: {request}\n"
            f"THEIR BUSINESS: {ctx_line or 'not given: omit missing information'}\n\nSOURCES:\n{tools.fmt_evidence(ev, 450)}")
    return _call(sys, user, 3400, 0.6)

def _angle_problems(o, spine):
    from . import copy_gate
    ads = [x for x in ((o or {}).get("ads") or []) if isinstance(x, dict)]
    if not ads: return ["No ads came back"]
    from . import gen_guard   # addendum 1 item 5: the whole ad is read, not only its hook and headline
    v = (o or {}).get("video") if isinstance((o or {}).get("video"), dict) else {}
    vid = [f"Video script: {p}" for s in [{"caption": v.get("caption")}] + [x for x in (v.get("shots") or []) if isinstance(x, dict)] for p in gen_guard.ad_text_problems(s)]
    return [f"{x.get('name') or 'Ad ' + str(n)}: {p}" for n, x in enumerate(ads, 1)
            for p in copy_gate.ad_problems(x, spine.get("offer") or "", spine.get("audience") or "") + gen_guard.ad_text_problems(x)] + vid

def _a_angle_checked(i, angle, spine, request, ctx_line, ev):
    """F-155: every angle's ads pass the copy gate before anything is shown. A failing set is written once more with the problems
    named; the better of the two ships, and anything still wrong is listed in the package (`_qa`) instead of being hidden."""
    o = _a_angle(i, angle, spine, request, ctx_line, ev)
    bad = _angle_problems(o, spine)
    if bad:
        fix = ("\nFIX THESE IN THE FIRST DRAFT (every line must be a complete sentence with no word missing, name the audience or the offer's "
               "result in the brief's own words, use no AI-sounding words, and never mention how the ads were made or any ad spend): " + "; ".join(bad)[:900])
        try:
            o2 = _a_angle(i, angle, spine, request + fix, ctx_line, ev); bad2 = _angle_problems(o2, spine)
            if len(bad2) < len(bad): o, bad = o2, bad2
        except Exception: pass
    if isinstance(o, dict) and bad: o["_qa"] = bad
    return o

def _a_extras(spine, request, ctx_line, ev):
    sys = (tools.persona("coach") + "\n\n" + STYLE + RULES +
           "\nTASK: for this ad package write: 'Hooks bank' (12 scroll-stopping first lines across the angles), and 'Test plan' (how to launch "
           "and judge these ads: structure, one ad per ad set or similar from the sources, what to read after 3 and 7 days, IF/THEN kill and scale "
           "rules, no invented benchmarks - omit missing targets). "
           "Also a summary (2-3 sentences, coaching voice), best_practice (markdown bullets, no [S#]) and next_steps (3 imperative steps; never invent a daily budget, spend or ad account detail the member didn't give, write [daily budget] instead). "
           "Return JSON {\"summary\": .., \"sections\": [{\"heading\": .., \"body\": markdown}], \"best_practice\": .., \"next_steps\": [..]}")
    return _call(sys + NO_CAMPAIGN, f"{PLAN_LABEL}: {json.dumps(spine)[:1200]}\nREQUEST: {request}\nTHEIR BUSINESS: {ctx_line or 'not given'}\n\nSOURCES:\n{tools.fmt_evidence(ev, 500)}", 2400)

def _ad_md(a):
    cb = a.get("creative_brief") if isinstance(a.get("creative_brief"), dict) else {}
    return "\n".join(x for x in [
        f"### {a.get('name') or 'Ad'} · {a.get('placement') or ''} · {a.get('aspect') or ''}", "",
        f"**Hook:** {a.get('hook') or ''}", "", "**Primary text:**", "", str(a.get("primary_text") or "").strip(), "",
        f"**Headline:** {a.get('headline') or ''}  ", f"**Description:** {a.get('description') or ''}  ", f"**CTA button:** {a.get('cta') or ''}", "",
        "**Creative brief:** " + "; ".join(f"{k.replace('_', ' ')}: {v}" for k, v in cb.items() if k != "image_prompt" and v),
        (f"\n**Image prompt:** {cb.get('image_prompt')}" if cb.get("image_prompt") else ""), ""] if x is not None)

def timeline(v):
    shots = [s for s in v.get("shots") or [] if isinstance(s,dict)]
    match = re.search(r"\d+",str(v.get("length_s") or 30))
    length = int(match[0]) if match and int(match[0]) else 30
    start = 0
    for i,s in enumerate(shots,1):
        times = re.findall(r"\d+(?:\.\d+)?",str(s.get("t","")))
        end = float(times[-1]) if len(times)==2 else 0
        if not start < end < length: end = start+(length-start)/(len(shots)-i+1)
        if i==len(shots): end = length
        s["t"] = f"{start:g}-{end:g}s"
        start = end


def _video_md(v):
    if not isinstance(v, dict): return ""
    timeline(v)
    rows = ["| Time | Shot | On screen | Voiceover |", "|---|---|---|---|"] + [
        f"| {s.get('t', '')} | {s.get('shot', '')} | {s.get('on_screen', '')} | {s.get('vo', '')} |".replace("\n", " ") for s in (v.get("shots") or []) if isinstance(s, dict)]
    return f"### Video ad: {v.get('title') or 'Script'} ({v.get('length_s') or '30'}s)\n\n" + "\n".join(rows) + f"\n\n**Caption:** {v.get('caption') or ''}\n"

# ---------------- deck files ----------------
def deck_files(slides, title, key, footer=None):
    """Write the slide deck as .pptx (python-pptx: headline, bullets, speaker notes) and a self-contained .html deck. Returns names.
    The footer label is an optional 4th argument. Callers that only pass (slides, title, key) keep working; the label then comes from _DECK_FOOTER."""
    if footer is None: footer = _DECK_FOOTER.get()
    from .clean_text import decode
    title = decode(str(title or "")); slides = [{k: [decode(x) for x in v] if isinstance(v, list) else decode(v) for k, v in s.items()} if isinstance(s, dict) else s for s in slides or []]   # A5
    title = re.sub(r"[*_`#]+", "", title).strip()
    if not re.search(r"[A-Za-z0-9]", title): title = "Webinar slides"   # 14 Dec (live): a deck was titled "****"
    d = FILES / re.sub(r"[^A-Za-z0-9_-]", "", str(key)); d.mkdir(parents=True, exist_ok=True)
    try:   # upgrade round B: the designed deck (the member's own look, checked before it is saved). Any problem -> the plain deck below.
        from . import deck_design as _dd
        if _dd.enabled():
            got = _dd.write(d, slides, title, footer or "", key=d.name); got["dir"] = d.name
            return got
    except Exception as _e:
        try:
            from . import swallowed as _sw; _sw.note("deck_design.write", _e)
        except Exception: pass
    out = {}
    try:
        from pptx import Presentation
        from pptx.util import Inches, Pt
        from pptx.dml.color import RGBColor
        p = Presentation(); p.slide_width, p.slide_height = Inches(13.333), Inches(7.5)
        blank = p.slide_layouts[6]
        for i, s in enumerate(slides):
            sl = p.slides.add_slide(blank)
            bg = sl.background.fill; bg.solid(); bg.fore_color.rgb = RGBColor(0x12, 0x14, 0x18) if i == 0 else RGBColor(0xFA, 0xF8, 0xF4)
            ink = RGBColor(0xFA, 0xF8, 0xF4) if i == 0 else RGBColor(0x16, 0x18, 0x1D)
            tb = sl.shapes.add_textbox(Inches(0.8), Inches(0.5), Inches(11.7), Inches(0.5)); r = tb.text_frame.paragraphs[0].add_run()
            r.text = str(s.get("beat") or "").upper()[:60]; r.font.size = Pt(13); r.font.bold = True; r.font.color.rgb = RGBColor(0xC2, 0x6A, 0x1B)
            hb = sl.shapes.add_textbox(Inches(0.8), Inches(1.1), Inches(11.7), Inches(1.9)); tf = hb.text_frame; tf.word_wrap = True
            r = tf.paragraphs[0].add_run(); r.text = str(s.get("headline") or ""); r.font.size = Pt(44 if i == 0 else 38); r.font.bold = True; r.font.color.rgb = ink
            body = [str(b) for b in (s.get("body") or []) if str(b).strip()][:5]
            if body:
                bb = sl.shapes.add_textbox(Inches(0.8), Inches(3.3), Inches(11.7), Inches(3.6)); tf = bb.text_frame; tf.word_wrap = True
                for j, b in enumerate(body):
                    para = tf.paragraphs[0] if j == 0 else tf.add_paragraph(); r = para.add_run(); r.text = "•  " + b; r.font.size = Pt(22); r.font.color.rgb = ink
                    para.space_after = Pt(10)
            ft = sl.shapes.add_textbox(Inches(0.8), Inches(6.9), Inches(11.7), Inches(0.4)); r = ft.text_frame.paragraphs[0].add_run()
            r.text = f"{title[:70]}  ·  {i + 1}/{len(slides)}  ·  {footer}"; r.font.size = Pt(10); r.font.color.rgb = RGBColor(0x88, 0x88, 0x88)
            if s.get("notes"): sl.notes_slide.notes_text_frame.text = str(s["notes"])
        p.save(d / "deck.pptx"); out["pptx"] = "deck.pptx"
    except Exception as e:   # deck file is a bonus; the script + slide list still ship
        out["pptx_error"] = f"{type(e).__name__}"
    import html as H
    cards = "".join(
        f"<section class=s{' t' if i == 0 else ''}><p class=b>{H.escape(str(s.get('beat') or ''))}</p><h2>{H.escape(str(s.get('headline') or ''))}</h2>"
        + "<ul>" + "".join(f"<li>{H.escape(str(b))}</li>" for b in (s.get("body") or [])[:5]) + "</ul>"
        + f"<aside><b>Speaker notes</b> {H.escape(str(s.get('notes') or ''))}</aside><p class=n>{i + 1}/{len(slides)}</p></section>" for i, s in enumerate(slides))
    css = ("body{margin:0;background:#e9e6df;font:18px/1.5 -apple-system,Segoe UI,Helvetica,sans-serif;color:#16181d}"
           ".s{position:relative;width:min(1100px,92vw);aspect-ratio:16/9;margin:28px auto;background:#faf8f4;border-radius:14px;box-shadow:0 8px 30px #0002;padding:5% 6%;box-sizing:border-box;overflow:hidden}"
           ".t{background:#121418;color:#faf8f4}.b{font:700 13px sans-serif;letter-spacing:.12em;text-transform:uppercase;color:#c26a1b;margin:0}"
           "h2{font:700 clamp(26px,3.6vw,46px)/1.1 Georgia,serif;margin:.4em 0 .5em}li{margin:.3em 0}aside{position:absolute;left:6%;right:6%;bottom:4%;font-size:13px;color:#888}"
           ".n{position:absolute;right:3%;top:2%;font-size:12px;color:#999}@media print{.s{break-after:page;box-shadow:none}aside{display:none}}")
    from . import cta_dest
    href = cta_dest.html_href()
    cta = (f"<p style='text-align:center'><a href='{H.escape(href)}' style='display:inline-block;padding:10px 16px;background:#16181d;color:#fff;text-decoration:none;border-radius:8px'>Book a call</a></p>"
           if href and href != "#cta-form" else cta_dest.lead_form("Book a call", heading="Next step"))
    from . import member_face
    (d / "deck.html").write_text(member_face.public_html(f"<!doctype html><html lang=en><meta charset=utf-8><title>{H.escape(title)} · slides</title><style>{css}</style>"
                                  f"<body><p style='text-align:center;font-size:13px;color:#666'>{H.escape(title)} · {len(slides)} slides · {H.escape(footer)}, check before you present · Print to save as PDF</p>{cards}{cta}</body></html>"))
    out["html"] = "deck.html"; out["dir"] = d.name
    try:   # the same slides, one page each, as a PDF
        from . import pdfout
        from . import cta_dest
        (d / "deck.pdf").write_bytes(pdfout.slides_pdf(slides, title, footer or "", cta_url=cta_dest.pdf_uri())); out["pdf"] = "deck.pdf"
    except Exception as e:
        out["pdf_error"] = f"{type(e).__name__}"
    return out

DECK_MIN, DECK_MAX = 20, 26
_DECK_FOOTER = contextvars.ContextVar("deck_footer", default="AI-drafted")

def _one_line(text, n=90):
    t = re.sub(r"\s+", " ", str(text or "")).strip()
    return t if len(t) <= n else (t[:n].rsplit(" ", 1)[0] or t[:n]).rstrip(" ,;:-")

def _result_phrase(r):
    """'They get 10 new buyers a month' -> '10 new buyers a month' (reads after "get")."""
    return re.sub(r"^(?:they|clients|members|customers|people|you)?\s*(?:will\s+|can\s+|to\s+)?(?:get(?:ting)?|have|achieve|reach)\s+", "", _one_line(r or "", 90), flags=re.I).strip(" .")

def rules_webinar_slides(request="", ctx="", title="", who="", offer="", topic="", result="", pain=""):
    """A full webinar deck with no model call: the standard run of show, in the member's own words.
    No citations, lesson names, module names, or vendor names."""
    from . import deck_design, workshop_slides
    brief = workshop_slides.confirmed(deck_design.MEMBER.get())
    if brief:
        tailored = workshop_slides.workshop(brief, title)
        if tailored:
            return tailored
    blob = f"{request or ''} {ctx or ''}"
    topic = _one_line(topic or _pick(blob, r"\b(?:on|about|teaching|showing)\s+([^.!\n]{8,90})") or "the result they want")
    who = _one_line(who or _pick(blob, r"\b(?:for|audience|who it's for)[:\s]+([^.!\n]{4,80})") or "the people you serve")
    offer = _one_line(offer or _pick(blob, r"\b(?:offer|selling|I sell|we sell)[:\s]+([^.!\n]{4,80})") or "how you help them")
    # 14 Dec: the member's own audience, result and problem (their answers) are on the slides. Nothing is added that they did not say.
    res = _result_phrase(result); pain = _one_line(pain or "", 110).strip(" .")
    named = who != "the people you serve"
    if named and who[:1].isupper() and not who[1:2].isupper(): who = who[:1].lower() + who[1:]   # reads mid-sentence: "How fictional breeders get ..."
    if not title and res: title = f"How {who} get {res}" if named else f"How to get {res}"
    title = _one_line(title or f"Free session: {topic[:1].upper() + topic[1:]}", 90)
    title = title[:1].upper() + title[1:]
    rows = [
        ("Title", title, [f"For {who}", "Stay to the end for the plan"], "Welcome people by name. Say who this is for and what they leave with."),
        ("Who it's for", f"This is for {who}", ["You want a clear next step", "You are ready to do the work"], "Qualify the room in one minute. The right people lean in."),
        ("Not for", "This is not for everyone", ["Not for anyone after a shortcut", "Not for anyone who will not do the work"], "Say who should leave. It builds trust with the people who stay."),
        ("Promise", "What you will leave with", ["A clear plan you can start this week", "The one decision that matters first"], "State the promise in their words. No income figures."),
        ("Why now", "Why this matters now", [f"Most {who} have tried before", "The usual fix treats the symptom"], "Name the stuck point without inventing a story."),
        ("Old way", "The way that stalls", ["More effort, same result", "No order to the work"], "Describe the old approach. Do not mock the people in the room."),
        ("Where it breaks", "Where that approach breaks", ["It depends on willpower", "It has no first step"], "One concrete example from your own work, or skip it."),
        ("The shift", "The simpler way", ["One sequence, in order", "What to ignore on purpose"], "Install the new belief. Teach the what, not every how."),
        ("Point 1", "First: get the foundation right", ["What it is", "Why it comes first", "What good looks like"], "Teach one idea. Check they are with you."),
        ("Point 1 example", "What that looks like", ["A plain example", "The mistake to avoid", "The move this week"], "Use a real example you can stand behind, or mark it as a placeholder."),
        ("Point 2", "Second: do it in the right order", ["The sequence", "What happens if you skip a step", "How long a normal week takes"], "Keep this practical. No invented results."),
        ("Point 2 example", "A week of this, in practice", ["Day to day", "What to measure", "When to adjust"], "Show the rhythm, not a guarantee."),
        ("Point 3", "Third: make it repeatable", ["The habit", "The check-in", "What you stop doing"], "This is the last teaching point before the offer."),
        ("Point 3 example", "How you know it is working", ["The sign to look for", "What is not a sign", "What to do if it stalls"], "Honest signs only. No percentages you have not measured."),
        ("Recap", "The three points, once more", ["Foundation", "Order", "Repeatable"], "Recap in under a minute, then move to how you can help."),
        ("Transition", "If you want help doing this", [f"Here is {offer}", "Only if you want it done with you"], "One sentence of transition. Do not stack fake value."),
        ("Offer", _one_line(offer, 70), ["What it is", "Who it is for", "How it works, in three steps"], "Say the offer plainly."),
        ("What you get", "What is included", ["The main piece of work", "The support around it", "What is not included"], "Only list what you actually deliver."),
        ("How it runs", "How we work together", ["The first step", "The rhythm after that", "How you get hold of me"], "Concrete. No 'limited spots'."),
        ("Investment", "The investment", ["The price, stated plainly", "How payment works, if you offer it", "What happens after they say yes"], "Use your real price. If you have not set it, say so."),
        ("Questions", "Questions people ask", ["Will this work for me?", "Do I have the time?", "What if I have tried before?"], "Answer each in one honest line. Do not invent objections you have not heard."),
        ("Close", "Your next step", ["One action", "Where to do it", "What happens after"], "One call to action. Repeat it. Stop."),
    ]
    def put(beat, headline=None, first=None):
        for i, r in enumerate(rows):
            if r[0] == beat: rows[i] = (beat, headline or r[1], ([first] + list(r[2]))[:4] if first else r[2], r[3]); return
    if res:
        put("Promise", None, f"The plan to get {res}")
        put("Recap", None, f"The goal: {res}")
        put("Close", None, f"If you want {res}, this is the step")
    if pain:
        put("Why now", None, f"Right now: {pain[:1].lower() + pain[1:]}")
        put("Old way", None, f"What it looks like: {pain[:1].lower() + pain[1:]}")
    if named:
        put("Questions", f"Questions {who} ask")
    return title, [{"beat": b, "headline": h, "body": body, "notes": n} for b, h, body, n in rows]

def _pick(text, rx):
    m = re.search(rx, text or "", re.I)
    return m.group(1).strip(" .") if m else ""

def fit_webinar_slides(slides, **kw):
    """An AI deck is kept when it is already 20-26 slides. Fewer slides are filled out to a full rules deck.
    Returns (slides, from_model) where from_model is True only when the model's own slides were already in range."""
    good = [s for s in (slides or []) if isinstance(s, dict) and str(s.get("headline") or "").strip()]
    if len(good) > DECK_MAX:
        return good[:DECK_MAX - 1] + good[-1:], True
    if DECK_MIN <= len(good) <= DECK_MAX:
        return good, True
    _title, rules = rules_webinar_slides(**kw)
    if not good:
        return rules, False
    # A short model draft may already contain a close. Never append another
    # introduction after the offer or truncate the one next step.
    closing = re.compile(r"^(?:cta|close|closing|next step|call to action)\b", re.I)
    end = good.pop() if closing.match(str(good[-1].get("beat") or "")) else rules[-1]
    seen = {str(s.get("headline") or "").strip().lower() for s in [*good, end]}
    for slide in rules[1:-1]:
        if len(good) >= DECK_MIN - 1:
            break
        h = slide["headline"].strip().lower()
        if h not in seen:
            good.append(slide)
            seen.add(h)
    if len(good) < DECK_MIN - 1:
        return rules, False
    return good + [end], False

def ad_package(key):
    try: return json.loads(file_path(key, "ads.json").read_text())
    except (KeyError, OSError, ValueError): return []

def file_path(key, name):
    if name not in ("deck.pptx", "deck.html", "deck.pdf", "ads.json", "design.json"): raise KeyError(name)
    p = FILES / re.sub(r"[^A-Za-z0-9_-]", "", str(key)) / name
    if not p.is_file(): raise KeyError(name)
    return p

# ---------------- orchestrator ----------------
def _key(r, t0):
    """Files dir per tenant + run (run ids repeat across tenant DBs). The serving route checks the deliverable owner first."""
    t = tenancy.current() or {}
    return re.sub(r"[^A-Za-z0-9_-]", "", f"{t.get('id') or 'main'}_run{r.id if r is not None else int(t0 * 1000)}")

@_mm.applies(kind='funnel', text='request', kind_arg='skill')
def build(skill, request, ev, ctx_line, r=None):
    """(d, ai, extra_meta). d has the same shape as mbang.write() output, so render/guardrails/save all apply unchanged."""
    from . import member_method
    t0 = time.time()
    guidance = member_method.writer_notes(skill["key"], request)
    runner = _ctx_runner(guidance)
    note = (lambda m: r.note(m)) if r is not None else (lambda m: None)
    k = skill["key"]
    spine = runner(_w_spine if k == "webinar" else _a_spine, request, ctx_line, ev)
    from . import offer_scope
    scope = offer_scope.CURRENT.get()
    if offer_scope.conflicts(str(spine), scope):
        raise llm.LLMError("offer mismatch")
    if k == "webinar":
        spine = pin_webinar_offer(spine, ctx_line, request)
        if spine.get("offer_name") == "[your offer]":
            spine["offer_name"] = "your offer"
    note(f"Spine set in {time.time() - t0:.0f}s: " + (f"“{spine.get('title', '')}”, secrets: {', '.join(map(str, spine.get('secrets') or []))[:160]}" if k == "webinar"
         else "angles: " + ", ".join(str(a.get('name')) for a in (spine.get('angles') or []) if isinstance(a, dict))[:200]))
    results, failed = {}, []
    with ThreadPoolExecutor(6) as ex:
        if k == "webinar":
            futs = {ex.submit(runner, _w_part, spec, spine, request, ctx_line, ev): (spec[0], spec[1]) for spec in W_PARTS}
        else:
            angles = [a for a in (spine.get("angles") or []) if isinstance(a, dict)][:3] or [{"name": "Main angle"}]
            futs = {ex.submit(runner, _a_angle_checked, i + 1, a, spine, request, ctx_line, ev): (f"angle{i}", f"Angle {i + 1}: {a.get('name')}") for i, a in enumerate(angles)}
            futs[ex.submit(runner, _a_extras, spine, request, ctx_line, ev)] = ("extras", "Hooks bank and test plan")
        for f in as_completed(futs):
            key, label = futs[f]
            try:
                part = f.result()
                if offer_scope.conflicts(str(part), scope):
                    raise llm.LLMError("product copy mismatch")
                results[key] = part
                note(f"Written: {label} ({time.time() - t0:.0f}s).")
            except Exception as e:
                failed.append(label)
                why = llm.member_visible_fallback(e) if isinstance(e, llm.LLMError) and tenancy.is_client() else (llm.friendly(e) if isinstance(e, llm.LLMError) else type(e).__name__)
                note(f"{label} didn't come back ({why}); the rest still ships.")
    if r is not None: r.llm_used += [f"full_build:{k}"] * (1 + len(results))
    meta = {"full_build": True, "method_passages": len(guidance), "seconds": round(time.time() - t0, 1), "failed_parts": failed, "key": _key(r, t0)}
    try:   # P1-3: the offer currency named in the context line (mbang._context: this message's symbol, else the profile's)
        from . import member_context as _mc
        _cm = re.search(r"money amount in \S+ \(([A-Z]{3})\)", ctx_line or "")
        meta["currency"] = _mc.offer_currency({"currency": _cm.group(1) if _cm else ""}, request)
    except Exception: pass
    if k == "webinar":
        try:   # A4: a member's deck and script describe the offer only with what they supplied (the files are written from these parts)
            from . import grounding as _gr
            if _gr.MEMBER_BUILD.get():
                _sup = f"{request} {ctx_line}"; _req = _gr.own_words(request)
                _g = lambda v: (_gr.ground(v, _sup, _req)[0] if isinstance(v, str) and v else [_g(x) for x in v] if isinstance(v, list)
                                else {kk: _g(x) for kk, x in v.items()} if isinstance(v, dict) else v)
                spine = _g(spine); results = {kk: _g(v) for kk, v in results.items()}
        except Exception: pass
        from . import webinar_copy
        price, evidence = webinar_copy.supplied(request, {"brief": ctx_line})
        mode = webinar_copy.variant(request)
        d = _w_assemble(webinar_copy.clean(spine, evidence, price, mode),
                        webinar_copy.clean(results, evidence, price, mode), skill, meta)
    else:
        d = _a_assemble(spine, results, meta)
        qa = [p for k2 in sorted(results) if k2.startswith("angle") for p in ((results[k2] or {}).get("_qa") or [])]
        if qa:   # F-155: shown, not hidden: the member sees what to tighten before these go live
            meta["ad_qa"] = qa[:12]
            d.setdefault("sections", []).append({"heading": "Copy check: tighten before you run these",
                                                 "body": "\n".join(f"- {p}" for p in qa[:12])})
    if meta.get("currency"):   # P1-3: one currency per offer in every section too (a relabel, never a conversion)
        from . import member_context as _mc
        d["sections"] = [{**s, "body": _mc.one_offer_currency(s["body"], meta["currency"])} if isinstance(s, dict) and isinstance(s.get("body"), str) else s
                         for s in (d.get("sections") or [])]
    return d, meta

def _w_assemble(spine, res, skill, meta):
    secs = [{"heading": "Title, promise and run of show", "body": "\n".join([
        f"**Title:** {spine.get('title') or '[title]'}", f"**Promise:** {spine.get('promise') or ''}", f"**Who it's for:** {spine.get('audience') or ''}",
        f"**The big belief:** {spine.get('big_belief') or ''}", f"**Offer:** {spine.get('offer_name') or ''} - {spine.get('offer_core') or ''}", "",
        "| Time | Beat |", "|---|---|", "| 0:00 | Hook and promise |", "| 0:05 | Origin story and the big belief |",
        *[f"| {t} | Secret {i + 1}: {n} |" for i, (t, n) in enumerate(zip(("0:15", "0:27", "0:39"), (spine.get("secrets") or ["", "", ""])))],
        "| 0:50 | Transition to the offer |", "| 0:53 | Offer stack |", "| 1:03 | Close |", "| 1:08 | Q&A |"])}]
    for key in ("script_open", "script_teach", "script_close"):
        for s in _secs(res.get(key) or {}): secs.append({"heading": "Script · " + str(s.get("heading")), "body": s["body"]})
    slides = [s for s in ((res.get("deck") or {}).get("slides") or []) if isinstance(s, dict) and s.get("headline")]
    if slides and meta.get("currency"):   # P1-3: one currency per offer on every slide (symbol relabel only, amounts never converted)
        from . import member_context as _mc
        cv = lambda v: _mc.one_offer_currency(v, meta["currency"]) if isinstance(v, str) else [cv(x) for x in v] if isinstance(v, list) else v
        slides = [{k: cv(v) for k, v in s.items()} for s in slides]
    _title = str(spine.get("title") or skill["title"] or "Webinar")
    slides, from_model = fit_webinar_slides(slides, title=_title, who=str(spine.get("audience") or ""), offer=str(spine.get("offer_name") or ""), topic=str(spine.get("promise") or _title))
    if slides:
        secs.append({"heading": f"Slide deck ({len(slides)} slides)", "body": "\n".join(
            f"{i}. **{s.get('headline')}** ({s.get('beat') or ''}): " + "; ".join(map(str, s.get("body") or [])) + (f"  \n   _Notes: {s.get('notes')}_" if s.get("notes") else "")
            for i, s in enumerate(slides, 1))})
        _foot = _DECK_FOOTER.set("AI-drafted" if from_model else "Edit in your own words")
        try:
            meta["deck"] = deck_files(slides, _title, meta["key"])
            if isinstance(meta.get("deck"), dict):
                meta["deck"]["slides"] = len(slides)
                meta["deck"]["rules_only"] = not from_model
        except Exception as e: meta["deck"] = {"error": type(e).__name__}
        finally: _DECK_FOOTER.reset(_foot)
    for s in _secs(res.get("promo") or {}): secs.append({"heading": str(s.get("heading")), "body": s["body"]})
    if meta["failed_parts"]: secs.append({"heading": "Still to write", "body": "\n".join(f"- {x}: press Build again to fill this part." for x in meta["failed_parts"])})
    return {"title": str(spine.get("title") or skill["title"]),
            "summary": f"Your full webinar, built out: word-for-word script, a {len(slides) or 'full'}-slide deck you can download, the registration page, the reminder sequence and the replay follow-up. Replace the placeholder text with your real story and proof, rehearse the pitch out loud twice, then go.",
            "sections": secs, "best_practice": "- Rehearse the transition and the stack out loud twice; that's where most webinars leak.\n- Send reminders the day before, the hour before and at start.\n- Pin the single call to action in the chat when you open the offer.",
            "next_steps": ["Replace each marked gap with your real story, proof and dates", "Download the deck and drop in your brand", "Load the reminder sequence into your email/SMS tool as drafts"]}

def _a_assemble(spine, res, meta):
    from . import creative_requests as _crq
    _still = _crq.STILLS.get()   # v5 P0-9: a still-image request has no video script and no video cards
    if _still: meta["static_only"] = _still["count"]
    from . import gen_guard as _gg   # addendum 1 item 5: nothing internal, garbled or about spend that never happened reaches the member
    angles = [_gg.clean_notes(a) for a in (spine.get("angles") or []) if isinstance(a, dict)][:3]
    secs = [{"heading": "Angles to test", "body": "\n".join(f"{i}. **{a.get('name')}** ({a.get('format') or 'static'}): {a.get('core_idea') or ''} _{a.get('why') or ''}_" for i, a in enumerate(angles, 1))}]
    pkg = []
    for i, a in enumerate(angles):
        o = res.get(f"angle{i}") or {}
        ads = [_gg.clean_ad(x) for x in (o.get("ads") or []) if isinstance(x, dict)][:4]
        if isinstance(o.get("video"), dict):
            o = {**o, "video": {**o["video"], "caption": _gg.clean_notes(o["video"].get("caption")),
                                "shots": [_gg.clean_ad(s) if isinstance(s, dict) else s for s in (o["video"].get("shots") or [])]}}
        if _still: o = {**o, "video": None}
        if not ads and not o.get("video"): continue
        body = "\n".join(_ad_md(x) for x in ads) + "\n" + _video_md(o.get("video"))
        secs.append({"heading": f"Angle {i + 1}: {a.get('name')} · {len(ads)} ads" + ("" if _still else " + video script"), "body": body})
        for x in ads:
            cb = x.get("creative_brief") if isinstance(x.get("creative_brief"), dict) else {}
            pkg.append({"angle": str(a.get("name") or ""), "name": str(x.get("name") or ""), "placement": str(x.get("placement") or ""), "aspect": str(x.get("aspect") or "1:1"),
                        "hook": scrub(str(x.get("hook") or "")), "headline": scrub(str(x.get("headline") or "")), "cta": __import__("operator_ai.mbang", fromlist=["meta_cta"]).meta_cta(str(x.get("primary_text") or ""), str(x.get("cta") or "")),
                        "primary_text": scrub(str(x.get("primary_text") or ""))[:1500],
                        "image_prompt": scrub(str(cb.get("image_prompt") or cb.get("visual") or ""))[:900]})
        v = o.get("video")
        if isinstance(v, dict):
            shots = [x for x in v.get("shots") or [] if isinstance(x, dict)]
            first = shots[0] if shots else {}
            cta = next((x["cta"] for x in reversed(pkg) if x.get("angle") == str(a.get("name") or "") and x.get("cta")), "")
            pkg.append({"angle": str(a.get("name") or ""), "name": str(v.get("title") or "Video ad"), "placement": "Reels/Stories", "aspect": "9:16", "kind": "video",
                        "hook": scrub(str(first.get("on_screen") or first.get("vo") or "")), "cta": cta,
                        "primary_text": scrub(str(v.get("caption") or ""))[:1500],
                        "opening_shot": scrub(str(first.get("shot") or ""))[:400],
                        "image_prompt": scrub("; ".join(str(s["shot"]) for s in shots[:3] if s.get("shot")))[:900]})
    ex = res.get("extras") or {}
    ex = {**ex, **{k: _gg.clean_notes(ex[k]) for k in ("summary", "best_practice", "next_steps") if ex.get(k)}} if isinstance(ex, dict) else {}
    secs += [{"heading": str(s.get("heading")), "body": _gg.clean_notes(s["body"])} for s in _secs(ex)]
    if meta["failed_parts"]: secs.append({"heading": "Still to write", "body": "\n".join(f"- {x}: press Make ads again to fill this part." for x in meta["failed_parts"])})
    try:
        d = FILES / re.sub(r"[^A-Za-z0-9_-]", "", meta["key"]); d.mkdir(parents=True, exist_ok=True)
        from .mbang import _deurge, _deproof, _deoutcome, _de_before_after, _ad_safe, ad_guard
        # Package 03: ads.json is published to the creative generator; its scrubbed fields keep their safety restrictions and the member's rules
        pkg = [{k: (ad_guard(v, _ad_safe(_de_before_after(_deoutcome(_deproof(_deurge(v))))).strip()).strip() if isinstance(v, str) else v) for k, v in x.items()} for x in pkg]
        if _still:   # one card per still asked for, from different angles first
            _first = {}; [_first.setdefault(x.get("angle"), x) for x in pkg]
            pkg = _crq.stills_only(list(_first.values()) + [x for x in pkg if x is not _first[x.get("angle")]], _still["count"])
        (d / "ads.json").write_text(json.dumps(pkg[:24])); meta["ad_package"] = {"dir": d.name, "items": len(pkg[:24])}
    except Exception as e: meta["ad_package"] = {"error": type(e).__name__}
    n_ads = sum(1 for p in pkg if p.get("kind") != "video")
    _sm = str(ex.get("summary") or "")
    try:   # fix5n: the summary never claims a hook count the bank doesn't have ('12 scroll-stoppers' over a 4-line bank)
        _bk = next((x["body"] for x in secs if re.search(r"hooks?\s*bank", str(x.get("heading")), re.I)), "")
        _nb = len(re.findall(r"(?m)^\s*(?:\d+[.)]|[-*])\s+\S", _bk))
        if _nb: _sm = re.sub(r"\b(\d{1,3}|twelve|ten)\s+(scroll[- ]stoppers|scroll[- ]stopping\s+\w+|hooks|first lines|openers)\b", lambda m: f"{_nb} {m.group(2)}", _sm, flags=re.I)
    except Exception: pass
    return {"title": str(spine.get("title") or "Ad package"),
            "summary": str(_sm or f"{len(angles)} angles, {n_ads} finished ad{'' if n_ads == 1 else 's'}" + ("" if _still else " across feed, stories and desktop, a video script per angle") + f" and a creative brief for every ad. Test angles, not tiny wording changes."),
            "sections": secs, "best_practice": ex.get("best_practice") or "- One idea per ad; make the first line stop the scroll.",   # fix5m: a list renders as bullets (str() gave "['…', '…']")
            "next_steps": [str(x) for x in (ex.get("next_steps") or [])][:3] or ["Generate the image for each ad", "Load the ads as drafts, paused", "Judge after 3 days on cost per lead"]}
