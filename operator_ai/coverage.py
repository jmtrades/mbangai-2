"""v7 items 7 and 8: "The course material doesn't cover this", in any language the chat answers in, is never something a member reads.

is_disclaimer(sentence)  True when the sentence says our own source material leaves something out.
strip(text, said="")     `text` without those sentences. A sentence the member wrote stays, and so does everything after ", but" in the same one.
shown(text, said="")     strip(), or an honest line in the reply's own language when nothing else was in it."""
import re

# (our material by its full name, the same said in one word, "covers", other verbs that say the same of a named source, the negation)
_L = {
    "en": (r"(?:course|programme|program|training|lesson)(?:['\u2019]s)?\s+(?:materials?|content|lessons?|library|notes)", r"(?:the|this|our)\s+(?:course|programme|lessons?|materials?|knowledge base|sources?)",
           r"cover(?:s|ed|ing)?|address(?:es)?|go(?:es)?\s+into|spell(?:s)?\s+out", r"includ\w+|mention\w*|contain\w*|explain\w*|say|says|have|has|give|gives",
           r"not|\w+n['\u2019]t|never|no|only\s+part(?:ly|ially)|nothing"),
    "sv": (r"kurs(?:material|inneh\u00e5ll|dokument)\w*|utbildningsmaterial\w*|programmaterial\w*|materialet\s+i\s+kursen", r"kursen|programmet|lektion(?:en|erna)|materialet|k\u00e4llorna|kunskapsbasen",
           r"t\u00e4ck(?:er|t|a|s)|omfattar|behandlar|g\u00e5r\s+igenom|(?:tar|tas)\s+(?:inte\s+|ej\s+)?upp", r"inneh\u00e5ller|n\u00e4mner|beskriver|f\u00f6rklarar|s\u00e4ger", r"inte|ej|inget|inga|ingen|aldrig|bara\s+delvis|endast\s+delvis|delvis"),
    "no": (r"kurs(?:materiale|innhold)\w*|undervisningsmateriale\w*|oppl\u00e6ringsmateriale\w*|materialet\s+i\s+kurset", r"kurset|programmet|leksjonen\w*|materialet|kildene|kunnskapsbasen",
           r"dekk(?:er|et|es|e)|omfatter|behandler|g\u00e5r\s+(?:ikke\s+)?gjennom|(?:tar|tas)\s+(?:ikke\s+)?opp", r"inneholder|nevner|beskriver|forklarer|sier", r"ikke|ingen|ingenting|aldri|bare\s+delvis|kun\s+delvis|delvis"),
    "da": (r"kursus(?:materiale|indhold)\w*|undervisningsmateriale\w*|materialet\s+i\s+kurset", r"kurset|programmet|lektionen\w*|lektionerne|materialet|kilderne|vidensbasen",
           r"d\u00e6kk(?:er|et|es|e)|omfatter|behandler|gennemg\u00e5r|kommer\s+(?:ikke\s+)?ind\s+p\u00e5", r"indeholder|n\u00e6vner|beskriver|forklarer|siger", r"ikke|ingen|intet|aldrig|kun\s+delvist|delvist"),
    "fi": (r"kurssi(?:materiaali|aineisto|sis\u00e4lt\u00f6|sis\u00e4ll\u00f6)\w*|koulutusmateriaali\w*|kurssin\s+(?:materiaali|aineisto|sis\u00e4lt\u00f6)\w*|oppimateriaali\w*", r"kurssi|kurssilla|ohjelma|oppitunnit|materiaali|aineisto|l\u00e4hteet",
           r"kata|kateta|k\u00e4sittele|k\u00e4sitell\u00e4|kattaa|k\u00e4sittelee|k\u00e4sittelev\u00e4t", r"sis\u00e4ll\u00e4|sis\u00e4lt\u00e4\u00e4|mainitse|mainitsee|kerro|selit\u00e4", r"ei|eiv\u00e4t|eik\u00e4|vain\s+osittain|osittain"),
    "de": (r"kurs(?:materialien|material|inhalte?|unterlagen)\w*|schulungs(?:material|unterlagen)\w*|lernmaterial\w*|programm(?:material|inhalte?)\w*|material(?:ien)?\s+(?:des|aus\s+dem)\s+(?:kurses|kurs|programms?)",
           r"(?:der|dieser|im)\s+kurs|(?:das|dieses|im)\s+programm|(?:die|den)\s+lektionen|(?:das|im)\s+material|(?:die|den)\s+(?:quellen|unterlagen)|(?:die\s+)?wissensdatenbank",
           r"deck(?:t|en)|abdeck(?:t|en)|abgedeckt|behandel(?:t|n)|(?:geht|gehen)\b[^.!?\n]{0,60}\bein", r"umfass(?:t|en)|enth\u00e4lt|enthalten|erw\u00e4hn(?:t|en)|erkl\u00e4r(?:t|en)|beschreib(?:t|en)|sag(?:t|en)",
           r"nicht|kein\w*|nichts|nie|nur\s+teilweise|nur\s+zum\s+teil|teilweise"),
    "nl": (r"cursus(?:materiaal|materialen|stof|inhoud)|les(?:materiaal|stof)|trainingsmateriaal|programmamateriaal|materiaal\s+van\s+de\s+(?:cursus|training)", r"(?:de|deze)\s+(?:cursus|lessen|bronnen|training)|(?:het|dit)\s+(?:programma|materiaal)|(?:de\s+)?kennisbank",
           r"dekt|dekken|gedekt|behandel(?:t|en|d)|(?:gaat|gaan)\b[^.!?\n]{0,60}\bin\s+op|komt\s+(?:niet\s+)?aan\s+bod", r"bevat(?:ten)?|omvat(?:ten)?|noem(?:t|en)|vermeld(?:t|en)|beschrijf(?:t)|zegt", r"niet|geen|niets|nooit|slechts\s+gedeeltelijk|maar\s+deels|gedeeltelijk|deels"),
    "fr": (r"(?:supports?|contenus?|mat\u00e9riel|mat\u00e9riaux|ressources?|documents?|modules?)\s+(?:de\s+la\s+|du\s+|de\s+|des\s+)(?:cours|formation|programme|le\u00e7ons)", r"(?:le|ce|la|cette)\s+(?:cours|programme|formation|base de connaissances|contenu)|les\s+(?:le\u00e7ons|sources|cours|contenus)",
           r"couvr(?:e|ent|ait)|couverte?s?|abord(?:e|ent|\u00e9e?s?)|trait(?:e|ent|\u00e9e?s?)", r"mentionn(?:e|ent)|contien(?:t|nent)|inclu(?:t|ent)|expliqu(?:e|ent)|parl(?:e|ent)|di(?:t|sent)", r"pas|aucun\w*|rien|jamais|que\s+partiellement|partiellement|qu['\u2019]en\s+partie"),
    "es": (r"materiales?\s+(?:de\s+la\s+|del\s+|de\s+)(?:curso|programa|formaci\u00f3n|lecciones)|contenidos?\s+del\s+(?:curso|programa)|recursos\s+del\s+curso", r"(?:el|este)\s+(?:curso|programa|material)|las\s+(?:lecciones|fuentes)|la\s+(?:formaci\u00f3n|base de conocimientos?)|los\s+materiales",
           r"cubr(?:e|en|ir)|cubiert[oa]s?|abarca[n]?|aborda[n]?|trata[n]?", r"incluy(?:e|en)|menciona[n]?|contien(?:e|en)|explica[n]?|habla[n]?|dice[n]?", r"no|ning\u00fan\w*|nada|nunca|solo\s+(?:en\s+parte|parcialmente)|s\u00f3lo\s+(?:en\s+parte|parcialmente)|parcialmente"),
    "it": (r"material[ei]\s+(?:del\s+|della\s+|di\s+)(?:corso|programma|formazione|lezioni)|contenut[oi]\s+del\s+(?:corso|programma)|dispense\s+del\s+corso", r"(?:il|questo)\s+(?:corso|programma|materiale)|le\s+(?:lezioni|fonti)|la\s+(?:formazione|base di conoscenza)|i\s+materiali",
           r"copr(?:e|ono)|copert[oaie]|tratta(?:no|t[oaie])?|affronta(?:no|t[oaie])?", r"includ(?:e|ono)|menziona(?:no)?|contien(?:e)|contengono|spiega(?:no)?|parla(?:no)?|dice", r"non|nessun\w*|nulla|niente|mai|solo\s+(?:in\s+parte|parzialmente)|parzialmente"),
    "pt": (r"materia(?:l|is)\s+(?:do\s+|da\s+|de\s+)(?:curso|programa|forma\u00e7\u00e3o|aulas)|conte\u00fados?\s+do\s+(?:curso|programa)", r"(?:o|este)\s+(?:curso|programa|material)|as\s+(?:aulas|li\u00e7\u00f5es|fontes)|a\s+(?:forma\u00e7\u00e3o|base de conhecimento)|os\s+materiais",
           r"cobr(?:e|em|ir)|cobert[oa]s?|abrang(?:e|em)|aborda[m]?|trata[m]?", r"inclu(?:i|em)|menciona[m]?|cont[\u00e9\u00ea]m|explica[m]?|fala[m]?|diz(?:em)?", r"n\u00e3o|nenhum\w*|nada|nunca|s\u00f3\s+(?:em\s+parte|parcialmente)|apenas\s+(?:em\s+parte|parcialmente)|parcialmente"),
    "ru": (r"материал\w*\s+(?:курса|программы|обучения|уроков)|учебн\w+\s+материал\w*|содержани\w+\s+(?:курса|программы)", r"(?:этот\s+)?курс(?:е)?|(?:эта\s+)?программ[аеу]|уроки|уроках|материал(?:ы|ах)|источник(?:и|ах)",
           r"охватыва\w+|освеща\w+|рассматрива\w+|раскрыва\w+", r"содерж\w+|упомина\w+|описыва\w+|объясня\w+|говор\w+|включа\w+", r"не|нет|ничего|лишь\s+частично|только\s+частично|частично"),
    "ar": (r"(?:مواد|محتوى|مادة|دروس)\s+(?:الدورة|البرنامج|التدريب|الكورس)|المواد\s+(?:التدريبية|التعليمية)", r"الدورة|البرنامج|الدروس|المواد|المصادر", r"تغطي|يغطي|تغط|يغط|تتناول|يتناول|تشمل|يشمل|تتطرق|يتطرق", r"تذكر|يذكر|تحتوي|يحتوي|تتضمن|يتضمن", r"لا|لم|ليس|ليست|جزئي\w*"),
    "hi": (r"(?:कोर्स|पाठ्यक्रम|प्रोग्राम|कार्यक्रम|प्रशिक्षण)\s+(?:की|के|का|में)?\s*(?:सामग्री|मटेरियल|कंटेंट|पाठ\w*)|पाठ्य\s*सामग्री", r"(?:यह\s+|इस\s+)?(?:कोर्स|पाठ्यक्रम|प्रोग्राम|कार्यक्रम)|सामग्री|स्रोत\w*", r"कवर|शामिल|चर्चा", r"उल्लेख|बताया|बताती|बताता|समझा\w*", r"नहीं|नही|आंशिक"),
}
_CJK = {"zh": (r"(?:课程|培训|教学|项目)(?:的)?(?:材料|资料|内容|教材)?|教材|课件|資料|課程(?:的)?(?:材料|內容|教材)?", r"(?:没有|沒有|并未|並未|未|不|只部分|仅部分)[^。！？\n]{0,6}?(?:涵盖|涵蓋|覆盖|覆蓋|包含|包括|涉及|提到|提及|讲到|讲解|說明|说明)"),
        "ja": (r"(?:コース|講座|研修|プログラム|レッスン|学習)(?:の)?(?:教材|資料|内容|素材)?|教材", r"(?:カバー|扱|含ま|触れ|網羅|記載|取り上げ|説明|言及)[^。！？\n]{0,8}?(?:いません|ません|ていない|ない|おらず)"),
        "ko": (r"(?:강의|코스|과정|교육|프로그램|수업)\s*(?:자료|내용|교재)?(?:은|는|이|가|에|에는|에서|에서는)?|교재", r"(?:다루|포함|언급|설명|나와|커버)[^.!?\n]{0,6}?\s*(?:않|없|못)")}
