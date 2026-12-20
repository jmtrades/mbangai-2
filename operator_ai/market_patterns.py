"""Read public offers through the workspace browser. Only structural labels enter the writer.
Do not send names, briefs, forms, private client fields or analytics to the search service.
"""
from collections import Counter
import hashlib
import json
import os
import re
import time
from urllib.parse import urlsplit

from . import db, member_context, audience_locale

SIGNALS = {
    "walkthrough": r"watch (?:the |our |a )?(?:demo|video)|see (?:it in action|how it works)|product tour",
    "booking": r"schedule (?:a|your)|book (?:a|your|now)|free consultation|check availability|request a demo",
    "calculator": r"calculator|calculate your|estimate your|savings estimator|instant quote",
    "questions": r"frequently asked|faqs?|common questions|questions and answers",
    "lessons": r"course outline|what you.ll learn|curriculum|module 1|lesson 1|syllabus",
    "comparison": r"compare (?:plans|options|packages)|pricing plans|which plan|side.by.side",
    "evidence": r"testimonials?|case stud(?:y|ies)|customer stories|client results|before and after",
    "application": r"apply now|start your application|apply for|join the waitlist|request an invite",
    "process": r"how (?:it|this|we) works?|our process|step (?:1|one)|getting started",
}
LOCAL_SIGNALS = {
    "booking": "reservar|reserva una|prendre rendez-vous|réserver|agendar|termin buchen|prenota|afspraak maken|احجز|записаться|बुक करें|予約|预约|예약",
    "calculator": "calculadora|simulateur|rechner|calcolatore|bereken|حاسبة|калькулятор|見積|计算器|계산기",
    "questions": "preguntas frecuentes|questions fréquentes|perguntas frequentes|häufige fragen|domande frequenti|veelgestelde vragen|الأسئلة الشائعة|часто задаваемые|अक्सर पूछे|よくある質問|常见问题|자주 묻는 질문",
    "comparison": "comparar planes|comparer les offres|preise vergleichen|comparar planos|料金プラン|比较方案|요금제 비교",
    "lessons": "temario|plan de estudios|programme du cours|conteúdo do curso|kursinhalte|カリキュラム|课程大纲|커리큘럼",
    "walkthrough": "ver demo|voir la démo|assistir à demonstração|demo ansehen|デモを見る|观看演示",
    "process": "cómo funciona|comment ça marche|como funciona|so funktioniert|come funziona|hoe werkt|كيف يعمل|как это работает|कैसे काम|ご利用の流れ|如何使用|이용 방법",
    "application": "solicita ahora|inscríbete|postuler|inscreva-se|jetzt bewerben|iscriviti|aanmelden|سجل الآن|отправить заявку|お申し込み|立即申请|신청하기",
}
MARKETS = {
    "accounting practice coaching": r"accounting (?:firm|practice) owners?|accountants?.{0,18}coaching",
    "accounting services": r"accounting firm|tax advis|bookkeeping",
    "skincare": r"skincare|skin care|facial serum",
    "trading education": r"trading (?:education|course|coaching|mentorship)",
    "appointment setting": r"appointment sett|booking assistant|inbound lead|sales calls|missed calls",
    "fitness coaching": r"fitness|personal trainer|gym|strength training|workout",
    "yoga classes": r"yoga|pilates", "dental clinic": r"dentist|orthodont|dental",
    "wedding photography": r"wedding photograph", "property management": r"property manage",
    "estate agents": r"real estate|estate agent|realtor", "online courses": r"online course|e.learning",
    "dog grooming": r"dog groom", "business coaching": r"business coach",
    "home renovation": r"remodell?ing|home renovation", "creative agency": r"creative agenc|design studio",
}
EXCLUDED = ("google.com", "youtube.com", "reddit.com", "x.com", "facebook.com", "tiktok.com",
            "instagram.com", "pinterest.com", "g2.com", "linkedin.com", "wikipedia.org", "mbangai.com")
TTL = 3 * 86400


def topic(profile, brief=""):
    niche = str(profile.get("niche") or "").strip()
    # A short public category can be used directly. Longer or free-form material
    # is reduced locally to known industry names, never forwarded verbatim.
    if (re.fullmatch(r"[A-Za-z][A-Za-z &'\-]{2,58}", niche) and len(niche.split()) <= 6
            and not re.search(r"\b(?:my|i|we|me|home address|private|personal data|client|name|secret|password|none|unknown|confidential)\b", niche, re.I)):
        return niche.lower()
    # International categories use a closed list, not free-form personal details.
    if niche.casefold() in {"clínica dental", "odontología", "peluquería canina", "cursos online", "immobilier", "coaching sportif",
                            "cabinet dentaire", "zahnmedizin", "fitnessstudio", "consultório odontológico", "academia",
                            "dentista", "tandarts", "ヨガ", "英会話", "歯科医院", "健身", "牙科", "치과", "عيادة أسنان", "стоматология", "योग"}:
        return niche.casefold()
    text = " ".join((niche, str(brief), str(profile.get("offer") or "")))
    return next((k for k, rx in MARKETS.items() if re.search(rx, text, re.I)), "")


