"""Brand kit (upgrade round, phase A): one saved look per member and per client, plus the member's own images.

A kit holds colours, fonts, a logo, photos, tone, niche, offer, audience and content themes. It is filled three ways:
  1. from PUBLIC pages when the member names a handle, a creator or a website (from_public): the public profile page and the site,
     read through the guarded fetcher (robots honoured, no login, nothing posted). Every value keeps the page it came from;
  2. by the member, on the Brand kit page or in chat (set_fields, answer);
  3. by the member's own uploads (add_asset): photos, headshots, logos, product shots, screenshots, testimonials they really have,
     and a brand guide PDF.
What the member typed always wins over what a public page said. Nothing is invented: a field no page stated stays empty, and when
nothing at all could be read the member is asked two quick questions (colours and vibe, or an account to match) instead of getting
a plain default.

Privacy: everything sits under the workspace's own folder, in a sub-folder per member. An asset id only resolves inside the signed-in
member's folder, so another member (same workspace or not) gets "not found". Images are re-encoded on the way in, which drops the
location and device data phones put in photos. Files are served with nosniff and a sandbox policy and are never executed.

The feature is behind the code-level flag member_features.FEATURES["brand.kit"]."""
from __future__ import annotations
import html as _html
import io, json, os, re, secrets, time, urllib.parse
from pathlib import Path

from . import ad_design as D, upload_guard

FLAG = "brand.kit"
ROLES = ("logo", "headshot", "photo", "product", "process", "setting", "screenshot", "testimonial", "brand_file")
ROLE_NAMES = {"logo": "Logo", "headshot": "Headshot", "photo": "Photo", "product": "Product image",
              "process": "Process detail", "setting": "Setting", "screenshot": "Screenshot",
              "testimonial": "Testimonial", "brand_file": "Brand file"}
VIBES = ("bold", "minimal", "editorial", "luxury", "playful", "corporate", "high-energy")
IMG_EXT = {"png", "jpg", "jpeg", "webp"}
MAX_IMG = 15 * 1024 * 1024          # one photo straight off a phone is 3 to 8 MB
MAX_FILE = 20 * 1024 * 1024         # a brand guide PDF
MAX_PIXELS = 60_000_000             # a "decompression bomb" is refused before it is decoded
MAX_SIDE = 3200                     # stored size cap: plenty for a 1920 slide and a 1080x1920 story
MIN_SIDE = 200                      # smaller than this is a blur on a slide
MIN_SIDE_PUBLIC = 48                # a site's own logo mark can be small
MAX_ASSETS = 80
PUBLIC_IMG_BYTES = 5 * 1024 * 1024
TEXT_FIELDS = {"name": 80, "handle": 60, "website": 200, "tone": 300, "niche": 200, "offer": 400, "audience": 400, "vibe": 20}
COLOUR_KEYS = ("accent", "accent2", "ink", "paper")
FONT_KEYS = ("heading", "body", "feel")
ASSET_URL = "/api/assistant/brand/assets"   # the neutral alias of /api/mbang the web app uses (app.py _assist_alias)
PENDING_S = 1800                    # how long the two quick questions stay open in chat


class BrandError(ValueError):
    """Said to the member as it is (a ValueError, so the generic API wrappers answer 400)."""


def enabled():
    from . import member_features
    return member_features.visible(FLAG)


# ------------------------------------------------------------------ storage (per workspace, per member)
def _safe(user): return re.sub(r"[^a-zA-Z0-9_.-]", "_", str(user or "-"))[:60]

def _root(user):
    from .agent_memory import scope_dir
    d = scope_dir("brand_kits") / _safe(user); d.mkdir(parents=True, exist_ok=True); return d

def _adir(user):
    d = _root(user) / "assets"; d.mkdir(parents=True, exist_ok=True); return d

def subject_key(client=None):
    """'me' for the member's own brand, 'client-<slug>' for one of their clients."""
    from .client_memory import slug
    s = slug(str(client or ""))
    return f"client-{s}" if s else "me"

def _kit_path(user, subject): return _root(user) / f"{subject if re.fullmatch(r'me|client-[a-z0-9-]{1,60}', subject or '') else 'me'}.json"

def _write(path, obj):
    tmp = Path(str(path) + ".tmp"); tmp.write_text(json.dumps(obj)); os.replace(tmp, path)

def _blank(subject):
    return {"subject": subject, "name": "", "handle": "", "website": "", "colours": {}, "fonts": {}, "vibe": "", "tone": "", "niche": "", "offer": "",
            "audience": "", "themes": [], "logo": None, "photo": None, "sources": [], "origin": {}, "created": time.time(), "updated": 0, "pending": 0}

