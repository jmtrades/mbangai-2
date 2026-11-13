"""Fix prompt 13 Nov, P1 coach: a citation quote is a verbatim excerpt of its source (never a span of the generated answer); a figure
nobody gave us is labelled; an answer with no valid citation carries a visible "General advice" label in the text AND the payload;
one member's facts never reach another member's coach. Offline: no real provider call."""
import httpx
from operator_ai import attribution as at, llm, retrieval, settings, tenancy
from operator_ai.agents import coach
from tests import _spend_fixture as SF
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_v2 import client

LESSON = ("Before you spend on ads, fix the show-up rate. Send a reminder the night before and one an hour before. "
          "Give people a reason to turn up live, like a bonus only for those who attend.")
MODEL_SENTENCE = "Aim for £3-5 cost per registration on cold traffic."


def test_quote_is_verbatim_from_the_source_never_the_answer():
    answer = MODEL_SENTENCE + " Send reminders so people turn up [S1]."
    c = at.member_cite({"ref": "S1", "title": "Q&A Call", "kind": "lesson", "_origin": "programme"}, answer, source_text=LESSON)
    q = str(c.get("quote") or "").rstrip("…")
    assert q and at.quote_in_source(q, LESSON) and c.get("quote_verified")
    assert "£3-5" not in q and MODEL_SENTENCE not in str(c)                      # the model's own sentence is never shown as the lesson
    assert not at.quote_in_source(MODEL_SENTENCE, LESSON) and not at.quote_in_source("That's the frame.", LESSON)
    c2 = at.member_cite({"ref": "S1", "title": "Webinars SOP", "kind": "SOP", "_origin": "programme"}, "That's the frame [S1].", source_text="")
    assert "That's the frame" not in str(c2.get("quote") or "")                  # no source text: no quote, rather than the answer's words


def test_unsourced_figures_are_found_and_sourced_ones_are_not():
    ans = "Aim for 25% close, 40% show and 210 registrations at £3–5 CPR. Charge £2,400 for the programme."
    figs = coach.unsourced_figures(ans, [LESSON], known="Our price is £2,400. Show-up is 40% today.")
    assert any("25%" in f for f in figs) and any("210" in f for f in figs) and any("3" in f and "£" in f for f in figs)
    assert not any("2,400" in f for f in figs) and not any(f.startswith("40%") for f in figs)   # the member's own numbers stand


def test_answer_without_valid_citations_is_labelled_general_advice(tmp_path, monkeypatch):
    client("owner")
    SF.setup(tmp_path, monkeypatch); SF.llm_reachable(monkeypatch); monkeypatch.setitem(llm._sup, "at", 0.0); SF.verified_supplier(monkeypatch)
    sent = []
    monkeypatch.setattr(llm.httpx, "post", lambda url, json=None, **k: sent.append(1) or httpx.Response(500, request=httpx.Request("POST", url)))
    monkeypatch.setattr(retrieval, "recall", lambda *a, **k: (_ for _ in ()).throw(RuntimeError("no index")))
    out = coach.run("My webinar show-up rate is 22%. What should I fix first to get it above 40%?", student="owner")
    assert out["answer"].strip() and not out.get("citations")
    assert out["general_advice"] is True and out["label"] == coach.GENERAL_LABEL and out["provenance"] == "general"
    assert coach.GENERAL_NOTE in out["answer"] or out["answer"].lstrip().startswith((coach.BP_LABEL, coach.CLIENT_BP_LABEL))


def test_northstar_never_gets_fitlife_facts(app, net):
    _, fit = owner(app); _, north = owner(app)
    with tenancy.use(fit):
        settings.put("business", {"name": "FitLife", "offer": "12-week body-recomp coaching for busy dads", "price": "£997"})
    with tenancy.use(north):
        settings.put("business", {"name": "Northstar", "offer": "product leadership coaching for senior engineers", "price": "£2,400"})
    with tenancy.use(north): nb = coach._client_business()
    with tenancy.use(fit): fb = coach._client_business()
    assert "engineers" in nb and "£2,400" in nb and "product leadership" in nb
    assert "FitLife" not in nb and "body-recomp" not in nb.lower() and "£997" not in nb
    assert "FitLife" in fb and "Northstar" not in fb
    assert net.calls == []