_RX = {k: (re.compile(rf"(?<!\w)(?:{full})(?!\w)", re.I), re.compile(rf"(?<!\w)(?:{one})(?!\w)", re.I), re.compile(rf"(?<!\w)(?:{cov})(?!\w)", re.I), re.compile(rf"(?<!\w)(?:{also})(?!\w)", re.I), re.compile(rf"(?<!\w)(?:{neg})(?!\w)", re.I))
       for k, (full, one, cov, also, neg) in _L.items()}
_RXC = {k: re.compile(rf"(?:{subj})[^。！？\n]{{0,60}}?{verb}|{verb}[^。！？\n]{{0,20}}?(?:{subj})") for k, (subj, verb) in _CJK.items()}
_BUT = re.compile(r"[,;:\u2013\u2014-]\s*(?:but|however|so|men|mutta|aber|doch|maar|mais|pero|ma|por\u00e9m|mas|но|однако|لكن|ولكن|लेकिन|但是|但|が、|지만)\s*,?\s*(?=\S)|(?<=[，、])(?:但是?|不过)", re.I)
_REFERS = re.compile(r"^(?:it|they|those|these|den|det|de|es|sie|ils?|elles?|ello|esso|ele|он\w*|она)\b(?!\s+(?:here|h\u00e4r|her|hier))", re.I)
_SPLIT = re.compile(r"(?:(?<=[.!?])|(?<=[.!?][*_\"'\u201d)])|(?<=[.!?]\*\*))\s+|(?<=[\u3002\uff01\uff1f\u0964])\s*")
_THEIRS = re.compile(r"\b(?:my|our|min|mitt|mina|v\u00e5r|mein\w*|unser\w*|mijn|onze|mon|ma|mes|notre|mi|mis|nuestr[oa]|mio|mia|nostr[oa]|meu|minha|nosso|nossa|minun)\s+(?:[\w-]+\s+){0,2}(?:course|programme|program|training|lessons?|kurs\w*|kursus\w*|cursus|cours|curso|corso|formation|programm\w*|kurssi\w*)\b", re.I)


