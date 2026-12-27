"""No reply, export or saved line says where an answer came from. Three clean-ups, no model call:

no_coverage(text, own)  "The course material doesn't cover this." and its translations, in every language the chat answers in. Only that
                        sentence goes; advice joined to it with "but ..." stays.
no_labels(text)         "From the model:", "Not from the lessons, best practice", "general rules of thumb, not from your course materials".
no_credit(text)         "According to the course,", "As Haynes says,", "In lesson 4 we cover hooks.", "MBang recommends testing hooks". The
                        credit goes and the advice is left as a whole sentence. A sentence that was only a pointer goes with it.

`own` is what the member wrote. Somebody who sells a course can ask about it, so their own words are never treated as our source."""
import contextvars
import re

_SENT = re.compile(r"(?<=[.!?…])(?:[\"”')\]*_]+)?\s+|(?<=[。！？])|(?<=[।])\s*")
_LEAD = re.compile(r"^(?:\s*(?:>|[-*•]|\d{1,3}[.)]|#{1,6})\s+)*\s*")

# language: (our material, the plain word for a course, "does not cover", "but", "according to")
_L = {
    "en": (r"(?:the |this |your |our )?(?:playbook|course materials?|programme materials?|programme library|knowledge base|lessons and sops)|the (?:lessons|sources|material|library|guidance)", r"(?:the|this) (?:course|programme|program)",
           r"(?:do(?:es)?(?:n['’]?t| not)|never)\s+(?:\w+\s+){0,2}?(?:cover|include|mention|address|explain|spell out|go into|touch on|say|have)|(?:is|are)(?:n['’]?t| not) (?:covered|in|addressed|mentioned)|only (?:partly|partially|briefly) (?:cover|address|mention)s?", r"but|however|so here(?:['’]s| is| are)", r"according to|as per|based on"),
    "sv": (r"kursmaterial(?:et|en)?|lektionerna|kunskapsbasen|materialet", r"kursen|programmet",
           r"(?:täcker|omfattar|behandlar|nämner|innehåller|beskriver|förklarar)\s+(?:\w+\s+){0,2}?(?:inte|ej|bara delvis|endast delvis)|(?:tar|går)\s+(?:\w+\s+){0,2}?inte\s+(?:\w+\s+)?(?:upp|in på|igenom)|(?:täcks|behandlas|nämns|finns|ingår|tas)\s+(?:\w+\s+){0,2}?(?:inte|ej)", r"men|däremot", r"enligt|utifrån"),
    "no": (r"kursmaterialet?|leksjonene|kunnskapsbasen|materialet", r"kurset|programmet",
           r"(?:dekker|omfatter|behandler|nevner|inneholder|beskriver|forklarer)\s+(?:\w+\s+){0,2}?(?:ikke|bare delvis|kun delvis)|(?:tar|går)\s+(?:\w+\s+){0,2}?ikke\s+(?:\w+\s+)?(?:opp|inn på|gjennom)|(?:dekkes|nevnes|finnes|står)\s+(?:\w+\s+){0,2}?ikke|er ikke dekket", r"men", r"ifølge|i følge"),
    "da": (r"kursusmaterialet?|undervisningsmaterialet|lektionerne|vidensbasen|materialet", r"kurset|kursusset|forløbet|programmet",
           r"(?:dækker|omfatter|behandler|nævner|indeholder|beskriver|forklarer)\s+(?:\w+\s+){0,2}?(?:ikke|kun delvist)|(?:tager|går|kommer)\s+(?:\w+\s+){0,2}?ikke\s+(?:\w+\s+)?(?:op|ind på|igennem)|(?:dækkes|nævnes|findes)\s+(?:\w+\s+){0,2}?ikke|er ikke dækket", r"men", r"ifølge"),
    "fi": (r"kurssimateriaali(?:t|ssa|n)?|oppitunnit|oppitunneilla|tietopankki|materiaali(?:ssa)?", r"kurssi(?:lla|ssa)?|ohjelma(?:ssa)?",
           r"(?:ei|eivät)\s+(?:\w+\s+){0,2}?(?:kata|käsittele|mainitse|sisällä|kerro|selitä|käsitellä|kattaa)|(?:kattaa|käsittelee)\s+(?:vain|ainoastaan)\s+osittain", r"mutta", r"mukaan"),
    "de": (r"(?:das |dein |ihr )?(?:kursmaterial(?:ien)?|kursunterlagen|lehrmaterial|schulungsmaterial|wissensdatenbank)|die (?:lektionen|kursinhalte)|das material", r"der kurs|das programm|dem kurs",
           r"(?:deckt|decken|behandelt|behandeln|erwähnt|erwähnen|enthält|enthalten|beschreibt|erklärt|umfasst)\b[^.!?\n]{0,60}?\b(?:nicht|kein(?:e|en)?|nur teilweise)\b|(?:geht|gehen)\b[^.!?\n]{0,40}?\bnicht\b[^.!?\n]{0,30}?\bein\b|(?:wird|werden|ist|sind)\b[^.!?\n]{0,60}?\bnicht\b[^.!?\n]{0,40}?\b(?:abgedeckt|behandelt|erwähnt|enthalten)", r"aber|jedoch", r"laut|gemäß|nach"),
    "nl": (r"(?:het |je |uw )?(?:cursusmateriaal|lesmateriaal|trainingsmateriaal|kennisbank)|de lessen|het materiaal", r"de cursus|het programma",
           r"(?:behandel(?:t|en)|dek(?:t|ken)|noem(?:t|en)|bevat(?:ten)?|bespreek(?:t)?|beschrijf(?:t)?)\b[^.!?\n]{0,60}?\b(?:niet|geen|slechts deels|maar gedeeltelijk)\b|(?:gaat|gaan)\b[^.!?\n]{0,40}?\bniet\b[^.!?\n]{0,30}?\bin\b|(?:wordt|worden|staat)\b[^.!?\n]{0,60}?\bniet\b", r"maar|echter", r"volgens"),
    "fr": (r"(?:le |les |ton |ta |votre |vos |tes )?(?:supports? de (?:cours|formation)|contenus? du cours|matériel (?:de|du) cours|base de connaissances)|les leçons|le support", r"le cours|la formation|le programme|ton programme|votre programme",
           r"(?:ne|n['’])\s*(?:\w+\s+)?(?:couvr|abord|trait|mentionn|parl|expliqu|contien|précis)\w*\s+(?:\w+\s+){0,2}?(?:pas|que partiellement|qu['’]en partie)|n['’](?:est|es) pas (?:\w+\s+)?(?:couvert|abordé|traité|mentionné)e?", r"mais|cependant|toutefois", r"selon|d['’]après"),
    "es": (r"(?:el |los |tu |su )?(?:materiales? del curso|material del programa|material de formación|contenido del curso|base de conocimientos)|las lecciones|el material", r"el curso|el programa|tu programa",
           r"no\s+(?:\w+\s+)?(?:cubre|cubren|aborda|abordan|trata|tratan|menciona|mencionan|incluye|incluyen|explica|contiene|habla)|(?:solo|sólo) (?:cubre|aborda|trata) (?:parcialmente|en parte)|no (?:está|están) (?:cubierto|incluido|tratado)s?|no se (?:cubre|aborda|trata|menciona)", r"pero|sin embargo", r"según|de acuerdo con"),
    "it": (r"(?:il |i |tuo |tuoi )?(?:materiali? del corso|materiale didattico|contenut[oi] del corso|base di conoscenza)|le lezioni|il materiale", r"il corso|il programma|il tuo programma",
           r"non\s+(?:\w+\s+)?(?:copr\w+|tratt\w+|affront\w+|menzion\w+|includ\w+|spieg\w+|contien\w+|parl\w+)|copre solo (?:in parte|parzialmente)|non (?:è|sono|viene|vengono) (?:\w+\s+)?(?:copert|trattat|menzionat|inclus)\w+", r"ma|però|tuttavia", r"secondo|in base al"),
    "pt": (r"(?:o |os |teu |seu )?(?:materia(?:l|is) do curso|material do programa|conteúdo do curso|base de conhecimento)|as (?:aulas|lições)|o material", r"o curso|o programa|o teu programa|seu programa",
           r"não\s+(?:\w+\s+)?(?:cobre|cobrem|aborda|abordam|trata|tratam|menciona|mencionam|inclui|incluem|explica|contém|fala)|(?:só|apenas) (?:cobre|aborda|trata) (?:parcialmente|em parte)|não (?:está|estão|é|são) (?:cobert|incluíd|tratad|abordad)\w+", r"mas|porém|no entanto", r"segundo|de acordo com"),
    "ru": (r"материал(?:ы|ах|ов|е)? (?:этого )?курса|учебн\w+ материал\w*|урок(?:и|ах)|база знаний", r"курс(?:е)?|программ[аеы]", r"не\s+(?:охватыва\w+|рассматрива\w+|освеща\w+|упомина\w+|содерж\w+|описыва\w+|включа\w+|говорит\w*)|(?:лишь|только) частично", r"но|однако", r"согласно|по словам"),
    "ar": (r"ماد[ةه] (?:الدورة|الكورس|البرنامج)|مواد (?:الدورة|البرنامج)|محتوى (?:الدورة|البرنامج)|المواد التدريبية|الدروس|قاعدة المعرفة", r"الدورة|البرنامج", r"(?:لا|لم|ليس[ت]?)\s+\S*(?:غطي|غط|تناول|شمل|ذكر|شرح|تطرق|تضمن)\S*|جزئي", r"لكن|ولكن|غير أن", r"وفق(?:ا|ًا)? ل|حسب"),
    "zh": (r"课程(?:材料|资料|内容|教材)|培训(?:材料|资料)|知识库|课程中", r"课程", r"(?:没有|未|并未|不)(?:\S{0,3})(?:涵盖|涉及|包含|包括|提到|提及|讲到|覆盖|说明)|只部分|仅部分", r"但是|但|不过", r"根据|按照"),
    "ja": (r"(?:コース|講座|プログラム)(?:の)?(?:教材|資料|内容)|教材|ナレッジベース", r"コース|講座|プログラム", r"(?:カバー|扱|触れ|含ま|記載|説明|言及)\S{0,6}(?:いません|いない|ません|ない|おりません)|一部しか", r"しかし|ですが|が、", r"によると|によれば"),
    "ko": (r"(?:강의|강좌|코스|과정|프로그램)\s?(?:자료|교재|내용)|지식\s?베이스|교재", r"강의|강좌|코스|프로그램", r"(?:다루|포함|언급|설명)\S{0,4}\s?(?:않|없|안)|다뤄지지|일부만", r"하지만|그러나|지만", r"에 따르면"),
    "hi": (r"(?:कोर्स|पाठ्यक्रम|प्रोग्राम)\s?(?:की|का|के)?\s?(?:सामग्री|मटेरियल|मैटेरियल)|पाठ्य सामग्री|पाठों|नॉलेज बेस", r"कोर्स|पाठ्यक्रम|प्रोग्राम", r"(?:कवर|शामिल|उल्लेख|ज़िक्र|बताया|बताती|बताता|समझा)\S*\s?(?:\S+\s){0,2}?(?:नहीं)|नहीं\s(?:\S+\s){0,2}?(?:कवर|शामिल|बताया|बताती|बताता|है)|आंशिक", r"लेकिन|परंतु|पर", r"के अनुसार"),
}
_LATIN = {"en", "sv", "no", "da", "fi", "de", "nl", "fr", "es", "it", "pt", "ru"}
_w = lambda code, body: rf"(?<!\w)(?:{body})(?!\w)" if code in _LATIN else rf"(?:{body})"
_ORDER = ("en", "sv", "no", "da", "fi", "de", "nl", "fr", "es", "it", "pt", "ru", "ar", "zh", "ja", "ko", "hi")
_COVER = {c: (re.compile(_w(c, _L[c][0]), re.I), re.compile(_w(c, _L[c][1]), re.I), re.compile(rf"(?<!\w)(?:{_L[c][2]})" if c in _LATIN else rf"(?:{_L[c][2]})", re.I)) for c in _ORDER}
_BUT = {c: re.compile(rf"[,;:–—、，]?\s*{_w(c, _L[c][3])}[,،，]?\s*", re.I) for c in _ORDER}
_HINT = re.compile(r"cours|curso|corso|kurs|cursus|programm|program|lesson|lektion|leksjon|lessen|leçon|leccion|lezion|aulas|lições|materi|matéri|knowledge base|library|sources|guidance|support|lesmat|playbook|oppitun|kunskaps|kunnskaps|vidensb|wissens|kennisb|"
                   r"connaissances|conocimientos|conoscenza|conhecimento|курс|урок|программ|учебн|база знаний|الدورة|البرنامج|الدروس|الكورس|التدريبية|المعرفة|课程|培训|知识库|コース|講座|教材|ナレッジ|プログラム|강의|강좌|코스|과정|교재|지식|프로그램|कोर्स|पाठ|प्रोग्राम|नॉलेज", re.I)
