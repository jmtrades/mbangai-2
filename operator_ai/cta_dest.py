"""Working CTA destinations for generated pages, guides, PDFs and ad cards.

A CTA never ships as href="#", an empty href, javascript:void(0), a placeholder host, or an unwired
button. Resolution order: the member's explicit URL, checkout link, workspace booking link, published
funnel URL, then an on-page lead-capture / booking section.
"""
from __future__ import annotations

import html
import os
import re
from urllib.parse import urlparse

_URL = re.compile(r"^https?://[^\s<>\"']{4,500}$", re.I)
_PATH = re.compile(r"^(/[A-Za-z0-9._~:/?#\[\]@!$&'()*+,;=%-]*|#[A-Za-z][\w:-]{0,80})$")
_DEAD = re.compile(r"^(?:#|javascript:\s*void\s*\(\s*0\s*\)|javascript:\s*;?)$", re.I)
_PLACEHOLDER = re.compile(
    r"(?:^|\.)example\.com$|(?:^|\.)example\.org$|(?:^|\.)example\.net$|"
    r"your-link\.com|yourlink\.com|your-landing-page|placeholder\.|changeme",
    re.I,
)
_HREF = re.compile(r"""\bhref\s*=\s*(['"])(.*?)\1""", re.I | re.S)
_CTA_A = re.compile(
    r"""<a\b([^>]*\b(?:class|className)\s*=\s*['"][^'"]*\b(?:btn|navcta|cta|offer)\b[^'"]*['"][^>]*)>""",
    re.I,
)
_CTA_DIV = re.compile(r"""<(?:div|span)\b[^>]*\bclass\s*=\s*['"][^'"]*\bbtn\b[^'"]*['"][^>]*>""", re.I)
_BUTTON = re.compile(r"<button\b([^>]*)>", re.I)
_FORM = re.compile(r"<form\b([^>]*)>", re.I)


def public_base():
    return (os.environ.get("OPERATOR_PUBLIC_URL") or "").strip().rstrip("/")


def abs_url(url):
    """Turn a site path into an absolute URL when the public origin is known."""
    u = str(url or "").strip()
    if not u:
        return ""
    if u.startswith(("http://", "https://", "mailto:", "tel:")):
        return u
    base = public_base()
    if u.startswith("/") and base:
        return base + u
    return u


ASK_PAGE = " These ads don't have a page to send people to yet. What's the https:// link? They can't go live without it."
_TEST_PAGE = re.compile(r"https://(?:[\w-]+\.)*example\.(?:com|org|net)/(?!your-landing-page)\S", re.I)


def page_ok(url, practice=False, approved=False):
    """B3: can an ad plan carry this landing page? A real https link, yes. The app's own filler, never. No link at all only in the practice
    account, where nothing runs: the plan says so and asks for the link (ASK_PAGE). A test page the member typed (example.com/their-test)
    is refused while a real plan is being written, and stands in practice, in a goal they wrote it into, or once a person approved the card."""
    u = str(url or "").strip()
    if not u: return bool(practice)
    if (practice or approved) and _TEST_PAGE.match(u): return True
    return u.startswith("https://") and not is_placeholder(u)


def is_placeholder(url):
    u = str(url or "").strip()
    if not u:
        return True
    host = ""
    try:
        host = (urlparse(u).hostname or "").lower()
    except Exception:
        host = ""
    if host and _PLACEHOLDER.search(host):
        return True
    return bool(_PLACEHOLDER.search(u.lower()))


def is_dead(url):
    u = str(url or "").strip()
    if not u or _DEAD.match(u):
        return True
    if is_placeholder(u):
        return True
    return False


def clean(url):
    """A usable http(s) URL, site path, or in-page anchor. Empty when the value is dead."""
    u = str(url or "").strip()
    if is_dead(u):
        return ""
    if _URL.match(u) or u.startswith(("mailto:", "tel:")):
        return u
    if _PATH.match(u):
        return u
    return ""


def booking_link(user=None):
    try:
        from . import member_booking
        who = user.get("username") if isinstance(user, dict) else user
        return clean(member_booking.booking_link(who))
    except Exception:
        return ""


def funnel_url(user=None):
    """Published funnel first, then the latest hosted preview apply / landing page."""
    try:
        from . import sites
        who = user if isinstance(user, dict) else ({"username": user} if user else None)
        rows = sites.mine(who) if who else []
    except Exception:
        rows = []
    published, preview = "", ""
    for s in rows or []:
        pub = ""
        if isinstance(s.get("published"), dict):
            pub = clean(s["published"].get("url") or "")
        if pub and not published:
            published = pub
        slug = s.get("slug")
        if slug and not preview:
            pages = s.get("pages") or []
            keys = [p.get("key") if isinstance(p, dict) else p for p in pages]
            page = "apply" if "apply" in keys else (keys[0] if keys else "watch")
            preview = f"/s/{slug}/{page}"
        elif not preview:
            preview = clean(s.get("url") or "")
    return published or preview


