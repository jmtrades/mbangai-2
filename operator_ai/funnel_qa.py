"""funnelpro visual QA: score funnel pages and ad sets against /workspace/launch-e2e/funnelpro/STANDARDS.md (S-* ids).

Three layers, cheapest first:
  1. static checks (pure Python, no browser, ~ms per page): copy, structure, compliance, contrast of the CSS variables. Run on every build.
  2. rendered checks (headless Chromium via playwright, optional): overflow at 390px, CTA above the fold, body font size, tap targets,
     computed contrast of every visible text node, type-scale ratio, page weight. Run when a browser is available (audits, publish gate).
  3. vision critique (optional, llm.vision on the screenshots): hierarchy / professional finish notes. Advisory; logged spend.
score = weighted pass rate x 100 per page, the funnel score is the mean of its pages (+ the ad set when there is one).
Any NOT-acceptable hit (STANDARDS section 7) caps the score at 60. The member-facing gate is 95."""
from __future__ import annotations
import json, re
from html.parser import HTMLParser

GATE = 95
CAP = 60
STOP = set("a an the and or of for to in on with without your you my our is are be get got how who what when this that it at by from into over under than more less "
           "their them they we us i me as up out all any can will just so do not no new way ways help helps".split())

# ---------------------------------------------------------------- tiny DOM
class _Node:
    __slots__ = ("tag", "attrs", "kids", "parent", "text")
    def __init__(self, tag, attrs, parent):
        self.tag, self.attrs, self.kids, self.parent, self.text = tag, dict(attrs), [], parent, []
    def cls(self): return (self.attrs.get("class") or "").split()
    def all_text(self):
        out = list(self.text)
        for k in self.kids: out.append(k.all_text())
        return " ".join(x for x in out if x).strip()
    def walk(self):
        yield self
        for k in self.kids: yield from k.walk()
    def hidden(self):
        n = self
        while n is not None:
            if n.tag in ("style", "script", "template", "head") or "hp" in n.cls() or "pv-only" in n.cls() or n.attrs.get("hidden") is not None \
               or n.attrs.get("aria-hidden") == "true" or re.search(r"display\s*:\s*none", n.attrs.get("style") or ""): return True
            n = n.parent
        return False
VOID = {"br", "img", "input", "meta", "link", "hr", "source", "area", "col", "embed", "wbr"}
class _P(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True); self.root = _Node("#root", {}, None); self.cur = self.root; self.css = []; self._in_style = False
    def handle_starttag(self, tag, attrs):
        n = _Node(tag, attrs, self.cur); self.cur.kids.append(n)
        if tag == "style": self._in_style = True
        if tag not in VOID: self.cur = n
    def handle_endtag(self, tag):
        if tag == "style": self._in_style = False
        n = self.cur
        while n is not None and n.tag != tag: n = n.parent
        if n is not None and n.parent is not None: self.cur = n.parent
    def handle_data(self, d):
        if self._in_style: self.css.append(d); return
        if d.strip(): self.cur.text.append(d.strip())
def parse(h):
    p = _P(); p.feed(h or ""); return p.root, "\n".join(p.css)

class Page:
    def __init__(self, html_doc, role, url=""):
        self.html, self.role, self.url = html_doc or "", role, url
        self.root, self.css = parse(self.html)
        self.nodes = [n for n in self.root.walk() if n.tag != "#root"]
        vis = [n for n in self.nodes if not n.hidden()]
        self.vis = vis
        self.text = re.sub(r"\s+", " ", " ".join(" ".join(n.text) for n in vis)).strip()
        self.h1 = next((n.all_text() for n in vis if n.tag == "h1"), "")
        self.h2 = [n.all_text() for n in vis if n.tag == "h2"]
        self.sub = next((n.all_text() for n in vis if "sub" in n.cls()), "")
        self.forms = [n for n in vis if n.tag == "form"]
        self.fields = [n for n in vis if n.tag in ("input", "textarea", "select") and n.attrs.get("type") not in ("hidden", "submit")]
        self.textareas = [n for n in self.fields if n.tag == "textarea"]
        self.choices = [n for n in self.fields if n.tag == "select" or n.attrs.get("type") == "radio"]
        self.ctas = [n for n in vis if (n.tag in ("a", "button") and ({"btn", "navcta", "cta"} & set(n.cls())))]
        self.sections = [n for n in vis if n.tag == "section"]
        self.details = [n for n in vis if n.tag == "details" or "bo" in n.cls()]
    def words(self): return len(self.text.split())
    def has(self, rx): return re.search(rx, self.text, re.I) is not None