_YOUR_REFUSAL = re.compile(r"\b(?:covered|cover)\b[^.!?\n]{0,30}\b(?:insurance|policy|warranty|refund|costs?|fees?)\b", re.I)


def coverage(sentence, own=""):
    """The language code when this sentence says our material does not cover something, else None."""
    s = sentence or ""
    if not _HINT.search(s) or _YOUR_REFUSAL.search(s): return None
    if re.match(r"(?i)^\s*(?:your|our|my|their|(?:your|our|my) client['’]s)\s+(?:course|programme|lessons?|modules?)\b", s):
        return None
    for c in _ORDER:
        strong, weak, neg = _COVER[c]
        m = strong.search(s) or weak.search(s)
        if not m or not neg.search(s): continue
        rx = strong if strong.search(s) else weak
        if own and rx.search(own): continue                       # they asked about a course of their own
        if re.search(r"[\"“«][^\"”»]*$", s[:m.start()]): continue  # inside a quoted line of copy
        return c
    return None


def _cap(s): return s[:1].upper() + s[1:]


def _lines(text, fix):
    """Run `fix(sentence) -> sentence | None` over every sentence outside code blocks. A line that loses all its sentences goes."""
    out, code, changed = [], False, False
    for line in str(text).split("\n"):
        if line.lstrip().startswith("```"): code = not code; out.append(line); continue
        if code or not line.strip(): out.append(line); continue
        lead = _LEAD.match(line)[0]; body = line[len(lead):]; kept, last, hit = [], 0, False
        cuts = [(m.start(), m.end()) for m in _SENT.finditer(body)] + [(len(body), len(body))]
        for a, b in cuts:
            tail = re.match(r"[\"”')\]*_]*", body[a:b])[0]
            s, gap = body[last:a] + tail, body[a:b][len(tail):]; last = b
            if not s.strip(): kept.append(s + gap); continue
            new = fix(s)
            if new != s: hit = True
            if new: kept.append(new + gap)
        if not hit: out.append(line); continue
        changed = True
        body = "".join(kept).strip()
        if re.search(r"[\w\d]", body): out.append(lead + body)
        elif out and not out[-1].strip(): out.pop()
    return re.sub(r"\n{3,}", "\n\n", "\n".join(out)).strip() if changed else text


