"""CLAUDE_ADDENDUM_GAPS G13 (the public data-deletion page says exactly what Settings > Privacy & data does; hosting place behind
OPERATOR_HOSTING_REGION, neutral by default), G14 (static a11y checks live in tests/test_web_a11y_static.py; the member-page fixes are
checked here too), G34 (QA/seed/test rows are hidden from member chat, library and deliverables lists on read), G35 (Pipeline, Calls
and nav at 390px), G28 code part (OPERATOR_GOOGLE_SENSITIVE_SCOPES: off by default, Google is sign-in only and the Calendar/Gmail/
Sheets/Ads connect buttons say "Rolling out" with an alternative) and G15 code part (no video downloader on the server: a video link
gets "Upload the video file instead", nothing scored, nothing charged). No network, no model calls."""
import io, time, zipfile
from pathlib import Path

import pytest

from operator_ai import db, legal, tenancy, workers
from tests.test_api_exec import app, owner  # noqa: F401

ROOT = Path(__file__).resolve().parents[1]
WEB = ROOT / "web" / "src"
O = "/api/office"


def _src(rel): return (WEB / rel).read_text(encoding="utf-8")


# ============================================================================================================ G13 data deletion page
def test_deletion_page_describes_the_in_app_self_serve_path_first(monkeypatch):
    monkeypatch.delenv("OPERATOR_VIKTOR_WIPE", raising=False)
    t = legal.data_deletion_page().body.decode()
    for needle in ("Settings → Privacy &amp; data", "Download my data", "Request deletion", "DELETE MY ACCOUNT", "manifest",
                   "Passwords, sign-in sessions and connected-app tokens are never included", "Nothing is erased for 7 days", "within 30 days of your request",
                   "Only the owner of a workspace sees this card"):
        assert needle in t, needle
    assert t.index("Do it yourself in the app") < t.index("By email")          # self-serve first, email second
    assert "hello@mbangai.com" in t and "export my data" in t and "delete my" in t   # the email route stays (A-11 test)


def test_deletion_page_follows_the_wipe_switch(monkeypatch):
    monkeypatch.setenv("OPERATOR_VIKTOR_WIPE", "1")
    assert "Your workspace closes straight away" in legal.data_deletion_page().body.decode()


def test_hosting_place_is_neutral_by_default_and_named_only_when_set(monkeypatch):
    monkeypatch.delenv("OPERATOR_HOSTING_REGION", raising=False)
    for page in (legal.data_deletion_page(), legal.privacy()):   # JI-02: the real Render region by default (legal.HOSTING_REGION), never "may be outside the UK"
        t = page.body.decode()
        assert "servers run by Render in the United States (Oregon)" in t and "may be outside the UK" not in t
    monkeypatch.setenv("OPERATOR_HOSTING_REGION", "United States (Ohio)")
    for page in (legal.data_deletion_page(), legal.privacy()):
        t = page.body.decode()
        assert "servers run by Render in the United States (Ohio)" in t
    monkeypatch.setenv("OPERATOR_HOSTING_REGION", "{HOSTING_REGION}")            # a placeholder is never shown
    assert "{HOSTING_REGION}" not in legal.data_deletion_page().body.decode()


def test_page_claims_match_what_the_app_does(app, monkeypatch):
    """The ZIP really has a manifest and no secrets file; a request gets a code whose status page says it isn't erased yet."""
    monkeypatch.delenv("OPERATOR_VIKTOR_WIPE", raising=False)
    c, _tid = owner(app)
    r = c.get(O + "/workspace-data/export")
    assert r.status_code == 200, r.text
    names = zipfile.ZipFile(io.BytesIO(r.content)).namelist()
    assert "manifest.json" in names and not any(n.startswith("tables/sessions") or n.startswith("tables/connections") for n in names)
    code = c.post(O + "/workspace-data/delete-account", json={"confirm": "DELETE MY ACCOUNT"}).json()["code"]
    s = c.get(f"/data-deletion/status?code={code}")
    assert "Requested: not erased yet" in s.text
    c.post(O + "/workspace-data/delete-account/cancel", json={"code": code})
    assert "Cancelled: nothing was erased" in c.get(f"/data-deletion/status?code={code}").text


