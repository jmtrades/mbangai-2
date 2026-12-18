"""Read-only market research. A sector isn't an individual business or a social profile."""

import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit

from . import browse, browser_service, verifier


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


def _related(topic, headline):
    # Account for common singular and plural variants.
    terms = {
        x.casefold().rstrip("s")
        for x in re.findall(r"\w+", topic)
        if len(x) > 2 and x.lower() not in ("and", "the", "for", "with")
    }
    words = {x.casefold().rstrip("s") for x in re.findall(r"\w+", headline)}
    return len(terms & words) >= max(1, (len(terms) + 1) // 2) and (
        len(terms) < 2 or len(terms & words) >= 2
    )


def _news(q):
    import requests

    # Fixed provider endpoint. Never follow a redirect or fetch a link from the feed.
    with requests.get(
        "https://news.google.com/rss/search",
        params={"q": q, "hl": "en-US", "gl": "US", "ceid": "US:en"},
        timeout=(2, 5),
        stream=True,
        allow_redirects=False,
    ) as response:
        if response.status_code != 200:
            return b""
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
            and _related(topic, title)
        ):
            continue
        if verifier.inspect(title + " " + publisher) or re.search(
            r"[<>\[\]{}]|https?://|ignore (?:previous|prior|all)|system instructions",
            title + " " + publisher,
            re.I,
        ):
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


def run(audience, budget_s=15):
    topic = _topic(audience)
    if not topic or not browse.enabled():
        return {"sources": []}
    provider = browse.search_provider()
    if provider == "none":
        return {"sources": []}
    start = time.monotonic()
    sources = []
    if provider == "keyless" and budget_s >= 8:
        try:
            feed = _news('"' + topic + '" survey challenges')
            sources = _parse(feed, topic, datetime.now(timezone.utc).timestamp())
            browser_service._meter(
                None, "search", "market_news", round((time.monotonic() - start) * 1000)
            )
        except Exception:
            pass
    if not sources and budget_s - (time.monotonic() - start) >= 5:
        try:
            results = browser_service.search(
                topic + " survey concerns challenges", n=8, retries=0
            )
            for row in results:
                url = row.get("url", "")
                target = urlsplit(url)
                title = row.get("title", "")
                summary = row.get("snippet", "")
                if (
                    not target.hostname
                    or target.scheme != "https"
                    or target.username
                    or not title
                    or not summary
                    or not _related(topic, title + " " + summary)
                    or verifier.inspect(title + " " + summary)
                ):
                    continue
                sources.append(
                    {"title": title, "snippet": summary, "url": url, "kind": "search"}
                )
        except Exception:
            pass
    return {"sources": sources[:6], "secs": round(time.monotonic() - start, 2)}