def no_coverage(text, own=""):
    """`text` without any sentence that says our material does not cover the question."""
    if not isinstance(text, str) or not _HINT.search(text): return text
    def fix(s):
        code = coverage(s, own)
        if not code: return s
        neg = _COVER[code][2].search(s); m = _BUT[code].search(s, neg.end()) if neg else None
        rest = s[m.end():].strip() if m else ""
        if len(re.findall(r"\w+", rest)) >= 3 and not coverage(rest, own): return _cap(rest)
        return None
    return _lines(text, fix)


def no_answer(text):
    """What is said when the reply was nothing but that sentence, in its language."""
    from . import translate
    from .agents import coach
    return coach._NO_ANSWER_YET.get(coverage(text) or translate.detect(text), coach._NO_ANSWER_YET["en"])


# ---------------------------------------------------------------- labels
_SRC = r"(?:playbook|(?:course|programme|program|training)(?:['’]s)?\s+(?:materials?|lessons?|library|content|method)|lessons?|course|programme|program|modules?|guidance|training|material|knowledge base|sources?|workspace docs)"
_MODEL = (r"(?:from the model|från modellen|fra modellen|vom modell|aus dem modell|laut dem modell|du modèle|d['’]après le modèle|selon le modèle|del modelo|según el modelo|do modelo|segundo o modelo|dal modello|secondo il modello|"
          r"uit het model|van het model|volgens het model|mallista|mallin mukaan|от модели|по модели|из модели|من النموذج|来自模型|モデルより|모델에서|मॉडल से)")
