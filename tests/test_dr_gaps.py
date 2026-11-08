"""Disaster-recovery and deployment gaps (docs/BACKUP_RESTORE_DR.md section 8, docs/DEPLOYMENT_LINUX.md): backup coverage, the vault key on
a restored host, optional archive encryption, the systemd units, the env template and the prerequisites check. Temp directories and
DEMO values only; nothing here touches a host, and the units are read, not run."""
import json, os, re, shutil, sqlite3, subprocess, sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))
import deploy_prereqs as dp      # noqa: E402
import state_backup as sb        # noqa: E402
from operator_ai import config, connections   # noqa: E402
from operator_ai.agentpc import desktop_runtime as desk   # noqa: E402

UNITS = ROOT / "deploy" / "systemd"
STATE_FILES = {
    "ad_safety.json": '{"frozen": true, "caps": {}, "demo": true}',
    "ad_safety_audit.jsonl": '{"event": "DEMO"}\n',
    "ad_safety_audit.jsonl.1": '{"event": "DEMO rotated"}\n',
    "xai_image_usage.json": '{"usd": 0.5, "demo": true}',
    "xai_video_usage.json": '{"usd": 0.25, "demo": true}',
    "voice_usage.json": '{"minutes": 3, "demo": true}',
    "credits_config.json": '{"margin": 2, "demo": true}',
    "goal_artifacts/owner/g1/report.txt": "DEMO goal output",
    "outbox/signup_mail.jsonl": '{"to": "demo@example.invalid"}\n',
    "ai_ledger/ledger.jsonl": '{"op": "identity", "demo": true}\n',
}


