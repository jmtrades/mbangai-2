"""Deploy bundle smoke test (local only): app as the systemd unit runs it + Caddy proxy + healthcheck + backup/restore + config validation."""
import os, shutil, subprocess, sys, pytest
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
PY = os.path.join(ROOT, ".venv", "Scripts", "python.exe") if os.name == "nt" and os.path.exists(os.path.join(ROOT, ".venv")) else os.path.join(ROOT, ".venv", "bin", "python") if os.path.exists(os.path.join(ROOT, ".venv")) else sys.executable   # git worktrees have no .venv
VENV = os.path.dirname(os.path.dirname(PY))
CADDY = shutil.which("caddy") or os.path.expanduser("~/.local/bin/caddy")

@pytest.mark.skipif(not os.path.exists(CADDY), reason="caddy not installed")
def test_deploy_smoke_local():
    r = subprocess.run([os.path.join(ROOT, "deploy", "smoke_local.sh")], cwd=ROOT, env=dict(os.environ, VENV=VENV), capture_output=True, text=True, timeout=600)
    assert r.returncode == 0, r.stdout[-4000:] + r.stderr[-2000:]
    assert "ALL PASSED" in r.stdout

def test_env_template_has_no_secrets_and_live_switch_note():
    t = open(os.path.join(ROOT, "deploy", ".env.template")).read()
    for line in t.splitlines():
        if line.startswith(("XAI_API_KEY=", "ACME_EMAIL=", "OPERATOR_DOMAIN=")):
            assert line.split("=", 1)[1].strip() == "", line
    assert "live" in t.lower()

def test_env_template_has_no_inline_comments():
    # systemd EnvironmentFile and docker env_file keep "# ..." as part of the value
    import re
    for line in open(os.path.join(ROOT, "deploy", ".env.template")):
        assert not re.match(r"^[A-Z_]+=.*\s#", line), line

def test_blank_env_placeholders_fall_back_to_defaults():
    # a filled-in-later `KEY=` line in deploy/.env must not crash startup or point at "."
    env = dict(os.environ, OPERATOR_PORT="", OPERATOR_SECRETS_FILE="", OPERATOR_SESSION_DAYS="", OPERATOR_COOKIE_SECURE="",
               OPERATOR_LLM_TIMEOUT="", OPERATOR_DISABLE_LLM="1")
    code = ("from operator_ai import config, auth; assert config.PORT == 8850; assert str(config.SECRETS_FILE) != '.'; "
            "assert auth.SESSION_TTL == 30*86400; assert auth.COOKIE_SECURE is False; assert config.LLM_TIMEOUT == 75")
    r = subprocess.run([PY, "-c", code], cwd=ROOT, env=env, capture_output=True, text=True, timeout=120)
    assert r.returncode == 0, r.stderr[-2000:]

def test_preflight_never_prints_values(tmp_path):
    env_file = tmp_path / "deploy.env"
    t = open(os.path.join(ROOT, "deploy", ".env.template")).read()
    t = t.replace("\nXAI_API_KEY=\n", "\nXAI_API_KEY=sk-SENTINEL-not-a-real-key-42\n").replace("\nOPERATOR_DOMAIN=\n", "\nOPERATOR_DOMAIN=ops.example.com\n")
    env_file.write_text(t); env_file.chmod(0o600)
    r = subprocess.run([PY, "scripts/preflight_live.py", "--env", str(env_file)],
                       cwd=ROOT, capture_output=True, text=True, timeout=300)
    out = r.stdout + r.stderr
    assert "SENTINEL" not in out and "ops.example.com" not in out.replace(str(env_file), "")
    assert "XAI key provided to the server" in out and r.returncode in (0, 1, 2)