# ============================================================================================================ G14 member-page fixes
def test_thumbnail_links_and_search_boxes_are_named_and_show_focus():
    assert "aria-label={`Open ${x.title} (new tab)`}" in _src("views/Agent.tsx")
    assert "aria-label={`Open ${page.label} (new tab)`}" in _src("components/SiteCard.tsx")
    assert "focus-visible:ring-ring" in _src("views/Chat.tsx") and "focus-within:ring-ring" in _src("views/Start.tsx")
    a11y = (ROOT / "tests" / "test_web_a11y_static.py").read_text(encoding="utf-8")
    for t in ("test_images_have_alt_text", "test_buttons_and_links_have_a_name", "test_frames_have_titles", "test_outline_none_keeps_a_visible_focus_style"):
        assert f"def {t}" in a11y, t


# ============================================================================================================ G34 member test rows
@pytest.mark.parametrize("text,hidden", [
    ("QA test brand look (fake)", True), ("Webinar plan (test 2)", True), ("Ad pack [test]", True), ("Old funnel DELETE ME", True),
    ("e2e sweep chat", True), ("livetest 3", True),
    ("A/B test plan for my ads", False), ("Test my offer", False), ("QA my landing page", False), ("Smoke alarm installers: ad angles", False), ("", False),
])
def test_test_row_rule(text, hidden):
    assert workers.is_test_row(text) is hidden


def test_member_lists_hide_test_chats_and_deliverables(app):
    c, tid = owner(app)
    me = c.get("/api/me").json()
    user = {"username": (me.get("user") or me).get("username"), "role": "owner"}
    from operator_ai import agent, mbang, threads
    with tenancy.use(tid):
        threads.init(); mbang.init()
        real = threads.create(user, "Webinar plan for dads", "general", agent.SOURCE)
        qa = threads.create(user, "QA test webinar (fake)", "general", agent.SOURCE)
        swept = threads.create(user, "Weekly report", "general", agent.SOURCE); db.x("UPDATE threads SET test=1 WHERE id=?", (swept,))
        for tid_ in (real, qa, swept): db.x("INSERT INTO messages(thread_id, role, text, meta, created) VALUES(?,?,?,?,?)", (tid_, "user", "hi", "{}", time.time()))
        now = time.time()
        for title, req in (("Ad pack for busy dads", "make ads"), ("Ad pack (test 2)", "make ads"), ("Funnel", "QA test funnel DELETE ME")):
            db.x("INSERT INTO deliverables(owner, skill, title, request, markdown, sources, meta, created) VALUES(?,?,?,?,?,?,?,?)",
                 (None, "ads", title, req, "# x", "[]", "{}", now))
    ids = {t["id"] for t in c.get("/api/mbang/agent/threads").json()["items"]}
    assert real in ids and qa not in ids and swept not in ids
    assert {qa, swept} <= {t["id"] for t in c.get("/api/mbang/agent/threads?show_test=1").json()["items"]}
    titles = [d["title"] for d in c.get("/api/mbang/deliverables").json()["items"]]
    assert "Ad pack for busy dads" in titles and "Ad pack (test 2)" not in titles and "Funnel" not in titles
    assert "Ad pack (test 2)" in [d["title"] for d in c.get("/api/mbang/deliverables?show_test=1").json()["items"]]


