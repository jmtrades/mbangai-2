"""Server-rendered page styles (v6 "engraved metal", 4 Dec 2026, Junior t913u/t914u: black and platinum gold, direction C).
One source for the look of the pages FastAPI renders itself (pricing, about, contact, legal pages, the Whop checkout wrapper,
the membership paywall, refusal and 404 pages), matching the app's tokens in web/src/index.css: true-black layered surfaces,
champagne/platinum gold as the one accent, brushed-metal gradient ONLY on display headings and the primary button, calm flat
body text. These pages' CSP loads no fonts, so they use the system grotesk (Unbounded/Manrope when the visitor has them).
Pure CSS strings: no glow, no external requests (these pages run under default-src 'none')."""

FONT = "'Manrope Variable','Manrope',Inter,-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,system-ui,sans-serif"
DISPLAY = "'Unbounded Variable','Unbounded'," + FONT
MONO = "'Geist Mono Variable','Geist Mono',ui-monospace,'SF Mono',Menlo,Consolas,monospace"
METAL = "linear-gradient(100deg,#8e7d55 0%,#efe3c2 22%,#b5a274 40%,#f6edd4 55%,#a08d5f 72%,#d9c79b 100%)"

_BASE = (
    ":root{color-scheme:dark;--bg:#030303;--card:#0b0b0a;--pop:#111110;--fg:#ebe6da;--mut:#948d80;--bd:#1f1d19;--rule:#2b2820;--sig:#d4c29a;--ok:#8ccf9f;--warn:#e8b960}"
    f"html{{background:var(--bg)}}body{{font:15px/1.6 {FONT};color:var(--fg);background:var(--bg);-webkit-font-smoothing:antialiased}}"
    "a{color:var(--fg);text-decoration:underline;text-decoration-color:rgba(212,194,154,.35);text-underline-offset:3px}a:hover{text-decoration-color:var(--sig)}"
    ":focus-visible{outline:2px solid var(--sig);outline-offset:2px}::selection{background:rgba(212,194,154,.3)}"
    f"h1{{font-family:{DISPLAY};font-weight:300;letter-spacing:-.02em;line-height:1.12}}h2{{font-weight:600;letter-spacing:-.01em;line-height:1.25}}"
    f"h1{{background-image:{METAL};-webkit-background-clip:text;background-clip:text;color:transparent;-webkit-text-fill-color:transparent}}"
    "@media (forced-colors:active){h1{background:none;color:CanvasText;-webkit-text-fill-color:CanvasText}}"
    "b,strong{font-weight:600}.muted,.m{color:var(--mut);font-size:13.5px}"
    f"code{{font-family:{MONO};font-size:.88em;background:var(--pop);border:1px solid var(--bd);padding:1px 5px;border-radius:4px}}"
)
# the one brushed-metal button (dark text keeps >= 4.5:1 on the darkest stop)
_METAL_BTN = f"background:{METAL};color:#14110a;box-shadow:inset 0 1px 0 rgba(255,246,220,.85),inset 0 -1px 0 rgba(80,68,40,.6);text-decoration:none;font-weight:700;letter-spacing:.04em"

LEGAL_CSS = (
    _BASE
    + "body{max-width:760px;margin:0 auto;padding:28px 22px 64px}"
    + "nav.muted{display:flex;flex-wrap:wrap;gap:4px 2px;padding:10px 0 18px;border-bottom:1px solid var(--bd);margin-bottom:28px;font-size:13px}"
    + "@media(max-width:540px){body{padding:14px 18px 48px}nav.muted{flex-wrap:nowrap;align-items:center;gap:16px;overflow-x:auto;white-space:nowrap;padding:0;margin:0 0 12px}nav.muted a{flex:none;display:flex;align-items:center;min-height:44px;margin:0}}"
    + "nav a,footer a{margin-right:14px;display:inline-block;min-height:24px;color:var(--mut);text-decoration:none}nav a:hover,footer a:hover{color:var(--fg)}"
    + "h1{font-size:34px;margin:8px 0 6px}h2{font-size:19px;margin:36px 0 10px;padding-top:20px;border-top:1px solid var(--bd)}"
    + "p,li{color:#d6d0c4}main>p.muted:first-child{display:flex;flex-wrap:wrap;gap:2px 0}"
    + ".draft{border:1px solid rgba(242,177,76,.45);background:rgba(242,177,76,.08);color:#f6d8a6;padding:12px 16px;border-radius:10px;margin:16px 0}"
    + ".ph{background:rgba(242,177,76,.18);color:#f6d8a6;padding:0 4px;border-radius:3px;font-weight:600}"
    + "footer{margin-top:48px;border-top:1px solid var(--bd);padding-top:14px;font-size:13px}"
    + "body{overflow-wrap:anywhere}.tw{overflow-x:auto;max-width:100%;border:1px solid var(--bd);border-radius:12px;background:var(--card);margin:14px 0}"
    + "table{border-collapse:collapse;font-size:14px;width:100%}td,th{border-bottom:1px solid var(--bd);padding:10px 14px;text-align:left;vertical-align:top}"
    + f"th{{font-family:{MONO};font-size:11px;font-weight:500;letter-spacing:.06em;text-transform:uppercase;color:var(--mut);background:var(--pop)}}tr:last-child td{{border-bottom:0}}"
    + "blockquote{border-left:2px solid var(--sig);margin:10px 0;padding:4px 14px;color:#c6bfb1}"
    # pricing / join buttons
    + "a.btn,a.b{display:inline-flex;align-items:center;gap:8px;min-height:44px;padding:0 20px;margin:6px 8px 6px 0;border-radius:8px;box-sizing:border-box;max-width:100%;text-align:center;" + _METAL_BTN + "}a.btn:hover,a.b:hover{filter:brightness(1.06)}"
    + "a.btn+a.btn,#join a.btn:nth-of-type(2){background:transparent;color:var(--sig);box-shadow:inset 0 0 0 1px #5d5236}"
    + "#join{margin:18px 0 6px}#price-monthly,#price-yearly{font-variant-numeric:tabular-nums;font-weight:600;color:var(--fg)}"
    + "@media (max-width:640px){body{padding:20px 16px 48px}h1{font-size:28px}a.btn{width:100%;justify-content:center;margin-right:0}}"
    + "@media (max-width:520px){body{padding-top:max(64px,calc(env(safe-area-inset-top,0px) + 56px))}}"
)

