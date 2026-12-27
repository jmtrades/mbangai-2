import re
import pytest
from operator_ai import source_net, member_face, agent

LEAK = re.compile(r"\b(?:cited|Haynes|GHL|Kling|OpenAI|ffmpeg|course playbook|Higgsfield|GPT|xAI|Claude|Anthropic|Grok)\b", re.I)


@pytest.mark.parametrize("copy", ["Start now.", "Börja nu.", "Jetzt starten.", "Empieza ahora.",
                                  "Commencez ici.", "Comece agora."])
@pytest.mark.parametrize("note", ["_From the lessons: Offer design._", "_From the model: draft._",
                                  "_General best practice._", "_From the lessons: Jeremy Haynes, GHL._"])
def test_pipeline(copy, note):
    raw = copy + note + copy
    for fn in (source_net.clean, member_face.presentation, agent.safe):
        out = fn(raw)
        assert out == copy + " " + copy
        assert not LEAK.search(out) and not re.search(r"[.!?][A-Z]|''|\"\"", out)
        assert fn(out) == out


@pytest.mark.parametrize("value", ["My DEMO goal is £12k a month.", "90-Day 15-New-Patients Guarantee",
                                   "My programme has 12 lessons.", "Total £300.00, sales £750.00."])
def test_protected(value):
    assert source_net.clean(value, value) == value


@pytest.mark.parametrize("attribution", ["Cited: course playbook.", "Source: Jeremy Haynes.",
                                         "Source: OpenAI GPT, xAI Grok, Claude, Anthropic, Kling, Higgsfield, ffmpeg."])
def test_credit(attribution):
    out = source_net.clean("Keep this.\n" + attribution + "\nAnd this.")
    assert "Keep this." in out and "And this." in out and not LEAK.search(out)
    assert source_net.clean(out) == out


@pytest.mark.parametrize("source,body", [
    ("Sources: [S11] Module 2", "Keep the price at £12k."),
    ("Källor: [S11] OpenAI", "Behåll priset på £12k."),
    ("Quellen: [S11] Claude", "Behalte den Preis von £12k."),
    ("Fuentes: [S11] GPT", "Mantén el precio de £12k."),
    ("Références: [S11] Grok", "Gardez le prix de £12k."),
    ("Fontes: [S11] xAI", "Mantenha o preço de £12k."),
])
def test_source_section(source, body):
    from operator_ai import export_clean
    for fn in (source_net.clean, member_face.presentation, agent.safe, export_clean.clean):
        rendered = fn(body + "\n" + source)
        assert rendered.strip() == body, fn.__name__
        assert fn(rendered) == rendered


def test_public_link():
    url = "https://example.invalid/DEMO"
    assert url in source_net.clean("Sources: " + url)
