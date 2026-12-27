import pytest
from operator_ai import agent, intent_gate as gate, voice_agent as va, llm
from tests.test_ah_whole_reply import provider, Stream  # noqa: F401


@pytest.mark.parametrize("q", [
    "Do not create an ad, tell me what is weak.",
    "Don't make an offer sheet, just advise.",
    "No need to generate the images.",
    "Please don’t build the webinar.",
    "Could you avoid building the landing page?",
    "Without making a deck, tell me how it should start.",
    "I do not want a page created.",
    "Give me only a single ad headline.",
    "Write a 2-sentence cold opener.",
    "Compare our two offers.",
    "Rewrite the following: Book my call.",
    "Ne crée pas de page, donne-moi ton avis.",
    "No crees anuncios, solo dame sugerencias.",
    "لا تنشئ إعلانا، أريد نصيحة فقط",
])
def test_advice(q):
    assert gate.inline(q)


@pytest.mark.parametrize("q", ["Build a sales page.", "Review my call recording.", "Show my pipeline",
                               "Show my approvals queue", "Write a full ad pack including five headlines."])
def test_legit(q):
    assert not gate.inline(q)


@pytest.mark.parametrize("q", ["later", "one moment", "earlier?", "can't do the first", "neither", "one more thing",
                               "is the second free?", "first unless it rains", "two hours later", "first or maybe second"])
def test_indecisive(q):
    assert va._pick([{"label":"Monday"},{"label":"Tuesday"}], q) is None


@pytest.mark.parametrize("q", ["Please stop", "Take me off the list please", "unsubscribe me", "Déjà dit, ne m’appelez plus",
                               "No me contactes más", "Retírame de tu lista", "Do not call", "No more calls please",
                               "Stop sending messages", "Please remove my number"])
def test_leave(q):
    assert va.STOP_RX.search(q)


@pytest.mark.parametrize("ending", ["read_error", "silent"])
def test_stream_cut(monkeypatch, provider, ending):
    sent, answers = provider
    answers.append((["DEMO next steps are"], None))
    original = Stream.iter_lines
    def lines(self):
        yield next(original(self))
        if ending == "read_error": raise llm.httpx.ReadError("DEMO")
    monkeypatch.setattr(Stream, "iter_lines", lines)
    assert "".join(llm.stream("DEMO", "DEMO")) == "DEMO next steps are"
    assert llm.interrupted() and len(sent) == 1


def test_short_subjects(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: False)
    out = gate.respond("Write 3 subject lines for a webinar invitation", None)
    assert len(out.splitlines()) == 3 and len(out) > 120 and "webinar" in out.lower()


def test_negated_claim():
    assert not agent._claim_guard("Write an ad, do not guarantee results.", False)


@pytest.mark.parametrize("text", [
    "12 calls, 3 closes, is that 125%?",
    "12 calls, 3 closes, is that 0.25%?",
])
def test_wrong_percentage(text):
    from operator_ai.intent_gate import diagnostic
    result = diagnostic(text)
    assert "25%" in result and not result.startswith("Yes")


@pytest.mark.parametrize("text", ["Write one short ad for DEMO", "Give me a single ad for my business", "Draft a 2-sentence cold opener", "Give me a two line bio for Instagram"])
def test_small_format(text):
    from operator_ai.intent_gate import classify
    assert classify(text) == "small_copy_ask"
