"""Campaign-local labels. Only translate a fixed vocabulary, never the document or its scripts.

Core labels are available offline. Additional phrases can be localised once during the
private build, only through the workspace's normal text model and budget checks.
"""
import html
import json
import re

from . import audience_locale, llm, reply_lang, translate

_ROWS = {
    "en": "What’s included|How it works|Programme|Step|Who this is for|Questions|Which sounds like you?|See the next step|Full name|Email|Mobile|Optional|First name|Application|Send my application|Book a call|Request my call|Application received|Call request received|Landing page|Registration|Replay|Restart|Sample chat|per week|bookings per month|Check the numbers above.",
    "es": "Qué incluye|Cómo funciona|Programa|Paso|Para quién es|Preguntas|¿Con qué situación te identificas?|Ver el siguiente paso|Nombre completo|Correo electrónico|Móvil|Opcional|Nombre|Solicitud|Enviar mi solicitud|Reservar una llamada|Solicitar una llamada|Solicitud recibida|Solicitud de llamada recibida|Página de destino|Inscripción|Grabación|Reiniciar|Chat de ejemplo|por semana|reservas al mes|Revisa las cifras anteriores.",
    "fr": "Ce qui est inclus|Comment ça marche|Programme|Étape|À qui cela s’adresse|Questions|Quelle situation vous correspond ?|Voir la suite|Nom complet|E-mail|Téléphone mobile|Facultatif|Prénom|Demande|Envoyer ma demande|Réserver un appel|Demander un appel|Demande reçue|Demande d’appel reçue|Page de présentation|Inscription|Rediffusion|Recommencer|Exemple de conversation|par semaine|réservations par mois|Vérifiez les chiffres ci-dessus.",
    "de": "Das ist enthalten|So funktioniert es|Programm|Schritt|Für wen ist das Angebot?|Fragen|Was trifft auf Sie zu?|Zum nächsten Schritt|Vollständiger Name|E-Mail|Mobilnummer|Optional|Vorname|Anfrage|Anfrage senden|Gespräch buchen|Rückruf anfordern|Anfrage erhalten|Rückrufanfrage erhalten|Angebot|Anmeldung|Aufzeichnung|Neu starten|Beispielchat|pro Woche|Buchungen pro Monat|Prüfen Sie die Zahlen oben.",
    "pt": "O que está incluído|Como funciona|Programa|Etapa|Para quem é|Perguntas|Qual dessas situações é a sua?|Ver a próxima etapa|Nome completo|E-mail|Celular|Opcional|Nome|Inscrição|Enviar inscrição|Agendar uma chamada|Solicitar uma chamada|Inscrição recebida|Solicitação de chamada recebida|Página de apresentação|Cadastro|Gravação|Reiniciar|Exemplo de conversa|por semana|reservas por mês|Confira os números acima.",
    "it": "Cosa include|Come funziona|Programma|Passaggio|A chi si rivolge|Domande|Quale situazione ti descrive?|Vai al prossimo passaggio|Nome e cognome|Email|Cellulare|Facoltativo|Nome|Richiesta|Invia la richiesta|Prenota una chiamata|Richiedi una chiamata|Richiesta ricevuta|Richiesta di chiamata ricevuta|Presentazione|Iscrizione|Registrazione|Ricomincia|Esempio di chat|a settimana|prenotazioni al mese|Controlla i numeri qui sopra.",
    "nl": "Inbegrepen|Zo werkt het|Programma|Stap|Voor wie|Vragen|Wat past bij jou?|Volgende stap|Volledige naam|E-mail|Mobiel|Optioneel|Voornaam|Aanvraag|Aanvraag versturen|Gesprek boeken|Gesprek aanvragen|Aanvraag ontvangen|Gespreksaanvraag ontvangen|Aanbod|Inschrijving|Opname|Opnieuw beginnen|Voorbeeldgesprek|per week|boekingen per maand|Controleer de getallen hierboven.",
    "ar": "ما يشمله العرض|كيف يعمل|البرنامج|الخطوة|لمن هذا العرض؟|الأسئلة|أي حالة تنطبق عليك؟|الخطوة التالية|الاسم الكامل|البريد الإلكتروني|الهاتف المحمول|اختياري|الاسم الأول|الطلب|إرسال الطلب|حجز مكالمة|طلب مكالمة|تم استلام الطلب|تم استلام طلب المكالمة|صفحة العرض|التسجيل|إعادة العرض|البدء من جديد|مثال على محادثة|أسبوعيًا|حجز شهريًا|تحقق من الأرقام أعلاه.",
    "ru": "Что входит|Как это работает|Программа|Шаг|Для кого|Вопросы|Что вам ближе?|Следующий шаг|Полное имя|Электронная почта|Мобильный телефон|Необязательно|Имя|Заявка|Отправить заявку|Записаться на звонок|Заказать звонок|Заявка получена|Заявка на звонок получена|Предложение|Регистрация|Запись|Начать заново|Пример чата|в неделю|бронирований в месяц|Проверьте числа выше.",
    "zh": "包含内容|如何使用|课程安排|步骤|适合人群|常见问题|哪种情况更符合您？|查看下一步|姓名|电子邮箱|手机号码|选填|名|申请|提交申请|预约通话|申请回电|已收到申请|已收到回电申请|介绍页|注册|回放|重新开始|对话示例|每周|次预约／月|请检查上方的数字。",
    "ja": "含まれる内容|ご利用の流れ|プログラム|ステップ|対象の方|よくある質問|どの状況に当てはまりますか？|次のステップへ|氏名|メールアドレス|携帯電話番号|任意|名|お申し込み|申し込む|通話を予約する|折り返しを依頼する|お申し込みを受け付けました|通話のご依頼を受け付けました|ご案内|登録|録画|最初から|会話例|／週|件の予約／月|上の数値をご確認ください。",
    "ko": "포함 사항|이용 방법|프로그램|단계|추천 대상|자주 묻는 질문|어떤 상황에 해당하시나요?|다음 단계 보기|성명|이메일|휴대전화|선택 사항|이름|신청|신청하기|통화 예약|통화 요청|신청이 접수되었습니다|통화 요청이 접수되었습니다|안내 페이지|등록|다시 보기|다시 시작|대화 예시|매주|건의 월별 예약|위의 숫자를 확인하세요.",
    "hi": "क्या शामिल है|यह कैसे काम करता है|कार्यक्रम|चरण|किसके लिए है|सवाल|आपकी स्थिति क्या है?|अगला चरण देखें|पूरा नाम|ईमेल|मोबाइल|वैकल्पिक|पहला नाम|आवेदन|आवेदन भेजें|कॉल बुक करें|कॉल का अनुरोध करें|आवेदन मिल गया|कॉल का अनुरोध मिल गया|परिचय|पंजीकरण|रिकॉर्डिंग|फिर से शुरू करें|बातचीत का उदाहरण|प्रति सप्ताह|बुकिंग प्रति माह|ऊपर दी गई संख्याएँ जाँचें।",
    "sv": "Det här ingår|Så fungerar det|Program|Steg|Vem det passar för|Frågor|Vad stämmer in på dig?|Se nästa steg|Fullständigt namn|E-post|Mobil|Valfritt|Förnamn|Ansökan|Skicka min ansökan|Boka ett samtal|Be om ett samtal|Ansökan mottagen|Samtalsförfrågan mottagen|Erbjudande|Anmälan|Inspelning|Börja om|Exempelchatt|per vecka|bokningar per månad|Kontrollera siffrorna ovan.",
    "no": "Dette er inkludert|Slik fungerer det|Program|Trinn|Hvem det passer for|Spørsmål|Hva kjenner du deg igjen i?|Se neste trinn|Fullt navn|E-post|Mobil|Valgfritt|Fornavn|Søknad|Send søknaden min|Bestill en samtale|Be om en samtale|Søknad mottatt|Forespørsel om samtale mottatt|Tilbud|Påmelding|Opptak|Start på nytt|Eksempelchat|per uke|bestillinger per måned|Kontroller tallene ovenfor.",
    "da": "Det får du|Sådan fungerer det|Program|Trin|Hvem det er for|Spørgsmål|Hvad passer på dig?|Se næste trin|Fulde navn|E-mail|Mobil|Valgfrit|Fornavn|Ansøgning|Send min ansøgning|Book en samtale|Anmod om en samtale|Ansøgning modtaget|Anmodning om samtale modtaget|Tilbud|Tilmelding|Optagelse|Start forfra|Eksempelchat|om ugen|bookinger om måneden|Kontrollér tallene ovenfor.",
    "fi": "Mitä sisältyy|Näin se toimii|Ohjelma|Vaihe|Kenelle tämä sopii|Kysymyksiä|Mikä kuvaa sinua?|Katso seuraava vaihe|Koko nimi|Sähköposti|Matkapuhelin|Valinnainen|Etunimi|Hakemus|Lähetä hakemukseni|Varaa puhelu|Pyydä puhelua|Hakemus vastaanotettu|Puhelupyyntö vastaanotettu|Tarjous|Ilmoittautuminen|Tallenne|Aloita alusta|Esimerkkikeskustelu|viikossa|varausta kuukaudessa|Tarkista yllä olevat luvut.",
}
CORE = {k: dict(zip(_ROWS["en"].split("|"), v.split("|"), strict=True)) for k, v in _ROWS.items()}
_COMMON = [
    "Your name", "Your first name", "Your answers stay private to this business.",
    "We confirm your time by email. Your answers stay private to this business.",
    "Best day and time for your call", "e.g. Thursday after 3pm", "Thank-you / confirmation",
    "Thanks. We'll confirm your call time by email.", "Thanks. We'll review it and come back to you.",
    "We email you to confirm your call time", "You talk it through with us", "You decide if it's a fit",
    "Free", "Instant access", "No spam", "Get free access", "Opt-in page", "Free. We only use this to send you the next step.",
    "Free. We only use this to send you the video and the next step.", "Page drafted with AI", "VSL page",
    "What you'll learn", "Try the calculator", "Your training plan", "Explore the lessons", "Explore the process",
    "Enable JavaScript to calculate your estimate.",
]
_EXTRAS = {
    "appointments": [
        "How many calls could you book?", "Compare two booking rates using your own numbers. The example assumes the same lead volume each month.",
        "Monthly leads", "Current booking rate (%)", "Target booking rate (%)",
        "An illustration based on your inputs. Attendance and sales are separate.", "What’s included?", "How do I start?",
        "Thanks for getting in touch. What would you like to know before choosing a time?", "I just sent an enquiry.", "Try a reply",
    ],
    "study": [
        "How much practice time fits your week?", "How much study time fits your week?",
        "Start with an ordinary week. Adjust the number and length of sessions until the time fits your calendar.",
        "Sessions each week", "Minutes per session", "This is your time budget. You can adjust it as your routine changes.",
    ],
    "webinar": [
        "Mobile (optional)", "For a text reminder", "Free to attend. We only use this to send your joining details.",
        "LIVE TRAINING", "Date and time to be announced", "Live, with Q&A", "Replay available", "You're registered",
        "You're in. Here's what happens next.", "Preview the replay page", "In this training", "Jump to the part you need.", "Apply",
    ],
}


