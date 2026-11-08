"""Build the private, reviewable handoff bundle for this candidate OUTSIDE the repository (never uploaded or pushed).

Produces, under <out>/<head-short>/:
  operator-ai_<base>..<head>.bundle   git bundle of the branch range (verify with `git bundle verify`; needs the base commit)
  patches/                            one `git format-patch` file per commit in the range
  candidate.diff                      combined diff base..head (store path excluded: no committed store changes)
  inventory.tsv                       per changed file: status, path, size and SHA-256 at head (deleted files have no hash)
  shim/fcntl.py                       copy of tools/win_fcntl/fcntl.py with its SHA-256 (also inside the bundle)
  MANIFEST.json                       base, head, branch, counts, secret-scan result, SHA-256 of every file written above
The secret scan refuses to finish if the combined diff contains strings shaped like live keys or private keys.
Usage: python scripts/make_private_bundle.py --base <sha> [--out C:\\path\\outside\\repo]
"""
import argparse, hashlib, json, re, shutil, subprocess, sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SECRET = re.compile(r"(xai-[A-Za-z0-9]{20,}|sk-(live|proj)[A-Za-z0-9_-]{16,}|AKIA[0-9A-Z]{16}|-----BEGIN [A-Z ]*PRIVATE KEY|ghp_[A-Za-z0-9]{30,}|(?<![A-Za-z0-9+/])EAA[A-Za-z0-9]{40,}|SG\.[A-Za-z0-9_-]{20,}\.[A-Za-z0-9_-]{20,})")

def git(*a, binary=False):
    r = subprocess.run(["git", *a], cwd=ROOT, capture_output=True, check=True)
    return r.stdout if binary else r.stdout.decode("utf-8", "replace")

def sha(p): return hashlib.sha256(Path(p).read_bytes()).hexdigest()

def main():
    ap = argparse.ArgumentParser(); ap.add_argument("--base", required=True); ap.add_argument("--out", default=str(ROOT.parent / "handoff_private"))
    a = ap.parse_args()
    head = git("rev-parse", "HEAD").strip(); base = git("rev-parse", a.base).strip(); branch = git("branch", "--show-current").strip()
    out = Path(a.out) / head[:12]
    if ROOT in out.resolve().parents or out.resolve() == ROOT: sys.exit("refusing: the bundle must be written outside the repository")
    out.mkdir(parents=True, exist_ok=True)
    diff = git("diff", f"{base}..{head}", "--", ".", ":(exclude)data/knowledge_store", binary=True)
    hits = sorted({m.group(0)[:12] + "..." for m in SECRET.finditer(diff.decode("utf-8", "replace"))})
    if hits: sys.exit(f"secret-shaped strings in the diff, bundle not written: {hits}")
    (out / "candidate.diff").write_bytes(diff)
    bundle = out / f"operator-ai_{base[:8]}..{head[:8]}.bundle"
    git("bundle", "create", str(bundle), f"{base}..{branch}" if branch else f"{base}..{head}")
    pdir = out / "patches"; shutil.rmtree(pdir, ignore_errors=True); pdir.mkdir()
    git("format-patch", "-q", "-o", str(pdir), f"{base}..{head}", "--", ".", ":(exclude)data/knowledge_store")
    rows = ["status\tpath\tbytes\tsha256_at_head"]
    for line in git("diff", "--name-status", f"{base}..{head}").splitlines():
        st, *paths = line.split("\t"); p = paths[-1]; f = ROOT / p
        if st.startswith("D") or not f.is_file(): rows.append(f"{st}\t{p}\t\t"); continue
        blob = git("show", f"{head}:{p}", binary=True)
        rows.append(f"{st}\t{p}\t{len(blob)}\t{hashlib.sha256(blob).hexdigest()}")
    (out / "inventory.tsv").write_text("\n".join(rows) + "\n", encoding="utf-8")
    (out / "shim").mkdir(exist_ok=True); shutil.copyfile(ROOT / "tools" / "win_fcntl" / "fcntl.py", out / "shim" / "fcntl.py")
    files = {str(p.relative_to(out)).replace("\\", "/"): sha(p) for p in sorted(out.rglob("*")) if p.is_file() and p.name != "MANIFEST.json"}
    man = {"base": base, "head": head, "branch": branch, "commits": int(git("rev-list", "--count", f"{base}..{head}")),
           "changed_files": len(rows) - 1, "secret_scan": "clean", "store_changes_committed": git("diff", "--name-only", f"{base}..{head}", "--", "data/knowledge_store").split(),
           "tree": git("rev-parse", "HEAD^{tree}").strip(), "patches": len(list(pdir.glob("*.patch"))),
           "uncommitted": [{"status": l[:2], "path": l[3:], "included": False, "why": ("runtime record or platform artifact" if "knowledge_store" in l else "input document or stray test folder, not part of the candidate")} for l in git("status", "--porcelain").splitlines()],
           "excluded_untracked_inputs": ["CLAUDE_CODE_COVERAGE_BUILD_PROMPTS.md", "Junior's follow-up addendum (.txt in the repo root, never committed)", "C/ (stray test artifact)"],
           "verify": "git bundle verify <bundle> (in a clone that has the base commit)", "files": files}
    (out / "MANIFEST.json").write_text(json.dumps(man, indent=1), encoding="utf-8")
    print(json.dumps({k: man[k] for k in ("base", "head", "branch", "commits", "changed_files", "secret_scan")}, indent=1)); print("written:", out)

if __name__ == "__main__": main()
