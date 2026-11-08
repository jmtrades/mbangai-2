"""Package 32/35 (+59): objection-drill state is per TENANT + MEMBER, never one shared owner deck. Covers the schema migration
(owner-keyed rows kept, backup table for rollback, row counts checked), the owner's one-time claim of legacy 'owner' cards, the
documented rollback, and cross-member / cross-tenant isolation through the signed-in wrappers the routes use."""
import time
import pytest
from operator_ai import db, beyond, tenancy
from tests.exec_fakes import tenant

DAY = 86400
OWNER = {"role": "owner", "username": "boss"}
COACH = {"role": "coach", "username": "coach-cara"}
MEMBER = {"role": "member", "username": "member-max"}

def _fresh_ensure():
    beyond._DRILLS_OK.discard(str(db.path())); beyond._ensure_drills()

def _pre_tenant_table():
    """The Package 35 shape: member column, no tenant, UNIQUE(member, objection, prompt), with real progress on the shared 'owner' deck."""
    db.x("DROP TABLE IF EXISTS drill_cards"); db.x(f"DROP TABLE IF EXISTS {beyond.DRILL_BACKUP}")
    db.x("CREATE TABLE drill_cards(id INTEGER PRIMARY KEY, member TEXT NOT NULL DEFAULT 'owner', objection TEXT, prompt TEXT, answer_rules TEXT, source TEXT, "
         "box INTEGER DEFAULT 0, due REAL, last REAL, reps INTEGER DEFAULT 0, streak INTEGER DEFAULT 0, mastered_at REAL, UNIQUE(member, objection, prompt))")
    db.x("INSERT INTO drill_cards(id,member,objection,prompt,answer_rules,source,box,due,last,reps,streak) VALUES(1,'owner','legacy price','legacy prompt A','[]','x',3,0,0,5,2)")
    db.x("INSERT INTO drill_cards(id,member,objection,prompt,answer_rules,source,box,due,last,reps,streak) VALUES(2,'owner','legacy time','legacy prompt B','[]','x',1,0,0,1,1)")
    db.x("INSERT INTO drill_cards(id,member,objection,prompt,answer_rules,source,box,due,last,reps,streak) VALUES(3,'member-max','legacy price','legacy prompt A','[]','x',0,0,0,0,0)")

def test_migration_keys_rows_by_tenant_keeps_values_and_a_rollback_copy():
    t = tenant()
    with tenancy.use(t):
        _pre_tenant_table(); _fresh_ensure()
        cols = {r["name"] for r in db.q("PRAGMA table_info(drill_cards)")}; assert "tenant" in cols
        rows = {r["id"]: r for r in db.q("SELECT * FROM drill_cards")}
        assert len(rows) == 3 and {r["tenant"] for r in rows.values()} == {t}
        assert rows[1]["member"] == "owner" and rows[1]["box"] == 3 and rows[1]["reps"] == 5 and rows[1]["streak"] == 2
        bak = db.q(f"SELECT * FROM {beyond.DRILL_BACKUP} ORDER BY id"); assert [b["id"] for b in bak] == [1, 2, 3] and "tenant" not in bak[0]
        idx = " ".join(r["sql"] or "" for r in db.q("SELECT sql FROM sqlite_master WHERE tbl_name='drill_cards'"))
        assert "UNIQUE(tenant, member, objection, prompt)" in idx
        _fresh_ensure(); assert db.q("SELECT COUNT(*) n FROM drill_cards", one=True)["n"] == 3   # idempotent: a second start changes nothing

def test_owner_claims_legacy_cards_once_and_no_member_inherits_them():
    t = tenant()
    with tenancy.use(t):
        _pre_tenant_table(); _fresh_ensure()
        m = beyond.drills_for(MEMBER)                                    # a member never sees the shared 'owner' progress
        assert m["member"] == "member-max" and all(c["member"] == "member-max" for c in m["due"])
        assert not db.q("SELECT 1 FROM drill_cards WHERE member='member-max' AND box=3")
        c = beyond.drills_for(COACH); assert all(x["member"] == "coach-cara" for x in c["due"])
        assert db.q("SELECT COUNT(*) n FROM drill_cards WHERE member='owner'", one=True)["n"] == 2   # still the sentinel's after member/coach reads
        o = beyond.drills_for(OWNER)
        moved = db.q("SELECT * FROM drill_cards WHERE member='boss' AND objection='legacy price'", one=True)
        assert moved and moved["id"] == 1 and moved["box"] == 3 and moved["reps"] == 5     # the owner's progress came with the card
        assert db.q("SELECT COUNT(*) n FROM drill_cards WHERE member='owner'", one=True)["n"] == 0
        assert o["member"] == "boss" and all(x["member"] == "boss" for x in o["due"])
        assert beyond.claim_legacy(OWNER) == 0                            # once only

