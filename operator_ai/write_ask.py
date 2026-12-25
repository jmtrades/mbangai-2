"""Is the member asking for something to be written, and how many? In the languages the chat answers in.
"Skriv 3 annonsrubriker" and "write me five hooks" ask for copy. "How do I write a hook?" asks for advice and is not one of them."""
import re

_VERB = (r"(?:write|rewrite|draft|compose|come up with|generate|create|make|give me|skriv(?:[ae]r?)?|formulera|formuler|lage?|laga|skapa?|skab|ge mig|gi meg|giv mig|kirjoita|kirjoittaa|kirjoittamaan|laadi|luo|anna|"
         r"schreibe?n?|formuliere?n?|erstelle?n?|écri(?:s|re|vez)|rédige[rz]?|crée[rz]?|escrib(?:e|ir|eme|irme)|redacta[r]?|crea[r]?|escrev(?:e|er|a)|cri(?:e|ar)|scriv(?:i|ere|imi|ermi)|crea(?:re|mi)?|schrijf|schrijven|maak|"
         r"напиши(?:те)?|написать|составь|اكتب|أكتب|लिख\w*)")
_PIECE = (r"(?:ads?|hooks?|emails?|headlines?|captions?|posts?|openers?|subject lines?|scripts?|texts?|dms?|messages?|reels?|stories|taglines?|titles?|lines|bios?|slogans?|"
          r"\w*rubrik(?:er)?|\w*annons(?:er)?|inlägg|mejl|mail|e-?post(?:er)?|bildtext(?:er)?|ämnesrad(?:er)?|texter|krokar|"
          r"\w*overskrift(?:er)?|\w*annonser?|\w*annoncer?|innlegg|opslag|e-?mails?|emnelinjer?|bil(?:de|led)tekst(?:er)?|tekster|"
          r"\w*otsiko(?:ita|t)|\w*otsikko(?:a)?|\w*mainos(?:ta|ten|tekstiä)?|julkaisua?|sähköposti(?:a)?|kuvateksti(?:ä)?|"
          r"\w*(?:überschrift(?:en)?|schlagzeilen?|anzeigen?|anzeigentexte?|werbetexte?|beiträge?|betreffzeilen?|nachrichten|bildunterschrift(?:en)?)|titres?|textes?|légendes?|objets?|accroches?|annonces?|publicités?|titulares?|títulos?|anuncios?|anúncios?|correos?|publicaciones|ganchos?|textos?|mensajes?|asuntos?|manchetes?|mensagens|postagens|publicações|legendas?|titoli|annunci|inserzioni|testi|messaggi|oggetti|didascalie|\w*koppen|kopteksten|\w*advertenties?|\w*teksten|onderwerpregels?|bijschriften|berichten|"
          r"заголов\w*|объявлени\w*|пост\w*|письм\w*|عناوين|عنوان|إعلانات|إعلان|शीर्षक|विज्ञापन)")
_HOW = re.compile(r"\b(?:how|hur|hvordan|miten|kuinka|wie|comment|cómo|como|come|hoe|why|varför|hvorfor|miksi|warum|pourquoi|waarom|perché|quand|quando|cuándo|wann|wanneer|когда|как|should i|when)\b[^.!?\n]{0,40}$", re.I)
_ASK = re.compile(rf"(?<!\w){_VERB}(?!\w)[^.!?\n]{{0,60}}?(?<!\w){_PIECE}(?!\w)", re.I)
# German and Dutch put the verb last: "Kannst du mir 3 kurze Überschriften schreiben?", "Kun je 3 koppen voor me schrijven?"
_LAST = r"(?:schreiben|formulieren|erstellen|verfassen|entwerfen|texten|machen|geben|schrijven|maken|opstellen|bedenken|geven)"
_ASK_LAST = re.compile(rf"(?<!\w){_PIECE}(?!\w)[^.!?\n]{{0,60}}?(?<!\w)(?P<zu>(?:zu|te)\s+)?{_LAST}(?!\w)", re.I)
_HELP = re.compile(r"\b(?:hilf|helfen|hilfst|unterstütz\w*|help|helpen|helpt|\d{1,2}|zwei|drei|vier|fünf|sechs|sieben|acht|neun|zehn|twee|drie|vijf|zes|zeven|negen|tien)\b", re.I)
_CJK = re.compile(r"(?:写|寫|書いて|作って|써\s*줘|써\s*주세요|작성해)")
_NUM = {"två": 2, "to": 2, "kaksi": 2, "tre": 3, "kolme": 3, "fyra": 4, "fire": 4, "neljä": 4, "fem": 5, "viisi": 5, "sex": 6, "seks": 6, "kuusi": 6, "sju": 7, "syv": 7, "seitsemän": 7,
        "åtta": 8, "åtte": 8, "otte": 8, "kahdeksan": 8, "nio": 9, "ni": 9, "yhdeksän": 9, "tio": 10, "ti": 10, "kymmenen": 10,
        "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "twee": 2, "drie": 3, "vijf": 5, "zes": 6, "zeven": 7, "negen": 9, "tien": 10,
        "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10,
        "due": 2, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "otto": 8, "nove": 9, "dieci": 10, "dois": 2, "duas": 2, "três": 3, "quatro": 4, "sete": 7, "oito": 8, "dez": 10}
