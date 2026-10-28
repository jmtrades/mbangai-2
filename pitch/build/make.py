"""Builds pitch/mbang_demo.html: a self-contained walkthrough (single file, inline WebP, no external loads, system fonts,
no gradients, glow or emoji, a Demo label on every frame, a 'Your programme' brand slot) from the new-UI screenshots in
screens/web/. Then renders 1440x900 previews into pitch/preview/ and checks for banned names and '$'.
Usage: .venv/bin/python pitch/build/make.py            (from /workspace/operator-ai)"""
import base64, html, io, re, sys
from pathlib import Path
from PIL import Image

ROOT = Path(__file__).resolve().parents[2]
SHOTS, OUT, PREV = ROOT / "screens" / "web", ROOT / "pitch" / "mbang_demo.html", ROOT / "pitch" / "preview"
SIDEBAR = 232                    # the app's left nav at 1440 wide; cropped off so the frame shows the screen itself
CROP_W = 1440 - SIDEBAR          # crop keeps the window's 16:9.6 ratio
CROP_H = round(CROP_W * 0.6)

# (kicker, headline, sub, screenshot, crop top y, address path, tag, zoom, transform-origin)
SHOTS_PLAN = [
    ("01 · Your material", "It answers from your lessons and SOPs.",
     "A student asks a question and gets cited passages from your material, each linked to the exact lesson and line. If your material doesn’t cover it, it says so instead of guessing. Fluent answers in your voice switch on with an AI budget.",
     "coach-student-desktop.png", 0, "coach", "Demo student", 1.04, "30% 0%"),
    ("02 · Webinar chain", "A student’s webinar, from offer to replay.",
     "Offer and hook, slide-script outline, registration and thank-you pages, show-up reminders, replay and follow-up. Each step is checked against your rules, cites them, and waits for approval.",
     "chain-owner-step5-desktop.png", 0, "webinar-chain", "Demo student", 1.04, "30% 0%"),
    ("03 · Funnel diagnostic", "One bottleneck to fix first.",
     "Enter a student’s funnel numbers. It compares each stage with the benchmark in your material, names the one stage to fix first, and quotes the line the benchmark and the fix come from.",
     "diagnostic-coach-desktop.png", 0, "diagnostic", "Demo numbers", 1.04, "30% 0%"),
    ("04 · Coaching", "Line-by-line fixes on DMs, bios and scripts.",
     "A student pastes a draft. Each fix quotes their line, says what’s wrong and how to fix it, and links the lesson behind it. Rules only: nothing is rewritten for them.",
     "coaching-student-desktop.png", 0, "coaching", "Demo draft", 1.04, "30% 0%"),
]
GUARD = ("05 · Copy rules", "It won’t fake it.",
         "Every draft from every agent is checked before anyone can approve it. These are held, whoever asks:",
         [("No planted audience", "No fake chat accounts, planted questions or made-up names in shout-outs."),
          ("No invented proof", "No fake testimonials, clients or results."),
          ("No unbacked promises", "No income claims that can’t be checked and no blanket guarantees."),
          ("No fake urgency", "Deadlines and limited places only with a real reason stated. Anything else goes to a person.")])
SHOTS_PLAN2 = [
    ("06 · Approval", "Nothing goes out without approval.",
     "Every draft waits in one queue. You or your team edit, approve or reject it. Approving doesn’t send anything by itself, and every step is logged.",
     "queue-owner-showup-desktop.png", 0, "approvals", "Demo drafts", 1.04, "30% 0%"),
    ("07 · Every student", "Who’s slipping, before they cancel.",
     "Weekly check-ins turn into a risk list with the reason next to each name, so coaches know who to call this week.",
     "students-owner-desktop.png", 0, "students", "Demo students", 1.04, "30% 0%"),
    ("08 · Command centre", "The whole programme on one screen.",
     "Students, leads, drafts waiting and answer quality in one place. Every agent run can be opened step by step.",
     "command-owner-desktop.png", 0, "command-centre", "Demo data", 1.04, "30% 0%"),
]
NEXT = ("09 · Outreach", "Research first. Then one short message.", "Research-first DMs are the next piece. The method is written; it is not live in the app yet.",
        [("Look properly", "About 20 minutes per prospect on public pages: recent posts, offer, link in bio, ads and tracking."),
         ("Find one real leak", "Something that costs them now and that they can check in ten seconds. No leak, no message."),
         ("Write it from a blank page", "Two to four short lines: what we saw, why it matters this week, and one thing they get by replying."),
         ("Pass the gate", "Every message is checked before it goes. No templates, no links in the first message, no claims.")])

