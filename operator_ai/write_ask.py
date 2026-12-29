"""Is the member asking for something to be written, and how many? In the languages the chat answers in.
"Skriv 3 annonsrubriker" and "write me five hooks" ask for copy. "How do I write a hook?" asks for advice and is not one of them."""
import re

_VERB = (r"(?:write|rewrite|draft|compose|come up with|generate|create|make|give me|skriv(?:[ae]r?)?|formulera|formuler|lage?|laga|skapa?|skab|ge mig|gi meg|giv mig|kirjoita|kirjoittaa|kirjoittamaan|laadi|luo|anna|"
         r"schreibe?n?|formuliere?n?|erstelle?n?|écri(?:s|re|vez)|rédige[rz]?|crée[rz]?|escrib(?:e|ir|eme|irme)|redacta[r]?|crea[r]?|escrev(?:e|er|a)|cri(?:e|ar)|scriv(?:i|ere|imi|er(?:mi|ci))|crea(?:re|mi|rmi|rci)?|schrijf|schrijven|maak|"
         r"escríbe(?:me|nos)|redácta(?:me|nos)|créa(?:me|nos)|dame|donne|propose|gib|geef|dammi|напиши(?:те)?|написать|составь|اكتب|أكتب|लिख\w*)")
_PIECE = (r"(?:ads?|hooks?|emails?|headlines?|captions?|posts?|openers?|subject lines?|scripts?|texts?|dms?|messages?|reels?|stories|taglines?|titles?|lines|bios?|slogans?|"
          r"\w*rubrik(?:er)?|\w*annons(?:er)?|inlägg|mejl|mail|e-?post(?:er)?|bildtext(?:er)?|ämnesrad(?:er)?|texter|krokar|"
          r"\w*overskrift(?:er)?|\w*annonser?|\w*annoncer?|innlegg|opslag|e-?mails?|emnelinjer?|bil(?:de|led)tekst(?:er)?|tekster|"
          r"\w*otsiko(?:ita|t)|\w*otsikko(?:a)?|\w*mainos(?:ta|ten|tekstiä)?|julkaisua?|sähköposti(?:a)?|kuvateksti(?:ä)?|"
          r"\w*(?:überschrift(?:en)?|schlagzeilen?|anzeigen?|beiträge?|betreffzeilen?)|titres?|accroches?|annonces?|publicités?|titulares?|títulos?|anuncios?|anúncios?|correos?|publicaciones|legendas?|titoli|annunci|didascalie|koppen|kopteksten|advertenties?|berichten|"
          r"заголов\w*|объявлени\w*|пост\w*|письм\w*|عناوين|عنوان|إعلانات|إعلان|शीर्षक|विज्ञापन)")
_HOW = re.compile(r"\b(?:how|hur|hvordan|miten|kuinka|wie|comment|cómo|como|come|hoe|why|varför|hvorfor|miksi|warum|pourquoi|когда|как|should i|when)\b[^.!?\n]{0,40}$", re.I)
_ASK = re.compile(rf"(?<!\w){_VERB}(?!\w)[^.!?\n]{{0,60}}?(?<!\w){_PIECE}(?!\w)", re.I)
# the verb comes last: "Kannst du mir 3 Überschriften für einen Coach schreiben?", "Kun je 3 koppen voor mijn advertentie bedenken?"
_LAST = (r"(?:schreiben|formulieren|erstellen|texten|entwerfen|verfassen|geben|liefern|machen|ausdenken|schrijven|bedenken|maken|opstellen|geven|verzinnen)")
_ASK_LAST = re.compile(rf"(?<!\w)(?:\w+-)?{_PIECE}(?!\w)[^.!?\n]{{0,90}}?(?<!\w){_LAST}(?!\w)", re.I)
_CJK = re.compile(r"(?:写|寫|書いて|作って|써\s*줘|써\s*주세요|작성해)")
_NUM = {"två": 2, "to": 2, "kaksi": 2, "tre": 3, "kolme": 3, "fyra": 4, "fire": 4, "neljä": 4, "fem": 5, "viisi": 5, "sex": 6, "seks": 6, "kuusi": 6, "sju": 7, "syv": 7, "seitsemän": 7,
        "åtta": 8, "åtte": 8, "otte": 8, "kahdeksan": 8, "nio": 9, "ni": 9, "yhdeksän": 9, "tio": 10, "ti": 10, "kymmenen": 10,
        "zwei": 2, "drei": 3, "vier": 4, "fünf": 5, "sechs": 6, "sieben": 7, "acht": 8, "neun": 9, "zehn": 10, "twee": 2, "drie": 3, "vijf": 5, "zes": 6, "zeven": 7, "negen": 9, "tien": 10,
        "deux": 2, "trois": 3, "quatre": 4, "cinq": 5, "six": 6, "sept": 7, "huit": 8, "neuf": 9, "dix": 10, "dos": 2, "tres": 3, "cuatro": 4, "cinco": 5, "seis": 6, "siete": 7, "ocho": 8, "nueve": 9, "diez": 10,
        "due": 2, "quattro": 4, "cinque": 5, "sei": 6, "sette": 7, "nove": 9, "dieci": 10, "dois": 2, "duas": 2, "três": 3, "quatro": 4, "sete": 7, "oito": 8, "dez": 10}