def _url(raw):
    try:
        u = urlsplit(str(raw))
        host = (u.hostname or "").lower().removeprefix("www.")
        if (u.scheme != "https" or u.username is not None or u.port not in (443, None)
                or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,24}", host) or len(u.path) > 220
                or re.search(r"(login|token|invite|unsubscribe|password|[%@]|[a-z0-9]{28,})", u.path, re.I)):
            return ""
        if any(host == x or host.endswith("." + x) for x in EXCLUDED):
            return ""
        return "https://" + u.hostname + (u.path or "/")
    except ValueError:
        return ""


_OFF = re.compile(r"\b(?:no (?:research|web|browsing)|do not (?:browse|search|research)|don.t (?:browse|search|research)|offline only)\b", re.I)
_REFERENCE = re.compile(r"\b(?:competitors?|references?|model (?:on|after)|similar to|like (?:this|https)|inspired by|take inspiration from|replicate)\b", re.I)
_LINK = re.compile(r'https://[^\s<>"]+')
_PRIVATE = re.compile(r"\b(?:booking|calendar|my (?:own |site|page|link)|our (?:own |site|page|link)|video|upload|private|webhook|pay(?:ment)?|checkout|zoom|internal)\b", re.I)


def split_references(text):
    """Keep research instructions separate from customer copy and from booking/media URLs."""
    text = text or ""
    refs = []
    last = 0
    marked = False
    def extract(match):
        nonlocal last, marked
        before = text[last:match.start()]
        last = match.end()
        context = re.split(r"[.!?]\s+|[;\n]", before)[-1][-110:]
        if _REFERENCE.search(context + "https") or _REFERENCE.search(context):
            marked = True
        elif not re.fullmatch(r"[\s,]*(?:and|or|&)?[\s,]*", before, re.I):
            marked = False
        if not marked or _PRIVATE.search(context):
            marked = False
            return match.group()
        raw = match.group().rstrip(".,);'")
        url = _url(raw)
        if url and url not in refs and len(refs) < 2:
            refs.append(url)
        return ""
    clean = _LINK.sub(extract, text)
    directive = "no research" if _OFF.search(text) else "reference " + " ".join(refs) if refs else ""
    return clean.strip(), directive


def _analyse(page, market, reference=False):
    url = _url(page.get("final_url") or page.get("url"))
    text = str(page.get("text") or "")[:32000]
    if not url or page.get("status") != 200 or page.get("wall") or page.get("pdf") or len(text) < 160:
        return None
    if not reference:
        terms = [t for t in re.findall(r"[^\W\d_]{2,}", market.casefold()) if t not in ("the", "and", "for", "with")]
        body = (str(page.get("title") or "") + " " + text).lower()
        if not terms or sum((t.rstrip("s") or t) in body for t in terms) < min(2, len(terms)):
            return None
    hits = [(m.start(), k) for k, rx in SIGNALS.items() if (m := re.search(r"\b(?:" + rx + r")\b", text, re.I))]
    for k, rx in LOCAL_SIGNALS.items():
        if (m := re.search(rx, text, re.I)) and not any(key == k for _, key in hits):
            hits.append((m.start(), k))
    if not hits:
        return None
    return {"url": url, "host": urlsplit(url).hostname, "signals": [k for _, k in sorted(hits)[:6]],
            "reference": reference}


