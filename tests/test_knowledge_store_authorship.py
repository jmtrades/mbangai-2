"""authorship-v2 (Package 01): SOP source tags come from explicit evidence classes, never from a bare mention of a name.
All fixtures here are fake SOP bytes (DEMO); the one test that reads the real hydrated view is read-only and skips when absent."""
import json, os, sqlite3
from pathlib import Path
import pytest

from operator_ai import knowledge_store as K

ROOT = Path(__file__).resolve().parents[1]
REAL_VIEW = ROOT / "data" / "knowledge_store" / "views" / "current" / "sops"
REAL_INDEX = ROOT / "data" / "knowledge_store" / "index.sqlite"
SOURCES = {"mbang", "haynes", "library-sop-authored-by-haynes", "library-sop", "third-party"}

BYLINE_HAYNES = b"\xef\xbb\xbfForester Ad Strategy\nPresented By Jeremy Haynes\n\nMade For...\nPersonal brands.\n\nStep 1: do the thing.\n"
BYLINE_HAYNES_FIRM = b"Venus Fly Trap Ad Strategy\nPresented by Jeremy Haynes of Megalodon Marketing\n\nMade For...\n"
BYLINE_MBANG = b"Ultimate Sales Guide - Show Rate Mastery\nPresented by Daniel Jo\xc3\xabl Mbang\nIntro:\nRead this document.\n"
BORROWED_ONLY = (b"Ultimate SOP for Crafting a USP\n\n\nPurpose:\nA repeatable system.\n________________\n\n\n"
                 b"PHASE 1: MINDSET & STRATEGY (Borrowed from Eugene Schwartz, Jeremy Haynes, Hormozi)\n1. Start with Stage of Awareness\n")
BODY_MENTION_145 = b"Cuban Link Method (SOP)\n\nAudience: students\nGoal: deal flow\n" + b"body line\n" * 140 + b"Formula 2: Jeremy Haynes Punchline\nmore body\n"
BOOK_DIGEST = b"The Boron Letters\nGary Halbert's letters: key principles and modern applications.\n"
NO_MENTION = b"SOP: call the lead within five minutes\nStep 1\nStep 2\n"


def _sop(stem, data):
    out = K.tag("sops", f"{stem}.txt", data)
    assert len(out) == 5 and out[0] in SOURCES and out[2] == "sop" and out[3] == stem and isinstance(out[4], dict), out
    return out


def test_byline_haynes_on_title_page_is_attributed_to_haynes():
    src, auth, kind, title, extra = _sop("forester", BYLINE_HAYNES)
    assert src == "library-sop-authored-by-haynes" and auth.startswith("jeremy-haynes")
    assert extra["authorship_evidence"] == "byline line 2" and extra["byline"] == "Jeremy Haynes" and extra["byline_line"] == 2
    assert "influences" not in extra
    src2, auth2, *_ , extra2 = _sop("venus_fly_trap", BYLINE_HAYNES_FIRM)
    assert src2 == "library-sop-authored-by-haynes" and extra2["byline"] == "Jeremy Haynes of Megalodon Marketing"


def test_byline_mbang_without_signature_record_is_mbang_by_byline():
    assert "demo_guide" not in K.SIGNED_BY_MBANG
    src, auth, _, _, extra = _sop("demo_guide", BYLINE_MBANG)
    assert src == "mbang" and auth == "mbang (byline line 2)" and extra["authorship_evidence"] == "byline line 2"


def test_project_signature_record_wins_even_without_a_byline():
    src, auth, _, _, extra = _sop("mastering_vsls", b"Mastering VSLs\n(Video Sales Letter Creation) SOP\nMade For:\nBrands.\n")
    assert (src, auth) == ("mbang", "mbang-signed") and extra["authorship_evidence"].startswith("project signature record")
    src, auth, _, _, extra = _sop("show_rate_sales_guide", BYLINE_MBANG)     # signed AND bylined: both facts recorded
    assert (src, auth) == ("mbang", "mbang-signed") and "byline line 2" in extra["authorship_evidence"] and extra["byline_line"] == 2


def test_borrowed_from_is_influence_not_authorship():
    src, auth, _, _, extra = _sop("usp_creation", BORROWED_ONLY)
    assert (src, auth) == ("library-sop", "programme-library-unattributed")
    assert extra["influences"] == ["Eugene Schwartz", "Jeremy Haynes", "Hormozi"]
    assert extra["authorship_evidence"] == "no byline; influences named only" and "byline" not in extra