def is_disclaimer(sentence, theirs=False):
    """`theirs`: the member is asking about a course of their own, so only our material by its full name counts."""
    s = str(sentence or "")
    if len(s) > 600: return False
    for k, rx in _RXC.items():
        if rx.search(s): return True
    for full, one, cov, also, neg in _RX.values():
        n = [m.start() for m in neg.finditer(s)]
        if not n: continue
        for subj, verbs in ((full, (cov, also)), *(() if theirs else ((one, (cov,)),))):
            for m in subj.finditer(s):
                for v in verbs:
                    hit = next((x for x in v.finditer(s) if abs(x.start() - m.start()) < 110), None)
                    if hit and any(abs(p - hit.start()) < 45 for p in n): return True
    return False


def _rest(sentence, theirs):
    """What a sentence like "The course material doesn't cover this, but here are three:" still has to say."""
    m = _BUT.search(sentence)
    if not m: return ""
    rest = sentence[m.end():].strip()
    if len(rest.split()) < 3 and not re.search(r"[\u3040-\u9fff]", rest) or is_disclaimer(rest, theirs) or _REFERS.match(rest): return ""
    return rest[:1].upper() + rest[1:]


def strip(text, said=""):
    if not isinstance(text, str) or not text.strip(): return text
    own = re.sub(r"\s+", " ", said or "").lower(); theirs = bool(_THEIRS.search(own)) or "[attached " in own
    rows, hit = [], False
    for line in text.split("\n"):
        keep, cut = [], False
        for s in (x for x in _SPLIT.split(line) if x and x.strip()):
            if is_disclaimer(s, theirs) and re.sub(r"\s+", " ", s).strip().lower() not in own:
                cut = True; r = _rest(s, theirs)
                if r: keep.append(r)
            else: keep.append(s)
        if not cut: rows.append(line); continue
        hit = True; out = " ".join(x.strip() for x in keep)
        if re.search(r"\w", re.sub(r"^\s*(?:[-*\u2022]|\d+[.)])\s*", "", out)): rows.append(out)
    return re.sub(r"\n{3,}", "\n\n", "\n".join(rows)).strip() if hit else text


def shown(text, said=""):
    out = strip(text, said)
    if out == text or re.search(r"\w", out or ""): return out
    from . import translate
    from .agents import coach
    return coach._NO_ANSWER_YET.get(translate.detect(text), coach._NO_ANSWER_YET["en"])
