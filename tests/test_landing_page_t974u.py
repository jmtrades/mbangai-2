"""t974u (Junior, 6 Dec 2026): "when it's asked to build a landing page it just gives the copy, doesn't put it on a html or the full thing".

Live repro on e13a1de5: in a paying workspace 'build me a landing page for my coaching offer', 'make a landing page', 'create an opt-in
page' and 'build a sales page' all got the VSL-funnel intake card ("Let's build your VSL funnel"); 'landing page for my dog grooming
business' went to the copywriter and came back as a markdown copy document only, no page, no preview, no download.

Now every one of those asks is a page build (site_ask.page_kind -> the site_build tool): quoted first in a paying workspace, then real,
complete, designed, mobile-first HTML pages on the member's own /s/<slug>/ link, a private preview only the owner can open, a chat card with
the preview, a download pack, a saved deliverable, and chat edits ('change the headline to ...'). Over HTTP, model off."""
import contextlib, io, json, re, zipfile
import pytest
from operator_ai import db
from tests.audit596_kit import anon, cards, client, model_off, turn

ASKS = {"build me a landing page for my coaching offer": "landing", "make a landing page": "landing", "create an opt-in page": "optin",
        "build a sales page": "sales", "landing page for my dog grooming business": "landing",
        "Can you build me a landing page for my yoga studio": "landing", "I need an opt-in page for my free guide": "optin",
        "sales page for my 12-week coaching programme": "sales", "Make me a funnel page for my bootcamp": "landing",
        "design a squeeze page": "optin", "a landing page for Acme Fitness, 12-week programme for busy dads": "landing",
        "build me a landing page and a booking page": "landing", "put together a lead magnet page for my checklist": "optin"}
NOT_BUILDS = ["how do I build a landing page?", "what should a sales page include?", "review my landing page", "rewrite my sales page headline",
              "write the copy for my sales page", "just the copy for my landing page please", "make 3 facebook ads for my landing page",
              "my landing page conversion rate is 2%, what should I fix?", "change the headline on my landing page to Get fit fast",
              "build me a VSL funnel", "build my webinar registration page", "publish my landing page", "give me 5 headline ideas for my landing page",
              "write my sales page", "yes", "landing pages are boring", "make a landing page in a word doc"]
BANNED = re.compile(r"\b(?:grok|xai|openai|chat ?gpt|gpt-?\d|claude|anthropic|gemini|llama|mistral|lesson \d+|module \d+|SOP[- ]?\d+|\[S\d+\]|haynes|"
                    r"testimonial|guarantee\w*|money[- ]back|risk[- ]free|\d+\s?%|six[- ]figure|\$\d|£\d|€\d)", re.I)
PROFILE = {"business_name": "Acme Coaching (TEST)", "offer": "12-week coaching programme", "niche": "busy dads", "avatar": "busy dads"}


@pytest.fixture(autouse=True)
def _gates(monkeypatch):
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)   # drafts are private: the real gate
    model_off(monkeypatch)
    from operator_ai import usage, member_context
    monkeypatch.setattr(usage, "billed", lambda *a, **k: contextlib.nullcontext())
    monkeypatch.setattr(member_context, "profile", lambda u: dict(PROFILE))
    yield
    from operator_ai import agent
    with agent._BL:
        for k in [k for k, t in agent._BUS.items() if t.done]: agent._BUS.pop(k, None)


def _paying(monkeypatch, on):
    from operator_ai import agent
    monkeypatch.setattr(agent, "_paying", lambda: on)


def _slug(text):
    m = re.search(r"/s/([0-9a-f]{12})/", text or "")
    return m.group(1) if m else None


def _meta(slug):
    from operator_ai import sites
    with db.use(db.DB): return sites._meta(slug)


