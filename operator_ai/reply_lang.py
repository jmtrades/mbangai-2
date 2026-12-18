"""t980u: the chat answers in the language the member wrote in. A Spanish message gets a Spanish reply; an English one is untouched.
Only the reply text is translated (never a card, link, number or price: if any of those would change, the English original is kept).
A member who says "in English" gets English. Copy for a page or file follows what they asked for, so only the chat text moves here."""
import re
from . import translate

EXPLICIT_EN = re.compile(r"\b(?:in|into|auf|en|em)\s+(?:english|inglés|ingles|inglês|englisch|anglais)\b|\bwrite\s+it\s+in\s+english\b", re.I)
_URL = re.compile(r"https?://[^\s)\]>]+|#/[\w/?=&.-]+")
_NUM = re.compile(r"[$£€]?\d[\d.,]*%?")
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


def target(user_text):
    """The language code to answer in, or 'en' when the reply should stay English."""
    t = (user_text or "").strip()
    if len(t) < 8 or EXPLICIT_EN.search(t): return "en"
    return translate.detect(t)


def apply(text, user_text, preference=None):
    """Returns (text, lang, translated). Never raises; falls back to the original text."""
    try:
        lang = target(user_text)
        if preference in translate.NAMES and not EXPLICIT_EN.search(user_text or ""):
            lang = preference
        if lang == "en" or not text or len(text) > MAX_CHARS or len(text.split()) < 3: return text, lang, False
        if translate.detect(text) != "en": return text, lang, False   # already in another language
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