def get(user, subject="me"):
    """The saved kit (a blank one when nothing is saved yet). Never raises."""
    try: k = json.loads(_kit_path(user, subject).read_text())
    except Exception: return _blank(subject)
    return {**_blank(subject), **k}

def exists(user, subject="me"):
    k = get(user, subject)
    return bool(k.get("updated")) and has_look(k)

def has_look(k):
    """True when the kit says anything a design can use."""
    return bool((k.get("colours") or {}).get("accent") or k.get("logo") or k.get("photo") or k.get("vibe") or (k.get("fonts") or {}).get("heading"))

def _save(user, k):
    k["updated"] = time.time(); _write(_kit_path(user, k.get("subject") or "me"), k); return k


# ------------------------------------------------------------------ small parsers
_HEXC = re.compile(r"#(?:[0-9a-fA-F]{6}|[0-9a-fA-F]{3})\b")

def norm_hex(v):
    """'#abc' / 'ABCDEF' / 'navy' -> '#rrggbb', or None."""
    s = str(v or "").strip().lower()
    if re.fullmatch(r"[0-9a-f]{6}|[0-9a-f]{3}", s): s = "#" + s
    if re.fullmatch(r"#[0-9a-f]{3}", s): s = "#" + "".join(c * 2 for c in s[1:])
    if re.fullmatch(r"#[0-9a-f]{6}", s): return s
    from . import design_system as DS
    return DS.NAMED.get(s)

def colours_in(text):
    """Colours a member wrote, in the order written: hex codes and plain names ('navy and gold')."""
    from . import design_system as DS
    t = str(text or "").lower(); found = []
    for m in _HEXC.finditer(t): found.append((m.start(), norm_hex(m.group(0))))
    for name in sorted(DS.NAMED, key=len, reverse=True):
        for m in re.finditer(r"(?<![a-z])" + re.escape(name) + r"(?![a-z])", t):
            if not any(a <= m.start() < a + 30 and n == DS.NAMED[name] for a, n in found): found.append((m.start(), DS.NAMED[name]))
            t = t[:m.start()] + " " * len(name) + t[m.end():]
    out = []
    for _, c in sorted(found):
        if c and c not in out: out.append(c)
    return out[:4]

_VIBE_RX = [("high-energy", r"high[\s-]?energy|energetic|hype|loud"), ("bold", r"\bbold\b|\bdark\b|strong|punchy"), ("minimal", r"minimal|clean|simple|quiet"),
            ("editorial", r"editorial|magazine"), ("luxury", r"luxur|premium|high[\s-]?end|elegant"), ("playful", r"playful|\bfun\b|friendly|bright"),
            ("corporate", r"corporate|professional|formal|business[\s-]?like")]

def vibe_in(text):
    t = str(text or "").lower()
    return next((v for v, rx in _VIBE_RX if re.search(rx, t)), "")

_GENERIC_FONT = re.compile(r"^(?:serif|sans-serif|monospace|system-ui|ui-[\w-]+|inherit|initial|unset|arial|helvetica(?: neue)?|times(?: new roman)?|georgia|verdana|"
                           r"tahoma|trebuchet ms|courier(?: new)?|segoe ui|roboto mono|-apple-system|blinkmacsystemfont|apple color emoji|segoe ui emoji|"
                           r"segoe ui symbol|noto color emoji|var\(.*|fontawesome.*|font ?awesome.*|.*icons?.*|swiper.*|slick|dashicons|eicons)$", re.I)

def fonts_from(html, css=""):
    """Heading and body font families a site names (web-font links first, then the most used font-family values). {} when it names none."""
    txt = (html or "") + "\n" + (css or ""); names = []
    for fam in re.findall(r"fonts\.googleapis\.com/css2?\?[^\"'>\s]*", txt):
        for f in re.findall(r"family=([^&:\"']+)", fam):
            for one in urllib.parse.unquote_plus(f).split("|"):
                names.append(one.split(":")[0].strip())
    counts = {}
    for decl in re.findall(r"font-family\s*:\s*([^;}{]+)", txt, re.I):
        first = decl.split(",")[0].strip().strip("\"'").strip()
        if first and len(first) <= 40 and not _GENERIC_FONT.match(first): counts[first] = counts.get(first, 0) + 1
    ranked = sorted(counts, key=lambda k: -counts[k])
    head = re.search(r"h1[^{}]{0,80}\{[^}]*font-family\s*:\s*([^;}]+)", txt, re.I)
    hf = head.group(1).split(",")[0].strip().strip("\"'") if head else ""
    if hf and _GENERIC_FONT.match(hf): hf = ""
    fams = []
    for n in ([hf] if hf else []) + names + ranked:
        n = re.sub(r"\s+", " ", n).strip()
        if n and not _GENERIC_FONT.match(n) and n.lower() not in [x.lower() for x in fams]: fams.append(n[:40])
    if not fams: return {}
    out = {"heading": fams[0], "body": fams[1] if len(fams) > 1 else fams[0]}
    out["feel"] = "serif" if re.search(r"serif(?!.*sans)|playfair|garamond|georgia|merriweather|lora|baskerville|didot|bodoni|cormorant|times", out["heading"], re.I) \
        and not re.search(r"sans", out["heading"], re.I) else "sans"
    return out