# ---------------------------------------------------------------- profile terms
def _toks(s): return [w for w in re.findall(r"[a-z0-9']+", str(s or "").lower()) if w not in STOP and len(w) > 2]
def _stem(w): return w[:5]
def terms(profile):
    p = profile or {}
    aud = _toks(" ".join(str(p.get(k) or "") for k in ("avatar", "niche")))
    res = _toks(p.get("result")); mech = _toks(p.get("mechanism")); pain = _toks(p.get("pain"))
    days = p.get("timeframe_days")
    try: days = int(days)
    except Exception: days = None
    return {"aud": aud, "res": res, "mech": mech, "pain": pain, "days": days}
def hits(text, toks):
    t = {_stem(w) for w in _toks(text)}
    return sum(1 for w in set(toks) if _stem(w) in t)
TIME_RX = r"\b\d{1,3}\s*(?:days?|weeks?|months?)\b|\b(?:one|two|three|four|six|eight|twelve|ninety|thirty|sixty)[- ](?:days?|weeks?|months?)\b|\bthis (?:quarter|month)\b"

# ---------------------------------------------------------------- guardrails
GENERIC = re.compile(r"\bbusiness owners\b|\byour business\b(?! name)|\bget results\b|next level|\bthe programme\b|\byour programme\b|\bYour VSL\b", re.I)
PLACEHOLDER = re.compile(r"plays here|paste the|\[[^\]]{2,40}\]|lorem ipsum|\bTBD\b|\bTODO\b|placeholder|insert (?:your|the)|to be announced", re.I)
# Scope negation to the adjacent verb so a later positive claim is still caught.
GUARANTEE_WORD = (r"(?<!\bno\s)(?<!\bnot\s)(?<!\bnever\s)(?<!\bwithout\s)(?<!n['’]t\s)"
                  r"(?<!\bno such )(?<!\bnot a )(?<!\bwithout a )\bguarantee(?:[ds]|ing)?\b")
CLAIMS = re.compile(GUARANTEE_WORD + r"|money[- ]back|risk[- ]free|[£$€]\s?\d|\b\d+\s?(?:k|K)\b(?=\s*(?:/|per|a|in)\s*(?:month|mo|year))|\b(?:lose|drop|shed)\s+\d+\s?(?:kg|kilos?|lbs?|pounds|stone)|"
                    r"only \d+ (?:spots|seats|places)|spots? left|last chance|ends tonight|countdown|act now|limited time|\bcrush\b|explode|skyrocket|secret|"
                    r"\b(?:\d+x|10x)\b(?= your)|millionaire|life[- ]changing", re.I)
NAMES = re.compile(r"\bm\s?bang\b|\bhaynes\b|\bjeremy\b", re.I)
FAKE_PROOF = re.compile(r"★★★★★|5[- ]star reviews?|\"[^\"]{10,200}\"\s*[—–-]\s*[A-Z][a-z]+ [A-Z]\.?|thousands of (?:happy )?(?:clients|customers)|as seen on", re.I)
DISCLAIM = re.compile(r"results vary|individual results|not (?:medical|financial) advice|no (?:guaranteed|promised) (?:results|outcome)|depend on", re.I)
BARE_THANKS = re.compile(r"^(?:thanks|thank you|congratulations|you'?re in)", re.I)

# ---------------------------------------------------------------- colour
def _rgb(h):
    h = h.strip().lstrip("#")
    if len(h) == 3: h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))
def _lum(h):
    r, g, b = (((c + 0.055) / 1.055) ** 2.4 if c > 0.04045 else c / 12.92 for c in _rgb(h)); return .2126 * r + .7152 * g + .0722 * b
def contrast(a, b):
    la, lb = sorted((_lum(a), _lum(b)), reverse=True); return (la + 0.05) / (lb + 0.05)