# (word as asked, the one kind completeness counts)
_KIND = [(r"\w*(?:rubriker|overskrifter|otsikkoa|otsikoita)", "headline"), (r"\w*(?:annonser|annoncer|mainosta|mainoksia)", "ad"), (r"(?:inlägg|innlegg|opslag|julkaisua|postauksia|postausta)", "post"),
         (r"(?:mejl|mail|e-?poster|e-?mails?|sähköpostia)", "email"), (r"(?:bildtexter|bildetekster|billedtekster|kuvatekstiä)", "caption"), (r"(?:ämnesrader|emnelinjer|emnefelt|aiheriviä)", "subject line"), (r"(?:hooks?|krokar|kroker|koukkua)", "hook"),
         (r"(?:texter|tekster|tekstiä)", "text"), (r"(?:meddelanden|meldinger|beskeder|viestiä)", "message"),
         (r"\w*(?:bildunterschriften)|légendes|leyendas|didascalie|legendas|bijschriften", "caption"), (r"\w*(?:betreffzeilen)|(?:lignes\s+d['’])?objets?|asuntos|oggetti|assuntos|onderwerpregels", "subject line"),
         (r"\w*(?:überschriften|schlagzeilen)|titres|titulares|títulos|titoli|koppen|kopteksten|manchetes|headlines", "headline"),
         (r"\w*(?:aufhänger)|accroches|ganchos|ganci|openingszinnen|haken", "hook"), (r"\w*(?:anzeigen)|annonces|publicités|anuncios|anúncios|annunci|inserzioni|advertenties", "ad"),
         (r"beiträge|publications|publicaciones|publicações|berichten|posts?", "post"), (r"courriels|correos(?:\s+electrónicos)?", "email"), (r"\w*(?:werbetexte)|texte|textes|textos|testi|teksten", "text"),
         (r"nachrichten|messages|mensajes|messaggi|mensagens", "message"), (r"slogans?|slagzinnen", "slogan")]
_NVERB = (r"(?:skriv(?:[ae]r?)?|formulera|formuler|lage?|laga|gör(?:a)?|lav|skapa?|skab|ge|gi|giv|behöver|vill\s+ha|trenger|vil\s+ha(?:ve)?|kirjoita|kirjoittaa|kirjoittamaan|laadi|luo|tee|anna|tarvitsen|haluan|"
          r"schreibe?n?|formuliere?n?|erstelle?n?|gib|brauche|möchte|hätte\s+gern|écri(?:s|re|vez)|rédige[rz]?|crée[rz]?|donne[rz]?|propose[rz]?|trouve[rz]?|fais|faire|faites|(?:j['’]ai\s+)?besoin\s+de|(?:je\s+)?veux|il\s+me\s+faut|"
          r"escrib(?:e|ir|eme|irme)|escríbeme|redacta[r]?|crea[r]?|créame|da(?:me|rme)|haz(?:me)?|necesito|quiero|escrev(?:e|er|a)|cri(?:e|ar)|dá-me|dar(?:-me)?|me\s+dê|faz(?:er|e|es|-me)?|faça|preciso\s+de|quero|"
          r"scriv(?:i|ere|imi|er(?:mi|ci))|crea(?:re|mi|rmi|rci)|dammi|darmi|fammi|farmi|voglio|(?:ho\s+)?bisogno\s+di|mi\s+servono|schrijf|schrijven|maak|maken|geef|geven|bedenk(?:en)?|(?:ik\s+)?(?:wil|heb))")
_LINK = "par|avec|pour|dans|sur|mit|für|durch|auf|aus|con|per|por|para|sobre|su|da|met|voor|via|door|op|med|för|från|på|til|till|genom|fra"   # "3 clients par mes annonces" asks for clients
_MANY = rf"(?<!\w)(\d{{1,2}}|{'|'.join(sorted(_NUM, key=len, reverse=True))})\s+(?:(?!(?:{_LINK})\s)[\w'’-]+\s+){{0,3}}?(?:\w+-)*({'|'.join(k for k, _ in _KIND)})(?!\w)"
_COUNT = re.compile(rf"(?<!\w){_NVERB}(?!\w)[^.!?\n]{{0,30}}?{_MANY}", re.I)
_COUNT_LAST = re.compile(rf"{_MANY}[^.!?\n]{{0,90}}?(?<!\w){_LAST}(?!\w)", re.I)


def is_writing_request(text):
    t = text or ""
    if _CJK.search(t): return True
    return any(not _HOW.search(t[:m.start()]) for rx in (_ASK, _ASK_LAST) for m in rx.finditer(t))


