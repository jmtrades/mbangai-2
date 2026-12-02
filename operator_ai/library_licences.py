"""F-020: the licence table for the programme library in member answers, with a per-source kill switch the owner flips.

Junior stated on 14 Nov 2026 that MBang and Jeremy Haynes gave written permission for MBang AI to use all their transcripts and
Kajabi modules in member answers. Each source has one row in the shared registry (tenancy.reg_exec): source, grant basis, grant date,
enabled, and who changed it last. member_method.notes_meta() reads only licensed, switched-on sources; switching one Off removes it
from member retrieval within CACHE_S seconds in every process. Members never see these rows, the source names or the authors: their
answers present the material as the programme's own lessons (attribution.py), and library material is never labelled as MBang's.

This table does NOT lift tenancy's kb_scope='course' refusal (LicenceError): a member workspace still never gets the course index as
its own KB, Knowledge screen or /api/corpus. The licence only lets the member method layer use scrubbed passages from these sources."""
import time
from fastapi import APIRouter, Depends, HTTPException, Body
from . import auth, tenancy

GRANT_BASIS = "owner-stated written permission 14 Nov 2026"
GRANTED_ON = "2026-11-14"
# source -> what it covers. "label" is owner-only wording (owner console); members never see it. P2-4: kept neutral (no person,
# platform or provider names) so a screenshot of the owner console never names the source either.
SOURCES = {
    "mbang": {"label": "MBang programme: course transcripts, SOPs and course portal modules", "kb": ("kajabi",), "course": True},
    "haynes": {"label": "High-ticket ads library: licensed expert transcripts and course modules",
               "kb": ("ads_library", "ads_packs", "ref_ads_funnels", "ref_ads_funnels_clips", "ref_ads_funnels_guest"), "course": False},
}
CACHE_S = 5
_cache = {"at": 0.0, "rows": None}

def _init():
    tenancy.reg_exec("""CREATE TABLE IF NOT EXISTS library_licences(source TEXT PRIMARY KEY, grant_basis TEXT NOT NULL, granted_on TEXT NOT NULL,
                        enabled INTEGER NOT NULL DEFAULT 1, changed_at REAL, changed_by TEXT)""", write=True)
    for s in SOURCES:
        tenancy.reg_exec("INSERT OR IGNORE INTO library_licences(source,grant_basis,granted_on,enabled,changed_at,changed_by) VALUES(?,?,?,1,?,?)",
                         (s, GRANT_BASIS, GRANTED_ON, time.time(), "seed: Junior 14 Nov 2026"), write=True)

def rows(fresh=False):
    now = time.time()
    if not fresh and _cache["rows"] is not None and now - _cache["at"] < CACHE_S: return _cache["rows"]
    try:
        _init()
        r = {x["source"]: x for x in tenancy.reg_exec("SELECT * FROM library_licences")}
    except Exception:
        r = {}   # fail closed: no readable licence row -> the source is not used
    _cache.update(at=now, rows=r)
    return r

def licensed(source):
    """True only for a known source with a licence row that is switched on."""
    x = rows().get(source)
    return bool(source in SOURCES and x and x.get("grant_basis") and int(x.get("enabled") or 0) == 1)

def roots():
    """Path prefixes member method passages may come from: only licensed, switched-on sources."""
    from . import config, kb_sources as _kb
    out = []
    for s, meta in SOURCES.items():
        if not licensed(s): continue
        if meta["course"]: out += [str(config.TRANSCRIPTS_DIR), str(config.SOPS_DIR), str(config.COURSE_DIR) + "/"]
        out += [str(_kb.read_root() / cid) + "/" for cid in meta["kb"]]
    return tuple(dict.fromkeys(out))

_VIEW = __import__("re").compile(r"/views/[^/]+/(.+)$")

def store_rel(path):
    """The store-relative part of a passage path or root: what follows '<store>/views/<view>/' ('kb/ads_library/x.txt',
    'course/transcripts/3.txt', 'sops/a.md'), with '/' separators. None when the path is not inside a store view.
    Real-model review of b789e869 (R3): a pack records the absolute paths of the machine that BUILT it. Comparing those with this
    machine's absolute roots gave 0 licensed passages for every pack built somewhere else; the store-relative part is the same on both."""
    p = str(path or "").replace("\\", "/")
    m = _VIEW.search(p)
    return m.group(1) if m else None

