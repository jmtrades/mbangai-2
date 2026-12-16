"""In-house ad studio: when Higgsfield can't render (no credits, daily cap, no key, failed), MBang AI still hands back a finished ad.

No AI image/video model is involved: the ad is laid out from the written copy (hook, headline, offer, proof-free bullets, CTA) in
designed HTML/CSS templates with real typefaces, rendered by headless Chrome to PNG, and for video frame-by-frame into a 9:16
kinetic-type MP4 with burned-in captions (ffmpeg). Every output is labelled "made in-house" in the chat, never passed off as Higgsfield.
Copy rules: no income figures, results, testimonials, guarantees or scarcity; no real person's name."""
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
LAYOUT_NAMES = {"editorial": "Editorial", "bold": "Bold dark", "checklist": "Checklist", "hook": "Hook card", **D.LAYOUT_NAMES}
_CLAIMS = re.compile(r"(\$|£|€)\s?\d[\d,.]*\s*[kKmM]?(\s*(-|–|to)\s*(\$|£|€)?\s?\d[\d,.]*\s*[kKmM]?)?(\s*(/|a|per)\s*(months?|mo|years?|yr|weeks?)\b)?|"
                     r"\bguarantee[ds]?\b|\btestimonial|\bonly \d+ (spots|places|seats)\b|\blimited (spots|places|seats)\b|\bresults? in \d+", re.I)
_NAMES = re.compile(r"\b(m-?bang|haynes|fladlien|devin)\b", re.I)
_SWEAR = re.compile(r"\b(bull)?sh[i1]t\w*|\bf[u*]ck\w*|\bcrap\b|\bdamn\b|\bbollocks\b|\b(half-)?arse[ds]?\b", re.I)

def clean(s, n=200):
    s = _SWEAR.sub("", _NAMES.sub("", _CLAIMS.sub("", str(s or ""))))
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

def default_copy(offer="the programme", niche="business owners", req=""):
    """Neutral fallback copy: works for any coaching offer (fitness, business, life) without promising an outcome."""
    offer = clean(offer, 60) or "The Programme"
    niche = clean(niche, 60) or "business owners"
    return {"eyebrow": f"For {niche}"[:48], "headline": "One clear plan, built around your week.",
            "highlight": "plan", "sub": f"{offer}: one clear plan, step by step, built around your week.",
            "bullets": ["One clear plan, step by step", "Built around your real week", "Support when you get stuck"],
            "cta": "Watch the free training", "offer": offer,
            "hook_lines": ["Working hard but stuck?", "There's a simpler way.", "Follow one clear plan.", "Step by step, built for your week.", offer, "Watch the free training"],
            "vo": f"Working hard but still stuck? {offer} gives you one clear plan, step by step, built around your week. Watch the free training.",
            "pain": "Working hard but still stuck?", "old_way": ["Guessing what to do next", "Starting over every Monday", "Doing it all alone"],
            "steps": [{"t": "Start with the basics", "d": "One clear first step for your week"}, {"t": "Follow the plan", "d": "Simple steps in the right order"},
                      {"t": "Check in and adjust", "d": "Keep what works, fix what doesn't"}]}

# Copy gate (fix 13 Nov, P2): stock ad phrases a member's ad must not lead with. A line containing one falls back to the base copy;
# in the voice-over only the offending sentence is dropped.
SLOP = re.compile(r"\bstop guessing\b|\bgame[- ]?changer\b|\bunlock (?:your|the)\b|\bnext level\b|\bsecret sauce\b|\bskyrocket\w*|"
                  r"\bin today'?s fast-paced\b|\btake (?:it|your \w+) to the next\b", re.I)

def _deslop_vo(v):
    return " ".join(s for s in re.split(r"(?<=[.!?])\s+", v or "") if s and not SLOP.search(s)).strip()

