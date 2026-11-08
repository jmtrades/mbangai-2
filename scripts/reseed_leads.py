"""Re-seed DEMO leads for the ICP mix (high-ticket coaches ~$40k-$400k/mo, ~10% small). Archives (does not delete) queue items from
earlier DEMO lead runs so the Approval Queue is clean for camera. Take a backup first: scripts/backup.sh"""
import json, sys, time
from operator_ai import db, seed, pipeline, live_ops
# Audit fix (PRODUCTION_DATA_AUDIT F-07): this used to write fictional leads into whatever database was the default, i.e. the
# REAL owner database (data/operator.db). It now writes only into the separate pitch demo database and never in production.
if live_ops.production(): sys.exit("refused: OPERATOR_ENV=production (fictional DEMO leads are development/test only).")
if not db.split(): sys.exit("refused: no separate demo database (single-file mode); fictional leads would land in the real database.")
_bind = db.bind(db.DEMO_DB)
db.init()
n_old = db.q("SELECT COUNT(*) n FROM leads WHERE demo=1", one=True)["n"]
db.x("DELETE FROM leads WHERE demo=1")
for name, email, src, msg, a in seed.LEADS:
    db.x("INSERT INTO leads(name,email,source,message,answers,status,created,demo) VALUES(?,?,?,?,?,'new',?,1)", (name, email, src, msg, json.dumps(a), time.time()))
ids = pipeline.make_leads(300, "seed", seed=11)
arch = db.x("UPDATE queue SET status='archived_demo' WHERE demo=1 AND agent='sales' AND status IN ('pending','blocked_guardrail')")
n_arch = db.q("SELECT COUNT(*) n FROM queue WHERE status='archived_demo'", one=True)["n"]
db.audit("owner", "reseeded_demo_leads", "leads", f"removed {n_old} DEMO leads, created {len(ids) + len(seed.LEADS)}; archived {n_arch} old DEMO sales drafts")
revs = [json.loads(r["answers"])["revenue"] for r in db.q("SELECT answers FROM leads WHERE demo=1")]
print({"removed": n_old, "created": len(revs), "archived_queue": n_arch, "with_figure(rev>=40k)": sum(r >= 40000 for r in revs), "small": sum(r < 40000 for r in revs)})