def css_vars(css):
    v = {}
    for m in re.finditer(r"--([a-z-]+)\s*:\s*(#[0-9a-fA-F]{3,6})\b", css or ""): v[m.group(1)] = m.group(2)   # later declarations win
    return v

# ---------------------------------------------------------------- checks
def _c(out, sid, ok, w, note="", na=False, fatal=False):
    out.append({"id": sid, "ok": bool(ok), "w": w, "note": note, "na": na, "fatal": bool(fatal and not ok)})

def check_page(pg: Page, profile, kind, live=True, rendered=None, high_ticket=True):
    """kind: 'webinar' | 'call' (VSL / application funnel). role: register|watch|confirm|replay|apply|book|received|optin."""
    out, T, r = [], terms(profile), pg.role
    # S-P2 one primary action
    dest = {(n.attrs.get("href") or "#form") for n in pg.ctas if not (n.attrs.get("href") or "").startswith(("#", "data:", "webcal:")) and "cal" not in n.cls()}
    dest |= {"#form"} if pg.forms else set()
    _c(out, "S-P2", len(dest) <= 2, 4, f"{len(dest)} distinct CTA destinations")
    # S-P3 built from this member
    g = GENERIC.findall(pg.text)
    th = hits(pg.text, T["aud"]) + hits(pg.text, T["res"]) + hits(pg.text, T["mech"])
    _c(out, "S-P3", th >= 3 and not g, 8, (f"generic: {sorted(set(x.lower() for x in g))}" if g else "") + f" profile-term hits {th}", fatal=bool(g) and r in ("register", "watch", "apply"))
    # S-P4 believable + compliant
    cl = CLAIMS.findall(pg.text) + FAKE_PROOF.findall(pg.text)
    need_dis = r in ("register", "watch", "confirm")
    _c(out, "S-P4", not cl and (DISCLAIM.search(pg.text) or not need_dis), 8, (f"claims: {cl[:3]}" if cl else "") + ("" if (DISCLAIM.search(pg.text) or not need_dis) else " no results-vary line"), fatal=bool(cl))
    # S-P5 mobile (static half; rendered half below)
    _c(out, "S-P5s", 'name="viewport"' in pg.html and "@media" in pg.html, 2, "viewport + media query")
    # S-P6 fast
    ext_js = re.findall(r"<script[^>]+src=[\"']https?://", pg.html, re.I); ext_font = re.findall(r"fonts\.(?:googleapis|gstatic)|use\.typekit", pg.html)
    fam = set(re.findall(r"@font-face\{font-family:\"([^\"]+)\"", pg.html))
    _c(out, "S-P6", len(pg.html.encode()) < 250_000 and not ext_js and not ext_font and len(fam) <= 2, 4, f"{len(pg.html.encode()) // 1024} KB html, {len(fam)} font families")
    # S-P7 contrast of the palette + a real type scale
    v = css_vars(pg.css)
    pairs = [("ink", "bg"), ("muted", "bg"), ("acc-ink", "acc")]
    bad = [f"{a}/{b} {contrast(v[a], v[b]):.1f}" for a, b in pairs if a in v and b in v and contrast(v[a], v[b]) < 4.5]
    scale_ok = True; note = ""
    if rendered:
        bad += [f"text {x['c']}" for x in rendered.get("lowcontrast", [])[:3]]
        h1s, bs = rendered.get("h1_px") or 0, rendered.get("body_px") or 16
        scale_ok = h1s / max(bs, 1) >= 1.9; note = f" h1/body {h1s:.0f}/{bs:.0f}"
    _c(out, "S-P7", not bad and scale_ok, 8, (f"low contrast: {bad}" if bad else "AA ok") + note, fatal=len(bad) >= 2 or bool(rendered and len(rendered.get("lowcontrast", [])) >= 3))
    # S-P8 scan test (long pages)
    if r in ("register", "watch"):
        ok = len(pg.h2) >= 4 and all(len(h.split()) <= 12 for h in pg.h2)
        _c(out, "S-P8", ok, 4, f"{len(pg.h2)} section headings")
    # S-P10 no scaffolding
    ph = PLACEHOLDER.findall(pg.text) if live else []
    pv = live and re.search(r"Preview, not live", pg.text)
    _c(out, "S-P10", not ph and not pv, 8, f"visible: {ph[:3]}" if ph else ("preview footer on a live page" if pv else ""), fatal=bool(ph))
    _c(out, "S-NAME", not NAMES.search(pg.text), 4, "third-party names", fatal=bool(NAMES.search(pg.text)))
    # headline rules
    if r in ("register", "watch", "optin"):
        h, s = pg.h1, pg.sub
        aud, res = hits(h, T["aud"]), hits(h, T["res"])
        tm = re.search(TIME_RX, h + " " + s, re.I) or hits(h + " " + s, T["mech"]) >= 1
        _c(out, "S-H1", aud >= 1 and res >= 1 and tm, 8, f"aud {aud} res {res} time/mech {bool(tm)} :: {h[:90]}")
        if T["mech"]: _c(out, "S-H2", hits(h + " " + s, T["mech"]) >= 1, 3, "mechanism named above the fold")
        _c(out, "S-H5", 6 <= len(h.split()) <= 16 and len(s.split()) >= 8, 4, f"h1 {len(h.split())} words, sub {len(s.split())} words")
    if r == "register":
        learn = [n for n in pg.vis if ({"tile", "learn"} & set(n.cls())) or (n.parent and "list" in n.parent.cls() and n.tag in ("div", "li"))]
        when = pg.has(r"\b(?:mon|tue|wed|thu|fri|sat|sun)\w*\b.*\b\d{1,2}(?::\d\d)?\s?(?:am|pm)|\b\d{1,2}:\d\d\b|watch (?:it )?now|on demand|starts in")
        pill = any("pill" in n.cls() or "eyebrow" in n.cls() for n in pg.vis)
        _c(out, "S-W1", pill and when and bool(pg.forms) and len(learn) >= 3, 6, f"eyebrow {pill} when {bool(when)} form {bool(pg.forms)} learn {len(learn)}")
        quals = [f for f in pg.fields if (f.attrs.get("name") or "").startswith("q")]
        nf = len(pg.fields)
        _c(out, "S-W3", 2 <= nf <= 5 and len(quals) <= 2 and (len(quals) >= 1 or not high_ticket), 4, f"{nf} fields, {len(quals)} qualifiers")
        host = any(re.search(r"host|who'?s running|about (?:us|the host)|who we are|why listen", " ".join(n.cls()) + " " + n.all_text()[:60], re.I) for n in pg.vis if n.tag in ("h2", "h3", "div", "section") and (n.tag != "div" or "host" in n.cls()))
        _c(out, "S-W4", host, 5, "host / credibility block")
        _c(out, "S-W6", len(pg.sections) >= 4, 4, f"{len(pg.sections)} sections")
        notfor = pg.has(r"not for|isn'?t for|not a fit|won'?t suit")
        faq_t = " ".join(n.all_text() for n in pg.details).lower()
        faq_hits = sum(bool(re.search(x, faq_t)) for x in (r"long|time|minutes", r"replay|recording", r"free|cost|pay|price|sell|pitch"))
        _c(out, "S-W7", notfor and faq_hits >= 2 and 3 <= len(learn) <= 8, 6, f"not-for {notfor}, faq topics {faq_hits}")
    if r == "watch":
        player = re.search(r'class="player|<iframe|<video', pg.html)
        _c(out, "S-V1", bool(player) or pg.words() >= 250, 6, "video focus or full letter")
        _c(out, "S-V3", pg.words() >= 250, 5, f"{pg.words()} words of argument in text")
        faq_t = " ".join(n.all_text() for n in pg.details)
        _c(out, "S-V4", len(pg.details) >= 3 and (hits(faq_t, T["pain"]) >= 1 or not T["pain"]), 4, f"{len(pg.details)} FAQ, pain hits {hits(faq_t, T['pain'])}")
    if r == "apply":
        labels = [n for n in pg.vis if n.tag in ("label", "legend") and not re.search(r"^(?:full |first )?name|^email|^mobile|^phone|^your (?:name|email)", n.all_text(), re.I)]
        qn = len([l for l in labels if len(l.all_text()) > 12])
        ltxt = " ".join(l.all_text() for l in labels).lower()
        tl, inv = re.search(r"when|start|timeline|soon|ready", ltxt), re.search(r"invest|budget|afford|financ|spend", ltxt)
        _c(out, "S-A2", 4 <= qn <= 6 and tl and inv, 8, f"{qn} questions, timeline {bool(tl)}, investment {bool(inv)}")
        _c(out, "S-A3", len(pg.textareas) >= 2 and len(pg.choices) >= 2, 6, f"{len(pg.textareas)} typed, {len(pg.choices)} multiple-choice")
        prog = re.search(r'role="progressbar"|class="[^"]*\bprog|step \d of \d|\bq(?:uestion)? \d+ of \d+', pg.html, re.I)
        _c(out, "S-A4", bool(prog) or len(pg.fields) <= 6, 4, "progress indicator" if prog else f"{len(pg.fields)} fields, no progress")
        cal = re.search(r"calendly|cal\.com|acuityscheduling|best day and time|pick a time|choose a time", pg.text + pg.html, re.I)
        _c(out, "S-A1", not cal, 6, "calendar/time picker before qualification" if cal else "qualify first", fatal=bool(cal) and kind == "call")
    if r == "confirm":
        chk = re.findall(r"add (?:it )?to (?:your )?calendar|save (?:our|the) (?:email|number|address)|check (?:your )?(?:spam|promotions)|reply|watch (?:this|the) (?:short )?video|confirm", pg.text, re.I)
        bare = bool(BARE_THANKS.match(pg.h1)) and len(chk) < 2
        _c(out, "S-C1", len(chk) >= 2 and not bare, 8, f"{len(chk)} next actions; h1: {pg.h1[:60]}", fatal=bare and len(pg.details) < 1)
        _c(out, "S-C2", pg.has(r"what happens next|here'?s what (?:happens|to expect)|what to expect|before (?:the|your) (?:call|training|session)"), 6, "what-happens-next block")
        answered = [d for d in pg.details if len(d.all_text()) > 60]
        _c(out, "S-C3", len(answered) >= 3, 8, f"{len(answered)} answered breakouts")
        _c(out, "S-C4", not FAKE_PROOF.search(pg.text), 4, "no invented proof")
        cal = re.search(r"\.ics|calendar\.google\.com|webcal:|add to (?:your )?calendar", pg.html, re.I)
        snd = pg.has(r"spam|promotions|junk|save (?:our|the|this) (?:number|email|address)|from (?:the address|an? (?:email|number))")
        _c(out, "S-C5", bool(cal) and snd, 6, f"calendar {bool(cal)} sender guidance {snd}")
        _c(out, "S-C6", pg.has(r"homework|before (?:the|your) (?:call|training|session)|bring|prepare|have (?:these|this) ready|write down"), 4, "homework / what to bring")
        if kind == "webinar": _c(out, "S-C8", pg.has(r"live q&a|come live|attend live|live (?:only|attendees|questions)|on the live"), 4, "reason to attend live")
    if r == "replay":
        chap = [n for n in pg.vis if n.parent and "list" in n.parent.cls()]
        _c(out, "S-R1", len(chap) >= 3 and any(re.search(r"apply|book|call", n.all_text(), re.I) for n in pg.ctas), 5, f"{len(chap)} chapters + next-step CTA")
    if rendered: out += rendered_checks(rendered)
    return out

