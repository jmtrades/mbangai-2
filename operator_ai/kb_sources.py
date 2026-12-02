"""Extended knowledge-base corpora (SPEC_MBANG_v2.md section 2).

Every document carries: corpus, source, author, url, licence_status, method_internal, method_label.
  licence_status = owner              -> the programme owner's own material (course, SOPs, his own public videos). Always on.
                 = licence_pending    -> third-party public material (free YouTube/blog/podcast notes). Live when
                                         config.KB_THIRD_PARTY_PUBLIC is on (Junior switched it ON, 21 Oct 13:10). Paid or student-facing
                                         use stays pending clearance by MBang or Junior; the owner view shows the label.
                                         ("public_unlicensed" is the old name of the same status; still accepted on read.)
                 = pending_junior_decision -> held material (e.g. transcripts fetched through a third-party transcript site).
                                         NEVER live: not snapshotted, not listed, whatever the switch says, until Junior decides.
Corpus directory names, doc ids and student-facing titles are neutral on purpose: no third-party names reach students.
The real author/source is kept in the manifest for internal docs and the owner's view (method_internal)."""
import json, re
from pathlib import Path
from . import config, provenance

OWNER, PUBLIC_UNLICENSED, PENDING = "owner", "licence_pending", "pending_junior_decision"
LEGACY_THIRD_PARTY = "public_unlicensed"
THIRD_PARTY = (PUBLIC_UNLICENSED, LEGACY_THIRD_PARTY)
def is_third_party(licence_status): return licence_status in THIRD_PARTY

