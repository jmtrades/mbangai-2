"""Programme-library VISUAL notes and key-frame stills (CLAUDE_VISUAL_PROMPT, Junior 16 Nov 2026 02:12 UK).

Two record kinds in the knowledge store (operator_ai/knowledge_store.py), both source "haynes" (licence tag "haynes-visual"):
  haynes:visual:<wistia_id>  kind video-visual   view kb/ads_library/<lib_slug>/visual_<wid>.txt   (searchable text: title, summary,
                             On screen, Do / Don't, visual-only, spoken outline, key-frame captions; no URLs, no file paths)
                             meta.frames[] = {t, t_label, sha256, bytes, mime, note, brand_flags, show_ok, member_action}
  haynes:frame:<sha256>      kind visual-frame   view None (a JPEG is never view text: chunking would read it as UTF-8)

Views stay under kb/ads_library/, so the existing F-020 kill switch (library_licences 'haynes') removes the visual notes from member
retrieval exactly like the transcripts. Stills are read straight from the store's content-addressed blobs (sha256-checked) using the
record's meta in index.sqlite (read-only); nothing here writes outside an ingest.

Member safety for stills (used by the coach's one vision call per turn and by the optional still on the sources card):
  * only frames with show_ok, no brand_flags and no banned mark in their note are ever sent to the model or shown (brand_ok);
  * at most MAX_IMAGES stills and MAX_BYTES decoded bytes per turn;
  * a still token never carries a path, a doc id, a corpus slug or a hash in clear (sealed with the server key).

The real ingest needs the staging pack (records.jsonl, bodies/, image_blobs.json, branding_flags.jsonl) and the frames tree; see
AGENT_LOG 16 Nov (visual) for the exact command. This loader is a reconstruction of the pack's load_visual_knowledge.py to the record
shape in the brief: compare its dry-run counts with the pack's dry_run_store_verify.json before applying to a real store."""
import base64, hashlib, hmac, json, os, re, shutil, sqlite3, subprocess
from pathlib import Path

LICENCE = "haynes-visual"
AUTHORSHIP = "jeremy-haynes (paid course library, Junior's member access)"
MAX_IMAGES = 4
MAX_BYTES = 800 * 1024
DISK_FLOOR = 10 * 1024 ** 3
# trees the loader must never write to (the pack's own rule); the visual tree itself is read-only input
from .knowledge_store import VISUAL_FORBIDDEN as FORBIDDEN, VISUAL_TREE   # noqa: E402  (literals live in the store module)
_VIS_FILE = re.compile(r"(?:^|[\\/])visual_([A-Za-z0-9]+)\.txt$")

# Names and marks a member must never see on a still (the brief's list). A note that mentions any of them hides the still.
BANNED_MARKS = re.compile(r"\b(?:jeremy|haynes|m\s?bang|kajabi|wistia|high[\s-]*ticket\s+agency|hta|mim|personal\s+brand\s+university|"
                          r"internet\s+earners?\s+summit|shark|presented\s+by|watermark|logo|title[\s-]*card|byline)\b", re.I)
# Questions where seeing the still helps (layout, hook frame, funnel map, dashboard, ads manager, board, typography, split-screen).
VISUAL_Q = re.compile(r"\b(?:look(?:s)?\s+like|layout|laid\s+out|split[\s-]*screen|first\s+frame|frame[ds]?|thumbnail|slides?|screen(?:shot)?s?|"
                      r"dashboards?|ads?\s+manager|ad[\s-]*sets?\s+view|funnel\s+map|board|whiteboard|typography|fonts?|caption\s+pills?|"
                      r"lower[\s-]*thirds?|overlays?|visuals?|show\s+me|diagram|chart|mock[\s-]*ups?|builder|deck|b[\s-]*roll|shot|"
                      r"framing|colou?rs?|design|styled?|drawn|sheet|above\s+the\s+fold|(?:page|ad|screen|graphic|form|slide|post)\s+look)\b", re.I)

def is_visual_question(q): return bool(VISUAL_Q.search(q or ""))

