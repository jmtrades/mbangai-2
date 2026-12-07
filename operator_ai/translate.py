"""Row 34 Auto-translation.
Rules layer (always on): detect French/Spanish/Portuguese/German/Italian/Dutch (stop-word votes) and Arabic/Russian/Chinese/
Japanese/Korean/Hindi (script), map programme terms to English for retrieval, map programme terms to English for retrieval, note in the student's language.
AI layer (when ai_token_budget > 0): translate the cited English answer into the student's language, keeping [S#] citation markers intact."""
import re

STOP = {
 "fr": {"le", "la", "les", "des", "est", "comment", "pourquoi", "je", "mon", "mes", "une", "avec", "pour", "dans", "quel", "quelle", "faire", "sur", "pas", "ne", "du", "au", "mais", "vous", "nous", "qui", "de", "améliorer", "aux", "un", "ton", "ta", "tes", "votre", "trouver", "relancer", "écrire"},   # C-09
 "es": {"el", "los", "las", "es", "cómo", "como", "por", "qué", "que", "mi", "mis", "una", "con", "para", "en", "cuál", "hacer", "pero", "usted", "del", "muy", "tengo", "puedo", "de", "mejorar", "hago", "no"},
 "de": {"der", "die", "das", "und", "ist", "wie", "warum", "ich", "mein", "meine", "mit", "für", "nicht", "ein", "eine", "auf", "zu", "kann", "soll", "sollte", "wir", "sie", "mehr", "verbessern", "meiner", "meinen", "bei"},
 "it": {"il", "lo", "gli", "è", "come", "perché", "mio", "mia", "miei", "con", "per", "una", "che", "non", "posso", "fare", "della", "delle", "nel", "sono", "migliorare", "ho", "cosa", "quale", "di"},
 "nl": {"het", "een", "hoe", "waarom", "ik", "mijn", "met", "voor", "niet", "kan", "moet", "wat", "zijn", "verbeteren", "meer", "ook", "naar", "bij", "van", "deze", "dat", "mijn"},
 "pt": {"o", "os", "as", "é", "como", "por", "que", "meu", "minha", "uma", "com", "para", "em", "qual", "fazer", "mas", "você", "do", "da", "muito", "tenho", "posso", "não", "nas", "nos", "na", "no", "de", "melhorar", "aumentar", "um", "eu", "devo", "faço", "escrevo", "cobrar", "seu", "sua", "teu", "tua"},   # C-09
}
EN = {"the", "is", "how", "why", "what", "my", "with", "for", "in", "do", "can", "i", "to", "of", "and", "should",
      # t980u live: "actually no, do a sales call script instead" came back in Portuguese ("no" and "do" count as pt stop words)
      "an", "no", "it", "this", "that", "me", "you", "your", "we", "our", "want", "need", "write", "make", "build", "give", "show", "get",
      "actually", "instead", "please", "pls", "now", "just", "on", "at", "be", "are", "was", "about", "from", "not", "but", "or", "if", "so",
      "script", "call", "calls", "sales", "less", "more", "new", "again", "shorter", "longer", "it's", "i'm"}