# corpus id -> registry entry. author/method_internal are INTERNAL fields (owner view + docs only, never student-facing).
CORPORA = {
    "owner_public": dict(author="Programme owner (MBang)", licence_status=OWNER, source="youtube",
                         method_internal="MBang growth-operator / webinar method", method_label="Programme method",
                         urls=["https://www.youtube.com/channel/UClZxqXDyAqwECYhoupV8OjQ/videos"]),
    # MBang's Kajabi portal (Training Library: Weekly Group Calls + LIVE TRAININGS, Sales Training, Resources & SOPs).
    # Read-only source folder written by Grok Bot; ingested by scripts/kb_ingest_kajabi.py. Owner material: usable only for
    # MBang himself (sops/INDEX.md: "not for resale").
    "kajabi": dict(author="MBang", licence_status=OWNER, source="kajabi",
                   method_internal="MBang programme (Kajabi portal)", method_label="Programme method",
                   urls=["https://david-mbang-elemva.mykajabi.com/"]),
    # /workspace/refs/mbang_all/ (read-only, written by Grok Bot): signed-SOP digest, MGO library digest, course rulebook.
    # Ingested by scripts/kb_ingest_mbang_all.py. Owner material, live.
    "owner_notes": dict(author="MBang", licence_status=OWNER, source="notes",
                        method_internal="MBang programme (signed SOPs, library digest, course rulebook)", method_label="Programme method",
                        urls=["file:///workspace/refs/mbang_all/"]),
    # Same folder: 5 YouTube breakdowns + 4 transcripts obtained via a public third-party transcript site. Held, never live.
    "owner_pending": dict(author="MBang", licence_status=PENDING, source="youtube_transcript_site",
                          method_internal="MBang YouTube (transcript-site copies; held for the owner's decision)", method_label="Programme method",
                          urls=["https://www.youtube.com/channel/UClZxqXDyAqwECYhoupV8OjQ/videos"]),
    "ref_ads_funnels": dict(author="Jeremy Haynes", licence_status=PUBLIC_UNLICENSED, source="youtube",
                            method_internal="Haynes high-ticket ads & funnels method", method_label="High-ticket ads method",
                            urls=["https://www.youtube.com/@JeremyHaynesTraining/videos"]),
    "ref_ads_funnels_web": dict(author="Jeremy Haynes", licence_status=PUBLIC_UNLICENSED, source="blog",
                                method_internal="Haynes high-ticket ads & funnels method (blog)", method_label="High-ticket funnel method",
                                # posts (575), glossary (306), Agent Skills (39: public summary only; the SKILL.md files sit behind an
                                # email gate, which we never submit)
                                urls=["https://jeremyhaynes.com/post-sitemap.xml", "https://jeremyhaynes.com/glossary-sitemap.xml",
                                      "https://jeremyhaynes.com/jh_skill-sitemap.xml"]),
    "ref_ads_funnels_clips": dict(author="Jeremy Haynes", licence_status=PUBLIC_UNLICENSED, source="youtube",
                                  method_internal="Haynes high-ticket ads & funnels method (clips channel)", method_label="High-ticket ads method",
                                  urls=["https://www.youtube.com/@TheHaynesFeed/videos"]),
    # Haynes paid course library (Junior's member access), ingested ONLY through the knowledge store
    # (python -m operator_ai.knowledge_store ingest --source haynes <dir|manifest>); live only after scripts/kb_build.py promotes it.
    # Never spoken as Haynes: neutral corpus id, view paths and labels like every third-party corpus (t230u item 2: Junior asked for it
    # to be combined with the programme and answered in the MBang AI voice; programme material wins on conflicts, layers.PROMPT).
    "ads_library": dict(author="Jeremy Haynes", licence_status=PUBLIC_UNLICENSED, source="course_library",
                           method_internal="Haynes paid course library (member access)", method_label="High-ticket ads method",
                           urls=["https://jeremy-haynes.mykajabi.com/library"]),
    # Packed, watched lessons from the private Haynes course packs (read-only). Distinct source from the crawler
    # library above: better 1x transcripts with timestamps. Cited by course, lesson number, title and timestamp
    # (Junior, 29 Nov 2026). Author name stays in author/method_internal; student titles do not include it.
    # Ingested by `python -m operator_ai.ingest_haynes` / scripts/ingest_haynes.sh, then shipped in the knowledge store.
    "ads_packs": dict(author="Jeremy Haynes", licence_status=PUBLIC_UNLICENSED, source="course_packs",
                      method_internal="Haynes packed course library (watched lessons, Junior's member access)",
                      method_label="High-ticket ads method",
                      urls=["https://jeremy-haynes.mykajabi.com/library"]),
    "ref_webinars": dict(author="Jason Fladlien", licence_status=PUBLIC_UNLICENSED, source="youtube",
                         method_internal="Fladlien webinar method", method_label="Webinar method",
                         urls=["https://www.youtube.com/channel/UCP6_pxA7BZ0h3vn39syGzAQ/videos"]),
    # The Jason Fladlien Show: public RSS. Show notes (chapters + summary) now; audio transcripts are not published in the feed.
    "ref_webinars_podcast": dict(author="Jason Fladlien", licence_status=PUBLIC_UNLICENSED, source="podcast",
                                 method_internal="Fladlien webinar method (podcast show notes)", method_label="Webinar method",
                                 urls=["https://anchor.fm/s/b397ec54/podcast/rss"]),
    # Jason Fladlien's own Substack: public archive (audience "everyone" only; paid or subscriber-only posts are never fetched).
    # Public guest-podcast appearances (RSS/enclosure audio transcribed locally). Not his own show.
    "ref_ads_funnels_guest": dict(author="Jeremy Haynes", licence_status=PUBLIC_UNLICENSED, source="guest_podcast",
                                  method_internal="Haynes high-ticket ads & funnels method (guest podcasts)", method_label="High-ticket ads method",
                                  urls=["https://feeds.buzzsprout.com/2467142.rss",
                                        "https://feed.podbean.com/maxtornow/feed.xml",
                                        "https://feed.podbean.com/robinjohannesbouwman/feed.xml",
                                        "https://feeds.captivate.fm/founders-playbook/"]),
    # Public guest-podcast copies of Fladlien talks that the box cannot caption on YouTube (bot check, not bypassed): the same talk's
    # public podcast audio (show's own RSS/enclosure), transcribed locally (scripts/kb_altcopy_transcribe.py, 24 Oct). Not his own show.
    "ref_webinars_guest": dict(author="Jason Fladlien", licence_status=PUBLIC_UNLICENSED, source="guest_podcast",
                               method_internal="Fladlien webinar method (guest podcasts)", method_label="Webinar method",
                               urls=["https://anchor.fm/s/158e1f74/podcast/rss", "https://rss.libsyn.com/shows/81777/destinations/380666.xml",
                                     "https://rss.buzzsprout.com/2352873.rss", "https://rss.buzzsprout.com/2624998.rss",
                                     "https://feeds.simplecast.com/gVWKQwJq"]),
    # The programme owner as a GUEST on a third-party show (Dutch; original language kept). His words, but the recording is the
    # show's copyright, so licence_pending like other third-party material (live only with the third-party switch on).
    "owner_guest": dict(author="Programme owner (MBang)", licence_status=PUBLIC_UNLICENSED, source="guest_podcast",
                        method_internal="MBang growth-operator method (guest podcast, Dutch)", method_label="Programme method",
                        urls=["https://feeds.megaphone.fm/LOTGENOTENPODCAST9050755971"]),
    "ref_webinars_newsletter": dict(author="Jason Fladlien", licence_status=PUBLIC_UNLICENSED, source="newsletter",
                                    method_internal="Fladlien webinar method (public newsletter archive)", method_label="Webinar method",
                                    urls=["https://jasonfladlien.substack.com/api/v1/archive"]),
    # Public overview pages on jasonfladlien.com (SPA) and rapidcrush.com (no gated/login content).
    "ref_webinars_web": dict(author="Jason Fladlien", licence_status=PUBLIC_UNLICENSED, source="web",
                             method_internal="Fladlien webinar method (public site pages)", method_label="Webinar method",
                             urls=["https://jasonfladlien.com/", "https://rapidcrush.com/"]),
    # Free public texts MBang told Junior to study in the 20 Oct 1-1 (e.g. the Boron Letters), from the rights holder's own free site.
    "ref_reading": dict(author="Various (study list from the 20 Oct 1-1)", licence_status=PUBLIC_UNLICENSED, source="web",
                        method_internal="Study list from the 1-1 (free public texts)", method_label="Direct-response copy method",
                        urls=[]),
    # ---- Top-names enrichment layer (27 Oct, for the 28 Oct call). FREE/PUBLIC ONLY: each show's own public RSS (audio enclosures
    # transcribed locally with faster-whisper, or the transcript the show itself publishes in the feed) and free public blog posts.
    # No YouTube (bot check, never bypassed), nothing bought, nothing gated. Enrichment ONLY: ranked below every owner corpus
    # (index.CORPUS_WEIGHT) and framed in the programme's voice by the coach prompt. Real names live in author/method_internal
    # (owner view); students only ever see the neutral method_label. scripts/kb_topnames_queue.py + kb_topnames_transcribe.py.
    "ref_sales_line": dict(author="Jordan Belfort", licence_status=PUBLIC_UNLICENSED, source="podcast",
                           method_internal="Belfort Straight Line selling (free Sales School podcast + The Wolf's Den)",
                           method_label="Sales-call method", layer="sales",
                           urls=["https://anchor.fm/s/38fa8e34/podcast/rss", "https://rss.art19.com/the-wolfs-den"]),
    "ref_agency": dict(author="Iman Gadzhi", licence_status=PUBLIC_UNLICENSED, source="podcast",
                       method_internal="Gadzhi agency / client-acquisition method (his public podcast)",
                       method_label="Agency client-acquisition method", layer="agency",
                       urls=["https://feeds.megaphone.fm/PODAGEN8206352756"]),
    "ref_scale": dict(author="Tai Lopez", licence_status=PUBLIC_UNLICENSED, source="podcast",
                      method_internal="Tai Lopez content / mindset / scale (The Tai Lopez Show, public RSS)",
                      method_label="Scale & content method", layer="scale",
                      urls=["https://www.omnycontent.com/d/playlist/5735a385-62b7-491b-b36f-aec3014a4a76/2ce1fb40-0d8a-4c3c-ac8b-afea00fafce5/b2649854-4a5f-4a39-93a7-afea00fafd02/podcast.rss"]),
    "ref_offers": dict(author="Alex Hormozi", licence_status=PUBLIC_UNLICENSED, source="podcast_transcript",
                       method_internal="Hormozi offers / leads / sales teams (The Game podcast: the show's own published transcripts)",
                       method_label="Offer & lead method", layer="offers",
                       urls=["https://rss2.flightcast.com/zz5nwp81tktx53wb8fw6qq7j.xml"]),
    "ref_funnels_story": dict(author="Russell Brunson", licence_status=PUBLIC_UNLICENSED, source="podcast",
                              method_internal="Brunson funnels / story selling (his public podcast)",
                              method_label="Funnel & story method", layer="funnels",
                              urls=["https://feeds.megaphone.fm/YAP7634977833"]),
    "ref_direct_response": dict(author="Dan Kennedy (Magnetic Marketing)", licence_status=PUBLIC_UNLICENSED, source="podcast+blog",
                                method_internal="Kennedy direct-response marketing (Magnetic Marketing podcast + free public blog)",
                                method_label="Direct-response method", layer="direct_response",
                                urls=["https://rss.libsyn.com/shows/385907/destinations/3173804.xml", "https://magneticmarketing.com/sitemap.xml"]),
}
TOPNAMES = ("ref_sales_line", "ref_agency", "ref_scale", "ref_offers", "ref_funnels_story", "ref_direct_response", "ads_library", "ads_packs")
LIBRARY = "ads_library"   # the paid high-ticket ads library: enrichment in answers, and also allowed to ground builders (mbang.ground)
LIBRARY_CORPORA = (LIBRARY, "ads_packs")   # paid library + packed watched lessons; same enrichment layer and licence switch

