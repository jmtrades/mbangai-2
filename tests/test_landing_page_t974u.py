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


# ---- t975u (Junior: "has to be a viewable page that is perfect and they can edit/deploy") ----
def _build(o, text="build me a landing page for my coaching offer"):
    tid, m = turn(o, text)
    site = cards(m, "site")[0]["site"]
    return tid, site


def test_card_has_fields_publish_and_edit_state():
    o = client("owner")
    _, site = _build(o)
    assert site["fields"]["headline"] and site["fields"]["cta"], site.get("fields")
    assert not site.get("published") and site["pages"][0]["label"] == "Landing page"


def test_direct_text_edit_keeps_versions_and_restores():
    o = client("owner"); s = client("student")
    _, site = _build(o); slug = site["slug"]
    old = _meta(slug)["copy"]["headline"]
    r = o.post(f"/api/mbang/sites/{slug}/edit", json={"changes": {"headline": "Get strong in 12 weeks", "cta": "Book my free call"}})
    assert r.status_code == 200, r.text
    assert r.json()["fields"]["headline"] == "Get strong in 12 weeks" and r.json()["changed"]
    page = o.get(site["url"]).text
    assert "Get strong in 12 weeks" in page and "Book my free call" in page
    vs = r.json()["versions"]; assert len(vs) >= 1
    r2 = o.post(f"/api/mbang/sites/{slug}/restore", json={"index": len(vs) - 1}); assert r2.status_code == 200, r2.text
    assert _meta(slug)["copy"]["headline"] == old and "Get strong in 12 weeks" not in o.get(site["url"]).text
    bad = o.post(f"/api/mbang/sites/{slug}/edit", json={"changes": {"headline": "Make £10k a month guaranteed"}})
    assert bad.status_code == 400 and _meta(slug)["copy"]["headline"] == old
    assert o.post(f"/api/mbang/sites/{slug}/edit", json={"changes": {}}).status_code == 400
    assert s.post(f"/api/mbang/sites/{slug}/edit", json={"changes": {"headline": "Hijack"}}).status_code in (403, 404)
    assert anon().post(f"/api/mbang/sites/{slug}/edit", json={"changes": {"headline": "Hijack"}}).status_code in (401, 403, 404)
    assert "Hijack" not in json.dumps(_meta(slug)["copy"])


def test_chat_edits_headline_darker_and_keep_versions():
    o = client("owner")
    tid, site = _build(o, "make a landing page"); slug = site["slug"]
    d0 = json.dumps(_meta(slug).get("design"), sort_keys=True)
    tid, m = turn(o, "change the headline to Train smarter, not longer", tid)
    assert _meta(slug)["copy"]["headline"].startswith("Train smarter"), m["text"][:300]
    tid, m = turn(o, "make it darker", tid)
    meta = _meta(slug)
    assert json.dumps(meta.get("design"), sort_keys=True) != d0, m["text"][:300]
    assert len(meta.get("versions") or []) >= 2, "each chat edit keeps the version before it"
    assert o.get(site["url"]).status_code == 200


def test_chat_add_an_faq_rewrites_with_ai_and_keeps_old_copy(monkeypatch):
    from operator_ai import llm
    o = client("owner")
    tid, site = _build(o, "make a landing page"); slug = site["slug"]
    before = _meta(slug)["copy"]
    fake = {"brand": "Acme Coaching", "headline": "A 12-week coaching programme for busy dads", "sub": "A clear weekly plan that fits around family time.",
            "bullets": ["A clear weekly plan", "Sessions that fit your week", "A coach to keep you on track"],
            "faq": [{"q": "How much time does it take?", "a": "It fits around your week."}, {"q": "What happens after I book?", "a": "We talk it through and decide together."},
                    {"q": "Can I cancel?", "a": "Ask us on the call; the terms are explained before you start."}]}
    monkeypatch.setattr(llm, "budget_zero", lambda: False); monkeypatch.setattr(llm, "available", lambda: True)
    monkeypatch.setattr(llm, "chat", lambda *a, **k: (dict(fake), None) if k.get("json_mode") or (len(a) > 2 and a[2]) else ("", None))
    from operator_ai import sites
    with db.use(db.DB): pub = sites.customise(slug, {"username": site_owner(o), "role": "owner"}, "add an FAQ about cancelling")
    meta = _meta(slug)
    assert any("cancel" in (x.get("q") or "").lower() for x in meta["copy"]["faq"]), meta["copy"]["faq"]
    assert meta["versions"][-1]["copy"] == before and pub["versions"]
    assert "Can I cancel?" in o.get(site["url"]).text


