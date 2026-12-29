"""B10: the one rule for "is this a test workspace?", and the one list the owner's pages count. The unit is always a workspace.

The Members list, the command centre, the credits page and the usage page each had their own mix of rules, so one page tagged 41 rows while
another's switch said 33. The owner's own mark wins; then demo ids, the workspace name, and the name or email of the people in it.

The support queue and billing alerts keep the narrower tenancy.is_test (the owner's mark or the workspace name): a paying member whose
email merely looks like a test must never lose a support request."""
import re

from . import tenancy

USER_RX = re.compile(r"(^|[^a-z])(e2e|qa|test|tester|smoke|livetest|seed|seeded)([^a-z]|$)", re.I)
EMAIL_DOMAINS = ("example.com", "example.org", "mail.grokbot.com", "test.com")
_PEOPLE = {}   # tid -> (database signature, users, sign-up email)


def reason(t, users=(), email=""):
    """Why a workspace counts as test or demo, '' for a real member."""
    from . import owner_command
    if owner_command.is_demo(t): return "demo or sample workspace"
    if tenancy.is_test(t): return "marked as a test workspace"
    if tenancy.test_mark(t.get("id")) is False: return ""   # the owner said it is real
    if USER_RX.search(t.get("name") or ""): return "test workspace name"
    for u in users or []:
        for v in (u.get("display") or "", u.get("username") or ""):
            if USER_RX.search(v): return f"test-style name: {v[:40]}"
    for e in [email] + [u.get("username") or "" for u in users or []]:
        e = (e or "").lower()
        if "@" in e and (e.split("@", 1)[1] in EMAIL_DOMAINS or "+e2e" in e or "+test" in e or "+mbang-" in e): return f"test email: {e[:60]}"
    return ""


def _people(t):
    from . import owner_command as oc
    p = oc._path(t)
    if not p.exists(): return [], ""
    sig, had = oc._sig(p), _PEOPLE.get(t["id"])
    if had and had[0] == sig: return had[1:]
    with oc._ro(p) as c: users = oc._q(c, "SELECT username, display FROM users ORDER BY id")
    r = tenancy.reg_exec("SELECT email_lower e FROM pending_signups WHERE tid=? AND kind='signup'", (t["id"],), one=True)
    _PEOPLE[t["id"]] = (sig, users, (r or {}).get("e") or "")
    return _PEOPLE[t["id"]][1:]


def why(t):
    """reason(), with the workspace's own people looked up. A workspace that can't be read is judged on its mark, id and name."""
    try: users, email = _people(t)
    except Exception: users, email = [], ""
    return reason(t, users, email)


def is_test(t): return bool(why(t))


def owner_clients(include_test=False):
    """Filter before scheduling wallet work, even when the scan times out."""
    from .buyer import SAMPLE_TID
    selected = []
    tests = 0
    for t in tenancy.all_tenants():
        if t.get("legacy") or t.get("kind") != "client" or t["id"] == SAMPLE_TID:
            continue
        test = is_test(t)
        tests += int(test)
        if include_test or not test:
            selected.append({**t, "test": test})
    selected.sort(key=lambda t: (t["test"], t.get("status") != "active", -(t.get("created") or 0), t["id"]))
    return selected, tests
