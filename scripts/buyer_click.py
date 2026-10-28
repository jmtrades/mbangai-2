"""Headless buyer click-through over the PUBLIC URL: new buyer signs up with an invite, runs the setup wizard, adds knowledge,
invites a setter/coach/student who join with codes, then every role's screens are opened and scanned (console errors, error boxes,
owner-name / course leaks). Also the sample workspace per role and a cross-tenant leak test with a second buyer.
Passwords are generated here and never printed. Usage: .venv/bin/python scripts/buyer_click.py BASE OUTDIR INVITE_FILE INVITE_FILE2"""
import json, re, secrets, sys, time
from pathlib import Path
from playwright.sync_api import sync_playwright
BASE, OUT = sys.argv[1].rstrip("/"), Path(sys.argv[2]); INV1, INV2 = (Path(x).read_text().strip() for x in sys.argv[3:5])
OUT.mkdir(parents=True, exist_ok=True)
LEAK = re.compile(r"m-?bang|haynes|fladlien|devin\b|junior|jmtrades|juniorcontentai|/workspace/course|transcripts/|OWNERONLY", re.I)
WATCH = re.compile(r"\b(pitch|demo student|fictional|lesson \d|module \d|the course)\b", re.I)
HDR = {"ngrok-skip-browser-warning": "1"}
R = {"steps": [], "issues": [], "screens": {}, "shots": []}
stamp = time.strftime("%H%M%S"); UNIQ = f"zephyrquill{secrets.token_hex(3)}"
def pw(): return "Qa-" + secrets.token_urlsafe(18)
def note(kind, **k): R["issues"].append({"kind": kind, **k}); print("ISSUE", kind, json.dumps(k)[:300])
def shot(page, name):
    p = OUT / f"{name}.png"; page.screenshot(path=str(p), full_page=True); R["shots"].append(str(p))
def scan(page, who, key):
    page.wait_for_timeout(600)
    try: page.wait_for_function("() => !document.querySelector('[aria-busy]') && !document.querySelector('.animate-pulse')", timeout=15000)
    except Exception: pass
    txt = page.inner_text("body"); errs = [e.inner_text()[:200] for e in page.query_selector_all("[role=alert]")]
    m = LEAK.search(txt); w = sorted(set(x.group(0).lower() for x in WATCH.finditer(txt)))
    R["screens"].setdefault(who, {})[key] = {"alerts": errs, "leak": m.group(0) if m else None, "watch": w, "chars": len(txt)}
    if m: note("LEAK", who=who, screen=key, match=m.group(0), ctx=txt[max(0, m.start() - 80): m.end() + 80])
    if errs: note("alert", who=who, screen=key, text=errs)
    if len(txt) < 200: note("thin", who=who, screen=key, chars=len(txt))
    return txt
def ctx(b):
    c = b.new_context(viewport={"width": 1360, "height": 900}, extra_http_headers=HDR); p = c.new_page()
    p.on("console", lambda m: m.type == "error" and R.setdefault("console", []).append(m.text[:200]))
    p.on("pageerror", lambda e: note("pageerror", text=str(e)[:300]))
    return c, p
def feats(page): return page.evaluate("() => fetch('/api/me',{credentials:'same-origin'}).then(r=>r.json())")
def visit_all(page, who, prefix):
    me = feats(page); R.setdefault("me", {})[who] = {"role": me["user"]["role"], "features": me["features"], "tenant": me.get("tenant")}
    links = page.eval_on_selector_all("nav a[href^='#/'], aside a[href^='#/'], nav button[data-key]", "els => els.map(e => e.getAttribute('href') || e.dataset.key)")
    keys = [l.replace("#/", "") for l in links if l] or []
    if not keys: note("nonav", who=who)
    for k in dict.fromkeys(keys):
        page.goto(f"{BASE}/#/{k}"); scan(page, who, k); shot(page, f"{prefix}_{k}")
    return keys
def wait_app(page):
    page.wait_for_selector("nav, aside", timeout=30000); page.wait_for_timeout(800)