# (word as asked, the one kind completeness counts)
_KIND = [(r"\w*(?:rubriker|overskrifter|otsikkoa|otsikoita|überschriften|schlagzeilen|headlines)|titres|titulares|títulos|manchetes|titoli|\w*koppen|kopteksten", "headline"),
         (r"\w*(?:annonser|annoncer|mainosta|mainoksia|anzeigen|anzeigentexte|werbetexte|advertenties|advertentieteksten)|annonces|publicités|anuncios|anúncios|annunci|inserzioni", "ad"),
         (r"(?:inlägg|innlegg|opslag|julkaisua|postauksia|postausta|posts?|beiträge|berichten|publications|publicaciones|publicações|postagens)", "post"),
         (r"(?:mejl|mail|e-?poster|e-?mails?|sähköpostia|correos)", "email"), (r"(?:bildtexter|bildetekster|billedtekster|kuvatekstiä|bildunterschriften|légendes|legendas|didascalie|bijschriften|captions)", "caption"),
         (r"(?:ämnesrader|emnelinjer|emnefelt|aiheriviä|betreffzeilen|objets|asuntos|assuntos|oggetti|onderwerpregels)", "subject line"), (r"(?:hooks?|krokar|kroker|koukkua|accroches|ganchos|ganci)", "hook"),
         (r"(?:texter|tekster|tekstiä|texte|textes|textos|testi|teksten)", "text"), (r"(?:meddelanden|meldinger|beskeder|viestiä|nachrichten|messages|mensajes|mensagens|messaggi)", "message")]
_NVERB = (r"(?:skriv(?:[ae]r?)?|formulera|formuler|lage?|laga|gör(?:a)?|lav|skapa?|skab|ge|gi|giv|behöver|vill\s+ha|trenger|vil\s+ha(?:ve)?|kirjoita|kirjoittaa|kirjoittamaan|laadi|luo|tee|anna|tarvitsen|haluan|"
          r"schreibe?|formuliere?|erstelle?|verfasse?|entwirf|gib|mach|brauche|möchte|will|écri(?:s|re|vez)|rédige[rz]?|crée[rz]?|donne[rz]?|propose[rz]?|besoin\s+de|veux|voudrais|escrib(?:e|ir|eme|irme)|redacta[r]?|crea[r]?|dame|darme|hazme|necesito|quiero|"
          r"escrev(?:e|er|a)|cri(?:e|a|ar)|dá-me|me\s+dê|preciso\s+de|quero|scriv(?:i|ere|imi|ermi)|crea(?:re|mi)|dammi|darmi|voglio|vorrei|schrijf|schrijven|maak|geef|bedenk|wil)")
_COUNT = re.compile(rf"(?<!\w){_NVERB}(?!\w)[^.!?\n]{{0,30}}?(?<!\w)(\d{{1,2}}|{'|'.join(sorted(_NUM, key=len, reverse=True))})\s+(?:[\w'’-]+\s+){{0,3}}?(?:[\w'’]+-)?({'|'.join(k for k, _ in _KIND)})(?!\w)", re.I)
_COUNT_LAST = re.compile(rf"(?<!\w)(\d{{1,2}}|{'|'.join(sorted(_NUM, key=len, reverse=True))})\s+(?:[\w'’-]+\s+){{0,3}}?(?:[\w'’]+-)?({'|'.join(k for k, _ in _KIND)})(?!\w)[^.!?\n]{{0,60}}?(?<!\w){_LAST}(?!\w)", re.I)


def is_writing_request(text):
    t = text or ""
    if _CJK.search(t): return True
    if any(not _HOW.search(t[:m.start()]) for m in _ASK.finditer(t)): return True
    for m in _ASK_LAST.finditer(t):
        head = re.split(r"[.!?\n]", t[:m.start()])[-1]
        if not _HOW.search(t[:m.start()]) and (not m["zu"] or _HELP.search(head)): return True   # "Ich will lernen, Hooks zu schreiben" asks to be taught
    return False