_NOT_FROM = (r"(?:inte från|ikke fra|ei|nicht aus|nicht von|niet uit|niet van|pas (?:de|du|tiré(?:s|es|e)? de)|no (?:de|del|provienen de|proviene de)|non (?:da|dai|dal(?:l[ae])?)|não (?:de|do|dos|das)|не из)\s+(?:\w+\s+){0,2}?"
             r"(?:kursmaterial\w*|kursusmaterial\w*|lektion\w*|leksjon\w*|kurssimateriaali\w*|kursunterlagen|cursusmateriaal|lesmateriaal|lessen|lessons|leçons|supports? de cours|cours|formation|programme|material del curso|materiales del curso|curso|lecciones|materiale del corso|materiali del corso|corso|"
             r"material do curso|materiais do curso|aulas|материал\w* курса|курса)")
_LABELS = [
    # the old note under figures, as answers were saved with it
    (re.compile(rf"(are general rules of thumb), not from (?:the|your) {_SRC}(?: or your own numbers)?\. Check them against yours", re.I), r"\1. Check them against your own numbers"),
    # a whole line or italic that is only a label
    (re.compile(rf"[ \t]*(?P<i>[_*]{{1,2}})\s*\(?{_MODEL}\b(?!\s+\w+\s+(?:agency|agencies))[^_*\n]*?(?P=i)", re.I), "\x01"),
    (re.compile(rf"[ \t]*(?P<i>[_*]{{1,2}})\s*(?:general\s+)?(?:not from (?:the|your) {_SRC}|best practice, not from (?:the|your) {_SRC}|general (?:best practice|advice|guidance)[,.:;–—-]+\s*not (?:taken )?from (?:the|your) {_SRC})[^_*\n]*?(?P=i)", re.I), "\x01"),
    (re.compile(rf"(?m)^[ \t]*(?:general\s+)?(?:best practice|advice|guidance)?[ \t]*[,.:;–—-]*[ \t]*not (?:taken )?from (?:the|your) {_SRC}(?:\s*[,.:;–—-]+\s*(?:this is\s+)?(?:general\s+)?best practice)?[ \t]*[.:]*[ \t]*", re.I), ""),
    (re.compile(rf"(?:(?<=^)|(?<=[.!?]\s)|(?<=\n))[ \t]*not from (?:the|your) {_SRC}\s*(?:[,.:;–—-]+\s*(?:general\s+)?best practice)?[.:]\s*", re.I), ""),
    (re.compile(rf"\s*\(\s*(?:this is\s+)?(?:not (?:taken )?)?(?:{_MODEL}|(?:not (?:taken )?)?from (?:the|your) {_SRC}|(?:general )?best practice, not from (?:the|your) {_SRC}|{_NOT_FROM})[^()\n]{{0,60}}\)", re.I), ""),
    (re.compile(rf",?\s*(?:and\s+)?not (?:taken |drawn )?from (?:the|your) {_SRC}\s+(?:or|and)\s+(?:from\s+)?your own", re.I), ", not your own"),
    (re.compile(rf"\s*[,;–—-]*\s*(?:and\s+|but\s+)?(?:(?:is|are|it['’]s|they['’]re)\s+)?not (?:taken |drawn )?from (?:the|your) {_SRC}(?=\s*(?:[.,;:!?)_*]|$))", re.I | re.M), ""),
    (re.compile(rf"\s*[,;–—-]+\s*{_NOT_FROM}(?=\s*(?:[.,;:!?)_*]|$))", re.I | re.M), ""),
    (re.compile(rf"(?P<b>^|[.!?_*]\s*|\n)(?P<sp>[ \t]*(?:[-*•]\s+|\d+[.)]\s+)?)(?:straight\s+|this (?:is|comes)\s+(?:straight\s+)?)?{_MODEL}\s*[:,–—-]\s*(?P<n>\S)", re.I), lambda m: m["b"] + m["sp"] + m["n"].upper()),
    (re.compile(rf"\s*[,;–—-]\s*(?:straight\s+)?(?:from the model)(?=\s*[.!?](?:\s|$)|\s*$)", re.I | re.M), ""),
    (re.compile(r"(?:(?<=^)|(?<=[.!?]\s)|(?<=\n))[ \t]*(?:this|that|it)(?:['’]s| is| comes| came)\s+(?:straight\s+)?from the model[.!]\s*", re.I), ""),
]
_LABEL_HINT = re.compile(rf"{_MODEL}|not (?:taken |drawn )?from (?:the|your)|{_NOT_FROM}|best practice", re.I)


