"""Load the course corpus (read-only) and chunk it with stable ids + line ranges for citations."""
import json, re
from pathlib import Path
from dataclasses import dataclass, asdict
from . import config, kb_sources, provenance

# Transcript quality flags (from Junior's course_digest.md section 4; whisper 'base' model garbled these)
SEVERE = set("zpym3px9df 4df7qfxw9e y3e6z6tpr4 h3yyg3jm1u ce3qns6o7k jjyz4kofzx gpibz1r8w2 of0gaid7hz ycx47o05qe xheoopv9mo p8rrb53mb5 mt1myvaeu0".split())
PARTIAL = set("q0yjiw5kxd 0seno5wkiw aw3z5n2vo4 37109ll7so 8ynlh2b7rv irll2q8oty 18xjhqc3re 8xsfb6vgag otf8md29en tk5140uyu9 nceezp8cs9 ljnzmhsft7 cqjizpq7tm j2ksbuu0nw buesqslwy9".split())
COURSE_PDF_TXT = ["5_Point_Client_Retention_Star_-_Standard_Operating_Procedure_1_.txt", "Hammer_Them_Ad_Strategy_SOP_1_.txt",
                  "Direct_Response_Ad_Creation_Framework_SOP.txt", "Direct_Response_Ad_Creation_Framework_SOP_-_Expanded_Version.txt"]
SOP_SKIP = {"ids.txt"}  # INDEX.md is Junior's own notes, not course material -> not indexed

@dataclass
class Chunk:
    id: str; doc_id: str; kind: str; title: str; path: str; line_start: int; line_end: int; text: str; quality: str
    # Knowledge-base metadata (SPEC_MBANG_v2.md). Defaults keep older pickled indexes readable.
    corpus: str = "course"; source: str = "course"; author: str = "programme owner"; url: str = ""
    licence_status: str = "owner"; method_label: str = "Programme method"; method_internal: str = "Programme (course + SOPs)"
    provenance: str = ""   # mbang_confirmed | source_unconfirmed (operator_ai/provenance.py); "" on older pickles -> computed
    short: bool = False    # YouTube Short (lower retrieval weight, index.source_weight)

def _titles():
    try:
        return {m["wistia_id"]: (m["title"], m["product"]) for m in json.load(open(config.COURSE_DIR / "media_ids.json")) if m.get("wistia_id")}
    except Exception:
        return {}

TENANT_EXT = (".txt", ".md")
def tenant_documents(tid):
    """A client (buyer) tenant's own material: data/tenants/<id>/kb/**/*.txt|md. Nothing else."""
    from . import tenancy
    d = tenancy.tenant_dir(tid) / "kb"; out = []
    for p in sorted(x for x in d.glob("**/*") if x.is_file() and x.suffix.lower() in TENANT_EXT and not x.name.startswith(".")):
        rel = str(p.relative_to(d))
        out.append({"doc_id": f"{tid}:{rel}", "kind": "own", "subkind": "your material", "title": p.stem.replace("_", " "), "path": str(p), "quality": "ok",
                    "corpus": "tenant", "source": "tenant", "author": tid, "url": "", "licence_status": "tenant_owned", "method_label": "Your material",
                    "method_internal": f"tenant {tid} material", "provenance": "tenant", "short": False})
    return out

def list_documents(include_kb=True, third_party=None, include_owner_only=False):
    """Course transcripts + SOPs + course PDFs (owner), then the extended KB corpora that are switched on.
    third_party=None follows config.KB_THIRD_PARTY_PUBLIC (OFF by default).
    A bound CLIENT tenant sees only its own uploaded material: the course KB is owner-only ('not for resale')."""
    from . import tenancy
    if tenancy.is_client(): return tenant_documents(tenancy.current()["id"])
    docs = []
    titles = _titles()
    kb_docs = kb_sources.list_documents(third_party, include_owner_only=include_owner_only) if include_kb else []
    superseded = {d["wistia_id"] for d in kb_docs if d.get("wistia_id")}   # newer Kajabi transcript replaces the old course one
    if config.TRANSCRIPTS_DIR.exists():
        for p in sorted(config.TRANSCRIPTS_DIR.glob("*.txt")):  # excludes *.bak and *.rejected
            did = p.stem
            if did in superseded: continue
            t, prod = titles.get(did, (did, ""))
            q = "garbled" if did in SEVERE else "partial" if did in PARTIAL else "ok"
            kind = "sales-training lesson" if "sales" in prod else "training lesson"
            docs.append(dict(doc_id=did, kind="transcript", subkind=kind, title=t, path=str(p), quality=q, **_owner_meta("course", "course-video", str(p))))
    if config.SOPS_DIR.exists():
        for p in sorted(config.SOPS_DIR.glob("*.txt")):
            if p.name in SOP_SKIP: continue
            docs.append(dict(doc_id="sop:" + p.stem, kind="sop", subkind="SOP", title=p.stem.replace("_", " ").title(), path=str(p), quality="ok", **_owner_meta("sops", "sop", str(p))))
    for n in COURSE_PDF_TXT:
        p = config.COURSE_DIR / n
        if p.exists():
            docs.append(dict(doc_id="pdf:" + p.stem, kind="sop", subkind="course PDF", title=p.stem.replace("_", " ").replace(" 1 ", " ").strip(), path=str(p), quality="ok", **_owner_meta("course", "course-pdf", str(p))))
    docs.extend(kb_docs)
    from . import content_policy   # excluded sources never enter the KB (operator_ai/content_policy.py)
    return [d for d in docs if not content_policy.is_excluded(d.get("doc_id", ""), d.get("path", ""), d.get("url", ""))]

