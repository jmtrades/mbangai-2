"""Procedure ledger (addendum section 5): one record per supplied primary body, hashes, authorship evidence, package mapping,
deterministic generation, read-only corpus, and the sop_ledger wiring that cites private provenance.

Needs the real knowledge view (OPERATOR_KNOWLEDGE_STORE or data/knowledge_store) for the body checks; skipped with a
precise reason when it is absent. Nothing here writes outside pytest's tmp_path."""
import hashlib
import importlib.util
import json
import os
import re
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SPEC = ROOT / "CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md"
LEDGER = ROOT / "docs" / "procedure_ledger" / "ledger.json"
SUMMARY = ROOT / "docs" / "procedure_ledger" / "SUMMARY.md"
MATRIX = ROOT / "docs" / "BUILD_EVIDENCE_MATRIX.md"
EXPECTED_MANIFEST = "b89534046bcf2ae66a26a3cc863783cfe0fe33b548df1b978202592bb9d505ed"


def _store() -> Path:
    return Path(os.environ.get("OPERATOR_KNOWLEDGE_STORE", ROOT / "data" / "knowledge_store"))


VIEW = _store() / "views" / "current"
needs_view = pytest.mark.skipif(not (VIEW / "sops").is_dir() or not (VIEW / "course" / "transcripts").is_dir(),
                                reason=f"knowledge view not present at {VIEW} (needs views/current/sops and course/transcripts)")
needs_spec = pytest.mark.skipif(not SPEC.is_file(), reason="CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md not present")


def _gen():
    spec = importlib.util.spec_from_file_location("build_procedure_ledger", ROOT / "scripts" / "build_procedure_ledger.py")
    m = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(m)
    return m


def _led():
    return json.loads(LEDGER.read_bytes().decode("utf-8"))


def _spec_entries():
    t = SPEC.read_text(encoding="utf-8")
    body = t[t.index("## Complete primary-source semantic ledger"):]
    return re.findall(r"\*\*`([^`]+)`[^\n]*?SHA-256 `([0-9a-f]{64})`", body)


def _snapshot(root: Path) -> dict:
    """(size, mtime_ns) of every file under the store; SQLite side files and locks are runtime state, not corpus."""
    out = {}
    for r, _dirs, files in os.walk(root):
        for f in files:
            if f.endswith(("-wal", "-shm", ".lock", "-journal")): continue
            p = os.path.join(r, f)
            try:
                st = os.stat(p)
            except OSError:
                continue
            out[p] = (st.st_size, st.st_mtime_ns)
    return out


def test_exactly_129_records_with_unique_ids():
    led = _led()
    recs = led["records"]
    assert len(recs) == 129
    assert sum(r["source_id"].startswith("C/") for r in recs) == 100
    assert sum(r["source_id"].startswith("S/") for r in recs) == 29
    assert len({r["source_id"] for r in recs}) == 129
    assert not any(r["file"] in ("ids.txt", "INDEX.md") for r in recs)        # metadata is not a lesson
    assert {m["path"] for m in led["excluded_metadata"]} == {"sops/ids.txt", "sops/INDEX.md"}
    assert any("worldwide" in x for x in led["not_claimed"]) and any("not unique lesson counts" in x for x in led["not_claimed"])


@needs_spec
def test_record_order_and_hashes_equal_the_spec():
    entries = _spec_entries()
    recs = _led()["records"]
    assert len(entries) == 129
    for (name, sha), r in zip(entries, recs):
        assert r["file"] == name
        assert r["spec_sha256"] == sha
        assert r["raw_sha256"] == sha, name


@needs_view
def test_every_hash_equals_the_raw_bytes_on_disk():
    for r in _led()["records"]:
        sub = "course/transcripts" if r["source_id"].startswith("C/") else "sops"
        data = (VIEW / sub / r["file"]).read_bytes()
        assert hashlib.sha256(data).hexdigest() == r["raw_sha256"], r["source_id"]
        assert len(data.decode("utf-8", "replace").split("\n")) == r["lines_on_disk"]
        assert r["spec_range_matches_disk"], r["source_id"]


