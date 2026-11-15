"""Capture every page from a running server (default: live 8850) into screens/live/. Read-only: it only signs in as DEMO roles and
clicks tabs (GET requests); it never presses action buttons.
Usage: PYTHONPATH=. .venv/bin/python scripts/capture_screens.py [base] [--loom] [--session role=token ...]  (note: a page load polls /api/health, which can make a 1-token AI check on an AI-enabled server; point it at an OPERATOR_DISABLE_LLM=1 instance for zero AI calls)   (--loom: 1280x720 Loom frame, owner tabs only)"""
import sys
from operator_ai import screens
# the app has no in-page demo sign-in any more (launch v2 CP-01): pass a signed-in session per role, e.g. --session owner=<token>
sessions = dict(a.split("=", 1) for a in sys.argv[sys.argv.index("--session") + 1:] if "=" in a) if "--session" in sys.argv else {}
args = [a for a in sys.argv[1:] if not a.startswith("--") and "=" not in a]
base = args[0] if args else "http://127.0.0.1:8850"
if "--loom" in sys.argv:
    problems, shots, fp = screens.capture(base, "screens/live", roles=["owner"], viewports=["loom"], full_page=False, sessions=sessions)
else:
    problems, shots, fp = screens.capture(base, "screens/live", roles=list(sessions) or None, full_page=False, sessions=sessions)
print(f"{len(shots)} screenshots, first paint {fp:.2f}s"); print("\n".join(problems) or "no problems")
