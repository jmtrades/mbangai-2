"""Exercise real local storage, private routes and browser editing without any external calls."""

import re
import time
from datetime import datetime, timezone

import pytest
from tests.test_video_studio_upgrades import needs_ffmpeg
from tests.test_member_momentum_ui import Server, screens, _py, _ctx, _member, SEED

sync_playwright = pytest.importorskip("playwright.sync_api").sync_playwright


populate = """
from operator_ai import agent,db,tenancy,creative_jobs,creatives
from tests.test_video_studio_upgrades import _clip
import time, sys, json
user=sys.argv[1]
with tenancy.use(tenancy.login_tenant(user)):
    db.init()
    tid=agent.new_thread({"username":user,"role":"student"},"DEMO video edit")
    jid="ad-9911223344556600"
    creatives.FILES.mkdir(parents=True,exist_ok=True)
    f=_clip(creatives.FILES/(jid+"_alternate.mp4"),"blue",2)
    job={"id":jid,"user":user,"tenant":tenancy.current()["id"],"kind":"video","status":"done",
         "file":f.name,"aspect":"9:16","source":"pro","secs":2,"created":time.time(),"url":"/api/assistant/creatives/"+f.name}
    creative_jobs._save({jid:job})
    meta={"status":"done","events":[{"t":"card","kind":"creative","job":creative_jobs.public(job),"at":0}]}
    print("DEMOID",tid)
    db.x("INSERT INTO messages(thread_id,role,text,meta,created) VALUES(?,?,?,?,?)",(tid,"assistant","DEMO studio test.",json.dumps(meta),time.time()))
"""


@needs_ffmpeg
def test_editor_opens_from_chat_and_exports_a_private_version_across_devices():
    if not screens.CHROME:
        pytest.skip("Chromium required for the browser integration")
    from tests._web_build import ensure_built

    ensure_built()
    s = Server(prefix="DEMO_videostudio_")
    try:
        user, tok = _member(s, 390)
        assert "SEEDED regular" in _py(s, SEED, user, "regular")
        seed = _py(s, populate, user)
        tid = int(re.search(r"DEMOID (\d+)", seed)[1])
        with sync_playwright() as p:
            browser = p.chromium.launch(
                executable_path=screens.CHROME, headless=True, args=screens.chrome_quiet(offline_proxy=True)
            )
            # Both devices open the same project in one deduplication window even
            # when slow CI media encoding would otherwise hide a stale response.
            opened_at = datetime.now(timezone.utc)
            for width, size in [(390, "iphone"), (1440, "desktop")]:
                _check_editor(browser, s, tok, tid, width, size, opened_at)
            browser.close()
    finally:
        s.close()


def _check_editor(browser, s, tok, tid, width, size, opened_at):
    context = _ctx(browser, s, size, tok)
    page = context.new_page()
    page.clock.set_fixed_time(opened_at)
    page.set_viewport_size({"width": width, "height": 844 if width == 390 else 940})
    page.set_default_timeout(45000)
    errors = []
    page.on("pageerror", lambda error: errors.append("script"))
    page.on("console", lambda event: errors.append("console") if event.type == "error" else None)
    page.on("response", lambda r: errors.append(r.status) if r.status >= 400 and "/api/" in r.url else None)
    writes = []

    def prevent_paid(route):
        if route.request.method == "POST":
            action = (route.request.post_data_json or {}).get("action", "")
            writes.append(action)
            if action not in ("trim", "rerender", "estimate", "post"):
                return route.abort()
        route.continue_()

    page.route("**/video-projects/*/edit", prevent_paid)
    page.goto(s.base + f"/#/agent?t={tid}", wait_until="domcontentloaded")
    edit = page.get_by_role("button", name="Edit Video", exact=True)
    edit.wait_for()
    with page.expect_response("**/video-projects/by-job/*/open") as opened:
        edit.click()
    panel = page.get_by_role("dialog", name="Edit Video")
    download = panel.get_by_text("Download current version")
    download.wait_for()
    # With a fixed clock, some Chromium versions implement wait_for_function
    # via string evaluation blocked by the app's CSP. Observe the DOM property
    # directly using a real deadline and also require a decoded video frame.
    video = panel.locator("video")
    deadline = time.monotonic() + 45
    while not video.evaluate("(v) => v.readyState >= 2 && v.videoWidth > 0 && v.videoHeight > 0"):
        assert time.monotonic() < deadline, "The saved video did not decode"
        page.wait_for_timeout(100)
    video.evaluate("(v)=>v.pause()")
    assert panel.evaluate(
        "(p)=>p.scrollWidth<=p.clientWidth && p.firstElementChild.scrollWidth<=p.firstElementChild.clientWidth"
    )
    assert page.evaluate("document.documentElement.scrollWidth<=innerWidth")
    assert panel.evaluate("(p)=>p.contains(document.activeElement)")
    seconds = panel.get_by_role("spinbutton")
    if width == 390:
        seconds.fill("1")
        with page.expect_response("**/video-projects/*/edit") as resp:
            seconds.press("Tab")
        assert resp.value.status == 200
        with page.expect_response("**/video-projects/*/edit", timeout=150000) as done:
            panel.get_by_text("Re-render · 0 credits", exact=True).click()
        assert done.value.status == 200
        assert done.value.json()["credits"] == 0
        panel.locator('a[download][href$="-v2.mp4"]').wait_for(state="visible")
    else:
        assert int(float(seconds.input_value())) == 1
        assert not opened.value.headers.get("idempotent-replay")
        assert opened.value.json()["seconds"] == 1
    link = download.get_attribute("href")
    assert link.endswith("-v2.mp4")
    resp = context.request.get(s.base + link)
    assert resp.status == 200 and resp.headers.get("content-type") == "video/mp4" and len(resp.body()) > 1000
    anonymous = browser.new_context()
    got = anonymous.request.get(s.base + link, max_redirects=0)
    assert got.status in [401, 403, 404]
    anonymous.close()
    panel.get_by_text("Regenerate scene", exact=True).click()
    panel.get_by_text("Confirm scene", exact=False).wait_for()
    panel.get_by_role("button", name="Cancel", exact=True).click()
    assert "estimate" in writes and "regenerate" not in writes
    page.keyboard.press("Escape")
    panel.wait_for(state="detached")
    assert edit.evaluate("(el)=>document.activeElement===el")
    context.close()
    assert not errors
