"""t980u: the chat answers in the language the member wrote in. A Spanish message gets a Spanish reply; an English one is untouched.
Only the reply text is translated (never a card, link, number or price: if any of those would change, the English original is kept).
A member who says "in English" gets English. Copy for a page or file follows what they asked for, so only the chat text moves here."""
import re
from . import translate

EXPLICIT_EN = re.compile(r"\b(?:in|into|auf|en|em)\s+(?:english|inglés|ingles|inglês|englisch|anglais)\b|\bwrite\s+it\s+in\s+english\b", re.I)
_URL = re.compile(r"https?://[^\s)\]>]+|#/[\w/?=&.-]+")
_NUM = re.compile(r"[$£€]?\d[\d.,]*%?")
# B2: "do you understand Swedish?", "svara på svenska", "answer me in French from now on": the language of this chat until they ask for another
_NAMED = {"en": "english|inglés|inglês|englisch|anglais|inglese|engels|engelska|engelsk|englanti|englantia|englanniksi", "sv": "swedish|svenska", "no": "norwegian|norsk", "da": "danish|dansk", "fi": "finnish|suomi|suomea|suomeksi",
          "de": "german|deutsch", "fr": "french|français|francais", "es": "spanish|español|espanol", "pt": "portuguese|português|portugues", "it": "italian|italiano", "nl": "dutch|nederlands",
          "ar": "arabic|العربية|عربي", "ru": "russian|русский|по-русски|русском", "zh": "chinese|mandarin|中文", "ja": "japanese|日本語", "ko": "korean|한국어", "hi": "hindi|हिन्दी|हिंदी"}
_ANY = "(?P<l>" + "|".join(v for v in _NAMED.values()) + ")"
_KNOW = (r"(?:do\s+you\s+(?:understand|speak|know|read|write)|can\s+you\s+(?:understand|speak|write|read|answer|reply|talk)(?:\s+(?:to\s+me|me|back))?(?:\s+in)?|fattar\s+du|förstår\s+du|pratar\s+du|talar\s+du|kan\s+du|"
         r"forstår\s+du|snakker\s+du|taler\s+du|skjønner\s+du|puhutko|ymmärrätkö|osaatko|sprichst\s+du|verstehst\s+du|kannst\s+du|parles[- ]tu|tu\s+parles|comprends[- ]tu|hablas|entiendes|falas?|você\s+fala|entendes?|"
         r"parli|capisci|spreek\s+je|begrijp\s+je|知道|你会说|会说|говоришь|говорите|понимаешь|هل\s+تتحدث|هل\s+تفهم)")
_ASK_KNOW = re.compile(rf"^\W*(?:(?:hi|hey|hello|hej|hei|hallo|hola|bonjour|ciao|and|but|so)\W+)?{_KNOW}\s*(?:the\s+)?{_ANY}(?:\s+(?:language|too|as\s+well|också|også|auch|también|aussi|please))?\W*$|^\W*{_ANY.replace('?P<l>', '?P<m>')}\s*(?:できますか|わかりますか|할\s*수|할\s*줄|बोलते|समझते).*$", re.I)
_ASK_USE = re.compile(rf"\b(?:(?:answer|reply|respond|talk|speak|chat|write\s+back|continue)(?:\s+(?:to\s+me|me|with\s+me|back))?\s+(?:only\s+)?in|(?:svara|prata|skriv\s+till\s+mig)(?:\s+mig)?\s+på|(?:svar|snakk)(?:\s+meg|\s+mig)?\s+på|"
                      rf"(?:antworte|sprich)(?:\s+mir)?\s+(?:bitte\s+)?(?:auf|in)|(?:réponds|parle)(?:[- ]moi)?\s+en|(?:responde|respóndeme|háblame|habla|contesta)\s+(?:me\s+)?(?:en|em)|(?:rispondi|rispondimi|parla)\s+in|(?:antwoord|praat)(?:\s+me)?\s+in\s+het|vastaa)"
                      rf"\s+(?:the\s+)?{_ANY}(?!\w)(?!\s+(?:ads?|copy|emails?|posts?|version))", re.I)