def webp(name, top):
    im = Image.open(SHOTS / name).convert("RGB")
    im = im.crop((SIDEBAR, top, 1440, min(im.height, top + CROP_H)))
    if im.height < CROP_H:                                   # pad short pages with the app background
        pad = Image.new("RGB", (CROP_W, CROP_H), im.getpixel((im.width - 2, im.height - 2))); pad.paste(im, (0, 0)); im = pad
    b = io.BytesIO(); im.save(b, "WEBP", quality=82, method=6)
    return "data:image/webp;base64," + base64.b64encode(b.getvalue()).decode()

e = html.escape
def shot(k, h, sub, f, top, path, tag, z, origin):
    return f'''<section class="slide shot">
  <div class="head"><div><p class="kicker">{e(k)}</p><h2>{e(h)}</h2></div><p class="sub">{e(sub)}</p></div>
  <figure class="win"><div class="bar"><span class="dots"><i></i><i></i><i></i></span><span class="addr"><b>Your programme</b> / {e(path)}</span><span class="tag">{e(tag)}</span></div>
  <div class="view"><img alt="{e(h)}" src="{webp(f, top)}" style="transform-origin:{origin};--z:{z}"></div></figure>
</section>'''
def cards(k, h, sub, items, pill=""):
    lis = "".join(f'<li><span class="n">{i}</span><h3>{e(a)}</h3><p>{e(b)}</p></li>' for i, (a, b) in enumerate(items, 1))
    return f'''<section class="slide method">
  <div class="head"><div><p class="kicker">{e(k)} {pill}<span class="tag">Demo</span></p><h2>{e(h)}</h2></div><p class="sub">{e(sub)}</p></div>
  <ol class="steps">{lis}</ol>
  <div class="brandslot small"><span class="mark"></span><span>Your programme</span></div>
</section>'''