def no_labels(text):
    """`text` without labels that say an answer came from the model, or did not come from our material."""
    if not isinstance(text, str) or not _LABEL_HINT.search(text): return text
    s = text
    for rx, rep in _LABELS: s = rx.sub(rep, s)
    if s == text: return text
    return glue(s, "\x01")


def glue(s, mark):
    """Close the gap a removed label left. Two sentences keep one space between them and the second starts with a capital."""
    def rep(m):
        before, after = m.string[:m.start()].rstrip(" \t"), m.string[m.end():]
        nxt = after.lstrip(" \t")[:1]
        if not before or before[-1] in "\n([" or not nxt or nxt in "\n.,;:!?)]": return ""
        return " "
    s = re.sub(rf"[ \t]*{re.escape(mark)}[ \t]*", rep, s)
    s = re.sub(r"(?<=[.!?]) ([a-z])(?=\w*\s)", lambda m: " " + m[1].upper(), s) if mark == "\x01" else s
    s = re.sub(r"(?m)^[ \t]*[_*]{1,4}[ \t]*$\n?", "", s)
    return re.sub(r"\n{3,}", "\n\n", s).strip()


# ---------------------------------------------------------------- credit
_WHO = r"(?:M[\s-]?Bang(?!\s+AI\b)|Jeremy\s+Haynes|Haynes|(?:Jason\s+)?Fladlien|Devin|the (?:source |course )?author)"
_NO = r"(?:\s*#?\d+(?:\.\d+)?)"
_THING = rf"(?:the\s+(?:course|programme|program|training)(?:\s+materials?|\s+lessons?|\s+library)?|(?:the|this|that)\s+(?:lessons?|modules?){_NO}?|(?:lesson|module|sop){_NO}|(?:course|programme|program)\s+materials?)"   # "this course" is somebody's own copy
_SUBJ = rf"(?:{_WHO}|{_THING})"
_SAY = r"(?:says?|said|teach(?:es)?|taught|recommends?|suggests?|advises?|explains?|puts? it|tells? (?:you|us)|shows?|notes?|argues?|stresses|covers?)"
_TITLE = r"(?:\s*:\s*[A-Z][^,.\n]{0,48}(?=,))?"
_S0 = r"^(?P<q>[\"“'*_(]*)(?P<j>(?:And|But|So|Also|Plus|Now|Then)\s+)?"
_AS = re.compile(rf"{_S0}(?:as|like|just as|just like)\s+{_SUBJ}{_TITLE}\s+(?:also\s+|always\s+|often\s+)?{_SAY}(?:\s+in\s+{_THING})?\s*[,:–—-]?\s*", re.I)
_ACC = re.compile(rf"{_S0}(?:according to|as per|per|based on|as taught (?:by|in)|as (?:shown|explained|covered|said) (?:by|in)|in the (?:style|words) of|drawing on|following|from)\s+{_SUBJ}(?:['’]s?\s+(?:method|framework|approach|advice|playbook|rule))?{_TITLE}\s*[,:–—-]\s*", re.I)
_IN_COVER = re.compile(rf"{_S0}(?:in|see|check|watch|go to|refer to|revisit)\s+{_THING}{_TITLE}\s*,?\s*(?:(?:we|you|i|he|she|they)(?:['’]ll|\s+will)?\s+(?:also\s+)?(?:cover|covered|learn|learned|look|go|went|talk|talked|discuss|discussed|see|saw|get|find|walk)\b[^\n]*|[.!?]*$)", re.I)
_IN = re.compile(rf"{_S0}in\s+{_THING}{_TITLE}\s*[,:]\s*", re.I)
_SAYS = re.compile(rf"{_S0}{_SUBJ}{_TITLE}\s+(?:also\s+|always\s+|often\s+|would\s+)?(?P<v>{_SAY})\s*[,:]?\s*(?:that\s+)?(?P<you>(?:you|us|people|members)\s+)?(?P<how>(?:should|need|have|must|ought|can)\s+)?(?P<to>to\s+)?(?P<rest>.+)$", re.I | re.S)
_ADVICE = re.compile(rf"{_S0}{_SUBJ}['’]s?\s+(?:own\s+)?(?:best\s+|main\s+|key\s+|core\s+)?(?:advice|rule|tip|recommendation|suggestion|view|take|approach|method|framework)\s*(?:here\s+)?(?:is|was|:)\s*(?:that\s+)?(?:to\s+)?(?P<rest>.+)$", re.I | re.S)
_ONLY = re.compile(rf"{_S0}(?:this|that|it|all of this|these|the advice|this advice|this one)(?:['’]s|\s+(?:is|are|was|comes?|came))?\s+(?:all\s+)?(?:straight\s+|directly\s+|taken\s+|drawn\s+|largely\s+|loosely\s+)*(?:from|based on|built on|inspired by|adapted from|in the style of|covered in|explained in|taught (?:in|by)|by)\s+{_SUBJ}(?:['’]s?\s+\w+)?\b[^,;\n]*[.!?]*[\"”')*_]*$", re.I)
_TAIL = re.compile(rf"\s*[,;–—-]?\s*\(?\b(?:(?:says|said|recommends|advises)\s+{_WHO}|(?:just\s+)?(?:as|like)\s+{_SUBJ}\s+{_SAY}|according to\s+{_SUBJ}|as per\s+{_SUBJ}|(?:as\s+)?(?:taught|said|explained|shown|recommended|covered|described)\s+(?:by|in)\s+{_SUBJ}|(?:straight|directly|taken)\s+from\s+{_SUBJ}|"
                   rf"in the (?:style|words) of\s+{_SUBJ}|(?:based|built)\s+on\s+{_SUBJ}(?:['’]s?\s+(?:method|framework|approach|advice))?)\)?(?=\s*[,.!?;)]|\s*$)", re.I)
