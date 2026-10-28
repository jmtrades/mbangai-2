"""One-off split (Junior, 21 Oct 21:07): the fictional pitch demo moves to data/demo.db; data/operator.db keeps only the real
(non-demo) accounts and what they created. Backs up first: data/backups/operator_pre_split_<ts>.db. Idempotent.
Prints counts only."""
import sqlite3, sys, time
from pathlib import Path
ROOT = Path(__file__).resolve().parents[1]; sys.path.insert(0, str(ROOT))
from operator_ai import config
DATA = Path(config.DATA_DIR); REAL = DATA / "operator.db"; DEMO = DATA / "demo.db"

# tables holding only demo/pitch activity (fictional people, mock ad account, simulated channels, load test)
DEMO_ONLY = ["students", "checkins", "leads", "clients", "crm_contacts", "crm_notes", "crm_tasks", "calls", "call_consents", "drills",
             "coach_tasks", "mock_ads", "actions", "jobs", "channel_messages", "payment_events", "mini_sessions"]
BY_USER = {"threads": "username", "uploads": "username", "projects": "username", "mcp_tokens": "username", "voice_sessions": "username",
           "channel_links": "username", "memories": "subject", "profiles": "subject", "runs": "subject", "audit": "actor"}

def tables(c): return {r[0] for r in c.execute("SELECT name FROM sqlite_master WHERE type='table'")}
def backup(src, dst):
    a = sqlite3.connect(str(src)); b = sqlite3.connect(str(dst)); a.backup(b); b.close(); a.close()

def clean_real(c, real):
    t = tables(c); ph = ",".join("?" * len(real)) or "''"; n = {}
    n["users"] = c.execute("DELETE FROM users WHERE demo!=0").rowcount
    n["sessions"] = c.execute("DELETE FROM sessions WHERE user_id NOT IN (SELECT id FROM users)").rowcount
    for tb in DEMO_ONLY:
        if tb in t: n[tb] = c.execute(f"DELETE FROM {tb}").rowcount
    for tb, col in BY_USER.items():
        if tb in t: n[tb] = c.execute(f"DELETE FROM {tb} WHERE COALESCE({col},'') NOT IN ({ph})", real).rowcount
    if "messages" in t: n["messages"] = c.execute("DELETE FROM messages WHERE thread_id NOT IN (SELECT id FROM threads)").rowcount
    if "queue" in t: n["queue"] = c.execute("DELETE FROM queue WHERE demo!=0 OR run_id IS NULL OR run_id NOT IN (SELECT id FROM runs)").rowcount
    if "workers" in t: n["workers"] = c.execute(f"DELETE FROM workers WHERE NOT (shared=1 AND owner='system') AND COALESCE(owner,'') NOT IN ({ph})", real).rowcount
    if "settings" in t: n["settings"] = c.execute("DELETE FROM settings WHERE k IN ('demo_story','scale_test','demo_cache')").rowcount
    return n

def clean_demo(c, real):
    t = tables(c); ph = ",".join("?" * len(real)) or "''"; n = {}
    n["users"] = c.execute("DELETE FROM users WHERE demo=0").rowcount
    n["sessions"] = c.execute("DELETE FROM sessions WHERE user_id NOT IN (SELECT id FROM users)").rowcount
    for tb, col in BY_USER.items():
        if tb in t and real: n[tb] = c.execute(f"DELETE FROM {tb} WHERE {col} IN ({ph})", real).rowcount
    if "messages" in t: n["messages"] = c.execute("DELETE FROM messages WHERE thread_id NOT IN (SELECT id FROM threads)").rowcount
    if "queue" in t: n["queue"] = c.execute("DELETE FROM queue WHERE run_id IS NOT NULL AND run_id NOT IN (SELECT id FROM runs)").rowcount
    return n

def main():
    if DEMO.exists() and "--force" not in sys.argv: print("demo.db already exists; nothing to do (use --force)"); return
    (DATA / "backups").mkdir(exist_ok=True)
    bk = DATA / "backups" / f"operator_pre_split_{time.strftime('%Y%m%d_%H%M%S')}.db"; backup(REAL, bk); print("backup:", bk.name)
    tmp = DEMO.with_suffix(".db.tmp"); backup(REAL, tmp)
    c = sqlite3.connect(str(REAL)); real = [r[0] for r in c.execute("SELECT username FROM users WHERE demo=0")]
    with c: nr = clean_real(c, real)
    c.execute("VACUUM"); c.close()
    d = sqlite3.connect(str(tmp))
    with d: nd = clean_demo(d, real)
    d.close(); tmp.replace(DEMO)
    print("real accounts kept:", len(real)); print("removed from the real db:", {k: v for k, v in nr.items() if v})
    print("removed from the demo db:", {k: v for k, v in nd.items() if v})

if __name__ == "__main__": main()
