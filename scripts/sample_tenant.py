"""Create (or --reset) the public SAMPLE workspace: a client tenant ("sample-studio") that anyone on the sign-in page can look
around as owner, setter, coach or student. Everything in it is EXAMPLE DATA written for this sample: generic knowledge notes (not
from any course), fictional students, leads and check-ins with "(example)" in every name, no testimonials and no income claims.
Sample accounts get long random passwords that are thrown away: the only way in is the "Explore the sample" button.

  .venv/bin/python scripts/sample_tenant.py            # create if missing
  .venv/bin/python scripts/sample_tenant.py --reset    # wipe and recreate (also clears anything visitors typed)"""
import json, secrets, shutil, sys, time
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from operator_ai import tenancy, db, auth, settings, schema, buyer

TID, NAME = buyer.SAMPLE_TID, "Northstar Coaching (sample)"
BANNER = "EXAMPLE DATA: this is a shared sample workspace with fictional people and numbers."

KB = {
 "Example offer and ideal client": """EXAMPLE DATA, written for the sample workspace.
Our offer: a 12-week group coaching programme that helps independent fitness coaches turn their existing following into a steady
client pipeline. Ideal client: a coach who already trains clients one-to-one, has an Instagram audience of a few thousand, and wants
a repeatable way to book consultation calls without spending all day in DMs. Not a fit: people with no coaching experience yet, or
anyone looking for a guaranteed result. We never promise income; we teach a process and review the work every week.""",
 "Example lead qualification guide": """EXAMPLE DATA, written for the sample workspace.
Setters qualify every new lead on four things before offering a call. One: what they sell and who to. Two: whether they are the
decision maker. Three: how soon they want to start. Four: the single biggest thing holding growth back. A lead who answers all four
clearly and wants to start within three months is offered a consultation slot. A lead who is just browsing gets the free guide and a
follow-up in two weeks. Never pressure a lead, never promise results, and always tell them a real person reviews every booking.""",
 "Example weekly check-in guide": """EXAMPLE DATA, written for the sample workspace.
Every student submits a check-in each week: outreach sent, calls booked, calls held, new clients, blockers and a mood score from one
to five. Coaches read every check-in. If outreach drops two weeks in a row, the coach sends a short message asking what changed and
offers a fifteen-minute unblock call. If mood is two or lower, the coach checks in personally the same day. Celebrate effort, not
only outcomes: a student who sent their outreach every day has done the work even if no call was booked yet.""",
 "Example ad and funnel review checklist": """EXAMPLE DATA, written for the sample workspace.
When reviewing a student's ad, funnel page or video sales letter, check these in order. The hook: does the first line name the ideal
client and their problem? The promise: is it specific and honest, with no guaranteed outcome? Proof: only real, permitted examples;
no invented testimonials. The call to action: one clear next step. The page: loads fast, works on a phone, and the booking form asks
only what the setter needs. Give three fixes, most important first, and one thing that is already working.""",
 "Example first week onboarding": """EXAMPLE DATA, written for the sample workspace.
Day one: welcome call, set up the student portal, agree the ninety-day goal in their own words. Day two: write the offer statement
and ideal client description. Day three: record a short Loom walking through their current funnel for review. Day four: set the
weekly check-in reminder. Day five: first outreach block of thirty minutes. By the end of week one the student should know exactly
where their bottleneck is and what they will do about it next week.""",
}
STUDENTS = [("Alex Rivera (example)", "Strength coaching for busy parents", "onboarding", "Book 4 consult calls a month"),
            ("Bea Okafor (example)", "Online yoga for desk workers", "building", "Launch a first group cohort"),
            ("Chris Lindqvist (example)", "Run coaching for beginners", "scaling", "Fill a waitlist of 20 people"),
            ("Dana Moreau (example)", "Nutrition coaching for new runners", "at risk", "Restart daily outreach")]
LEADS = [("Eli Turner (example)", "example form", "Personal trainer, wants a steadier pipeline", 78, "hot"),
         ("Farah Khan (example)", "example DM", "Pilates instructor, exploring options for next year", 52, "warm"),
         ("Gus Patel (example)", "example webinar", "Just browsing, no coaching business yet", 21, "cold")]