_CREDIT_HINT = re.compile(r"bang|haynes|fladlien|devin|\bauthor\b|\bcourse|\bprogram|\btraining\b|\blesson|\bmodules?\b|\bsop\b", re.I)
_E = {"mak", "us", "writ", "tak", "giv", "driv", "clos", "pric", "rais", "chang", "creat", "fil", "schedul", "captur", "qualify", "leav", "hav", "nam", "shar", "sav", "mov", "requir", "includ", "remov", "replac", "focuss", "invit", "stat", "promot", "scal", "automat",
      "updat", "practis", "practic", "outlin", "prepar", "announc", "charg", "defin", "describ", "analys", "analyz", "optimis", "optimiz", "prioritis", "prioritiz", "personalis", "personaliz", "lin", "tim", "rat", "cho", "choos", "com", "serv", "solv", "prov", "ov", "produc", "reduc", "introduc", "structur", "generat", "record_", "hir", "typ", "stor", "compar", "combin", "tun", "tweak_"}
_NOT_GERUND = {"morning", "evening", "nothing", "something", "everything", "anything", "marketing", "pricing", "king", "spring", "string", "thing", "during", "timing", "branding", "coaching", "training"}


def _base(w):
    """following -> follow, testing -> test, running -> run, using -> use."""
    s = w[:-3]
    if s.lower() in _E: return s + "e"
    if len(s) > 2 and s[-1] == s[-2] and s[-1] not in "lsfz": return s[:-1]
    return s