def asked_count(text):
    """(how many, the word they used, the kind) for a request in a language other than English (completeness reads those), else None."""
    t = text or ""
    m = next((m for rx in (_COUNT, _COUNT_LAST) for m in rx.finditer(t) if not _HOW.search(t[:m.start()])), None)
    if not m: return None
    word = m[2].lower()
    kind = next(k for rx, k in _KIND if re.fullmatch(rx, word, re.I))
    return (_NUM.get(m[1].lower()) or int(m[1]), word, kind)


FEWER = {"sv": "Du bad om {want} {word} och här är {have}. Säg till så skriver jag resten ({left}).", "no": "Du ba om {want} {word}, og her er {have}. Si fra, så skriver jeg resten ({left}).",
         "da": "Du bad om {want} {word}, og her er {have}. Sig til, så skriver jeg resten ({left}).", "fi": "Pyysit {want} {word}, ja tässä on {have}. Sano, niin kirjoitan loput ({left}).",
         "de": "Du wolltest {want} {word}, hier sind {have}. Sag Bescheid, dann schreibe ich den Rest ({left}).", "fr": "Tu en voulais {want} et en voici {have}. Dis-le-moi et j'écris le reste ({left}).",
         "es": "Pediste {want} {word} y aquí hay {have}. Dímelo y escribo el resto ({left}).", "it": "Ne volevi {want} e qui ce ne sono {have}. Dimmelo e scrivo il resto ({left}).",
         "nl": "Je vroeg om {want} {word} en dit zijn er {have}. Zeg het maar, dan schrijf ik de rest ({left}).", "pt": "Pediste {want} {word} e aqui estão {have}. Diz-me e escrevo o resto ({left})."}


SHORT = ("headline", "hook", "caption", "subject line", "slogan")
_ITEM = re.compile(r"^\s*(?:\*\*)?(?:(?P<n>\d{1,2})[.)]|[-*•])(?:\*\*)?\s+(?P<x>\S.*)$")
_QUOTED = re.compile(r"[\"“”«„]([^\"“”«»„\n]{4,160})[\"”“»]")


def short_ask(text):
    """asked_count() when the pieces are one line each (hooks, headlines, captions), else None: the reply is those lines and nothing else."""
    from .short_advice import REQUEST
    if not text: return None
    pieces = re.search(r"(?i)\b(?:écris|ecris|donne|propose|rédige|escríbeme|escribe|dame|schreibe?|gib)(?:[- ]moi| mir)?\s+(10|[1-9])\s+(?:\w+ ){0,2}(accroches?|ganchos?|hooks?)\b",text)
    if pieces: return int(pieces[1]), pieces[2], "hook"
    cold = REQUEST.search(text)
    if cold and ("cold" in cold[2].casefold() or cold[3].lower()=="hooks") and not re.search(r"(?i)playbook|sequence", text):
        return int(cold[1]), cold[3], "opener" if cold[3].lower()=="openers" else cold[3][:-1]
    n = asked_count(text)
    return n if n and n[2] in SHORT and 1 <= n[0] <= 20 else None


def _runs(text):
    runs, cur = [], []
    for line in text.split("\n"):
        m = _ITEM.match(line)
        if m:
            if cur and m["n"] == "1": runs.append(cur); cur = []
            cur.append(m["x"].strip())
        elif line.strip() and cur: runs.append(cur); cur = []
    if cur: runs.append(cur)
    for line in text.split("\n"):   # "Alternativ att testa: "A" / "B" / "C"": the pieces on one line
        got = _QUOTED.findall(line) if line.count(" / ") else []
        if len(got) < 2 and line.count(" / "): got = [x.strip(" *_") for x in re.sub(r"^[^:/\n]{0,60}:\s*", "", line.strip()).split(" / ")]
        if len(got) >= 2 and all(4 <= len(x) <= 160 for x in got): runs.append(got)
    return runs


def only_pieces(text, asked):
    """`text` cut down to the one-line pieces they asked for, numbered, one per line. Unchanged when it does not hold that many."""
    want = short_ask(asked)
    if not want or not isinstance(text, str): return text
    n = want[0]; runs = [r for r in _runs(text) if len(r) >= n and sum(len(x) for x in r) / len(r) <= 160]
    if not runs: return text
    best = max(enumerate(runs), key=lambda ir: (len(ir[1]) == n, ir[0]))[1][:n]
    clean = lambda x: re.sub(r"^(?:\*\*)?(?:hook|headline|rubrik|accroche|titre|überschrift|gancho|titular|titolo|kop)\s*\d*\s*:\s*(?:\*\*)?\s*", "", x, flags=re.I).strip()
    return "\n".join(f"{i}. {clean(x)}" for i, x in enumerate(best, 1))


def brief(text):
    """What the writer is told when the member asked for one-line pieces: the pieces themselves, in their number."""
    want = short_ask(text)
    return f"\n(They want the finished pieces, not advice on writing them. Write exactly {want[0]}, as a numbered list with one per line, and nothing before or after the list.)" if want else ""
