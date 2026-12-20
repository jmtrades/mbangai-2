"""Read-only market research. A sector isn't an individual business or a social profile."""

from collections import OrderedDict
from hashlib import sha256
import re
from threading import Lock
import time

import requests
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from . import browse, browser_service, translate, verifier


def _topic(audience):
    # Never forward a full chat, contact details or a profile as a search query.
    label = " ".join(audience.split())
    if (
        not re.fullmatch(r"[^\W\d_][^\W_]*(?:[ &’'-]+[^\W_]+){0,8}", label)
        or len(label) > 86
        or re.search(r"\d{4}", label)
    ):
        return ""
    return re.sub(r"\s+(?:owners?|founders?|operators?)$", "", label, flags=re.I)


# A shop or directory often repeats the sector name throughout its snippet.
# Require a research signal and the actual sector in the title for such results.
_EVIDENCE = re.compile(
    r"\b(?:survey\w*|stud(?:y|ies)|reports?|research\w*|analysis|polls?|"
    r"concerns?|worr(?:y|ies|ying)|issues?|problems?|challenges?|barriers?|"
    r"risks?|confidence|shortages?|mistakes?|struggl\w*|retention|switch\w*|"
    r"turnover|hiring|staffing|shortfalls?|costs?|costlier|margins?|fees|"
    r"rising|declin\w*|fewer|debt|trust|pressure|demand|slowdown|"
    r"satisfaction|complaints?|preferences?|readiness|strategy|loyalty)\b",
    re.I,
)
_DIRECTORY = re.compile(
    r"^\s*(?:top|best|\d+\s+(?:best|top))\b|\b(?:ranks? (?:the )?top|"
    r"recogni[sz]ed as (?:a |the )?leader|top \d+|shop now|buy now|"
    r"add to (?:basket|cart)|free (?:shipping|delivery)|promo code|discount code)\b",
    re.I,
)
_UNSAFE = re.compile(
    r"[<>\[\]{}]|https?://|ignore (?:previous|prior|all)|system instructions|"
    r"\b(?:module|lesson|SOP|citation)s?\b",
    re.I,
)


def _suitable(topic, title, snippet=""):
    text = title + " " + snippet
    return (
        _related(topic, title)
        and not _DIRECTORY.search(title)
        and not _UNSAFE.search(text)
        # The news feed is US English. Don't force English markers on a
        # configured search provider's non-English results.
        and (
            bool(_EVIDENCE.search(text))
            or (bool(snippet) and translate.detect(text) != "en")
        )
        and not verifier.inspect(text)
    )


def _word(text):
    text = text.casefold()
    if text.endswith("ies"):
        return text[:-3] + "y"
    if text.endswith(("ches", "shes", "sses", "xes")):
        return text[:-2]
    return text if text.endswith(("ss", "is", "us")) else text.removesuffix("s")


def _related(topic, headline):
    # Keep the sector qualifier. A survey about a property market is not
    # necessarily about the estate agents the member wants to reach.
    terms = {
        _word(x)
        for x in re.findall(r"\w+", topic)
        if len(x) > 2 and x.lower() not in ("and", "the", "for", "with")
    }
    words = {_word(x) for x in re.findall(r"\w+", headline)}
    return bool(terms) and len(terms & words) >= max(
        min(3, len(terms)), (len(terms) + 1) // 2
    )


def _news(q):
    # Fixed provider endpoint. Never follow a redirect or fetch a link from the feed.
    with requests.get(
        "https://news.google.com/rss/search",
        params={"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"},
        timeout=(2, 5),
        stream=True,
        allow_redirects=False,
    ) as response:
        # Never repeat a refused request, redirect or rate limit against this service.
        if response.status_code != 200:
            return (
                b""
                if response.status_code in (408, 500, 502, 503, 504)
                and not response.headers.get("Retry-After")
                else None
            )
        data = bytearray()
        deadline = time.monotonic() + 6
        for chunk in response.iter_content(chunk_size=16384):
            if len(data) + len(chunk) > 500_000 or time.monotonic() > deadline:
                return b""
            data.extend(chunk)
        return bytes(data)