# A question that names an ad platform the note never mentions is not covered by that note's stills (eval n01/n02: TikTok Shop,
# Google Performance Max vs a Meta-ads library). Showing a Meta screen for a Google question would mislead.
# P9 #2: a platform PRODUCT is captured with its product word ("TikTok Shop", "Seller Center"), so a TikTok ads note that only says
# "TikTok" and "Shop now" does not cover a TikTok Shop seller-dashboard question (eval n01).
_PLATFORMS = {"google": r"\bgoogle(?:\s+(?:merchant\s+cent(?:er|re)|business\s+profile|analytics))?\b|\bperformance\s+max\b|\bpmax\b|\badwords\b",
              "tiktok": r"\btik\s?tok(?:\s+(?:shop|seller\s+cent(?:er|re)|creator\s+marketplace))?\b", "linkedin": r"\blinked\s?in\b",
              "youtube": r"\byou\s?tube\b", "pinterest": r"\bpinterest\b", "snapchat": r"\bsnap(?:chat)?\b", "amazon": r"\bamazon\b",
              "x": r"\btwitter\b|\bx\s+ads\b", "reddit": r"\breddit(?:\s+ads)?\b",   # A9 (Junior, 20 Nov): Reddit has no library visuals
              "meta": r"\bmeta\b|\bfacebook\b|\binstagram\b|\bads\s+manager\b"}
def platform_mismatch(question, text):
    """True when the question names a platform (other than Meta) or one of its products that the note text never mentions.
    P8 #1: EVERY named phrase must be in the note: 'Google Performance Max' needs 'performance max' in the note, not just any 'Google'
    (a note that says 'put it in a Google Sheet' is not a lesson about Performance Max, so its stills are not shown)."""
    q, t = question or "", text or ""
    for k, p in _PLATFORMS.items():
        if k == "meta": continue
        for m in re.finditer(p, q, re.I):
            phrase = r"\s*".join(re.escape(w) for w in m.group(0).split())
            if not re.search(r"\b" + phrase + r"\b", t, re.I): return True
    return False

def showable(wid, root=None):
    """Number of stills of one visual note that pass brand_ok (meta only: no blob read)."""
    return sum(1 for f in frames_for(wid, root) if brand_ok(f))

def best_visual_hit(hits, top, floor=0.3, tries=8, root=None, question=""):
    """P6 item 10: the highest-scoring retrieval hit that is a library visual note with at least one showable still (score >= floor * top),
    else None. Notes whose stills are all brand-flagged are skipped, so the vision step gets a note it can actually use."""
    seen = set()
    for h in sorted(hits or [], key=lambda h: -h.get("score", 0)):
        if h.get("score", 0) < top * floor: break
        w = wid_of(getattr(h["chunk"], "path", ""))
        if not w or w in seen or platform_mismatch(question, getattr(h["chunk"], "text", "")): continue
        seen.add(w)
        if showable(w, root): return h
        if len(seen) >= tries: break
    return None

_VIS_DOCS = {}
_FB_STOP = frozenset("a an the of on in for to and or is are be it my i me you your what how does do should look looks like laid out layout show "
                     "describe when one that this with by at as so if want".split())
def _fb_stem(w): return re.sub(r"(?:ing|es|s)$", "", w)
def _fb_terms(text): return [_fb_stem(w) for w in re.findall(r"[a-z][a-z0-9-]+", (text or "").lower()) if w not in _FB_STOP and len(w) > 2]

def fallback_visual_hit(ix, question, ok=lambda h: True, root=None):
    """Retest 29b01706 (v12/v19/v21, A9/A11): a visual question whose general top hits hold no library visual note gets a second,
    visual-notes-only search on its content words. A note qualifies only when it is about the question (>= 60% of the content words
    in the note, or a two-word phrase of the question in it), names no platform the question doesn't ask about the other way round
    (platform_mismatch), and has a showable still. Returns the best hit (score-tagged) or None. No model call."""
    key = id(ix)
    if key not in _VIS_DOCS:
        _VIS_DOCS.clear()
        by = {}
        for c in getattr(ix, "chunks", None) or []:
            if wid_of(getattr(c, "path", "")): by.setdefault(c.doc_id, []).append(c)
        _VIS_DOCS[key] = by
    by = _VIS_DOCS[key]
    if not by: return None
    st = _fb_terms(question); ust = set(st)
    if len(ust) < 2: return None
    bis = [f"{a} {b}" for a, b in zip(st, st[1:])]
    best, seen = None, set()
    for h in ix.search(" ".join(st), k=40, doc_ids=set(by)):
        c = h["chunk"]; d = c.doc_id
        if d in seen or not ok(h): continue
        seen.add(d)
        full = " ".join(_fb_terms(" ".join(x.text for x in by.get(d, [c]))))
        if platform_mismatch(question, full): continue
        cov = sum(1 for w in ust if re.search(r"\b" + re.escape(w), full)) / len(ust)
        bi = sum(1 for b in bis if b in full)
        if cov < 0.6 and not bi: continue
        w = wid_of(c.path)
        if not w or not showable(w, root): continue
        s = bi * 2 + cov * 3
        if best is None or s > best[0]: best = (s, h)
    return best[1] if best else None