def enabled(licence_status, third_party=None):
    if licence_status == PENDING: return False
    tp = config.KB_THIRD_PARTY_PUBLIC if third_party is None else third_party
    return licence_status == OWNER or (is_third_party(licence_status) and tp)

def read_root():
    """Where the app READS the KB: the knowledge store's read view (datacenter-v1). Only when KB_DIR has been pointed away from the
    store-managed dir (a test fixture or a sandbox) is that dir read as-is; production KB_DIR == the store's sync source."""
    kb = Path(config.KB_DIR)
    return Path(config.STORE_VIEW) / "kb" if store_managed(kb) else kb

def store_managed(kb=None):
    """FINAL A1: True when the app must read the KB from the store view. Two cases: KB_DIR IS the store's sync source (dev boxes), or
    the one-disk deploy (Render: OPERATOR_DATA_DIR=/data, store at /data/knowledge_store, KB_DIR defaults to /data/kb while the sync
    source is /app/data/kb). Before this the deploy read a stale /data/kb/ACTIVE.json, so ads_library (and every visual note) was 0
    on live although the promoted view c0031739 carries 4584 ads_library docs. A test fixture pointing KB_DIR elsewhere is still
    read as-is (its store is not under its data dir).
    Third case (real-model review of b789e869, R12): the operator named a store (OPERATOR_KNOWLEDGE_STORE) and did NOT name a KB dir
    (OPERATOR_KB_DIR), and that store's view carries a promoted KB. An isolated server on a fresh data dir then reads the hydrated
    store instead of an empty DATA_DIR/kb ('ads_library has 0 active docs'). An explicit OPERATOR_KB_DIR still wins."""
    kb = Path(config.KB_DIR) if kb is None else Path(kb)
    try:
        if kb.resolve() == Path(config.KB_STORE_SOURCE).resolve(): return True
        data = Path(config.DATA_DIR).resolve()
        store = Path(config.KNOWLEDGE_STORE).resolve()
        has_view = (Path(config.STORE_VIEW) / "kb" / "ACTIVE.json").exists()
        if kb.resolve() == data / "kb" and (store == data / "knowledge_store" or data in store.parents) and has_view: return True
        return bool(getattr(config, "KS_EXPLICIT", False) and not getattr(config, "KB_DIR_EXPLICIT", False) and kb.resolve() == data / "kb" and has_view)
    except OSError: return False