CSS = """:root{--bg:#f6f6f4;--ink:#141414;--mute:#62625e;--line:#e2e1dc;--accent:#7a4f25;--card:#fff}
*{box-sizing:border-box;margin:0;padding:0}
html,body{height:100%;background:var(--bg);color:var(--ink);overflow:hidden}
body{font-family:-apple-system,BlinkMacSystemFont,"Segoe UI","Helvetica Neue",Helvetica,Arial,system-ui,sans-serif;-webkit-font-smoothing:antialiased}
#deck{position:relative;width:100vw;height:100vh}
.slide{position:absolute;inset:0;padding:6vh 6vw 9vh;display:flex;flex-direction:column;opacity:0;visibility:hidden;transform:translateY(12px);transition:opacity .5s ease,transform .6s ease,visibility 0s linear .6s}
.slide.on{opacity:1;visibility:visible;transform:none;transition:opacity .5s ease,transform .6s ease,visibility 0s}
.kicker{font-size:13px;letter-spacing:.08em;text-transform:uppercase;color:var(--mute);font-weight:500;margin-bottom:14px;display:flex;align-items:center;gap:12px}
h1{font-size:clamp(44px,5.4vw,80px);line-height:1.03;letter-spacing:-.035em;font-weight:650}
h2{font-size:clamp(28px,2.6vw,40px);line-height:1.1;letter-spacing:-.025em;font-weight:620;max-width:21ch}
.lede{font-size:clamp(18px,1.5vw,22px);line-height:1.45;color:var(--mute);max-width:34em;margin-top:26px}
.head{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,1.15fr);gap:5vw;align-items:end;margin-bottom:3.2vh}
.sub{font-size:clamp(15px,1.15vw,17.5px);line-height:1.5;color:var(--mute);max-width:34em;padding-bottom:4px}
.win{flex:1;min-height:0;align-self:center;aspect-ratio:16/9.6;max-width:100%;background:#fff;border-radius:12px;overflow:hidden;border:1px solid #d6d5d0;display:flex;flex-direction:column}
.bar{height:38px;flex:none;display:flex;align-items:center;gap:14px;padding:0 14px;background:#ececea;border-bottom:1px solid #dcdcd8;font-size:12.5px;color:#55554f}
.dots{display:flex;gap:7px}.dots i{width:11px;height:11px;border-radius:50%;background:#d0cfca;display:block}
.addr{flex:1;text-align:center}.addr b{font-weight:600;color:#2a2a27;border:1px dashed #a8a7a0;border-radius:4px;padding:1px 6px;margin-right:2px}
.tag,.pill{font-size:11.5px;letter-spacing:.02em;text-transform:none;padding:3px 9px;border-radius:999px;border:1px solid #c9b79f;color:var(--accent);background:#fbf7f1;font-weight:550;white-space:nowrap}
.pill.next{border-color:#bdbcb5;color:#3d3d39;background:#fff}
.view{flex:1;min-height:0;overflow:hidden;position:relative}
.view img{display:block;width:100%;height:100%;object-fit:cover;object-position:top center;transform:scale(1);transition:transform 2.4s ease .5s}
.slide.on .view img{transform:scale(var(--z))}
.title,.close{justify-content:center}
.brandslot{display:inline-flex;align-items:center;gap:12px;align-self:flex-start;border:1px dashed #b3b2ab;border-radius:10px;padding:10px 16px 10px 12px;font-size:14px;color:#55554f;margin-bottom:6vh}
.brandslot .mark{width:22px;height:22px;border-radius:6px;border:1px dashed #9e9d96;background:#ecebe7}
.brandslot.small{margin:7vh 0 0}
.method .brandslot.small{margin:0 0 2vh}
.corner{position:absolute;top:6vh;right:6vw}
.foot{position:absolute;bottom:9vh;left:6vw;font-size:13px;color:var(--mute)}
.close h1{max-width:15ch}
.method .head{margin-bottom:6vh}
.steps{list-style:none;display:grid;grid-template-columns:repeat(4,1fr);gap:20px;margin:auto 0}
.steps li{background:var(--card);border:1px solid var(--line);border-radius:14px;padding:28px 26px 30px;min-height:230px}
.steps .n{display:inline-flex;width:28px;height:28px;border-radius:50%;border:1px solid var(--line);align-items:center;justify-content:center;font-size:13px;color:var(--mute);margin-bottom:24px}
.steps h3{font-size:19px;letter-spacing:-.01em;font-weight:620;margin-bottom:10px}
.steps p{font-size:15px;line-height:1.5;color:var(--mute)}
.progress{position:fixed;left:6vw;right:calc(6vw + 96px);bottom:4vh;display:flex;align-items:center;gap:16px;font-size:12px;color:var(--mute);font-variant-numeric:tabular-nums}
.count b{color:var(--ink);font-weight:600}
.track{flex:1;height:2px;background:var(--line);border-radius:2px;overflow:hidden}
#fill{display:block;height:100%;width:0;background:var(--ink);transition:width .5s ease}
.arrow{position:fixed;bottom:2.6vh;width:34px;height:34px;border-radius:50%;border:1px solid var(--line);background:#fff;color:#444;font-size:15px;cursor:pointer;opacity:0;transition:opacity .3s}
.arrow.prev{right:calc(6vw + 42px)}.arrow.nxt{right:6vw}
body:hover .arrow{opacity:1}
@media (prefers-reduced-motion:reduce){.slide,.slide.on,.view img,#fill{transition:opacity .01s!important;transform:none!important}.slide.on .view img{transform:none!important}}
@media (max-height:760px){.slide{padding-top:4.5vh}.head{margin-bottom:2.2vh}}"""
JS = """(function(){var s=[].slice.call(document.querySelectorAll('.slide')),i=0,cur=document.getElementById('cur'),fill=document.getElementById('fill');
function go(n){n=Math.max(0,Math.min(s.length-1,n));s[i].classList.remove('on');i=n;s[i].classList.add('on');cur.textContent=i+1;fill.style.width=((i+1)/s.length*100)+'%';if(history.replaceState)history.replaceState(null,'','#'+(i+1));}
var h=parseInt((location.hash||'').slice(1),10);i=(h>0&&h<=s.length)?h-1:0;s[i].classList.add('on');go(i);
document.addEventListener('keydown',function(e){var k=e.key;if(k==='ArrowRight'||k==='ArrowDown'||k===' '||k==='PageDown'||k==='Enter'){e.preventDefault();go(i+1)}else if(k==='ArrowLeft'||k==='ArrowUp'||k==='PageUp'||k==='Backspace'){e.preventDefault();go(i-1)}else if(k==='Home'){go(0)}else if(k==='End'){go(s.length-1)}});
document.querySelector('.prev').onclick=function(){go(i-1)};document.querySelector('.nxt').onclick=function(){go(i+1)};window.__go=go;})();"""

