"""Capture every page from a running server (default: live 8850) into screens/live/. Read-only: it only signs in as DEMO roles and
clicks tabs (GET requests); it never presses action buttons.  Usage: PYTHONPATH=. .venv/bin/python scripts/capture_screens.py [base]"""
import sys
from operator_ai import screens
base = sys.argv[1] if len(sys.argv) > 1 else "http://127.0.0.1:8850"
problems, shots, fp = screens.capture(base, "screens/live", full_page=False)
print(f"{len(shots)} screenshots, first paint {fp:.2f}s"); print("\n".join(problems) or "no problems")
