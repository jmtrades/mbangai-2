"""Provider-neutral member access: one grant path and one revoke path for every payment provider (parity T1).
A grant makes the student row and the sign-in, starts onboarding and queues the welcome as a DRAFT. Nothing is sent from here."""
import json, secrets
from . import db, auth


def grant(email, plan, provider, demo, name="", niche="", source=None):
    """Create (or find) the member for a paid plan. Returns a result dict; `already` when the sign-in exists."""
    email = (email or "").strip().lower()
    if not email or "@" not in email: raise ValueError("member needs an email")
    from .runtime import scrub
    name = scrub(name or email.split("@")[0] or "Member"); demo = bool(demo)
    if db.q("SELECT id FROM users WHERE username=?", (email,), one=True): return {"member": email, "already": True}
    shown = name if (not demo or "(DEMO)" in name) else f"{name} (DEMO)"
    profile = {"source": source or provider, "provider": provider, "plan": plan}
    sid = db.x("INSERT INTO students(name,email,niche,offer,joined,stage,goal,demo,profile) VALUES(?,?,?,?,date('now'),'onboarding',?,?,?)",
               (shown, email, niche or "", "", "", int(demo), json.dumps(profile)))
    code = secrets.token_urlsafe(9)
    auth.create_user(email, "student", name, pw=code, student_id=sid, demo=demo)
    from .runtime import launch
    from .agents import onboarding
    launch(onboarding.run, {"student_id": sid, "name": name, "email": email, "niche": niche or "", "goal": "", "demo": int(demo)})
    from .console import owner_name
    db.enqueue(None, "members", "welcome", "email (draft)", email, "Your access",
               f"Hi {name.split()[0]},\n\nYou're in. Sign in at the app with this email and your one-time code: {code}\n\n{owner_name()}",
               {"invite": True, "prospect_facing": False}, demo)
    return {"member": email, "student_id": sid, "onboarding": "started", "welcome": "drafted (not sent)"}


def revoke(email):
    """End access now: sessions dropped, sign-in disabled, student marked cancelled. The record stays."""
    email = (email or "").strip().lower()
    u = db.q("SELECT id FROM users WHERE username=?", (email,), one=True)
    if not u: return {"member": email, "unknown": True}
    db.x("DELETE FROM sessions WHERE user_id=?", (u["id"],)); db.x("UPDATE users SET role='student', pw='disabled$x' WHERE id=?", (u["id"],))
    db.x("UPDATE students SET stage='cancelled' WHERE email=?", (email,))
    return {"member": email, "access": "revoked"}