def wid_of(path):
    """wistia id for a visual note's view path (…/ads_library/<slug>/visual_<wid>.txt), else None."""
    p = str(path or "")
    if "ads_library" not in p.replace("\\", "/"): return None
    m = _VIS_FILE.search(p)
    return m.group(1) if m else None

# MASTER_ALL NEW-14: member-facing course stills stay OFF until Junior decides the library licence (NJ-13). Box-only switch.
STILLS_FLAG = "member_course_stills"
THIRD_PARTY = re.compile(r"\b(?:master\s+internet\s+marketing|click\s*funnels?|kartra|kajabi|teachable|thinkific|go\s*high\s*level|leadpages|"
                         r"unbounce|systeme(?:\.io)?|samcart|thrivecart|browser|address\s+bar|tabs?|chrome|safari|firefox|url\s+bar|"
                         r"editor|dashboard\s+of|another\s+marketer|someone\s+else's)\b", re.I)


APPROVED_KEY = "approved_course_stills"   # box-only list of still sha256s Junior approved by hand


def still_approved(frame):
    """NEW-14: the manual approval for one still (on the frame, or its sha256 on the box-only approved list)."""
    if frame.get("approved") is True: return True
    try:
        from . import settings
        return str(frame.get("sha256") or "") in set(settings.get(APPROVED_KEY, []) or [])
    except Exception: return False


def member_stills_on():
    try:
        from . import settings
        return settings.get(STILLS_FLAG, False) is True
    except Exception: return False


def brand_ok(frame):
    """The member-safety check for one still: show_ok, no brand flags, no banned name/mark or third-party UI / browser chrome in its note
    or OCR text (NEW-14), and a manual approval on that still."""
    if not isinstance(frame, dict) or frame.get("show_ok") is not True: return False
    if frame.get("brand_flags"): return False
    if str(frame.get("member_action") or "may-show") != "may-show": return False
    text = " ".join(str(frame.get(k) or "") for k in ("note", "ocr", "text"))
    if BANNED_MARKS.search(text) or THIRD_PARTY.search(text): return False
    return still_approved(frame)

def _mime(b):
    if b[:3] == b"\xff\xd8\xff": return "image/jpeg"
    if b[:8] == b"\x89PNG\r\n\x1a\n": return "image/png"
    if b[:4] == b"RIFF" and b[8:12] == b"WEBP": return "image/webp"
    return None

# ---------------------------------------------------------------- read side (app): frames for a visual note, straight from the store
def _store_root():
    from . import config
    return Path(config.KNOWLEDGE_STORE)

def record_meta(wid, root=None):
    """meta of the newest version of haynes:visual:<wid> (read-only on index.sqlite), or None (missing / withdrawn / no store)."""
    root = Path(root or _store_root()); db = root / "index.sqlite"
    if not wid or not db.exists(): return None
    try:
        c = sqlite3.connect(f"file:{db.as_posix()}?mode=ro", uri=True, timeout=5)
        try: r = c.execute("select meta, status from records where rid=? order by ver desc limit 1", (f"haynes:visual:{wid}",)).fetchone()
        finally: c.close()
    except sqlite3.Error:
        return None
    if not r or r[1] != "ok": return None
    try: return json.loads(r[0] or "{}")
    except ValueError: return None

def frames_for(wid, root=None):
    return [f for f in ((record_meta(wid, root) or {}).get("frames") or []) if isinstance(f, dict) and f.get("sha256")]

def read_frame(frame, root=None):
    """(bytes, mime) of a showable still, sha256-verified against its blob; None when it is not safe or not readable."""
    if not brand_ok(frame): return None
    h = str(frame.get("sha256") or "")
    if not re.fullmatch(r"[0-9a-f]{64}", h): return None
    p = Path(root or _store_root()) / "blobs" / h[:2] / h
    try: b = p.read_bytes()
    except OSError: return None
    if hashlib.sha256(b).hexdigest() != h: return None
    m = _mime(b)
    return (b, m) if m else None