def norm_copy(c, base=None):
    """Clamp LLM copy to safe, layout-sized pieces; anything missing falls back to the base copy."""
    b = base or default_copy()
    c = c if isinstance(c, dict) else {}
    out = {}
    for k, n in (("eyebrow", 48), ("headline", 90), ("highlight", 24), ("sub", 150), ("cta", 34), ("offer", 60), ("vo", 420)):
        v = clean(c.get(k), n)
        if k == "vo": v = _deslop_vo(v)
        out[k] = v if v and (k in ("offer", "highlight") or not _health_flag(v)) and not SLOP.search(v) else b[k]
    bl = [clean(x, 52) for x in (c.get("bullets") or []) if clean(x, 52) and not _health_flag(x) and not SLOP.search(x)]
    out["bullets"] = (bl + b["bullets"])[:3]
    hl = [clean(x, 46) for x in (c.get("hook_lines") or []) if clean(x, 46) and not SLOP.search(x) and (not _health_flag(x) or clean(x, 60) == clean(c.get("offer"), 60))]
    if len(hl) >= 4:
        out["hook_lines"] = hl[:7]
    else:
        # A partial brief can still tell a coherent story. Use its approved lines before any stock copy.
        parts = [*hl]
        for key in ("headline", "sub", "eyebrow", "offer"):
            if c.get(key) and out[key] == clean(c[key], len(out[key])) and not _health_flag(out[key]):
                parts.append(clean(out[key], 46))
        parts.extend(clean(x, 46) for x in bl)
        beats = list(dict.fromkeys(x for x in parts if x and x != out["cta"]))
        out["hook_lines"] = [*beats[:5], out["cta"]] if len(beats) >= 2 else b["hook_lines"]
        if len(beats) >= 2 and not c.get("vo"):
            out["vo"] = ". ".join(out["hook_lines"])
    bb = default_copy() if "pain" not in b else b
    out["pain"] = clean(c.get("pain"), 60) or bb["pain"]
    ow = [clean(x, 40) for x in (c.get("old_way") or []) if clean(x, 40)]
    out["old_way"] = (ow + bb["old_way"])[:3]
    st = []
    for x in (c.get("steps") or []):
        if isinstance(x, dict) and clean(x.get("t"), 34): st.append({"t": clean(x.get("t"), 34), "d": clean(x.get("d"), 60)})
        elif isinstance(x, str) and clean(x, 34): st.append({"t": clean(x, 34), "d": ""})
    out["steps"] = (st + bb["steps"])[:3] if len(st) >= 2 else [{"t": t, "d": d["d"]} for t, d in zip(out["bullets"], bb["steps"])] if bl else bb["steps"]
    if out["highlight"].lower() not in out["headline"].lower():
        words = [w for w in re.findall(r"[A-Za-z']{4,}", out["headline"])]
        out["highlight"] = max(words, key=len) if words else ""
    return out

