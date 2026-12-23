"""Opus master fix v5, P1-6: a shared webinar page answers every question it asks, shows the date the member gave, never calls the business
"B2B", and its /watch link opens. Offline."""
import re
import time

import pytest
from fastapi.testclient import TestClient
from operator_ai import db, sites
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401
from tests.test_chat_media_edits import chat  # noqa: F401

USER = {"username": "owner", "role": "owner", "name": "Owner"}


def _faqs(html): return re.findall(r"<details><summary>(.*?)</summary><p>(.*?)</p></details>", html, re.S)


def _webinar(c, ask="Webinar for busy dads who want to lose 10kg without giving up beer", **k):
    return sites.build("webinar", USER, "# The plan\n\nA free training.", "Webinar", ask=ask, **k)


def test_every_question_on_a_saved_page_has_an_answer(app, net):
    c, _ = owner(app); s = _webinar(c); slug = s["slug"]; m = sites._meta(slug)
    m["copy"]["faq"] = [{"q": "Is it free?", "a": ""}, {"q": "Will there be a replay?", "a": " "}, {"q": "How long is it?", "a": "About an hour."}]   # as saved before this fix
    sites._save_site(sites._dir(slug) / "site.json", m)
    got = _faqs(c.get(f"/s/{slug}/register").text)
    assert len(got) >= 2 and all(q.strip() and a.strip() for q, a in got), got
    assert any("How long" in q for q, _ in got)


def test_new_copy_never_keeps_an_unanswered_question(monkeypatch):
    c = sites.page_copy("webinar", {"brand": "Dad Strong", "faq": [{"q": "Is it free?", "a": None}, {"q": "", "a": "x"}, "junk"]})
    assert len(c["faq"]) == 2 and all(x["q"] and x["a"] for x in c["faq"]) and c["brand"] == "Dad Strong"
    assert sites.page_copy("vsl", {"brand": "Dad Strong"})["faq"] == []


def _thread(*texts):
    tid = db.x("INSERT INTO threads(username,title,created,updated) VALUES(?,?,?,?)", ("owner", "Webinar", time.time(), time.time()))
    for t in texts: db.x("INSERT INTO messages(thread_id,role,text,meta,created) VALUES(?,?,?,?,?)", (tid, "user", t, "{}", time.time()))
    return tid


def test_the_date_given_earlier_in_the_chat_is_on_the_page(chat):
    tid = _thread("I want to run a webinar for busy dads on 14 January at 7pm", "yes, build it")
    w = sites._chat_when(tid)
    assert w and w["picked"] and "14 January" in w["label"]
    s = _webinar(None, ask="yes, build it", thread_id=tid); c = sites._meta(s["slug"])["copy"]
    assert "14 January" in c["when_label"]
    assert "14 January" in sites.render("webinar", "register", c, lambda p: p) and "to be announced" not in sites.render("webinar", "register", c, lambda p: p)


def test_another_date_in_the_chat_is_not_the_webinar_date(chat):
    assert sites._chat_when(_thread("My client's invoice from Acme is overdue, they said they would pay it by 14 January", "build my webinar page")) is None
    assert sites._chat_when(None) is None


@pytest.mark.parametrize("name,yes", [("B2B", True), ("AI", True), ("B2B coaches", True), ("SaaS Founders", True), ("Dad Strong", False), ("B2B Growth Lab", False), ("Acme", False), ("", False)])
def test_a_market_label_is_not_a_business_name(name, yes): assert sites.descriptor(name) is yes


@pytest.mark.parametrize("name,yes", [("B2B", True), ("Online Business Coaching", False), ("The Marketing Agency", False)])
def test_a_saved_page_only_loses_a_bare_label(name, yes): assert sites.descriptor(name, strict=True) is yes


def test_b2b_coaching_brief_never_makes_the_brand_b2b(app, net):
    c, _ = owner(app); s = _webinar(c, ask="Build a webinar for B2B coaching, for B2B coaches who want more calls"); m = sites._meta(s["slug"])
    assert m["copy"]["brand"] and not sites.descriptor(m["copy"]["brand"], strict=True), m["copy"]["brand"]
    m["copy"]["brand"] = "B2B"; sites._save_site(sites._dir(s["slug"]) / "site.json", m)
    h = c.get(f"/s/{s['slug']}/register").text
    assert not re.search(r">\s*B2B\s*<", h)


@pytest.mark.parametrize("page", ["watch", "room"])
def test_a_shared_watch_link_opens(app, net, page):
    c, _ = owner(app); s = _webinar(c)
    r = c.get(f"/s/{s['slug']}/{page}?utm_source=x", follow_redirects=False)
    assert r.status_code in (302, 307) and r.headers["location"].endswith("/register?utm_source=x")
    assert c.get(f"/s/{s['slug']}/{page}").status_code == 200 and c.get(f"/s/{s['slug']}/nonsense").status_code == 404


def test_a_reply_only_gives_links_that_open(app, net):
    c, _ = owner(app); slug = _webinar(c)["slug"]
    out = sites.real_links(f"Here it is: https://mbangai.com/s/{slug}/watch and the thank-you page /s/{slug}/confirm.")
    assert f"/s/{slug}/register" in out and "/watch" not in out and f"/s/{slug}/confirm" in out
    assert sites.real_links("Open /s/0123456789ab/watch") == "Open /s/0123456789ab/watch"


def test_a_market_label_is_never_the_brand_on_a_hosted_page():
    from operator_ai import vslfunnel
    assert vslfunnel._business("B2B") == "" and vslfunnel._business("SaaS B2B") == ""
    assert vslfunnel._business("Northline Studio") == "Northline Studio" and vslfunnel._business("B2B Growth Partners") == "B2B Growth Partners"