def test_rollback_restores_the_pre_migration_table():
    t = tenant()
    with tenancy.use(t):
        _pre_tenant_table(); _fresh_ensure(); beyond.drills_for(OWNER)
        # docs/RELEASE_RUNBOOK.md rollback for this migration
        db.x("DROP TABLE drill_cards"); db.x(f"ALTER TABLE {beyond.DRILL_BACKUP} RENAME TO drill_cards")
        cols = {r["name"] for r in db.q("PRAGMA table_info(drill_cards)")}; assert "tenant" not in cols and "member" in cols
        rows = {r["id"]: r for r in db.q("SELECT * FROM drill_cards")}
        assert rows[1]["member"] == "owner" and rows[1]["box"] == 3 and len(rows) == 3
        db.x("DROP TABLE drill_cards"); _fresh_ensure()                  # leave a clean current-shape table for the next test

def test_two_members_in_one_workspace_never_share_or_overwrite_state():
    t = tenant(); now = time.time()
    with tenancy.use(t):
        db.x("DROP TABLE IF EXISTS drill_cards"); _fresh_ensure()
        a = beyond.drills_for(MEMBER, now=now)["due"][0]; b = beyond.drills_for(COACH, now=now)["due"][0]
        assert a["id"] != b["id"] and (a["objection"], a["prompt"]) == (b["objection"], b["prompt"])
        with pytest.raises(ValueError, match="no such card"): beyond.grade_for(COACH, a["id"], "good", now=now)
        with pytest.raises(ValueError): beyond.roleplay_for(COACH, a["id"], opt_in=True)
        r = beyond.grade_for(MEMBER, a["id"], "easy", answer="Totally fair. What would need to be true for this to work?", now=now)
        assert r["member"] == "member-max" and r["box"] == 2 and r["counted_as_recall"]
        b2 = db.q("SELECT * FROM drill_cards WHERE id=?", (b["id"],), one=True); assert b2["box"] == 0 and b2["reps"] == 0
        assert beyond.drills_for(COACH, now=now)["mastered"] == 0 and all(x["member"] == "coach-cara" for x in beyond.drills_for(COACH, now=now)["due"])

def test_same_username_in_another_tenant_is_a_different_deck():
    t1, t2 = tenant(), tenant(); now = time.time()
    with tenancy.use(t1):
        db.x("DROP TABLE IF EXISTS drill_cards"); _fresh_ensure()
        c1 = beyond.drills_for(MEMBER, now=now)["due"][0]; beyond.grade_for(MEMBER, c1["id"], "easy", now=now)
    with tenancy.use(t2):
        d2 = beyond.drills_for(MEMBER, now=now)
        assert all(x["tenant"] == t2 for x in d2["due"]) and not [x for x in d2["due"] if x["box"]]
        with pytest.raises(ValueError, match="no such card"):
            beyond.grade_for(MEMBER, c1["id"] + 10_000, "good", now=now)
    with tenancy.use(t1):
        # a row keyed to another tenant inside this database (e.g. a restored copy) is invisible here even for the same username
        db.x("INSERT INTO drill_cards(tenant,member,objection,prompt,answer_rules,source,box,due) VALUES('some-other-tenant','member-max','x','y','[]','x',4,0)")
        stray = db.q("SELECT id FROM drill_cards WHERE tenant='some-other-tenant'", one=True)["id"]
        assert stray not in [x["id"] for x in beyond.drills_for(MEMBER, limit=500, now=now + 400 * DAY)["due"]]
        with pytest.raises(ValueError, match="no such card"): beyond.grade_for(MEMBER, stray, "good", now=now)