def _meta(html, *keys):
    for k in keys:
        m = re.search(r'<meta[^>]+(?:property|name)\s*=\s*["\']%s["\'][^>]*content\s*=\s*["\']([^"\']+)' % re.escape(k), html or "", re.I) \
            or re.search(r'<meta[^>]+content\s*=\s*["\']([^"\']+)["\'][^>]*(?:property|name)\s*=\s*["\']%s["\']' % re.escape(k), html or "", re.I)
        if m: return _html.unescape(m.group(1)).strip()
    return ""

def image_candidates(html, base):
    """-> {'logo': [urls], 'photo': [urls]} from a page's own markup: touch icon and anything marked as the logo; the share image."""
    j = lambda u: urllib.parse.urljoin(base, _html.unescape(u.strip()))
    logo, photo = [], []
    for tag in re.findall(r"<img\b[^>]*>", html or "", re.I)[:120]:
        if re.search(r"logo|wordmark|brand", tag, re.I):
            m = re.search(r'\bsrc\s*=\s*["\']([^"\']+)', tag, re.I)
            if m and not m.group(1).startswith("data:"): logo.append(j(m.group(1)))
    for tag in re.findall(r"<link\b[^>]*>", html or "", re.I):
        if re.search(r'rel\s*=\s*["\'][^"\']*apple-touch-icon', tag, re.I):
            m = re.search(r'href\s*=\s*["\']([^"\']+)', tag, re.I)
            if m: logo.append(j(m.group(1)))
    og = _meta(html, "og:image", "og:image:secure_url", "twitter:image")
    if og: photo.append(j(og))
    ok = lambda u: u.startswith("http") and not re.search(r"\.(?:svg|ico|gif)(?:\?|$)", u, re.I)
    dedupe = lambda xs: [u for i, u in enumerate(xs) if ok(u) and u not in xs[:i]][:4]
    return {"logo": dedupe(logo), "photo": dedupe(photo)}


# ------------------------------------------------------------------ images in: checked, re-encoded, private
def _clean_image(data, min_side=MIN_SIDE):
    """Decoded, turned the right way up, shrunk to MAX_SIDE and re-encoded without metadata. -> (bytes, ext, w, h)."""
    from PIL import Image, ImageOps
    try:
        Image.open(io.BytesIO(data)).verify()
        im = Image.open(io.BytesIO(data))
        if im.format not in ("PNG", "JPEG", "WEBP", "MPO"): raise ValueError("type")
        if im.width * im.height > MAX_PIXELS: raise BrandError("That image is too large to use (over 60 megapixels). Export a smaller version and try again.")
        im = ImageOps.exif_transpose(im)
    except BrandError: raise
    except Exception: raise BrandError("That image looks damaged or isn't really an image. Export it again as PNG or JPG.") from None
    if min(im.width, im.height) < min_side:
        raise BrandError(f"That image is too small to look sharp ({im.width} x {im.height}). Use one at least {min_side} pixels on its shorter side.")
    if max(im.width, im.height) > MAX_SIDE: im.thumbnail((MAX_SIDE, MAX_SIDE))
    alpha = im.mode in ("RGBA", "LA", "P") and "transparency" in (im.info or {}) or im.mode in ("RGBA", "LA")
    out = io.BytesIO()
    if alpha: im.convert("RGBA").save(out, "PNG", optimize=True); ext = "png"
    else: im.convert("RGB").save(out, "JPEG", quality=90, optimize=True); ext = "jpg"
    return out.getvalue(), ext, im.width, im.height

def _safe_name(n): return (re.sub(r"[^\w .()-]", "_", (n or "file").split("/")[-1].split("\\")[-1]).strip() or "file")[:120]

