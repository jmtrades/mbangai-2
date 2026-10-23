"""Row 34 Auto-translation.
Rules layer (always on): detect French/Spanish/Portuguese, map programme terms to English for retrieval, note in the student's language.
AI layer (when ai_token_budget > 0): translate the cited English answer into the student's language, keeping [S#] citation markers intact."""
import re

STOP = {
 "fr": {"le", "la", "les", "des", "est", "comment", "pourquoi", "je", "mon", "mes", "une", "avec", "pour", "dans", "quel", "quelle", "faire", "sur", "pas", "ne", "du", "au", "mais", "vous", "nous", "qui", "de", "améliorer", "aux"},
 "es": {"el", "los", "las", "es", "cómo", "como", "por", "qué", "que", "mi", "mis", "una", "con", "para", "en", "cuál", "hacer", "pero", "usted", "del", "muy", "tengo", "puedo", "de", "mejorar", "hago", "no"},
 "pt": {"o", "os", "as", "é", "como", "por", "que", "meu", "minha", "uma", "com", "para", "em", "qual", "fazer", "mas", "você", "do", "da", "muito", "tenho", "posso", "não", "nas", "nos", "na", "no", "de", "melhorar", "aumentar"},
}
EN = {"the", "is", "how", "why", "what", "my", "with", "for", "in", "do", "can", "i", "to", "of", "and", "should"}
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
 "pt": {"taxa de comparecimento": "show rate", "taxa de conversão": "conversion rate", "taxa de fechamento": "close rate", "reunião": "booked call", "reuniões": "booked calls", "ligação": "call",
        "acompanhamento": "follow-up", "primeira mensagem": "first message", "webinar": "webinar", "anúncio": "ad", "anúncios": "ads", "funil": "funnel", "oferta": "offer",
        "preço": "price", "objeção": "objection", "objeções": "objections", "vendas": "sales", "clientes": "clients", "cliente": "client", "conteúdo": "content",
        "seguidores": "followers", "resposta": "reply", "respostas": "replies", "lembrete": "reminder", "lembretes": "reminders", "link": "link"},
}
NOTE = {
 "fr": "Les passages cités sont en anglais, tirés directement du cours. La traduction complète de la réponse demande un budget IA.",
 "es": "Los pasajes citados están en inglés, tomados directamente del curso. Traducir la respuesta completa requiere presupuesto de IA.",
 "pt": "Os trechos citados estão em inglês, tirados diretamente do curso. Traduzir a resposta completa exige orçamento de IA.",
}
NOTE_DONE = {
 "fr": "Réponse traduite. Les citations [S#] pointent vers les passages anglais du cours.",
 "es": "Respuesta traducida. Las citas [S#] apuntan a los pasajes en inglés del curso.",
 "pt": "Resposta traduzida. As citações [S#] apontam para os trechos em inglês do curso.",
}
NAMES = {"fr": "French", "es": "Spanish", "pt": "Portuguese", "en": "English"}
LANG_FULL = {"fr": "French", "es": "Spanish", "pt": "Portuguese"}

def detect(text):
    words = re.findall(r"[a-zà-ÿ']+", (text or "").lower())
    if len(words) < 3: return "en"
    votes = {k: sum(w in s for w in words) for k, s in STOP.items()}; en = sum(w in EN for w in words)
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
    for src in sorted(GLOSSARY[lang], key=len, reverse=True):
        if re.search(rf"(?<![\wà-ÿ]){re.escape(src)}(?![\wà-ÿ])", t):
            hits.append((src, GLOSSARY[lang][src])); t = re.sub(rf"(?<![\wà-ÿ]){re.escape(src)}(?![\wà-ÿ])", " ", t)
    q = " ".join(dict.fromkeys(e for _, e in hits)) or text
    return lang, q, [{"from": a, "to": b} for a, b in hits]

def wrap(lang, out, translated=False):
    """Adds the language note to a coach answer dict (never changes the English evidence)."""
    if lang == "en": return out
    note = NOTE_DONE[lang] if translated else NOTE[lang]
    return {**out, "language": {"detected": NAMES[lang], "note": note, "answer_translated": bool(translated),
                                 **({} if translated else {"needs": "AI budget to translate the answer"})}}

def translate_answer(lang, answer):
    """Translate a cited English answer into the student's language. Keeps [S#] markers. Returns (text, ok).
    Falls back to the English answer (ok=False) when budget is 0 or the model is unavailable."""
    if lang == "en" or not (answer or "").strip(): return answer or "", False
    from . import llm
    if llm.budget_zero() or not llm.available(): return answer, False
    sysmsg = (
        f"Translate the answer below into {LANG_FULL[lang]}. Keep every [S#] citation marker exactly as written "
        "(do not translate the markers or change their numbers). Keep markdown. Do not add facts. "
        "Do not invent names of people. Return only the translated markdown."
    )
    try:
        out, _ = llm.chat(sysmsg, answer[:6000], max_tokens=1200, temperature=0.1)
        text = (out or "").strip()
        if not text: return answer, False
        return text, True
    except llm.LLMError:
        return answer, False