YES = {"en": "Yes. Write in English and I'll answer in English. What are you working on?", "sv": "Ja, jag förstår svenska. Skriv på svenska så svarar jag på svenska. Vad jobbar du med?",
       "no": "Ja, jeg forstår norsk. Skriv på norsk, så svarer jeg på norsk. Hva jobber du med?", "da": "Ja, jeg forstår dansk. Skriv på dansk, så svarer jeg på dansk. Hvad arbejder du med?",
       "fi": "Kyllä, ymmärrän suomea. Kirjoita suomeksi, niin vastaan suomeksi. Minkä parissa työskentelet?", "de": "Ja, ich verstehe Deutsch. Schreib auf Deutsch, dann antworte ich auf Deutsch. Woran arbeitest du?",
       "fr": "Oui, je comprends le français. Écris en français et je te réponds en français. Sur quoi travailles-tu ?", "es": "Sí, entiendo español. Escribe en español y te respondo en español. ¿En qué estás trabajando?",
       "pt": "Sim, entendo português. Escreve em português e eu respondo em português. Em que estás a trabalhar?", "it": "Sì, capisco l'italiano. Scrivi in italiano e ti rispondo in italiano. A cosa stai lavorando?",
       "nl": "Ja, ik begrijp Nederlands. Schrijf in het Nederlands, dan antwoord ik in het Nederlands. Waar werk je aan?", "ar": "نعم، أفهم العربية. اكتب بالعربية وسأجيبك بالعربية. على ماذا تعمل؟",
       "ru": "Да, я понимаю по-русски. Пиши по-русски, и я отвечу по-русски. Над чем ты работаешь?", "zh": "可以，我懂中文。用中文写，我就用中文回答。你在做什么？", "ja": "はい、日本語がわかります。日本語で書いていただければ、日本語でお答えします。何に取り組んでいますか？",
       "ko": "네, 한국어를 이해합니다. 한국어로 쓰시면 한국어로 답하겠습니다. 어떤 일을 하고 계신가요?", "hi": "हाँ, मुझे हिंदी आती है। हिंदी में लिखें और जवाब हिंदी में मिलेगा। अभी किस पर काम चल रहा है?"}
MAX_CHARS, CHUNK = 7200, 1800


def _chunks(text):
    out, cur = [], ""
    for para in re.split(r"(\n\s*\n)", text):
        if len(cur) + len(para) > CHUNK and cur: out.append(cur); cur = ""
        cur += para
    if cur: out.append(cur)
    return out


def _same_facts(a, b):
    """Links and every number (prices, credits, dates) must survive the translation exactly."""
    ua, ub = sorted(_URL.findall(a)), sorted(_URL.findall(b))
    na, nb = sorted(_NUM.findall(_URL.sub(" ", a))), sorted(_NUM.findall(_URL.sub(" ", b)))
    return ua == ub and na == nb


def named(word):
    w = (word or "").lower()
    return next((k for k, v in _NAMED.items() if w in v.split("|")), None)


def asked(user_text):
    """The language this message asks the chat to be in: "do you understand X?" or "answer me in X". None when it asks for none."""
    t = (user_text or "").strip()[:2000]
    m = _ASK_KNOW.match(t)
    if m: return named(m["l"] or m["m"])
    m = _ASK_USE.search(t)
    return named(m["l"]) if m else None


def greeting(user_text):
    """The whole answer to "do you understand X?": yes, in X, and nothing assumed about their business. '' for any other message."""
    t = (user_text or "").strip()
    return YES.get(asked(t), "") if _ASK_KNOW.match(t) else ""


