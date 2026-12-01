"""R13 / B6 (real-model review of b789e869): say plainly when the knowledge store's Git LFS files were never pulled.

Eight knowledge-store payloads are kept in Git LFS. On a checkout where `git lfs install` was never run, git writes a POINTER file
(about 130 bytes, starting 'version https://git-lfs') in place of each one. The app then starts on a store that looks complete and
answers from a fraction of the library, and nothing said why. state() is the cheap check behind /ready and the startup log:

  required            how many LFS payloads the store needs at start (the list in .gitattributes, before the optional section)
  pointers / missing  how many of those are still pointer files / are not there at all
  filters_installed   True / False from `git config filter.lfs.smudge`; None when git is not on this box (a container image)
  ok                  no pointer and nothing missing
  message             one plain line with the fix:  git lfs install && git lfs pull

Read-only, no network, cached for CACHE_S seconds. scripts/ks_hydration_check.py is the full check (it also hashes every payload)."""
from __future__ import annotations
import os, re, subprocess, time
from pathlib import Path
from . import config

POINTER_PREFIX = b"version https://git-lfs"
OPTIONAL_MARKER = "# visual-frame stills: optional at start (visual_knowledge falls back to text)"   # same line as scripts/ks_hydration_check.py
FIX = "git lfs install && git lfs pull"
CACHE_S = 60
_cache = {"at": 0.0, "key": None, "value": None}


def required(repo=None):
    """[(path relative to the repo, sha256 name)] for the LFS payloads the store needs at start."""
    listed = os.environ.get("OPERATOR_KS_LFS_LIST")
    ga = Path(listed) if listed else Path(repo or config.REPO_ROOT) / ".gitattributes"
    out = []
    try: lines = ga.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError: return out
    for line in lines:
        if line.strip() == OPTIONAL_MARKER: break
        parts = line.split()
        if len(parts) >= 2 and "filter=lfs" in parts[1:] and re.fullmatch(r"[0-9a-f]{64}", Path(parts[0]).name):
            out.append((parts[0], Path(parts[0]).name))
    return out

def filters_installed(repo=None):
    """True / False: is the LFS smudge filter configured for this checkout (what `git lfs install` sets up)? None: git is not here."""
    try:
        p = subprocess.run(["git", "config", "--get", "filter.lfs.smudge"], cwd=str(repo or config.REPO_ROOT), capture_output=True, timeout=5)
    except (OSError, subprocess.SubprocessError): return None
    if p.returncode not in (0, 1): return None      # not a git checkout (an image, an export): nothing to say about filters
    return bool(p.stdout.strip())

def _shown(p):
    try:
        from . import server_paths
        return server_paths.show(p)
    except Exception: return Path(str(p)).name

def _payload(store, name):
    return Path(store) / "blobs" / name[:2] / name

def state(store=None, repo=None, fresh=False):
    store = Path(store or config.KNOWLEDGE_STORE); key = (str(store), str(repo or ""))
    now = time.time()
    if not fresh and _cache["value"] is not None and _cache["key"] == key and now - _cache["at"] < CACHE_S: return dict(_cache["value"])
    rows = required(repo); pointers, missing = [], []
    for _rel, name in rows:
        p = _payload(store, name)
        try:
            with open(p, "rb") as f: head = f.read(len(POINTER_PREFIX))
        except OSError:
            missing.append(name[:12]); continue
        if head == POINTER_PREFIX: pointers.append(name[:12])
    fi = filters_installed(repo) if (pointers or missing or fresh) else None
    out = {"required": len(rows), "pointers": len(pointers), "missing": len(missing), "filters_installed": fi, "ok": not pointers and not missing}
    if pointers:
        why = ("Git LFS filters are not installed in this checkout" if fi is False else
               "Git LFS is set up but these files were never pulled" if fi else "these files were checked out without Git LFS")
        out["message"] = (f"{why}: {len(pointers)} of {len(rows)} knowledge files are still LFS pointer files (about 130 bytes each), not the real data, "
                          f"so the knowledge library is incomplete. Run: {FIX}")
    elif missing:
        out["message"] = (f"{len(missing)} of {len(rows)} knowledge files kept in Git LFS are not in the knowledge store ({_shown(store)}). In a git checkout run: {FIX}. "
                          "On a deploy, the store on the data disk was not hydrated from the image.")
    if pointers: out["pointer_files"] = pointers[:8]
    _cache.update(at=now, key=key, value=dict(out))
    return out
