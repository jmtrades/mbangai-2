"""Runtime config. Everything overridable by env. No secrets stored here."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

def _env(name, default):
    """Env value, with blank treated as unset (env files often carry `KEY=` placeholders)."""
    v = os.environ.get(name, "")
    return v.strip() if v and v.strip() else default

DATA_DIR = Path(_env("OPERATOR_DATA_DIR", ROOT / "data"))
BACKUP_DIR = Path(_env("OPERATOR_BACKUP_DIR", ROOT / "backups"))
BRAND = _env("OPERATOR_BRAND", "MBang AI")   # owner instance product name; buyer workspaces use NEUTRAL_BRAND
NEUTRAL_BRAND = "Operator"
def brand():
    """Product name for the current request: BRAND on the owner instance, NEUTRAL_BRAND in buyer workspaces (they never see the owner's name)."""
    try:
        from . import tenancy
        return NEUTRAL_BRAND if tenancy.is_neutral() else BRAND   # t216u: programme members see MBang AI
    except Exception: return NEUTRAL_BRAND
PORT = int(_env("OPERATOR_PORT", "8850"))
SECRETS_FILE = Path(_env("OPERATOR_SECRETS_FILE", "/home/box/.config/growthops/secrets.env"))

# READ-ONLY corpus locations (never written to)
TRANSCRIPTS_DIR = Path(_env("OPERATOR_TRANSCRIPTS", "/workspace/course/transcripts"))
SOPS_DIR = Path(_env("OPERATOR_SOPS", "/workspace/sops"))
COURSE_DIR = Path(_env("OPERATOR_COURSE_DIR", "/workspace/course"))

# Extended knowledge base (SPEC_MBANG_v2.md). Ingested public material lives under KB_DIR/<corpus>/ (gitignored, never in /workspace/course or /sops).
KB_DIR = Path(_env("OPERATOR_KB_DIR", DATA_DIR / "kb"))
# Third-party public material (licence_status=licence_pending). Junior switched it ON (21 Oct 2026, 13:10 UK, via Grok Bot).
# Public still does not mean licensed for a paid product: every third-party chunk carries licence_pending, the owner view shows it,
# and students only ever see neutral method labels. Set OPERATOR_KB_THIRD_PARTY_PUBLIC=0 to switch it off again.
KB_THIRD_PARTY_PUBLIC = _env("OPERATOR_KB_THIRD_PARTY_PUBLIC", "1") == "1"

LLM_MODEL = _env("OPERATOR_LLM_MODEL", "grok-4.20-0309-non-reasoning")
# Short questions: the lowest first-token latency text model on the account (measured 31 Oct: 0.69 s vs 2-8 s for the others). Override to a smaller model when one exists.
FAST_MODEL = _env("OPERATOR_FAST_MODEL", "grok-4.20-0309-non-reasoning")
LLM_TIMEOUT = int(_env("OPERATOR_LLM_TIMEOUT", "75"))
DISABLE_LLM = _env("OPERATOR_DISABLE_LLM", "") == "1"

DATA_DIR.mkdir(parents=True, exist_ok=True)
