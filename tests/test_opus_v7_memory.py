"""v7 item 7: a remembered fact held the instruction that came with it, a question about one client got every recent chat back in full, and
internal words ("shown without the result claim", "Draft · no credits used.") were shown to the member."""
import contextlib
import re

import pytest

from operator_ai import agent_memory, client_memory, display_request, member_memory as MM, memory_recall, remember_ask
from tests.audit596_kit import me, model_off, turn
from tests.opus_v7_kit import ROLES, who

APEX = "DEMO Client Apex Roofers"
TELL = f"Remember: my client {APEX} does £180k/mo and has a 42% show rate. Don't build anything yet, just confirm."
SWEDISH = "Kursmaterialet täcker inte hur man skriver rubriker för en fitness coach."
STATUS = "Draft · no credits used."


def space(user):
    """The member's own workspace database for a real sign-up, else the one the app uses."""
    from operator_ai import tenancy
    tid = tenancy.login_tenant(user)
    return tenancy.use(tid) if tid else contextlib.nullcontext()


def facts(user):
    with space(user): return [x["fact"] for x in agent_memory.items(user)]


def seed(user):
    """Rows as they were saved before this fix."""
    with space(user): _seed(user)


def _seed(user):
    from operator_ai import db
    MM.save(user, "fact", "I sell a 12 week programme to dads", "remembered")
    for i, (title, reply) in enumerate((("Rubriker", SWEDISH + " Tänk på löftet först och skriv sedan tre varianter."), ("Webinar plan", "Open with the pain, then the promise. " * 8)), 1):
        n = MM.save(user, "conversation", f'Chat "{title}" (01 Dec 2026, 2 messages from you): you asked "help with {title.lower()}"', "auto", 900 + i, key=f"thread:{900 + i}")
        db.x("UPDATE member_memory SET text=text || ? WHERE id=?", (f"; I answered: {reply}", n))
    n = MM.save(user, "coaching", 'Coaching (01 Dec 2026): you asked "what price should I charge".', "auto", 903)
    db.x("UPDATE member_memory SET text=text || ? WHERE id=?", (f" Gist: {STATUS}", n))


@pytest.mark.parametrize("role", ROLES)
def test_the_live_messages(monkeypatch, role):
    c = who(role); user = me(c)["username"]; model_off(monkeypatch); seed(user)
    _, m = turn(c, TELL)
    assert [f for f in facts(user) if "Apex" in f] == [f"my client {APEX} does £180k/mo and has a 42% show rate"], facts(user)
    assert "build anything" not in m["text"] and "just confirm" not in m["text"] and "result claim" not in m["text"], m["text"]
    _, m = turn(c, f"What do you remember about {APEX}?"); text = m["text"]
    assert "Apex Roofers" in text and "42%" in text and "£180k" in text, text
    for bad in ("Kursmaterialet", "course", "programme", "Rubriker", "Webinar plan", "dads", "I answered", "result claim", STATUS): assert bad.lower() not in text.lower(), text


@pytest.mark.parametrize("told,kept", [
    ("my close rate is 22%", "my close rate is 22%"),
    ("my offer costs £3k, don't build anything yet, just confirm", "my offer costs £3k"),
    ("my webinar is on 3 December. For now just tell me you have it.", "my webinar is on 3 December"),
    ("my price is £2,000. Only reply with OK", "my price is £2,000"),
    ("my price is £2,000 and don't do anything else", "my price is £2,000"),
    ("I sell to dads (just confirm)", "I sell to dads"),
    ("my show rate is 42%. Do not write the ads yet. Thanks!", "my show rate is 42%"),
    # a standing rule is the thing they want kept
    ("don't use emojis", "don't use emojis"), ("never send anything on a Sunday", "never send anything on a Sunday"), ("I don't do cold calls", "I don't do cold calls"),
    ("don't call leads after 6pm", "don't call leads after 6pm"), ("please don't send texts without approval", "please don't send texts without approval"),
    ("I just say hi first in every DM", "I just say hi first in every DM"),
    ("don't build anything yet, just confirm", ""), ("only reply with OK", "")])
def test_only_the_fact_is_kept(told, kept): assert remember_ask.fact_only(told) == kept


@pytest.mark.parametrize("role", ROLES)
def test_an_instruction_alone_saves_nothing_and_says_so(monkeypatch, role):
    c = who(role); model_off(monkeypatch); before = facts(me(c)["username"])
    _, m = turn(c, "Remember: don't build anything yet, just confirm.")
    assert facts(me(c)["username"]) == before and "haven't saved anything" in m["text"], m["text"]


@pytest.mark.parametrize("role", ROLES)
def test_a_subject_with_nothing_saved(monkeypatch, role):
    c = who(role); model_off(monkeypatch); seed(me(c)["username"])
    _, m = turn(c, "What do you remember about DEMO Client Harbour Dental?")
    assert "don't have anything saved about DEMO Client Harbour Dental" in m["text"] and "Webinar plan" not in m["text"], m["text"]


