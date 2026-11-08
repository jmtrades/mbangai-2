"""Reset the AI-departments pitch demo to a clean start (pick a business). Touches ONLY the demo database (data/demo.db):
archives the builder's demo builds and clears its undecided DEMO drafts from the demo approval queue. The real owner database,
AI budgets and live switches are never touched. Safe to run while the app is up.
Usage: .venv/bin/python scripts/reset_builder_demo.py"""
import sys, pathlib
sys.path.insert(0, str(pathlib.Path(__file__).resolve().parent.parent))
from operator_ai import db, departments, auth

def main():
    from operator_ai import live_ops
    if live_ops.production(): sys.exit("refused: OPERATOR_ENV=production (the pitch demo is development/test only).")
    if not db.split(): sys.exit("No separate demo database (single-file mode): refusing to reset.")
    with db.use(db.DEMO_DB):
        assert db.is_demo_db()
        departments.init()
        r = departments.reset("reset_script")
        u = db.q("SELECT username FROM users WHERE username='owner_demo'", one=True)
    print(f"Builder demo reset: {r['builds_archived']} builds archived, {r['drafts_cleared']} undecided demo drafts cleared.")
    print("Demo sign-in: http://127.0.0.1:8850/  ->  'Pitch demo' -> Owner" + ("" if u else "  (owner_demo user missing: restart the app to re-seed)"))
    print("Then open 'AI departments' in the sidebar (or http://127.0.0.1:8850/#/builder).")

if __name__ == "__main__": main()