GLOSSARY = {
 "fr": {"taux de présence": "show rate", "taux de conversion": "conversion rate", "taux de closing": "close rate", "rendez-vous": "booked call", "appel": "call",
        "prospect": "prospect", "prospects": "prospects", "relance": "follow-up", "relances": "follow-ups", "message d'ouverture": "opener", "premier message": "first message",
        "webinaire": "webinar", "publicité": "ad", "publicités": "ads", "pub": "ad", "entonnoir": "funnel", "offre": "offer", "prix": "price", "objection": "objection",
        "objections": "objections", "vente": "sales", "ventes": "sales", "clients": "clients", "client": "client", "contenu": "content", "abonnés": "followers",
        "réponse": "reply", "réponses": "replies", "rappel": "reminder", "rappels": "reminders", "page d'inscription": "registration page", "lien": "link", "suivi": "follow-up"},
 "es": {"tasa de asistencia": "show rate", "tasa de conversión": "conversion rate", "tasa de cierre": "close rate", "cita": "booked call", "llamada": "call",
        "seguimiento": "follow-up", "primer mensaje": "first message", "seminario web": "webinar", "webinar": "webinar", "anuncio": "ad", "anuncios": "ads", "embudo": "funnel",
        "oferta": "offer", "precio": "price", "objeción": "objection", "objeciones": "objections", "ventas": "sales", "clientes": "clients", "cliente": "client",
        "contenido": "content", "seguidores": "followers", "respuesta": "reply", "respuestas": "replies", "recordatorio": "reminder", "recordatorios": "reminders", "enlace": "link"},
 "de": {"erscheinungsquote": "show rate", "abschlussquote": "close rate", "konversionsrate": "conversion rate", "termin": "booked call", "termine": "booked calls", "anruf": "call",
        "nachfassen": "follow-up", "erste nachricht": "first message", "webinar": "webinar", "anzeige": "ad", "anzeigen": "ads", "werbung": "ads", "trichter": "funnel", "funnel": "funnel",
        "angebot": "offer", "preis": "price", "einwand": "objection", "einwände": "objections", "verkauf": "sales", "kunden": "clients", "kunde": "client", "inhalte": "content", "follower": "followers"},
 "it": {"tasso di presenza": "show rate", "tasso di chiusura": "close rate", "tasso di conversione": "conversion rate", "appuntamento": "booked call", "appuntamenti": "booked calls", "chiamata": "call",
        "follow-up": "follow-up", "primo messaggio": "first message", "webinar": "webinar", "annuncio": "ad", "annunci": "ads", "pubblicità": "ads", "imbuto": "funnel", "funnel": "funnel",
        "offerta": "offer", "prezzo": "price", "obiezione": "objection", "obiezioni": "objections", "vendite": "sales", "clienti": "clients", "cliente": "client", "contenuti": "content", "follower": "followers"},
 "nl": {"opkomstpercentage": "show rate", "afsluitpercentage": "close rate", "conversie": "conversion rate", "afspraak": "booked call", "afspraken": "booked calls", "gesprek": "call",
        "opvolging": "follow-up", "eerste bericht": "first message", "webinar": "webinar", "advertentie": "ad", "advertenties": "ads", "trechter": "funnel", "funnel": "funnel",
        "aanbod": "offer", "prijs": "price", "bezwaar": "objection", "bezwaren": "objections", "verkoop": "sales", "klanten": "clients", "klant": "client", "volgers": "followers"},
 "pt": {"taxa de comparecimento": "show rate", "taxa de conversão": "conversion rate", "taxa de fechamento": "close rate", "reunião": "booked call", "reuniões": "booked calls", "ligação": "call",
        "acompanhamento": "follow-up", "primeira mensagem": "first message", "webinar": "webinar", "anúncio": "ad", "anúncios": "ads", "funil": "funnel", "oferta": "offer",
        "preço": "price", "objeção": "objection", "objeções": "objections", "vendas": "sales", "clientes": "clients", "cliente": "client", "conteúdo": "content",
        "seguidores": "followers", "resposta": "reply", "respostas": "replies", "lembrete": "reminder", "lembretes": "reminders", "link": "link"},
}
NOTE = {
 "fr": "Les passages cités sont en anglais, tirés directement du cours. La traduction complète de la réponse demande un budget IA.",
 "es": "Los pasajes citados están en inglés, tomados directamente del curso. Traducir la respuesta completa requiere presupuesto de IA.",
 "pt": "Os trechos citados estão em inglês, tirados diretamente do curso. Traduzir a resposta completa exige orçamento de IA.",
 "de": "Die zitierten Stellen sind auf Englisch, direkt aus dem Kurs. Die vollständige Übersetzung der Antwort braucht ein KI-Budget.",
 "it": "I passaggi citati sono in inglese, presi direttamente dal corso. Tradurre la risposta completa richiede un budget IA.",
 "nl": "De geciteerde passages zijn in het Engels, rechtstreeks uit de cursus. Het volledig vertalen van het antwoord vraagt AI-budget.",
 "ar": "المقاطع المقتبسة باللغة الإنجليزية، مأخوذة مباشرة من الدورة. ترجمة الإجابة كاملة تحتاج إلى ميزانية ذكاء اصطناعي.",
 "ru": "Цитируемые фрагменты на английском, взяты прямо из курса. Для полного перевода ответа нужен бюджет ИИ.",
 "zh": "引用的段落为英文，直接取自课程。完整翻译答案需要 AI 预算。",
 "ja": "引用箇所は英語で、コースから直接引用しています。回答全体の翻訳には AI 予算が必要です。",
 "ko": "인용된 부분은 영어이며 강의에서 그대로 가져왔습니다. 답변 전체를 번역하려면 AI 예산이 필요합니다.",
 "hi": "उद्धृत अंश अंग्रेज़ी में हैं, सीधे कोर्स से लिए गए। पूरे उत्तर के अनुवाद के लिए AI बजट चाहिए।",
}
NOTE_DONE = {
 "fr": "Réponse traduite. Les citations [S#] pointent vers les passages anglais du cours.",
 "es": "Respuesta traducida. Las citas [S#] apuntan a los pasajes en inglés del curso.",
 "pt": "Resposta traduzida. As citações [S#] apontam para os trechos em inglês do curso.",
 "de": "Antwort übersetzt. Die Zitate [S#] verweisen auf die englischen Kursstellen.",
 "it": "Risposta tradotta. Le citazioni [S#] rimandano ai passaggi in inglese del corso.",
 "nl": "Antwoord vertaald. De bronnen [S#] verwijzen naar de Engelse cursuspassages.",
 "ar": "تمت ترجمة الإجابة. تشير المراجع [S#] إلى مقاطع الدورة باللغة الإنجليزية.",
 "ru": "Ответ переведён. Ссылки [S#] ведут на английские фрагменты курса.",
 "zh": "答案已翻译。引用 [S#] 指向课程的英文段落。",
 "ja": "回答を翻訳しました。引用 [S#] はコースの英語の箇所を指します。",
 "ko": "답변을 번역했습니다. 인용 [S#]은 강의의 영어 원문을 가리킵니다.",
 "hi": "उत्तर का अनुवाद किया गया। उद्धरण [S#] कोर्स के अंग्रेज़ी अंशों की ओर इशारा करते हैं।",
}
LANG_FULL = {"fr": "French", "es": "Spanish", "pt": "Portuguese", "de": "German", "it": "Italian", "nl": "Dutch",
             "ar": "Arabic", "ru": "Russian", "zh": "Chinese", "ja": "Japanese", "ko": "Korean", "hi": "Hindi"}
