"""Fixed mobile check of the 'Voice and video calls' menu row (390x844 touch): open the menu, find the row, check it has no
'Coming soon', tap it, confirm /video-call opens with the AI label. Never presses Start, so no call is made."""
import sys, json, time
sys.path.insert(0, "/workspace/review/paywall-t909u/live")
from sess import login
from playwright.sync_api import sync_playwright
BASE = "https://mbangai.com"
s, h, _ = login()
cookies = [{"name": c.name, "value": c.value, "domain": "mbangai.com", "path": "/", "secure": True, "httpOnly": c.name == "opai_session"} for c in s.cookies.jar]
out = {}
with sync_playwright() as p:
    b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
    for name, vp in (("iphone", {"width": 390, "height": 844}), ("small-android", {"width": 360, "height": 740})):
        ctx = b.new_context(viewport=vp, is_mobile=True, has_touch=True); ctx.add_cookies(cookies); pg = ctx.new_page()
        r = {}
        pg.goto(BASE + "/#/agent", wait_until="networkidle", timeout=60000); time.sleep(2)
        oc = pg.get_by_role("button", name="Open chats")
        r["drawer_button"] = oc.count() > 0
        if oc.count(): oc.first.tap(); time.sleep(1)   # on phones the menu sits in the chats drawer
        btns = [x for x in pg.locator('[data-testid="simple-menu"]').all() if x.is_visible()]
        r["menu_buttons_visible"] = len(btns)
        if btns:
            btns[0].tap(); time.sleep(1)
            row = pg.get_by_role("menuitem", name="Voice and video calls")
            r["row_visible"] = row.count() > 0 and row.first.is_visible()
            if r["row_visible"]:
                row.first.scroll_into_view_if_needed()
                txt = row.first.inner_text(); r["row_text"] = txt.replace("\n", " | ")
                r["coming_soon_in_row"] = "coming soon" in txt.lower()
                bb = row.first.bounding_box(); r["row_box"] = bb; r["row_in_viewport"] = bool(bb and bb["x"] >= 0 and bb["x"] + bb["width"] <= vp["width"] + 1)
                pg.screenshot(path=f"shots/{name}_menu_open.png")
                row.first.tap(); pg.wait_for_load_state("networkidle", timeout=45000); time.sleep(2)
                r["landed"] = pg.url.replace(BASE, "")
                body = pg.evaluate("() => document.body.innerText")
                r["ai_label"] = "You're talking to an AI" in body
                r["overflow"] = pg.evaluate("() => document.documentElement.scrollWidth - window.innerWidth")
                r["voice_toggle"] = "voice" in body.lower()
                pg.screenshot(path=f"shots/{name}_video_call.png")
        out[name] = r; ctx.close()
    b.close()
print(json.dumps(out, indent=1)); json.dump(out, open("mobile_menu.json", "w"), indent=1)
