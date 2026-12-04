"""Server-rendered page styles (v5 "precision" design system, 3 Dec 2026, t909u). One source for the look of the pages FastAPI
renders itself (pricing, about, contact, legal pages, the Whop checkout wrapper, refusal and 404 pages), matching the app's
tokens in web/src/index.css: near-black neutral surfaces, hairline borders, one signal accent, Geist when the browser has it
(self-hosted by the app; these pages' CSP loads no fonts, so they fall back to the system grotesk), mono labels.
Pure CSS strings: no gradients, no glow, no external requests (these pages run under default-src 'none')."""

FONT = "'Geist Variable','Geist',Inter,-apple-system,BlinkMacSystemFont,'Segoe UI',Roboto,system-ui,sans-serif"
MONO = "'Geist Mono Variable','Geist Mono',ui-monospace,'SF Mono',Menlo,Consolas,monospace"

_BASE = (
    ":root{color-scheme:dark;--bg:#09090b;--card:#111113;--pop:#151517;--fg:#ededef;--mut:#8f9198;--bd:#222226;--rule:#2a2a2f;--sig:#ff6b2c;--ok:#3ecf8e;--warn:#f2b14c}"
    f"html{{background:var(--bg)}}body{{font:15px/1.6 {FONT};color:var(--fg);background:var(--bg);-webkit-font-smoothing:antialiased;letter-spacing:-.006em}}"
    "a{color:var(--fg);text-decoration:underline;text-decoration-color:rgba(237,237,239,.3);text-underline-offset:3px}a:hover{text-decoration-color:var(--sig)}"
    ":focus-visible{outline:2px solid var(--sig);outline-offset:2px}::selection{background:rgba(255,107,44,.3)}"
    "h1{font-weight:600;letter-spacing:-.035em;line-height:1.1}h2{font-weight:600;letter-spacing:-.02em;line-height:1.25}"
    "b,strong{font-weight:600}.muted,.m{color:var(--mut);font-size:13.5px}"
    f"code{{font-family:{MONO};font-size:.88em;background:var(--pop);border:1px solid var(--bd);padding:1px 5px;border-radius:4px}}"
)

LEGAL_CSS = (
    _BASE
    + "body{max-width:760px;margin:0 auto;padding:28px 22px 64px}"
    + "nav.muted{display:flex;flex-wrap:wrap;gap:4px 2px;padding:10px 0 18px;border-bottom:1px solid var(--bd);margin-bottom:28px;font-size:13px}"
    + "nav a,footer a{margin-right:14px;display:inline-block;min-height:24px;color:var(--mut);text-decoration:none}nav a:hover,footer a:hover{color:var(--fg)}"
    + "h1{font-size:34px;margin:8px 0 6px}h2{font-size:19px;margin:36px 0 10px;padding-top:20px;border-top:1px solid var(--bd)}"
    + "p,li{color:#d4d5da}main>p.muted:first-child{display:flex;flex-wrap:wrap;gap:2px 0}"
    + ".draft{border:1px solid rgba(242,177,76,.45);background:rgba(242,177,76,.08);color:#f6d8a6;padding:12px 16px;border-radius:10px;margin:16px 0}"
    + ".ph{background:rgba(242,177,76,.18);color:#f6d8a6;padding:0 4px;border-radius:3px;font-weight:600}"
    + "footer{margin-top:48px;border-top:1px solid var(--bd);padding-top:14px;font-size:13px}"
    + "body{overflow-wrap:anywhere}.tw{overflow-x:auto;max-width:100%;border:1px solid var(--bd);border-radius:12px;background:var(--card);margin:14px 0}"
    + "table{border-collapse:collapse;font-size:14px;width:100%}td,th{border-bottom:1px solid var(--bd);padding:10px 14px;text-align:left;vertical-align:top}"
    + f"th{{font-family:{MONO};font-size:11px;font-weight:500;letter-spacing:.06em;text-transform:uppercase;color:var(--mut);background:var(--pop)}}tr:last-child td{{border-bottom:0}}"
    + "blockquote{border-left:2px solid var(--sig);margin:10px 0;padding:4px 14px;color:#c4c6cc}"
    # pricing / join buttons
    + "a.btn,a.b{display:inline-flex;align-items:center;gap:8px;min-height:44px;padding:0 18px;margin:6px 8px 6px 0;border-radius:10px;background:var(--sig);color:#160b05;"
      "text-decoration:none;font-weight:600;box-shadow:inset 0 1px 0 rgba(255,255,255,.3)}a.btn:hover,a.b:hover{background:#ff7f4a}"
    + "a.btn+a.btn,#join a.btn:nth-of-type(2){background:var(--fg);color:var(--bg)}"
    + "#join{margin:18px 0 6px}#price-monthly,#price-yearly{font-variant-numeric:tabular-nums;font-weight:600;color:var(--fg)}"
    + "@media (max-width:640px){body{padding:20px 16px 48px}h1{font-size:28px}a.btn{width:100%;justify-content:center;margin-right:0}}"
)