NAMES = {**LANG_FULL, "en": "English"}
SCRIPTS = [("ja", r"[\u3040-\u30ff]"), ("ko", r"[\uac00-\ud7af]"), ("zh", r"[\u4e00-\u9fff]"), ("ar", r"[\u0600-\u06ff]"),
           ("ru", r"[\u0400-\u04ff]"), ("hi", r"[\u0900-\u097f]")]   # order matters: Japanese text also uses CJK ideographs

MARKS = {"es": r"[¿¡ñ]", "pt": r"[ãõ]|ção|ções|ço\b", "de": r"[ßäöü]", "fr": r"[èêëœ]|ç(?!ão|o\b)"}   # C-09: "faço" is Portuguese

def detect(text):
    t = text or ""
    letters = len(re.findall(r"\w", t))
    for code, rx in SCRIPTS:   # non-Latin scripts: decided by script share (>= 30% of letters)
        if letters and len(re.findall(rx, t)) / letters >= 0.3: return code
    t = re.sub(r"^\s*/\w+\s*", "", t)   # a leading channel command (/ask, /start) isn't language
    low = t.lower()
    words = re.findall(r"[a-zà-ÿ']+", low)
    marks = {k: len(re.findall(rx, low)) for k, rx in MARKS.items()}   # letters/punctuation only one language uses
    if len(words) < 3 and not any(marks.values()): return "en"
    votes = {k: sum(w in s for w in words) + 2 * marks.get(k, 0) for k, s in STOP.items()}; en = sum(w in EN for w in words)
    best = max(votes, key=votes.get)
    if votes[best] >= 2 and votes[best] > en:
        if best in ("es", "pt") and abs(votes["es"] - votes["pt"]) <= 0:   # tie-break on letters only one language uses
            best = "pt" if re.search(r"[ãõç]|ção|ções", text.lower()) else "es"
        return best
    return "en"

