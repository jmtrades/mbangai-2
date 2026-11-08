#!/usr/bin/env python3
"""Build review packs for the procedure ledger's semantic confirmation (W1).

Reads docs/procedure_ledger/ledger.json (generated, keyword rules, 'unconfirmed' fields) and the primary bodies under the
knowledge store view (opened read-only, raw bytes, SHA-256 re-checked against the ledger). Writes one Markdown pack per
source record into <out>/batch_NN/<source>.md: the record's procedures with their current fields and cited line ranges, plus
the FULL numbered body text, so a reviewer reads the original surrounding text rather than keyword snippets. Nothing under
the store is written. Packs are working files, not evidence; the reviewed records go to docs/procedure_ledger/review/.

Usage: python scripts/procedure_review_pack.py --out <dir> [--batches 13]"""
import argparse, hashlib, json, os, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LEDGER = ROOT / "docs" / "procedure_ledger" / "ledger.json"
FIELDS = ("trigger_applicability", "member_inputs", "prerequisites", "ordered_steps", "decisions", "exceptions", "refusal_hold_conditions",
          "numerical_assumptions", "rights_approval", "artifacts", "success_evidence")


def store() -> Path:
    env = os.environ.get("OPERATOR_KNOWLEDGE_STORE")
    return Path(env) if env else ROOT / "data" / "knowledge_store"


def body_path(rec) -> Path:
    sub = "course/transcripts" if rec["kind"] == "transcript" else "sops"
    return store() / "views" / "current" / sub / rec["file"]


def read_body(rec):
    p = body_path(rec)
    with open(p, "rb") as f: raw = f.read()
    sha = hashlib.sha256(raw).hexdigest()
    if sha != rec["raw_sha256"]: raise SystemExit(f"{rec['source_id']}: body SHA-256 {sha[:12]} differs from the ledger {rec['raw_sha256'][:12]}; refusing")
    return raw.decode("utf-8", "replace")


def pack(rec, body):
    lines = body.split("\n")
    out = [f"# Review pack: {rec['source_id']} ({rec['kind']}, {rec['bytes']} bytes, {rec['lines_on_disk']} lines, sha256 {rec['raw_sha256']})",
           f"raw_sha256: {rec['raw_sha256']}",
           "", f"Title: {rec.get('title')}", f"Spec summary (the spec author's own words, evidence not authority): {rec.get('spec_summary')}",
           f"Mapped packages: {', '.join(rec.get('mapped_packages') or [])}", ""]
    out.append("## Procedures in the generated ledger (keyword rules; 'unconfirmed' means not confirmed)\n")
    for p in rec["procedures"]:
        out.append(f"### {p['id']}")
        out.append(f"statement: {p.get('statement')}")
        out.append(f"steps (from spec summary): {json.dumps(p.get('steps'), ensure_ascii=False)}")
        out.append(f"cited_lines: {p['confirmation'].get('cited_lines')}  status: {p['confirmation'].get('status')}")
        for f in ("trigger_applicability", "member_inputs", "decisions", "exceptions", "success_evidence", "artifacts", "numerical_assumptions",
                  "refusal_conditions", "permissions", "contradictions_or_missing"):
            out.append(f"{f}: {json.dumps(p.get(f), ensure_ascii=False)[:600]}")
        out.append("")
    out.append("## Full body, numbered (read-only copy; cite [start, end] line numbers from here)\n")
    width = len(str(len(lines)))
    for i, ln in enumerate(lines, 1): out.append(f"{str(i).rjust(width)}| {ln}")
    return "\n".join(out) + "\n"


def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--out", required=True); ap.add_argument("--batches", type=int, default=13)
    a = ap.parse_args(); out = Path(a.out); out.mkdir(parents=True, exist_ok=True)
    led = json.loads(LEDGER.read_text(encoding="utf-8")); recs = led["records"]
    # balance batches by body bytes (largest first, greedy)
    bins = [[0, []] for _ in range(a.batches)]
    for r in sorted(recs, key=lambda r: -r["bytes"]):
        b = min(bins, key=lambda x: x[0]); b[0] += r["bytes"]; b[1].append(r)
    index = []
    for i, (total, rs) in enumerate(bins, 1):
        d = out / f"batch_{i:02d}"; d.mkdir(exist_ok=True)
        for r in rs:
            body = read_body(r)
            n = body.count("\n") + (0 if body.endswith("\n") else 1)
            name = r["source_id"].replace("/", "_")
            (d / f"{name}.md").write_text(pack(r, body), encoding="utf-8", newline="\n")
            index.append({"batch": i, "source_id": r["source_id"], "pack": str(d / f"{name}.md"), "bytes": r["bytes"], "procedures": len(r["procedures"]),
                          "lines_ledger": r["lines_on_disk"], "lines_counted": n})
    (out / "index.json").write_text(json.dumps(index, indent=1), encoding="utf-8")
    print(json.dumps({"records": len(recs), "procedures": sum(len(r["procedures"]) for r in recs), "batches": a.batches,
                      "bytes_per_batch": [b[0] for b in bins]}, indent=1))


if __name__ == "__main__": main()