def build():
    slides = ['''<section class="slide title">
  <span class="tag corner">Demo workspace</span>
  <div class="brandslot"><span class="mark"></span><span>Your programme</span></div>
  <h1>Your programme,<br>run by an operator.</h1>
  <p class="lede">A short walkthrough of Operator AI. It works from your lessons and SOPs, does the groundwork for your students and team, and carries your name, not mine.</p>
  <p class="foot">Everything on screen is a demo workspace. The people, leads and businesses are fictional.</p>
</section>''']
    slides += [shot(*p) for p in SHOTS_PLAN]
    slides.append(cards(*GUARD))
    slides += [shot(*p) for p in SHOTS_PLAN2]
    slides.append(cards(*NEXT, pill='<span class="pill next">Next · not live yet</span>'))
    slides.append('''<section class="slide close">
  <span class="tag corner">Demo workspace</span>
  <p class="kicker">10 · Next step</p>
  <h1>Let’s run it on your programme.</h1>
  <p class="lede">A monthly retainer, with the terms agreed in writing, and a real client testimonial once it’s earned. Your lessons and SOPs, under your brand, and you see every output before anything goes anywhere.</p>
  <div class="brandslot small"><span class="mark"></span><span>Your programme</span></div>
</section>''')
    doc = f'''<!doctype html>
<html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<meta http-equiv="Content-Security-Policy" content="default-src 'none'; img-src data:; style-src 'unsafe-inline'; script-src 'unsafe-inline'">
<meta name="robots" content="noindex"><title>Operator AI · Walkthrough</title><style>{CSS}</style></head>
<body><main id="deck">{"".join(slides)}</main>
<nav class="progress" aria-hidden="true"><span class="count"><b id="cur">1</b> / {len(slides)}</span><span class="track"><span id="fill"></span></span></nav>
<button class="arrow prev" aria-label="Previous">&#8592;</button><button class="arrow nxt" aria-label="Next">&#8594;</button>
<script>{JS}</script></body></html>'''
    OUT.write_text(doc, encoding="utf-8")
    return doc, len(slides)

def check(doc):
    text = re.sub(r"data:image/webp;base64,[A-Za-z0-9+/=]+", "data:image/webp;base64,", doc)
    problems = []
    for rx, why in [(r"haynes|jeremy|fladlien|devin", "banned name"), (r"m\s?-?bang|jo[eë]l|\bdavid\b", "owner name"), (r"\$", "dollar sign"),
                    (r"gradient|blur\(|glow|text-shadow|box-shadow", "design rule"), (r"https?://|@import|<link|src=\"(?!data:)", "external load"),
                    (r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", "emoji")]:
        for m in re.finditer(rx, text, re.I): problems.append(f"{why}: {text[max(0, m.start()-40):m.end()+40]!r}")
    # every slide carries a Demo label
    for i, sec in enumerate(re.findall(r"<section.*?</section>", text, re.S), 1):
        if "Demo" not in re.sub(r"<p class=\"foot\">.*?</p>", "", sec): problems.append(f"slide {i}: no Demo label")
        if "Your programme" not in sec and "method" not in sec.split(">")[0]: pass
    return problems

def render(n):
    from playwright.sync_api import sync_playwright
    PREV.mkdir(exist_ok=True)
    for f in PREV.glob("slide_*.png"): f.unlink()
    with sync_playwright() as p:
        b = p.chromium.launch(executable_path="/usr/bin/google-chrome", args=["--no-sandbox"])
        pg = b.new_page(viewport={"width": 1440, "height": 900}); reqs = []
        pg.on("request", lambda r: not r.url.startswith(("file:", "data:")) and reqs.append(r.url))
        pg.goto(OUT.as_uri())
        for i in range(n):
            pg.evaluate(f"window.__go({i})"); pg.wait_for_timeout(3200)
            pg.screenshot(path=str(PREV / f"slide_{i+1:02d}.png"))
        b.close()
    return reqs

if __name__ == "__main__":
    doc, n = build()
    probs = check(doc)
    reqs = render(n)
    print(f"{OUT} {OUT.stat().st_size:,} bytes, {n} slides; external requests: {reqs or 'none'}")
    for p in probs: print("PROBLEM", p)
    sys.exit(1 if probs or reqs else 0)