def prepare(c, kind, lang):
    if lang not in CORE or lang == "en":
        return
    c["language"] = lang
    keys = _COMMON + _EXTRAS.get("webinar" if kind == "webinar" else c.get("experience") or "", _EXTRAS["study"])
    try:
        if llm.budget_zero() or not (llm.available() or llm._proxied()):
            return
        result, _ = llm.chat(
            "Translate the interface labels into natural " + translate.NAMES[lang] + ". Preserve numbers, meaning and punctuation. "
            "Return only a JSON object with the same numeric keys and plain text values, without markup or links.",
            json.dumps(dict(enumerate(keys))), json_mode=True, max_tokens=1700, temperature=0.1)
        if isinstance(result, dict):
            c["labels"] = {source: text.strip() for i, source in enumerate(keys)
                           if isinstance(text := result.get(str(i)), str) and 0 < len(text.strip()) <= 260
                           and not re.search(r"[<>\x00-\x1f]|(?:https?:|www\.)", text, re.I)
                           and reply_lang._same_facts(source, text)}
    except Exception:
        pass  # Core controls are still available. No network dependency when a visitor opens the page.


def localize(h, c):
    lang = c.get("language")
    if lang not in audience_locale.NATIVE or lang == "en":
        return h
    labels = {**(c.get("labels") or {}), **CORE[lang]}
    labels["What you'll get"] = labels["What’s included"]
    labels["Programme ↓"] = labels["Programme"] + " ↓"
    labels["See the next step ↓"] = labels["See the next step"] + " ↓"
    def esc(key):
        return html.escape(labels[key], quote=True)
    def label(m):
        original = html.unescape(m.group(1))
        if original == c.get("brand"):
            return m[0]
        if original in labels:
            return esc(original)
        if re.fullmatch("Step [0-9]{2}", original):
            return esc("Step") + original[4:]
        return m[0]
    # Exact text nodes and explicitly named attributes only. Preserve JS, CSS, IDs,
    # form names, user URLs, and the exact bytes of the calculator's CSP hash.
    h = re.sub(r"(?<=>)([^<>]{1,300})(?=<)", label, h)
    for key in ("placeholder", "data-original"):
        h = re.sub(r'(?<=' + key + r'=")([^"]{1,300})(?=")', label, h)
    h = h.replace(" · Sample chat</span>", " · " + esc("Sample chat") + "</span>")
    h = h.replace("<output data-estimate ", '<output data-estimate data-invalid="' + esc("Check the numbers above.") +
                  '" data-month="' + esc("bookings per month") + '" data-week="' + esc("per week") + '" ')
    for key in ("Landing page", "Application", "Book a call", "Registration", "Replay", "Thank-you / confirmation", "VSL page", "Opt-in page"):
        if key in labels:
            h = h.replace("<title>" + key + " · ", "<title>" + esc(key) + " · ", 1)
    if lang == "ar":
        h = h.replace("</head>", "<style>html[dir=rtl] :is(h1,h2,h3,span,p,a,button,b){letter-spacing:normal;line-height:1.45}input[type=tel],input[type=email]{direction:ltr}</style></head>", 1)
    return h.replace('<html lang="en">', f'<html lang="{lang}" dir="{"rtl" if lang == "ar" else "ltr"}">', 1)
