"""system-builder, live bugs 2-4 (signed-in check on a0fe00b6, 2 Dec 2026). Offline: fixture search results and transcripts, no network.

2  A live-web answer said "the AI model" where its cited source said "OpenAI": the vendor white-label rules (meant for the product's OWN
   suppliers) rewrote a third-party company in a cited fact. Cited web text now passes them; people-name scrubs are unchanged.
3  A call review's consent note said "Jason Delray" while the recording's speaker label said "Mason Delray". The recording's labels (or a
   pasted transcript's "Name:" labels) now spell every name on the consent record and the review.
4  Web answer sources were plain text. They are markdown links now, and the chat makes bare https links clickable too."""
import re
from pathlib import Path

from operator_ai import agent, agent_web, call_review, whitelabel

ROOT = Path(__file__).resolve().parents[1]


# ------------------------------------------------------------------ 2. third-party names in cited facts
def test_cited_web_text_keeps_openai_through_every_whitelabel_pass():
    raw = "OpenAI released a new model this week, and xAI answered with Grok 5 [1]."
    out = whitelabel.obj({"t": "delta", "text": whitelabel.cited(raw)})["text"]
    assert out.replace(whitelabel.WJ, "") == raw, out
    assert "the AI model" not in out
    j = whitelabel.json_text('{"text": "%s"}' % whitelabel.cited(raw))   # the member JSON middleware pass
    assert "the AI model" not in j and "OpenAI" in j.replace(whitelabel.WJ, "").replace("\\u2060", "")


def test_uncited_product_text_is_still_white_labelled():
    assert "OpenAI" not in whitelabel.text("Rendering failed at OpenAI, try again.")   # the product's own supplier stays hidden


def test_people_names_are_still_scrubbed_in_buyer_workspaces():
    from operator_ai import app as A
    out = A.client_scrub_text(whitelabel.cited("Jeremy Haynes says OpenAI is growing [1]."), prog=False)
    assert "Haynes" not in out and "OpenAI" in out.replace(whitelabel.WJ, "")


class _Turn:
    def __init__(self, text):
        self.user_text, self.text, self.events, self.tid = text, "", [], 1
    def step(self, *a, **k): pass
    def emit(self, ev): self.events.append(ev)
    def say(self, x, **k): self.text += x


def test_live_web_answer_keeps_company_names_and_links_its_sources(monkeypatch):
    from operator_ai import grok_web
    monkeypatch.setattr(grok_web, "enabled", lambda: True)
    monkeypatch.setattr(agent_web.bs, "run_in_thread", lambda fn, *a, **k: {
        "text": "OpenAI announced GPT-5.5 on Monday [1]. Anthropic and Google followed [2].",
        "sources": [{"n": 1, "title": "OpenAI unveils GPT-5.5 (The Verge)", "url": "https://www.theverge.com/ai/openai-gpt-5-5"},
                    {"n": 2, "title": "The AI race [analysis]", "url": "https://example.com/a(b)"}],
        "counts": {"web_search": 2}})
    t = _Turn("what did OpenAI announce this week?")
    agent_web.t_research(t, "s1", {"query": "what did OpenAI announce this week?"}, {"username": "m1"})
    shown = whitelabel.text(t.text).replace(whitelabel.WJ, "")
    assert "OpenAI announced GPT-5.5" in shown and "the AI model" not in shown, shown
    assert "[1] [OpenAI unveils GPT-5.5 (The Verge)](https://www.theverge.com/ai/openai-gpt-5-5)" in shown, shown
    assert "[2] [The AI race analysis](https://example.com/a%28b%29)" in shown, shown
    card = next(e for e in t.events if e.get("kind") == "web")
    assert "OpenAI" in card["items"][0]["title"].replace(whitelabel.WJ, "")


# ------------------------------------------------------------------ 4. clickable links
def test_md_link_shapes_match_the_chat_link_pattern():
    rx = re.compile(r"\[[^\]\n]{1,80}\]\((?:#\/|\/|https:\/\/)[^\s)]*\)")
    for title, url in [("A" * 200, "https://x.com/p"), ("[weird] title", "http://plain.example/a b"), ("", "https://only.url/x")]:
        link = agent_web.md_link(title, url)
        assert rx.fullmatch(link.replace(whitelabel.WJ, "")), link


def test_chat_renders_bare_https_links_as_anchors():
    src = (ROOT / "web" / "src" / "components" / "agent.tsx").read_text(encoding="utf-8")
    i = src.index("export function Inline")
    body = src[i:i + 2200]
    assert "https:\\/\\/[^\\s<>()[\\]" in body and 'target="_blank" rel="noopener noreferrer"' in body


# ------------------------------------------------------------------ 3. names from the recording
def test_planner_misspelling_takes_the_speaker_label_spelling():
    names = call_review.reconcile_parties([{"name": "Jason Delray", "role": "prospect"}, {"name": "Junior", "role": "rep"}], ["Mason Delray", "Junior Mbang"])
    assert [p["name"] for p in names] == ["Mason Delray", "Junior Mbang"] and names[0]["role"] == "prospect"
    assert call_review.aliases(names)["Jason Delray"] == "Mason Delray" and call_review.aliases(names)["Jason"] == "Mason"


def test_unmatched_party_is_dropped_and_every_speaker_is_on_the_record():
    names = call_review.reconcile_parties([{"name": "Someone Else", "role": "party"}], ["Mason Delray", "Ava Stone"])
    assert [p["name"] for p in names] == ["Mason Delray", "Ava Stone"]


def test_no_labels_keeps_the_named_parties():
    ps = [{"name": "A", "role": "rep"}, {"name": "B", "role": "prospect"}]
    assert call_review.reconcile_parties(ps, []) == ps


def test_pasted_transcript_labels_are_read():
    tr = "Mason Delray: Hi, thanks for jumping on.\nAva Stone: Sure.\n[00:01:10] Mason Delray (Host): So what made you book?\nAva Stone: Leads dried up.\nNote: demo"
    assert call_review.transcript_speakers(tr) == ["Mason Delray", "Ava Stone"]
    assert call_review.transcript_speakers("", [{"speaker": "Mason Delray (Fathom)"}, {"speaker": "Speaker 2"}, {"speaker": "Ava"}]) == ["Mason Delray", "Ava"]


def test_review_text_uses_the_recording_spelling():
    al = {"Jason Delray": "Mason Delray", "Jason": "Mason"}
    deep = {"verdict": "Jason Delray let the prospect set the agenda. Jason never asked about budget.", "moments": [{"said": "Thanks Delray, appreciate it"}]}
    out = call_review.fix_names(deep, ["Mason Delray", "Ava Stone"], al)
    assert out["verdict"] == "Mason Delray let the prospect set the agenda. Mason never asked about budget."
    assert out["moments"][0]["said"] == "Thanks Delray, appreciate it"
    assert call_review.fix_names({"x": "Jaxon Delray called"}, ["Mason Delray"])["x"] == "Mason Delray called"


def test_both_review_paths_use_the_speaker_labels():
    src = (ROOT / "operator_ai" / "agent.py").read_text(encoding="utf-8")
    assert src.count("call_review.reconcile_parties(") == 2 and "call_review.transcript_speakers(tr)" in src and "call_review.fix_names(" in src
    assert agent  # imported for the module-level wiring
