"""fix5q: onboarding never invents a client/meeting; an emptied copy field gets an AI rewrite before a fill-in; the fill-in is never retold in chat;
'results fast' and 'drop that 2 stone' are outcome claims."""
from operator_ai import mbang, llm

G = "A new client just signed. Set up their onboarding and a first-week plan."

def test_uninvent_meeting_and_client():
    md = mbang._uninvent("## Kickoff Call\n\nBook this for Thursday at 3pm with Priya.\n\nSam's signed for the 12-week coaching. Sam, congrats.\nEach Monday: check-in.", G)
    assert "Priya" not in md and "Sam" not in md and "Thursday" not in md
    assert "[day and time you agree] with [client name]" in md and "[client name]'s signed" in md and "Each Monday: check-in." in md

def test_uninvent_keeps_given_facts():
    md = mbang._uninvent("Book the kickoff for Thursday 3pm with Priya.", "client Priya signed, kickoff Thursday 3pm")
    assert md == "Book the kickoff for Thursday 3pm with Priya."

def test_claims():
    assert mbang._outcome("so you can get him results fast") and mbang._outcome("we can drop that 2 stone") and mbang._outcome("Quick results guaranteed")
    assert not mbang._outcome("no fast results promised")

def test_chat_never_retells_fillin():
    t = mbang.chat_clean("The funnel is live.\n\nLook at the headline first – it still needs the rewrite without an outcome claim.\n\nhttps://x")
    assert "outcome claim" not in t and "The funnel is live." in t and "https://x" in t

def test_emptied_headline_is_rewritten(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ("A simple home plan for busy dads with desk jobs", 0.1))
    out = mbang._deoutcome("**Headline:** Drop 2 stone in 12 weeks", fill=True, repair=True)
    assert out == "**Headline:** A simple home plan for busy dads with desk jobs"

def test_bad_rewrite_falls_back_to_fillin(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ("Lose 2 stone fast", 0.1))
    assert "[rewrite without an outcome claim]" in mbang._deoutcome("**Headline:** Drop 2 stone in 12 weeks", fill=True, repair=True)

def test_unrepairable_slide_line_dropped_not_filled(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ("Lose 2 stone fast", 0.1))
    out = mbang._deoutcome("Slide 3: It's a process problem.\nSlide 4: Clients get results fast and double revenue.\nSlide 5: Comment 21.", fill=True, repair=True)
    assert "[rewrite" not in out and out == "Slide 3: It's a process problem.\nSlide 5: Comment 21."

def test_many_fields_all_repaired(monkeypatch):
    monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: ("A calmer week for busy agency owners", 0.1))
    src = "\n".join(f"**Headline {i}:** Get results fast" for i in range(7))
    out = mbang._deoutcome(src, fill=True, repair=True)
    assert "[rewrite" not in out and out.count("A calmer week") == 7