def build(reset=False):
    t = tenancy.get(TID)
    if t and not reset: print("sample workspace exists:", TID); return
    if t:
        tenancy.reg_exec("DELETE FROM logins WHERE tid=?", (TID,), write=True)
        import contextlib
        with tenancy._lock, contextlib.closing(tenancy._reg()) as c: c.execute("DELETE FROM tenants WHERE id=?", (TID,)); c.commit()
        shutil.rmtree(tenancy.tenant_dir(TID), ignore_errors=True)
    t = tenancy.provision(TID, NAME, kind="client", kb_scope="own", owner_username="sample-owner", owner_password=secrets.token_urlsafe(32), by="sample_script")
    kb = tenancy.tenant_dir(TID) / "kb"; kb.mkdir(exist_ok=True)
    for title, text in KB.items(): (kb / (title.replace(" ", "_") + ".md")).write_text(f"# {title}\n\n{text}\n")
    with tenancy.use(t):
        schema.init_bound(); buyer.init_team_tables()
        settings.put("sample_workspace", True, by="sample_script"); settings.put("sample_banner", BANNER, by="sample_script")
        settings.put("business", {"name": NAME, "offer": "12-week group coaching for independent fitness coaches (example)", "icp": "Fitness coaches with an existing audience (example)",
                                  "audience": "", "price": "", "goal": ""}, by="sample_script")
        settings.put("setup_progress", {k: time.time() for k in buyer.STEPS + ("done",)}, by="sample_script")
        ids = []
        for i, (n, niche, stage, goal) in enumerate(STUDENTS):
            ids.append(db.x("INSERT INTO students(name,email,niche,offer,joined,stage,goal,last_checkin,demo,profile) VALUES(?,?,?,?,?,?,?,?,0,'{}')",
                            (n, f"student{i+1}@example.invalid", niche, "Group coaching (example)", time.strftime("%Y-%m-%d", time.localtime(time.time() - (30 - i * 6) * 86400)), stage, goal, None)))
        import datetime as dt
        for sid, base in zip(ids, (30, 18, 40, 4)):
            for w in range(4):
                wk = (dt.date.today() - dt.timedelta(weeks=3 - w)).strftime("%G-W%V")
                out = max(0, base + (w - 1) * 3 if sid != ids[-1] else base - w)
                db.x("INSERT INTO checkins(student_id,week,outreach,calls_booked,calls_shown,clients,revenue,blockers,mood,demo) VALUES(?,?,?,?,?,?,?,?,?,0)",
                     (sid, wk, out, out // 10, max(0, out // 10 - 1), 0, 0, "Example: finding time for outreach" if sid == ids[-1] else "", 2 if sid == ids[-1] and w == 3 else 4))
            db.x("UPDATE students SET last_checkin=? WHERE id=?", (wk, sid))
        for n, src, msg, score, tier in LEADS:
            db.x("INSERT INTO leads(name,email,source,message,answers,score,tier,status,created,demo) VALUES(?,?,?,?,?,?,?,?,?,0)",
                 (n, f"{n.split()[0].lower()}@example.invalid", src, msg, json.dumps({"business": msg}), score, tier, "new", time.time() - score * 600))
        for uname, role, disp, sid in (("sample-setter", "setter", "Sam (example setter)", None), ("sample-coach", "coach", "Casey (example coach)", None),
                                       ("sample-student", "student", "Alex Rivera (example)", ids[0])):
            auth.create_user(uname, role, disp, pw=secrets.token_urlsafe(32), student_id=sid, demo=False)
        db.x("UPDATE users SET display='Morgan (example owner)' WHERE username='sample-owner'")
        db.audit("sample_script", "sample_built", f"tenant:{TID}", "example data only")
    print("sample workspace ready:", TID, "(example data only)")

if __name__ == "__main__":
    from operator_ai import live_ops
    if live_ops.production(): sys.exit("refused: OPERATOR_ENV=production. The sample workspace is fictional example data (development/test only).")
    build(reset="--reset" in sys.argv)
