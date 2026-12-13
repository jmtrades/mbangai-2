#!/usr/bin/env python3
"""Deployment prerequisites check (addendum section 17). Prints one table and exits non-zero when a REQUIRED item is missing.

  python scripts/deploy_prereqs.py [--json] [--target linux|windows|auto] [--data DATA_DIR]

Read-only probes only: no network, no provider call, no install, nothing written except a probe file that is created and
deleted inside DATA_DIR/run and the backup dir. Secrets are reported by NAME only (never values).

Required vs optional: an item is REQUIRED when a supported production feature cannot run without it on the target
(`--target linux` is the production target: browser/desktop, sandbox launcher, media tools). The desktop rows come from
operator_ai/agentpc/desktop_runtime.py, so they name what that runtime needs; frames reach the viewer by HTTP polling, so no VNC. On a Windows
development box the same items are reported (e.g. poppler missing) but the Linux-only desktop stack is marked "n/a here".
Exit codes: 0 all required present, 1 at least one required item missing, 2 usage error."""
import argparse, importlib.util, json, os, shutil, sqlite3, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))


def which(*names):
    for n in names:
        p = shutil.which(n)
        if p: return p
    return None


def importable(m):
    try: return importlib.util.find_spec(m) is not None
    except (ImportError, ValueError): return False


def _version(cmd):
    try:
        r = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        return ((r.stdout or r.stderr).strip().splitlines() or [""])[0][:80]
    except (OSError, subprocess.SubprocessError):
        return ""


def _writable(d: Path):
    try:
        d.mkdir(parents=True, exist_ok=True); t = d / f".prereq_probe_{os.getpid()}"; t.write_text("x"); t.unlink(); return True
    except OSError:
        return False