def _parse(feed, topic, now):
    from lxml import etree

    if not feed or len(feed) > 500_000 or b"<!DOCTYPE" in feed.upper():
        return []
    parser = etree.XMLParser(
        no_network=True, resolve_entities=False, load_dtd=False, huge_tree=False
    )
    try:
        channel = etree.fromstring(feed, parser)
    except etree.XMLSyntaxError:
        return []
    items = []
    for entry in channel.findall("channel/item")[:100]:
        link = entry.findtext("link", "").strip()
        if not re.fullmatch(
            r"https://news\.google\.com/rss/articles/[A-Za-z0-9_-]{8,900}(?:\?oc=\d+)?",
            link,
        ):
            continue
        try:
            stamp = parsedate_to_datetime(entry.findtext("pubDate", ""))
            if not stamp.tzinfo or not 0 <= now - stamp.timestamp() <= 365 * 86400:
                continue
        except (ValueError, TypeError, OverflowError, OSError):
            continue
        publisher = entry.findtext("source", "").strip()
        title = entry.findtext("title", "").removesuffix(" - " + publisher).strip()
        if not (
            publisher
            and len(publisher) <= 76
            and 16 <= len(title) <= 210
            and _suitable(topic, title)
        ):
            continue
        if verifier.inspect(publisher) or _UNSAFE.search(publisher):
            continue
        items.append(
            (
                stamp.timestamp(),
                {
                    "title": title,
                    "snippet": publisher
                    + " · "
                    + stamp.date().isoformat()
                    + " · Headline only",
                    "url": link,
                    "kind": "headline",
                },
            )
        )
    seen = set()
    sources = []
    for _, item in sorted(items, key=lambda x: -x[0]):
        identity = {
            item["url"],
            verifier.normalized(item["title"]),
            item["snippet"].split(" · ")[0].casefold(),
        }
        if seen & identity:
            continue
        seen.update(identity)
        sources.append(item)
    return sources[:6]


def _studies(data, topic, today):
    """Select recent, attributable titles. Never treat a title as a finding."""
    from datetime import date

    if not isinstance(data, dict) or data.get("status") != "ok":
        return []
    message = data.get("message")
    if not isinstance(message, dict) or not isinstance(message.get("items"), list):
        return []
    # The index matches words anywhere in a title. "Firm performance in
    # accounting research" need not refer to an accounting firm.
    def phrase(label):
        return " " + " ".join(_word(w) for w in re.findall(r"\w+", label)) + " "

    sector = phrase(topic)
    eligible = []
    for record in message["items"][:30]:
        if not isinstance(record, dict):
            continue
        try:
            fields = record["published"]["date-parts"]
            if not isinstance(fields, list) or not isinstance(fields[0], list):
                continue
            parts = fields[0]
            if len(parts) not in (2, 3) or any(type(v) is not int for v in parts):
                continue
            published = date(*parts) if len(parts) == 3 else date(*parts, 1)
            # Don't infer recency from a year, or invent a publication day.
            stamp = published.isoformat() if len(parts) == 3 else published.strftime("%Y-%m")
            if not 0 <= (today - published).days <= 365:
                continue
            if not isinstance(record["title"], list):
                continue
            title, publisher, doi = record["title"][0], record["publisher"], record["DOI"]
        except (IndexError, KeyError, ValueError, TypeError, OverflowError):
            continue
        if not all(isinstance(v, str) and v.isprintable() and v.strip() for v in (title, publisher, doi)):
            continue
        title, publisher = title.strip(), publisher.strip()
        if (not 16 <= len(title) <= 210 or len(publisher) > 76
                or not re.fullmatch(r"10\.\d{4,9}/[a-zA-Z0-9][a-zA-Z0-9._-]{2,130}", doi)
                or sector not in phrase(title) or not _suitable(topic, title) or verifier.inspect(publisher) or _UNSAFE.search(publisher)
                or re.search(r"\b(?:correction|retract\w*|erratum|withdrawn)\b", title, re.I)):
            continue
        eligible.append((published, title, publisher, doi, stamp))

    seen, sources = set(), []
    for _, title, publisher, doi, stamp in sorted(eligible, reverse=True):
        identity = {doi.lower(), verifier.normalized(title), publisher.casefold()}
        if seen & identity:
            continue
        seen.update(identity)
        sources.append({
            "kind": "study_title", "title": title,
            "snippet": publisher + " · " + stamp + " · Article title only",
            "url": "https://doi.org/" + doi,
        })
    return sources[:6]


def _journal_search(topic, deadline):
    """Independent public index for a missed news search. No queries to the publishers."""
    from datetime import timedelta
    import json

    today = datetime.now(timezone.utc).date()
    start = today - timedelta(days=365)
    params = {"query.title": topic, "select": "title,publisher,DOI,published", "rows": 30,
              "filter": f"from-pub-date:{start},until-pub-date:{today},type:journal-article"}
    with requests.get(
        "https://api.crossref.org/works", params=params,
        headers={"User-Agent": "MBangAI/1.0 (https://mbangai.com)"},
        timeout=(2, 4), stream=True, allow_redirects=False,
    ) as response:
        if response.status_code != 200:
            return []
        body = bytearray()
        for chunk in response.iter_content(chunk_size=16384):
            if len(body) + len(chunk) > 160_000 or time.monotonic() > deadline:
                return []
            body.extend(chunk)
        return _studies(json.loads(body), topic, today)