def assert_complete_page(html, first="landing"):
    h = html.lower()
    assert h.lstrip().startswith("<!doctype html>"), html[:80]
    assert "<html" in h and "<head>" in h and "</head>" in h and "<body" in h and "</html>" in h
    assert re.search(r'<meta name="viewport" content="width=device-width', h), "not mobile ready"
    assert "<title>" in h and "<style" in h and "@media" in h, "no styles / no responsive rules"
    assert h.count("<section") >= (1 if first == "optin" else 3), h.count("<section")
    assert re.search(r"<h1[^>]*>.+?</h1>", html, re.S), "no headline"
    assert re.search(r'class="btn"[^>]*>|<button', html), "no call to action"
    if first == "optin": assert 'type="email"' in h and "<form" in h
    text = re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script)[^>]*>.*?</\1>", " ", html))
    hit = BANNED.search(text)
    assert not hit, ("banned in page", hit.group(0), text[max(0, hit.start() - 80):hit.end() + 80])
    assert "Your Main Service" not in text and "Lorem" not in text and "{{" not in text
    assert not re.search(r"\bSOPs?\b|Sources \(owner view\)|Template fallback|AI unavailable|built by MBang AI on the programme", text), \
        re.search(r"\bSOPs?\b|Sources \(owner view\)|Template fallback|AI unavailable|built by MBang AI on the programme", text).group(0)


def test_page_kind_routes_every_phrasing():
    from operator_ai import site_ask as S
    for text, k in ASKS.items(): assert S.page_kind(text) == k and S.kind(text) == k, (text, S.page_kind(text))
    for text in NOT_BUILDS: assert S.kind(text) is None, (text, S.kind(text))
    assert S.kind("Build me a website for Acme Fitness") == "website" and S.kind("make me a booking page") == "booking"   # unchanged


@pytest.mark.parametrize("paying", [True, False])
@pytest.mark.parametrize("text", list(ASKS))
def test_each_ask_ends_in_a_real_html_page(monkeypatch, text, paying):
    _paying(monkeypatch, paying)
    o = client("owner")
    tid, m = turn(o, text)
    assert not cards(m, "vsl_intake"), "a landing page ask must not open the VSL funnel intake"
    if paying:
        assert "credits" in m["text"] and not _slug(m["text"]), m["text"][:300]   # quoted first, nothing built or charged yet
        tid, m = turn(o, "yes", tid)
    slug = _slug(m["text"]); assert slug, m["text"][:400]
    assert re.search(r"\[Open the preview\]\((?:https?://[^)]*)?/s/[0-9a-f]{12}/[\w-]+\)", m["text"]), m["text"][:400]
    assert re.search(r"\[download the pages\]\((?:https?://[^)]*)?/api/assistant/sites/[0-9a-f]{12}/zip\)", m["text"]), m["text"][-300:]
    sc = cards(m, "site"); assert sc and sc[0]["site"]["slug"] == slug and sc[0]["site"]["pages"]
    hit = BANNED.search(m["text"]); assert not hit, hit.group(0)
    meta = _meta(slug); k = ASKS[text]
    assert meta["pages"][0] == ("optin" if k == "optin" else "watch") and not (meta["copy"].get("video")), meta["pages"]
    assert not meta.get("published"), "a build is a draft until the owner publishes it"
    for p in sc[0]["site"]["pages"]:   # every page is a complete, designed, mobile-first HTML document
        r = o.get(p["url"]); assert r.status_code == 200, (p, r.status_code)
        if p["key"] in ("optin", "watch"): assert_complete_page(r.text, "optin" if p["key"] == "optin" else "landing")
    # saved asset: a deliverable with the site on it, the download pack is a zip of real HTML files
    did = sc[0]["site"].get("deliverable_id"); assert did
    d = o.get(f"/api/mbang/deliverables/{did}")
    assert d.status_code == 200 and slug in json.dumps(d.json()), d.text[:300]
    z = o.get(f"/api/assistant/sites/{slug}/zip"); assert z.status_code == 200, z.status_code
    names = zipfile.ZipFile(io.BytesIO(z.content)).namelist()
    assert any(n.endswith(".html") for n in names), names


