"""Recompute the specification's canonical primary manifest SHA-256 from the files on disk (read-only).

Layout (reproduced 2026-11-08): one line per primary teaching body, transcripts first then SOPs, in the order the
specification lists them; each line is "C/<file>" or "S/<file>", a TAB, the SHA-256 of the file's raw bytes, then LF
(including after the last line). Paths are labels, not filesystem paths; files are read from views/current.
Usage: python scripts/ks_primary_manifest.py [spec.md]
"""
import hashlib, os, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
STORE = Path(os.environ.get("OPERATOR_KNOWLEDGE_STORE", ROOT / "data" / "knowledge_store"))
EXPECTED = "b89534046bcf2ae66a26a3cc863783cfe0fe33b548df1b978202592bb9d505ed"

def main():
    spec = Path(sys.argv[1] if len(sys.argv) > 1 else ROOT / "CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md").read_text(encoding="utf-8")
    body = spec[spec.index("## Complete primary-source semantic ledger"):]
    items = re.findall(r"\*\*`([^`]+)`[^\n]*?SHA-256 `([0-9a-f]{64})`", body)
    assert len(items) == 129, len(items)
    view = STORE / "views" / "current"
    lines, mism = [], []
    for i, (name, listed) in enumerate(items):
        tag, sub = ("C", "course/transcripts") if i < 100 else ("S", "sops")
        hits = list((view / sub).rglob(name)) if (view / sub).exists() else []
        if len(hits) != 1: hits = [p for p in view.rglob(name) if p.is_file()]
        assert len(hits) == 1, (name, hits)
        got = hashlib.sha256(hits[0].read_bytes()).hexdigest()
        if got != listed: mism.append(name)
        lines.append(f"{tag}/{name}\t{got}\n")
    agg = hashlib.sha256("".join(lines).encode()).hexdigest()
    print(f"bodies={len(items)} per-file mismatches={len(mism)} {mism[:5]}")
    print(f"aggregate={agg} expected={EXPECTED} match={agg == EXPECTED}")
    return 0 if agg == EXPECTED and not mism else 1

if __name__ == "__main__": sys.exit(main())