def of_thread(earlier):
    """The language of the chat so far, from the member's own messages, newest first. (language, was it asked for)"""
    seen = None
    for t in earlier or ():
        a = asked(t)
        if a: return a, True
        seen = seen or translate.guess(t)
    return seen, False


def target(user_text, earlier=(), preference=None):
    """The language code to answer in, or 'en' when the reply should stay English. A message too short to tell keeps the chat's language."""
    t = (user_text or "").strip()
    here = asked(t)
    if here: return here
    if EXPLICIT_EN.search(t): return "en"
    said, sticky = of_thread(earlier)
    if sticky: return said
    if preference in translate.NAMES: return preference
    return (translate.guess(t) if len(t) >= 8 else None) or said or "en"


# ---- v7 item 8b: a reply whose hooks are German and whose opening and closing lines are English is not a German reply ----
# The stock lines our own voice puts round an answer, in every language written here, so they never depend on a translation being available.
_FRAME_LANGS = ("sv", "no", "da", "fi", "de", "nl", "fr", "es", "it", "pt")
_FRAME = (
    (r"listen(?:\s+up)?", ("Lyssna", "H\u00f8r her", "H\u00f8r her", "Kuuntele", "H\u00f6r zu", "Luister", "\u00c9coute", "Escucha", "Ascolta", "Ouve")),
    (r"look", ("Titta", "Se her", "Se her", "Katso", "Schau", "Kijk", "Regarde", "Mira", "Guarda", "Olha")),
    (r"okay,?\s+so|ok,?\s+so", ("Okej", "Ok", "Okay", "Okei", "Okay", "Ok\u00e9", "Ok", "Vale", "Ok", "Ok")),
    (r"simple(?:\s+as\s+that)?", ("Enkelt", "Enkelt", "Enkelt", "Yksinkertaista", "Ganz einfach", "Simpel", "Simple", "Simple", "Semplice", "Simples")),
    (r"honestly", ("\u00c4rligt talat", "\u00c6rlig talt", "\u00c6rligt talt", "Rehellisesti", "Ehrlich gesagt", "Eerlijk gezegd", "Honn\u00eatement", "Sinceramente", "Onestamente", "Sinceramente")),
    (r"your\s+move\s+today|do\s+this\s+today|first\s+move", ("G\u00f6r det h\u00e4r i dag", "Gj\u00f8r dette i dag", "G\u00f8r dette i dag", "Tee t\u00e4m\u00e4 t\u00e4n\u00e4\u00e4n", "Dein Schritt heute", "Jouw stap vandaag", "\u00c0 faire aujourd'hui", "Tu paso de hoy", "Il tuo passo di oggi", "O teu passo de hoje")),
    (r"your\s+next\s+step", ("Ditt n\u00e4sta steg", "Ditt neste steg", "Dit n\u00e6ste skridt", "Seuraava askeleesi", "Dein n\u00e4chster Schritt", "Jouw volgende stap", "Ta prochaine \u00e9tape", "Tu siguiente paso", "Il tuo prossimo passo", "O teu pr\u00f3ximo passo")),
    (r"let['\u2019]?s\s+go", ("Nu k\u00f6r vi", "Da kj\u00f8rer vi", "S\u00e5 k\u00f8rer vi", "Nyt menn\u00e4\u00e4n", "Los geht's", "Aan de slag", "C'est parti", "Vamos", "Andiamo", "Vamos")),
    (r"that['\u2019]?s\s+it|that['\u2019]?s\s+all\s+you\s+need", ("Det \u00e4r allt", "Det er alt", "Det er det hele", "Siin\u00e4 kaikki", "Das ist alles", "Dat is alles", "C'est tout", "Eso es todo", "\u00c8 tutto", "\u00c9 tudo")),
    (r"take\s+action|execute|make\s+it\s+happen", ("S\u00e4tt i g\u00e5ng", "Sett i gang", "Kom i gang", "Ryhdy toimeen", "Leg los", "Ga aan de slag", "Passe \u00e0 l'action", "Ponte en marcha", "Mettiti all'opera", "M\u00e3os \u00e0 obra")),
    (r"here\s+are\s+(?P<n>\d{1,2}|two|three|four|five|six|seven|eight|nine|ten)\b[^.!?:\n]{0,90}", ("H\u00e4r \u00e4r {n}", "Her er {n}", "Her er {n}", "T\u00e4ss\u00e4 on {n}", "Hier sind {n}", "Hier zijn er {n}", "En voici {n}", "Aqu\u00ed tienes {n}", "Eccone {n}", "Aqui est\u00e3o {n}")),
    (r"here\s+(?:are|is)\b[^.!?:\n]{0,90}|here\s+you\s+go", ("H\u00e4r \u00e4r det", "Her er det", "Her er det", "T\u00e4ss\u00e4", "Hier ist es", "Hier is het", "Voici", "Aqu\u00ed tienes", "Ecco", "Aqui est\u00e1")),
)
_FRAME_RX = [(re.compile(rf"^(?P<a>\W*)(?:{rx})(?P<z>[.!,:\u2026]*[*_]*)(?=\s|$)", re.I), dict(zip(_FRAME_LANGS, says))) for rx, says in _FRAME]
_NUMBERS = {w: str(i) for i, w in enumerate("two three four five six seven eight nine ten".split(), 2)}
_PIECE = re.compile(r"(?:[^.!?\n]|[.!?](?=[^\s*_\"'\u201d)]))+(?:[.!?\u2026:]+[*_\"'\u201d)]*)?[ \t]*|[.!?*_]+[ \t]*")
_MARK = re.compile(r"^\s*(?:#{1,6}\s+|[-*\u2022]\s+|\d+[.)]\s+|>\s*)+")
_KEEP = re.compile(r"https?://|#/[\w/]|\]\(")