def test_body_mention_deep_in_the_text_stays_unattributed():
    src, auth, _, _, extra = _sop("cuban_link", BODY_MENTION_145)
    assert (src, auth) == ("library-sop", "programme-library-unattributed")
    assert extra["authorship_evidence"] == "no byline; body mention line 145 is not authorship"


def test_book_digest_is_third_party():
    src, auth, _, _, extra = _sop("boron_letters", BOOK_DIGEST)
    assert (src, auth) == ("third-party", "book-digest") and extra["authorship_evidence"] == "book digest (BOOK_DIGESTS)"


def test_no_mention_is_plain_library_sop():
    src, auth, _, _, extra = _sop("sales", NO_MENTION)
    assert (src, auth) == ("library-sop", "programme-library-unattributed") and extra == {"authorship_evidence": "no byline"}


@pytest.mark.parametrize("data", [
    BODY_MENTION_145, BORROWED_ONLY,
    b"Title\nSubtitle\n\n" + b"x\n" * 10 + b"Jeremy Haynes says retarget warm leads.\n",       # line 14: just past the title page
    b"Title\n" + b"\n" * 40 + b"Haynes\n",                                                    # blank padding does not make line 42 a title line
    b"Checklist\nThis is NOT the Haynes method, it is ours.\n",                                # a negation on the title page is not a byline
])
def test_mention_alone_never_yields_the_haynes_source(data):
    assert K._haynes_marked(data.decode("utf-8", "ignore"))        # the OLD heuristic would have fired on all of these
    src, auth, *_ = _sop("demo_sop", data)
    assert src != "library-sop-authored-by-haynes" and "haynes" not in auth.lower()


def test_course_pdf_rule_and_vocabulary_unchanged():
    src, auth, kind, title, extra = K.tag("course", "Hammer_Them_Ad_Strategy_SOP_1_.txt", NO_MENTION)
    assert (src, auth, kind) == ("library-sop-authored-by-haynes", "jeremy-haynes (course PDF)", "sop") and "course PDF" in extra["authorship_evidence"]
    assert K.tag("sops", "INDEX.md", b"# index\n")[:3] == ("mbang", "library-index", "index")
    assert K.tag("course", "transcripts/t1.txt", b"lesson")[:2] == ("mbang", "mbang-course-transcript")


def _fake_index(path, rows):
    c = sqlite3.connect(path)
    c.execute("create table records(seq integer primary key, rid text, ver integer, source text, authorship text)")
    c.executemany("insert into records(rid, ver, source, authorship) values (?,?,?,?)", rows); c.commit(); c.close()


def test_audit_detects_drift_on_fake_files_and_writes_nothing(tmp_path):
    view = tmp_path / "sops"; view.mkdir()
    (view / "forester.txt").write_bytes(BYLINE_HAYNES)
    (view / "usp_creation.txt").write_bytes(BORROWED_ONLY)
    (view / "sales.txt").write_bytes(NO_MENTION)
    (view / "unindexed.txt").write_bytes(NO_MENTION)
    (view / "notes.bak.ignored").write_bytes(b"not a text ext")
    idx = tmp_path / "index.sqlite"
    _fake_index(idx, [("sops:forester.txt", 1, "library-sop-authored-by-haynes", "jeremy-haynes (named in the SOP)"),
                      ("sops:usp_creation.txt", 1, "library-sop-authored-by-haynes", "jeremy-haynes (named in the SOP)"),   # the old mis-tag
                      ("sops:usp_creation.txt", 2, "library-sop-authored-by-haynes", "jeremy-haynes (named in the SOP)"),   # latest version wins
                      ("sops:sales.txt", 1, "library-sop", "programme-library-unattributed")])
    before = (idx.read_bytes(), sorted(p.name for p in tmp_path.rglob("*")))
    rows = K.audit_authorship(view, idx)
    assert [r["file"] for r in rows] == ["forester.txt", "sales.txt", "unindexed.txt", "usp_creation.txt"]
    by = {r["file"]: r for r in rows}
    assert set(by["forester.txt"]) == {"rid", "file", "stored_source", "stored_authorship", "derived_source", "derived_authorship", "evidence", "drift", "authorship_drift"}
    assert [r["file"] for r in rows if r["drift"]] == ["usp_creation.txt"]
    u = by["usp_creation.txt"]
    assert u["rid"] == "sops:usp_creation.txt" and u["stored_source"] == "library-sop-authored-by-haynes" and u["derived_source"] == "library-sop"
    assert u["evidence"]["influences"] == ["Eugene Schwartz", "Jeremy Haynes", "Hormozi"]
    f = by["forester.txt"]
    assert not f["drift"] and f["authorship_drift"]            # same class, more precise label: reported separately, not as drift
    assert by["sales.txt"] == dict(by["sales.txt"], drift=False, authorship_drift=False)
    assert by["unindexed.txt"]["stored_source"] is None and by["unindexed.txt"]["drift"] is False
    assert (idx.read_bytes(), sorted(p.name for p in tmp_path.rglob("*"))) == before      # read-only
    assert all(r["stored_source"] is None and not r["drift"] for r in K.audit_authorship(view, tmp_path / "missing.sqlite"))
    assert K.audit_authorship(tmp_path / "no_such_dir", idx) == []