@needs_view
def test_aggregate_canonical_manifest_still_reproduces():
    recs = _led()["records"]
    lines = []
    for r in recs:     # scripts/ks_primary_manifest.py layout: label TAB raw sha LF, transcripts then SOPs, spec order
        sub = "course/transcripts" if r["source_id"].startswith("C/") else "sops"
        lines.append(f"{r['source_id']}\t{hashlib.sha256((VIEW / sub / r['file']).read_bytes()).hexdigest()}\n")
    assert hashlib.sha256("".join(lines).encode()).hexdigest() == EXPECTED_MANIFEST
    assert _led()["manifest"]["matches"] is True


def test_every_record_maps_to_a_package_or_a_justified_extension():
    led = _led()
    exts = led["scoped_extensions"]
    for k, v in exts.items():
        assert len(v["justification"]) > 40 and v["builds_feature"] is False, k
    for r in led["records"]:
        assert r["mapped_packages"] or r["scoped_extensions"], r["source_id"]
        assert set(r["spec_maps"]) <= set(r["mapped_packages"])
        for x in r["scoped_extensions"]: assert x in exts
        for p in r["procedures"]:
            assert p["mapped_packages"] or p["scoped_extensions"], p["id"]
            assert p["package_mapping_basis"] in ("keyword_match_within_source_map", "inherited_from_source_map")
            assert set(p["mapped_packages"]) <= set(r["spec_maps"])        # never maps outside the spec's own list


def test_every_referenced_package_exists_in_the_evidence_matrix():
    rows = set(re.findall(r"^\|\s*(\d{2})\s*\|", MATRIX.read_text(encoding="utf-8"), re.M))
    assert {f"{n:02d}" for n in range(62)} <= rows
    used = {p for r in _led()["records"] for p in r["mapped_packages"]}
    used |= {p for r in _led()["records"] for pr in r["procedures"] for p in pr["mapped_packages"]}
    assert used and {p[1:] for p in used} <= rows


def test_no_record_claims_sole_or_haynes_authorship_without_evidence_class():
    led = _led()
    vocab = set(led["vocabularies"]["authorship_classes"])
    assert vocab == {"programme_hosting", "header_attribution", "named_teacher_mention", "mixed_influence_commentary",
                     "book_digest", "authenticated_sole_authorship", "unknown"}
    for r in led["records"]:
        a = r["authorship"]
        assert a["evidence_classes"] and set(a["evidence_classes"]) <= vocab
        assert a["primary_class"] in a["evidence_classes"]
        if a["sole_authorship_claimed"] or a["haynes_sole_authorship"]:
            assert "authenticated_sole_authorship" in a["evidence_classes"], r["source_id"]
        # header attribution must point at an actual title-page line in the body
        if "header_attribution" in a["evidence_classes"]:
            ev = [e for e in a["evidence"] if e["class"] == "header_attribution"][0]
            assert ev["lines"] and ev["lines"][0] <= 8
        assert r["rights"]["commercial_rights"] == "unknown" and r["rights"]["redistribution_allowed"] is False
    # transcripts are programme-hosted, never header-attributed to a teacher
    assert all("programme_hosting" in r["authorship"]["evidence_classes"] and
               "header_attribution" not in r["authorship"]["evidence_classes"]
               for r in led["records"] if r["source_id"].startswith("C/"))
    books = [r for r in led["records"] if "book_digest" in r["authorship"]["evidence_classes"]]
    assert len(books) == 5 and all(r["rights"]["licence_status"].startswith("licence_pending") for r in books)
    usp = [r for r in led["records"] if r["source_id"] == "S/usp_creation.txt"][0]
    assert "mixed_influence_commentary" in usp["authorship"]["evidence_classes"]
    assert "header_attribution" not in usp["authorship"]["evidence_classes"]


