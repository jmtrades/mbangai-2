"""Files dropped into the agent chat: PDFs, docs, transcripts (txt/vtt/srt/md/csv/docx), images (ad creatives, screenshots) and
audio/video (call recordings, VSLs). Each becomes text the reviewers can work on. Private to the uploader, stored under the
data dir, never sent anywhere except the AI read (vision for images, speech-to-text for audio)."""
import json, os, re, secrets, subprocess, tempfile, time, zipfile, io
from pathlib import Path
from . import llm, voice, upload_guard, upload_photo

MAX_BYTES = 40 * 1024 * 1024
MAX_TEXT = 60000
PDF_PAGES, PDF_TEXT = 400, 240000   # B1: a deck of a hundred slides or more is read to its end; past this the member is told where reading stopped
TEXT_EXT = {"txt", "md", "vtt", "srt", "csv", "json", "html", "htm"}
IMG_EXT = {"png", "jpg", "jpeg", "webp", "gif", "heic", "heif", "avif"}
AV_EXT = {"mp3", "wav", "m4a", "ogg", "webm", "mp4", "mov", "m4v", "aac", "mkv"}
DOC_EXT = {"pdf", "docx"}
MIME = {"png": "image/png", "jpg": "image/jpeg", "jpeg": "image/jpeg", "webp": "image/webp", "gif": "image/gif", "heic": "image/heic", "heif": "image/heif", "avif": "image/avif"}

class UploadError(Exception): pass

def _refuse_known_bad(*parts, path=None, drop=()):
    """A listed malware signature (upload_guard) in the bytes, the file or the text read out of it: nothing is kept and the
    refusal never repeats what was found. `drop` = files already written for this upload, removed before refusing."""
    try:
        upload_guard.check(*parts)
        if path is not None: upload_guard.check_file(path)
    except upload_guard.KnownBad as e:
        for q in drop: Path(q).unlink(missing_ok=True)
        raise UploadError(str(e)) from None

def _dir(user):
    from .agent_memory import scope_dir
    d = scope_dir("agent_uploads") / re.sub(r"[^a-zA-Z0-9_.-]", "_", user)[:60]; d.mkdir(parents=True, exist_ok=True); return d
def _safe_name(n):
    name = re.sub(r"[^\w .()-]", "_", (n or "file").split("/")[-1].split("\\")[-1]).strip() or "file"
    suffix = Path(name).suffix
    if len(name) > 120 and 1 < len(suffix) <= 10:
        return name[:120-len(suffix)] + suffix
    return name[:120]

def _vtt(t):
    t = re.sub(r"^(WEBVTT.*|NOTE.*|\d+)\s*$", "", t, flags=re.M)
    t = re.sub(r"^\d{1,2}:\d{2}(?::\d{2})?[.,]\d{3}\s*-->.*$", "", t, flags=re.M)
    t = re.sub(r"<v(?:\.[\w.-]+)*\s+([^>]{1,40})>", r"\1: ", t)   # t985u: a caption file's voice tags are its speaker names; keep them as "Name: "
    t = re.sub(r"<[^>]+>", "", t)
    return re.sub(r"\n{2,}", "\n", t).strip()

DOCX_MAX_XML = 40 * 1024 * 1024
_EDGE = re.compile(r"word/(header|footer)\d*\.xml")
def docx_edges(b):
    """v7 item 10: ({"header": [text], "footer": [text]}, [the ones that couldn't be read]). Word keeps a copy per section and page kind, so
    the same words come once. All the parts together stay under the size limit the document itself has."""
    got, bad, left = {"header": [], "footer": []}, [], DOCX_MAX_XML
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        for info in sorted((i for i in z.infolist() if _EDGE.fullmatch(i.filename)), key=lambda i: (len(i.filename), i.filename)):
            kind = _EDGE.fullmatch(info.filename)[1]
            try:
                if info.file_size > left: raise ValueError("too large")
                with z.open(info) as f: x = f.read(left + 1)
                if len(x) > left: raise ValueError("too large")
                left -= len(x); x = x.decode("utf-8", "strict")
                if "<" not in x: raise ValueError("not a document part")
            except Exception:
                if kind not in bad: bad.append(kind)
                continue
            x = re.sub(r"(?s)<w:(instrText|delText)\b[^>]*>.*?</w:\1>", "", x)   # "PAGE \* MERGEFORMAT" is Word's own code
            x = re.sub(r"<w:(?:tab|br|cr)\b[^>]*/>", " ", re.sub(r"</w:p>", "\n", x))
            text = "\n".join(s for s in (re.sub(r"\s+", " ", ln).strip() for ln in re.sub(r"<[^>]+>", "", x).split("\n")) if s)
            if re.search(r"[^\W\d_]", text) and text not in got[kind]: got[kind].append(text)
    return got, bad