def test_preview_is_owner_only():
    o = client("owner"); s = client("student"); a = anon()
    tid, m = turn(o, "build me a landing page for my coaching offer")
    slug = _slug(m["text"]); assert slug, m["text"][:300]
    url = cards(m, "site")[0]["site"]["url"]
    assert o.get(url).status_code == 200
    assert a.get(url, follow_redirects=False).status_code == 404 and a.get(f"/s/{slug}", follow_redirects=False).status_code == 404
    assert s.get(url, follow_redirects=False).status_code == 404, "another member of the workspace can't open the owner's draft"
    assert a.get(f"/api/assistant/sites/{slug}/zip").status_code in (401, 403, 404)
    tid2, m2 = turn(s, "create an opt-in page")   # a member's own draft: theirs to open
    s_url = cards(m2, "site")[0]["site"]["url"]
    assert s.get(s_url).status_code == 200 and a.get(s_url, follow_redirects=False).status_code == 404


def test_edit_by_chat_after_the_build():
    o = client("owner")
    tid, m = turn(o, "make a landing page")
    slug = _slug(m["text"]); assert slug
    tid, m2 = turn(o, "change the headline to Get strong in 12 weeks", tid)
    assert "Get strong in 12 weeks" in _meta(slug)["copy"]["headline"], (m2["text"][:300], _meta(slug)["copy"]["headline"])
    assert "Get strong in 12 weeks" in o.get(cards(m, "site")[0]["site"]["url"]).text


def test_two_members_get_different_designs():
    from operator_ai import sites
    with db.use(db.DB):
        a = sites.build("vsl", {"username": "qa-t974u-a", "role": "client"}, "# Acme\n\n## Offer\ncoaching", "Landing page: Acme", ask="landing page")
        b = sites.build("vsl", {"username": "qa-t974u-b-different", "role": "client"}, "# Acme\n\n## Offer\ncoaching", "Landing page: Acme", ask="landing page")
        ma, mb = sites._meta(a["slug"]), sites._meta(b["slug"])
    assert ma.get("design") and mb.get("design") and ma["design"] != mb["design"]


FOLLOWS = ["put it on a html", "turn this into a landing page", "give me the html", "make it into a real page", "build it as an opt-in page",
           "can you put this copy on a landing page"]


def test_follow_up_kind():
    from operator_ai import site_ask as S
    for t in FOLLOWS: assert S.follow_kind(t) or S.kind(t), t
    assert S.follow_kind("build it as an opt-in page") == "optin"
    for t in ("put it in a word doc", "turn this into an email", "make it shorter", "what is html?", "thanks", "make it blue"): assert not S.follow_kind(t), t


@pytest.mark.parametrize("paying", [True, False])
@pytest.mark.parametrize("follow", ["put it on a html", "turn this into a landing page"])
def test_copy_then_put_it_on_a_page_builds_from_that_copy(monkeypatch, paying, follow):
    """Junior's exact complaint: the copy came back as a document. The follow-up turns THAT copy into the real page."""
    _paying(monkeypatch, paying)
    o = client("owner")
    tid, m = turn(o, "write landing page copy for my coaching offer")
    dl = [e for e in m["meta"].get("events") or [] if e.get("t") == "deliverable"]
    assert dl and not _slug(m["text"]), m["text"][-300:]
    tid, m = turn(o, follow, tid)
    if paying:
        assert "credits" in m["text"] and not _slug(m["text"]), m["text"][:300]
        tid, m = turn(o, "yes", tid)
    slug = _slug(m["text"]); assert slug, m["text"][:400]
    site = cards(m, "site")[0]["site"]
    assert site.get("deliverable_id") == dl[-1]["id"], (site.get("deliverable_id"), dl[-1]["id"])   # the copy deliverable now carries the page
    assert_complete_page(o.get(site["url"]).text)
    d = o.get(f"/api/mbang/deliverables/{dl[-1]['id']}").json()
    assert slug in json.dumps(d)
