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
# Addendum section 1 (8 Nov 2026): the customer-facing product is exactly "MBang AI" on every surface (owner instance, programme
# members, buyer workspaces, public door). A member's own business name lives in their workspace settings ("brand") and on the
# white-label pages they publish; it never replaces the platform name, and the platform name never replaces their legal identity.
PRODUCT_BRAND = "MBang AI"
CANONICAL_PUBLIC_URL = "https://mbangai.com"   # F-1: the one public origin every platform mail link uses in production (no env needed)
BRAND = _env("OPERATOR_BRAND", PRODUCT_BRAND)   # owner-instance override hook; defaults to the product name
NEUTRAL_BRAND = PRODUCT_BRAND   # kept for callers: buyer workspaces now show the same product name
def brand():
    """Product name for the current request: "MBang AI" in every workspace (BRAND on the owner instance, NEUTRAL_BRAND elsewhere)."""
    try:
        from . import tenancy
        return NEUTRAL_BRAND if tenancy.is_neutral() else BRAND
    except Exception: return NEUTRAL_BRAND
PORT = int(_env("OPERATOR_PORT", "8850"))
SECRETS_FILE = Path(_env("OPERATOR_SECRETS_FILE", "/etc/operator-ai/secrets.env"))   # optional; on Render every key is a host env var

def secrets_file_allowed():
    """J6: on the public host (Render, or OPERATOR_PUBLIC_EDGE=1) provider keys come from the process environment ONLY; no file is read,
    so a key rotation is: change the env var on Render, redeploy/restart, re-run activation. A local dev box may still point
    OPERATOR_SECRETS_FILE at its own file outside the repo. OPERATOR_SECRETS_FILE_OFF=1 turns the file off anywhere."""
    if (os.environ.get("OPERATOR_SECRETS_FILE_OFF") or "").strip().lower() in ("1", "true", "on", "yes"): return False
    if os.environ.get("RENDER") or os.environ.get("OPERATOR_PUBLIC_EDGE") == "1":
        # Safe rollout: a file someone set on purpose (e.g. a Render Secret File) keeps working so a deploy can't switch AI off;
        # env_selfcheck flags it ("move these keys to env vars"). The default path is never read on the public host.
        f = (os.environ.get("OPERATOR_SECRETS_FILE") or "").strip()
        return bool(f) and os.path.isfile(f)   # P2-13: a set path that doesn't exist is not "in use"
    return True

def secrets_file_in_use_on_public_host():
    """J6: True when the public host still reads keys from an explicitly set OPERATOR_SECRETS_FILE (to be moved to env vars)."""
    return bool(os.environ.get("RENDER") or os.environ.get("OPERATOR_PUBLIC_EDGE") == "1") and secrets_file_allowed()

# Knowledge data center (datacenter-v1, operator_ai/knowledge_store.py): the ONLY place the app reads knowledge from.
# Append-only, versioned, content-addressed; views/current is the read view materialised from the ledger. The raw originals
# (course, SOPs, KB ingest dirs, Haynes crawl) are only ever read by the store's sync, never by the app.
REPO_ROOT = Path(__file__).resolve().parent.parent
KNOWLEDGE_STORE = Path(_env("OPERATOR_KNOWLEDGE_STORE", REPO_ROOT / "data" / "knowledge_store"))
STORE_VIEW = KNOWLEDGE_STORE / "views" / "current"
# READ-ONLY corpus locations: inside the store's read view
TRANSCRIPTS_DIR = Path(_env("OPERATOR_TRANSCRIPTS", STORE_VIEW / "course" / "transcripts"))
SOPS_DIR = Path(_env("OPERATOR_SOPS", STORE_VIEW / "sops"))
COURSE_DIR = Path(_env("OPERATOR_COURSE_DIR", STORE_VIEW / "course"))
METHOD_FILE = Path(_env("OPERATOR_METHOD_FILE", STORE_VIEW / "method" / "mbang_method.json"))

# Extended knowledge base (SPEC_MBANG_v2.md). Ingested public material lives under KB_DIR/<corpus>/ (gitignored, never in /workspace/course or /sops).
KB_DIR = Path(_env("OPERATOR_KB_DIR", DATA_DIR / "kb"))   # ingestion WRITE side; the app reads kb_sources.read_root()
KB_STORE_SOURCE = Path(_env("OPERATOR_KS_KB_SRC", REPO_ROOT / "data" / "kb"))   # the KB dir the store syncs from
# R12: which of the two the operator named. OPERATOR_KNOWLEDGE_STORE given and OPERATOR_KB_DIR not given = "read the KB from that store"
# (kb_sources.store_managed); an explicit OPERATOR_KB_DIR is always read as-is.
KS_EXPLICIT = bool(_env("OPERATOR_KNOWLEDGE_STORE", ""))
KB_DIR_EXPLICIT = bool(_env("OPERATOR_KB_DIR", ""))
# Third-party public material (licence_status=licence_pending). Junior switched it ON (21 Oct 2026, 13:10 UK, via Grok Bot).
# Public still does not mean licensed for a paid product: every third-party chunk carries licence_pending, the owner view shows it,
# and students only ever see neutral method labels. Set OPERATOR_KB_THIRD_PARTY_PUBLIC=0 to switch it off again.
KB_THIRD_PARTY_PUBLIC = _env("OPERATOR_KB_THIRD_PARTY_PUBLIC", "1") == "1"

LLM_MODEL = _env("OPERATOR_LLM_MODEL", "grok-4.20-0309-non-reasoning")
# P6: ceilings for the standing member AI approval (ai_ledger.standing); the approval record may only lower them. USD per UTC day.
AI_DAILY_CAP_USD = _env("OPERATOR_AI_DAILY_CAP_USD", "1.00")
AI_TENANT_DAILY_CAP_USD = _env("OPERATOR_AI_TENANT_DAILY_CAP_USD", "0.25")
# Short questions: the lowest first-token latency text model on the account (measured 31 Oct: 0.69 s vs 2-8 s for the others). Override to a smaller model when one exists.
FAST_MODEL = _env("OPERATOR_FAST_MODEL", "grok-4.20-0309-non-reasoning")
LLM_TIMEOUT = int(_env("OPERATOR_LLM_TIMEOUT", "75"))
DISABLE_LLM = _env("OPERATOR_DISABLE_LLM", "") == "1"

DATA_DIR.mkdir(parents=True, exist_ok=True)