def is_english(sentence):
    """This sentence is English: one of our stock lines, or more English words in it than words of any other language."""
    s = _MARK.sub("", sentence or "").strip()
    if not re.search(r"[A-Za-z]", s): return False
    if any(rx.match(s) for rx, _ in _FRAME_RX): return True
    if translate.guess(s) not in (None, "en") or re.search(r"[\u00c0-\u024f\u0400-\u04ff]", s): return False
    words = re.findall(r"[a-z']+", s.lower().replace("\u2019", "'")); sure = sum(w in _ONLY_EN for w in words); en = sum(w in _ONLY_EN or w in translate.EN for w in words)
    other = max((sum(w in st and w not in translate.EN for w in words) for st in translate.STOP.values()), default=0)
    return bool(sure) and en >= 2 and sure >= other and en / len(words) >= 0.35


# words no other language here writes ("in", "is", "so", "for", "her" and "was" are all ordinary words of one of them)
_ONLY_EN = {"the", "you", "your", "this", "that", "are", "have", "with", "and", "how", "why", "what", "when", "who", "should", "these", "those", "their", "there", "they", "them", "every", "before", "after", "because",
            "which", "people", "keep", "give", "make", "write", "want", "need", "don't", "let's", "from", "about", "just", "into", "than", "then", "only", "more", "would", "could", "has", "been", "does", "it's", "i'm", "you're",
            "we're", "here", "today", "tomorrow", "first", "each", "where", "while", "until", "without", "whole", "through", "know", "tell", "ask", "send", "pick", "both", "their", "something", "someone", "yours", "won't", "can't"}


def _stock(sentence, lang):
    """Our own stock line at the start of `sentence`, in `lang`; the rest of the sentence is left as it is."""
    lead = _MARK.match(sentence); lead = lead[0] if lead else ""; body = sentence[len(lead):]
    for rx, says in _FRAME_RX:
        m = rx.match(body)
        if m and says.get(lang):
            n = m.groupdict().get("n"); said = says[lang].replace("{n}", _NUMBERS.get((n or "").lower(), n or ""))
            return lead + m["a"] + said + m["z"] + body[m.end():]
    return sentence