def read_reason():
    """Why the KB is read from where it is, in one plain line (startup log, /ready)."""
    kb = Path(config.KB_DIR); view = Path(config.STORE_VIEW) / "kb"
    if store_managed(kb): return f"reading the knowledge store's promoted view ({view})"
    has_view = (view / "ACTIVE.json").exists()
    if getattr(config, "KB_DIR_EXPLICIT", False):
        return f"OPERATOR_KB_DIR is set, so {kb} is read as-is" + (f"; the store's promoted KB at {view} is NOT read (unset OPERATOR_KB_DIR to read it)" if has_view else "")
    if not has_view: return f"reading {kb}: the knowledge store at {config.KNOWLEDGE_STORE} has no promoted KB view (views/current/kb/ACTIVE.json is missing)"
    return f"reading {kb}; the store's promoted KB at {view} is NOT read (set OPERATOR_KNOWLEDGE_STORE to that store, without OPERATOR_KB_DIR, to read it)"

def manifest_path(cid): return Path(config.KB_DIR) / cid / "manifest.jsonl"   # ingestion write side

def read_manifest(cid, source=False):
    """App reads (default) come from the store's read view; ingestion scripts that rewrite a manifest pass source=True."""
    p = manifest_path(cid) if source else read_root() / cid / "manifest.jsonl"
    if not p.exists(): return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        try: out.append(json.loads(line))
        except ValueError: pass
    return out

