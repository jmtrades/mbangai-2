"""Fix prompt 13 Nov, P0 funnels: hosted pages can be published by their owner, and no URL ever contains "programme material".

The server-path mask treated the install roots (/app, /data on Render) as prefixes, so "/s/<slug>/apply" became
"/s/<slug>programme material" and "api.slack.com/apps" became "api.slack.comprogramme material". A root now only matches as a
whole leading path segment. POST /api/mbang/sites/{slug}/publish (was a 404) is the owner's explicit go-live; /unpublish takes
the page back to 404 for a logged-out visitor."""
import re
import pytest
from fastapi.testclient import TestClient
from operator_ai import attribution as at, sites, tenancy
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401

MD = "# FitLife Webinar\n\nHook: The 3 changes busy dads make first\n## Outline\n- One\n- Two\n"


@pytest.fixture
def render_roots(monkeypatch):
    """The roots the live host really has (/app code, /data disk), whatever this machine's paths are."""
    monkeypatch.setattr(at, "_server_roots", lambda: ["/app", "/data", "/data/knowledge_store"])
    monkeypatch.setattr(at, "_BAN", None)
    yield
    at._BAN = None


def test_mask_keeps_urls_and_hostnames_whole(render_roots):
    for s in ("/s/a8d0d9e74741/apply", "https://api.slack.com/apps", "https://mbangai.com/s/x/app", "/s/b9b9fd762025/register",
              "https://example.com/data/report", "/api/assistant/sites/abc/zip", "https://app.example.com/workspace/settings"):
        assert at.text_net(s) == s, s
    assert at.text_net("error in /app/operator_ai/agent.py line 4") == "error in a server file line 4"   # master I-9: no "programme material"
    assert "a server file" in at.text_net("saved to /data/files/x.png") and "/data" not in at.text_net("saved to /data/files/x.png")
    assert at.text_net('{"p": "/data/knowledge_store/views/current/sops/a.md"}').count("your programme library") == 1


def _me(c): return c.get("/api/me").json()["user"]["username"]


def test_site_urls_never_contain_the_mask(app, net, render_roots):
    c, tid = owner(app)
    with tenancy.use(tid): s = sites.build("webinar", {"username": _me(c), "role": "owner"}, MD, "FitLife Webinar")
    body = c.get("/api/mbang/sites").text
    assert "programme material" not in body
    urls = re.findall(r'"(?:url|preview|zip|path)":\s*"([^"]+)"', body)
    assert urls and all(u.startswith(("/", "https://", "http://")) and " " not in u for u in urls), urls
    for p in (sites._meta(s["slug"])["pages"]):
        assert f"/s/{s['slug']}/{p}" in body or f'"{p}"' in body


def test_owner_publish_then_unpublish(app, net, monkeypatch):
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    c, tid = owner(app)
    with tenancy.use(tid): s = sites.build("webinar", {"username": _me(c), "role": "owner"}, MD, "FitLife Webinar")
    slug = s["slug"]; page = sites._meta(slug)["pages"][0]; anon = TestClient(app)
    assert anon.get(f"/s/{slug}/{page}").status_code == 404                                 # a preview stays private
    r = c.post(f"/api/mbang/sites/{slug}/publish"); assert r.status_code == 200, r.text
    j = r.json(); assert j["published"] and j["path"] == f"/s/{slug}/{page}" and j["noindex"]
    g = anon.get(f"/s/{slug}/{page}"); assert g.status_code == 200 and "noindex" in g.headers.get("x-robots-tag", "")
    assert c.post(f"/api/mbang/sites/{slug}/unpublish").status_code == 200
    assert anon.get(f"/s/{slug}/{page}").status_code == 404                                 # offline again
    assert c.post(f"/api/mbang/sites/{slug}/publish").status_code == 200 and anon.get(f"/s/{slug}/{page}").status_code == 200
    other, _ = owner(app)
    assert other.post(f"/api/mbang/sites/{slug}/publish").status_code == 404               # someone else's page: not found
