"""Retest 29b01706 items 4 and 5 (A16, G15, G16): a review whose input is a link reviews what is AT the link, never the link string.

- link_of(text): the link to open when the input is a link (with at most a short request around it), else None. Pasted copy that
  merely contains a link is still reviewed as copy.
- resolve(url): the words to review. A video link (Loom, YouTube, Vimeo, .mp4...) needs a real transcript; a page is read with the
  guarded plain fetch (browser_service.fetch: SSRF guard on every hop, private and internal addresses refused, robots honoured) and,
  for a JavaScript-only page, the sandboxed browser. A login wall, a bot check, a failed fetch or a page with almost no words raises
  Unfetchable with the one honest message. Nothing here charges credits: the caller only starts (and charges for) a review once real
  content came back.
No model call."""
import re

URL = re.compile(r"https?://[^\s<>\"')\]]+", re.I)
VIDEO = re.compile(r"https?://(?:[\w-]+\.)*(?:loom\.com/(?:share|embed|v)/|youtube\.com/(?:watch|shorts|live)|youtu\.be/|vimeo\.com/|wistia\.(?:com|net)/|"
                   r"vidyard\.com/|fathom\.video/|[^\s]+\.(?:mp4|mov|webm|m4a|mp3)(?:[?#]|$))", re.I)
REQUEST = re.compile(r"\b(?:review|score|rate|critique|feedback|check|look at|tear|grade|audit|improve|thoughts?|what do you think|"
                     r"how (?:is|does|can)|vsl|funnel|landing|page|loom|video|call|ad|script)\b", re.I)
MIN_WORDS = 15          # fewer real words than this is not something to score (G16)
SHORT_ASK = 25          # a link plus fewer words than this is a link review, whatever the words are (the chat path's old rule)
LONG_ASK = 80           # a link plus a request of up to this many words is still a link review

VIDEO_MSG = "I couldn't open this - paste the transcript and I'll review it. Nothing was scored and no credits were used."
PAGE_MSG = "I couldn't open this - paste the page copy (or the transcript) and I'll review it. Nothing was scored and no credits were used."
# G15: until the server can download video links (yt-dlp approved and installed), a video link gets this instead of a failed fetch.
# The upload path is real: the chat's paperclip takes MP4/MOV (up to 15 minutes are transcribed) and reviews the transcript.
UPLOAD_MSG = ("Video links can't be opened here yet. Upload the video file instead: attach it in the AI chat with the paperclip (MP4 or MOV, "
              "the first 15 minutes are transcribed) and ask for a review, or paste the transcript. Nothing was scored and no credits were used.")


class Unfetchable(Exception):
    def __init__(self, msg, reason=""):
        super().__init__(msg); self.msg = msg; self.reason = reason


def _clean(u):
    return (u or "").strip().rstrip(".,;:!?")


def is_video(url):
    return bool(VIDEO.match(_clean(url)))


def link_of(text):
    """-> the link to review, or None. 'https://www.loom.com/share/abc' or 'Review my VSL https://...' are link reviews; 120 words of
    ad copy ending in a booking link are copy."""
    t = (text or "").strip()
    m = URL.search(t)
    if not m: return None
    url = _clean(m.group(0))
    rest = URL.sub(" ", t).split()
    if len(rest) < SHORT_ASK: return url
    if len(rest) <= LONG_ASK and (is_video(url) or REQUEST.search(" ".join(rest[:LONG_ASK]))) and not _looks_like_copy(rest): return url
    return None


def _looks_like_copy(words):
    """A pasted asset (several sentences of 'you'-copy or a script) rather than a request about a link."""
    t = " ".join(words)
    return len(re.findall(r"[.!?](?:\s|$)", t)) >= 4 and len(re.findall(r"\byou(?:r|'re)?\b", t, re.I)) >= 3


def words(text):
    return len(re.findall(r"[A-Za-z][A-Za-z'’-]+", text or ""))


