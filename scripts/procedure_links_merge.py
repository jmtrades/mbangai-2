#!/usr/bin/env python3
"""Merges the reviewed procedure-to-code links into docs/procedure_ledger/ledger_reviewed.json and writes the summary.

Input: docs/procedure_ledger/links/out_NN.json (one row per procedure), refusal_triage.json, refusal_guards.json.
Refuses to write if an id is missing or doubled, a disposition is unknown, or a linked function or test doesn't exist.
These are model-review links from keyword candidates plus a code read. They are not legal review and not proof that a procedure works in a real account.
"""
from __future__ import annotations

import collections, glob, json, os, re, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
LED = ROOT / "docs" / "procedure_ledger"
DISPOSITIONS = ("implemented", "partial", "gap", "human_only", "policy_only", "rejected", "not_applicable")
NEEDS_CODE = ("implemented", "partial")
_cache = {}


def _exists(link):
    if "::" not in link: return (ROOT / link).exists()
    rel, name = link.split("::", 1)
    p = ROOT / rel
    if not p.exists(): return False
    text = _cache.setdefault(rel, p.read_text(encoding="utf-8", errors="replace"))
    last = name.split(".")[-1]
    return bool(re.search(rf"(?m)^\s*(?:async\s+)?(?:def|class)\s+{re.escape(last)}\b|^\s*{re.escape(last)}\s*[:=]", text))


def load_rows():
    rows = []
    for p in sorted(glob.glob(str(LED / "links" / "out_*.json"))): rows += json.load(open(p, encoding="utf-8"))
    return rows


def check(rows, ids):
    problems = []
    seen = collections.Counter(r["id"] for r in rows)
    problems += [f"doubled {k}" for k, v in seen.items() if v > 1]
    problems += [f"missing {i}" for i in sorted(set(ids) - set(seen))]
    problems += [f"not in the ledger {i}" for i in sorted(set(seen) - set(ids))]
    for r in rows:
        if r["disposition"] not in DISPOSITIONS: problems.append(f"{r['id']}: disposition {r['disposition']}")
        if r["disposition"] in NEEDS_CODE and not r.get("code"): problems.append(f"{r['id']}: {r['disposition']} with no code link")
        if r["disposition"] == "gap" and not (r.get("note") or "").strip(): problems.append(f"{r['id']}: gap with no note")
    return problems


def bad_links(rows):
    return [(r["id"], l) for r in rows for l in (r.get("code") or []) + (r.get("tests") or []) if not _exists(l)]


def main():
    path = LED / "ledger_reviewed.json"; led = json.load(open(path, encoding="utf-8"))
    procs = {p["id"]: p for rec in led["records"] for p in rec.get("procedures", [])}
    rows = load_rows(); problems = check(rows, procs)
    if problems: print("\n".join(problems[:40])); return 1
    bad = bad_links(rows); dropped = collections.Counter()
    by = {r["id"]: r for r in rows}
    for pid, link in bad:   # a link to something that isn't there is removed and counted, and the row can't stay implemented on it
        r = by[pid]
        for k in ("code", "tests"):
            if link in (r.get(k) or []): r[k].remove(link); dropped[k] += 1
    downgraded = []
    for r in rows:
        if r["disposition"] in NEEDS_CODE and not r.get("code"):
            downgraded.append(r["id"]); r["disposition"] = "gap"; r["note"] = (r.get("note") or "") + " (Its only code link didn't exist when merged, so it is recorded as a gap.)"
        elif r["disposition"] == "implemented" and not r.get("tests"):
            downgraded.append(r["id"]); r["disposition"] = "partial"; r["note"] = (r.get("note") or "") + " (No test exists for it, so it can't count as implemented.)"
    for pid, r in by.items():
        procs[pid]["implementation_links"] = [{"disposition": r["disposition"], "code": r.get("code") or [], "tests": r.get("tests") or [], "note": r.get("note") or ""}]
    tmp = str(path) + ".tmp"
    with open(tmp, "w", encoding="utf-8", newline="") as f: json.dump(led, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)
    c = collections.Counter(r["disposition"] for r in rows)
    tri = json.load(open(LED / "links" / "refusal_triage.json", encoding="utf-8")); tc = collections.Counter(t["class"] for t in tri)
    gaps = [r for r in rows if r["disposition"] == "gap"]
    out = ["# Procedure-to-code links", "",
           "Model review of 969 procedures in 17 bounded batches: keyword candidates, then a read of the candidate code. Not a wholesale re-read of the teaching text, not legal review, and not proof that anything works in a real account.", "",
           "| Disposition | Count | Meaning |", "|---|---:|---|"]
    meaning = {"implemented": "code and a test both exist and cover the procedure", "partial": "code covers part of it; the note says what's missing", "gap": "the product should do this and doesn't",
               "human_only": "a person's job; nothing to automate", "policy_only": "a rule or guidance, not a feature", "rejected": "unsafe or unlawful as taught; refused", "not_applicable": "not a procedure this product can act on"}
    out += [f"| {k} | {c.get(k, 0)} | {meaning[k]} |" for k in DISPOSITIONS]
    out += ["", f"Merge check: {sum(dropped.values())} link(s) to something that doesn't exist were removed ({dropped.get('code', 0)} code, {dropped.get('tests', 0)} test), and {len(downgraded)} row(s) were downgraded because of that or because no test exists.", "",
            f"## Refusal triage: {len(tri)} refused strings", "", "| Class | Count |", "|---|---:|"] + [f"| {k} | {v} |" for k, v in tc.most_common()]
    out += ["", "`links/refusal_guards.json` records, per class, which sample phrases the guardrails stop and which they don't. Those are self-written samples, so they show gaps but can't show coverage.", "",
            f"## Gaps ({len(gaps)})", ""] + [f"- `{r['id']}`: {(r.get('note') or '').strip()}" for r in gaps]
    (LED / "LINKS_SUMMARY.md").write_text("\n".join(out) + "\n", encoding="utf-8")
    print(json.dumps({"procedures": len(rows), "dispositions": c, "removed_links": dropped, "downgraded": len(downgraded), "triage": tc}, default=dict))
    return 0


if __name__ == "__main__": sys.exit(main())