def site_owner(c):
    j = c.get("/api/me").json(); return j.get("user", j)["username"]


def test_publish_button_path_makes_a_clean_public_page_with_working_links(monkeypatch):
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://app.example.test")
    from operator_ai import exec_hub as hub
    monkeypatch.setattr(hub, "SYNC", True)
    o = client("owner"); a = anon()
    _, site = _build(o); slug = site["slug"]
    assert a.get(site["url"], follow_redirects=False).status_code == 404   # draft: private
    r = o.post(f"/api/mbang/sites/{slug}/publish"); assert r.status_code == 200, r.text
    j = r.json(); assert j["published"] is True and j["path"].startswith(f"/s/{slug}/"), j
    live = a.get(j["path"]); assert live.status_code == 200, live.status_code
    html = live.text
    assert_complete_page(html)
    assert "Preview, not live" not in html and "only you can see" not in html.lower() and "drafted with AI" not in html
    assert not re.search(r"(?i)\bmbang\b|/api/|#/deliverables|data-testid", re.sub(r"(?s)<(style|script)[^>]*>.*?</\1>", " ", html)), "no app chrome on the public page"
    hrefs = set(re.findall(r'href="([^"]+)"', html))
    internal = [h for h in hrefs if h.startswith("/s/")]
    assert internal, hrefs
    for h in internal: assert a.get(h).status_code == 200, h                           # every CTA / next-step link opens for a visitor
    for h in hrefs:
        if h.startswith("#"): assert h == "#" or f'id="{h[1:]}"' in html, h               # in-page anchors exist
    assert all(not h.startswith("http://") for h in hrefs), hrefs
    # the form behind the CTA takes a visitor's entry, and it stays in the workspace
    form_page = a.get(next(h for h in internal if h.endswith("/apply"))).text
    act = re.search(r'<form[^>]+action="([^"]+)"', form_page).group(1)
    data = {"name": "Test Visitor (TEST)", "email": "visitor@example.test", "page": "apply", "when": "Thursday after 3pm", "q1": "test", "q2": "test", "q3": "test"}
    sub = a.post(act, data=data, follow_redirects=False); assert sub.status_code in (200, 303), sub.status_code
    # unpublish takes it offline again
    assert o.post(f"/api/mbang/sites/{slug}/unpublish").status_code == 200 and a.get(j["path"], follow_redirects=False).status_code == 404


def test_frontend_card_has_publish_and_edit_controls():
    from pathlib import Path
    src = (Path(__file__).resolve().parents[1] / "web/src/components/SiteCard.tsx").read_text()
    assert 'data-testid="site-publish"' in src and 'data-testid="publish-confirm"' in src and "Yes, publish" in src
    assert 'data-testid="site-edit"' in src and "/edit`" in src and "siteKindLabel(site)" in src


@pytest.mark.parametrize("text", ["build me a landing page for my coaching offer", "create an opt-in page", "build a sales page"])
def test_landing_pages_never_promise_a_video_they_do_not_have(text):
    o = client("owner")
    _, site = _build(o, text)
    for p in site["pages"][:2]:
        html = o.get(p["url"]).text
        body = re.sub(r"<[^>]+>", " ", re.sub(r"(?s)<(style|script)[^>]*>.*?</\1>", " ", html))
        assert not re.search(r"(?i)\b(?:video|replay|webinar|watch)\b", body), (p["key"], re.search(r"(?i).{60}\b(?:video|replay|webinar|watch)\b.{40}", body).group(0))