def list_assets(user, subject=None):
    out = []
    for j in _adir(user).glob("*.json"):
        try: m = json.loads(j.read_text())
        except Exception: continue
        if subject and m.get("subject", "me") != subject: continue
        if (_adir(user) / f"{m.get('id')}.{m.get('ext')}").exists(): out.append(m)
    return sorted(out, key=lambda m: -m.get("created", 0))

def add_asset(user, name, data, role="photo", subject="me", source="upload", source_url="", min_side=None):
    """Store one image (or a brand guide PDF) in this member's kit. Raises BrandError with the words to show."""
    if not data: raise BrandError("That file is empty.")
    try: upload_guard.check(data)
    except upload_guard.KnownBad as e: raise BrandError(str(e)) from None
    role = role if role in ROLES else "photo"
    name = _safe_name(name); ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    if len(list_assets(user)) >= MAX_ASSETS: raise BrandError(f"Your brand kit is full ({MAX_ASSETS} files). Remove one you no longer use, then add this.")
    w = h = None
    if data[:5] == b"%PDF-" or ext == "pdf":
        if role != "brand_file": role = "brand_file"
        if data[:5] != b"%PDF-": raise BrandError("That PDF looks damaged. Export it again and try once more.")
        if len(data) > MAX_FILE: raise BrandError("That PDF is over 20 MB. Export a smaller version and try again.")
        body, ext = data, "pdf"
    else:
        if ext in ("heic", "heif"): raise BrandError("That's an iPhone HEIC photo, which browsers can't show. Choose it from your photo library here (it converts by itself), or export it as JPG.")
        if ext and ext not in IMG_EXT: raise BrandError("Brand kit files are PNG, JPG or WebP images, or a PDF brand guide. That file type isn't one of them.")
        if len(data) > MAX_IMG: raise BrandError("That image is over 15 MB. Export a smaller version and try again.")
        body, ext, w, h = _clean_image(data, MIN_SIDE if min_side is None else min_side)
        if role == "brand_file": role = "photo"
    aid = time.strftime("%Y%m%d") + secrets.token_hex(8)
    (_adir(user) / f"{aid}.{ext}").write_bytes(body)
    meta = {"id": aid, "name": name, "ext": ext, "role": role, "subject": subject or "me", "bytes": len(body), "w": w, "h": h, "source": source,
            "source_url": (source_url or "")[:300], "created": time.time()}
    _write(_adir(user) / f"{aid}.json", meta)
    k = get(user, meta["subject"]); changed = False
    if role == "logo" and (source == "upload" or not k.get("logo")): k["logo"] = aid; changed = True
    if role in ("headshot", "photo") and (not k.get("photo") or (source == "upload" and _asset_source(user, k.get("photo")) != "upload")): k["photo"] = aid; changed = True
    if changed: _save(user, k)
    return meta

def _asset_source(user, aid):
    m = asset(user, aid)
    return (m or {}).get("source")

def asset(user, aid):
    if not re.fullmatch(r"\d{8}[a-f0-9]{16}", str(aid or "")): return None
    try: m = json.loads((_adir(user) / f"{aid}.json").read_text())
    except Exception: return None
    return m if m.get("id") == aid else None

def asset_path(user, aid):
    """The file for an asset id, only inside this member's own folder. None for anyone else's id."""
    m = asset(user, aid)
    if not m: return None
    p = _adir(user) / f"{aid}.{m['ext']}"
    return p if p.exists() else None

def set_role(user, aid, role):
    m = asset(user, aid)
    if not m or role not in ROLES or (m["ext"] == "pdf") != (role == "brand_file"): return None
    m["role"] = role; _write(_adir(user) / f"{aid}.json", m)
    k = get(user, m.get("subject") or "me")
    if role == "logo": k["logo"] = aid
    elif k.get("logo") == aid: k["logo"] = None
    if role in ("headshot", "photo"):
        if not k.get("photo"): k["photo"] = aid
    elif k.get("photo") == aid: k["photo"] = None
    _save(user, k); return m

def delete_asset(user, aid):
    m = asset(user, aid)
    if not m: return False
    for p in (_adir(user) / f"{aid}.{m['ext']}", _adir(user) / f"{aid}.json"): p.unlink(missing_ok=True)
    k = get(user, m.get("subject") or "me"); ch = False
    for f in ("logo", "photo"):
        if k.get(f) == aid:
            nxt = next((a["id"] for a in list_assets(user, k["subject"]) if (a["role"] == "logo") == (f == "logo") and a["role"] != "brand_file"
                        and (f == "logo" or a["role"] in ("headshot", "photo"))), None)
            k[f] = nxt; ch = True
    if ch: _save(user, k)
    return True