def active_path(): return read_root() / "ACTIVE.json"
def active_write_path(): return Path(config.KB_DIR) / "ACTIVE.json"   # scripts/kb_build.py promotes here, then syncs the store

def superseded():
    """{corpus: {id: reason}}: docs replaced by a better copy of the same video (written by operator_ai/youtube_mac.py)."""
    try: return json.loads((read_root() / "superseded.json").read_text())
    except (OSError, ValueError): return {}

_ACTIVE_OVERRIDE = None   # set by scripts/kb_build.py to pre-build a snapshot before it is promoted
def active_ids():
    """The promoted snapshot ({corpus: {id: pinned file}} or legacy {corpus: [ids]}). Ingestion only writes files + manifests; nothing reaches the live app until
    scripts/kb_build.py promotes a snapshot (and pre-builds its index + embeddings). Missing file = no KB docs live."""
    def norm(d): return {k: (dict(v) if isinstance(v, dict) else {i: None for i in v}) for k, v in d.items()}
    if _ACTIVE_OVERRIDE is not None: return norm(_ACTIVE_OVERRIDE)
    try: return norm(json.loads(active_path().read_text()))
    except (OSError, ValueError): return {}

OWNER_ONLY = "owner_only"

def _pack_post_ids():
    """Post ids already covered by a packed watched lesson: the pack transcript supersedes the older crawler copy."""
    posts = set()
    act = active_ids().get("ads_packs", {})
    for m in read_manifest("ads_packs"):
        if m.get("status") == "ok" and m.get("post_id") and m["id"] in act:
            posts.add(str(m["post_id"]))
    return posts

def _library_post_id(m):
    pid = str(m.get("post_id") or m.get("lesson_id") or "")
    if pid.isdigit():
        return pid
    hit = re.search(r"/posts/(\d+)", m.get("url") or "")
    return hit.group(1) if hit else ""