def checkout_url(user=None):
    try:
        from . import sites
        who = user if isinstance(user, dict) else ({"username": user} if user else None)
        for s in (sites.mine(who) if who else []) or []:
            pay = clean((s.get("copy") or {}).get("pay_url") or s.get("pay_url") or "")
            if pay:
                return pay
    except Exception:
        pass
    return ""


def workspace_default(user=None, explicit=None, checkout=None):
    """Best real destination for this workspace. Never a placeholder."""
    for cand in (explicit, checkout, checkout_url(user), booking_link(user), funnel_url(user)):
        got = clean(cand)
        if got:
            return abs_url(got) if got.startswith("/") else got
    return ""


def html_href(user=None, explicit=None, checkout=None, fallback="#cta-form"):
    """Href for an HTML CTA: a real URL, or the on-page lead / booking section."""
    return workspace_default(user, explicit=explicit, checkout=checkout) or fallback


def pdf_uri(user=None, explicit=None, checkout=None, fallback=""):
    """URI written into a PDF link annotation. Always a real destination, never '#'."""
    got = workspace_default(user, explicit=explicit, checkout=checkout) or clean(fallback)
    if got:
        return abs_url(got) if got.startswith("/") else got
    base = public_base()
    return (base + "/s/") if base else "/s/"


def lead_form(cta="Book a call", action="", heading="Leave your details"):
    """On-page lead-capture form. The submit button is the CTA."""
    act = clean(action) or ""
    e = html.escape
    return (
        f'<div id="cta-form" class="cta-form">'
        f"<p class=\"cta-head\"><b>{e(heading)}</b></p>"
        f'<form method="post" action="{e(act)}">'
        f'<label>Name <input name="name" required maxlength="120" autocomplete="name"></label>'
        f'<label>Email <input name="email" type="email" required maxlength="200" autocomplete="email"></label>'
        f'<button class="btn" type="submit">{e(cta)}</button>'
        f"</form></div>"
    )


def html_button(label, href, cls="btn"):
    dest = clean(href) or "#cta-form"
    return f'<a class="{html.escape(cls)}" href="{html.escape(dest, quote=True)}">{html.escape(label)}</a>'


def dead_html_ctas(doc):
    """Dead CTA findings in generated HTML. Empty list means every CTA is wired."""
    text = str(doc or "")
    bad = []
    for m in _CTA_A.finditer(text):
        attrs = m.group(1)
        hm = _HREF.search(attrs)
        href = hm.group(2).strip() if hm else ""
        if is_dead(href) or href in ("#",):
            bad.append(f"dead CTA href {href!r}")
        elif is_placeholder(href):
            bad.append(f"placeholder CTA href {href!r}")
    if _CTA_DIV.search(text):
        bad.append("inert CTA button (div/span.btn)")
    forms = list(_FORM.finditer(text))
    form_ok = False
    for fm in forms:
        am = re.search(r"""\baction\s*=\s*(['"])(.*?)\1""", fm.group(1), re.I)
        action = am.group(2).strip() if am else ""
        if action and not is_dead(action):
            form_ok = True
        elif not action:
            form_ok = True  # posts to the current page
    for bm in _BUTTON.finditer(text):
        attrs = bm.group(1)
        typ = re.search(r"""\btype\s*=\s*(['"]?)(\w+)\1""", attrs, re.I)
        kind = (typ.group(2) if typ else "submit").lower()
        wired = bool(re.search(r"\b(?:onclick|formaction|form=)", attrs, re.I))
        if kind == "submit" and (form_ok or "<form" in text.lower()):
            continue
        if wired:
            continue
        if kind == "button" and not wired:
            # cookie / UI controls are not CTAs unless they look like one
            if re.search(r"\b(?:btn|cta)\b", attrs, re.I):
                bad.append("unwired CTA <button>")
    if re.search(r"""href\s*=\s*['"]#['"]""", text) and re.search(r"\b(?:btn|cta|offer)\b", text, re.I):
        # allow in-page anchors such as #cta-form / #register / #top
        if re.search(r"""<(?:a)\b[^>]*\b(?:btn|navcta|cta|offer)\b[^>]*href\s*=\s*['"]#['"]|href\s*=\s*['"]#['"][^>]*\b(?:btn|navcta|cta|offer)\b""", text, re.I):
            bad.append('CTA href="#"')
    return bad


def pdf_has_uri(pdf, uri=None):
    raw = pdf if isinstance(pdf, (bytes, bytearray)) else bytes(pdf or b"")
    if b"/URI" not in raw and b"/Annot" not in raw:
        return False
    if uri:
        needle = str(uri).encode("latin-1", "replace")
        return needle in raw or needle.replace(b"(", b"\\(") in raw
    return b"/URI" in raw


def describe(user=None):
    url = workspace_default(user)
    source = "none"
    if clean(booking_link(user)) and url == abs_url(booking_link(user)):
        source = "booking"
    elif checkout_url(user) and url == abs_url(checkout_url(user)):
        source = "checkout"
    elif funnel_url(user):
        source = "funnel"
    return {"url": url, "source": source, "fallback": "#cta-form"}