def images(user, subject="me", roles=None):
    """Asset records for design use, the member's own uploads first, then anything found on their public pages."""
    xs = [a for a in list_assets(user, subject) if a["ext"] != "pdf" and (not roles or a["role"] in roles)]
    return sorted(xs, key=lambda a: (a.get("source") != "upload", -a.get("created", 0)))


# ------------------------------------------------------------------ the member's own words
def set_fields(user, fields, subject="me", origin="member"):
    """Save what the member typed (or, with origin='public', what a page said and the member has not set themselves)."""
    k = get(user, subject); org = k.setdefault("origin", {})
    keep = lambda f: origin == "public" and org.get(f) == "member"
    for f, n in TEXT_FIELDS.items():
        if f in fields and not keep(f):
            v = re.sub(r"\s+", " ", str(fields[f] or "")).strip()[:n]
            if f == "vibe": v = v if v in VIBES else vibe_in(v)
            if f == "handle": v = v.lstrip("@")
            if v or origin == "member": k[f] = v; org[f] = origin
    if isinstance(fields.get("colours"), dict):
        for c in COLOUR_KEYS:
            if c in fields["colours"] and not keep("colours." + c):
                hx = norm_hex(fields["colours"][c])
                if hx: k.setdefault("colours", {})[c] = hx; org["colours." + c] = origin
                elif origin == "member" and not str(fields["colours"][c] or "").strip(): k.get("colours", {}).pop(c, None); org.pop("colours." + c, None)
    if isinstance(fields.get("fonts"), dict):
        for c in FONT_KEYS:
            if c in fields["fonts"] and not keep("fonts." + c):
                v = re.sub(r"[^\w .'-]", "", str(fields["fonts"][c] or "")).strip()[:40]
                if v or origin == "member": k.setdefault("fonts", {})[c] = v; org["fonts." + c] = origin
    if isinstance(fields.get("themes"), (list, tuple)) and not keep("themes"):
        th = [re.sub(r"\s+", " ", str(x)).strip()[:80] for x in fields["themes"] if str(x).strip()][:8]
        if th or origin == "member": k["themes"] = th; org["themes"] = origin
    for f in ("logo", "photo"):
        if f in fields and asset(user, fields[f]): k[f] = fields[f]
    k["pending"] = 0
    _save(user, k)
    if subject == "me": apply_to_design(user, k)
    return k

def apply_to_design(user, k=None):
    """The member's saved design system follows the kit's main colour, so pages, ads and decks match it. Never raises."""
    try:
        k = k or get(user, "me"); acc = (k.get("colours") or {}).get("accent")
        if not acc: return False
        from . import design_system as DS
        cur = (DS.load(user) or {}).get("tokens") or {}
        if cur.get("accent_in") == acc: return False
        DS.regenerate(user, {"accent": acc}); return True
    except Exception: return False


# ------------------------------------------------------------------ the two quick questions
ASK = ("I couldn't read a public page for that, so I won't guess a look. Two quick questions: what colours do you use (names or hex codes), "
       "and which feel fits best: bold, minimal, editorial, luxury, playful, corporate or high-energy? Or give me an account or website to match instead.")
ASK_NEW = ("Give me an Instagram handle or a website and I'll pull the colours, fonts, photo and niche from the public pages. "
           "Or tell me your brand colours and the feel you want (bold, minimal, editorial, luxury, playful, corporate or high-energy).")

def ask_pending(user, subject="me"):
    k = get(user, subject); k["pending"] = time.time(); k["updated"] = k.get("updated") or 0
    _write(_kit_path(user, subject), k)

def pending(user, subject="me"):
    return time.time() - (get(user, subject).get("pending") or 0) < PENDING_S

def answer(user, text, subject="me"):
    """The member's reply to the two questions. -> {'saved': kit} | {'target': text} (an account to match) | None (not an answer)."""
    t = str(text or "")
    if re.search(r"@[\w.]{2,}|https?://|\b[\w-]+\.(?:com|co\.uk|co|io|net|org|uk|shop|store|me|app)\b", t): return {"target": t}
    cols, vibe = colours_in(t), vibe_in(t)
    if not cols and not vibe: return None
    f = {}
    if cols: f["colours"] = dict(zip(COLOUR_KEYS, cols))
    if vibe: f["vibe"] = vibe
    return {"saved": set_fields(user, f, subject)}


# ------------------------------------------------------------------ public pages -> kit
def _default_fetch(url, raw=False, max_bytes=2_500_000):
    from . import browser_service as bs
    return bs._get(url, max_bytes=max_bytes, timeout=12, want_raw=raw, accept="image/*,*/*;q=0.5" if raw else "text/html,application/xhtml+xml,*/*;q=0.5")

