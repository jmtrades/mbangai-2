"""Package 44: the product never claims to embed the Grok Bot product or to match it feature for feature.
status() has a fixed shape with honest flags and evidence; every endpoint it lists is one the code really calls; the member-facing
UI carries no embedding / whole-product-parity claim (historical docs are listed, not failed)."""
import re
from pathlib import Path
import pytest
from operator_ai import grok_parity as G

ROOT = Path(__file__).resolve().parents[1]
FORBIDDEN = re.compile(r"embedded grok|grok bot inside|same as grok|full grok parity|grok parity|embeds? the grok|grok bot", re.I)


def test_status_shape_and_flags():
    s = G.status()
    assert s["product_embedded"] is False
    assert s["native_equivalent"] == "Operator AI assistant powered by the xAI API"
    assert tuple(s["states"]) == ("available", "unsupported", "access_blocked", "unverified")
    assert s["items"] and all(it["state"] in s["states"] for it in s["items"])
    assert all(it["kind"] in ("have", "embedding") for it in s["items"])
    ids = [it["id"] for it in s["items"]]; assert len(ids) == len(set(ids))
    assert sum(s["counts"].values()) == len(s["items"])
    assert s["builder_must_verify"] and s["doc"] == "docs/GROK_PARITY_STATUS.md" and (ROOT / s["doc"]).exists()


def test_embedding_requirements_are_never_marked_available():
    emb = [it for it in G.ITEMS if it["kind"] == "embedding"]
    assert len(emb) >= 5
    for it in emb: assert it["state"] != "available", it["id"]
    by = {it["id"]: it for it in emb}
    for k in ("grok_bot_embedding_rights", "grok_bot_product_api_sdk", "grok_bot_commercial_terms"):
        assert by[k]["state"] == "unverified" and by[k]["evidence"] == [G.NO_EVIDENCE], k
    assert by["grok_bot_whole_product_parity"]["state"] == "unsupported"
    assert by["xai_api_use_as_embedding_rights"]["state"] == "unsupported"   # API use is not embedding rights


def test_every_evidence_pointer_exists_in_repo():
    for it in G.ITEMS:
        assert it["evidence"], it["id"]
        for ev in it["evidence"]:
            if ev == G.NO_EVIDENCE: continue
            rel, _, line = ev.partition(":")
            p = ROOT / rel
            assert p.exists(), f"{it['id']}: {ev}"
            n = len(p.read_text(encoding="utf-8", errors="replace").splitlines())
            assert line.isdigit() and 1 <= int(line) <= n, f"{it['id']}: {ev} (file has {n} lines)"
    # 'available' items must point at real code, not at "no evidence"
    for it in G.ITEMS:
        if it["state"] == "available": assert G.NO_EVIDENCE not in it["evidence"], it["id"]


def test_no_fabricated_endpoint_strings():
    eps = G.endpoints_in_use()
    assert eps and all(e["verified"] for e in eps), [e for e in eps if not e["verified"]]
    for e in eps:
        assert e["path"].startswith("/v1/") and not re.search(r"embed|bot|widget|parity|grok", e["path"], re.I), e["path"]
    s = G.status()
    assert s["endpoints_in_use"] == eps
    # the member-facing statement lists no endpoint at all
    assert "/v1/" not in s["statement"] and "api.x.ai" not in s["statement"]


def test_statement_is_honest_and_names_native_equivalent():
    st = G.capability_statement()
    assert G.NATIVE_NAME in st
    assert not FORBIDDEN.search(st), st
    assert re.search(r"not an embedded third-party chatbot product", st)
    assert re.search(r"does not claim to match any other product feature for feature", st)
    assert re.search(r"says so plainly", st)
    assert len(st.split()) < 140   # one paragraph


def test_no_secret_shaped_values_in_status():
    import json
    blob = json.dumps(G.status())
    assert not re.search(r"xai-[A-Za-z0-9_\-]{8,}|Bearer\s+[A-Za-z0-9]", blob)


def test_member_facing_ui_has_no_embedding_or_parity_claim():
    res = G.claims_scan()
    assert isinstance(res["claims_to_review"], list)
    if res["claims_to_review"]:   # historical docs: listed, not failed
        print("claims_to_review:", *[f"{h['file']}:{h['line']} {h['text'][:80]}" for h in res["claims_to_review"]], sep="\n  ")
    assert res["member_facing"] == [], "member-facing UI claims an embedded product / whole-product parity:\n" + \
        "\n".join(f"{h['file']}:{h['line']} {h['text'][:120]}" for h in res["member_facing"])


def test_claims_scan_classifies_comments_and_historical_docs(tmp_path):
    (tmp_path / "web/src").mkdir(parents=True); (tmp_path / "docs").mkdir()
    (tmp_path / "web/src/A.tsx").write_text('// grokparity-v2 note: not the same as Grok Bot inside\nconst t = "Embedded Grok, full Grok parity";\n', encoding="utf-8")
    (tmp_path / "docs/PITCH.md").write_text("We once wrote: same as Grok. Historical.\n", encoding="utf-8")
    (tmp_path / "README.md").write_text("plain readme\n", encoding="utf-8")
    res = G.claims_scan(tmp_path)
    assert [(h["file"], h["line"]) for h in res["member_facing"]] == [("web/src/A.tsx", 2)]
    assert sorted((h["file"], h["line"]) for h in res["claims_to_review"]) == [("docs/PITCH.md", 1), ("web/src/A.tsx", 1)]


def test_claims_scan_ignores_ngrok():
    assert not G._CLAIM_RE.search("const OWN_HOST = /ngrok(?:-free)?\\.(?:app|dev|io)/;")


def test_edited_ui_strings_no_longer_promise_mandatory_citations():
    app = (ROOT / "web/src/App.tsx").read_text(encoding="utf-8")
    coach = (ROOT / "web/src/views/Coach.tsx").read_text(encoding="utf-8")
    assert "Every coaching answer cites" not in app and "Answers from your own material" in app
    assert "with every claim linked to the passage behind it" not in coach and "Ask a question to see a cited answer" not in coach
    assert "straight answer in the same method" in coach   # the substance (answers from the material; honest where thin) is kept
    home = (ROOT / "web/src/views/Home.tsx").read_text(encoding="utf-8"); day = (ROOT / "web/src/views/DayOne.tsx").read_text(encoding="utf-8")
    assert "cited answer" not in home and "exact line cited" not in day and "every answer shows its source" not in day
    hits = G.citation_promises_scan()
    edited = {"web/src/App.tsx", "web/src/views/Coach.tsx", "web/src/views/Home.tsx", "web/src/views/DayOne.tsx", "web/src/views/Capabilities.tsx"}
    assert not [h for h in hits if h["file"] in edited], hits
    if hits: print("citation promises still to review (not member-facing web/src, or outside this package):", *[f"{h['file']}:{h['line']}" for h in hits], sep="\n  ")