def list_documents(third_party=None, include_owner_only=False):
    """Promoted KB documents that are switched on. Each dict matches corpus.list_documents() plus the metadata fields.
    visibility=owner_only docs (e.g. the private 1-1 call notes) are NEVER returned here unless include_owner_only=True, which only
    the owner-only endpoint uses. So they are never in the student/coach index, retrieval, citations or /api/source."""
    docs = []; act = active_ids()
    pack_posts = _pack_post_ids() if enabled(PUBLIC_UNLICENSED, third_party) else set()
    for cid, meta in CORPORA.items():
        if not enabled(meta["licence_status"], third_party): continue
        n = 0
        for m in read_manifest(cid):
            if m.get("status") != "ok" or m["id"] not in act.get(cid, {}): continue
            if m.get("visibility") == OWNER_ONLY and not include_owner_only: continue
            # a packed lesson supersedes the crawler's text copy of the same Kajabi post (visual notes are kept: no post id)
            if cid == LIBRARY and pack_posts and m.get("doc_type") in ("video", "lesson") and _library_post_id(m) in pack_posts: continue
            # pinned file: a promoted snapshot never changes under a running app, even when incremental ingest rewrites a doc
            p = read_root() / cid / (act[cid][m["id"]] or m["file"])
            if not p.exists(): continue
            n += 1
            third = is_third_party(meta["licence_status"])
            # Student-facing title: owner's own titles are fine (provider name is scrubbed anyway); third-party titles are replaced.
            # ads_packs (cite_title): course, lesson number and title, no author name (Junior, 29 Nov 2026)
            title = (m.get("title") or m["id"]) if (not third or cid == "ads_packs" or m.get("cite_title")) else f"{meta['method_label']} · reference {n:03d}"
            kind = "transcript" if meta["source"] == "youtube" and m.get("doc_type") != "show_notes" or m.get("doc_type") == "video" else "sop" if m.get("doc_type") == "sop" \
                else "visual" if m.get("doc_type") == "visual" else "article"   # visual: the library's key-frame notes (visual_knowledge.py)
            docs.append(dict(doc_id=f"{cid}:{m['id']}", kind=kind,
                             subkind=meta["method_label"], title=title, path=str(p), quality="ok",
                             corpus=cid, source=meta["source"], author=meta["author"], url=m.get("url", ""),
                             licence_status=meta["licence_status"], method_internal=meta["method_internal"],
                             method_label=meta["method_label"], internal_title=m.get("title", ""),
                             visibility=m.get("visibility", "all"),
                             # third-party material is never his; owner material is unconfirmed unless he has claimed it (provenance.py)
                             provenance=provenance.UNCONFIRMED if third or m.get("provenance") == provenance.UNCONFIRMED else provenance.for_doc(m.get("title", ""), str(p)),
                             **{k: m[k] for k in ("wistia_id", "section", "product", "doc_type", "short") if m.get(k)}))
    return docs

# ---------- transcript cleaning (YouTube auto-subtitles, WebVTT) ----------
_TAG = re.compile(r"<[^>]+>")
_TS = re.compile(r"^(\d\d:)?\d\d:\d\d\.\d{3}\s+-->\s+")

def _secs(ts):
    parts = ts.split(":"); s = float(parts[-1]) + 60 * int(parts[-2]) + (3600 * int(parts[-3]) if len(parts) > 2 else 0)
    return int(s)

def vtt_to_lines(vtt, words_per_line=45):
    """YouTube auto-captions repeat each phrase across rolling cues. Keep only new text, then pack into ~45-word lines.
    Returns [(start_seconds, text)] so citations can point at a timestamp."""
    cues, cur_t = [], 0
    for raw in vtt.splitlines():
        line = raw.strip()
        if not line or line.startswith(("WEBVTT", "Kind:", "Language:", "NOTE")): continue
        if _TS.match(line):
            cur_t = _secs(line.split()[0]); continue
        if line.isdigit(): continue
        txt = re.sub(r"\s+", " ", _TAG.sub("", line)).replace("&gt;", ">").replace("&lt;", "<").replace("&amp;", "&").replace("&nbsp;", " ").strip()
        if txt and not txt.startswith("["): cues.append((cur_t, txt))
    words, _out_words = [], []          # de-duplicate rolling captions: drop a cue line identical to the previous kept line
    prev = None
    for t, txt in cues:
        if txt == prev: continue
        prev = txt
        for w in txt.split(): words.append((t, w))
    lines, buf, start = [], [], None
    for t, w in words:
        if start is None: start = t
        buf.append(w)
        if len(buf) >= words_per_line and w[-1:] in ".?!" or len(buf) >= words_per_line * 2:
            lines.append((start, " ".join(buf))); buf, start = [], None
    if buf: lines.append((start or 0, " ".join(buf)))
    return lines

def times_for(path):
    """Line -> start-seconds sidecar (<doc>.times.json) for timestamped citations; None when the doc has no timestamps."""
    p = Path(path); t = p.with_name(p.name.rsplit(".txt", 1)[0] + ".times.json")
    try: return json.loads(t.read_text())
    except (OSError, ValueError): return None

def fmt_ts(sec): sec = int(sec); return f"{sec // 3600}:{sec % 3600 // 60:02d}:{sec % 60:02d}"
def fmt_mmss(sec):
    """mm:ss under an hour, h:mm:ss above (YouTube-style citation for video captions)."""
    sec = int(sec); return f"{sec // 60:02d}:{sec % 60:02d}" if sec < 3600 else fmt_ts(sec)
