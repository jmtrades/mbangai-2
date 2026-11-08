import os, re
import pytest
@pytest.fixture(autouse=True)
def _stub_on(monkeypatch): monkeypatch.setenv("OPERATOR_LLM_STUB", "1")   # this file only; set at import it switched the stub on for every file in the process
from operator_ai.name_scrub import scrub
from operator_ai import autofunnel as F

LEAKS = ["If you lack testimonials, use Edwards' alternative proof elements.", "As Gary Halbert said, the list matters most.",
         "Sarah asked about Facebook ads in March.", "According to Schwartz, awareness comes first.", "MBang and Jeremy Haynes run the call.",
         "Dr. Cialdini's principle of reciprocity.", "written by Claude Hopkins in 1923", "Per Ogilvy the headline matters.", "Devin's script", "fladlien webinar"]
NAMES = re.compile(r"Edwards|Gary|Halbert|Sarah|Schwartz|MBang|Jeremy|Haynes|Cialdini|Claude|Hopkins|Ogilvy|Devin|fladlien", re.I)

def test_scrub_removes_personal_names():
    for s in LEAKS:
        assert not NAMES.search(scrub(s)), (s, scrub(s))

def test_scrub_keeps_method_text():
    for s in ["Step one: Build the VSL page on Kajabi.", "Run Facebook and Instagram ads in March.", "Core Concept #5: Copy Structure and Flow",
              "The application funnel qualifies leads before the call."]:
        assert scrub(s) == s

def test_noise_and_ranking_prefer_clean_text():
    chatter = "Yeah bro what's up guys. Okay so like. You know what I mean? Yeah man. Hey."
    clean = "Structure the page as headline, problem, mechanism, proof, then a short application that qualifies the lead."
    assert F.noise(chatter) > 0.6 > 0.2 > F.noise(clean)
    g = lambda d: (lambda k: d.get(k))
    sop = {"path": str(F.config.SOPS_DIR / "x.txt"), "text": clean, "quality": "ok"}
    kaj = {"path": "/workspace/operator-ai/data/kb/kajabi/x.md", "text": chatter, "quality": "ok"}
    assert F.rank_score(10, g(sop)) > F.rank_score(14, g(kaj))   # a cleaner SOP beats a higher-BM25 chatter chunk

def test_member_grounding_has_no_names_owner_has_citations():
    own, _ = F.ground("vsl", owner=True); mem, _ = F.ground("vsl", owner=False)
    if not own: return   # no index on this box
    assert all(x.get("path") and x.get("lines") for x in own)
    assert all("path" not in x for x in mem)
    assert not NAMES.search(" ".join(x["excerpt"] + x["title"] for x in mem))

def test_brand_lock_wins():
    from operator_ai import sites
    c, _ = sites.copy_for("vsl", "# Plan\n\nSome text", {}, {"brand": "Northbeam Coaching", "offer": "Client Engine"}, "Northbeam Coaching: Client Engine programme for coaches")
    assert c["brand"] == "Northbeam Coaching"


def test_brief_is_a_copy_brief_not_template_copy():
    from operator_ai import autofunnel as F
    b = F.brief("Brightwell Physio", "Pain-Free Running Plan", "physio", "runners with knee pain", "vsl",
                [{"excerpt": "According to Sarah Jones, lead with the problem."}])
    assert "Brightwell Physio" in b and "Pain-Free Running Plan" in b and "runners with knee pain" in b
    assert "Your programme" not in b and "Sarah" not in b and "Jones" not in b
    assert "Do not write results, testimonials" in b
    w = F.brief("Ledgerly", "Bookkeeping Rescue Workshop", "", "", "webinar", [])
    assert "free live training" in w and "Framework notes" not in w
