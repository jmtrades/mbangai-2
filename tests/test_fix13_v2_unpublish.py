"""Fix prompt v2 P0: unpublish keeps the owner in control. Visitors get 404; the owner still sees the page in their list
(published: null) and can preview it logged in; restore/republish never puts it back on the public web; only POST /publish does.
The three slugs that the old archive-based unpublish hid are recovered as unpublished drafts."""
import json
import pytest
from fastapi.testclient import TestClient
from operator_ai import sites, tenancy
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401

MD = "# FitLife Webinar\n\nHook: The 3 changes busy dads make first\n## Outline\n- One\n- Two\n"


def _me(c): return c.get("/api/me").json()["user"]["username"]


def _live(app, net, monkeypatch):
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    c, tid = owner(app)
    with tenancy.use(tid): s = sites.build("webinar", {"username": _me(c), "role": "owner"}, MD, "FitLife Webinar")
    slug = s["slug"]; page = sites._meta(slug)["pages"][0]
    assert c.post(f"/api/mbang/sites/{slug}/publish").status_code == 200
    return c, tid, slug, page


def _listed(c, slug):
    return next((s for s in c.get("/api/mbang/sites").json()["sites"] if s["slug"] == slug), None)


def test_unpublish_keeps_owner_in_control(app, net, monkeypatch):
    c, tid, slug, page = _live(app, net, monkeypatch); anon = TestClient(app)
    assert anon.get(f"/s/{slug}/{page}").status_code == 200
    r = c.post(f"/api/mbang/sites/{slug}/unpublish"); assert r.status_code == 200 and r.json()["published"] is None
    assert anon.get(f"/s/{slug}/{page}").status_code == 404                              # visitors: gone
    assert c.get(f"/s/{slug}/{page}").status_code == 200                                  # owner: can still preview
    s = _listed(c, slug); assert s and s["published"] is None and s["unpublished_at"]    # still in the owner's list


def test_restore_and_republish_never_go_public(app, net, monkeypatch):
    c, tid, slug, page = _live(app, net, monkeypatch); anon = TestClient(app)
    c.post(f"/api/mbang/sites/{slug}/unpublish")
    assert c.post(f"/api/mbang/sites/{slug}/republish").json()["published"] is None
    assert c.post(f"/api/mbang/sites/{slug}/restore", json={}).json()["published"] is None
    assert anon.get(f"/s/{slug}/{page}").status_code == 404                              # still offline
    assert c.post(f"/api/mbang/sites/{slug}/publish").json()["published"]                # only the explicit publish
    assert anon.get(f"/s/{slug}/{page}").status_code == 200


def test_legacy_archived_slug_is_recovered_as_unpublished(app, net, monkeypatch):
    c, tid, slug, page = _live(app, net, monkeypatch); anon = TestClient(app)
    monkeypatch.setattr(sites, "RECOVER_UNPUBLISHED", {slug})
    m = sites._meta(slug); m["archived"] = True; m["archived_at"] = 1.0                    # the old unpublish: archived + stale published
    (sites.root() / slug / "site.json").write_text(json.dumps(m))
    s = _listed(c, slug); assert s and s["published"] is None                             # back in the list, not live
    assert anon.get(f"/s/{slug}/{page}").status_code == 404 and c.get(f"/s/{slug}/{page}").status_code == 200
    assert sites._meta(slug)["recovered_v2"] is True


def test_vsl_watch_is_noindex_even_when_live():
    from operator_ai import vslfunnel
    src = open(vslfunnel.__file__, encoding="utf-8").read()
    assert '"X-Robots-Tag": "noindex, nofollow"' in src and '"X-Robots-Tag": "all"' not in src
    assert '<meta name=robots content="noindex, nofollow">' in src
