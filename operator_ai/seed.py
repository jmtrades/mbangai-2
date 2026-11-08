"""Fictional DEMO data. Every row has demo=1 and every name carries a (DEMO) tag. No real people or businesses."""
import datetime as dt, json, time
from . import db

STUDENTS = [("Ava Linton (DEMO)", "ava.demo@example.invalid", "dental clinics", "patient acquisition", "first client in 60 days"),
            ("Marcus Reid (DEMO)", "marcus.demo@example.invalid", "roofing contractors", "lead gen + appointment setting", "2 clients by Q1"),
            ("Priya Shah (DEMO)", "priya.demo@example.invalid", "online fitness coaches", "webinar funnel", "launch first webinar"),
            ("Tom Okafor (DEMO)", "tom.demo@example.invalid", "B2B SaaS", "VSL funnel", "replace job income"),
            ("Elena Ruiz (DEMO)", "elena.demo@example.invalid", "med spas", "ads + show-rate stack", "retain first client")]
LEADS = [("Jordan Blake (DEMO)", "jordan.demo@example.invalid", "IG DM", "Saw your post on growth operators, how does it work?",
          {"business": "Runs a high-ticket fitness coaching programme", "brand": "Halverton Fitness Coaching", "revenue": 180000, "capital": "yes", "timeline": "now", "decision": "yes", "bottleneck": "can't get consistent booked calls from ads"}),
         ("Sam Carter (DEMO)", "sam.demo@example.invalid", "Webinar", "Interested but not sure I'm ready",
          {"business": "Freelance copywriter", "revenue": 1500, "capital": "some", "timeline": "1-3 months", "decision": "yes", "bottleneck": "no idea how to find clients"}),
         ("Riley Moss (DEMO)", "riley.demo@example.invalid", "Website form", "Just browsing",
          {"business": "Student", "revenue": 0, "capital": "no", "timeline": "later", "decision": "shared", "bottleneck": "money"})]

def seed(force=False):
    db.init()
    from . import live_ops
    if live_ops.production(): return False   # production never seeds fictional rows (not even into the pitch demo database)
    if live_ops.no_fakes(): return False     # a real database (owner or member workspace) is never seeded with fixtures
    if db.q("SELECT COUNT(*) n FROM students", one=True)["n"] and not force: return False
    today = dt.date.today()
    profiles = [  # (weeks of checkins: outreach, booked, shown, clients, mood), last check-in days ago
        ([(120, 6, 5, 1, 4), (110, 5, 4, 0, 4), (90, 4, 3, 0, 3)], 3),
        ([(30, 2, 1, 0, 2), (40, 2, 1, 0, 2), (60, 3, 2, 0, 3)], 4),
        ([(80, 4, 2, 0, 3), (85, 3, 2, 0, 3)], 15),
        ([(150, 8, 6, 1, 5), (140, 7, 5, 1, 4)], 2),
        ([], None)]
    for (name, email, niche, offer, goal), (weeks, ago) in zip(STUDENTS, profiles):
        last = (today - dt.timedelta(days=ago)).isoformat() if ago is not None else None
        sid = db.x("INSERT INTO students(name,email,niche,offer,joined,stage,goal,last_checkin,demo) VALUES(?,?,?,?,?,?,?,?,1)",
                   (name, email, niche, offer, (today - dt.timedelta(days=40)).isoformat(), "active" if weeks else "new", goal, last))
        for i, (o, b, s, c, m) in enumerate(weeks):
            wk = (today - dt.timedelta(days=(ago or 0) + 7 * i)).isoformat()
            db.x("INSERT INTO checkins(student_id,week,outreach,calls_booked,calls_shown,clients,revenue,blockers,mood,demo) VALUES(?,?,?,?,?,?,?,?,?,1)",
                 (sid, wk, o, b, s, c, 0, "DEMO blocker note", m))
        db.x("INSERT INTO clients(student_id,name,niche,offer,price,monthly_goal,metrics,demo) VALUES(?,?,?,?,?,?,?,1)",
             (sid, f"{niche.title()} Co (DEMO client)", niche, offer, 0, 0, "{}"))
    for name, email, src, msg, ans in LEADS:
        db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,NULL,NULL,'new',?,1)",
             (name, email, src, msg, json.dumps(ans), time.time()))
    db.audit("system", "seeded_demo_data", "", "5 DEMO students, 3 DEMO leads")
    return True