def checks(target, data_dir):
    linux = target == "linux"; here_linux = sys.platform.startswith("linux")
    rows = []

    def add(group, item, ok, detail, required, how=""):
        rows.append({"group": group, "item": item, "ok": bool(ok), "required": bool(required), "detail": str(detail or "")[:120], "fix": how})

    def bin_row(group, item, names, required, why, how, ver=None):
        p = which(*names)
        add(group, item, p, (f"{p} {_version(ver) if ver and p else ''}".strip() if p else f"missing ({why})"), required, how)

    # --- media / documents
    bin_row("media", "ffmpeg", ["ffmpeg"], True, "video/audio cutting, creative renders", "apt install ffmpeg | winget install Gyan.FFmpeg", ["ffmpeg", "-version"])
    bin_row("media", "ffprobe", ["ffprobe"], True, "media inspection", "ships with ffmpeg", ["ffprobe", "-version"])
    bin_row("documents", "pdftotext (poppler)", ["pdftotext"], True, "PDF text extraction", "apt install poppler-utils | winget/choco poppler", ["pdftotext", "-v"])
    bin_row("documents", "pdftoppm (poppler)", ["pdftoppm"], True, "PDF page rendering", "apt install poppler-utils | choco install poppler", ["pdftoppm", "-v"])
    bin_row("documents", "tesseract (OCR)", ["tesseract"], True, "screenshot/scan OCR (scripts/ocr_image.py, uploads)", "apt install tesseract-ocr", ["tesseract", "--version"])
    # --- voice
    stt = "faster_whisper" if importable("faster_whisper") else ("whisper" if importable("whisper") else None)
    add("voice", "STT runtime", stt, stt or "missing (faster-whisper / whisper not importable)", False, "pip wheel from the reviewed lock only (no installs in this session)")
    tts = which("piper") or ("pyttsx3" if importable("pyttsx3") else None)
    add("voice", "TTS runtime", tts, tts or "missing (piper / pyttsx3)", False, "piper binary + voice model")
    # --- browser / desktop (member computer)
    pw = importable("playwright")
    add("browser", "playwright (python)", pw, "importable" if pw else "missing", True, "in the venv lock")
    chromium = None
    try: home_cache = str(Path.home() / ".cache" / "ms-playwright")
    except RuntimeError: home_cache = None   # a service account with no home directory set: only the explicit locations apply
    local = os.environ.get("LOCALAPPDATA")
    for base in (os.environ.get("PLAYWRIGHT_BROWSERS_PATH"), home_cache, str(Path(local) / "ms-playwright") if local else None):
        if base and Path(base).is_dir() and any(Path(base).glob("chromium*")): chromium = base; break
    add("browser", "chromium for playwright", chromium, chromium or "no ms-playwright chromium found", True, "python -m playwright install chromium (Builder, on the target)")
    if linux:
        req = linux
        from operator_ai.agentpc import desktop_runtime as desk
        pkgs = "apt install " + " ".join(desk.DEB_PACKAGES)
        for role, bins in desk.BIN_ROLES:
            for b in bins: bin_row("desktop", f"{b} ({role})", [b], req, "member computer desktop runtime", pkgs)
        bin_row("desktop", "frame capture (" + " or ".join("+".join(c) for c in desk.CAPTURE) + ")", [c[0] for c in desk.CAPTURE], req, "member computer frames", pkgs)
        bin_row("desktop", "allow-listed desktop app", [v[0] for v in desk.apps().values()], req, "the app a desktop session opens", pkgs)
        bin_row("sandbox", "bubblewrap launcher", ["bwrap"], req, "agentpc sandbox launcher", "apt install bubblewrap")
        if here_linux:
            bw = which("bwrap")
            ok = False
            why = "bwrap is not on PATH"
            if bw:
                try:
                    r = subprocess.run([bw, "--ro-bind", "/", "/", "--unshare-all", "true"], capture_output=True, timeout=15)
                    ok = r.returncode == 0
                    why = "bwrap --unshare-all ran" if ok else "bwrap could not create namespaces (kernel.unprivileged_userns_clone / AppArmor)"
                except (OSError, subprocess.SubprocessError) as e:
                    # which() can name a path that is gone, or the kernel can refuse the namespace. The report must say so,
                    # not die with FileNotFoundError and hide every other prerequisite.
                    ok = False
                    why = f"bwrap could not be run ({type(e).__name__})"
            add("sandbox", "unprivileged user namespaces", ok, why, req,
                "sysctl kernel.unprivileged_userns_clone=1 or an AppArmor profile for bwrap")
    else:
        for item in ("desktop runtime (Xvfb, xauth, xdotool, xwd or ffmpeg, an allow-listed app)", "bubblewrap launcher"):
            add("desktop", item, True, "n/a here: Linux production target only (run with --target linux on the host)", False)
    # --- storage
    data = Path(data_dir)
    add("storage", "data dir writable", _writable(data / "run"), str(data), True)
    bk = Path(os.environ.get("OPERATOR_BACKUP_DIR") or (ROOT / "backups"))
    add("storage", "backup dir writable", _writable(bk), str(bk), True)
    ks = Path(os.environ.get("OPERATOR_KNOWLEDGE_STORE") or (ROOT / "data" / "knowledge_store"))
    add("storage", "knowledge store ledger present", (ks / "ledger" / "ledger.jsonl").is_file(), str(ks), True, "hydrate the store (docs/RELEASE_RUNBOOK.md)")
    persistent = os.environ.get("OPERATOR_DATA_DIR")
    add("storage", "persistent data path set explicitly", bool(persistent), persistent or "OPERATOR_DATA_DIR unset (defaults inside the checkout)", linux, "set OPERATOR_DATA_DIR to the persistent volume")
    try:
        du = shutil.disk_usage(str(data)); free = du.free // 2**20
        add("storage", "disk free >= 5 GB", free >= 5120, f"{free} MB free", True)
    except OSError as e:
        add("storage", "disk free >= 5 GB", False, str(e), True)
    # --- secrets (names only)
    from operator_ai import readiness
    names = readiness.configuration(include_secret_names=True).get("secret_references", [])
    sec_file = ROOT / "secrets.env"
    add("secrets", "secret references", True, (", ".join(names) or "none in the environment") + ("; secrets.env present (not read)" if sec_file.exists() else ""), False)
    vault_dirs = [data / "secrets"] + sorted(data.glob("tenants/*/secrets"))
    vaults = [d for d in vault_dirs if (d / "vault.bin").exists()]
    no_key = [d.relative_to(data).as_posix() for d in vaults if not (d / "vault.key").exists()]
    if no_key:   # names only, nothing read: connections.key_blocked() is true for these and they read as unavailable
        add("secrets", "every vault has its key (not read)", False, f"{len(no_key)} vault(s) without a key, e.g. {no_key[0]}", True, "put the escrowed vault.key back, mode 600")
    else:
        add("secrets", "every vault has its key (not read)", True, f"{len(vaults)} vault(s) checked" if vaults else "no vault yet: a key is generated on first use", False)
    # --- migrations
    db = data / "operator.db"
    if db.is_file():
        try:
            c = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
            uv = c.execute("PRAGMA user_version").fetchone()[0]
            sv = dict(c.execute("SELECT store, version FROM _schema_version").fetchall()) if c.execute("SELECT 1 FROM sqlite_master WHERE name='_schema_version'").fetchone() else {}
            c.close()
            add("migrations", "owner database schema", True, f"user_version={uv} data_layer={sv or 'none recorded'}", True)
        except sqlite3.Error as e:
            add("migrations", "owner database schema", False, f"unreadable: {e}", True)
    else:
        add("migrations", "owner database schema", True, "no operator.db yet (created and migrated at first start)", False)
    # --- workers / queues / limits
    unit = ROOT / "deploy"
    sup = [p.name for p in unit.glob("*")] if unit.is_dir() else []
    has_sup = any(n.endswith((".service", ".yml", ".yaml")) for n in sup)
    add("workers", "worker supervision config", has_sup, ", ".join(sup[:6]) or "deploy/ missing", linux, "systemd unit or compose file restarting the app + jobworker")
    add("workers", "fcntl available (leader/spend locks)", importable("fcntl"), "real fcntl" if sys.platform != "win32" else ("Windows shim installed" if importable("fcntl") else "missing: python scripts/install_win_fcntl.py"), True)
    q = os.environ.get("OPERATOR_ALERT_QUEUE", "200"); th = os.environ.get("OPERATOR_THREADS", "120")
    add("queues", "bounded queue / thread limits", True, f"OPERATOR_THREADS={th}, alert at queue>{q}, llm_concurrency from settings", False)
    if here_linux:
        import resource
        soft, hard = resource.getrlimit(resource.RLIMIT_NOFILE)
        add("limits", "open files limit >= 4096", soft >= 4096, f"soft={soft} hard={hard}", True, "LimitNOFILE=65536 in the unit")
    else:
        add("limits", "open files limit", True, "n/a on this platform (Windows handles)", False)
    return rows