def _words(t): return {w for w in re.findall(r"[a-z0-9]{3,}", (t or "").lower())}

def pick_frames(question, notes, root=None, max_images=MAX_IMAGES, max_bytes=MAX_BYTES):
    """Up to max_images showable stills (<= max_bytes in total) from the visual notes among `notes` (member_method.notes_meta rows),
    best-matching first: notes in retrieval order, frames by word overlap of their caption with the question.
    Returns [{"bytes", "mime", "sha256", "wid", "ref", "t_label"}]. Never a flagged or unverifiable still."""
    out, total, seen = [], 0, set()
    qw = _words(question)
    for i, n in enumerate(notes or [], 1):
        wid = n.get("_visual") or wid_of(n.get("_path"))
        if not wid or platform_mismatch(question, n.get("text")): continue
        fr = [f for f in frames_for(wid, root) if brand_ok(f)]
        fr.sort(key=lambda f: (-len(qw & _words(f.get("note"))), float(f.get("t") or 0)))
        for f in fr:
            if len(out) >= max_images: return out
            if f["sha256"] in seen: continue
            got = read_frame(f, root)
            if not got: continue
            b, m = got
            if total + len(b) > max_bytes: continue
            seen.add(f["sha256"]); total += len(b)
            out.append({"bytes": b, "mime": m, "sha256": f["sha256"], "wid": wid, "ref": f"S{i}", "t_label": f.get("t_label") or ""})
    return out

# ---------------------------------------------------------------- still tokens (sources card): sealed, no path / id / hash in clear
def _key():
    from .agentpc import viewer_auth
    return viewer_auth._key()

def _stream(key, nonce, n):
    out = b""; i = 0
    while len(out) < n:
        out += hmac.new(key, b"still|" + nonce + i.to_bytes(4, "big"), hashlib.sha256).digest(); i += 1
    return out[:n]

def _b64(b): return base64.urlsafe_b64encode(b).decode().rstrip("=")
def _unb64(s): return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))

_TOKEN_NAMES = re.compile(r"haynes|jeremy|bang|kajabi|wistia|mim|hta|shark", re.I)
def still_token(wid, sha256):
    key = _key(); pt = bytes.fromhex(sha256) + str(wid).encode()[:32]
    for _ in range(64):   # random nonce; re-roll the (astronomically rare) token whose base64 happens to spell a banned name
        nonce = os.urandom(8)
        ct = bytes(a ^ b for a, b in zip(pt, _stream(key, nonce, len(pt))))
        tag = hmac.new(key, b"still-tag|" + nonce + ct, hashlib.sha256).digest()[:12]
        tok = _b64(nonce + ct + tag)
        if not _TOKEN_NAMES.search(tok): return tok
    return tok

def open_still(token):
    """(wid, sha256) for a token this server minted, else None."""
    try: raw = _unb64(str(token or ""))
    except Exception: return None
    if len(raw) < 8 + 33 + 12 or len(raw) > 8 + 64 + 12: return None
    key = _key(); nonce, ct, tag = raw[:8], raw[8:-12], raw[-12:]
    if not hmac.compare_digest(tag, hmac.new(key, b"still-tag|" + nonce + ct, hashlib.sha256).digest()[:12]): return None
    pt = bytes(a ^ b for a, b in zip(ct, _stream(key, nonce, len(ct))))
    wid = pt[32:].decode("ascii", "ignore")
    return (wid, pt[:32].hex()) if re.fullmatch(r"[A-Za-z0-9]+", wid) else None

def still_url(wid, sha256): return f"/api/coach/still/{still_token(wid, sha256)}"

def serve_still(token, root=None):
    """(bytes, mime) for the sources card, after the F-020 licence check and a fresh brand check of the still; else None."""
    from . import library_licences
    if not member_stills_on(): return None   # NEW-14: off until NJ-13
    if not library_licences.licensed("haynes"): return None
    got = open_still(token)
    if not got: return None
    wid, h = got
    f = next((x for x in frames_for(wid, root) if x.get("sha256") == h), None)
    return read_frame(f, root) if f else None

# ---------------------------------------------------------------- ingest (staging pack -> store), with the pack's safety rails
class IngestRefused(RuntimeError): pass