def docx_parts(b):
    """(text, [header/footer that couldn't be read]): the header first, the body, then the footer, each under its own label."""
    body = _docx(b)
    try: edges, bad = docx_edges(b)
    except Exception: return body, ["header", "footer"]
    head, foot = ("\n".join(edges[k]) for k in ("header", "footer"))
    if head or foot: body = body.strip()[:max(0, MAX_TEXT - len(head) - len(foot) - 40)]   # a long document never pushes its own footer out
    return (f"Header:\n{head}\n\n" if head else "") + body + (f"\n\nFooter:\n{foot}\n" if foot else ""), bad

def _docx(b):
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        if z.getinfo("word/document.xml").file_size > DOCX_MAX_XML: raise ValueError("That document is too large to read.")   # a zip bomb unpacks to gigabytes
        with z.open("word/document.xml") as f: x = f.read(DOCX_MAX_XML + 1)[:DOCX_MAX_XML].decode("utf-8", "replace")
    x = re.sub(r"</w:p>", "\n", x); return re.sub(r"<[^>]+>", "", x)

_NICE = ["nice", "-n", "10"] if __import__("shutil").which("nice") else []   # Windows without Git tools has no `nice`: run plain rather than fail

def _pdf(b):
    # a closed file in a temp dir, not an open NamedTemporaryFile: Windows will not let pdftotext open a file this process holds open
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "in.pdf"); open(src, "wb").write(b)
        r = subprocess.run(_NICE + ["pdftotext", "-layout", "-l", str(PDF_PAGES), src, "-"], capture_output=True, timeout=90)
    return r.stdout.decode("utf-8", "replace")

def _pdf_total(b):
    """How many pages the file has, or 0 when that can't be told."""
    try:
        with tempfile.TemporaryDirectory() as d:
            src = os.path.join(d, "in.pdf"); open(src, "wb").write(b)
            r = subprocess.run(_NICE + ["pdfinfo", src], capture_output=True, timeout=30)
        m = re.search(rb"^Pages:\s+(\d+)", r.stdout, re.M)
        return int(m[1]) if m else 0
    except Exception: return 0

def pdf_text(b):
    """(text, {pages, pages_total, pages_read, truncated}): whole pages only, so nothing stops in the middle of a slide."""
    raw = _pdf(b).split("\f")
    if len(raw) > 1 and not raw[-1].strip(): raw.pop()
    pages, size = [], 0
    for p in raw:
        p = re.sub(r"[ \t]+", " ", p).strip(); size += len(p) + 2
        if size > PDF_TEXT: break
        pages.append(p)
    total = max(_pdf_total(b), len(raw))
    return "\n\n".join(pages), {"pages": pages, "pages_total": total, "pages_read": len(pages), "truncated": len(pages) < total}

def read_note(meta):
    """What was not read, in one plain sentence. '' when everything was."""
    unread = [k for k in (meta or {}).get("unread_parts") or () if k in ("header", "footer")]
    if unread: return f"I read the main text of {meta.get('name') or 'that Word file'} but couldn't read its {' or '.join(unread)}. If it matters here, paste it and I'll use it."
    if not (meta or {}).get("truncated"): return ""
    n, total = int(meta.get("pages_read") or 0), int(meta.get("pages_total") or 0)
    return f"I read {n} of the {total} pages in {meta.get('name') or 'that PDF'}. Send the rest as a separate PDF and I'll read that too."

