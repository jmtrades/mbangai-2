"""The semantic review of the procedure ledger (W1): complete over the 969 procedures, and a review can't promote anything on its own say-so."""
import json, sys
from pathlib import Path
import pytest
ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import procedure_review_merge as M

LED = ROOT / "docs" / "procedure_ledger"


def _reviewed(): return json.loads((LED / "ledger_reviewed.json").read_text(encoding="utf-8"))


def test_every_source_and_procedure_was_reviewed_and_unknown_stayed_unknown():
    d = _reviewed(); t = d["totals"]; c = t["field_status_counts"]
    assert t["sources_reviewed"] == t["sources"] == 129 and t["procedures_reviewed"] == t["procedures"] == 969 and not d["sources_not_reviewed"]
    assert sum(c.values()) == 969 * t["fields_per_procedure"]
    assert c["unknown"] > 0 and c["contradictory"] > 0   # nothing was papered over to reach a clean sheet
    gen = {p["id"] for r in json.loads((LED / "ledger.json").read_text(encoding="utf-8"))["records"] for p in r["procedures"]}
    assert {p["id"] for r in d["records"] for p in r["procedures"]} == gen


def test_explicit_needs_a_quote_that_is_really_in_the_cited_lines():
    lines = ["alpha beta", "gamma   delta", "epsilon"]
    ok, why = M.check_field({"status": "explicit", "text": "t", "quote": "beta gamma delta", "lines": [1, 2]}, lines, 3)
    assert ok["status"] == "explicit" and why is None
    for bad in ({"status": "explicit", "text": "t", "quote": "not in the body", "lines": [1, 3]},
                {"status": "explicit", "text": "t", "quote": "epsilon", "lines": [1, 2]},        # real words, wrong lines
                {"status": "explicit", "text": "t", "lines": [1, 2]},
                {"status": "explicit", "text": "t", "quote": "alpha", "lines": [1, 9]}):
        got, why = M.check_field(bad, lines, 3); assert got["status"] == "unknown" and why


def test_inferred_stays_inferred_and_other_statuses_need_a_reason():
    lines = ["x"] * 5
    got, why = M.check_field({"status": "inferred", "text": "t", "reason": "r", "lines": [1, 2]}, lines, 5); assert got["status"] == "inferred" and why is None
    assert M.check_field({"status": "inferred", "text": "t", "lines": [1, 2]}, lines, 5)[0]["status"] == "unknown"
    for s in ("contradictory", "degraded", "unavailable", "not_applicable"):
        assert M.check_field({"status": s}, lines, 5)[0]["status"] == "unknown"
    assert M.check_field({"status": "confirmed"}, lines, 5)[0]["status"] == "unknown"


def test_a_recorded_explicit_quote_is_in_the_body_bytes():
    """Spot re-check of the committed output against the primary body: skips only when the store isn't hydrated here."""
    from procedure_review_pack import read_body
    d = _reviewed(); led = {r["source_id"]: r for r in json.loads((LED / "ledger.json").read_text(encoding="utf-8"))["records"]}
    r = next(x for x in d["records"] if x["source_id"] == "S/thunderdome.txt")
    try: lines = read_body(led[r["source_id"]]).split("\n")
    except (OSError, SystemExit) as e: pytest.skip(f"store body not available: {e}")
    n = 0
    for p in r["procedures"]:
        for f in p["fields"].values():
            if f["status"] == "explicit":
                a, b = f["lines"]; assert M.norm(f["quote"]) in M.norm(" ".join(lines[a - 1: b])); n += 1
    assert n > 0