def public_image(url, fetch=None):
    """Bytes of a public image (guarded GET, size-capped, must really be an image). None when it can't be had."""
    try:
        r = (fetch or _default_fetch)(url, raw=True, max_bytes=PUBLIC_IMG_BYTES + 1)
        b = r.get("raw") or b""
        if not b or len(b) > PUBLIC_IMG_BYTES or r.get("status", 200) >= 400: return None
        if b[:4] not in (b"\x89PNG", b"RIFF") and b[:3] != b"\xff\xd8\xff": return None
        return b
    except Exception: return None

_COUNTS = re.compile(r"^\s*(?:[\d.,]+\s*[KMB]?\s+(?:followers|following|posts|likes|subscribers|videos)\s*[,\u00b7-]?\s*)+[-\u2013\u2014:]?\s*", re.I)

def _bio(text):
    """A profile's own words: the follower / post counts and the platform's stock line in front of a shared description are dropped."""
    t = _COUNTS.sub("", str(text or "")).strip()
    t = re.sub(r"(?i)^see (?:instagram )?photos and videos from [^\n]{0,160}$", "", t).strip()
    t = re.sub(r"(?i)\s*on instagram:\s*", ": ", t)
    return t.strip(" \"\u201c\u201d")

DESCRIBE_SYS = ("You fill a brand profile from the public text given. Use ONLY what the text states. Leave a field empty when the text does not state it; "
                "never guess, never add results, numbers or praise. Reply as JSON with keys: niche (a few words), offer (one sentence), "
                "audience (one sentence), tone (three or four plain adjectives describing how they write), themes (up to 5 short content topics).")

def describe(texts, chat=None):
    """niche / offer / audience / tone / themes from public text. With the AI off: the niche line only, exactly as the page put it."""
    blob = "\n\n".join(t for t in texts if t)[:6000]
    if not blob.strip(): return {}
    out = {}
    try:
        if chat is None:
            from . import llm
            chat = (lambda s, u: llm.chat(s, u, json_mode=True, max_tokens=500)) if llm.real_available() else None
        if chat:
            j = chat(DESCRIBE_SYS, blob); j = json.loads(j) if isinstance(j, str) else (j or {})
            for f in ("niche", "offer", "audience", "tone"):
                v = j.get(f); v = ", ".join(map(str, v)) if isinstance(v, list) else v
                if isinstance(v, str) and v.strip() and v.strip().lower() not in ("none", "null", "n/a", "unknown", "not stated"): out[f] = v.strip()
            if isinstance(j.get("themes"), list): out["themes"] = [str(x).strip() for x in j["themes"] if str(x).strip()][:5]
    except Exception: out = {}
    if not out.get("niche"):
        first = re.split(r"(?<=[.!?])\s|\s[|•·]\s|\n", texts[0].strip())[0] if texts and texts[0] else ""
        if 8 <= len(first) <= 160: out["niche"] = first
    return out