def _posix(p):
    try: return Path(p).resolve().as_posix()
    except OSError: return Path(p).as_posix()

def _under(p, root): p, root = _posix(p).rstrip("/") + "/", _posix(root).rstrip("/") + "/"; return p.startswith(root) or p == root

def _origin_ok(repo):
    try:
        r = subprocess.run(["git", "remote", "get-url", "origin"], cwd=str(repo), capture_output=True, text=True, timeout=10)
        return "jmtrades/mbangai-2" in (r.stdout or "")
    except Exception:
        return False

def guard_store(store_root, pack=None, frames_root=None, allow_primary=False):
    """Refuse a store under a forbidden tree, inside the pack or the frames tree, or the primary store (any checkout's
    data/knowledge_store or OPERATOR_KNOWLEDGE_STORE) unless allow_primary on a jmtrades/mbangai-2 checkout."""
    s = _posix(store_root); bare = re.sub(r"^[A-Za-z]:", "", s)   # Windows resolves /workspace/x to C:/workspace/x
    # Also the path as given. resolve() follows a symlink (this box maps /workspace onto the checkout), which used to
    # walk a forbidden tree out from under the check.
    given = Path(str(store_root)).as_posix()
    for f in FORBIDDEN:
        if any(x == f or x.startswith(f + "/") for x in (s, bare, given)): raise IngestRefused(f"refused: store {s} is under the protected tree {f}")
    for p in (pack, frames_root):
        if p and _under(s, p): raise IngestRefused(f"refused: store {s} is inside a read-only input ({_posix(p)})")
    from . import config, knowledge_store as ks
    primaries = {_posix(config.KNOWLEDGE_STORE), _posix(ks.ROOT), _posix(Path(ks.LIVE_ROOT) / "data" / "knowledge_store")}
    if s in primaries or s.endswith("/data/knowledge_store"):
        if not allow_primary: raise IngestRefused(f"refused: {s} is a primary knowledge store; use a temp store, or pass --ingest-checkout on the dedicated ingest checkout")
        repo = Path(s).parent.parent
        if not _origin_ok(repo): raise IngestRefused(f"refused: {repo} is not a jmtrades/mbangai-2 checkout")

def disk_ok(path, floor=DISK_FLOOR):
    p = Path(path)
    while not p.exists() and p != p.parent: p = p.parent
    return shutil.disk_usage(str(p)).free >= floor

def _read_jsonl(p):
    p = Path(p)
    if not p.exists(): return []
    out = []
    for line in p.read_text(encoding="utf-8").splitlines():
        if line.strip():
            try: out.append(json.loads(line))
            except ValueError: pass
    return out

_URL = re.compile(r"https?://\S+|www\.\S+", re.I)
_FPATH = re.compile(r"(?:/workspace/|/home/|/tmp/|[A-Za-z]:\\)\S*")
def clean_body(t):
    """View text: no URLs and no file paths (names stay as in the transcripts; scrubbed at serve time)."""
    return "\n".join(_FPATH.sub("", _URL.sub("", ln)).rstrip() for ln in (t or "").splitlines()).strip() + "\n"

def _remap(src, frames_root):
    """image_blobs.json paths are under VISUAL_TREE; on another machine --frames-root points at that tree's copy."""
    s = str(src or "")
    if frames_root and s.startswith(VISUAL_TREE): return Path(frames_root) / s[len(VISUAL_TREE):]
    if frames_root and s and not s.startswith("/") and not re.match(r"[A-Za-z]:", s): return Path(frames_root) / s   # final pack: relative paths
    return Path(s)

