"""Only known market labels leave the workspace. Writing language is independent of interface language."""
import re
from . import translate

NATIVE = dict(en="English", es="Español", fr="Français", pt="Português", de="Deutsch", it="Italiano",
              nl="Nederlands", ar="العربية", ru="Русский", zh="中文", ja="日本語", ko="한국어", hi="हिन्दी",
              sv="Svenska", no="Norsk", da="Dansk", fi="Suomi")
REGIONS = ("Argentina|Australia|Austria|Belgium|Brazil|Canada|Chile|China|Colombia|Egypt|France|Germany|Hong Kong|India|"
           "Indonesia|Ireland|Italy|Japan|Mexico|Morocco|Netherlands|New Zealand|Nigeria|Pakistan|Peru|Philippines|"
           "Poland|Portugal|Qatar|Saudi Arabia|Singapore|South Africa|South Korea|Spain|Sweden|Switzerland|Taiwan|"
           "United Arab Emirates|United Kingdom|United States").split("|")
ALIASES = {"UK": "United Kingdom", "USA": "United States", "US": "United States", "UAE": "United Arab Emirates",
           "México": "Mexico", "Brasil": "Brazil", "España": "Spain", "Deutschland": "Germany", "Italia": "Italy",
           "日本": "Japan", "한국": "South Korea", "中国": "China", "مصر": "Egypt"}
LANGS = {name.casefold(): k for catalog in (NATIVE, translate.NAMES) for k, name in catalog.items()}
COUNTRIES = {k.casefold(): v for k, v in {**dict(zip(REGIONS, REGIONS)), **ALIASES}.items()}


def resolve(profile, brief=""):
    brief = str(brief or "")[:4000]
    saved = str((profile or {}).get("audience_language") or "").strip().casefold()
    lang = LANGS.get(saved) or (saved if saved in NATIVE else "")
    for label, code in LANGS.items():
        if re.search(r"(?:\b(?:in|into|en|auf|em|pour|para|language|langue|idioma)[:\s]+|\b)" +
                     re.escape(label) + r"(?=\s+(?:version|copy|language|funnel|page|ad|script)\b)|"
                     r"\b(?:in|into|en|auf|em|language|idioma)[:\s]+" + re.escape(label) + r"(?!\w)", brief, re.I):
            lang = code
            break
    if not lang:
        lang = translate.detect(brief) if len(brief.strip()) > 12 else "en"
    region = COUNTRIES.get(str((profile or {}).get("target_country") or "").strip().casefold(), "")
    for label, country in COUNTRIES.items():
        # Do not misread "for us" as a country.
        if label == "us":
            if re.search(r"\b(?:for|in|targeting) (?:the )?US\b", brief):
                region = country
                break
        elif re.search(r"\b(?:for|in|en|au|para|em|targeting|market|country)[:\s]+(?:the )?" + re.escape(label) + r"(?!\w)", brief, re.I):
            region = country
            break
    return (lang if lang in NATIVE else "en"), region


def guidance(lang, region):
    if lang == "en" and not region:
        return ""
    return (f"Write the customer-facing words in {translate.NAMES[lang]}" + (f" for the market in {region}" if region else "") +
            ". Use natural local vocabulary, not literal translation. Preserve the brand, verified terms, prices, currency and dates. "
            "Never infer an address, local presence, qualification, guarantee or testimonial from the target market.")


QUERIES = {
    "en": "services how it works pricing book apply", "fr": "services tarifs comment ça marche réserver",
    "es": "servicios precios cómo funciona reservar", "de": "Preise so funktioniert Termin buchen",
    "pt": "serviços preços como funciona agendar", "it": "servizi prezzi come funziona prenota",
    "nl": "diensten tarieven hoe werkt het afspraak", "ja": "サービス 料金 予約 よくある質問",
    "ko": "서비스 가격 예약 자주 묻는 질문", "zh": "服务 价格 预约 常见问题",
    "ar": "خدمات الأسعار حجز كيف يعمل", "ru": "услуги цены как работает записаться", "hi": "सेवाएं कीमत बुक करें",
    "sv": "tjänster priser så fungerar det boka", "no": "tjenester priser slik fungerer det bestill",
    "da": "ydelser priser sådan fungerer det book", "fi": "palvelut hinnat miten se toimii varaa",
}