def from_public(user, target, subject="me", fetch=None, search=None, chat=None, step=None, live=None):
    """Read the public profile and site for a handle / link / business and save what they state as the kit.
    -> {kit, found:[labels], missing:[labels], sources:[{title,url}], limits:[str], nothing:bool}"""
    from . import deep_research as DR, public_profiles as PP
    say = step or (lambda *a, **k: None)
    fetch = fetch or _default_fetch
    tgt = DR.parse_target(target or "")
    handle = next((h for _, h in tgt.get("handles") or []), "")
    socials = tgt.get("socials") or {}
    purl = socials.get("instagram") if isinstance(socials, dict) else ""
    site = tgt.get("site") or ""
    if site and PP.platform_of(site): purl, site = purl or site, ""
    pages, limits, sources, texts = {}, [], [], []
    def page(u):
        if u not in pages: pages[u] = fetch(u)
        return pages[u]
    fields, cols, fonts, logo_b, photo_b, photo_src, logo_src = {}, None, {}, None, None, "", ""
    # 1. the public profile
    if handle or purl:
        say("Reading the public profile")
        prof = PP.read_profile(purl or handle, platform=None if purl else "instagram", search=search, fetch_raw=lambda u: page(u))
        handle = handle or prof.get("handle") or ""
        fields["handle"] = handle
        for f in prof.get("facts") or []:
            lab = str(f.get("label") or "").lower()
            if lab == "name" and f.get("value"): fields["name"] = str(f["value"])
            if lab.startswith("bio") and f.get("value") and _bio(f["value"]): texts.append(_bio(f["value"]))
            if lab == "website" and f.get("value") and not site: site = str(f["value"])
        limits += [x for x in prof.get("limits") or [] if "Connect Instagram" not in x][:2]
        if prof.get("seen") in ("api", "page"): sources.append({"title": f"@{handle} public profile", "url": prof.get("url")})
        raw = (pages.get(prof.get("url")) or {}).get("text") or ""
        if raw and prof.get("seen") == "page":
            og = _meta(raw, "og:image")
            if og:
                photo_b = public_image(urllib.parse.urljoin(prof["url"], og), fetch); photo_src = prof["url"]
            ttl = _meta(raw, "og:title")
            if ttl and not fields.get("name"): fields["name"] = re.split(r"\s*[(•|]\s*|\s+on Instagram", ttl)[0].strip()[:80]
        if not site:
            for t in texts + [s.get("snippet", "") for s in prof.get("sources") or []]:
                m = re.search(r"\b((?:[a-z0-9-]+\.)+(?:com|co\.uk|co|io|net|org|uk|shop|store|me|app))\b", t or "", re.I)
                if m and not PP.platform_of("https://" + m.group(1)): site = "https://" + m.group(1).lower(); break
    # 2. the website
    if site:
        if not re.match(r"(?i)https?://", site): site = "https://" + site
        say("Reading the website")
        try:
            r = page(site); html = r.get("text") or ""; base = r.get("final_url") or site
            css = ""
            for href in re.findall(r'<link[^>]+rel=["\']stylesheet["\'][^>]+href=["\']([^"\']+)', html, re.I)[:2]:
                try: css += page(urllib.parse.urljoin(base, href)).get("text") or ""
                except Exception: pass
            cols = D.brand_from_html(html, css); fonts = fonts_from(html, css)
            desc = _meta(html, "og:description", "description"); title = _meta(html, "og:site_name", "og:title")
            if not title:
                m = re.search(r"<title[^>]*>(.*?)</title>", html, re.S | re.I); title = _html.unescape(m.group(1)).strip() if m else ""
            if desc: texts.append(desc)
            if title and not fields.get("name"): fields["name"] = re.split(r"\s+[|–—-]\s+", title)[0].strip()[:80]
            cand = image_candidates(html, base)
            for u in cand["logo"]:
                logo_b = public_image(u, fetch)
                if logo_b: logo_src = base; break
            if not photo_b:
                for u in cand["photo"]:
                    photo_b = public_image(u, fetch)
                    if photo_b: photo_src = base; break
            fields["website"] = base
            sources.append({"title": title or base, "url": base})
        except Exception as e:
            limits.append(f"Couldn't read {urllib.parse.urlsplit(site).hostname or 'the website'}: {str(e)[:120] or 'it did not answer'}")
    # 3. live web, only for what the pages did not state
    if live and not (texts and site):
        say("Checking public search results")
        try:
            q = (f"Public facts only about the brand or creator {('@' + handle) if handle else tgt.get('name') or target}: their official website, what they sell, "
                 "who it is for and the topics they post about. If you cannot verify one, say so.")
            lw = live(q) or {}
            if lw.get("text"): texts.append(str(lw["text"])[:3000])
            for s in (lw.get("sources") or [])[:4]:
                if s.get("url"): sources.append({"title": s.get("title") or s["url"], "url": s["url"]})
        except Exception: pass
    say("Putting the kit together")
    fields.update({k: v for k, v in describe(texts, chat).items() if v})
    if not fields.get("name") and tgt.get("name") and (texts or cols): fields["name"] = tgt["name"]
    # 4. images (kept with the page they came from)
    saved_logo = saved_photo = None
    if logo_b:
        try: saved_logo = add_asset(user, "logo.png", logo_b, "logo", subject, "public", logo_src, min_side=MIN_SIDE_PUBLIC)
        except BrandError: saved_logo = None
    if photo_b:
        try: saved_photo = add_asset(user, "profile.jpg", photo_b, "photo", subject, "public", photo_src, min_side=MIN_SIDE_PUBLIC)
        except BrandError: saved_photo = None
    if not cols and logo_b:
        from . import design_system as DS
        lc = DS.logo_colour(logo_b)
        if lc: cols = {"accent": lc}
    if cols: fields["colours"] = {k: v for k, v in cols.items() if k in COLOUR_KEYS and v}
    if fonts: fields["fonts"] = fonts
    found = [lab for lab, ok in (("colours", bool(cols)), ("fonts", bool(fonts)), ("logo", bool(saved_logo)), ("photo", bool(saved_photo)),
                                 ("niche", bool(fields.get("niche"))), ("tone", bool(fields.get("tone"))), ("offer", bool(fields.get("offer"))),
                                 ("audience", bool(fields.get("audience"))), ("content themes", bool(fields.get("themes")))) if ok]
    nothing = not (cols or saved_logo or saved_photo or fields.get("niche"))
    if nothing:
        ask_pending(user, subject)
        return {"kit": get(user, subject), "found": [], "missing": ["colours", "photo", "niche"], "sources": sources, "limits": limits, "nothing": True}
    k = set_fields(user, fields, subject, origin="public")
    seen = {s["url"] for s in k.get("sources") or []}
    k["sources"] = ((k.get("sources") or []) + [s for s in sources if s.get("url") and s["url"] not in seen])[-8:]
    _save(user, k)
    missing = [x for x in ("colours", "logo", "photo", "niche", "tone") if x not in found]
    return {"kit": k, "found": found, "missing": missing, "sources": sources, "limits": limits, "nothing": False}