def test_cli_audit_authorship_prints_json_and_does_not_touch_the_store(tmp_path, monkeypatch, capsys):
    view = tmp_path / "sops"; view.mkdir(); (view / "usp_creation.txt").write_bytes(BORROWED_ONLY)
    idx = tmp_path / "index.sqlite"; _fake_index(idx, [("sops:usp_creation.txt", 1, "library-sop-authored-by-haynes", "x")])
    monkeypatch.setattr(K, "ROOT", tmp_path / "never_created_store")
    assert K.main(["audit-authorship", "--view", str(view), "--index", str(idx)]) == 0
    out = json.loads(capsys.readouterr().out)
    assert out["drift"] == ["usp_creation.txt"] and out["rows"][0]["derived_source"] == "library-sop"
    assert not (tmp_path / "never_created_store").exists()


# The 15 library SOPs whose title page carries a "Presented by Jeremy Haynes" byline in the hydrated view (checked by hand).
HAYNES_BYLINE_FILES = {"ad_diversification.txt", "ad_scaling.txt", "book_funnel.txt", "challenge_funnel.txt", "confirmation_page.txt",
                       "direct_response_ad_creation.txt", "email_matrix.txt", "emergency_revenue.txt", "forester.txt", "hammer_them.txt",
                       "if_this_then_that.txt", "mastering_webinars.txt", "messaging_mastery.txt", "thunderdome.txt", "venus_fly_trap.txt"}


@pytest.mark.skipif(not (REAL_VIEW.is_dir() and REAL_INDEX.exists()), reason="hydrated knowledge store view not present on this box")
def test_real_view_audit_only_usp_creation_drifts():
    rows = K.audit_authorship(REAL_VIEW, REAL_INDEX)
    by = {r["file"]: r for r in rows}
    assert len(rows) >= 29 and all(r["stored_source"] is not None for r in rows), "index has no record for a view file"
    # computed from the index itself: everything the store filed as Haynes-authored that the evidence rules no longer back
    stored_haynes = {f for f, r in by.items() if r["stored_source"] == "library-sop-authored-by-haynes"}
    derived_haynes = {f for f, r in by.items() if r["derived_source"] == "library-sop-authored-by-haynes"}
    assert derived_haynes == HAYNES_BYLINE_FILES
    assert all(by[f]["evidence"]["authorship_evidence"].startswith("byline line ") and by[f]["evidence"]["byline_line"] <= 8 for f in HAYNES_BYLINE_FILES)
    assert stored_haynes - derived_haynes == {"usp_creation.txt"} and not derived_haynes - stored_haynes
    assert {r["file"] for r in rows if r["drift"]} == {"usp_creation.txt"}
    u = by["usp_creation.txt"]
    assert u["derived_source"] == "library-sop" and "Jeremy Haynes" in u["evidence"]["influences"] and "byline" not in u["evidence"]
    for f in ("cold_video_pitch.txt", "show_rate_sales_guide.txt"):
        assert by[f]["derived_source"] == "mbang" and by[f]["derived_authorship"] == "mbang-signed" and "byline line" in by[f]["evidence"]["authorship_evidence"]
        assert "mbang" in by[f]["evidence"]["byline"].lower()
    assert by["mastering_vsls.txt"]["derived_source"] == "mbang" and "byline" not in by["mastering_vsls.txt"]["evidence"]
    for f in ("boron_letters.txt", "breakthrough_advertising.txt", "cashvertising.txt", "copywriting_secrets.txt", "advanced_language_patterns.txt"):
        assert (by[f]["derived_source"], by[f]["derived_authorship"]) == ("third-party", "book-digest")
