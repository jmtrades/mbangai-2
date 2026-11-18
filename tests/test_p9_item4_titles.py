"""P9 #4: one shared title cleaner fixes acronym casing; review citations read 'Programme, <lesson>, <time>' like coach answers; a
source with no timeline (an SOP such as 'Mastering VSLs') shows the lesson with no time, never a wrong one."""
from operator_ai import attribution as A


def test_real_lesson_titles():
    assert A.clean_title("Mastering Vsls") == "Mastering VSLs"
    assert A.clean_title("Ads/Funnels") == "Ads/Funnels"                       # P8 title kept
    assert A.clean_title("kb/kajabi/x.txt Ads/Funnels: Cpm And Ctr Basics") == "Ads/Funnels: CPM And CTR Basics"
    assert A.clean_title("Dm Setting SOPs and Kpis") == "DM Setting SOPs and KPIs"
    assert A.clean_title("Icp, Cpl, Cpa and Roas") == "ICP, CPL, CPA and ROAS"
    assert A.clean_title("Writing a strong Cta") == "Writing a strong CTA"


def test_acronyms_do_not_touch_ordinary_words():
    for w in ("Dmitri's Demo", "Sopranos", "Ctrl shortcuts", "Aim high", "Cpmx"):
        assert A.fix_acronyms(w) == w, w


def test_programme_label_with_and_without_time():
    with_t = A.member_cite({"ref": "E1", "title": "Mastering Vsls", "_origin": "programme", "at": "0:12:04", "kind": "lesson"})
    assert with_t["label"].endswith("Mastering VSLs, 0:12:04") and with_t["label"].split(",")[0] in ("Programme", "MBang programme")
    no_t = A.member_cite({"ref": "E1", "title": "Mastering Vsls", "_origin": "programme", "kind": "sop"})
    assert no_t["label"].endswith("Mastering VSLs") and "at" not in no_t


def test_review_programme_refs_use_the_same_label(monkeypatch):
    from operator_ai import tenancy, member_method
    from operator_ai.agents import reviewer
    monkeypatch.setattr(tenancy, "is_client", lambda: True)
    monkeypatch.setattr(tenancy, "is_programme", lambda: True)
    monkeypatch.setattr(member_method, "cites_on", lambda: True)
    monkeypatch.setattr(member_method, "notes_meta", lambda q: [{"title": "Mastering Vsls", "kind": "lesson", "text": "rule", "_origin": "programme", "_path": "p", "at": "0:03:10"}])
    ev = reviewer.programme_evidence("review my vsl", 1, set())
    lab = A.member_cite(ev[0])["label"]
    assert lab.endswith("Mastering VSLs, 0:03:10")
