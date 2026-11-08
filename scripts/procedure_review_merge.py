#!/usr/bin/env python3
"""Merge the semantic review records (docs/procedure_ledger/review/<source>.json) with the generated ledger into
docs/procedure_ledger/ledger_reviewed.json and REVIEW_SUMMARY.md, re-checking every claim against the primary bytes.

Integrity rules (a review cannot promote anything on its own say-so):
- A field with status "explicit" must carry a `quote` that appears VERBATIM inside the cited [start, end] lines of the body
  (whitespace-normalised). A quote that is not found is downgraded to "unknown" with reason quote_not_found.
- "inferred" needs a `reason` and cited lines inside the body; it stays labelled inferred (never explicit).
- "contradictory", "degraded", "unavailable", "not_applicable" need a `reason`. Anything else is "unknown".
- The body SHA-256 must equal the ledger's raw_sha256 at merge time; a changed body voids that record's review.
- The generated ledger.json is never modified. "unconfirmed" there stays; this file records what the review established.
Nothing here executes against a provider, account or person; this is reading and bookkeeping."""
import hashlib, json, re, sys, time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
LED = ROOT / "docs" / "procedure_ledger"
REVIEW = LED / "review"
FIELDS = ("trigger_applicability", "member_inputs", "prerequisites", "ordered_steps", "decisions", "exceptions", "refusal_hold_conditions",
          "numerical_assumptions", "rights_approval", "artifacts", "success_evidence")
STATUSES = ("explicit", "inferred", "contradictory", "degraded", "unavailable", "not_applicable", "unknown")
sys.path.insert(0, str(ROOT / "scripts"))
from procedure_review_pack import read_body  # noqa: E402


def norm(s): return re.sub(r"\s+", " ", str(s or "")).strip().lower()


def check_field(f, lines, n_lines):
    """-> (clean field dict, problem or None)."""
    if not isinstance(f, dict): return {"status": "unknown", "reason": "malformed"}, "malformed"
    st = f.get("status")
    if st not in STATUSES: return {"status": "unknown", "reason": f"bad status {st!r}"}, "bad_status"
    out = {"status": st, "text": str(f.get("text") or "")[:600]}
    rng = f.get("lines")
    if rng is not None:
        try:
            a, b = int(rng[0]), int(rng[1])
            if not (1 <= a <= b <= n_lines): return {**out, "status": "unknown", "reason": "lines out of bounds"}, "lines_out_of_bounds"
            out["lines"] = [a, b]
        except Exception: return {**out, "status": "unknown", "reason": "bad lines"}, "bad_lines"
    if st == "explicit":
        q = str(f.get("quote") or "")
        if not q or "lines" not in out: return {**out, "status": "unknown", "reason": "explicit needs quote and lines"}, "explicit_without_quote"
        hay = norm(" ".join(lines[out["lines"][0] - 1: out["lines"][1]]))
        if norm(q) not in hay: return {**out, "status": "unknown", "reason": "quote_not_found", "claimed_quote": q[:300]}, "quote_not_found"
        out["quote"] = q[:600]
    elif st == "inferred":
        if not f.get("reason") or "lines" not in out: return {**out, "status": "unknown", "reason": "inferred needs reason and lines"}, "inferred_without_basis"
        out["reason"] = str(f["reason"])[:400]
    elif st in ("contradictory", "degraded", "unavailable", "not_applicable"):
        if not f.get("reason"): return {**out, "status": "unknown", "reason": f"{st} needs a reason"}, "status_without_reason"
        out["reason"] = str(f["reason"])[:400]
    else:
        out["reason"] = str(f.get("reason") or "not established")[:400]
    return out, None


