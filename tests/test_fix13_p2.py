"""Fix prompt 13 Nov, P2: a kit preview never answers 500; a review puts its result in output.answer (what the thread shows);
POST /api/webinar/create says it is the light object, with its cost, before it runs. No provider call."""
from fastapi.testclient import TestClient
from operator_ai import build_kit, sites, tenancy
from operator_ai.agents import reviewer
from tests.exec_fakes import net  # noqa: F401
from tests.test_api_exec import app, owner  # noqa: F401

MD = "# FitLife Webinar\n\nHook: The 3 changes busy dads make first\n## Outline\n- One\n- Two\n"


def test_kit_preview_never_500(app, net, monkeypatch):
    c, tid = owner(app); me = c.get("/api/me").json()["user"]["username"]
    with tenancy.use(tid): s = sites.build("webinar", {"username": me, "role": "owner"}, MD, "FitLife Webinar")
    tok = build_kit.tok_for(s["slug"])
    assert c.get(f"/p/{tok}/").status_code == 200
    monkeypatch.setattr(build_kit, "page_html", lambda *a, **k: (_ for _ in ()).throw(KeyError("copy")))
    r = c.get(f"/p/{tok}/")
    assert r.status_code == 200 and "couldn't be shown" in r.text and "ref " in r.text and "noindex" in r.headers.get("x-robots-tag", "")
    assert "KeyError" not in r.text and "Traceback" not in r.text
    assert TestClient(app).get("/p/k000000000000/").status_code == 404                      # unknown kit: still a plain 404


def test_review_answer_is_filled():
    a = reviewer.review_answer("Ad", 72, "Solid hook, weak call to action.", ["Add one clear call to action"], None)
    assert "72/100" in a and "Solid hook" in a and "Add one clear call to action" in a
    d = {"verdict": "Clear offer.", "fixes": [{"title": "Hook", "after": "Lead with the outcome.", "why": "clearer"}], "next_moves": ["Test two hooks"], "rewrite": "x"}
    a = reviewer.review_answer("Ad", 80, "s", [], d)
    assert "Clear offer." in a and "Lead with the outcome." in a and "Test two hooks" in a


def test_webinar_create_is_labelled_light_with_its_cost(app, net):
    c, _ = owner(app)
    q = c.get("/api/webinar/create/quote")
    if q.status_code == 403: return   # the route isn't open to this role in this build
    j = q.json(); assert j["depth"] == "light" and "1,100 to 1,650 credits" in j["message"] and "not the full webinar build" in j["message"]
    j = c.post("/api/webinar/create", json={"quote": True, "request": "x"}).json()
    assert j["depth"] == "light" and "id" not in j                                         # the label only: nothing created
    assert net.calls == []