def asked_count(text):
    """(how many, the word they used, the kind) for a request in one of the languages the count is known in besides English, else None."""
    t = text or ""
    m = _COUNT.search(t) or next((x for x in _COUNT_LAST.finditer(t) if not _HOW.search(t[:x.start()])), None)
    if not m: return None
    word = m[2].lower()
    kind = next(k for rx, k in _KIND if re.fullmatch(rx, word, re.I))
    return (_NUM.get(m[1].lower()) or int(m[1]), word, kind)


def count(text):
    """How many pieces they asked for, in English or any language above, else None."""
    from . import completeness
    m = completeness._ASKED_N.search(text or "")
    if m: return completeness._N.get(m[1].lower()) or int(m[1])
    got = asked_count(text)
    return got[0] if got else None


def rule(text):
    """What the writer is told when the message asks for finished copy ('' when it asks for anything else)."""
    if not is_writing_request(text): return ""
    n = count(text)
    return ("\nTHIS MESSAGE ASKS YOU TO WRITE SOMETHING. The answer is the finished copy itself: " + (f"exactly {n}, numbered 1 to {n}, one per line" if n else "the piece they asked for; several pieces are numbered, one per line")
            + ". No framework, no explanation of how such copy is written, no 'Options to test' heading, and never several joined on one line. Writing it needs no source: put it in the answer.")


_LABEL = re.compile(r"^[\s*_#]*(?:options?|alternatives?|variations?)\s+(?:to\s+(?:test|try)|below)\s*:?[\s*_]*", re.I)
_ITEM = re.compile(r"^\s*(?:\d{1,2}[.)]|[-*•])\s+\S")


def deliver(text, asked):
    """Copy they asked for, as a list: a run of exactly N pieces joined by " / " goes one per line, and the pieces kept under our own
    "Options to test" heading are the answer, not a footnote to a lecture. Everything else is left as it is."""
    if not isinstance(text, str) or not text.strip() or not is_writing_request(asked): return text
    n = count(asked)
    if not n or not 2 <= n <= 30: return text
    rows = text.split("\n"); at = next((i for i, l in enumerate(rows) if _LABEL.match(l)), None); out = []
    for i, line in enumerate(rows):
        body = _LABEL.sub("", line) if i == at else line
        parts = [x.strip() for x in re.split(r"\s+[/|]\s+", body)] if "://" not in body else []
        if len(parts) == n and all(1 <= len(x.split()) <= 25 for x in parts):
            lead = ""
            m = re.match(r"^(.{0,120}?:)\s+(.+)$", parts[0])
            if m and i != at: lead, parts[0] = m[1], m[2]
            if lead: out += [lead, ""]
            out += [f"{k}. " + re.sub(r"^\s*(?:\d{1,2}[.)]|[-*•])\s+", "", x if x.count('"') % 2 == 0 else x.replace('"', "")) for k, x in enumerate(parts, 1)]
        else: out.append(body)
    if at is not None:
        tail = "\n".join(out[at:]).strip()
        if sum(bool(_ITEM.match(l)) for l in tail.split("\n")) >= n: return tail
    return "\n".join(out) if out != rows else text


FEWER = {"sv": "Du bad om {want} {word} och här är {have}. Säg till så skriver jag resten ({left}).", "no": "Du ba om {want} {word}, og her er {have}. Si fra, så skriver jeg resten ({left}).",
         "da": "Du bad om {want} {word}, og her er {have}. Sig til, så skriver jeg resten ({left}).", "fi": "Pyysit {want} {word}, ja tässä on {have}. Sano, niin kirjoitan loput ({left}).",
         "de": "Du wolltest {want} {word}, hier sind {have}. Sag Bescheid, dann schreibe ich den Rest ({left}).", "nl": "Je vroeg om {want} {word} en hier zijn er {have}. Zeg het maar, dan schrijf ik de rest ({left}).",
         "fr": "Tu as demandé {want} {word} et en voici {have}. Dis-le-moi et j'écris le reste ({left}).", "es": "Pediste {want} {word} y aquí hay {have}. Dímelo y escribo el resto ({left}).",
         "it": "Hai chiesto {want} {word} e qui ce ne sono {have}. Dimmelo e scrivo il resto ({left}).", "pt": "Pediste {want} {word} e aqui estão {have}. Diz-me e eu escrevo o resto ({left})."}
