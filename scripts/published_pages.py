"""FINAL A6: list every published page across all workspaces (read-only; this script never unpublishes anything).
Run in the Render shell as the app user:
  setpriv --reuid=10001 --regid=10001 --clear-groups /app/.venv/bin/python /app/scripts/published_pages.py
Junior decides what to take down (the page's Unpublish button in its own workspace)."""
import json, sys
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

def main():
    from operator_ai import sites
    rows = sites.published_all()
    for r in rows:
        print(json.dumps(r, default=str))
    print(f"{len(rows)} published page(s)")
    return 0

if __name__ == "__main__":
    sys.exit(main())