# Keep only vetted public headlines for short disruptions. Always try a fresh
# lookup first. Never store a chat message, feed, user credential or private result.
_RECENT = OrderedDict()
_LOCK = Lock()
_MAX_AGE = 15 * 60


def _scope(topic):
    from . import db, tenancy

    return (
        str(db.path()),
        (tenancy.current() or {}).get("id"),
        sha256(topic.casefold().encode()).digest(),
    )


def _remember(topic, sources):
    key = _scope(topic)
    with _LOCK:
        _RECENT[key] = (time.monotonic(), tuple(dict(row) for row in sources))
        _RECENT.move_to_end(key)
        while len(_RECENT) > 128:
            _RECENT.popitem(last=False)


def _recent(topic):
    key = _scope(topic)
    with _LOCK:
        saved = _RECENT.get(key)
        if saved is None:
            return []
        if not 0 <= time.monotonic() - saved[0] < _MAX_AGE:
            _RECENT.pop(key, None)
            return []
        return [dict(row) for row in saved[1]]


def run(audience, budget_s=15):
    topic = _topic(audience)
    if not topic or not browse.enabled():
        return {"sources": []}
    provider = browse.search_provider()
    if provider == "none":
        return {"sources": []}
    start = time.monotonic()
    sources = []
    interrupted = False
    refused = False
    if provider == "keyless" and budget_s >= 8:
        # Only widen the research terms on an empty read. The original sector
        # is still mandatory and each additional request needs its own budget.
        for i, suffix in enumerate(
            (
                "survey challenges",
                "(survey OR challenges OR report OR research OR concerns)",
            )
        ):
            if sources or (i and budget_s - (time.monotonic() - start) < 8):
                break
            before = time.monotonic()
            try:
                feed = _news(f'"{topic}" {suffix}')
                if feed is None:
                    refused = True
                    break
                interrupted |= not feed
                sources = _parse(feed, topic, datetime.now(timezone.utc).timestamp())
            except requests.exceptions.SSLError:
                refused = True
                break
            except (
                requests.Timeout,
                requests.ConnectionError,
                requests.exceptions.ChunkedEncodingError,
                TimeoutError,
            ):
                # The second, broader lookup still observes the original deadline.
                interrupted = True
            except Exception:
                refused = True
                break
            else:
                if not feed:
                    continue
                try:
                    browser_service._meter(
                        None,
                        "search",
                        "market_news",
                        round((time.monotonic() - before) * 1000),
                    )
                except Exception:
                    # A telemetry problem must not discard a verified result.
                    pass
        if sources:
            _remember(topic, sources)
        elif (not refused and budget_s >= 16 and start + budget_s - time.monotonic() >= 7
              and not (interrupted and _recent(topic))
              and browse.enabled() and browse.search_provider() == "keyless"):
            before = time.monotonic()
            try:
                sources = _journal_search(topic, min(before + 6, start + budget_s))
                browser_service._meter(None, "search", "market_journals", round((time.monotonic() - before) * 1000))
            except Exception:
                # An unavailable index must not prevent the normal search fallback.
                pass
    if not sources and budget_s - (time.monotonic() - start) >= 5:
        try:
            with browse.search_deadline(start + budget_s):
                results = browser_service.search(
                    topic + " survey concerns challenges", n=8, retries=0
                )
            from .market_patterns import _url

            seen = set()
            for row in results:
                if not isinstance(row, dict):
                    continue
                title, summary, link = (row.get(k) for k in ("title", "snippet", "url"))
                if not all(
                    isinstance(v, str) and v.strip() for v in (title, summary, link)
                ):
                    continue
                if len(title) > 210 or len(summary) > 900 or len(link) > 2048:
                    continue
                url = _url(link)
                if not url or not _suitable(topic, title, summary):
                    continue
                identity = {
                    urlsplit(url).hostname.removeprefix("www."),
                    verifier.normalized(title),
                }
                if seen & identity:
                    continue
                seen.update(identity)
                sources.append(
                    {"title": title, "snippet": summary, "url": url, "kind": "search"}
                )
        except Exception:
            pass
    if (
        not sources
        and interrupted
        and not refused
        and browse.enabled()
        and browse.search_provider() == "keyless"
    ):
        prior = _recent(topic)
        if prior:
            return {
                "sources": prior,
                "recent_headlines": True,
                "secs": round(time.monotonic() - start, 2),
            }
    return {"sources": sources[:6], "secs": round(time.monotonic() - start, 2)}