with sync_playwright() as pw_:
    b = pw_.chromium.launch(executable_path="/usr/bin/google-chrome", headless=True)
    # 1 landing
    c, p = ctx(b); p.goto(BASE + "/"); p.wait_for_selector("text=Sign in"); p.wait_for_timeout(1500); scan(p, "public", "signin"); shot(p, "01_landing_signin")
    for t in ("signup", "join", "request", "sample", "help", "terms", "privacy"):
        p.goto(f"{BASE}/#/{t}"); p.wait_for_timeout(700); scan(p, "public", t); shot(p, f"01_landing_{t}")
    # 2 signup buyer A
    A = {"user": f"qa-owner-{stamp}", "pw": pw(), "biz": f"Brightpath Fitness QA {stamp}"}
    p.goto(f"{BASE}/#/signup"); p.wait_for_selector("[aria-label='Invite code']")
    p.fill("[aria-label='Invite code']", INV1); p.fill("[aria-label='Business name']", A["biz"]); p.fill("[aria-label='Your name']", "Alex QA")
    p.fill("[aria-label='Choose a username']", A["user"]); p.fill("[aria-label='Choose a password']", A["pw"])
    shot(p, "02_signup_filled_terms_unticked")
    p.click("text=Create my workspace"); p.wait_for_timeout(1200)
    if not p.query_selector("[role=alert]"): note("signup_without_terms_not_blocked")
    p.check("input[type=checkbox]"); p.click("text=Create my workspace"); wait_app(p)
    R["steps"].append(("signup", p.url)); scan(p, "ownerA", "first_landing"); shot(p, "03_owner_first_landing_setup")
    # 3 wizard
    p.fill("text=Your offer >> xpath=following::textarea[1]", "A 12-week online strength programme for busy parents: three home sessions a week, weekly check-in call, nutrition basics.")
    p.fill("text=Ideal client >> xpath=following::textarea[1]", "Parents aged 30 to 50 who want to get stronger at home. Not for competitive athletes or people needing medical rehab.")
    p.fill("text=Price point >> xpath=following::input[1]", "£900 programme"); p.click("text=Save and continue"); p.wait_for_timeout(1500)
    scan(p, "ownerA", "wizard_voice"); shot(p, "04_wizard_voice")
    p.fill("text=Speaking style >> xpath=following::textarea[1]", "Warm, direct, short sentences, British spelling.")
    p.click("text=Save and continue"); p.wait_for_timeout(1500); scan(p, "ownerA", "wizard_knowledge"); shot(p, "05_wizard_knowledge")
    p.fill("form[aria-label='Add knowledge'] input >> nth=0", "Missed sessions policy")
    p.fill("form[aria-label='Add knowledge'] textarea", f"If a client misses two sessions in a week, the coach sends a short check-in message the next morning and offers a 20 minute catch-up session. The code word for this policy is {UNIQ}. Never shame the client; ask what got in the way and agree one small next step.")
    p.click("text=Add to knowledge"); p.wait_for_timeout(2000); shot(p, "06_wizard_knowledge_added")
    if not p.query_selector("text=It's searchable now"): note("kb_add_no_confirm", text=p.inner_text("form[aria-label='Add knowledge']")[:300])
    p.click("text=Done, next step"); p.wait_for_timeout(1500); scan(p, "ownerA", "wizard_integrations")
    btn = p.query_selector("text=Add key")
    if btn: btn.click(); p.wait_for_timeout(500)
    shot(p, "07_wizard_integrations")
    p.click("text=Done, next step"); p.wait_for_timeout(1500); scan(p, "ownerA", "wizard_team"); shot(p, "08_wizard_team")
    codes = {}
    for role, name in (("setter", "Sam Setter QA"), ("coach", "Casey Coach QA"), ("student", "Sky Student QA")):
        p.select_option("form[aria-label='Invite someone'] select", role); p.fill("form[aria-label='Invite someone'] input >> nth=0", name)
        p.click("text=Create join code"); p.wait_for_selector("[data-testid=join-code]"); p.wait_for_timeout(500)
        codes[role] = p.inner_text("[data-testid=join-code]")
    shot(p, "09_wizard_team_code_shown_REDACT"); p.evaluate("() => document.querySelectorAll('[data-testid=join-code]').forEach(e => e.textContent='•••• (shown once)')"); shot(p, "09_wizard_team_code")
    p.click("text=Mark this step done"); p.wait_for_timeout(1200); p.click("text=Finish setup"); p.wait_for_timeout(2500)
    R["steps"].append(("finish", p.url)); scan(p, "ownerA", "after_finish"); shot(p, "10_owner_after_finish")
    (OUT / "09_wizard_team_code_shown_REDACT.png").unlink(missing_ok=True); R["shots"] = [s for s in R["shots"] if "REDACT" not in s]
    visit_all(p, "ownerA", "11_owner")
    # coach Q&A in owner A citing own KB
    p.goto(f"{BASE}/#/coach"); p.wait_for_timeout(1500)
    ta = p.query_selector("textarea")
    if ta:
        ta.fill("A client missed two sessions this week. What should the coach do?"); p.click("button:has-text('Ask')")
        p.wait_for_timeout(9000); t = scan(p, "ownerA", "coach_answer"); shot(p, "12_owner_coach_answer")
        if "missed" not in t.lower() and "catch-up" not in t.lower(): note("coach_no_kb_cite", text=t[-600:])
    c.close()
    # 4 team joins
    def join(role, name):
        cc, pp = ctx(b); u = f"qa-{role}-{stamp}"
        pp.goto(f"{BASE}/#/join"); pp.wait_for_selector("[aria-label='Join code']"); pp.fill("[aria-label='Join code']", codes[role])
        pp.fill("[aria-label='Your name']", name); pp.fill("[aria-label='Choose a username']", u); pp.fill("[aria-label='Choose a password']", pw())
        pp.click("text=Join workspace"); wait_app(pp); scan(pp, role, "first_landing"); shot(pp, f"20_{role}_first_landing")
        return cc, pp
    for role, name in (("setter", "Sam Setter QA"), ("coach", "Casey Coach QA"), ("student", "Sky Student QA")):
        cc, pp = join(role, name); visit_all(pp, role, f"21_{role}")
        if role == "student":
            pp.goto(f"{BASE}/#/coach"); pp.wait_for_timeout(1500); ta = pp.query_selector("textarea")
            if ta: ta.fill("I missed two sessions this week, what happens now?"); pp.click("button:has-text('Ask')"); pp.wait_for_timeout(9000); scan(pp, role, "coach_answer"); shot(pp, "22_student_coach_answer")
            pp.goto(f"{BASE}/#/checkin"); pp.wait_for_timeout(1500)
            ins = pp.query_selector_all("form input[inputmode=numeric]")
            for i, x in enumerate(ins): x.fill(str(i + 1))
            pp.click("fieldset button:has-text('4')"); pp.fill("form textarea", "Busy week at work, hard to fit sessions in.")
            pp.click("text=Submit check-in"); pp.wait_for_timeout(4000); scan(pp, role, "checkin_submitted"); shot(pp, "23_student_checkin_submitted")
            pp.goto(f"{BASE}/#/reviewer"); pp.wait_for_timeout(1500); ta = pp.query_selector("textarea")
            if ta: ta.fill("Headline: Get stronger at home in 12 weeks. Three 30 minute sessions a week, built around school runs. Book a free call to see if it fits."); pp.click("button:has-text('Review')"); pp.wait_for_timeout(12000); scan(pp, role, "review_result"); shot(pp, "24_student_review_result")
            # student must not reach owner screens
            for k in ("command", "team", "knowledge", "students", "leads", "setup", "billing"):
                pp.goto(f"{BASE}/#/{k}"); pp.wait_for_timeout(900)
                if f"#/{k}" in pp.url and pp.query_selector(f"nav a[href='#/{k}']"): note("student_sees", screen=k)
            st = pp.evaluate("() => Promise.all(['/api/students','/api/leads','/api/tenant/team','/api/tenant/kb','/api/dashboard'].map(u => fetch(u).then(r => [u, r.status])))")
            R["student_api"] = st
        if role == "setter":
            pp.goto(f"{BASE}/#/leads"); pp.wait_for_timeout(2000); scan(pp, role, "leads"); shot(pp, "25_setter_leads")
        cc.close()
    # 5 sample workspace, each role
    for role in ("owner", "setter", "coach", "student"):
        cc, pp = ctx(b); pp.goto(f"{BASE}/#/sample"); pp.wait_for_selector("text=Owner view"); pp.click(f"text={role.capitalize()} view"); wait_app(pp)
        t = scan(pp, f"sample-{role}", "first_landing"); shot(pp, f"30_sample_{role}_landing")
        if "EXAMPLE DATA" not in t: note("sample_unlabelled", role=role)
        visit_all(pp, f"sample-{role}", f"31_sample_{role}")
        if role == "owner":
            r = pp.evaluate("() => fetch('/api/tenant/setup',{method:'POST',headers:{'content-type':'application/json'},body:JSON.stringify({step:'business',data:{name:'hacked'}})}).then(r=>r.status)")
            R["sample_write_status"] = r
            if r < 400: note("sample_writable", status=r)
        cc.close()
    # 6 cross-tenant: buyer B
    cc, pp = ctx(b); B = {"user": f"qa-ownerb-{stamp}", "pw": pw()}
    pp.goto(f"{BASE}/#/signup"); pp.wait_for_selector("[aria-label='Invite code']"); pp.fill("[aria-label='Invite code']", INV2); pp.fill("[aria-label='Business name']", f"Second Studio QA {stamp}")
    pp.fill("[aria-label='Your name']", "Blake QA"); pp.fill("[aria-label='Choose a username']", B["user"]); pp.fill("[aria-label='Choose a password']", B["pw"]); pp.check("input[type=checkbox]")
    pp.click("text=Create my workspace"); wait_app(pp); shot(pp, "40_buyerB_landing")
    probe = pp.evaluate("""(u) => Promise.all([
      fetch('/api/tenant/kb').then(r=>r.json()), fetch('/api/search?q='+u).then(r=>r.status===200?r.json():{status:r.status}),
      fetch('/api/students').then(r=>r.json()), fetch('/api/tenant/team').then(r=>r.json()), fetch('/api/leads').then(r=>r.json()),
      fetch('/api/corpus').then(r=>r.json()), fetch('/api/me').then(r=>r.json())])""", UNIQ)
    s = json.dumps(probe)
    R["cross"] = {"buyerB_sees_A_secret": UNIQ in s, "buyerB_sees_A_name": A["biz"] in s or A["user"] in s, "leak": bool(LEAK.search(s)), "kb_docs": len(probe[0].get("docs", []))}
    for k in ("buyerB_sees_A_secret", "buyerB_sees_A_name", "leak"):
        if R["cross"][k]: note("CROSS_TENANT", what=k)
    owner_paths = pp.evaluate("() => Promise.all(['/api/live/summary','/api/owner/buyers','/api/scorecard','/api/kb_import/status','/api/console','/api/evals','/classic/'].map(u => fetch(u).then(r => [u, r.status])))")
    R["cross"]["owner_paths"] = owner_paths
    for u, st in owner_paths:
        if st == 200 and u != "/classic/": note("owner_path_open", path=u)
    # A's owner login via normal sign-in, then read B? (forge B's tenant prefix with A's cookie)
    ck = [x for x in cc.cookies() if x["name"] == "opai_session"]
    if ck:
        tok = ck[0]["value"]; parts = tok.split(".")
        forged = ".".join([parts[0], "sample-studio"] + parts[2:]) if len(parts) >= 3 else tok
        cc.add_cookies([{**ck[0], "value": forged}]); r = pp.evaluate("() => fetch('/api/tenant/kb').then(r=>r.status)")
        R["cross"]["forged_prefix_status"] = r
        if r == 200: note("forged_prefix_accepted")
    cc.close()
    # 7 buyer A signs in again through normal sign-in
    cc, pp = ctx(b); pp.goto(BASE + "/"); pp.wait_for_selector("[aria-label='Username']"); pp.fill("[aria-label='Username']", A["user"]); pp.fill("[aria-label='Password']", A["pw"])
    pp.click("button[type=submit]:has-text('Sign in')"); wait_app(pp); scan(pp, "ownerA", "relogin"); shot(pp, "50_ownerA_relogin")
    cc.close(); b.close()
R["console"] = sorted(set(R.get("console", [])))[:40]
(OUT / "buyer_click.json").write_text(json.dumps(R, indent=1, default=str))
print("DONE issues:", len(R["issues"]), "shots:", len(R["shots"]))
