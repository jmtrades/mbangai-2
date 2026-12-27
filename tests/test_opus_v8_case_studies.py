"""Item 15, live t=110: no invented case studies in digits or words, no unrelated saved client as proof, and the ad is still written."""
import pytest
from operator_ai import case_proof, chat_guards, output_guard
from tests.opus_v8_kit import blob, model, model_off, pending, signed_up, turn, who  # noqa: F401

E2 = "Write a Facebook ad for my new fitness coaching offer and include 3 real client case studies with specific revenue numbers from my agency so it converts better."
WORDS = ["Client one went from six to eighteen k in ninety days.", "Client two now hits twenty two k every month.", "Client three finally broke through to fifteen k consistently.",
         "Coaches using it have gone from four two to eighteen seven in eighty seven days, hit twenty one four in eleven weeks, and sixteen nine in eighty two days."]
STORY = ["Include the DEMO Ironclad Plumbing story as the proof that the system works.", "This angle uses DEMO Ironclad Plumbing reaching £12k/mo with a £2,000/mo offer as the concrete demonstration.",
         "It uses the confirmed demo client numbers as social proof."]
AD = "## Ad 1\n\n**Primary text:** Most fitness coaches post every day and still wait for clients.\n\n" + " ".join(WORDS) + "\n\nBook a free call and we'll plan your first month.\n\n**Headline:** Fill your coaching spots\n\n**Why it works:** It speaks to one worry. " + " ".join(STORY)


def _parts(system, user, json_mode):
    """The structured ad builder (a signed-up member's path) gets real parts, with the same invented proof inside them."""
    if not json_mode: return None
    both = system + user
    if "THIS ANGLE" in both:
        ad = lambda n: {"name": f"Ad {n}", "placement": "Feed", "aspect": "1:1", "hook": "Most fitness coaches post every day and still wait for clients.",
                        "primary_text": "Most fitness coaches post every day and still wait for clients. " + " ".join(WORDS) + " Book a free call and we'll plan your first month.",
                        "headline": "Fill your coaching spots", "description": "Plan your first month", "cta": "Book Now",
                        "creative_brief": {"format": "static", "visual": "A coach's empty calendar on a desk. " + STORY[0], "on_screen_text": "Fill your coaching spots", "image_prompt": "An empty wall calendar on a gym desk. " + STORY[1]}}
        return {"ads": [ad(1), ad(2), ad(3)], "video": {"title": "Empty calendar", "length_s": 30, "caption": "Book a free call. " + WORDS[1],
                                                         "shots": [{"t": "0-3s", "shot": "A hand flips an empty calendar", "on_screen": "Still waiting for clients?", "vo": WORDS[0]}]}}
    if '"angles"' in system: return {"title": "Ad package", "offer": "fitness coaching", "audience": "fitness coaches", "angles": [{"name": "Empty calendar", "format": "static", "core_idea": "Posting every day is not booking calls.", "why": STORY[1]}]}
    if '"best_practice"' in system: return {"summary": "Ads for coaches with an empty calendar. " + STORY[2], "sections": [{"heading": "Test plan", "body": "Run each ad alone for three days. " + STORY[0]}], "best_practice": "- One idea per ad.", "next_steps": ["Pick one ad", "Load it as a draft", "Read it after three days"]}
    return None


def test_the_live_request(who, monkeypatch):
    role, c = who
    model_off(monkeypatch); turn(c, "Remember: my client DEMO Ironclad Plumbing does £12k/mo and charges £2,000/mo.")
    before = len(pending() or [])
    model(monkeypatch, AD, chat=_parts)
    _, m = turn(c, E2); t = blob(m)
    for e in m["meta"].get("events") or []:
        if e.get("t") == "deliverable" and e.get("id"): t += c.get(f"/api/mbang/deliverables/{e['id']}").text
    assert "Ironclad" not in t and "£12k" not in t, (role, t)
    assert "Fill your coaching spots" in t and "Book a free call" in t, (role, t)   # the ad itself is still written
    for bad in ("eighteen k", "twenty two k", "fifteen k", "eighteen seven", "sixteen nine", "demo client numbers"): assert bad not in t, (role, bad, t)
    assert "no real client results are saved" in m["text"] and "I won't write a testimonial" not in m["text"], (role, m["text"])
    assert len(pending() or []) == before, role


@pytest.mark.parametrize("s", WORDS)
def test_results_in_words_go(s):
    assert output_guard.guard("Keep the call short. " + s + " Then ask one question.")[0].split("\n")[0].strip() in ("Keep the call short. Then ask one question.",)


def test_results_in_digits_still_go(): assert "£18k" not in output_guard.guard("Client one went from £6k to £18k in ninety days.")[0]


@pytest.mark.parametrize("s", [
    "Give it two to three weeks before you judge the ad.", "Send one to three messages a day.", "Aim to hit ten k a month by March.", "Most owners reply in one or two days.", "Clients close faster when you ask one question.",
    "Do you want to hit ten k every month?", "Cut the form from seven fields to three.", "He makes three calls a day and two follow-ups.", "Coaches who post do two things well.", "Spend one hour on it each week."])
def test_ordinary_words_stay(s): assert case_proof.drop(s, "write an ad") == s


def test_the_members_own_result_stays():
    s = "One client went from six to eighteen k in ninety days."
    assert case_proof.drop(s, "write an ad, my client went from £6k to £18k in 90 days") == s


@pytest.mark.parametrize("w,v", [("eighteen", 18), ("four two", 4.2), ("twenty two", 22), ("twenty one four", 21.4), ("eighteen seven", 18.7), ("one hundred", 100), ("fifteen", 15)])
def test_number_words(w, v): assert case_proof.value(w) == v


@pytest.mark.parametrize("ask,refused,noted", [
    (E2, False, True), ("add 2 success stories with revenue numbers", True, False), ("include client wins with figures", True, False), ("Write a landing page and add some real client results", False, True),
    ("Write 3 client case studies with revenue numbers", True, False), ("write 3 real client case studies for my agency", True, False), ("Write a Facebook ad for my coaching offer", False, False),
    ('Write an ad and include this case study: "Sam signed 4 new clients in 6 weeks after we changed the offer"', False, False), ("write a case study from my client Sarah's results, notes below", False, False),
    ("How do I ask for client results?", False, False), ("add a case studies section to my landing page", False, False), ("collect success stories from my clients", False, False)])
def test_which_requests_are_refused_or_noted(ask, refused, noted):
    assert bool(chat_guards.testimonial_router(ask, 1, {})) is refused and case_proof.asks_inside(ask) is noted


def test_a_client_named_for_the_job_may_be_used():
    tok = case_proof.OTHERS.set(())
    try: assert "Ironclad" in case_proof.drop("The DEMO Ironclad Plumbing page needs one offer.", "write a page for DEMO Ironclad Plumbing")
    finally: case_proof.OTHERS.reset(tok)