def _db(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    c = sqlite3.connect(path); c.execute("CREATE TABLE t(v)"); c.execute("INSERT INTO t VALUES('DEMO')"); c.commit(); c.close()


@pytest.fixture
def data(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_BACKUP_ALLOW_NO_KS", "1")
    monkeypatch.setenv("OPERATOR_KNOWLEDGE_STORE", str(tmp_path / "no_store"))
    monkeypatch.delenv("OPERATOR_BACKUP_INCLUDE_VAULT_KEYS", raising=False)
    d = tmp_path / "data"; _db(d / "operator.db")
    for rel, text in STATE_FILES.items():
        p = d / rel; p.parent.mkdir(parents=True, exist_ok=True); p.write_text(text, encoding="utf-8")
    return d


# ---------------------------------------------------------------- 1. backup coverage
def test_file_sets_name_the_paths_the_code_writes():
    src = {"ad_safety.json": "spend_guard.py", "ad_safety_audit.jsonl": "spend_guard.py", "xai_image_usage.json": "media_providers.py",
           "xai_video_usage.json": "media_video.py", "voice_usage.json": "voice.py", "credits_config.json": "credits.py",
           "goal_artifacts": "goal_engine.py", "outbox": "signup_mail.py", "ai_ledger": "ai_ledger.py"}
    for name, mod in src.items():
        assert name in sb.FILE_SETS, name
        assert name in (ROOT / "operator_ai" / mod).read_text(encoding="utf-8"), f"{name} is not a path {mod} uses"
    assert not any(s == "logs" or s.startswith("logs/") or s == "run" for s in sb.FILE_SETS)


def test_state_files_round_trip_into_an_empty_destination(data, tmp_path):
    (data / "logs").mkdir(); (data / "logs" / "errors.jsonl").write_text("DEMO log")
    arc, man = sb.backup(data, tmp_path / "bk")
    assert set(STATE_FILES) <= set(man["files"]), set(STATE_FILES) - set(man["files"])
    assert "logs/errors.jsonl" not in man["files"]
    verified = tmp_path / "unpacked"; verified.mkdir()
    _, problems = sb.unpack_and_verify(arc, verified)
    assert problems == []
    dest = tmp_path / "fresh"; dest.mkdir(); logs = []
    assert sb.restore(arc, dest, allow_no_ks=True, log=logs.append) == 0
    for rel, text in STATE_FILES.items():
        assert (dest / rel).read_text(encoding="utf-8") == text, rel
    assert not (dest / "logs").exists()
    assert any("kill switch" in line for line in logs)     # a restore says the kill switch went back to its backup-time value


# ---------------------------------------------------------------- 2. vault key on a restored host
@pytest.fixture
def vault_home(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", tmp_path)
    connections._KEY_WARNED.clear()
    return tmp_path / "secrets"


def test_fresh_install_generates_a_key(vault_home):
    assert connections.key_blocked() is False
    connections._save({"telegram": {"bot_token": "DEMO-token"}})
    assert len((vault_home / "vault.key").read_bytes()) == 32
    assert connections.get("telegram", "bot_token") == "DEMO-token"


def test_existing_vault_without_key_never_generates_one(vault_home):
    connections._save({"telegram": {"bot_token": "DEMO-token"}})
    key = vault_home / "vault.key"; escrow = key.read_bytes(); key.unlink()
    sealed = (vault_home / "vault.bin").read_bytes()

    assert connections.key_blocked() is True
    with pytest.raises(connections.VaultKeyMissing): connections._key()
    assert not key.exists()

    # reads: every caller sees an unavailable connection, none of them crash
    assert connections.get("telegram", "bot_token") is None and connections.has("telegram") is False
    assert connections.generation("telegram") == 0
    assert connections.test("telegram", "DEMO")["ran"] is False
    row = connections.status("telegram")[0]
    assert row["ready"] is False and row["vault_blocked"] is True
    assert connections.capability("telegram") == "access_blocked"
    from operator_ai import exec_hub
    exec_hub.load_areas()     # the app has done this by the time inventory() runs; it adds connections, so it can't happen mid-iteration
    inv = {r["id"]: r for r in connections.inventory()}["telegram"]
    assert inv["capability"] == "access_blocked" and "vault.key" in inv["state_reason"]

    # writes: refused with the clear error (a 400 through the API's ConnValueError handler), the vault untouched
    with pytest.raises(connections.VaultKeyMissing) as e: connections.save("telegram", {"bot_token": "DEMO-other"}, "DEMO")
    assert isinstance(e.value, connections.ConnValueError) and isinstance(e.value, connections.VaultError)
    assert "DEMO" not in str(e.value)
    assert (vault_home / "vault.bin").read_bytes() == sealed and not key.exists()

    # the escrowed key coming back is all it takes; no restart logic, no new vault
    key.write_bytes(escrow)
    assert connections.key_blocked() is False and connections.get("telegram", "bot_token") == "DEMO-token"
    assert connections.status("telegram")[0]["vault_blocked"] is False


def test_wrong_key_still_fails_closed(vault_home):
    connections._save({"telegram": {"bot_token": "DEMO-token"}})
    (vault_home / "vault.key").write_bytes(b"W" * 32)
    with pytest.raises(connections.VaultError): connections._load()


def test_restored_host_without_key_is_blocked_end_to_end(data, tmp_path, monkeypatch):
    monkeypatch.setattr(config, "DATA_DIR", data); connections._KEY_WARNED.clear()
    connections._save({"telegram": {"bot_token": "DEMO-token"}})
    escrow = (data / "secrets" / "vault.key").read_bytes()
    arc, man = sb.backup(data, tmp_path / "bk")
    assert man["vault"]["keys_included"] is False
    dest = tmp_path / "restored"; dest.mkdir()
    assert sb.restore(arc, dest, allow_no_ks=True, log=lambda *_: None) == 0
    monkeypatch.setattr(config, "DATA_DIR", dest)
    assert connections.key_blocked() is True and connections.has("telegram") is False
    assert not (dest / "secrets" / "vault.key").exists()
    (dest / "secrets" / "vault.key").write_bytes(escrow)
    assert connections.get("telegram", "bot_token") == "DEMO-token"


def test_prereqs_report_a_vault_without_its_key(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_BACKUP_DIR", str(tmp_path / "bk"))
    d = tmp_path / "data"; (d / "tenants" / "acme" / "secrets").mkdir(parents=True)
    (d / "tenants" / "acme" / "secrets" / "vault.bin").write_bytes(b"v2:DEMO")
    row = next(r for r in dp.checks("windows", d) if r["item"].startswith("every vault"))
    assert row["required"] and not row["ok"] and "tenants/acme/secrets" in row["detail"]
    (d / "tenants" / "acme" / "secrets" / "vault.key").write_bytes(b"K" * 32)
    row = next(r for r in dp.checks("windows", d) if r["item"].startswith("every vault"))
    assert row["ok"]


# ---------------------------------------------------------------- 3. scheduled DR + optional encryption
def _unit(name): return (UNITS / name).read_text(encoding="utf-8")


def test_dr_units_are_weekly_and_off_by_default():
    timer, svc = _unit("operator-ai-dr.timer"), _unit("operator-ai-dr.service")
    assert re.search(r"^OnCalendar=Sun ", timer, re.M) and "Persistent=true" in timer
    assert "/bin/bash /srv/operator-ai/app/deploy/dr_weekly.sh" in svc and "Type=oneshot" in svc
    script = (ROOT / "deploy" / "dr_weekly.sh").read_text(encoding="utf-8")
    assert "--ks full" in script and "state_backup.py rehearse" in script
    for doc in ("deploy/README.md", "docs/DEPLOYMENT_LINUX.md"):
        for line in (ROOT / doc).read_text(encoding="utf-8").splitlines():
            if "systemctl enable --now operator-ai.service" in line:
                assert "operator-ai-dr" not in line, doc


def _plain(tmp_path):
    p = tmp_path / "data_DEMO.tgz"; p.write_bytes(b"DEMO archive bytes " * 100000)    # crosses the chunk size
    k = tmp_path / "keys" / "archive.key"; k.parent.mkdir(); sb.keygen(k)
    return p, k


def test_encryption_round_trip(tmp_path):
    src, key = _plain(tmp_path)
    assert len(key.read_bytes()) == 32
    enc = tmp_path / "out" / "a.tgz.enc"; enc.parent.mkdir(); sb.encrypt_archive(src, enc, key)
    blob = enc.read_bytes()
    assert b"DEMO archive" not in blob and blob.startswith(sb.ENC_MAGIC)
    out = tmp_path / "back.tgz"; sb.decrypt_archive(enc, out, key)
    assert out.read_bytes() == src.read_bytes()
    enc2 = tmp_path / "out" / "b.tgz.enc"; sb.encrypt_archive(src, enc2, key)
    assert enc2.read_bytes()[:20] != blob[:20]              # a fresh nonce per archive


def test_encrypted_archive_still_restores(data, tmp_path):
    arc, _ = sb.backup(data, tmp_path / "bk")
    k = tmp_path / "keys" / "a.key"; k.parent.mkdir(); sb.keygen(k)
    enc = Path(str(arc) + ".enc"); sb.encrypt_archive(arc, enc, k)
    plain = tmp_path / "plain.tgz"; sb.decrypt_archive(enc, plain, k)
    dest = tmp_path / "fresh"; dest.mkdir()
    assert sb.restore(plain, dest, allow_no_ks=True, log=lambda *_: None) == 0
    assert (dest / "ad_safety.json").read_text(encoding="utf-8") == STATE_FILES["ad_safety.json"]


@pytest.mark.parametrize("damage", ["flip_body", "flip_tag", "truncate", "flip_magic", "wrong_key"])
def test_decrypt_refuses_and_leaves_nothing(tmp_path, damage):
    src, key = _plain(tmp_path)
    enc = tmp_path / "out" / "a.tgz.enc"; enc.parent.mkdir(); sb.encrypt_archive(src, enc, key)
    b = bytearray(enc.read_bytes())
    if damage == "flip_body": b[1000] ^= 1
    if damage == "flip_tag": b[-1] ^= 1
    if damage == "flip_magic": b[0] ^= 1
    if damage == "truncate": b = b[:-5000]
    enc.write_bytes(bytes(b))
    use = key
    if damage == "wrong_key":
        use = tmp_path / "keys" / "other.key"; sb.keygen(use)
    out = tmp_path / "back.tgz"
    with pytest.raises(SystemExit): sb.decrypt_archive(enc, out, use)
    assert not out.exists() and not list(tmp_path.glob("back.tgz*"))


def test_encryption_guards(tmp_path):
    src, key = _plain(tmp_path)
    with pytest.raises(SystemExit): sb.keygen(key)                                                  # never replaces a key
    assert len(key.read_bytes()) == 32
    with pytest.raises(SystemExit): sb.encrypt_archive(src, key.parent / "a.enc", key)              # key beside the archives
    bad = tmp_path / "short.key"; bad.write_bytes(b"short")
    with pytest.raises(SystemExit): sb.encrypt_archive(src, tmp_path / "out.enc", bad)
    assert not (tmp_path / "out.enc").exists()


def test_cryptography_is_locked():
    assert re.search(r"^cryptography==", (ROOT / "requirements.lock").read_text(encoding="utf-8"), re.M)


# ---------------------------------------------------------------- 4. multi-process layout
def _exec_body(unit_text):
    m = re.search(r"^ExecStart=/bin/sh -c '(.*)'$", unit_text, re.M)
    assert m, "ExecStart is not the /bin/sh -c form"
    return m.group(1)


def _shell_env(body, instance, env):
    """Runs a unit's shell line the way systemd would hand it over ($$ -> $, %i -> instance), with `env` in place of the program."""
    script = re.sub(r"exec \S+.*$", "exec env", body.replace("$$", "$").replace("%i", instance))
    bash = shutil.which("bash")
    if not bash: pytest.skip("no bash on PATH")
    base = {k: v for k, v in os.environ.items() if not k.startswith("OPERATOR_")}
    r = subprocess.run([bash, "-c", script], env={**base, **env}, capture_output=True, text=True, timeout=30)
    assert r.returncode == 0, r.stderr
    return dict(line.split("=", 1) for line in r.stdout.splitlines() if "=" in line)


def test_web_template_sets_per_process_variables_over_the_env_file():
    u = _unit("operator-ai-web@.service"); body = _exec_body(u)
    # deploy/.env beats Environment=, and a filled-in copy of the template carries OPERATOR_PORT and a blank OPERATOR_WORKER_URL
    got = _shell_env(body, "8851", {"OPERATOR_PORT": "8850", "OPERATOR_WORKER_URL": "", "OPERATOR_SECRETS_FILE": "", "OPERATOR_OCR_PY": ""})
    assert got["OPERATOR_PORT"] == "8851" and got["OPERATOR_ROLE"] == "web" and got["OPERATOR_WORKER_URL"] == "http://127.0.0.1:8851"
    assert "--port %i" in body and "--host 127.0.0.1" in body and "operator_ai.app:app" in body
    assert "Conflicts=operator-ai.service operator-ai-health.timer" in u


@pytest.mark.parametrize("name", ["operator-ai.service", "operator-ai-web@.service", "operator-ai-jobworker.service"])
def test_units_resolve_the_protecthome_conflict(name):
    u = _unit(name); body = _exec_body(u)
    assert "ProtectHome=true" in u and not [l for l in u.splitlines() if "/home/" in l and not l.startswith("#")]
    got = _shell_env(body, "8850", {"OPERATOR_SECRETS_FILE": "", "OPERATOR_OCR_PY": ""})          # blank lines from the template
    assert got["OPERATOR_SECRETS_FILE"] == "/srv/operator-ai/secrets.env" and got["OPERATOR_OCR_PY"] == "/srv/operator-ai/ocr-venv/bin/python"
    got = _shell_env(body, "8850", {"OPERATOR_SECRETS_FILE": "/srv/x/own.env", "OPERATOR_OCR_PY": "/srv/x/py"})   # the operator's value wins
    assert got["OPERATOR_SECRETS_FILE"] == "/srv/x/own.env" and got["OPERATOR_OCR_PY"] == "/srv/x/py"
    assert re.search(r"exec /srv/operator-ai/app/\.venv/bin/", body)                               # exec: systemd signals the real process


def test_jobworker_unit_runs_the_module_the_code_defines():
    assert (ROOT / "scripts" / "jobworker.sh").is_file()
    assert "main" in (ROOT / "operator_ai" / "jobworker.py").read_text(encoding="utf-8")
    u = _unit("operator-ai-jobworker.service")
    assert "-m operator_ai.jobworker" in _exec_body(u) and "Conflicts=operator-ai.service" in u
    assert "operator-ai-jobworker.service" in _unit("operator-ai-web@.service").split("[Service]")[0]


def test_new_units_match_the_existing_style():
    for name in ("operator-ai-web@.service", "operator-ai-jobworker.service", "operator-ai-proxy.service", "operator-ai-dr.service"):
        u = _unit(name)
        for want in ("User=operator", "Group=operator", "WorkingDirectory=/srv/operator-ai/app", "EnvironmentFile=/srv/operator-ai/app/deploy/.env", "UMask=0077"):
            assert want in u, (name, want)
    assert "operator_ai.public_proxy:app --host 127.0.0.1 --port 8860" in _unit("operator-ai-proxy.service")
    assert b"\r" not in (ROOT / "deploy" / "dr_weekly.sh").read_bytes()


def test_caddy_example_is_comments_only():
    lines = (ROOT / "deploy" / "Caddyfile").read_text(encoding="utf-8").splitlines()
    assert any(l.startswith("#") and "lb_policy cookie" in l for l in lines)
    assert not any("lb_policy" in l and not l.lstrip().startswith("#") for l in lines)
    assert any(l.startswith("#") and "reverse_proxy 127.0.0.1:8850 127.0.0.1:8851" in l for l in lines)


def _code_text():
    out = []
    for base, pats in ((ROOT / "operator_ai", ("**/*.py",)), (ROOT / "scripts", ("*.py", "*.sh")),
                       (ROOT / "deploy", ("*.sh", "Caddyfile", "docker-compose.yml"))):
        for pat in pats:
            for p in base.glob(pat):
                try: out.append(p.read_text(encoding="utf-8", errors="replace"))
                except OSError: pass
    return "\n".join(out)


def test_every_template_variable_is_read_by_the_code():
    names = re.findall(r"^([A-Z][A-Z0-9_]*)=", (ROOT / "deploy" / ".env.template").read_text(encoding="utf-8"), re.M)
    for want in ("OPERATOR_ENV", "OPERATOR_BUILD_SHA", "OPERATOR_WORKER_URL", "OPERATOR_OCR_PY", "OPERATOR_PUBLIC_UPSTREAMS", "OPERATOR_BACKUP_KEY_FILE", "OPERATOR_DR_KEEP"):
        assert want in names, want
    code = _code_text()
    unread = [n for n in names if n not in code]
    assert not unread, unread


def test_template_production_values():
    t = (ROOT / "deploy" / ".env.template").read_text(encoding="utf-8")
    assert re.search(r"^OPERATOR_ENV=production$", t, re.M) and re.search(r"^OPERATOR_BUILD_SHA=$", t, re.M)
    assert re.search(r"^OPERATOR_WORKER_URL=$", t, re.M)        # blank in the shared file: each process sets its own
    assert re.search(r"^OPERATOR_SECRETS_FILE=$", t, re.M)      # a value here would make scripts/preflight_live.py pass with no key provided


# ---------------------------------------------------------------- 5. prerequisites + Dockerfile
def _desktop_bins():
    return {b for _, bins in desk.BIN_ROLES for b in bins} | {c[0] for c in desk.CAPTURE} | {v[0] for v in desk.apps().values()}


def _prereq_missing(tmp_path, monkeypatch, absent):
    """Items required and missing with --target linux when only `absent` binaries are not on PATH."""
    monkeypatch.setenv("OPERATOR_BACKUP_DIR", str(tmp_path / "bk")); monkeypatch.delenv("OPERATOR_DESKTOP_APPS", raising=False)
    monkeypatch.setattr(dp, "which", lambda *names: next((f"/usr/bin/{n}" for n in names if n not in absent), None))
    monkeypatch.setattr(dp, "_version", lambda cmd: "")
    rows = dp.checks("linux", tmp_path / "data")
    return rows, [r["item"] for r in rows if r["required"] and not r["ok"] and r["group"] in ("desktop", "streaming")]


def test_prereqs_do_not_require_vnc(tmp_path, monkeypatch):
    rows, missing = _prereq_missing(tmp_path, monkeypatch, {"x11vnc", "Xvnc", "websockify", "openbox", "fluxbox", "xfwm4"})
    assert missing == []
    assert not [r for r in rows if re.search(r"vnc|websockify", r["item"], re.I)]
    assert not [r for r in rows if r["group"] == "streaming"]


def test_no_code_uses_vnc():
    """The reason the requirement went: only readiness.py's capability probe names these binaries, nothing starts them."""
    for p in (ROOT / "operator_ai").rglob("*.py"):
        if p.name == "readiness.py": continue
        assert not re.search(r"x11vnc|Xvnc|websockify", p.read_text(encoding="utf-8", errors="replace")), p


@pytest.mark.parametrize("gone", sorted(b for _, bins in desk.BIN_ROLES for b in bins))
def test_prereqs_require_each_desktop_binary(tmp_path, monkeypatch, gone):
    _, missing = _prereq_missing(tmp_path, monkeypatch, {gone})
    assert len(missing) == 1 and gone in missing[0]


def test_prereqs_capture_and_app_rules_match_the_runtime(tmp_path, monkeypatch):
    assert _prereq_missing(tmp_path, monkeypatch, {"xwd"})[1] == []                  # ffmpeg alone grabs frames
    assert _prereq_missing(tmp_path, monkeypatch, {"ffmpeg"})[1] == []
    assert len(_prereq_missing(tmp_path, monkeypatch, {"xwd", "ffmpeg"})[1]) == 1
    apps = {v[0] for v in desk.apps().values()}
    assert len(_prereq_missing(tmp_path, monkeypatch, apps)[1]) == 1
    assert _prereq_missing(tmp_path, monkeypatch, set(list(apps)[:1]))[1] == []      # one allow-listed app is enough


@pytest.mark.parametrize("absent", [set(), {"Xvfb"}, {"xwd", "ffmpeg"}, {"mousepad", "galculator"}])
def test_prereqs_agree_with_the_runtime_probe(tmp_path, monkeypatch, absent):
    _, missing = _prereq_missing(tmp_path, monkeypatch, absent)
    probe = desk.probe(which=lambda b: None if b in absent else f"/usr/bin/{b}", platform="linux")
    assert bool(missing) == bool(probe["missing"]) and len(missing) == len(probe["missing"])


def test_prereqs_windows_target_stays_not_applicable(tmp_path, monkeypatch):
    monkeypatch.setenv("OPERATOR_BACKUP_DIR", str(tmp_path / "bk"))
    rows = dp.checks("windows", tmp_path / "data")
    assert [r for r in rows if r["item"].startswith("desktop runtime") and r["ok"] and not r["required"] and "n/a here" in r["detail"]]


def test_dockerfile_lists_the_packages_and_is_marked_unbuilt():
    d = (ROOT / "deploy" / "Dockerfile").read_text(encoding="utf-8")
    assert d.startswith("# UNBUILT") and "FROM python:3.13-slim-bookworm" in d
    line = next(l for l in d.splitlines() if l.startswith("RUN apt-get update"))
    for pkg in tuple(desk.DEB_PACKAGES) + ("poppler-utils", "curl"):
        assert re.search(rf"\b{re.escape(pkg)}\b", line), pkg
    assert "chromium" not in line      # Playwright installs its own build: not a plain apt line
    assert "playwright install --with-deps chromium" in d    # named as still missing


def test_ready_report_names_a_missing_vault_key(monkeypatch):
    from operator_ai import connections, readiness
    monkeypatch.setattr(connections, "key_blocked", lambda: True)
    code, body = readiness.ready_report({"disk_free_mb": 99999, "mem_avail_mb": 99999, "job_workers": 1, "role": "leader"}, True, with_scorecard=False)
    assert code == 503 and body["checks"]["vault_key"] is False and any("vault file exists" in r for r in body["reasons"])
    monkeypatch.setattr(connections, "key_blocked", lambda: False)
    assert readiness.ready_report({"disk_free_mb": 99999, "mem_avail_mb": 99999, "job_workers": 1, "role": "leader"}, True, with_scorecard=False)[1]["checks"]["vault_key"] is True
