#!/usr/bin/env python3
"""No-placeholder gate (W1.8). Fails on unfinished-work markers in runtime code under operator_ai/ and web/src/.

It is about unfinished CODE, not about the honest fill-in slots in generated copy ("[first name]", "[real deadline]") or the
regexes that detect them; those are an honesty feature and are not matched by these patterns.

Allow-list: scripts/gate_no_placeholder_allow.txt, one entry per line:
    <path relative to the repo root>:<regex matched against the offending line>  # reason
Every entry needs a reason. The gate fails on a hit with no entry AND on an entry that no longer matches anything (stale).

Usage: python scripts/gate_no_placeholder.py [--list]      exit 0 = clean, 1 = hits or stale entries."""
from __future__ import annotations
import pathlib, re, sys

ROOT = pathlib.Path(__file__).resolve().parents[1]
ALLOW = ROOT / "scripts" / "gate_no_placeholder_allow.txt"
SCAN = (("operator_ai", (".py",)), ("web/src", (".ts", ".tsx", ".css")))
SKIP_DIRS = {"__pycache__", "node_modules", "dist", "dist-ssr"}

PATTERNS = (
    ("calendar-placeholder", re.compile(r"Calendar PLACEHOLDER|calendar \(placeholder\)|\"calendar\": \"placeholder\"")),
    ("not-implemented", re.compile(r"\bnot implemented\b|NotImplementedError", re.I)),
    ("stub", re.compile(r"\bstub(bed)?\b", re.I)),
    ("todo", re.compile(r"\bTODO\b|\bFIXME\b")),
    ("lorem", re.compile(r"lorem ipsum", re.I)),
    ("fake-success", re.compile(r"fake (success|connected)|\bpretend\b", re.I)),
    ("coming-soon", re.compile(r"coming soon|coming next", re.I)),
)


def files():
    for base, exts in SCAN:
        d = ROOT / base
        if not d.is_dir(): continue
        for p in sorted(d.rglob("*")):
            if p.is_file() and p.suffix in exts and not (set(p.relative_to(ROOT).parts) & SKIP_DIRS):
                yield p


def hits():
    out = []
    for p in files():
        rel = p.relative_to(ROOT).as_posix()
        try: text = p.read_text(encoding="utf-8", errors="replace")
        except OSError: continue
        for i, line in enumerate(text.splitlines(), 1):
            for name, rx in PATTERNS:
                if rx.search(line): out.append((rel, i, name, line.strip()))
    return out


def load_allow():
    """[(path, regex, reason, raw line)]; raises ValueError for a malformed entry or one with no reason."""
    out = []
    if not ALLOW.exists(): return out
    for n, raw in enumerate(ALLOW.read_text(encoding="utf-8").splitlines(), 1):
        s = raw.strip()
        if not s or s.startswith("#"): continue
        body, sep, reason = s.partition("  # ")
        if not sep or not reason.strip(): raise ValueError(f"allow-list line {n}: every entry needs a reason after '  # '")
        path, sep2, rx = body.partition(":")
        if not sep2 or not rx.strip(): raise ValueError(f"allow-list line {n}: expected <path>:<regex>  # reason")
        out.append((path.strip(), re.compile(rx.strip()), reason.strip(), s))
    return out


def check():
    """(unlisted hits, stale allow-list entries)."""
    allow = load_allow(); used = set(); bad = []
    for rel, i, name, line in hits():
        ok = False
        for k, (path, rx, _reason, _raw) in enumerate(allow):
            if path == rel and rx.search(line): used.add(k); ok = True
        if not ok: bad.append((rel, i, name, line))
    stale = [raw for k, (_p, _r, _why, raw) in enumerate(allow) if k not in used]
    return bad, stale


def main(argv):
    try: sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except Exception: pass
    if "--list" in argv:
        for rel, i, name, line in hits(): print(f"{rel}:{i}: [{name}] {line[:160]}")
        return 0
    try: bad, stale = check()
    except ValueError as e:
        print(f"FAIL: {e}"); return 1
    for rel, i, name, line in bad: print(f"HIT {rel}:{i}: [{name}] {line[:160]}")
    for raw in stale: print(f"STALE allow-list entry (matches nothing now): {raw[:160]}")
    if bad or stale:
        print(f"FAIL: {len(bad)} unlisted hit(s), {len(stale)} stale allow-list entr(ies)"); return 1
    print(f"PASS: no placeholder markers; allow-list entries: {len(load_allow())}"); return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