def allowed(path, roots_=None):
    """True when a passage path is under a licensed, switched-on root: by absolute prefix on this machine, or by the same
    store-relative prefix when the pack was built under another root. `roots_` defaults to roots(); with none, nothing is allowed."""
    rs = tuple(str(x or "").replace("\\", "/") for x in (roots() if roots_ is None else roots_))
    if not rs: return False
    p = str(path or "").replace("\\", "/")
    if p.startswith(rs): return True
    rel = store_rel(p)
    if rel is None: return False
    for r in rs:
        m = _VIEW.search(r.rstrip("/"))   # '.../views/current/sops' and '.../views/current/kb/ads_library/' alike
        pre = m.group(1) if m else None
        if pre and (rel == pre or rel.startswith(pre + "/")): return True
    return False

def source_of(path):
    """'mbang' | 'haynes' | None for one passage path (None = not a licensed source: never used for members)."""
    from . import config, kb_sources as _kb
    p = str(path or "")
    for s, meta in SOURCES.items():
        pre = [str(_kb.read_root() / cid) + "/" for cid in meta["kb"]]
        if meta["course"]: pre += [str(config.TRANSCRIPTS_DIR), str(config.SOPS_DIR), str(config.COURSE_DIR) + "/"]
        if any(p.startswith(x) for x in pre) or allowed(p, pre): return s
    return None

def set_enabled(source, on, by="owner"):
    if source not in SOURCES: raise KeyError(source)
    _init()
    tenancy.reg_exec("UPDATE library_licences SET enabled=?, changed_at=?, changed_by=? WHERE source=?", (1 if on else 0, time.time(), str(by)[:80], source), write=True)
    try:
        from . import db
        db.audit(str(by)[:80], "library_licence_switched", f"library:{source}", "on" if on else "off")
    except Exception: pass
    _cache.update(at=0.0, rows=None)
    return state()

def _count(source):
    from . import config, kb_sources as _kb
    meta = SOURCES[source]; act = _kb.active_ids(); n = sum(len(act.get(c, {})) for c in meta["kb"])
    if meta["course"]:
        for d in (config.TRANSCRIPTS_DIR, config.SOPS_DIR):
            try: n += sum(1 for _ in __import__("pathlib").Path(d).glob("*.txt"))
            except OSError: pass
    return n

def state():
    r = rows(fresh=True)
    return {"sources": [{"source": s, "label": m["label"], "items": _count(s), "grant_basis": (r.get(s) or {}).get("grant_basis"),
                         "granted_on": (r.get(s) or {}).get("granted_on"), "enabled": licensed(s),
                         "changed_at": (r.get(s) or {}).get("changed_at"), "changed_by": (r.get(s) or {}).get("changed_by")} for s, m in SOURCES.items()],
            "note": f"Switching a source Off removes it from member answers within {CACHE_S} seconds. Members never see source names."}

router = APIRouter()

def _owner(u):
    if tenancy.is_client(): raise HTTPException(403, "Not available in this workspace")
    if (u or {}).get("role") != "owner" or (u or {}).get("demo"): raise HTTPException(403, "Owner account only")

@router.get("/api/owner/library/licences")
def get_licences(u=Depends(auth.require("usage_admin"))):
    _owner(u); return state()

@router.post("/api/owner/library/licences")
def switch_licence(p: dict = Body(...), u=Depends(auth.require("usage_admin"))):
    _owner(u)
    s = p.get("source"); on = p.get("enabled")
    if s not in SOURCES or not isinstance(on, bool): raise HTTPException(400, "source must be one of " + ", ".join(SOURCES) + " and enabled true or false")
    return set_enabled(s, on, by=u["username"])

def library_health():
    """FINAL A1 boot check (no model call, read-only): the licensed library must actually be loaded in the read view.
    Returns {"ok", "problems": [...], "read_root", "ads_library_active", "visual_active"}. A problem is: the 'haynes' licence is on
    but ads_library has 0 active docs, or 0 visual notes (the 18 Nov live state: READY 0/24 'no visual note among the notes')."""
    from . import kb_sources as _kb
    act = _kb.active_ids().get("ads_library", {})
    vis = sum(1 for k in act if str(k).startswith("visual-"))
    out = {"read_root": str(_kb.read_root()), "store_managed": _kb.store_managed(), "ads_library_active": len(act), "visual_active": vis, "problems": []}
    try: out["why"] = _kb.read_reason()   # R12: say plainly which KB is read and why, so "0 active docs" names its cause
    except Exception: pass
    if licensed("haynes"):
        if not act: out["problems"].append("haynes licence is on but ads_library has 0 active docs in the read view")
        if not vis: out["problems"].append("haynes licence is on but there are 0 visual notes in the read view")
    out["ok"] = not out["problems"]
    return out