def test_arithmetic_corrections_are_transparent_and_figures_were_found():
    recs = {r["source_id"]: r for r in _led()["records"]}
    a = recs["S/ad_scaling.txt"]["arithmetic_corrections"][0]
    assert "200000" in a["corrected"] and "4.00x" in a["corrected"] and a["original_unaltered"] is True
    assert "1440" in recs["C/4edl3jjizz.txt"]["arithmetic_corrections"][0]["corrected"]
    assert "201" in recs["S/challenge_funnel.txt"]["arithmetic_corrections"][0]["corrected"]
    assert "5833.33" in recs["C/l8gx51dbp0.txt"]["arithmetic_corrections"][0]["corrected"]
    assert "80 minutes" in recs["S/mastering_webinars.txt"]["arithmetic_corrections"][0]["corrected"]
    allx = [x for r in recs.values() for x in r["arithmetic_corrections"]]
    assert len(allx) >= 20
    assert all(all(x["source_figures_found_on_cited_lines"].values()) for x in allx)


def test_unsafe_tactics_are_recorded_and_degraded_sources_stay_unknown():
    recs = {r["source_id"]: r for r in _led()["records"]}
    cats = {c for r in recs.values() for x in r["refused_unsafe_tactics"] for c in x["categories"]}
    for c in ("fabricated_proof", "fake_crowds_attendees", "fake_scarcity", "invented_personal_stories",
              "harassment_after_refusal", "discrimination", "clinical_prescriptions", "coercive_debt_spend",
              "restriction_evasion", "unlicensed_copying"):
        assert c in cats, c
    webinar = recs["C/cncdlb7k3c.txt"]        # planted fake bookers in a recorded webinar breakdown
    assert any("fake_crowds_attendees" in x["categories"] for x in webinar["refused_unsafe_tactics"])
    outro = recs["C/n16ys5c1t7.txt"]           # four-line outro: no procedure invented
    assert outro["procedures"] == [] and outro["unknowns"]["degraded_or_missing_passages"]
    assert outro["mapped_packages"] == ["P33", "P53", "P60"]
    for r in recs.values():
        for p in r["procedures"]:
            for f in ("trigger_applicability", "member_inputs", "success_evidence"):
                assert p[f] == "unconfirmed" or p[f], (p["id"], f)
            st = p["confirmation"]["status"]
            if st == "unconfirmed_no_line_citation": assert p["confirmation"]["cited_lines"] == []
            for a, b in p["confirmation"]["cited_lines"]: assert 1 <= a <= b <= r["lines_on_disk"]


def test_summary_states_what_is_not_claimed_and_refusals():
    s = SUMMARY.read_text(encoding="utf-8")
    assert "## What is NOT claimed" in s and "worldwide" in s and "not unique lesson counts" in s
    assert "authenticated_sole_authorship` is assigned to no record" in s
    for c in ("fabricated_proof", "fake_crowds_attendees", "fake_scarcity", "invented_personal_stories", "harassment_after_refusal",
              "discrimination", "clinical_prescriptions", "coercive_debt_spend", "restriction_evasion", "unlicensed_copying"):
        assert f"### {c}" in s
    assert "NOT FOUND" not in s                 # every named refusal mechanism exists in this checkout
    assert "MBank" not in s