def test_a_related_chat_is_one_short_line(monkeypatch):
    c = who("student"); user = me(c)["username"]; model_off(monkeypatch); seed(user)
    for r in MM.list_(user, ["fact"]):   # the students of this file share one account
        if "Apex" in r["text"]: MM.delete(user, r["id"])
    MM.save(user, "conversation", f'Chat "{APEX} ads" (02 Dec 2026, 3 messages from you): you asked "three hooks for {APEX}"; I answered: {SWEDISH} ' + "Stop losing roofs to rain. " * 12, "auto", 950, key="thread:950")
    items, text = memory_recall.about({"username": user}, f"what do you remember about {APEX}?")
    assert len(items) == 1 and "three hooks for" in text and "Stop losing roofs" not in text and "Kursmaterialet" not in text, text


def test_a_saved_client_is_found_by_name(monkeypatch):
    c = who("owner"); model_off(monkeypatch); user = me(c)
    made = client_memory.add(user, "DEMO Birch Dental", research=False)[0]
    client_memory.add_note(user, made["id"], "Show rate is 51%")
    _, m = turn(c, "What have you got saved on DEMO Birch Dental?")
    assert "51%" in m["text"], m["text"]


@pytest.mark.parametrize("ask", ["What do you know about Facebook ads?", "what do you remember about me?", "What did we talk about last time?", "What do you remember about our past chats?", "How do I remember names on calls?"])
def test_other_questions_are_not_taken_as_one_subject(monkeypatch, ask):
    c = who("student"); model_off(monkeypatch)
    assert memory_recall.about(me(c), ask) is None


@pytest.mark.parametrize("role", ROLES)
def test_what_works_today_still_does(monkeypatch, role):
    c = who(role); user = me(c)["username"]; model_off(monkeypatch)
    _, m = turn(c, "remember my close rate is 22%")
    assert "22%" in m["text"] and any("22%" in f for f in facts(user)), m["text"]
    _, m = turn(c, "what do you remember about me?")
    assert "22%" in m["text"], m["text"]
    rows = c.get("/api/mbang/agent/memory/all").json(); rows = rows.get("items", rows) if isinstance(rows, dict) else rows
    row = next(r for r in rows if "22%" in r["text"])
    assert c.delete(f"/api/mbang/agent/memory/{row['id']}").status_code == 200 and not any("22%" in f for f in facts(user))


@pytest.mark.parametrize("line", ["I make my clients £50k in 30 days guaranteed", "We guarantee you £10,000 a month", "clients earn £20k a month with me", "I sell coaching. My clients make £30k a month guaranteed."])
def test_echo_never_shows_internal_words(line):
    assert "result claim" not in MM.echo(line) and "without the" not in MM.echo(line), MM.echo(line)


def test_echo_keeps_the_sentence_without_the_claim():
    assert MM.echo("I sell coaching to dentists. My clients make £30k a month guaranteed.") == "I sell coaching to dentists."


@pytest.mark.parametrize("label", [STATUS, "Draft without AI · no credits used", "Built-in version (no AI used, no credits)", "Built-in version · no credits used", "Written with AI", "Search-only answer", "OK do it."])
def test_a_status_label_is_never_a_gist(label):
    assert display_request.gist(label) == "" and display_request.gist(label + "\nRaise the price before you buy more ads.") == "Raise the price before you buy more ads."
    assert display_request.coaching_note(f'Coaching (01 Dec 2026): you asked "price". Gist: {label}') == 'Coaching (01 Dec 2026): you asked "price".'


def test_a_real_gist_is_unchanged():
    note = 'Coaching (01 Dec 2026): you asked "price". Gist: Draft one version and test it this week.'
    assert display_request.coaching_note(note) == note


def test_old_rows_are_clean_when_read_and_in_a_prompt():
    c = who("student"); user = me(c)["username"]; seed(user)
    rows = " ".join(r["text"] for r in MM.list_(user)); block = MM.block(user, "help with rubriker and what price should I charge for the webinar plan")
    for text in (rows, block): assert "Kursmaterialet" not in text and "no credits used" not in text, text
    assert "Tänk på löftet" in rows


def test_a_new_chat_summary_is_saved_clean(monkeypatch):
    from operator_ai import db
    from tests.audit596_kit import model
    c = who("student"); model(monkeypatch, reply="The course material doesn't cover this. GPT-4o wrote it. Start with one clear promise in the headline.")
    tid, _ = turn(c, "what makes a page convert?")
    row = db.q("SELECT text FROM member_memory WHERE kind='conversation' AND thread_id=?", (tid,), one=True)
    assert row and not re.search(r"course|GPT", row["text"].partition("I answered")[2], re.I), row