def to_english_query(text):
    """Returns (lang, english_query, terms_mapped). English questions pass through unchanged."""
    lang = detect(text)
    if lang == "en": return "en", text, []
    t = text.lower(); hits = []
    for src in sorted(GLOSSARY.get(lang, {}), key=len, reverse=True):
        if re.search(rf"(?<![\wà-ÿ]){re.escape(src)}(?![\wà-ÿ])", t):
            hits.append((src, GLOSSARY[lang][src])); t = re.sub(rf"(?<![\wà-ÿ]){re.escape(src)}(?![\wà-ÿ])", " ", t)
    q = " ".join(dict.fromkeys(e for _, e in hits)) or text
    q_ai = translate_query(lang, text)   # AI layer (budget > 0): a full English rendering searches far better than glossary terms alone
    if q_ai: q = (q_ai + " " + " ".join(dict.fromkeys(e for _, e in hits))).strip()
    return lang, q, [{"from": a, "to": b} for a, b in hits]

def translate_query(lang, text):
    """English rendering of a non-English question for retrieval (AI layer). None when budget is 0 / model unavailable."""
    if lang == "en" or not (text or "").strip(): return None
    from . import llm
    if llm.budget_zero() or not llm.available(): return None
    try:
        out, _ = llm.chat(f"Translate this {LANG_FULL.get(lang, 'non-English')} question into plain English for a search engine. "
                          "Keep business terms (show rate, close rate, setter, webinar, funnel, offer). Return only the English question.",
                          text[:2000], max_tokens=200, temperature=0)
        return (out or "").strip()[:600] or None
    except llm.LLMError:
        return None

def localize(reply, inbound_text):
    """Channel/draft helper: answer in the language the person wrote in. Returns (text, lang, translated)."""
    lang = detect(inbound_text)
    if lang == "en": return reply, "en", False
    text, ok = translate_answer(lang, reply)
    if not ok and lang in NOTE: text = reply + "\n\n" + NOTE[lang]
    return text, lang, ok

def wrap(lang, out, translated=False):
    """Adds the language note to a coach answer dict (never changes the English evidence)."""
    if lang == "en": return out
    note = NOTE_DONE.get(lang, "Answer translated.") if translated else NOTE.get(lang, "Cited passages are in English.")
    return {**out, "language": {"detected": NAMES[lang], "note": note, "answer_translated": bool(translated),
                                 **({} if translated else {"needs": "AI budget to translate the answer"})}}

def translate_answer(lang, answer):
    """Translate a cited English answer into the student's language. Keeps [S#] markers. Returns (text, ok).
    Falls back to the English answer (ok=False) when budget is 0 or the model is unavailable."""
    if lang == "en" or not (answer or "").strip(): return answer or "", False
    from . import llm
    if (llm.budget_zero() and not llm._proxied()) or not llm.available(): return answer, False
    sysmsg = (
        f"Translate the answer below into {LANG_FULL[lang]}. Keep every [S#] citation marker exactly as written "
        "(do not translate the markers or change their numbers). Keep markdown. Do not add facts. "
        "Do not invent names of people. Keep the same voice: direct, short punchy sentences, second person, informal "
        "(use the informal 'you' form), the same energy. Keep ONLY these programme terms in English: ICP, show rate, setter, closer, "
        "webinar, VSL, DM, funnel, follow-up. Translate every other phrase (e.g. 'booked calls', 'cold traffic', 'trust assets', "
        "'dream outcome', 'perceived likelihood', 'bottleneck', 'framing') into the natural wording a native speaker would use. "
        "Return only the translated markdown."
    )
    try:
        out, _ = llm.chat(sysmsg, answer[:6000], max_tokens=1200, temperature=0.1)
        text = (out or "").strip()
        if not text: return answer, False
        return text, True
    except llm.LLMError:
        return answer, False
