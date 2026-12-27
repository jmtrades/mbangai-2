"""Answers "what is on slide 110?" from the file itself. The pages a message names are put in front of the writer, and a page the reply still
leaves out is added from the file: its first line, word for word. Nothing here is written by a model and nothing is guessed."""
import re

_WORDS = (r"slides?|pages?|sidorna|sidor|sidan|sida|sliden|slidene|sidene|sidener|sider|siden|side|sivuilla|sivuilta|sivulla|sivulta|sivut|sivun|sivu|dioilla|diat|dia|páginas?|paginas?|pagine|pagina's|seiten|seite|folien|folie|"
          r"diapositivas?|diapositives?|diapositive")
_SMALL = {"one": 1, "two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10}
_NUM = r"(?:\d{1,4}|" + "|".join(_SMALL) + r")"
_TO = r"(?:-|–|—|to|through|thru|till|til|bis|al?|à|tot)"
_AND = r"(?:,\s*(?:and|och|og|ja|y|e|und|et|en)|,|&|and|och|og|ja|y|e|und|et|en|or|eller|tai|oder|ou|o)"
_LIST = rf"{_NUM}(?:\s*{_TO}\s*{_NUM})?(?!\w)"
_NAMED = re.compile(rf"(?<!\w)({_WORDS})\s*(?:#|no\.?|nr\.?|number|nummer)?\s*({_LIST}(?:\s*{_AND}\s*(?:(?:{_WORDS})\s*)?{_LIST})*)", re.I)
_NTH = re.compile(rf"(?<!\w)(\d{{1,4}})\s*(?:st|nd|rd|th|\.|:a|:e)\s+({_WORDS})(?!\w)", re.I)
_FIRST = r"first|första|første|ensimmäi\w+|primer[ao]s?|primeir[ao]s?|erste[nr]?|premi[eè]re?s?|prim[aeio]|eerste"
_LAST = r"last|final|sista|siste|sidste|viimei\w+|últim[ao]s?|ultim[aeio]|letzte[nr]?|derni[eè]re?s?|laatste"
_ENDS = re.compile(rf"(?<!\w)(?:({_FIRST})|({_LAST}))\s+(?:({_NUM})\s+)?({_WORDS})(?!\w)", re.I)
_ENDS_AFTER = re.compile(rf"(?<!\w)(página|diapositiva|page|diapositive|pagina)\s+(?:(primera|première|prima)|(última|dernière|ultima))(?!\w)", re.I)
_ELSEWHERE = re.compile(r"^\s*(?:of|on|in|på|bei|en|sur|su|op)\s+(?:google|bing|the (?:search|results|serps?)|search)\b", re.I)
_WRITE = re.compile(r"(?<!\w)(?:re-?write|write|re-?design|design|make|create|build|improve|fix|change|edit|add|remove|delete|replace|translate|turn|use|skriv\w*|ändra|gör|endre|lag|ændr\w*|kirjoita|muuta|escribe|reescribe|cambia|schreib\w*|ändere|réécris|écris|change[rz]?|riscrivi|herschrijf)(?!\w)", re.I)
_MARK = re.compile(rf"(?im)^[ \t]*\W{{0,3}}(?:{_WORDS})[ \t]+(\d{{1,4}})[ \t]*(?:of|av|af|von|de|di|van|sur|/)[ \t]*(\d{{1,4}})\b")
_NO = re.compile(r"\b(?:couldn['’]?t|could not|can['’]?t|cannot|unable|don['’]?t (?:have|see)|do not (?:have|see)|isn['’]?t (?:in|included|visible)|not (?:in|included|visible|provided)|no text|wasn['’]?t)\b", re.I)
MOST = 15   # more than this is a summary of a section, not a list of slides
SAY = {   # (past the end of the file, past the part that was read, nothing to read on it). {w}: the word they used
    "en": ("{w} {n} isn't in the file: it has {total} {ws}.", "{w} {n} is past the part I could read ({got} of {total}).", "{w} {n}: no text I could read on it. It may be an image."),
    "sv": ("{w} {n} finns inte i filen: den har {total} {ws}.", "{w} {n} ligger efter den del jag kunde läsa ({got} av {total}).", "{w} {n}: ingen text jag kunde läsa. Det kan vara en bild."),
    "no": ("{w} {n} finnes ikke i filen: den har {total} {ws}.", "{w} {n} ligger etter den delen jeg kunne lese ({got} av {total}).", "{w} {n}: ingen tekst jeg kunne lese. Det kan være et bilde."),
    "da": ("{w} {n} findes ikke i filen: den har {total} {ws}.", "{w} {n} ligger efter den del, jeg kunne læse ({got} af {total}).", "{w} {n}: ingen tekst, jeg kunne læse. Det kan være et billede."),
    "fi": ("{w} {n} ei ole tiedostossa: siinä on {total} {ws}.", "{w} {n} on sen osan jälkeen, jonka pystyin lukemaan ({got}/{total}).", "{w} {n}: en löytänyt luettavaa tekstiä. Se voi olla kuva."),
    "es": ("{w} {n} no está en el archivo: tiene {total} {ws}.", "{w} {n} queda después de la parte que pude leer ({got} de {total}).", "{w} {n}: sin texto que pudiera leer. Puede ser una imagen."),
    "fr": ("{w} {n} n'est pas dans le fichier : il a {total} {ws}.", "{w} {n} est après la partie que j'ai pu lire ({got} sur {total}).", "{w} {n} : aucun texte lisible. C'est peut-être une image."),
    "de": ("{w} {n} gibt es in der Datei nicht: Sie hat {total} {ws}.", "{w} {n} liegt hinter dem Teil, den ich lesen konnte ({got} von {total}).", "{w} {n}: kein lesbarer Text. Es ist vielleicht ein Bild."),
    "pt": ("{w} {n} não está no ficheiro: tem {total} {ws}.", "{w} {n} fica depois da parte que consegui ler ({got} de {total}).", "{w} {n}: sem texto que eu conseguisse ler. Pode ser uma imagem."),
    "it": ("{w} {n} non è nel file: ha {total} {ws}.", "{w} {n} è oltre la parte che ho potuto leggere ({got} di {total}).", "{w} {n}: nessun testo leggibile. Forse è un'immagine."),
    "nl": ("{w} {n} staat niet in het bestand: het heeft {total} {ws}.", "{w} {n} komt na het deel dat ik kon lezen ({got} van {total}).", "{w} {n}: geen tekst die ik kon lezen. Het is misschien een afbeelding.")}
_ONE = [("slide", r"slid", "slides"), ("page", r"pages?$", "pages"), ("sida", r"sid(?:a|an|or|orna)$", "sidor"), ("side", r"side", "sider"), ("sivu", r"sivu", "sivua"), ("dia", r"dia(?:t|oilla)?$|dio", "diaa"), ("página", r"página", "páginas"),
        ("pagina", r"pagin", "pagine"), ("Seite", r"seite", "Seiten"), ("Folie", r"folie", "Folien"), ("diapositiva", r"diapositiva", "diapositivas"), ("diapositive", r"diapositive", "diapositives")]


def _word(w, lang="en"):
    one, _, many = next((x for x in _ONE if re.match(x[1], w.lower())), _ONE[0])
    if one == "pagina" and lang == "nl": many = "pagina's"
    return one[:1].upper() + one[1:], many


def _n(x): return _SMALL.get(x.lower()) or int(x)


def asked(text, total=0):
    """(the word they used, the page numbers in the order they asked, no repeats). ('', []) when the message names none."""
    t, hits = text or "", []
    for m in _NAMED.finditer(t):
        if _ELSEWHERE.match(t[m.end():]): continue
        got = []
        for a in re.finditer(rf"({_NUM})(?:\s*{_TO}\s*({_NUM}))?(?!\w)", m[2], re.I):
            lo, hi = _n(a[1]), _n(a[2]) if a[2] else _n(a[1])
            got += range(lo, min(hi, lo + 400) + 1) if hi >= lo else [lo, hi]
        hits.append((m.start(), m[1], got))
    for m in _NTH.finditer(t): hits.append((m.start(), m[2], [int(m[1])]))
    for m in _ENDS.finditer(t):
        k = _n(m[3]) if m[3] else 1
        if m[1]: hits.append((m.start(), m[4], list(range(1, k + 1))))
        elif total: hits.append((m.start(), m[4], list(range(max(1, total - k + 1), total + 1))))
    for m in _ENDS_AFTER.finditer(t):
        if m[2] or total: hits.append((m.start(), m[1], [1 if m[2] else total]))
    hits.sort(key=lambda h: h[0])
    return (hits[0][1] if hits else ""), [n for n in dict.fromkeys(x for h in hits for x in h[2]) if n > 0]


def split(full):
    """({page number: its text}, how many pages the file has): the pages kept at upload, else form feeds, else the file's own "Slide 3 of 40" lines."""
    full = full or {}; text = str(full.get("text") or ""); total = int(full.get("pages_total") or 0)
    pages = [str(p) for p in full.get("pages") or []]
    if not pages and "\f" in text: pages = text.rstrip("\f").split("\f")
    if pages: return dict(enumerate(pages, 1)), max(total, len(pages))
    marks = list(_MARK.finditer(text))
    if len(marks) < 2: return {}, total
    out = {}
    for m, nxt in zip(marks, [*marks[1:], None]): out.setdefault(int(m[1]), text[m.start():nxt.start() if nxt else len(text)].strip())
    return out, max(total, *(int(m[2]) for m in marks))


def _file(turn):
    from . import uploads
    who = (getattr(turn, "user", None) or {}).get("username") or ""
    for a in getattr(turn, "atts", None) or []:
        try: full = uploads.load(a.get("owner") or who, a.get("id") or "") or {}
        except (OSError, ValueError, TypeError): continue
        pages, total = split(full)
        if pages: return pages, total
    return {}, 0


def _raw(turn): return str(getattr(turn, "raw_text", None) or getattr(turn, "user_text", None) or "").split("\n\n[Attached ", 1)[0]


def _clean(page):
    from . import untrusted
    return untrusted.strip_directives(page or "").strip()


def block(turn, limit=24000):
    """The asked-for pages, whole, labelled the way the rest of the file is. '' when none is named."""
    pages, total = _file(turn)
    _, ns = asked(_raw(turn), total) if pages else ("", [])
    out = ""
    for n in ns:
        if n not in pages: continue
        piece = f"[Slide {n}]\n{_clean(pages[n]) or '(no text on it)'}\n\n"
        if len(out) + len(piece) > limit: break
        out += piece
    return out.strip()


def _first_line(page):
    for line in _clean(page).split("\n"):
        line = re.sub(r"\s+", " ", _MARK.sub("", line)).strip(" -–—:|•\t")
        if re.search(r"[^\W\d_]{2}", line): return line[:240]
    return ""


def complete(text, turn):
    """The reply, with a line from the file for each page they asked about that it does not cover."""
    from . import translate
    pages, total = _file(turn)
    if not pages or not text: return text
    raw = _raw(turn); word, ns = asked(raw, total)
    if not ns or len(ns) > MOST or _WRITE.search(raw): return text
    lang = translate.detect(text); one, many = _word(word, lang); say = SAY.get(lang) or SAY["en"]
    def names(n): return re.compile(rf"(?<!\w)(?:{_WORDS})\W{{0,4}}{n}(?!\w)|^\W*{n}\s*[:.)–-]\s*\S|(?:\band|&|,|och|og|ja|y|und|et|en)\s+{n}\b(?=[^\n]{{0,6}}:)", re.I | re.M)
    keep = []
    for line in text.split("\n"):   # "I can't see slide 110" is wrong when the file has it
        parts = re.split(r"(?<=[.!?])\s+", line)
        good = [s for s in parts if not (_NO.search(s) and any(names(n).search(s) and _first_line(pages.get(n)) for n in ns))]
        if len(good) == len(parts) or good: keep.append(" ".join(good) if len(good) != len(parts) else line)
    text = re.sub(r"\n{3,}", "\n\n", "\n".join(keep)).strip()
    def whole(line):   # our own claims filter cuts "guarantee" out of a line that reports the file ("Slide 110: 16-Week Coaching"): the file's words go back
        for n in ns:
            m = re.match(rf"^(\W*(?:{_WORDS})\W{{0,4}}{n}\W{{1,6}})(\S.*)$", line, re.I); real = _first_line(pages.get(n)) if m else ""
            if not real: continue
            said, full = re.findall(r"[\w'’-]+", m[2].lower()), re.findall(r"[\w'’-]+", real.lower())
            left = iter(full)
            if len(full) > len(said) >= max(2, len(full) // 2) and all(w in left for w in said): return m[1] + real
        return line
    text = "\n".join(map(whole, text.split("\n")))
    more, gone = [], []
    for n in ns:
        if n > total:
            if not (names(n).search(text) and str(total) in text): gone.append(n)
            continue
        if names(n).search(text): continue
        line = _first_line(pages.get(n))
        more.append(f"{one} {n}: {line}" if line else (say[2] if n in pages else say[1]).format(w=one, n=n, got=len(pages), total=total))
    if gone: more.append(say[0].format(w=one, n=", ".join(map(str, gone[:6])), total=total, ws=many))
    return (text + "\n\n" + "\n".join(more)).strip() if more else text