def _frame_rows(rec, blobs, flags, frames_root, report):
    """Normalised meta.frames[] for one record, with each still's bytes (missing or hash-mismatched files are dropped and counted)."""
    out = []
    for f in rec.get("frames") or (rec.get("meta") or {}).get("frames") or []:   # interim shape, or the final pack's store-shaped rows
        h = str(f.get("sha256") or "").lower()
        if not re.fullmatch(r"[0-9a-f]{64}", h): report["bad_frame_rows"] += 1; continue
        src = _remap(blobs.get(h) or f.get("path") or f.get("src") or "", frames_root)
        try: b = src.read_bytes()
        except OSError: report["frames_missing"] += 1; continue
        if hashlib.sha256(b).hexdigest() != h: report["frames_bad_hash"] += 1; continue
        mime = _mime(b)
        if not mime: report["frames_not_image"] += 1; continue
        bf = sorted(set(f.get("brand_flags") or []) | set(flags.get(h) or []))
        show = bool(f.get("show_ok", True)) and not bf and not BANNED_MARKS.search(str(f.get("note") or ""))
        if not show and not bf and BANNED_MARKS.search(str(f.get("note") or "")): bf = ["note-mentions-mark"]
        out.append(({"t": f.get("t"), "t_label": f.get("t_label") or "", "sha256": h, "bytes": len(b), "mime": mime,
                     "note": str(f.get("note") or "")[:400], "brand_flags": bf, "show_ok": show,
                     "member_action": "may-show" if show else "skip-or-blur"}, b))
    return out