@needs_view
@needs_spec
def test_generator_is_deterministic_matches_committed_and_never_touches_the_store(tmp_path):
    gen = _gen()
    before = _snapshot(_store())
    bodies = {}
    for r in _led()["records"]:
        sub = "course/transcripts" if r["source_id"].startswith("C/") else "sops"
        bodies[r["source_id"]] = hashlib.sha256((VIEW / sub / r["file"]).read_bytes()).hexdigest()
    a, b = tmp_path / "a", tmp_path / "b"
    gen.build(a)
    gen.build(b)
    assert (a / "ledger.json").read_bytes() == (b / "ledger.json").read_bytes()
    assert (a / "SUMMARY.md").read_bytes() == (b / "SUMMARY.md").read_bytes()
    assert (a / "ledger.json").read_bytes() == LEDGER.read_bytes(), "committed ledger.json is stale: re-run the generator"
    assert b"\r\n" not in (a / "ledger.json").read_bytes()
    after = _snapshot(_store())
    assert before == after, sorted(set(before.items()) ^ set(after.items()))[:5]
    for r in _led()["records"]:
        sub = "course/transcripts" if r["source_id"].startswith("C/") else "sops"
        assert hashlib.sha256((VIEW / sub / r["file"]).read_bytes()).hexdigest() == bodies[r["source_id"]]


# ---- sop_ledger wiring -------------------------------------------------------------------------------------------------
from operator_ai import sop_ledger as SL   # noqa: E402

FIT = {"offer": "12-week online fat-loss coaching for busy dads", "niche": "busy dads over 35", "stage": "beginner",
       "monthly_budget": 1500, "currency": "GBP", "creatives": 5, "business_name": "DEMO Northside Fitness", "tenant": "t-fit"}


def test_sop_ledger_loads_procedure_records_for_every_workflow_read_only():
    st = LEDGER.stat()
    for k in SL.WORKFLOW_KEYS:
        recs = SL.procedure_records(k)
        assert recs and recs[0]["source_id"] == f"S/{k}.txt", k
    rel = SL.procedure_records("hammer_them", related=True)
    assert rel[0]["source_id"] == "S/hammer_them.txt" and any(r["source_id"] == "C/30nal07mp3.txt" for r in rel)
    recs = SL.procedure_records("thunderdome")
    recs[0]["procedures"].clear()                                      # caller mutation must not reach the cache
    assert SL.procedure_records("thunderdome")[0]["procedures"]
    st2 = LEDGER.stat()
    assert (st.st_size, st.st_mtime_ns) == (st2.st_size, st2.st_mtime_ns)


def test_provenance_is_internal_and_stripped_for_members():
    prov = SL.provenance("thunderdome")
    assert prov and all(p["source_id"] == "S/thunderdome.txt" and p["visibility"] == "internal" for p in prov)
    rec = SL.procedure_records("thunderdome")[0]
    for p in prov:
        a, b = p["lines"]
        assert 1 <= a <= b <= rec["lines_on_disk"] and p["sha256"] == rec["raw_sha256"]
    spec = importlib.util.spec_from_file_location("_sl_fixtures", ROOT / "tests" / "test_sop_ledger.py")
    fx = importlib.util.module_from_spec(spec); spec.loader.exec_module(fx)   # the Package 02 fixture that satisfies the ledger
    res = SL.faithful_check("thunderdome", fx.GOOD_FIT, fx.FIT)
    assert res["claims_sop_faithful"] is True and res["score"] >= SL.FAITHFUL_MIN_SCORE
    assert res["anchors"] == prov
    safe = SL.member_safe(res)
    assert "anchors" not in safe and "S/thunderdome.txt" not in json.dumps(safe)
    bad = SL.faithful_check("thunderdome", "Run some ads and see what happens.", FIT)
    assert bad["claims_sop_faithful"] is False and bad["anchors"] == []


def test_missing_procedure_ledger_degrades_to_empty(monkeypatch, tmp_path):
    monkeypatch.setenv("OPERATOR_PROCEDURE_LEDGER", str(tmp_path / "absent.json"))
    assert SL.procedure_ledger() is None and SL.procedure_records("thunderdome") == [] and SL.provenance("thunderdome") == []
    res = SL.faithful_check("thunderdome", "Run some ads.", FIT)
    assert res["claims_sop_faithful"] is False and res["procedure_ledger_available"] is False