def main():
    led = json.loads((LED / "ledger.json").read_text(encoding="utf-8"))
    recs = {r["source_id"]: r for r in led["records"]}
    merged = []; counts = {s: 0 for s in STATUSES}; problems = {}; reviewed_sources = 0; reviewed_procs = 0; missing_sources = []
    per_field = {f: {s: 0 for s in STATUSES} for f in FIELDS}
    for sid, rec in recs.items():
        rp = REVIEW / (sid.replace("/", "_") + ".json")
        body = read_body(rec); lines = body.split("\n"); n = len(lines)
        entry = {"source_id": sid, "raw_sha256": rec["raw_sha256"], "procedures": []}
        if not rp.exists():
            missing_sources.append(sid)
            for p in rec["procedures"]:
                entry["procedures"].append({"id": p["id"], "review": None, "status": "not_reviewed"})
            merged.append(entry); continue
        rv = json.loads(rp.read_text(encoding="utf-8"))
        if rv.get("raw_sha256") != rec["raw_sha256"]:
            problems.setdefault("sha_mismatch", []).append(sid)
            for p in rec["procedures"]: entry["procedures"].append({"id": p["id"], "review": None, "status": "review_voided_sha_mismatch"})
            merged.append(entry); continue
        reviewed_sources += 1
        by_id = {p["id"]: p for p in rv.get("procedures", [])}
        for p in rec["procedures"]:
            r = by_id.get(p["id"])
            if not r: entry["procedures"].append({"id": p["id"], "review": None, "status": "not_reviewed"}); continue
            reviewed_procs += 1
            fields = {}
            for f in FIELDS:
                clean, prob = check_field(r.get("fields", {}).get(f, {"status": "unknown", "reason": "not reviewed"}), lines, n)
                fields[f] = clean; counts[clean["status"]] += 1; per_field[f][clean["status"]] += 1
                if prob: problems.setdefault(prob, []).append(f"{p['id']}:{f}")
            entry["procedures"].append({"id": p["id"], "status": "reviewed", "fields": fields,
                                        "source_variant_note": str(r.get("source_variant_note") or "")[:600],
                                        "unsafe_or_rejected": [str(x)[:200] for x in (r.get("unsafe_or_rejected") or [])][:10],
                                        "implementation_links": [str(x)[:200] for x in (r.get("implementation_links") or [])][:12],
                                        "reviewer": rv.get("reviewer"), "reviewed_at": rv.get("reviewed_at")})
        for extra in rv.get("source_notes") or []: entry.setdefault("source_notes", []).append(str(extra)[:600])
        merged.append(entry)
    out = {"generated_at_utc": time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()), "ledger_generator": led.get("generator"),
           "method": "semantic review of the full primary body per source by the in-session model (no paid API); every 'explicit' quote re-checked verbatim against the body bytes at merge time; inferred stays inferred",
           "totals": {"sources": len(recs), "sources_reviewed": reviewed_sources, "procedures": sum(len(r["procedures"]) for r in recs.values()),
                      "procedures_reviewed": reviewed_procs, "fields_per_procedure": len(FIELDS), "field_status_counts": counts},
           "per_field": per_field, "problems": {k: len(v) for k, v in problems.items()}, "problem_examples": {k: v[:20] for k, v in problems.items()},
           "sources_not_reviewed": missing_sources, "not_claimed": [
               "No worldwide completeness: the 129 supplied primary bodies only.",
               "'explicit' means the quoted words are in the cited lines; it does not mean the app implements the procedure (see implementation_links and the evidence matrix).",
               "'inferred' is the reviewer's reading with a stated reason; it is never a source command.",
               "'unknown' blocks any blanket faithful-complete claim for that procedure field."],
           "records": merged}
    (LED / "ledger_reviewed.json").write_text(json.dumps(out, indent=1, ensure_ascii=False), encoding="utf-8", newline="\n")
    t = out["totals"]; c = t["field_status_counts"]
    md = ["# Procedure ledger: semantic review summary (generated by scripts/procedure_review_merge.py)", "",
          f"Generated {out['generated_at_utc']} UTC. Sources reviewed: **{t['sources_reviewed']}/{t['sources']}**; procedures reviewed: **{t['procedures_reviewed']}/{t['procedures']}**; "
          f"fields per procedure: {t['fields_per_procedure']}.", "", "| Field status | Count |", "|---|---|"] + [f"| {s} | {c[s]} |" for s in STATUSES] + ["",
          "| Field | " + " | ".join(STATUSES) + " |", "|---|" + "---|" * len(STATUSES)] + \
         [f"| {f} | " + " | ".join(str(per_field[f][s]) for s in STATUSES) + " |" for f in FIELDS] + ["",
          "Integrity problems found at merge (downgraded to unknown): " + (", ".join(f"{k}={v}" for k, v in out["problems"].items()) or "none"), "",
          "Sources not reviewed: " + (", ".join(missing_sources) or "none"), "", "What is not claimed:"] + [f"- {x}" for x in out["not_claimed"]]
    (LED / "REVIEW_SUMMARY.md").write_text("\n".join(md) + "\n", encoding="utf-8", newline="\n")
    print(json.dumps({k: out[k] for k in ("totals", "problems")}, indent=1))


if __name__ == "__main__": main()