# ============================================================================================================ G35 mobile layouts
def test_pipeline_calls_and_nav_fit_a_phone():
    office = _src("views/Office.tsx")
    assert 'grid grid-cols-1 gap-4 sm:grid-cols-2 md:grid-cols-3 xl:grid-cols-6" data-testid="pipeline-board"' in office   # one column on a phone
    assert "sm:grid-cols-2 lg:grid-cols-[1.2fr_1fr_0.7fr_1.4fr_0.9fr_auto]" in office   # add-deal fields never squeezed six across
    assert 'flex flex-wrap items-center gap-2"><select aria-label="Stage"' in office and "h-7 min-w-0 flex-1" in office
    assert 'grid grid-cols-1 gap-2 sm:grid-cols-2' in _src("views/Calls.tsx")             # date-time field gets its own row
    shell = _src("components/shell.tsx")
    assert 'aria-controls="app-screens"' in shell and "aria-expanded={menu}" in shell and 'id="app-screens"' in shell
    assert "overflow-x-auto px-3 pb-3" not in shell                                         # no sideways strip any more
    css = _src("index.css")
    assert "body:has([data-stuck-button]) main { padding-bottom: 4.5rem; }" in css
    shots = (ROOT / "scripts" / "web_shots.py").read_text(encoding="utf-8")
    assert '"pipeline": ["owner"]' in shots and "STUCK_OVERLAP" in shots and '"calls": [' in shots and "(390, 844)" in shots


# ============================================================================================================ G28 Google scopes switch
@pytest.fixture
def google_env(monkeypatch):
    monkeypatch.setenv("OPERATOR_GOOGLE_CLIENT_ID", "g28-client.apps.googleusercontent.com")
    monkeypatch.setenv("OPERATOR_GOOGLE_CLIENT_SECRET", "g28-secret-value")
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://mbangai.test")
    return monkeypatch


def test_sensitive_google_areas_roll_out_by_default(google_env):
    from operator_ai import oauth_connect as oc
    google_env.delenv("OPERATOR_GOOGLE_SENSITIVE_SCOPES", raising=False)
    for aid in ("booking", "email_send", "sheets", "google_ads"):
        assert oc.google_rolling_out(aid) and oc.google_fallback(aid)["alternative"], aid
        with pytest.raises(oc.OAuthError) as e: oc.start("google", aid, {"username": "boss", "role": "owner"})
        assert e.value.kind == "rolling_out"
    assert "booking link" in oc.google_fallback("booking")["alternative"]
    assert "own mail service" in oc.google_fallback("email_send")["alternative"]
    i = oc.info("booking"); assert i["rolling_out"] and i["alternative"]
    url = oc.probe_url("google")
    assert "calendar" not in url and "gmail" not in url and "adwords" not in url and "spreadsheets" not in url
    assert not oc.google_rolling_out("tiktok_ads")   # other providers untouched


def test_switch_on_asks_for_the_area_scopes_only_on_connect(google_env):
    from operator_ai import oauth_connect as oc
    google_env.setenv("OPERATOR_GOOGLE_SENSITIVE_SCOPES", "1")
    assert not oc.google_rolling_out("booking") and "rolling_out" not in oc.info("booking")
    sc = oc.requested_scopes("booking")
    assert any("calendar.events" in s for s in sc) and not any("gmail" in s for s in sc)   # incremental: only this area's scopes


def test_connect_route_answers_409_rolling_out_and_sign_in_stays_basic(app, google_env):
    google_env.delenv("OPERATOR_GOOGLE_SENSITIVE_SCOPES", raising=False)
    c, _ = owner(app)
    r = c.post("/api/oauth/google/start", json={"area": "booking"})
    # t966u: updated. L-08 once hid Google from members (a plain 404 "not_offered"); since t943u (Google verification) connect.google is visible
    # in member_features, so a start for a sensitive area while the scopes switch is off is the honest 409 "rolling out" with the alternative,
    # still never a trip to Google's sign-in.
    assert r.status_code == 409 and r.json()["detail"]["kind"] == "rolling_out", r.text
    assert "booking link" in r.json()["detail"]["fix"]
    assert "accounts.google.com" not in r.text
    from operator_ai import google_signin as G
    s = G.oauth_check()
    assert s["sign_in_scopes"] == ["openid", "email", "profile"] and s["sensitive_scopes"] == "off"
    assert any("OPERATOR_GOOGLE_SENSITIVE_SCOPES" in n for n in s["notes"])
    assert '"scope": "openid email profile"' in (ROOT / "operator_ai" / "google_signin.py").read_text(encoding="utf-8")
    assert 'data-testid="ex-rolling-out"' in _src("components/ExecCards.tsx")


