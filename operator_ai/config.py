"""Runtime config. Everything overridable by env. No secrets stored here."""
import os
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = Path(os.environ.get("OPERATOR_DATA_DIR", ROOT / "data"))
BACKUP_DIR = Path(os.environ.get("OPERATOR_BACKUP_DIR", ROOT / "backups"))
BRAND = os.environ.get("OPERATOR_BRAND", "Operator AI")
PORT = int(os.environ.get("OPERATOR_PORT", "8810"))
SECRETS_FILE = Path(os.environ.get("OPERATOR_SECRETS_FILE", "/home/box/.config/growthops/secrets.env"))

# READ-ONLY corpus locations (never written to)
TRANSCRIPTS_DIR = Path(os.environ.get("OPERATOR_TRANSCRIPTS", "/workspace/course/transcripts"))
SOPS_DIR = Path(os.environ.get("OPERATOR_SOPS", "/workspace/sops"))
COURSE_DIR = Path(os.environ.get("OPERATOR_COURSE_DIR", "/workspace/course"))

LLM_MODEL = os.environ.get("OPERATOR_LLM_MODEL", "grok-4.20-0309-non-reasoning")
LLM_TIMEOUT = int(os.environ.get("OPERATOR_LLM_TIMEOUT", "75"))
DISABLE_LLM = os.environ.get("OPERATOR_DISABLE_LLM", "") == "1"

DATA_DIR.mkdir(parents=True, exist_ok=True)