def _run(market, refs, own, search, read, budget, lang="en", region=""):
    from .ad_research import _timed
    end = time.monotonic() + budget
    urls = list(refs)
    if market:
        try:
            hits = _timed(lambda: search(" ".join(filter(None, (market, region, audience_locale.QUERIES[lang]))), 10), min(4.5, budget))
            urls.extend(_url(h.get("url")) for h in hits if isinstance(h, dict))
        except Exception:
            pass
    # When a search service is unavailable, try a small set of public, category-specific
    # product pages. They must pass the same live read and relevance checks as every hit.
    seeds = {
        "accounting practice coaching": ("www.theprofitablefirm.com", "www.firmofthefuture.com"),
        "appointment scheduling": ("calendly.com", "cal.com", "www.acuityscheduling.com"),
        "appointment setting": ("www.setter.ai", "www.reply.io", "www.salesroads.com"),
        "online courses": ("www.coursera.org", "www.udemy.com", "www.skillshare.com"),
        "fitness coaching": ("www.future.co", "www.trainwell.net", "www.freeletics.com"),
    }
    if lang == "en" and not region and (not urls or not any(urls[len(refs):])):
        urls.extend("https://" + h + "/" for h in seeds.get(market, ()))
    seen = set()
    if own:
        seen.add(own)
    sources = []
    for index, url in enumerate(urls):
        remaining = end - time.monotonic()
        if len(sources) >= 4 or remaining < .5 or len(seen) >= 8:
            break
        if not url:
            continue
        host = urlsplit(url).hostname.removeprefix("www.")
        if host in seen:
            continue
        seen.add(host)
        try:
            page = _timed(lambda url=url: read(url), min(5 if not index else 3.5, remaining))
            src = _analyse(page, market, url in refs)
            if not src:
                continue
            final = src["host"].removeprefix("www.")
            if (final != host and final in seen) or any(x["host"] == src["host"] for x in sources):
                continue
            seen.add(final)
            sources.append(src)
        except Exception:
            continue
    counts = Counter(k for src in sources for k in src["signals"])
    return {"status": "reviewed" if sources else "unavailable", "sources": sources, "at": time.time(),
            "patterns": [k for k, _ in counts.most_common(6)]}


def collect(user, profile=None, brief="", *, search=None, read=None, budget=12):
    """No global profile cache. A changed client, market or explicit reference has a separate record."""
    locale = {}
    try:
        from . import browse, browser_service as browser
        profile = profile if profile is not None else member_context.profile(user)
        lang, region = audience_locale.resolve(profile, brief)
        locale = {"language": lang, "region": region} if lang != "en" or region else {}
        if (not browse.enabled() or (isinstance(user, dict) and user.get("demo"))
                or _OFF.search(brief)
                or (not (search and read) and os.environ.get("OPERATOR_DISABLE_LLM") == "1")):
            return {"status": "off", "sources": [], **locale}
        if member_context.FOR_CLIENT.get() and not (search and read):
            client = member_context._client(user, member_context.FOR_CLIENT.get())
            profile = {k: v for k, v in client["facts"].items() if k not in client["unverified"]}
        lang, region = audience_locale.resolve(profile, brief)
        market = topic(profile, brief)
        _, directive = split_references(brief)
        refs = _LINK.findall(directive)
        if not market and not refs:
            return {"status": "needs_niche", "sources": [], **locale}
        own = urlsplit("//" + str(profile.get("website") or "").split("://")[-1]).hostname or ""
        who = user.get("username") if isinstance(user, dict) else user
        key = hashlib.sha256(json.dumps([who, member_context.FOR_CLIENT.get(), market, refs, own, lang, region]).encode()).hexdigest()
        db.x("CREATE TABLE IF NOT EXISTS funnel_market (scope TEXT PRIMARY KEY, created REAL, report TEXT)")
        hit = db.q("SELECT * FROM funnel_market WHERE scope=?", (key,), one=True)
        if hit:
            data = json.loads(hit["report"])
            if hit["created"] > time.time() - (TTL if data.get("sources") else 600):
                return data
        def live_search(query, limit):
            browser._charge(None, 1)
            return browser.search(query, limit, retries=0)

        result = _run(market, refs, own.removeprefix("www."), search or live_search,
                      read or (lambda url: browser.fetch(url, timeout=3, main_only=True)), budget, lang, region)
        result.update(language=lang, region=region)
        db.x("DELETE FROM funnel_market WHERE created<?", (time.time() - TTL,))
        db.x("INSERT OR REPLACE INTO funnel_market(scope,created,report) VALUES(?,?,?)", (key, time.time(), json.dumps(result)))
        return result
    except Exception:
        return {"status": "unavailable", "sources": [], **locale}


def direction(report):
    signals = [k for k in report.get("patterns", []) if k in SIGNALS]
    lang = report.get("language") or "en"
    rule = audience_locale.guidance(lang, report.get("region", "")) if lang in audience_locale.NATIVE else ""
    if not signals:
        return rule
    flows = []
    for source in report.get("sources", [])[:4]:
        sequence = [k for k in source.get("signals", []) if k in SIGNALS]
        if len(sequence) >= 2:
            flow = " → ".join(sequence)
            if flow not in flows:
                flows.append(flow)
    sequence_note = (" Observed order on individual pages: " + " / ".join(flows) +
                     ". Adapt the best fit to the offer. Use original words and assets. Only use confirmed proof.") if flows else ""
    return ((rule + " " if rule else "") + "Observed features on public offer pages, in frequency order: " + ", ".join(signals) + "." + sequence_note +
            " Use only relevant structure. Explain this client's mechanism with one concrete example and handle the "
            "likely objection before the next step. Do not copy, attribute performance, invent evidence or promise unavailable features.")