def _pdf_pages(b, n=3):
    """PNG bytes of the first n pages (for scanned PDFs with no text layer)."""
    with tempfile.TemporaryDirectory() as d:
        src = os.path.join(d, "in.pdf"); open(src, "wb").write(b)
        try: subprocess.run(_NICE + ["pdftoppm", "-png", "-r", "110", "-f", "1", "-l", str(n), src, os.path.join(d, "p")], capture_output=True, timeout=90)
        except Exception: return []
        return [open(os.path.join(d, f), "rb").read() for f in sorted(os.listdir(d)) if f.endswith(".png")]

VISION_SYS = ("You read marketing images for a direct-response coach. Describe exactly what is visible (no guessing about people's identity, never name a real person). "
              "Transcribe every word of on-image text verbatim first, then describe layout, focal point, colours, the offer/claim being made, CTA, and anything that looks like an income claim, "
              "testimonial or before/after. Plain text, short sections: TEXT ON IMAGE, WHAT IT SHOWS, CLAIMS/CTA.")

MOVIE_MIME = {"video/mp4": "mp4", "video/quicktime": "mov", "video/webm": "webm", "video/x-m4v": "m4v", "video/x-matroska": "mkv"}

def movie_name(name, content_type):
    # Some phone share sheets give the browser a blob with no extension.
    ext = MOVIE_MIME.get((content_type or "").split(";")[0].strip().lower())
    return name + "." + ext if ext and "." not in name else name


MOVIE_EXT = {"mp4", "mov", "m4v", "mkv", "webm"}          # videos: streamed to disk (up to 1 GB) and transcribed with word timings for the ad editor

def save_video(user, name, src_path, *, original=False, review=False):
    """A video already streamed to a temp file: moved in, checked, transcribed with word timings (cached for the video ad editor)."""
    from . import video_ads as VA
    src = Path(src_path); size = src.stat().st_size if src.exists() else 0
    if not size: raise UploadError("That file is empty.")
    if size > VA.MAX_BYTES: src.unlink(missing_ok=True); raise UploadError("That video is over 1 GB. Export a shorter or smaller version (1080p H.264 is plenty) and try again.")
    _refuse_known_bad(path=src, drop=(src,))   # before the move, the probe and the transcript
    name = _safe_name(name); ext = name.rsplit(".", 1)[-1].lower() if "." in name else "mp4"
    fid = time.strftime("%Y%m%d") + secrets.token_hex(5)
    path = _dir(user) / f"{fid}.{ext}"; os.replace(src, path) if src.parent == path.parent else (path.write_bytes(src.read_bytes()), src.unlink(missing_ok=True))
    note, text = "", ""
    # The minimum for an ad cut does not apply to reviewing a phone clip.
    try: info = VA.probe(path, for_placement=original or review)
    except VA.VideoError as e:
        if e.kind != "no_video" or "only sound" not in e.msg: path.unlink(missing_ok=True); raise UploadError(f"{e.msg} {e.fix}".strip()) from None
        info = {"has_audio": True, "used": VA.MAX_SECS, "audio_only": True}
    try:
        tr = {} if original else VA.transcribe(path, info, path.with_suffix(".words.json"))
        text = VA.plain_text(tr.get("words") or []) or tr.get("text") or ""
        if info.get("has_audio") is False: note = "Video saved. It has no sound, so there's nothing to transcribe."
    except VA.VideoError: note = "Video saved. I couldn't transcribe it. Paste the transcript to review the words."
    except Exception: note = "Video saved, but I couldn't pull the words out of it."
    if original: note = "Original ready for editing."
    elif info.get("trimmed") and text.strip(): note = "Only the first 15 minutes were transcribed."
    elif info.get("has_audio") and not text.strip() and not note:
        note = "Recording saved. No speech was transcribed."
    text = re.sub(r"[ \t]+", " ", text or "").strip()[:MAX_TEXT]
    meta = {"id": fid, "name": name, "ext": ext, "kind": "recording", "bytes": size, "words": len(text.split()), "note": note, "created": time.time(),
            "secs": info.get("duration"), "video": not info.get("audio_only"), "has_audio": info.get("has_audio"),
            "partial": bool(info.get("trimmed") or len(text) >= MAX_TEXT)}
    (path.parent / f"{fid}.json").write_text(json.dumps({**meta, "text": text}))
    return {**meta, "preview": None, "excerpt": text[:280]}