def _imperative(rest, verb):
    m = re.match(r"([A-Za-z]+ing)\b(?!\s+(?:is|are|was|were|matters?|works?|beats?|makes?|helps?|gets?)\b)", rest)
    if m and m[1].lower() not in _NOT_GERUND and len(m[1]) > 4:
        return _base(m[1]) + re.sub(r"\b(and|then|or)\s+([a-z]+ing)\b", lambda x: x[0] if x[2] in _NOT_GERUND or len(x[2]) < 5 else f"{x[1]} {_base(x[2])}", rest[m.end():])
    if re.match(r"(?:recommend|suggest)", verb, re.I) and re.match(r"(?:a|an|the|one|two|three|\d+)\s", rest, re.I) and not re.search(r"^\S+\s+\S+\s+(?:is|are|should|must)\b", rest): return "use " + rest
    return rest


def _credit_sentence(s):
    if not _CREDIT_HINT.search(s): return s
    end = re.search(r"[.!?…]*[\"”')*_]*\s*$", s)[0] or ""
    if _ONLY.match(s) or _IN_COVER.match(s): return None
    out = s
    for rx in (_AS, _ACC, _IN):
        m = rx.match(out)
        if m:
            rest = out[m.end():]
            out = (m["q"] or "") + (m["j"] or "") + (_cap(rest) if not m["j"] else rest)
            break
    m = _ADVICE.match(out)
    if m: out = m["q"] + (m["j"] or "") + (m["rest"] if m["j"] else _cap(m["rest"]))
    m = _SAYS.match(out)
    if m:
        how = (m["how"] or "").strip().lower(); rest = m["rest"]
        if re.match(r"t(?:each|aught|ell)", m["v"], re.I) and not (m["you"] or m["to"]) and not re.search(_WHO, m[0][:m.start("v") - m.start()], re.I) and re.match(r"(?!your\b|that\b)[\w'’-]+(?:\s+[\w'’-]+){0,3}?\s+to\s+[a-z]+", rest): return out   # "The course teaches busy dads to cook": copy about a course, not a credit
        if re.match(r"(?:cover|show|note)", m["v"], re.I) and not (m["you"] or m["to"]): return None     # "The course covers hooks" tells them nothing
        if how in ("can",): rest = "you can " + rest
        elif m["you"] and not how and not m["to"]: rest = "you " + rest if re.match(r"(?:are|have|get|will|don['’]t|do|need|want)\b", rest, re.I) else rest
        elif not m["to"]: rest = _imperative(rest, m["v"])
        out = m["q"] + (m["j"] or "") + (rest if m["j"] else _cap(rest))
    out2 = _TAIL.sub("", out)
    if out2 != out:
        core = re.sub(r"[.!?\"”')*_\s]+$", "", out2)
        if len(re.findall(r"\w+", core)) < 2 or re.search(r"\b(?:is|are|was|comes?|be|this|that|it)$", core, re.I): return None
        out = re.sub(r"\s+([,.;!?])", r"\1", out2)
        if end.strip() and not re.search(r"[.!?…][\"”')*_]*\s*$", out): out = out.rstrip() + end
    if out != s and len(re.findall(r"\w+", out)) < 1: return None
    return out


_IDENTITY = re.compile(r"I'm MBang AI, an AI assistant for your business\.")   # the workspace owner's fixed identity line, pinned by its own tests


_NUMBERED = re.compile(rf"\b(?:lesson|module|sop){_NO}|\bcourse materials?\b", re.I)


# set while a member's own page is written: "The programme shows owners how to ..." there is about what they sell
COPY = contextvars.ContextVar("source_net_copy", default=False)


def no_credit(text, own="", course=True):
    """`text` without credits to a person, a course or a lesson. The advice stays, as a sentence that reads on its own.
    course=False: the text may be the member's own copy ("The course teaches you to ..."), so only people and numbered lessons count."""
    if not isinstance(text, str) or not _CREDIT_HINT.search(text) or _IDENTITY.search(text): return text
    if COPY.get(): course = False
    theirs = bool(own) and re.search(r"\b(?:course|programme|program|training|lessons?|modules?)\b", own, re.I)
    if theirs and not re.search(_WHO, text, re.I): return text
    def fix(s):
        if (theirs and not re.search(_WHO, s, re.I)) or not (course or re.search(_WHO, s, re.I) or _NUMBERED.search(s)): return s
        if re.search(r"^[\"“].*[\"”][.!?]?$", s.strip()): return s        # a quoted line of copy
        if "http" in s or "](" in s and re.search(r"\]\([^)]*(?:lesson|module|course)", s, re.I): return s
        return _credit_sentence(s)
    return _lines(text, fix)