CHECKOUT_CSS = (
    _BASE
    + "body{margin:0}main{max-width:600px;margin:0 auto;padding:28px 18px 56px}"
    + "@media (max-width:520px){main{padding-top:max(64px,calc(env(safe-area-inset-top,0px) + 56px))}}"
    + "main>p.muted:first-child{padding-bottom:16px;border-bottom:1px solid var(--bd);margin:0 0 26px}main>p.muted:first-child a{color:var(--mut);text-decoration:none}"
    + "h1{font-size:28px;margin:0 0 8px}#price{font-size:16px;color:#d6d0c4}#price b{color:var(--fg);font-variant-numeric:tabular-nums}"
    # Whop's checkout iframe draws a light form; it sits on its own light card so it reads as one deliberate surface
    + ".card{background:#fff;color:#0b0b0d;border:1px solid #5d5236;border-radius:14px;padding:18px;margin-top:20px;box-shadow:0 0 0 1px rgba(255,255,255,.04),0 24px 64px -16px rgba(0,0,0,.8)}"
    + ".card a{color:#0b0b0d}#not-open{background:var(--card);color:var(--fg)}#not-open a{color:var(--fg)}"
    + "#checkout{min-height:420px}"
)

REFUSAL_CSS = (
    _BASE
    + "body{max-width:560px;margin:0 auto;padding:96px 22px}h1{font-size:28px;margin:10px 0 8px}p{color:#c6bfb1}"
    + "a.b{display:inline-flex;align-items:center;margin-top:14px;min-height:44px;padding:0 20px;border-radius:8px;" + _METAL_BTN + "}"
)

PAYWALL_CSS = (
    _BASE
    + "body{margin:0;min-height:100vh}"
    # a small engraved seal (concentric hairlines, no image) above the panel: the membership mark
    + "main{position:relative;max-width:520px;margin:14vh auto 48px;padding:40px 30px 30px;background:var(--card);border:1px solid #2b2820;border-radius:16px;"
      "box-shadow:inset 0 1px 0 rgba(255,240,205,.06),0 40px 90px -30px rgba(0,0,0,.9)}"
    + f"main::before{{content:'M';position:absolute;top:-26px;left:30px;width:50px;height:50px;border-radius:50%;display:grid;place-items:center;font:500 18px {DISPLAY};"
      f"color:#14110a;background:{METAL};box-shadow:0 0 0 5px var(--bg),0 0 0 6px #2b2820,inset 0 1px 0 rgba(255,246,220,.85)}}"
    + f"main>p.muted:first-child{{font-family:{MONO};font-size:11px;letter-spacing:.14em;text-transform:uppercase;padding-bottom:16px;border-bottom:1px solid var(--bd);margin:0 0 22px}}"
    + "h1{font-size:30px;margin:0 0 12px}p{color:#d6d0c4}#join{display:grid;gap:10px;margin:24px 0}#join p{margin:0}"
    + ".btn{display:flex;justify-content:center;align-items:center;min-height:48px;padding:0 18px;border-radius:8px;" + _METAL_BTN + "}.btn:hover{filter:brightness(1.06)}"
    + ".btn.alt{background:transparent;color:var(--sig);box-shadow:inset 0 0 0 1px #5d5236}.btn.alt:hover{background:rgba(212,194,154,.06)}"
    + "button{background:none;border:0;color:var(--mut);text-decoration:underline;text-underline-offset:3px;cursor:pointer;font:inherit;padding:0}button:hover{color:var(--fg)}"
    + "html,body{overflow-x:hidden}main,input,button,a.btn,#claim-box{box-sizing:border-box}"
    + "#claim-box,#claim-box p,#claim-box input{max-width:100%;overflow-wrap:anywhere}"
    + "@media (max-width:520px){main{margin:max(64px,calc(env(safe-area-inset-top,0px) + 56px)) 12px 24px;padding:36px 18px 22px}h1{font-size:25px}"
      "#claim-box input{display:block;width:100%;margin:0 0 10px}#claim-box button{min-height:44px}}"
)
