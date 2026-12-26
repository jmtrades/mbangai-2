"""Item 10: the words of a Word file. The header and the footer are read too, a soft line break stays a line break, and list items a reply ran
together ("...retainer90-Day...") go back on their own lines."""
import io
import re
import zipfile

MAX_XML = 40 * 1024 * 1024
_FIELD = re.compile(r"<w:instrText\b[^>]*>.*?</w:instrText>", re.S)


def _xml(z, part, room):
    if z.getinfo(part).file_size > room: raise ValueError("That document is too large to read.")   # a zip bomb unpacks to gigabytes
    with z.open(part) as f: return f.read(room + 1)[:room].decode("utf-8", "replace")


def _plain(x):
    x = re.sub(r"<w:(?:br|cr)\b[^>]*/>", "\n", x)   # Shift+Enter in Word: dropping it glued two items together
    x = re.sub(r"<w:tab\b(?![^>]*w:(?:val|pos)=)[^>]*/>", "\t", x)
    return re.sub(r"<[^>]+>", "", re.sub(r"</w:p>", "\n", x))


def read(b, limit=0, cap=MAX_XML):
    """-> (text, ["header" | "footer" parts that could not be read]). A header repeated for every section is shown once."""
    missed, extra = [], {"header": [], "footer": []}
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        body = _plain(_xml(z, "word/document.xml", cap))
        parts = sorted((m[1], int(m[2] or 0), n) for n in z.namelist() if (m := re.fullmatch(r"word/(header|footer)(\d*)\.xml", n)))
        room = cap
        if len(parts) > 60:
            missed.append("header/footer limit")
        for kind, _n, part in parts[:60]:
            try: x = _xml(z, part, room)
            except Exception:
                if kind not in missed: missed.append(kind)
                continue
            room -= len(x)
            text = "\n".join(l.strip() for l in _plain(_FIELD.sub("", x)).splitlines() if l.strip())
            if re.search(r"[^\W\d_]", text) and text not in extra[kind]: extra[kind].append(text)   # a bare page number says nothing
    head, foot = ("".join(f"{k.capitalize()}: {t}\n" for t in extra[k]) for k in ("header", "footer"))
    prefix = head + "\n" if head else ""
    suffix = "\n" + foot if foot else ""
    if limit and len(prefix) + len(body) + len(suffix) > limit:
        missed.append("text limit")
        body = body[:max(0, limit - len(prefix) - len(suffix) - 1)]
    if suffix and not body.endswith("\n"):
        suffix = "\n" + suffix
    text = prefix + body + suffix
    return text[:limit] if limit else text, missed


def missed_note(missed, name=""):
    if any("limit" in part for part in missed):
        return f"Only part of {name or 'that Word file'} was read because it exceeds the reading limit. Split it into smaller files."
    return f"I couldn't read the {' or the '.join(missed)} of {name or 'that Word file'}, only the main text." if missed else ""


# ------------------------------------------------------------------ list items the reply glued together
_LABEL = re.compile(r"[A-Z][\w'&/-]*(?: [\w'&/-]+){0,4}:(?=\s|$)")
_GLUE = re.compile(r"(?<=[a-z\d.!?)%\"\u201d])(?=[A-Z\d\u00a3$\u20ac])")
_MARK = re.compile(r"\s*(?:[-*\u2022]|\d+[.)])\s+")


def _token(line, last=False):
    w = re.sub(r"^\s*(?:[-*\u2022]|\d+[.)])\s+", "", line).split()
    return re.sub(r"[*_`]", "", w[-1 if last else 0]) if w else ""


def quoted(reply, source):
    """Short lines of the reply that are lines of the member's own file, word for word."""
    own = {re.sub(r"\s+", " ", re.sub(r"^\s*(?:[-*\u2022]|\d+[.)])\s+", "", l)).strip().lower() for l in str(source or "").splitlines()}
    said = (re.sub(r"^\s*(?:[-*\u2022]|\d+[.)])\s+", "", l).strip() for l in str(reply or "").splitlines())
    return {l for l in said if 1 < len(l.split()) <= 10 and re.sub(r"\s+", " ", l).lower() in own}


def split_items(reply, source=""):
    """Each item back on its own line. A join is only cut where the file has a line ending with the left word and a line starting with the
    right one, or where the right side is a new label ("...retainerGuarantee: 90 days"). "LinkedIn" and "£1.5M" stay whole."""
    lines = [l for l in str(source or "").splitlines() if l.strip()]
    ends = {_token(l, True).lower() for l in lines} - {""}; starts = {_token(l).lower() for l in lines} - {""}
    out = []
    for line in str(reply or "").split("\n"):
        cuts = []
        for m in _GLUE.finditer(line):
            i = m.start()
            left = re.sub(r"[*_`(\"\u201c]", "", re.search(r"\S*$", line[:i])[0]); right = re.sub(r"[*_`]", "", re.match(r"\S*", line[i:])[0])
            known = left.lower() in ends and right.lower() in starts
            label = re.fullmatch(r"[a-z\d][\w'%,.-]{2,}", left) and not left[-1].isdigit() and _LABEL.match(line[i:])
            if (known or label) and (not cuts or i > cuts[-1]): cuts.append(i)
        if not cuts: out.append(line); continue
        if line.lstrip().startswith("|"):   # a table row stays one row
            for i in reversed(cuts): line = line[:i] + ", " + line[i:]
            out.append(line); continue
        mark = _MARK.match(line); bullet = re.match(r"\s*", line)[0] + "- "
        bits = [line[a:b].strip() for a, b in zip([mark.end() if mark else 0, *cuts], [*cuts, len(line)])]
        out += [(mark[0] if mark and not n else bullet) + b for n, b in enumerate(bits)]
    return "\n".join(out)
