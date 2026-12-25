"""Is the member asking for something to be written, and how many? In the languages the chat answers in.
"Skriv 3 annonsrubriker" and "write me five hooks" ask for copy. "How do I write a hook?" asks for advice and is not one of them."""
import re

_VERB = (r"(?:write|rewrite|draft|compose|come up with|generate|create|make|give me|skriv(?:[ae]r?)?|formulera|formuler|lage?|laga|skapa?|skab|ge mig|gi meg|giv mig|kirjoita|kirjoittaa|kirjoittamaan|laadi|luo|anna|"
         r"schreibe?n?|formuliere?n?|erstelle?n?|écri(?:s|re|vez)|rédige[rz]?|crée[rz]?|escrib(?:e|ir|eme|irme)|redacta[r]?|crea[r]?|escrev(?:e|er|a)|cri(?:e|ar)|scriv(?:i|ere|imi)|crea(?:re|mi)?|schrijf|schrijven|maak|"
         r"напиши(?:те)?|написать|составь|اكتب|أكتب|लिख\w*)")
_PIECE = (r"(?:ads?|hooks?|emails?|headlines?|captions?|posts?|openers?|subject lines?|scripts?|texts?|dms?|messages?|reels?|stories|taglines?|titles?|lines|bios?|slogans?|"
          r"\w*rubrik(?:er)?|\w*annons(?:er)?|inlägg|mejl|mail|e-?post(?:er)?|bildtext(?:er)?|ämnesrad(?:er)?|texter|krokar|"
          r"\w*overskrift(?:er)?|\w*annonser?|\w*annoncer?|innlegg|opslag|e-?mails?|emnelinjer?|bil(?:de|led)tekst(?:er)?|tekster|"
          r"\w*otsiko(?:ita|t)|\w*otsikko(?:a)?|\w*mainos(?:ta|ten|tekstiä)?|julkaisua?|sähköposti(?:a)?|kuvateksti(?:ä)?|"
          r"\w*(?:überschrift(?:en)?|schlagzeilen?|anzeigen?|beiträge?|betreffzeilen?)|titres?|accroches?|annonces?|publicités?|titulares?|títulos?|anuncios?|anúncios?|correos?|publicaciones|legendas?|titoli|annunci|didascalie|koppen|kopteksten|advertenties?|berichten|"
          r"заголов\w*|объявлени\w*|пост\w*|письм\w*|عناوين|عنوان|إعلانات|إعلان|शीर्षक|विज्ञापन)")
_HOW = re.compile(r"\b(?:how|hur|hvordan|miten|kuinka|wie|comment|cómo|como|come|hoe|why|varför|hvorfor|miksi|warum|pourquoi|когда|как|should i|when)\b[^.!?\n]{0,40}$", re.I)
_ASK = re.compile(rf"(?<!\w){_VERB}(?!\w)[^.!?\n]{{0,60}}?(?<!\w){_PIECE}(?!\w)", re.I)
_CJK = re.compile(r"(?:写|寫|書いて|作って|써\s*줘|써\s*주세요|작성해)")
_NUM = {"två": 2, "to": 2, "kaksi": 2, "tre": 3, "kolme": 3, "fyra": 4, "fire": 4, "neljä": 4, "fem": 5, "viisi": 5, "sex": 6, "seks": 6, "kuusi": 6, "sju": 7, "syv": 7, "seitsemän": 7,
        "åtta": 8, "åtte": 8, "otte": 8, "kahdeksan": 8, "nio": 9, "ni": 9, "yhdeksän": 9, "tio": 10, "ti": 10, "kymmenen": 10}
# (word as asked, the one kind completeness counts)
_KIND = [(r"\w*(?:rubriker|overskrifter|otsikkoa|otsikoita)", "headline"), (r"\w*(?:annonser|annoncer|mainosta|mainoksia)", "ad"), (r"(?:inlägg|innlegg|opslag|julkaisua|postauksia|postausta)", "post"),
         (r"(?:mejl|mail|e-?poster|e-?mails?|sähköpostia)", "email"), (r"(?:bildtexter|bildetekster|billedtekster|kuvatekstiä)", "caption"), (r"(?:ämnesrader|emnelinjer|emnefelt|aiheriviä)", "subject line"), (r"(?:hooks?|krokar|kroker|koukkua)", "hook"),
         (r"(?:texter|tekster|tekstiä)", "text"), (r"(?:meddelanden|meldinger|beskeder|viestiä)", "message")]
_NVERB = r"(?:skriv(?:[ae]r?)?|formulera|formuler|lage?|laga|gör(?:a)?|lav|skapa?|skab|ge|gi|giv|behöver|vill\s+ha|trenger|vil\s+ha(?:ve)?|kirjoita|kirjoittaa|kirjoittamaan|laadi|luo|tee|anna|tarvitsen|haluan)"
_COUNT = re.compile(rf"(?<!\w){_NVERB}(?!\w)[^.!?\n]{{0,30}}?(?<!\w)(\d{{1,2}}|{'|'.join(sorted(_NUM, key=len, reverse=True))})\s+(?:[\w'’-]+\s+){{0,3}}?({'|'.join(k for k, _ in _KIND)})(?!\w)", re.I)


def is_writing_request(text):
    t = text or ""
    if _CJK.search(t): return True
    return any(not _HOW.search(t[:m.start()]) for m in _ASK.finditer(t))


def asked_count(text):
    """(how many, the word they used, the kind) for a Swedish, Norwegian, Danish or Finnish request, else None."""
    m = _COUNT.search(text or "")
    if not m: return None
    word = m[2].lower()
    kind = next(k for rx, k in _KIND if re.fullmatch(rx, word, re.I))
    return (_NUM.get(m[1].lower()) or int(m[1]), word, kind)


FEWER = {"sv": "Du bad om {want} {word} och här är {have}. Säg till så skriver jag resten ({left}).", "no": "Du ba om {want} {word}, og her er {have}. Si fra, så skriver jeg resten ({left}).",
         "da": "Du bad om {want} {word}, og her er {have}. Sig til, så skriver jeg resten ({left}).", "fi": "Pyysit {want} {word}, ja tässä on {have}. Sano, niin kirjoitan loput ({left})."}