META_KEYS = ("corpus", "source", "author", "url", "licence_status", "method_label", "method_internal", "provenance", "short")
def _owner_meta(corpus, source, path):
    """The programme's own course material: licence_status=owner (Junior's paid access; SOPs/INDEX.md say 'not for resale')."""
    signed = Path(path).name in SIGNED_BY_OWNER
    return dict(corpus=corpus, source=source, author="programme owner", url="file://" + path, licence_status=kb_sources.OWNER,
                method_label="Programme method", provenance=provenance.for_doc("", path, signed), authorship="signed" if signed else ("library" if source != "course-video" else "course"),
                method_internal="Programme owner's signed SOP" if signed else ("Programme SOP library (not his own words)" if source != "course-video" else "Programme course + SOPs"))
# The 4 SOPs signed by MBang (refs/mbang_all/sops_by_mbang.md authorship check). The rest of the library is tagged "library".
SIGNED_BY_OWNER = {"cold_video_pitch.txt", "show_rate_sales_guide.txt", "mastering_vsls.txt",
                   "5_Point_Client_Retention_Star_-_Standard_Operating_Procedure_1_.txt"}

def _clean(line):
    return re.sub(r"\s+", " ", line).strip()

def chunk_document(doc, target_words=180, overlap_lines=2):
    """Group consecutive non-empty lines into ~target_words chunks; keep 1-based line numbers for citations.
    Very long single lines (some transcripts are one line per segment, some SOPs one per paragraph) are word-split."""
    raw = open(doc["path"], encoding="utf-8", errors="ignore").read().splitlines()
    units = []  # (line_no, text)
    for i, line in enumerate(raw, 1):
        t = _clean(line)
        if not t: continue
        w = t.split()
        for k in range(0, len(w), target_words):
            units.append((i, " ".join(w[k:k + target_words])))
    chunks, cur, n, seen = [], [], 0, set()
    def flush():
        if not cur: return
        txt = " ".join(u[1] for u in cur)
        key = txt[:200]
        if key in seen or len(txt.split()) < 12: return
        seen.add(key)
        chunks.append(Chunk(id=f"{doc['doc_id']}#{len(chunks)+1}", doc_id=doc["doc_id"], kind=doc["kind"], title=doc["title"],
                            path=doc["path"], line_start=cur[0][0], line_end=cur[-1][0], text=txt, quality=doc["quality"],
                            **{k: doc[k] for k in META_KEYS if k in doc}))
    for u in units:
        cur.append(u); n += len(u[1].split())
        if n >= target_words:
            flush(); cur = cur[-overlap_lines:] if overlap_lines and len(cur) > overlap_lines else []; n = sum(len(x[1].split()) for x in cur)
    flush()
    return chunks

def iter_chunks(third_party=None):
    """The indexed chunks one document at a time (B-02: the pack builder streams these instead of holding all ~158k at once)."""
    from . import content_policy
    for d in list_documents(third_party=third_party):
        # A knowledge-store view swap can move a file after list_documents() saw it. Skip rather than
        # abort the whole pack (that left the live app on a stale index while new Haynes packs sat unused).
        try:
            chunks = chunk_document(d)
        except FileNotFoundError:
            print("build_chunks: skip missing", d.get("doc_id"), d.get("path"))
            continue
        yield from (c for c in chunks if not (content_policy.drug_promo(c.text) or content_policy.flags(c.text)   # never indexed
                                              or content_policy.segment_drop(c.doc_id, c.path, c.line_start, c.line_end, c.text)))

def build_chunks(third_party=None):
    return list(iter_chunks(third_party))

def stats():
    import os
    from . import tenancy
    if tenancy.is_client():                      # buyer workspaces: only their own material, never course counts or corpus labels
        t = tenancy.current(); own = tenant_documents(t["id"])
        return dict(own_documents=len(own), own_words=sum(len(open(d["path"], errors="ignore").read().split()) for d in own), transcripts=0, sops=0,
                    transcript_words=0, sop_words=0, garbled=0, partial=0, bytes=sum(os.path.getsize(d["path"]) for d in own), kb={})
    docs = list_documents(include_kb=False)
    tr = [d for d in docs if d["kind"] == "transcript"]; so = [d for d in docs if d["kind"] == "sop"]
    words = lambda ds: sum(len(open(d["path"], errors="ignore").read().split()) for d in ds)
    return dict(transcripts=len(tr), sops=len(so), transcript_words=words(tr), sop_words=words(so),
                garbled=sum(d["quality"] == "garbled" for d in tr), partial=sum(d["quality"] == "partial" for d in tr),
                bytes=sum(os.path.getsize(d["path"]) for d in docs), kb=kb_stats())

def kb_stats():
    """Per-corpus counts for the extended KB. Includes switched-off corpora (counts only, no titles/names)."""
    out = {}
    for cid, meta in kb_sources.CORPORA.items():
        ok = [m for m in kb_sources.read_manifest(cid) if m.get("status") == "ok"]
        out[cid] = dict(items=len(ok), words=sum(m.get("words", 0) for m in ok), licence_status=meta["licence_status"],
                        enabled=kb_sources.enabled(meta["licence_status"]), label=meta["method_label"])
    return out

def as_dict(c): return asdict(c)