def ingest_haynes_visual(pack, store=None, frames_root=None, allow_primary=False, dry_run=False, disk_floor=DISK_FLOOR, build_view=True, locked=False):
    """Stage + commit the visual notes and their stills through Store.stage / Store.commit (idempotent, incremental: only changed rids get
    a new version), regenerate the ads-library manifest (doc_type "visual" rows), then build the read view. Read-only on the pack and the
    frames tree. Returns a report dict ({"ok": False, "refused": ...} when a safety rail stops it)."""
    from . import knowledge_store as ks
    pack = Path(pack); st = store or ks.Store()
    report = dict(ok=False, pack=str(pack), store=str(st.root), dry_run=bool(dry_run), records=0, visual_staged=0, visual_unchanged=0,
                  frames_staged=0, frames_unchanged=0, frames_flagged=0, frames_may_show=0, frames_missing=0, frames_bad_hash=0,
                  frames_not_image=0, bad_frame_rows=0, bodies_missing=0, new_image_bytes=0, no_transcript=[], commit=None)
    try:
        if not (pack / "records.jsonl").exists(): raise IngestRefused(f"refused: no records.jsonl in {pack}")
        if not dry_run: guard_store(st.root, pack, frames_root, allow_primary)
        if not disk_ok(st.root, disk_floor): raise IngestRefused("refused: free disk is under the 10 GB floor")
    except IngestRefused as e:
        report["refused"] = str(e); return report
    try: blobs = {k.lower(): v for k, v in json.loads((pack / "image_blobs.json").read_text(encoding="utf-8")).items()}
    except (OSError, ValueError): blobs = {}
    flags = {}
    for r in _read_jsonl(pack / "branding_flags.jsonl"):
        h = str(r.get("sha256") or "").lower()
        if h: flags.setdefault(h, set()).update(r.get("flags") or [r.get("flag") or "flagged"])
    have_store = (Path(st.root) / "index.sqlite").exists()
    if not dry_run: st.init()
    import contextlib
    ctx = contextlib.nullcontext() if (locked or dry_run) else st.lock()
    batch = []
    with ctx:
        for n, rec in enumerate(_read_jsonl(pack / "records.jsonl"), 1):
            rc = rec.get("cite") or {}
            wid = str(rec.get("wistia_id") or rec.get("wid") or rc.get("wistia_id") or "").strip()
            if not re.fullmatch(r"[A-Za-z0-9]+", wid): continue
            report["records"] += 1
            bp = pack / "bodies" / f"{wid}.txt"
            try: raw = bp.read_bytes()
            except OSError: report["bodies_missing"] += 1; continue
            body = raw.decode("utf-8", "replace")
            if _URL.search(body) or _FPATH.search(body): body = clean_body(body); report["bodies_cleaned"] = report.get("bodies_cleaned", 0) + 1
            elif rec.get("text_sha256") and hashlib.sha256(raw).hexdigest() != rec["text_sha256"]: report["bodies_bad_hash"] = report.get("bodies_bad_hash", 0) + 1; continue
            if len(body.split()) < 5: report["bodies_missing"] += 1; continue
            frames = _frame_rows(rec, blobs, flags, frames_root, report)
            for fm, _ in frames:
                report["frames_may_show" if fm["show_ok"] else "frames_flagged"] += 1
            if n % 100 == 0 and not disk_ok(st.root, disk_floor):
                report["refused"] = "stopped: free disk fell under the 10 GB floor (nothing committed)"; return report
            slug = ks._safe(rec.get("product_slug") or rec.get("lib_slug") or rec.get("product") or rc.get("product") or "")
            if not rec.get("view") and str(rc.get("file") or "").startswith(f"kb/{ks.LIBRARY_CORPUS}/"): rec = dict(rec, view=rc["file"])
            view = rec.get("view") if str(rec.get("view") or "").startswith(f"kb/{ks.LIBRARY_CORPUS}/") else f"kb/{ks.LIBRARY_CORPUS}/{ks._lib_slug(slug)}/visual_{wid}.txt"
            post = str(rec.get("lesson_id") or rec.get("post_id") or rc.get("lesson_id") or "")
            trid = f"haynes:video:{wid}"
            has_tx = bool(have_store and st.current(trid))
            if not has_tx: report["no_transcript"].append(wid)
            lrid = f"haynes:lesson:{post}" if post else ""
            tags = dict(licence=LICENCE, wistia_id=wid, lesson_id=post, transcript_rid=trid if has_tx else "", lesson_rid=lrid,
                        matching_record_id=trid if has_tx else lrid)
            cite = dict(tags, product=rec.get("product") or rc.get("product") or "", module=rec.get("module") or rc.get("module") or "",
                        lesson=rec.get("title") or rec.get("lesson") or rc.get("lesson") or "",
                        locator="visual notes + key frames", file=view)
            meta = dict(tags, frames=[fm for fm, _ in frames])
            title = str(rec.get("title") or rec.get("lesson") or wid)[:200]
            if dry_run:
                prev = st.current(f"haynes:visual:{wid}") if have_store else None
                report["visual_staged" if not prev or prev["blob"] != ks.sha_bytes(body.encode()) else "visual_unchanged"] += 1
                for fm, b in frames:
                    if have_store and st.current(f"haynes:frame:{fm['sha256']}"): report["frames_unchanged"] += 1
                    else: report["frames_staged"] += 1; report["new_image_bytes"] += len(b)
                continue
            for fm, b in frames:
                existed = st.blob_path(fm["sha256"]).exists()
                if st.stage(batch, f"haynes:frame:{fm['sha256']}", b, source="haynes", authorship=AUTHORSHIP, kind="visual-frame",
                            title=f"{title} · {fm['t_label']}"[:200], view=None, origin="visual frame",
                            cite=dict(licence=LICENCE, wistia_id=wid, sha256=fm["sha256"], mime=fm["mime"], t_label=fm["t_label"]),
                            meta=dict(licence=LICENCE, wistia_id=wid, sha256=fm["sha256"], mime=fm["mime"], bytes=fm["bytes"],
                                      show_ok=fm["show_ok"], brand_flags=fm["brand_flags"])):
                    report["frames_staged"] += 1
                    if not existed: report["new_image_bytes"] += len(b)
                else: report["frames_unchanged"] += 1
            rid = f"haynes:visual:{wid}"
            prev_meta = record_meta(wid, st.root) or {}
            frames_changed = [f.get("sha256") for f in prev_meta.get("frames") or []] != [f["sha256"] for f in meta["frames"]] or \
                             [(f.get("show_ok"), f.get("brand_flags")) for f in prev_meta.get("frames") or []] != [(f["show_ok"], f["brand_flags"]) for f in meta["frames"]]
            if st.stage(batch, rid, body.encode(), source="haynes", authorship=AUTHORSHIP, kind="video-visual", title=title, view=view,
                        origin="visual notes", cite=cite, meta=meta, force=bool(st.current(rid)) and frames_changed):
                report["visual_staged"] += 1
            else: report["visual_unchanged"] += 1
        if dry_run:
            report["ok"] = True; return report
        if batch:
            if not disk_ok(st.root, disk_floor):
                report["refused"] = "stopped: free disk fell under the 10 GB floor (nothing committed)"; return report
            ks.stage_library_manifest(st, batch)
            c = st.commit(batch, note=f"ingest haynes-visual {pack.name}")
            report["commit"] = c and c["id"]; report["puts"] = c and c["n_put"]
    if batch and build_view:
        if disk_ok(st.root, disk_floor): st.build_view(); report["view_built"] = True
        else: report["view_built"] = False; report["note"] = "view NOT built: free disk under the 10 GB floor"
    report["ok"] = True
    ks.log(f"ingest haynes-visual {pack}: {report['visual_staged']} visual + {report['frames_staged']} frame versions", st.root)
    return report