CHECKOUT_CSS = (
    _BASE
    + "body{margin:0}main{max-width:600px;margin:0 auto;padding:28px 18px 56px}"
    + "main>p.muted:first-child{padding-bottom:16px;border-bottom:1px solid var(--bd);margin:0 0 26px}main>p.muted:first-child a{color:var(--mut);text-decoration:none}"
    + "h1{font-size:28px;margin:0 0 8px}#price{font-size:16px;color:#d4d5da}#price b{color:var(--fg);font-variant-numeric:tabular-nums}"
    # Whop's checkout iframe draws a light form; it sits on its own light card so it reads as one deliberate surface
    + ".card{background:#fff;color:#0b0b0d;border:1px solid var(--bd);border-radius:14px;padding:18px;margin-top:20px;box-shadow:0 0 0 1px rgba(255,255,255,.04),0 24px 64px -16px rgba(0,0,0,.8)}"
    + ".card a{color:#0b0b0d}#not-open{background:var(--card);color:var(--fg)}#not-open a{color:var(--fg)}"
    + "#checkout{min-height:420px}"
)

REFUSAL_CSS = (
    _BASE
    + "body{max-width:560px;margin:0 auto;padding:96px 22px}h1{font-size:28px;margin:10px 0 8px}p{color:#c4c6cc}"
    + "a.b{display:inline-flex;align-items:center;margin-top:14px;min-height:44px;padding:0 18px;border-radius:10px;background:var(--sig);color:#160b05;text-decoration:none;font-weight:600}"
)

PAYWALL_CSS = (
    _BASE
    + "body{margin:0;min-height:100vh;background-image:url(\"data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='48' height='48'%3E%3Cpath d='M48 0H0v48' fill='none' stroke='%23ffffff' stroke-opacity='.045'/%3E%3C/svg%3E\");background-size:48px 48px}"
    + "main{max-width:520px;margin:10vh auto 48px;padding:32px 28px;background:var(--card);border:1px solid var(--bd);border-radius:16px;"
      "box-shadow:inset 0 1px 0 rgba(255,255,255,.045),0 32px 80px -24px rgba(0,0,0,.85)}"
    + f"main>p.muted:first-child{{font-family:{MONO};font-size:11px;letter-spacing:.06em;text-transform:uppercase;padding-bottom:16px;border-bottom:1px solid var(--bd);margin:0 0 22px}}"
    + "h1{font-size:30px;margin:0 0 10px}p{color:#d4d5da}#join{display:grid;gap:10px;margin:22px 0}#join p{margin:0}"
    + ".btn{display:flex;justify-content:center;align-items:center;min-height:46px;padding:0 18px;border-radius:10px;background:var(--sig);color:#160b05;"
      "text-decoration:none;font-weight:600;box-shadow:inset 0 1px 0 rgba(255,255,255,.3)}.btn:hover{background:#ff7f4a}"
    + ".btn.alt{background:transparent;color:var(--fg);box-shadow:inset 0 0 0 1px var(--rule)}.btn.alt:hover{background:rgba(255,255,255,.05)}"
    + "button{background:none;border:0;color:var(--mut);text-decoration:underline;text-underline-offset:3px;cursor:pointer;font:inherit;padding:0}button:hover{color:var(--fg)}"
    + "@media (max-width:560px){main{margin:16px 12px;padding:24px 18px}h1{font-size:26px}}"
)