def write_copy(kind, req, context, offer, niche):
    """LLM writes the ad copy; deterministic copy if the LLM is off. Returns (copy, used_ai)."""
    base = default_copy(offer, niche, req)
    from . import llm
    if not (llm.available() or llm._proxied()): return base, False
    sysm = ("You write the copy for ONE paid-social ad for a coaching/consulting offer, in a direct, plain-spoken, no-fluff style: short punchy lines, "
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
        out, _ = llm.chat(sysm, f"OFFER: {offer}\nAUDIENCE: {niche}\nBUSINESS PROFILE: {str(context or '')[:1500]}\nUSER ASKED: {str(req)[:600]}",
                          json_mode=True, max_tokens=800, temperature=0.7)
        return norm_copy(out, base), True
    except Exception:
        return base, False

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
<div class='foot'><span class='cta'>{E(c['cta'])}<b>&rarr;</b></span><span class='offer'>Free training<br>no card needed</span></div></div>"""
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
    if (!ok(lo)) { continue; }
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
    k = kit or dict(D.DEFAULT, images={}, name="")
    from playwright.sync_api import sync_playwright
    out_dir = Path(out_dir or C.FILES); out_dir.mkdir(parents=True, exist_ok=True)
    paths = []
    with sync_playwright() as pw:
        b = _browser(pw)
        try:
            for layout, aspect, name in jobs:
                w, h = SIZES[aspect]
                pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
                pg.set_content(D.tpl(layout, copy, k, w, h) if layout in D.LAYOUTS else _tpl(layout, copy, w, h), wait_until="load")
                pg.evaluate(FIT_JS)
                p = out_dir / name
                pg.screenshot(path=str(p), type="png", clip={"x": 0, "y": 0, "width": w, "height": h})
                pg.close(); paths.append(p)
        finally:
            b.close()
    return paths

# ---------------- motion ad ----------------
def _motion_figure(copy, tint, end):
    """Optional visual demonstrations for vertical cuts, drawn as vectors. Text never enters markup."""
    brief = " ".join(str(copy.get(k) or "") for k in ("offer", "eyebrow", "headline")).lower()
    if re.search(r"\b(piano|pianists?)\b", brief):
        # Three octaves. In each, black keys are grouped in twos and threes.
        parts = []
        for k in range(21):
            fill = tint if k == 7 else "#f7f3eb"
            parts.append(f'<rect x="{k*45}" y="0" width="42" height="258" rx="5" fill="{fill}"/>')
        for k in range(21):
            if k % 7 in (0, 1, 3, 4, 5):
                parts.append(f'<rect x="{k*45+30}" y="0" width="27" height="155" rx="4" fill="#121017"/>')
        parts.append('<circle cx="336" cy="217" r="8" fill="#211936"/>')
        motion = "keys"
    elif re.search(r"\b(retention|churn|onboarding|activation|customer journey)\b", brief):
        # Missing step in a process. Avoid charts implying any measured result.
        motion = "journey"
        parts = ['<path d="M72 137H873" stroke="white" stroke-opacity=".6" stroke-dasharray="6 12" stroke-width="4"/>']
        for i in range(5):
            x = 22 + 198*i
            if i == 2:
                parts.append(f'<rect x="{x}" y="62" width="108" height="150" rx="16" fill="none" stroke="{tint}" stroke-width="2" stroke-dasharray="6 5"/>')
            extra = ' class="insert"' if i == 2 else ''
            parts.append(f'<g{extra}><rect x="{x}" y="62" width="108" height="150" rx="16" fill="{tint if i == 2 else "#eee9dd"}"/>'
                         f'<circle cx="{x+26}" cy="94" r="11" fill="#171719"/><path d="M{x+16} 145h76m-76 16h52m-52 16h64" stroke="#171719" stroke-width="6"/></g>')
    elif re.search(r"\b(photograph(y|ers?)|key light|lighting|portrait(s|ure)?)\b", brief):
        motion = "light"
        parts = ['<path d="M220 10V230H730" stroke="white" fill="none" stroke-width="3"/>',
                 f'<path d="M75 25L517 65V184L75 74Z" fill="{tint}" opacity=".22"/>',
                 '<ellipse class="shadow" cx="629" cy="210" rx="136" ry="18" fill="#050506" opacity=".66"/>',
                 f'<defs><radialGradient id="orb" cx=".18" cy=".2" r=".82"><stop stop-color="white"/><stop offset=".54" stop-color="{tint}"/><stop offset="1" stop-color="#211c26"/></radialGradient></defs>',
                 '<circle cx="510" cy="124" r="104" fill="url(#orb)"/>']
    elif re.search(r"\b(filmmakers?|videographers?|video editing|edit room|film editing)\b", brief):
        motion = "timeline"
        parts = [f'<path d="M{k*15} 0v{20 if k%5==0 else 9}" stroke="#ffffff80" stroke-width="2"/>' for k in range(63)]
        for x, y, width in [(0,42,270),(276,42,426),(708,42,233),(0,130,458),(464,130,477)]:
            parts.append(f'<rect x="{x}" y="{y}" width="{width}" height="80" rx="9" fill="{tint}" fill-opacity="{0.6 if y==42 else 0.21}"/>')
        for k in range(149):
            h = (k*37 % 20 + 4) * (1 if k%12 < 9 else 0.4)
            parts.append(f'<path d="M{6*k+24} {170-h}v{2*h}" stroke="{tint}" stroke-width="3"/>')
        parts.append('<path class="head" d="M0 0h32l-16 24z M16 17v214" fill="white" stroke="white" stroke-width="4"/>')
    else:
        return "", ""
    art = f'<svg class="figure {motion}" viewBox="0 0 945 260">{"".join(parts)}</svg>'
    style = f"""
.figure{{position:absolute;left:8%;width:84%;bottom:24%;animation:art {end}s ease both}}
.keys{{transform-origin:35% 50%}}
.head{{animation:scan {end}s linear both}}
.insert{{animation:insert-card {end}s ease-in-out both}}
.shadow{{animation:cast {end}s ease-in-out both}}
@keyframes insert-card{{0%,22%{{opacity:0;transform:translateY(-60px)}}48%,100%{{opacity:1;transform:translateY(0)}}}}
@keyframes cast{{0%,100%{{transform:translateX(-60px)}}60%{{transform:translateX(48px)}}}}
.sc{{padding-bottom:365px}}
@keyframes scan{{from{{transform:translateX(10px)}}to{{transform:translateX(900px)}}}}
@keyframes art{{0%{{opacity:0;transform:scale(.9)}}8%{{opacity:1}}92%{{opacity:1}}100%{{opacity:0;transform:scale(1.08)}}}}
"""
    return art, style


def _video_html(c, w=1080, h=1920, dur=12.0):
    beats = list(dict.fromkeys(x for x in c.get("hook_lines", []) if x and x != c["cta"]))
    lines = beats[:5] + [c["cta"]]
    palette = c.get("_palette") or {}
    accent = palette.get("accent", "")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", accent): accent = "#ff6a2b"
    bg = palette.get("ink", "")
    if not re.fullmatch(r"#[0-9a-fA-F]{6}", bg) or D.contrast(bg, "#ffffff") < 7: bg = "#101218"
    light = accent if D.contrast(accent, bg) >= 4.5 else D.shade(accent, l=.78)
    if D.contrast(light, bg) < 4.5: light = "#ffffff"
    # Compose at 1080 wide for each aspect. The output scales as a unit, including type.
    ratio = h / w
    short = ratio < 1.4
    centre = palette.get("style") in ("soft-round", "minimal-frame", "sticker")
    font = D._font_uri(palette["head_font"]) if palette.get("head_font") else ""
    n = len(lines)
    seg = (dur - 3.4) / max(1, n - 1)          # last ~3.4 s is the end card
    scenes, caps = [], []
    for i, ln in enumerate(lines[:-1]):
        t0 = i * seg
        words = "".join(f"<span class='w' style='animation-delay:{t0 + 0.12 + k*0.11:.2f}s'>{E(wd)}</span> " for k, wd in enumerate(ln.split()))
        emphasis = " acc" if i % 2 else ""
        scenes.append(f"<div class='sc{emphasis}' style='animation:scene {seg:.2f}s linear {t0:.2f}s both'><div class='ln'>{words}</div></div>")
        caps.append((t0, t0 + seg, ln))
    t_end = dur - 3.4
    bl = "".join(f"<li style='animation-delay:{t_end + 0.7 + k*0.25:.2f}s'><b>&#10003;</b>{E(x)}</li>" for k, x in enumerate(c["bullets"]))
    caps.append((t_end, dur, lines[-1] if lines else c["cta"]))
    cap_html = "".join(f"<div class='cap' style='animation:cap {b-a:.2f}s linear {a:.2f}s both'>{E(t)}</div>" for a, b, t in caps[:-1])
    css = f"""
*{{margin:0;padding:0;box-sizing:border-box}} html,body{{width:{w}px;height:{h}px;overflow:hidden;background:#0e0d0a}}
body{{font-family:'Inter',sans-serif;color:#f6f3ea;-webkit-font-smoothing:antialiased}}
.bg{{position:absolute;inset:-10%;background:radial-gradient(60% 40% at 80% 20%,rgba(228,82,27,.55),rgba(228,82,27,0) 70%),radial-gradient(60% 40% at 10% 90%,rgba(255,190,120,.18),rgba(0,0,0,0) 70%),#0e0d0a;animation:drift {dur}s linear 0s both}}
.grain{{position:absolute;inset:0;background-image:radial-gradient(rgba(255,255,255,.05) 1px,transparent 1px);background-size:6px 6px}}
.prog{{position:absolute;left:60px;right:60px;top:70px;height:8px;border-radius:9px;background:rgba(246,243,234,.18);overflow:hidden}}
.prog i{{display:block;height:100%;background:#ff6a2b;transform-origin:left;animation:prog {dur}s linear 0s both}}
.brand{{position:absolute;top:110px;left:60px;font:600 26px 'Inter';letter-spacing:.16em;text-transform:uppercase;color:rgba(246,243,234,.75)}}
.sc{{position:absolute;inset:0;display:flex;align-items:center;padding:0 80px;opacity:0}}
.ln{{font-family:'Anton',sans-serif;text-transform:uppercase;font-size:168px;line-height:.98}}
.acc .ln{{color:#ff6a2b}}
.w{{display:inline-block;opacity:0;transform:translateY(60px) scale(.92);animation:pop .42s cubic-bezier(.2,.9,.2,1.2) both}}
.end{{position:absolute;inset:0;display:flex;flex-direction:column;justify-content:center;padding:0 80px;opacity:0;animation:fadein .5s ease-out {t_end:.2f}s both}}
.end .ey{{font:600 28px 'Inter';letter-spacing:.16em;text-transform:uppercase;color:#ff6a2b}}
.end .hl{{font-family:'Anton',sans-serif;text-transform:uppercase;font-size:118px;line-height:1;margin-top:20px}} .end .hl em{{font-style:normal;color:#ff6a2b}}
.end ul{{list-style:none;margin-top:46px}}
.end li{{font:600 42px 'Inter';padding:16px 0;display:flex;gap:22px;align-items:center;opacity:0;animation:slide .45s ease-out both}}
.end li b{{display:grid;place-items:center;width:56px;height:56px;border-radius:14px;background:#ff6a2b;color:#0e0d0a;font-size:30px}}
.cta{{margin-top:56px;align-self:flex-start;background:#f6f3ea;color:#0e0d0a;border-radius:999px;padding:34px 54px;font:800 44px 'Inter';opacity:0;animation:slide .5s ease-out {t_end+1.6:.2f}s both,pulse 1.2s ease-in-out {t_end+2.2:.2f}s 2}}
.cap{{position:absolute;left:60px;right:60px;bottom:180px;text-align:center;font:700 44px/1.25 'Inter';padding:22px 30px;border-radius:20px;background:rgba(0,0,0,.62);opacity:0}}
@keyframes scene{{0%{{opacity:0;transform:scale(1.04)}}6%{{opacity:1;transform:scale(1)}}88%{{opacity:1}}100%{{opacity:0;transform:scale(.97)}}}}
@keyframes pop{{to{{opacity:1;transform:none}}}}
@keyframes fadein{{to{{opacity:1}}}}
@keyframes slide{{from{{opacity:0;transform:translateX(-40px)}}to{{opacity:1;transform:none}}}}
@keyframes pulse{{50%{{transform:scale(1.05)}}}}
@keyframes cap{{0%{{opacity:0}}4%{{opacity:1}}96%{{opacity:1}}100%{{opacity:0}}}}
@keyframes prog{{from{{transform:scaleX(0)}}to{{transform:scaleX(1)}}}}
@keyframes drift{{from{{transform:translate(0,0) rotate(0)}}to{{transform:translate(-3%,2%) rotate(4deg)}}}}
"""
    body = (f"<div class='bg'></div><div class='grain'></div><div class='prog'><i></i></div><div class='brand'>{E(c['offer'])}</div>{''.join(scenes)}"
            f"<div class='end'><span class='ey'>{E(c['eyebrow'])}</span><div class='hl'>{_headline_html(c)}</div><ul>{bl}</ul><span class='cta'>{E(c['cta'])} &rarr;</span></div>{cap_html}")
    css = css.replace("#ff6a2b", light).replace("#0e0d0a", bg)
    if font: css += f"@font-face{{font-family:Offer;src:url({font}) format('woff2');font-weight:300 900}}"
    css += f"""
html,body{{background:{bg}}}
body{{position:relative;width:1080px;height:{1080*ratio}px;transform-origin:top left;transform:scale({w/1080})}}
.bg{{background:radial-gradient(55% 50% at {15 if centre else 90}% 18%,{accent}36,transparent),{bg}}}
.sc,.end{{padding:0 88px 65px;align-items:center;justify-content:center;text-align:{'center' if centre else 'left'}}}
.ln,.hl{{font-family:Offer,Arial,sans-serif!important;font-weight:800;letter-spacing:-.045em;line-height:1.06!important;
width:100%;overflow-wrap:anywhere;text-transform:none!important}}
.ln{{font-size:{96 if short else 122}px}} .w{{max-width:100%}}
.end .hl{{font-size:{68 if short else 88}px}} .end ul{{margin-top:28px;width:100%;text-align:left}}
.end li{{font:600 {30 if short else 38}px/1.2 Arial;padding:9px 0;overflow-wrap:anywhere}}
.end li b{{flex:none;height:38px;width:38px;border-radius:50%;font-size:23px}}
.end .ey,.brand{{font:700 23px/1.3 Arial;letter-spacing:.08em;max-width:925px;overflow-wrap:anywhere}}
.brand{{top:96px}} .cta{{margin-top:30px;padding:22px 38px;font:700 36px Arial;align-self:{'center' if centre else 'flex-start'};overflow-wrap:anywhere}}
.cap{{font:600 34px/1.25 Arial;bottom:{65 if short else 185}px;overflow-wrap:anywhere}}
"""
    if ratio >= 1.65 and max(map(len, lines)) <= 45:
        art, animation = _motion_figure(c, light, t_end)
        body += art
        css += animation
    return f"<!doctype html><html><head><meta charset='utf-8'><style>{css}</style></head><body>{body}</body></html>", caps

def _srt(caps):
    def ts(t): ms = int(round(t * 1000)); return f"{ms//3600000:02d}:{ms//60000%60:02d}:{ms//1000%60:02d},{ms%1000:03d}"
    return "\n".join(f"{i}\n{ts(a)} --> {ts(b)}\n{t}\n" for i, (a, b, t) in enumerate(caps, 1))

def render_video(copy, name, out_dir=None, dur=12.0, fps=24, size=(1080, 1920)):
    """Kinetic-type 9:16 MP4 (H.264, yuv420p, faststart) + .srt captions. Returns (mp4_path, srt_path)."""
    from playwright.sync_api import sync_playwright
    out_dir = Path(out_dir or C.FILES); out_dir.mkdir(parents=True, exist_ok=True)
    w, h = size
    doc, caps = _video_html(copy, w, h, dur)
    tmp = Path(tempfile.mkdtemp(prefix="ihv_"))
    try:
        with sync_playwright() as pw:
            b = _browser(pw)
            try:
                pg = b.new_page(viewport={"width": w, "height": h}, device_scale_factor=1)
                pg.set_content(doc, wait_until="load")
                pg.evaluate("""async () => {
                    await document.fonts.ready;
                    const room = document.body.clientHeight - 450;
                    const hasFigure = !!document.querySelector('.figure');
                    for (const el of document.querySelectorAll('.ln,.end .hl')) {
                        const group = el.closest('.end');
                        const height = () => group ? Array.from(group.children).reduce((n,c)=>n+c.offsetHeight,0)+90 : el.offsetHeight;
                        let size = parseFloat(getComputedStyle(el).fontSize);
                        while ((height()>(hasFigure && !group ? 420 : room) || el.scrollWidth>el.clientWidth) && size>28) {
                            size -= 2; el.style.fontSize = size+'px';
                        }
                    }
                    document.getAnimations().forEach(a => a.pause());
                }""")
                for f in range(int(dur * fps)):
                    t = f / fps * 1000
                    pg.evaluate("t => document.getAnimations().forEach(a => { a.currentTime = t; })", t)
                    pg.screenshot(path=str(tmp / f"f{f:05d}.jpg"), type="jpeg", quality=92)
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


def carousel_slides(copy):
    """Cover (the headline), one card per point (bullets, then the hook lines), and a CTA end card: 3-7 slides, all from the copy.

    Mid-cards set `pain` to the point as well as `headline`: the in-house callout layout (used for every
    carousel slide) paints `pain` as the hook, so a headline-only change used to render five identical PNGs."""
    pts = list(dict.fromkeys([x for x in (copy.get("bullets") or []) + (copy.get("hook_lines") or [])[1:] if x]))[:5]
    slides = [{**copy, "eyebrow": copy.get("eyebrow") or ""}]  # keep bullets on the cover so "the new way" is not empty
    for i, p in enumerate(pts, 1):
        slides.append({**copy, "eyebrow": f"{i} / {len(pts)}", "headline": p, "pain": p, "highlight": "", "sub": "",
                       "bullets": [], "cta": "", "old_way": []})
    end_h = copy.get("cta") or copy.get("headline")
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
        try: paths = [render_images(s, [("callout", aspect, n)], kit=k)[0] for s, n in zip(slides, names)]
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
        mp4 = srt = None
        vsize = VIDEO_SIZES.get(aspect, VIDEO_SIZES["9:16"])   # fix 13 Nov v2: a 1:1 video is 1:1, not the 9:16 cut
        if not why:
            try:
                from . import design_system as DS
                name = user.get("username") if isinstance(user, dict) else user
                from . import member_context
                tokens = DS.for_member(name) if member_context.FOR_CLIENT.get() else (DS.load(name) or {}).get("tokens") if name else None
                tokens = tokens or DS.generate({"offer": copy["offer"], "avatar": copy["eyebrow"]}, brand=copy["offer"])
                palette = {**tokens, "style": tokens.get("ad_style")}
                if kit: palette.update(kit)
            except Exception:
                palette = kit or {}
            try: mp4, srt = render_video({**copy, "_palette": palette}, jid, dur=dur, size=vsize)
            except Exception as e: why = explain(e)
        if mp4 is None:
            try: mp4, srt = B.render_video(copy, jid, C.FILES, dur=dur, size=vsize, seed=_seed(jid))
            except Exception as e:
                code, text = explain(e)
                raise RenderFailed(why[0] if why else code, (why[1] + " " if why else "") + "The simple video fallback failed too: " + text) from e
        vo = add_voiceover(mp4, copy.get("vo") or "", dur=dur)
        return {"file": mp4.name, "variants": [{"label": "Captions (.srt)", "file": srt.name}], "copy": copy, "secs": dur,
                "renderer": "basic" if why else "chrome", "renderer_note": why[1] if why else None,
                "spec": ("Made in-house · simple text-on-colour motion cut (the full motion designer isn't available on this server) · "
                         if why else "Made in-house · kinetic-type motion ad · ") + f"{vsize[0]}×{vsize[1]} · {dur:g} s · captions burned in" + (" · neutral AI voice-over" if vo else " · silent"),
                "aspect": aspect if aspect in VIDEO_SIZES else "9:16"}
    aspect = aspect if aspect in SIZES else "4:5"
    order, note = D.research_order(research)
    lead = layout if layout in LAYOUTS else order[0]
    k = kit or D.kit(user)
    others = [a for a in SIZES if a != aspect]
    w, h = SIZES[aspect]
    if not why:
        alts = [l for l in order if l != lead]
        jobs = [(lead, aspect, f"{jid}.png")] + [(lead, a, f"{jid}_{a.replace(':', 'x')}.png") for a in others] + [(l, aspect, f"{jid}_{l}.png") for l in alts]
        try:
            paths = render_images(copy, jobs, kit=k)
            var = [{"label": f"{LAYOUT_NAMES[l]} · {a}", "file": p.name, "aspect": a} for (l, a, _), p in zip(jobs[1:], paths[1:])]
            used = [x for x in ("logo", "headshot", "photo") if (k.get("images") or {}).get(x)]
            bits = [f"Made in-house · {LAYOUT_NAMES[lead]} layout · {w}×{h} PNG + 1:1, 4:5, 9:16",
                    "brand colours from your website" if k.get("source") == "website" else "house palette (add your website to your profile for your brand colours)",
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
        tempo = min(1.3, max(1.0, a / (dur - 0.6))) if a else 1.0
        af = f"adelay=300|300,atempo={tempo:.3f},apad,afade=t=out:st={dur-0.5}:d=0.5"
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", str(mp4), "-i", str(tmp), "-filter:a", af, "-t", str(dur), "-map", "0:v", "-map", "1:a",
                        "-c:v", "copy", "-c:a", "aac", "-b:a", "160k", "-movflags", "+faststart", str(out)], check=True, timeout=120)
        out.replace(mp4); return True
    except Exception:
        return False
    finally:
        tmp.unlink(missing_ok=True); out.unlink(missing_ok=True)