def one_language(text, lang, said=""):
    """`text` with every English sentence in `lang`, and every sentence that already is in it exactly as it was. Text the member wrote stays."""
    if lang == "en" or not text: return text
    own = re.sub(r"\s+", " ", said or "").lower(); pieces = []
    for line in re.split(r"(\n)", text):
        pieces += [line] if line == "\n" else _PIECE.findall(line)
    if "".join(pieces) != text: pieces = re.split(r"(\n)", text)
    todo = lambda s: bool(s.strip()) and s != "\n" and not _KEEP.search(s) and is_english(s) and re.sub(r"\s+", " ", s).strip().lower() not in own
    if not any(todo(s) for s in pieces): return text
    out, i, calls = [], 0, 0
    while i < len(pieces):
        if not todo(pieces[i]): out.append(pieces[i]); i += 1; continue
        j = i + 1
        while j < len(pieces) and (todo(pieces[j]) or not pieces[j].strip() and any(todo(x) for x in pieces[j:j + 3] if x.strip()) and all(not x.strip() or todo(x) for x in pieces[j:j + 3])): j += 1
        run = "".join(pieces[i:j]); core = run.strip(); tail = run[len(run.rstrip()):]; head = run[:len(run) - len(run.lstrip())]; new, ok = core, False
        if calls < 6:
            calls += 1; new, ok = translate.translate_answer(lang, core); new = (new or "").strip()
            ok = ok and bool(new) and core.lower() not in new.lower() and _same_facts(core, new) and new.count("\n") == core.count("\n")   # the English handed back with more round it is not a translation
        if not ok: new = core
        # a translator that is off, or that left our stock line as it was: the words we know ourselves
        out.append(head + "".join(_stock(s, lang) if s != "\n" and is_english(s) else s for line in re.split(r"(\n)", new) for s in ([line] if line == "\n" else _PIECE.findall(line) or [line])) + tail)
        i = j
    res = "".join(out)
    return res if sorted(_URL.findall(res)) == sorted(_URL.findall(text)) else text


def mixed(text, lang):
    """Some of `text` is in `lang` already (the hooks they asked for) and some of it is English."""
    if lang == "en" or not text: return False
    parts = [s.strip() for line in str(text).split("\n") for s in _PIECE.findall(line) if s.strip()]
    return any(is_english(s) for s in parts) and any(len(s.split()) >= 4 and not is_english(s) and translate.detect(_MARK.sub("", s)) == lang for s in parts)


def apply(text, user_text, preference=None, earlier=()):
    """Returns (text, lang, translated). Never raises; falls back to the original text."""
    try:
        lang = target(user_text, earlier, preference)
        if lang == "en" or not text or len(text) > MAX_CHARS or len(text.split()) < 3: return text, lang, False
        now = translate.detect(text)
        if mixed(text, lang) or now != "en" and (now == lang or re.search(_ANY, user_text or "", re.I)):   # already right, or copy they asked for in a language they named
            if re.search(rf"\b(?:{_NAMED['en']})\w*", user_text or "", re.I): return text, lang, False   # they asked for English copy: an English line may be the copy
            res = one_language(text, lang, user_text); return res, lang, res != text   # v7 item 8b: the lines round it are checked one by one
        parts, outp = _chunks(text), []
        for p in parts:
            if not p.strip(): outp.append(p); continue
            tr, ok = translate.translate_answer(lang, p)
            if not ok or not _same_facts(p, tr): return text, lang, False
            outp.append(tr.strip() + (p[len(p.rstrip()):] if p != p.rstrip() else ""))
        res = "".join(outp)
        if translate.detect(res) != "en": res = one_language(res, lang, user_text)   # a stock line the translator left in English
        return (res, lang, True) if _same_facts(text, res) else (text, lang, False)
    except Exception:
        return text, "en", False
