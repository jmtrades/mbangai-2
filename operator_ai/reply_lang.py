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


def apply(text, user_text, preference=None, earlier=()):
    """Returns (text, lang, translated). Never raises; falls back to the original text."""
    try:
        lang = target(user_text, earlier, preference)
        if lang == "en" or not text or len(text) > MAX_CHARS or len(text.split()) < 3: return text, lang, False
        now = translate.detect(text)
        if now != "en" and (now == lang or re.search(_ANY, user_text or "", re.I)): return text, lang, False   # already right, or copy they asked for in a language they named
        parts, outp = _chunks(text), []
        for p in parts:
            if not p.strip(): outp.append(p); continue
            tr, ok = translate.translate_answer(lang, p)
            if not ok or not _same_facts(p, tr): return text, lang, False
            outp.append(tr.strip() + (p[len(p.rstrip()):] if p != p.rstrip() else ""))
        res = "".join(outp)
        return (res, lang, True) if _same_facts(text, res) else (text, lang, False)
    except Exception:
        return text, "en", False
