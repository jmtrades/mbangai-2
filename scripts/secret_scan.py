"""Pre-push secret scan (stand-in for gitleaks, which is not installed here). Scans the lines ADDED in a git diff for known
credential shapes and prints file:line plus the rule name only, never the matched value. Exit 1 when anything is found.

    python scripts/secret_scan.py               # staged changes (git diff --cached)
    python scripts/secret_scan.py origin/windows-local-setup..HEAD   # commits not yet pushed
"""
import re, subprocess, sys

RULES = [
    ("aws-access-key", r"\b(AKIA|ASIA)[0-9A-Z]{16}\b"),
    ("github-token", r"\bgh[pousr]_[A-Za-z0-9]{36,}\b"),
    ("slack-token", r"\bxox[abposr]-[A-Za-z0-9-]{10,}\b"),
    ("stripe-live-key", r"\b[sr]k_live_[A-Za-z0-9]{16,}\b"),
    ("stripe-test-key", r"\b[sr]k_test_[A-Za-z0-9]{16,}\b"),
    ("google-api-key", r"\bAIza[0-9A-Za-z_-]{35}\b"),
    ("openai-style-key", r"\bsk-(proj-)?[A-Za-z0-9_-]{32,}\b"),
    ("xai-key", r"\bxai-[A-Za-z0-9]{40,}\b"),
    ("private-key-block", r"-----BEGIN (RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY-----"),
    ("jwt", r"\beyJ[A-Za-z0-9_-]{10,}\.eyJ[A-Za-z0-9_-]{10,}\.[A-Za-z0-9_-]{10,}\b"),
    ("sendgrid-key", r"\bSG\.[A-Za-z0-9_-]{16,}\.[A-Za-z0-9_-]{16,}\b"),
    ("telegram-bot-token", r"\b\d{8,10}:AA[A-Za-z0-9_-]{30,}\b"),
    ("whsec", r"\bwhsec_[A-Za-z0-9+/=]{20,}\b"),
    ("assigned-secret", r"""(?i)\b[A-Z0-9_]*(SECRET|TOKEN|API_KEY|PASSWORD)[A-Z0-9_]*\s*=\s*["']?[A-Za-z0-9+/_.:-]{24,}["']?\s*$"""),
]
SKIP_FILES = re.compile(r"(^|/)(scripts/secret_scan\.py|.*\.lock|package-lock\.json)$")
ALLOW = re.compile(r"(?i)(example|fake|dummy|placeholder|redacted|\*\*\*\*|x{8,}|test-only|not-a-real)")


def added_lines(rev):
    args = ["git", "diff", "--unified=0", "--no-color"] + ([rev] if rev else ["--cached"])
    out = subprocess.run(args, capture_output=True, text=True, encoding="utf-8", errors="replace").stdout
    path, line = None, 0
    for l in out.splitlines():
        if l.startswith("+++ "): path = l[6:] if l.startswith("+++ b/") else None; continue
        m = re.match(r"@@ -\d+(?:,\d+)? \+(\d+)", l)
        if m: line = int(m.group(1)); continue
        if l.startswith("+") and not l.startswith("+++") and path:
            yield path, line, l[1:]; line += 1


def main(argv):
    hits = []
    for path, n, text in added_lines(argv[1] if len(argv) > 1 else None):
        if SKIP_FILES.search(path) or ALLOW.search(text): continue
        for name, rx in RULES:
            if re.search(rx, text): hits.append((path, n, name)); break
    for p, n, name in hits: print(f"{p}:{n}: {name}")
    print(f"secret scan: {len(hits)} finding(s)")
    return 1 if hits else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
