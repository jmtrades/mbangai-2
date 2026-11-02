"""Runs INSIDE the member's sandbox (python3 -I /opt/apc/browse_job.py '<json>'). Headless Chrome, read-only:
- the only way out is 127.0.0.1:3128 -> /run/apc/proxy.sock -> the app's guarded egress proxy (public sites, ports 80/443);
- every request that isn't GET/HEAD (form posts, XHR writes, beacons) is aborted unless the job carries an approved submit;
- no downloads, no service workers, no permissions, no saved logins (fresh profile in /tmp, wiped with the sandbox).
Prints one JSON line: {"pages": [...], "blocked": [...]}"""
import json, os, socket, sys, threading, time, re

def forwarder():
    srv = socket.socket(); srv.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1); srv.bind(("127.0.0.1", 3128)); srv.listen(64)
    def pipe(a, b):
        try:
            while True:
                d = a.recv(65536)
                if not d: break
                b.sendall(d)
        except OSError: pass
        finally:
            for s in (a, b):
                try: s.shutdown(socket.SHUT_RDWR)
                except OSError: pass
    while True:
        c, _ = srv.accept()
        u = socket.socket(socket.AF_UNIX)
        try: u.connect("/run/apc/proxy.sock")
        except OSError: c.close(); continue
        threading.Thread(target=pipe, args=(c, u), daemon=True).start(); threading.Thread(target=pipe, args=(u, c), daemon=True).start()

def main():
    job = json.loads(sys.argv[1]); actions = job.get("actions") or []; allow_submit = bool(job.get("allow_submit"))
    if os.environ.get("APC_PROXY"): threading.Thread(target=forwarder, daemon=True).start(); time.sleep(0.2)
    from playwright.sync_api import sync_playwright
    os.makedirs("out", exist_ok=True)
    out, blocked = [], []
    with sync_playwright() as pw:
        b = pw.chromium.launch(executable_path="/opt/google/chrome/chrome", headless=True,
            args=["--no-sandbox", "--disable-dev-shm-usage", "--disable-gpu", "--mute-audio", "--disable-extensions", "--no-first-run",
                  "--disable-background-networking", "--disable-sync", "--disable-component-update", "--disable-domain-reliability", "--no-pings", "--disable-client-side-phishing-detection", "--disable-features=OptimizationHints,MediaRouter,Translate,AutofillServerCommunication,InterestFeedContentSuggestions,CertificateTransparencyComponentUpdater", "--metrics-recording-only", "--no-default-browser-check", "--proxy-server=http://127.0.0.1:3128",
                  "--host-resolver-rules=MAP * ~NOTFOUND , EXCLUDE 127.0.0.1", "--js-flags=--max-old-space-size=256"])
        ctx = b.new_context(viewport={"width": 1366, "height": 900}, accept_downloads=False, service_workers="block", permissions=[],
                            user_agent="Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/124.0 Safari/537.36 MBangAI-computer/1.0 (read-only)")
        ctx.set_default_timeout(20000)
        def route(r):
            q = r.request
            if q.method not in ("GET", "HEAD") and not allow_submit: blocked.append(f"{q.method} {q.url[:160]}"); return r.abort("blockedbyclient")
            if q.resource_type in ("media", "websocket", "eventsource") : return r.abort()
            return r.continue_()
        ctx.route("**/*", route)
        page = ctx.new_page(); n = 0
        def snap(name):
            el = page.evaluate("""() => { const t = document.body ? document.body.innerText : '';
                const links = [...document.querySelectorAll('a[href]')].slice(0, 120).map(a => [a.innerText.trim().slice(0, 80), a.href]);
                const tables = [...document.querySelectorAll('table')].slice(0, 5).map(tb => [...tb.querySelectorAll('tr')].slice(0, 200).map(tr => [...tr.querySelectorAll('th,td')].map(c => c.innerText.trim().slice(0, 200))));
                const heads = [...document.querySelectorAll('h1,h2,h3')].slice(0, 40).map(h => h.innerText.trim().slice(0, 160));
                const md = document.querySelector('meta[name=description]');
                return {text: t.slice(0, 20000), links, tables, heads, desc: md ? md.content : ''}; }""")
            shot = None
            if job.get("shots", True):
                shot = f"out/{name}.png"
                try: page.screenshot(path=shot, full_page=False)
                except Exception: shot = None
            return {"url": page.url, "title": page.title(), **el, "shot": shot}
        for a in actions[:12]:
            try:
                d = a.get("do")
                if d == "goto":
                    resp = page.goto(a["url"], wait_until="domcontentloaded", timeout=25000); page.wait_for_timeout(900); n += 1
                    out.append({"action": "goto", "status": resp.status if resp else None, **snap(f"page{n}")})
                elif d == "click":
                    page.get_by_text(a["text"], exact=False).first.click(timeout=8000); page.wait_for_timeout(1200); n += 1
                    out.append({"action": "click", **snap(f"page{n}")})
                elif d == "scroll":
                    page.mouse.wheel(0, 2400); page.wait_for_timeout(600)
            except Exception as e:
                out.append({"action": a.get("do"), "error": re.sub(r"\s+", " ", str(e))[:300], "url": a.get("url")})
        b.close()
    print(json.dumps({"pages": out, "blocked": blocked[:50]}))

if __name__ == "__main__":
    main()