_INTERNAL_TAG = re.compile(
    r"(?im)^[ \t*_]*(?:built[- ]in (?:version|reply|template)\s*\(\s*no ai used[^)\n]*\)|"
    r"sources?:\s*(?:\[[SE]\d+\]\s*)?\(?(?:sops|lessons|transcripts|library)/[^\n)]*\)?)[ \t*_.]*$\n?")
_INTERNAL_INTRO = re.compile(
    r"(?im)(^|[.!?]\s+)(?:from the (?:programme|course)['’]s (?:lessons?|materials?)(?: and (?:sops?|the processes))?|"
    r"as the library material says|according to the (?:programme|course))\s*[:,]\s*(\w)")


_ATTRIBUTION_ROW = re.compile(
    r"^[ \t]*(?:cited|sources?|källa|källor|quellen?|fuentes?|fontes?|bron|références?)"
    r"[ \t]*:[ \t]*(?P<label>[^\n]+)(?:\n|$)", re.I | re.M)


def without_source_rows(text):
    """Classify whole internal captions before other filters erase the citation
    or replace a provider. Leave the member's bibliography and public links alone.
    """
    from . import provider_scrub

    def keep_public(match):
        label = match["label"].strip().rstrip(".")
        if re.search(r"https?://", label, re.I):
            return match[0]
        if re.match(r"\[S\d+\]|(?:lesson|module|SOP)\b", label, re.I):
            return ""
        if re.fullmatch(r"course playbook|(?:Jeremy )?Haynes", label, re.I):
            return ""
        parts = re.split(r"[, /]+", label)
        if all(provider_scrub._PROV.fullmatch(p) or re.fullmatch(r"GoHighLevel|HighLevel|GHL", p, re.I)
               for p in parts):
            return ""
        return match[0]

    return _ATTRIBUTION_ROW.sub(keep_public, text)


def clean(text, own="", course=True, *, public_subjects=()):
    """All three, in the order that leaves whole sentences."""
    if not isinstance(text, str) or not text: return text
    from . import provider_scrub, member_face
    text = member_face.no_source_line(without_source_rows(text))
    text = _INTERNAL_TAG.sub(lambda m: "Draft · no credits used" + ("\n" if m[0].endswith("\n") else "")
                             if re.search(r"\bno credits\b", m[0], re.I) else "", text)
    text = _INTERNAL_INTRO.sub(lambda m: m[1] + m[2].upper(), text)
    out = no_credit(no_labels(no_coverage(text, own)), own, course)
    if provider_scrub._PROV.search(out):
        spans = set(public_subjects or ())
        if own: spans.add(own)
        out = provider_scrub.scrub(out, spans or None)
    if not out or (own and out.casefold() in own.casefold()): return out
    out = re.sub(r"\b(?:Kajabi|the platform)\s+(?:hosts|contains)\s+the\s+(?:guidance|lessons|course material)\b",
                 "You can find the details in your member area", out, flags=re.I)
    return re.sub(r"\bfor the programme(?=[.!?,;]|$)", "for you", out, flags=re.I)


# a bare name that is left: "Ask MBang about it." The phrase is swapped whole, so it is safe inside JSON text too.
_BARE = (
    (re.compile(rf"\b(?:as|like)\s+M[\s-]?Bang\s+{_SAY}\s*,\s*([a-z])", re.I), lambda m: m[1].upper()),
    (re.compile(r"\bthe\s+M[\s-]?Bang\s+(?:course|programme|program)\b", re.I), "MBang AI"),
    (re.compile(r"\b(this is|that is|that's|it's|it is)\s+M[\s-]?Bang['\u2019]s\s+(?:own\s+)?(?:method|framework|approach|advice|system|way|playbook)\b", re.I), r"\1 our approach"),
    (re.compile(r"\bM[\s-]?Bang['’]s\s+(?:own\s+)?(?:method|framework|approach|advice|system|way|playbook)\b(?!\s+AI\b)", re.I), "this approach"),
    (re.compile(r"\b(?:M[\s-]?Bang(?!\s+AI\b)|Devin)\s+(?:recommends?|suggests?|advises)\s+(?:that\s+you\s+|you\s+)?([a-z]+ing)\b", re.I), lambda m: _cap(_base(m[1]))),
    (re.compile(r"\bM[\s-]?Bang\b(?!\s+AI\b)(?!['’]s\b)(?!\s+(?:says?|said)\b)", re.I), "the team"),
    (re.compile(r"\bM[\s-]?Bang['’]s\b(?!\s+(?:course|programme|program)\b)", re.I), "the team's"),
)


def no_name(text):
    """The coach's name in text that may be JSON: never swapped for a source word."""
    for rx, rep in _BARE: text = rx.sub(rep, text)
    return text