def _video(url):
    try:
        from . import agent_ops
        tr = agent_ops.fetch_transcript(url) or {}
    except Exception as e:
        if type(e).__name__ == "VideoLinkOff": raise Unfetchable(UPLOAD_MSG, "no_downloader") from None   # G15
        if type(e).__name__ == "NeedsConsent": raise Unfetchable(str(e), "consent") from None
        if type(e).__name__ == "LinkUnreadable": raise Unfetchable(str(e), "link_private") from None   # t865u: private Fathom/Loom: say how to share it   # JI-07: ask for the one-time consent
        raise Unfetchable(VIDEO_MSG, "video") from None
    text = str(tr.get("text") or "").strip()
    if words(text) < MIN_WORDS: raise Unfetchable(VIDEO_MSG, "no_speech")
    return {"kind": "video", "url": url, "title": "", "text": f"[Transcript of the video at {url}]\n{text}"[:12000], "words": words(text)}


def _usable(pg):
    if not isinstance(pg, dict): return False
    if int(pg.get("status") or 200) >= 400 or pg.get("wall"): return False
    return words(pg.get("text")) >= MIN_WORDS


def _page(url):
    from . import browser_service as BS
    pg = None
    try: pg = BS.fetch(url)
    except Exception: pg = None
    if pg is not None and (pg.get("wall") or int(pg.get("status") or 200) >= 400):
        raise Unfetchable(PAGE_MSG, pg.get("wall") or f"http_{pg.get('status')}")
    if not _usable(pg):   # a JavaScript-only page: the sandboxed browser (inside a priced review, so no separate browser charge)
        try:
            BS.guard_url(url)
            from . import usage
            with usage.action("funnel_review"):
                pg2 = BS.read_page(url, shots=False, phone=False)
            if isinstance(pg2, dict) and not pg2.get("wall"): pg2.setdefault("wall", BS.wall_kind(pg2.get("title"), pg2.get("text"), pg2.get("final_url") or url))
            if _usable(pg2): pg = pg2
        except Exception:
            pass
    if not _usable(pg): raise Unfetchable(PAGE_MSG, "no_text")
    title = str(pg.get("title") or "").strip()
    return {"kind": "page", "url": pg.get("final_url") or url, "title": title, "text": (f"{title}\n\n" if title else "") + str(pg.get("text") or "")[:12000],
            "words": words(pg.get("text"))}


def resolve(url):
    """-> {kind, url, title, text, words}; raises Unfetchable (never scored, never charged)."""
    url = _clean(url)
    if not re.fullmatch(r"https?://[^\s\x00-\x1f]{4,2000}", url): raise Unfetchable(PAGE_MSG, "bad_link")
    return _video(url) if is_video(url) else _page(url)


_OWN = re.compile(r"^/s/([a-z0-9]{6,40})(?:/|$)", re.I)


def own_hosted(url, user):
    """t984u live: the member's own hosted page (mbangai.com/s/<slug>/...) is read straight from our server, robots aside (our robots.txt
    keeps search crawlers off members' pages; it is not meant to stop the member's own review). Same guarded GET otherwise. -> page dict or None."""
    from urllib.parse import urlsplit
    try:
        from . import oauth_connect, sites, browser_service as BS
        u, base = urlsplit(_clean(url)), urlsplit(oauth_connect.public_base(None) or "")
        m = _OWN.match(u.path or "")
        if not m or not base.hostname or (u.hostname or "").lower() != base.hostname.lower(): return None
        if m.group(1) not in {x["slug"] for x in sites.mine(user)}: return None
        r = BS._get(_clean(url), check_robots=False)
        title, text, _meta, _links = BS.parse_html(r["text"], r["final_url"])
        if words(text) < MIN_WORDS: return None
        return {"kind": "page", "url": r["final_url"], "title": str(title or "").strip(), "text": str(text or "")[:12000], "words": words(text)}
    except Exception:
        return None