# ------------------------------------------------------------------ views
def public_view(user, subject="me"):
    """What the Brand kit page shows: the kit, its files (with links only this member can open) and the choices."""
    k = get(user, subject)
    files = [{**a, "url": f"{ASSET_URL}/{a['id']}", "role_name": ROLE_NAMES.get(a["role"], a["role"])} for a in list_assets(user, subject)]
    return {"kit": {x: k.get(x) for x in ("subject", "name", "handle", "website", "colours", "fonts", "vibe", "tone", "niche", "offer", "audience", "themes",
                                          "logo", "photo", "sources", "origin", "updated")},
            "assets": files, "roles": [{"id": r, "name": ROLE_NAMES[r]} for r in ROLES], "vibes": list(VIBES), "ready": has_look(k),
            "limits": {"image_mb": MAX_IMG // (1024 * 1024), "file_mb": MAX_FILE // (1024 * 1024), "max_files": MAX_ASSETS}}

def summary(k):
    """One or two plain sentences on what the kit now holds."""
    bits = []
    c = k.get("colours") or {}
    if c.get("accent"): bits.append("colours " + ", ".join(c[x] for x in COLOUR_KEYS if c.get(x))[:60])
    f = k.get("fonts") or {}
    if f.get("heading"): bits.append("fonts " + (f["heading"] if f.get("body") in (None, "", f["heading"]) else f"{f['heading']} and {f['body']}"))
    if k.get("logo"): bits.append("a logo")
    if k.get("photo"): bits.append("a photo")
    if k.get("niche"): bits.append("niche: " + k["niche"][:100].rstrip(" .;,"))
    if k.get("tone"): bits.append("tone: " + k["tone"][:80].rstrip(" .;,"))
    if k.get("vibe"): bits.append("feel: " + k["vibe"])
    return "; ".join(bits)

def active_subject(user):
    from . import member_context as mc
    cid = mc.FOR_CLIENT.get()
    if not cid: return "me", None
    name = mc._client(mc._who(user), cid)["name"]
    return subject_key(name), name


def active_design(user, profile=None):
    """Keep the client's look separate even before they upload a brand kit."""
    subject, name = active_subject(user)
    if not name: return for_design(user) or {}
    from . import member_context as mc
    kit = dict(for_design(mc._who(user), subject) or {})
    kit["name"] = kit.get("name") or name
    look = (profile if profile is not None else mc.profile(user)).get("brand_style") or ""
    # "Forest green #126254" names a precise swatch. A generic colour
    # dictionary must not override that swatch in the saved client's assets.
    exact = _HEXC.search(look)
    colours = [norm_hex(exact.group())] if exact else colours_in(look)
    if colours: kit["colours"] = {**(kit.get("colours") or {}), "accent": colours[0]}
    kit["vibe"] = vibe_in(look) or kit.get("vibe")
    return kit


def for_design(user, subject="me"):
    """What a renderer needs: colours, fonts, feel, the logo and photos as file paths (own uploads first). {} when there is no kit or the flag is off."""
    if not enabled(): return {}
    k = get(user, subject)
    if not has_look(k) and not list_assets(user, subject): return {}
    p = lambda aid: str(asset_path(user, aid)) if aid and asset_path(user, aid) else None
    return {"name": k.get("name"), "colours": k.get("colours") or {}, "fonts": k.get("fonts") or {}, "vibe": k.get("vibe"), "tone": k.get("tone"), "niche": k.get("niche"),
            "logo": p(k.get("logo")), "photo": p(k.get("photo")),
            "images": [{"path": str(asset_path(user, a["id"])), "role": a["role"], "w": a.get("w"), "h": a.get("h"), "own": a.get("source") == "upload"} for a in images(user, subject)]}