def rendered_checks(m):
    out = []
    mob = m.get("mobile") or {}
    ok = not mob.get("hscroll") and mob.get("cta_top", 9999) < 844 and mob.get("min_body_px", 16) >= 15.5 and not mob.get("small_taps")
    _c(out, "S-P5", ok, 8, f"hscroll {mob.get('hscroll')} cta_top {mob.get('cta_top')} min body {mob.get('min_body_px')} small taps {len(mob.get('small_taps') or [])}",
       fatal=bool(mob.get("hscroll")) or mob.get("cta_top", 0) > 1400)
    return out

def score(checks):
    live = [c for c in checks if not c.get("na")]
    tot = sum(c["w"] for c in live) or 1
    s = round(100 * sum(c["w"] for c in live if c["ok"]) / tot, 1)
    fatal = [c["id"] for c in live if c.get("fatal")]
    return (min(s, CAP) if fatal else s), fatal

# ---------------------------------------------------------------- ad set
def _jac(a, b):
    A, B = {_stem(w) for w in _toks(a)}, {_stem(w) for w in _toks(b)}
    return len(A & B) / max(1, len(A | B))
def check_ads(ads, profile, page_h1="", kit=None, placements=None):
    """ads: list of {angle, headline, primary, [cta], [image(s)]} + optional dict extras {'scripts':[], 'retarget':[], 'status':'draft'}."""
    out, T = [], terms(profile)
    items = ads.get("ads") if isinstance(ads, dict) else ads
    items = items or []
    ext = ads if isinstance(ads, dict) else {}
    angles = {str(a.get("angle") or "").lower() for a in items if a.get("angle")}
    heads = [a.get("headline") or "" for a in items]; prims = [a.get("primary") or "" for a in items]
    sims = [_jac(prims[i], prims[j]) for i in range(len(prims)) for j in range(i + 1, len(prims))]
    mx = max(sims) if sims else 1
    ok1 = len(angles) >= 5 and len(set(heads)) >= 5 and len(set(prims)) >= 5 and mx < 0.6
    _c(out, "S-AD1", ok1, 10, f"{len(angles)} angles, {len(set(heads))} headlines, {len(set(prims))} texts, max similarity {mx:.2f}", fatal=len(angles) < 3 or mx >= 0.8)
    first2 = [" ".join(re.split(r"(?<=[.!?])\s+", p)[:2]) for p in prims]
    ok2 = sum(1 for f in first2 if hits(f, T["aud"] + T["pain"] + T["res"]) >= 1)
    _c(out, "S-AD2", items and ok2 >= len(items) - 0, 6, f"{ok2}/{len(items)} hook in first two sentences")
    long = [h for h in heads if len(h.split()) > 12]
    con = (kit and contrast(kit.get("paper", "#ffffff"), kit.get("ink", "#000000"))) or 21
    _c(out, "S-AD3", not long and con >= 4.5, 6, f"{len(long)} long headlines, ink/paper {con:.1f}")
    qual = sum(1 for p in prims if re.search(r"\bif you(?:'re| are)\b|\bfor (?:\w+ ){0,4}(?:who|ready|that)\b|not for|only (?:for|if)|ready to", p, re.I))
    aud = sum(1 for p in prims if hits(p, T["aud"]) >= 1)
    _c(out, "S-AD4", qual >= 1 and aud >= max(1, len(items) - 1), 5, f"qualifier in {qual}, audience in {aud}")
    sc = ext.get("scripts") or []
    sc_ok = len(sc) >= 1 and all(140 <= len(str(s.get("body", "")).split()) <= 260 for s in sc) and len({s.get("hook") for s in sc}) >= 3 if sc else False
    _c(out, "S-AD5", sc_ok, 3, f"{len(sc)} video scripts")
    _c(out, "S-AD6", len(ext.get("retarget") or []) >= 3, 3, f"{len(ext.get('retarget') or [])} retargeting pieces")
    pl = placements if placements is not None else {a.get("angle"): len(a.get("images") or []) for a in items}
    _c(out, "S-AD7", items and all(v >= 3 for v in pl.values()) and (kit or {}).get("source") not in (None, "default"), 6,
       f"placements {sorted(set(pl.values()))}, kit {(kit or {}).get('source')}")
    _c(out, "S-AD8", (ext.get("status") or "draft") == "draft", 5, "drafts only")
    txt = " ".join(heads + prims)
    cl = CLAIMS.findall(txt) + FAKE_PROOF.findall(txt)
    _c(out, "S-P4", not cl, 8, f"claims {cl[:3]}", fatal=bool(cl))
    g = GENERIC.findall(txt)
    _c(out, "S-P3", not g and hits(txt, T["aud"] + T["res"]) >= 2, 6, f"generic {g[:3]}")
    if page_h1:
        share = sum(1 for h in heads if hits(h, T["aud"] + T["res"] + T["mech"]) >= 1 and (hits(h, T["aud"]) + hits(page_h1, T["aud"]) >= 1))
        _c(out, "S-P1", share >= max(1, len(heads) // 2) and hits(page_h1, T["aud"] + T["res"]) >= 2, 6, f"{share}/{len(heads)} ad headlines share the page's promise")
    _c(out, "S-NAME", not NAMES.search(txt), 4, "names", fatal=bool(NAMES.search(txt)))
    return out

# ---------------------------------------------------------------- whole funnel
def same_skeleton(a: dict, b: dict):
    """NOT acceptable: the same design for every member. a/b: {'accent','pair','hero','h1s':[...]}"""
    from .funnel_design import delta
    return delta(a["accent"], b["accent"]) <= 20 and a.get("pair") == b.get("pair") and a.get("hero") == b.get("hero")

def score_funnel(pages: dict, profile, kind, live=True, rendered=None, ads=None, ad_kit=None, high_ticket=True):
    """pages: {role: html}. Returns {'score', 'pages': {role: {'score','checks','fatal'}}, 'ads': {...}, 'fatal': [...], 'gate': bool}"""
    res, scores, fatal = {"pages": {}}, [], []
    for role, h in pages.items():
        pg = Page(h, role)
        ch = check_page(pg, profile, kind, live=live, rendered=(rendered or {}).get(role), high_ticket=high_ticket)
        s, f = score(ch); res["pages"][role] = {"score": s, "checks": ch, "fatal": f, "h1": pg.h1}; scores.append(s); fatal += [f"{role}:{x}" for x in f]
    if ads is not None:
        h1 = next((res["pages"][r]["h1"] for r in ("register", "watch") if r in res["pages"]), "")
        ch = check_ads(ads, profile, h1, ad_kit); s, f = score(ch)
        res["ads"] = {"score": s, "checks": ch, "fatal": f}; scores.append(s); fatal += [f"ads:{x}" for x in f]
    tot =round(sum(scores) / max(1, len(scores)), 1)
    res.update({"score": min(tot, CAP) if fatal else tot, "fatal": fatal, "gate": (not fatal) and tot >= GATE,
                "fails": sorted({f"{r}:{c['id']}" for r, p in res["pages"].items() for c in p["checks"] if not c["ok"]} |
                                ({f"ads:{c['id']}" for c in res["ads"]["checks"] if not c["ok"]} if "ads" in res else set()))})
    return res

# ---------------------------------------------------------------- rendered metrics (playwright)
JS_METRICS = r"""() => {
 const W = innerWidth, H = innerHeight, de = document.documentElement;
 const parse = c => { const m = c.match(/rgba?\(([^)]+)\)/); if(!m) return null; const p = m[1].split(',').map(x=>parseFloat(x)); return {r:p[0],g:p[1],b:p[2],a:p.length>3?p[3]:1}; };
 const L = c => { const f = v => { v/=255; return v<=0.04045? v/12.92 : Math.pow((v+0.055)/1.055,2.4); }; return .2126*f(c.r)+.7152*f(c.g)+.0722*f(c.b); };
 const bgOf = el => { let n = el; while(n && n.nodeType===1){ const s = getComputedStyle(n); const c = parse(s.backgroundColor); if(c && c.a>0.6) return c; if(s.backgroundImage && s.backgroundImage!=='none') return null; n = n.parentElement; } return {r:255,g:255,b:255,a:1}; };
 const vis = el => { const r = el.getBoundingClientRect(); const s = getComputedStyle(el); return r.width>0 && r.height>0 && s.visibility!=='hidden' && s.display!=='none' && parseFloat(s.opacity)>0.05; };
 const low = []; let minBody = 99; const els = [...document.querySelectorAll('h1,h2,h3,p,li,label,a,button,span,b,small,summary,div')];
 for (const el of els) { if(!vis(el)) continue; const own = [...el.childNodes].some(n=>n.nodeType===3 && n.textContent.trim().length>1); if(!own) continue;
   const s = getComputedStyle(el); const fg = parse(s.color); const bg = bgOf(el); const fs = parseFloat(s.fontSize);
   if(fg && bg){ const a = L(fg), b = L(bg); const cr = (Math.max(a,b)+0.05)/(Math.min(a,b)+0.05); const big = fs>=24 || (fs>=18.6 && parseInt(s.fontWeight)>=700); if(cr < (big?3:4.5)) low.push({t:el.textContent.trim().slice(0,40), c:cr.toFixed(2)}); }
   if(['P','LI'].includes(el.tagName) && !el.closest('footer,.fine,small,.hint,.trust')) minBody = Math.min(minBody, fs); }
 const taps = [...document.querySelectorAll('a.btn,button,input:not([type=hidden]):not(.hp),select,textarea,summary,.navcta')].filter(vis).filter(el=>el.getBoundingClientRect().height<44 && !el.classList.contains('hp')).map(el=>(el.textContent||el.name||'').trim().slice(0,30));
 const ctas = [...document.querySelectorAll('a.btn,button.btn,form .btn,.cta')].filter(vis).map(el=>el.getBoundingClientRect().top+scrollY);
 const h1 = document.querySelector('h1'); const bp = document.querySelector('.sub, p');
 return {w:W, hscroll: de.scrollWidth > W + 2, cta_top: ctas.length? Math.min(...ctas): 99999, min_body_px: minBody===99?16:minBody, small_taps: taps,
   lowcontrast: low.slice(0,12), h1_px: h1? parseFloat(getComputedStyle(h1).fontSize):0, body_px: parseFloat(getComputedStyle(document.body).fontSize), height: de.scrollHeight};
}"""

def render_offline(pg, html):
    """Render the supplied page and bundled fonts in memory, without file URLs or network requests."""
    from pathlib import Path
    origin = "https://preview.invalid/"
    fonts = {origin + "fx/fonts/" + f.name: f for f in (Path(__file__).parent / "static" / "fonts").glob("*.woff2")}

    def respond(route):
        url = route.request.url
        if url == origin and route.request.resource_type == "document":
            return route.fulfill(content_type="text/html; charset=utf-8", body=html)
        if url in fonts:
            return route.fulfill(content_type="font/woff2", path=fonts[url])
        return route.abort()

    pg.route("**/*", respond)
    pg.goto(origin)
    pg.evaluate("document.fonts.ready.then(() => true)")


def render_shots(items, out_dir, chrome=None):
    """items: [(name, html, role)]. Writes <name>-mobile.png / <name>-desktop.png; returns {name: {'mobile': metrics, 'desktop': metrics, ...}}.
    One browser, one page at a time (keeps memory low). Caller runs this under capped.sh."""
    from .chrome_bin import path as _chrome_path
    chrome = chrome or _chrome_path()   # /usr/bin/google-chrome on Linux (unchanged)
    from pathlib import Path
    from playwright.sync_api import sync_playwright
    out = {}; d = Path(out_dir); d.mkdir(parents=True, exist_ok=True)
    with sync_playwright() as p:
        from .chrome_bin import quiet_args
        b = p.chromium.launch(executable_path=chrome, args=quiet_args(offline_proxy=True))
        try:
            for name, h, role in items:
                f = d / f"{name}.html"; f.write_text(h)
                res = {}
                for vp, (w, hh) in (("mobile", (390, 844)), ("desktop", (1280, 860))):
                    pg = b.new_page(viewport={"width": w, "height": hh}, device_scale_factor=1)
                    render_offline(pg, h)
                    res[vp] = pg.evaluate(JS_METRICS)
                    pg.screenshot(path=str(d / f"{name}-{vp}.png"), full_page=True)
                    pg.close()
                m = res["mobile"]
                out[name] = {"mobile": m, "desktop": res["desktop"], "lowcontrast": m["lowcontrast"] + res["desktop"]["lowcontrast"], "h1_px": res["desktop"]["h1_px"], "body_px": res["desktop"]["body_px"]}
        finally: b.close()
    return out

VISION_SYS = ("You are a senior conversion designer reviewing a landing-page screenshot for a high-ticket service funnel. Score 0-100 for professional "
              "finish (hierarchy: eye lands on the headline first, one clear primary action, consistent spacing, type scale, colour restraint, "
              "native feel, mobile readability). Return JSON {score:int, issues:[short strings, max 5], fix:[short strings, max 5]}. Be strict: a "
              "generic template look scores under 70.")
def vision_critique(png_bytes, page_role):
    from . import llm
    try:
        j = llm.vision(VISION_SYS, f"Page role: {page_role}. Mobile screenshot (390px wide).", [(png_bytes, "image/png")])
        if isinstance(j, str): j = json.loads(re.search(r"\{.*\}", j, re.S).group(0))
        return j if isinstance(j, dict) else None
    except Exception as ex:
        return {"error": type(ex).__name__}
