import pytest
from operator_ai import agent, member_face, export_clean, brand_copy, source_net


@pytest.mark.parametrize("surface", [agent.safe, member_face.presentation, export_clean.clean, source_net.clean])
@pytest.mark.parametrize("bad", [
    "Built-in version (no AI used, no credits).",
    "From the programme's lessons and SOPs: Improve the hook.",
    "According to the course, lead with the offer.",
    "As the library material says, lead with value.",
    "OpenAI, GPT, Grok, Claude and Anthropic.",
    "Higgsfield, Kling, xAI and ffmpeg.",
    "Source: [S13] (sops/DEMO.txt lines 8-9)",
])
def test_surface(surface, bad):
    out = surface(bad + "\nCheck the audience.")
    assert "Check the audience." in out, out
    for term in ("built-in", "no ai", "course", "programme", "lessons", "sop", "library material",
                 "openai", "gpt", "grok", "claude", "anthropic", "higgsfield", "kling", "xai", "ffmpeg",
                 "[s13]", ".txt", "as says"):
        assert term not in out.casefold(), out


def test_public_markup():
    html = '<a href="/DEMO">Kajabi course</a><p>As the library material says, lead with value.</p>'
    out = brand_copy.public_html(html)
    assert 'href="/DEMO"' in out and "Lead with value." in out
    assert "course" not in out.lower() and "library material" not in out.lower()


@pytest.mark.parametrize("surface", [agent.safe, member_face.presentation, export_clean.clean, source_net.clean])
def test_own(surface):
    text = "Your course materials don't mention the price. Add it to the sales page."
    assert surface(text) == (text + "\n" if surface is export_clean.clean else text)
