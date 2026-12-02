"""B-05 (4): print the OAuth redirect URI the code sends for every provider, so Junior can register each one in that provider's app.

    python scripts/print_redirect_uris.py                       # for https://mbangai.com
    python scripts/print_redirect_uris.py --base https://staging.example.com
    python scripts/print_redirect_uris.py --check               # also: which app-credential NAMES are not set on THIS machine

The URIs come from the same functions the Connect flow uses (oauth_connect.redirect_uri, api_meta.CALLBACK, Google sign-in), so they
cannot drift from the code; docs/REDIRECT_URIS.md is checked against the same functions by tests/test_ji08_redirect_docs_match_code.py.
Credential values are never read out or printed: --check prints setting NAMES only. On Render, the signed-in owner's
/api/oauth/inventory shows the same missing names for the live server."""
import argparse
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

def rows(base):
    """[(provider, label, redirect_uri, credential setting names)] for every Connect provider, plus Google sign-in."""
    os.environ["OPERATOR_PUBLIC_URL"] = base.rstrip("/")
    from operator_ai import oauth_connect as O, api_meta
    out = []
    for p in sorted(O.PROV):
        uri = base.rstrip("/") + api_meta.CALLBACK if p == "meta" else O.redirect_uri(p)
        out.append((p, O.PROV[p]["label"], uri, list(O._envn(p))))
    from operator_ai import google_signin as GS
    out.append(("google_signin", "Google sign-in (members' Sign in with Google)", GS.redirect_uri(),
                ["OPERATOR_GOOGLE_CLIENT_ID", "OPERATOR_GOOGLE_CLIENT_SECRET"]))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--base", default="https://mbangai.com", help="public base URL (default https://mbangai.com)")
    ap.add_argument("--check", action="store_true", help="also list credential setting NAMES not set on this machine (values never printed)")
    a = ap.parse_args(argv)
    from operator_ai import oauth_connect as O
    rs = rows(a.base)
    w = max(len(r[0]) for r in rs)
    for p, label, uri, names in rs:
        line = f"{p:<{w}}  {uri}    ({label})"
        if a.check:
            miss = [n for n in names if not O.env(n)]
            line += "    missing here: " + (", ".join(miss) if miss else "none")
        print(line)
    print(f"\n{len(rs)} redirect URIs. Register each one exactly (scheme, host, path; no trailing slash) in that provider's developer app.")
    print("If www and the bare domain are both served (OPERATOR_ALLOWED_HOSTS), Google sign-in also needs the twin host's callback:\n"
          "the signed-in owner's Google sign-in check (/api/owner/google-oauth-check) lists both under register_redirect_uris.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