# ============================================================================================================ G15 video link review
@pytest.fixture
def no_downloader(monkeypatch):
    import shutil
    from operator_ai import browse
    monkeypatch.delenv("OPERATOR_YTDLP", raising=False)
    monkeypatch.setattr(shutil, "which", lambda name, *a, **k: None)
    monkeypatch.setattr(browse, "check", lambda u: None)          # no DNS lookups
    return monkeypatch


LOOM = "https://www.loom.com/share/0123456789abcdef0123456789abcdef"


def test_no_dev_box_path_and_downloader_comes_from_env_or_path(no_downloader, tmp_path):
    import shutil
    from operator_ai import agent_ops
    src = (ROOT / "operator_ai" / "agent_ops.py").read_text(encoding="utf-8")
    assert "/home/box" not in src and "/workspace/" not in src
    assert agent_ops.ytdlp_path() is None and not agent_ops.video_link_ready()
    fake = tmp_path / "yt-dlp"; fake.write_text("#!/bin/sh\n")
    no_downloader.setenv("OPERATOR_YTDLP", str(fake))
    assert agent_ops.ytdlp_path() == str(fake) and not agent_ops.video_link_ready()   # still needs ffmpeg
    no_downloader.setattr(shutil, "which", lambda name, *a, **k: "/usr/bin/ffmpeg" if name == "ffmpeg" else None)
    assert agent_ops.video_link_ready()


def test_video_link_without_downloader_says_upload_instead(no_downloader):
    from operator_ai import agent_ops, review_input as RI
    with pytest.raises(agent_ops.VideoLinkOff) as e: agent_ops.fetch_transcript(LOOM)
    assert "Reading video links is switched off on this server" in str(e.value) and "Upload the video or audio file here instead" in str(e.value)   # JI-07 wording
    with pytest.raises(RI.Unfetchable) as u: RI.resolve(LOOM)
    assert u.value.msg == RI.UPLOAD_MSG and u.value.reason == "no_downloader" and "no credits were used" in u.value.msg
    with pytest.raises(ValueError): agent_ops.fetch_transcript("http://127.0.0.1:8850/x.mp4")   # unsafe links still refused first


def test_reviewer_route_answers_upload_with_no_run(app, no_downloader):
    c, _ = owner(app)
    r = c.post("/api/review", json={"text": f"Review my VSL {LOOM}", "kind": "auto"})
    assert r.status_code == 422 and "Upload the video file instead" in r.json()["detail"], r.text
    assert "review-upload-video" in _src("views/Reviewer.tsx") and 'href="#/agent"' in _src("views/Reviewer.tsx")


def test_chat_video_review_says_upload_and_voids_the_charge(no_downloader):
    from operator_ai import agent_ops, fallback, review_input as RI
    voided = []
    no_downloader.setattr(fallback, "void_charge", lambda *a, **k: voided.append(1))

    class Turn:
        user_text = f"review my loom {LOOM}"
        def __init__(self): self.said, self.steps, self.events = [], [], []
        def step(self, sid, **k): self.steps.append(k)
        def say(self, t): self.said.append(t)
        def emit(self, e): self.events.append(e)
    t = Turn()
    out = agent_ops.t_video_review(t, "s1", {"url": LOOM}, {"username": "boss", "role": "owner"})
    assert out["credits"] == 0 and out["unfetchable"] and voided and t.said == [RI.UPLOAD_MSG]


def test_landing_marks_link_reviews_rolling_out():
    assert '["Loom reviews, from the link", "R"]' in (WEB / "door" / "Landing.tsx").read_text(encoding="utf-8")
