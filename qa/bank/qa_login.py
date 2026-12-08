"""Sign the TEST member in for the bank runner. Run this yourself in a terminal; it asks for the password with no echo, signs in
once, and saves only the resulting session cookies to a file OUTSIDE the repo. The password is never written anywhere.

    python qa/bank/qa_login.py --email recalltouchai@gmail.com --out C:/Users/ramse/mbangai/qa_private/session.json

The runner refuses any account other than the test member / test workspace named in qa/bank/run_bank.py."""
import argparse, getpass, http.cookiejar, json, os, sys, urllib.error, urllib.request

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--base", default="https://mbangai.com")
    ap.add_argument("--email", default="recalltouchai@gmail.com")
    ap.add_argument("--out", required=True)
    a = ap.parse_args()
    if os.path.abspath(a.out).startswith(os.path.abspath(os.path.join(os.path.dirname(__file__), "..", ".."))):
        sys.exit("Choose an --out path outside the repo.")
    jar = http.cookiejar.CookieJar(); op = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(jar))
    ua = {"User-Agent": "Mozilla/5.0 (qa-bank-runner)", "Content-Type": "application/json", "Origin": a.base}
    op.open(urllib.request.Request(a.base + "/health", headers=ua), timeout=30).read()
    body = {"username": a.email, "password": getpass.getpass(f"Password for {a.email} (not shown): ")}
    for _ in range(2):
        csrf = next((c.value for c in jar if c.name == "opai_csrf"), "")
        try:
            op.open(urllib.request.Request(a.base + "/api/auth/login", data=json.dumps(body).encode(), headers={**ua, "X-CSRF-Token": csrf}), timeout=30).read(); break
        except urllib.error.HTTPError as e:
            if e.headers.get("X-MFA-Required") == "1" and "code" not in body:
                body["code"] = input("Two-factor code: ").strip(); continue
            sys.exit(f"Sign-in failed: HTTP {e.code} {e.read().decode('utf-8', 'ignore')[:200]}")
    body.clear()
    cookies = [{"name": c.name, "value": c.value, "domain": c.domain, "path": c.path, "secure": c.secure} for c in jar]
    os.makedirs(os.path.dirname(os.path.abspath(a.out)), exist_ok=True)
    with open(a.out, "w", encoding="utf-8") as f: json.dump({"base": a.base, "cookies": cookies}, f)
    print(f"Signed in. Session saved to {a.out} ({len(cookies)} cookies). Nothing else was stored.")

if __name__ == "__main__":
    main()
