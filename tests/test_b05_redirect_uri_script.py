"""B-05 (4) (MASTER_LAUNCH_PROMPT_20261202): scripts/print_redirect_uris.py prints, for every Connect provider and Google sign-in, the
redirect URI the code sends, matching docs/REDIRECT_URIS.md and the plan's rules (legacy six on /api/oauth/callback/<p>, HighLevel on
/oauth/crm/callback, Meta on its own path, the rest /oauth/<p>/callback). --check prints credential NAMES only, never values."""
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "print_redirect_uris.py"


def _run(*args, env_extra=None):
    import os
    env = {**os.environ, **(env_extra or {})}
    r = subprocess.run([sys.executable, str(SCRIPT), *args], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-800:]
    return r.stdout


def _table(out):
    return {m.group(1): m.group(2) for m in re.finditer(r"^(\S+)\s+(https?://\S+)", out, re.M)}


def test_b05_script_lists_every_provider_with_the_uri_the_code_sends():
    from operator_ai import oauth_connect as O
    t = _table(_run())
    assert set(O.PROV) | {"google_signin"} == set(t), set(O.PROV) ^ set(t)
    for p in ("google", "tiktok", "stripe", "netlify", "calendly", "slack"):
        assert t[p] == f"https://mbangai.com/api/oauth/callback/{p}", (p, t[p])
    assert t["leadconnector"] == "https://mbangai.com/oauth/crm/callback"
    assert t["meta"] == "https://mbangai.com/api/assistant/meta/oauth/callback"
    assert t["google_signin"] == "https://mbangai.com/api/auth/google/callback"
    assert t["tiktok_content"] == "https://mbangai.com/oauth/tiktok/callback"
    for p in ("airtable", "xero", "close", "salesforce"):
        assert t[p] == f"https://mbangai.com/oauth/{p}/callback", (p, t[p])
    doc = (ROOT / "docs" / "REDIRECT_URIS.md").read_text(encoding="utf-8")
    for p, uri in t.items():
        assert f"`{uri}`" in doc, (p, uri)          # the doc Junior reads lists exactly what the script prints


def test_b05_script_base_override():
    t = _table(_run("--base", "https://staging.example.invalid/"))
    assert t["airtable"] == "https://staging.example.invalid/oauth/airtable/callback" and t["google_signin"].startswith("https://staging.example.invalid/")


def test_b05_check_prints_setting_names_never_values():
    from operator_ai import oauth_connect as O
    name = O._envn("airtable")[0]
    out = _run("--check", env_extra={name: "MBANG-TEST-value-must-not-print-7f3a"})
    assert "MBANG-TEST-value-must-not-print-7f3a" not in out
    line = next(l for l in out.splitlines() if l.startswith("airtable "))
    assert "missing here:" in line and name not in line.split("missing here:")[1]