def table(rows):
    w = max(len(r["item"]) for r in rows); out = []
    out.append(f"{'STATE':8} {'REQ':4} {'GROUP':11} {'ITEM':{w}}  DETAIL")
    for r in rows:
        st = "ok" if r["ok"] else ("MISSING" if r["required"] else "absent")
        out.append(f"{st:8} {'yes' if r['required'] else 'no':4} {r['group']:11} {r['item']:{w}}  {r['detail']}" + (f"  [fix: {r['fix']}]" if not r["ok"] and r["fix"] else ""))
    return "\n".join(out)


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    ap.add_argument("--target", choices=("auto", "linux", "windows"), default="auto")
    ap.add_argument("--data", default=os.environ.get("OPERATOR_DATA_DIR") or str(ROOT / "data"))
    ap.add_argument("--json", action="store_true")
    a = ap.parse_args(argv)
    target = a.target if a.target != "auto" else ("linux" if sys.platform.startswith("linux") else "windows")
    rows = checks(target, a.data)
    missing = [r for r in rows if r["required"] and not r["ok"]]
    if a.json: print(json.dumps({"target": target, "platform": sys.platform, "rows": rows, "missing_required": [r["item"] for r in missing]}, indent=1))
    else:
        print(f"deployment prerequisites: target={target} platform={sys.platform}")
        print(table(rows))
        print(f"\n{len(missing)} required item(s) missing" + (": " + ", ".join(r["item"] for r in missing) if missing else ""))
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main())
