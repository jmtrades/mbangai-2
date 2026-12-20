"""New sites can carry a frozen, portable copy of their own uploaded mark.

Only the authenticated builder sees the kit. The public renderer has no reason to
look up a member, fetch a URL, or resolve a client from the visitor's session.
"""
import base64
import hashlib
import html
import io
import re

_MAX_BYTES = 60 * 1024
_FILENAME = "brand-mark.png"


def _name(value):
    value = re.sub(r"^demo(?:\s+|\s*[:–-]\s*)", "", str(value or "").strip(), flags=re.I)
    return " ".join(value.casefold().split())


def _logo(path):
    from PIL import Image, ImageStat
    with Image.open(path, formats=("PNG", "JPEG")) as source:
        if source.width * source.height > 16_000_000:
            return None
        image = source.convert("RGBA")
    bounds = image.getchannel("A").getbbox()
    if not bounds:
        return None
    image = image.crop(bounds)
    image.info.clear()
    wide = image.width >= 2 * image.height
    image.thumbnail((360, 112), Image.Resampling.LANCZOS)
    tone = ImageStat.Stat(image.convert("L"), image.getchannel("A")).mean[0]
    for limit in (360, 240, 160):
        image.thumbnail((limit, limit // 3), Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        image.save(buf, format="PNG", optimize=True)
        if buf.tell() <= _MAX_BYTES:
            return buf.getvalue(), wide, tone > 150
    return None


def capture(m, directory):
    """Called once when creating a private preview. A missing mark is optional."""
    try:
        from . import brand_kit as kit, member_context
        user = m.get("username")
        if not user or user in (".", "..") or not kit.enabled() or directory.name != m["slug"]:
            return
        subject, client = kit.active_subject(user)
        if member_context.FOR_CLIENT.get() and (not client or subject == "me"):
            return
        profile = kit.get(user, subject)
        aid = profile.get("logo")
        asset = kit.asset(user, aid)
        if not asset or profile.get("subject") != subject or asset.get("subject") != subject:
            return
        if asset.get("source") != "upload" or asset.get("role") != "logo" or asset.get("ext") not in ("png", "jpg"):
            return
        # A separately named brief must never pick up the agency's or a different client's mark.
        brand = _name(m["copy"]["brand"])
        identity = profile.get("name") or client or member_context.profile(user).get("business_name")
        if not brand or brand != _name(identity):
            return
        path = kit.asset_path(user, aid)
        if not path or path.is_symlink():
            return
        logo = _logo(path)
        if not logo:
            return
        data, wide, dark = logo
        with (directory / _FILENAME).open("xb") as output:
            output.write(data)
        m["site_logo"] = dict(brand=brand, wide=wide, dark=dark, digest=hashlib.sha256(data).hexdigest())
    except Exception:
        # A stale kit or damaged file must not block a new draft.
        return


_STYLE = """<style>
nav:has(.site-signature) .wrap{height:auto;min-height:64px;gap:12px;padding-block:8px}
nav:has(.site-signature) .navcta{max-width:52%;overflow-wrap:anywhere;text-align:center;white-space:normal}
.site-signature{display:inline-flex;align-items:center;gap:9px;min-width:0;max-width:100%;overflow-wrap:anywhere;white-space:normal}
.site-signature img.site-symbol{display:block;position:static;object-fit:contain;width:38px;height:38px;max-width:100%;flex:none;box-sizing:border-box;box-shadow:none;background:#fff;padding:4px;border-radius:7px}
.site-signature img.site-wordmark{width:min(134px,34vw);height:42px;padding:4px 7px}
.site-signature img.site-ink{background:#131b27}
.sheet .mast:has(.site-signature)>b,.sheet .ff-logo:has(.site-signature),nav .mark:has(.site-signature){min-width:0;max-width:100%}
@media(max-width:420px){.site-signature{gap:6px;font-size:13px;line-height:1.18}.site-signature img.site-symbol:not(.site-wordmark){width:30px;height:30px}}
</style>"""


def render(m, doc):
    spec = m.get("site_logo")
    if not isinstance(spec, dict) or not re.fullmatch("[a-f0-9]{12}", str(m.get("slug", ""))):
        return doc
    brand = (m.get("copy") or {}).get("brand")
    if not brand or _name(brand) != spec.get("brand") or "site-signature" in doc:
        return doc
    label = html.escape(str(brand))
    for anchor, prefix in (
        ('<div class="mark"><span class="dot"></span>', '<div class="mark">'),
        ('<div class="mast"><b>', '<div class="mast"><b>'),
        ('<a class="ff-logo" href="#start">', '<a class="ff-logo" href="#start">'),
        ('<a class="stamp" href="#start">', '<a class="stamp" href="#start">'),
    ):
        if anchor + label in doc:
            break
    else:
        return doc
    from . import sites
    try:
        directory = sites.root() / m["slug"]
        path = directory / _FILENAME
        if directory.is_symlink() or path.is_symlink() or not path.is_file():
            return doc
        with path.open("rb") as f:
            data = f.read(_MAX_BYTES + 1)
    except OSError:
        return doc
    if len(data) > _MAX_BYTES or not data.startswith(b"\x89PNG\r\n\x1a\n") or hashlib.sha256(data).hexdigest() != spec.get("digest"):
        return doc
    style = "site-symbol" + (" site-ink" if spec.get("dark") else "")
    alt, name = "", f"<span>{label}</span>"
    if spec.get("wide"):
        style += " site-wordmark"
        alt, name = label, ""
    b64 = base64.b64encode(data).decode("ascii")
    logo = f'<span class="site-signature"><img class="{style}" alt="{alt}" src="data:image/png;base64,{b64}">{name}</span>'
    return doc.replace(anchor + label, prefix + logo, 1).replace("</head>", _STYLE + "</head>", 1)