def save(user, name, data: bytes, content_type="", *, original=False):
    if not data: raise UploadError("That file is empty.")
    _refuse_known_bad(data)   # before anything is written, parsed or sent to a model
    name = movie_name(name, content_type)
    _n = _safe_name(name)
    if "." in _n and _n.rsplit(".", 1)[-1].lower() in MOVIE_EXT:
        tmp = _dir(user) / f".in-{secrets.token_hex(6)}"; tmp.write_bytes(data)
        return save_video(user, name, tmp, original=original)
    if len(data) > MAX_BYTES: raise UploadError("That file is over 40 MB. For long videos, upload the audio (or paste the transcript) instead.")
    name = _safe_name(name); ext = name.rsplit(".", 1)[-1].lower() if "." in name else ""
    ct = (content_type or "").split(";")[0].lower()
    if not ext:
        ext = {"application/pdf": "pdf", "text/plain": "txt", "text/csv":"csv",
               "application/vnd.openxmlformats-officedocument.wordprocessingml.document":"docx",
               **{v: k for k, v in MIME.items()}}.get(ct, "")
    if ext in ("ppt", "pptx", "key", "odp"): raise UploadError("I can't open PowerPoint or Keynote files yet. Export it as a PDF (File, Export, PDF) and attach that: I'll read every slide.")
    if ext not in TEXT_EXT | IMG_EXT | AV_EXT | DOC_EXT: raise UploadError("I can read PDFs, Word docs, text/transcripts (txt, vtt, srt), images and audio/video. That file type isn't one of them.")
    if ext in IMG_EXT:
        try:
            data, actual, reading = upload_photo.prepare(data, ext, analyse=not original)
        except Exception:
            raise UploadError("I couldn't open that photo. Try a JPEG or PNG export.") from None
        if actual != ext or "." not in name:
            name = _safe_name(Path(name).stem + "." + actual)
        ext = actual
        if len(data) > MAX_BYTES: raise UploadError("Choose a photo under 40 MB.")
    fid = time.strftime("%Y%m%d") + secrets.token_hex(5)
    # A JSON attachment must not overwrite its own sidecar or serve metadata as the file.
    path = _dir(user) / (f"{fid}.source.json" if ext == "json" else f"{fid}.{ext}")
    path.write_bytes(data)
    kind, text, note, extra = "doc", "", "", {}
    try:
        if ext in TEXT_EXT:
            kind = "transcript" if ext in ("vtt", "srt") else "text"
            text = data.decode("utf-8", "replace")
            if ext in ("vtt", "srt"): text = _vtt(text)
            if ext in ("html", "htm"): text = re.sub(r"<[^>]+>", " ", re.sub(r"(?is)<(script|style)[^>]*>.*?</\1>", " ", text))
        elif ext == "pdf":
            text, extra = pdf_text(data)
            if len(text.split()) < 15:   # a scanned / image-only PDF: read the first pages as images
                if not llm.real_available(): note = "That PDF is a scan with no text layer, and reading scans needs the AI connection, which is off right now. Paste the words instead."
                else:
                    pages = _pdf_pages(data)
                    extra.update(pages=[], pages_read=len(pages), truncated=len(pages) < extra["pages_total"])
                    if pages:
                        try: text = llm.vision(VISION_SYS, f"File name: {name}. These are the first pages of a scanned PDF. Read them.", [(pg, "image/png") for pg in pages], max_tokens=1200)
                        except llm.LLMError: note = "That PDF is a scan and I couldn't read it just now. Paste the words instead."
        elif ext == "docx":
            text, unread = docx_parts(data)
            if unread: extra["unread_parts"] = unread; note = read_note({**extra, "name": name})
        elif ext in IMG_EXT:
            kind = "image"
            if original:
                note = "Original ready for editing."
            else:
                if llm.real_available():
                    try:
                        mime = MIME[ext] if reading is data else "image/jpeg"
                        text = llm.vision(VISION_SYS, f"File name: {name}. Read this image.", [(reading, mime)], max_tokens=700)
                    except llm.LLMError:
                        pass
                if not (text or "").strip():
                    text = upload_photo.screenshot_text(reading)
                    if text:
                        text = "Visible text only. The scene was not analysed.\n" + text
                        note = "Text extracted. I couldn't check the visual details."
                    else:
                        note = "Photo attached for editing. I couldn't analyse its contents."
        elif ext in AV_EXT:
            kind = "recording"
            mp3 = voice._to_mp3(data, ext)
            text = voice.stt(mp3, "audio/mpeg")["text"]
    except voice.VoiceError: note = "Audio saved. I couldn't transcribe it. Paste the transcript to review the words."
    except UploadError: raise
    except Exception: note = "Saved, but I couldn't pull the text out of it."
    if ext not in ("csv", "json"):   # A5: a page or a Word file stores "&amp;"; the person wrote "&"
        from .clean_text import decode
        text = decode(text)
        if extra.get("pages"): extra["pages"] = [decode(p) for p in extra["pages"]]
    _refuse_known_bad(text, drop=(path,))
    if ext == "csv":
        import csv
        try:
            records = csv.reader(io.StringIO(text.lstrip("\ufeff")), strict=True)
            columns = len(next(records, []))
            rows = sum(1 for r in records if r)
            extra.update(rows=rows, columns=columns, label=f"CSV · {rows} rows, {columns} columns")
        except csv.Error:
            note = "I couldn't read every row. Check the CSV format and try again."
            extra["partial"] = True
        if len(text)>MAX_TEXT: extra["partial"] = True
        text = text[:MAX_TEXT]
    else:
        text = re.sub(r"[ \t]+", " ", text or "").strip()[:PDF_TEXT if ext == "pdf" else MAX_TEXT]
    if ext == "pdf" and extra.get("pages_total"):
        if not text: extra.update(pages_read=0, truncated=True)
        got, total = extra["pages_read"], extra["pages_total"]
        extra["label"] = f"PDF · {got} of {total} pages read" if extra["truncated"] else f"PDF · {total} page{'s' if total != 1 else ''}"
        if extra["truncated"] and text: extra["partial"] = True; note = note or read_note({**extra, "name": name})
    if kind=="image":
        from PIL import Image
        extra["label"]="Image attached"
        try:
            with Image.open(io.BytesIO(data)) as im:
                w,h=im.size
                extra.update(width=w,height=h,label=f"Image attached · {w}×{h}")
        except (ValueError,OSError): pass
    meta = {"id": fid, "name": name, "ext": ext, "kind": kind, "bytes": len(data), "words": len(text.split()), "note": note, "created": time.time(), **extra}
    (path.parent / f"{fid}.json").write_text(json.dumps({**meta, "text": text}))
    meta.pop("pages", None)
    return {**meta, "preview": f"/api/assistant/agent/uploads/{fid}" if ext in IMG_EXT else None, "excerpt": text[:280]}

def load(user, fid):
    if not re.fullmatch(r"\d{8}[a-f0-9]{10}", fid or ""): return None
    p = _dir(user) / f"{fid}.json"
    return json.loads(p.read_text()) if p.exists() else None

def file_path(user, fid):
    m = load(user, fid)
    if not m: return None
    p = _dir(user) / (f"{fid}.source.json" if m["ext"]=="json" else f"{fid}.{m['ext']}")
    return p if p.is_file() and not p.is_symlink() else None
