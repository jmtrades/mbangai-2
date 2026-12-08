"""pkg20: durable member and per-client memory. User-keyed, tenant-bound rows with provenance; a correction supersedes the stale fact (old
row kept, marked superseded, never recalled); deletion is honoured everywhere and cancels writes still in flight (tombstone); per-member
caps prune the oldest low-value rows with an audit line but never goals or corrections; key-like text is refused with an audit line; another
tenant can't read a tenant's memory; context_for() hands generators the block plus the ids it used. All offline, DEMO data only."""
import importlib, json, threading, time, uuid
import pytest
from operator_ai import db, tenancy, member_memory as MM, client_memory as CM, agent_memory as AM

PW = "correct-horse-battery-1"
OWNER = {"role": "owner", "username": "boss"}

def tenant(name="Mem Co"):
    t = f"m{uuid.uuid4().hex[:8]}"; tenancy.provision(t, name, "client", owner_username="boss", owner_password=PW); return t

def restart():
    """Simulate a process restart: module state (schema-ready cache, locks) is rebuilt; only the database remains."""
    importlib.reload(MM); importlib.reload(CM); importlib.reload(AM)
    assert MM._READY == set()

def audit(prefix):
    return db.q("SELECT * FROM audit WHERE action LIKE ? ORDER BY id", (prefix + "%",))

@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    monkeypatch.setattr(CM, "SYNC", True)
    monkeypatch.setattr(CM, "SEARCH", lambda q: [])
    monkeypatch.setattr(CM, "FETCH", lambda u: None)

# ------------------------------------------------------------------ isolation: members, clients, tenants, across a restart
def test_two_members_in_one_tenant_never_contaminate_each_other_even_after_restart():
    t = tenant()
    with tenancy.use(t):
        MM.save("ann", "fact", "My niche is roofers in Leeds", "auto", 1, key="my niche")
        MM.save("bob", "fact", "My niche is dentists in Hull", "auto", 2, key="my niche")
        MM.save("ann", "goal", "My goal is to sign 5 roofing firms", "auto", 1, key="goal")
        for who, mine, theirs in (("ann", "roofers", "dentists"), ("bob", "dentists", "roofers")):
            b = MM.block(who, "how should I target my niche?")
            assert mine in b and theirs not in b
            assert theirs not in (MM.recall_answer(who) or "")
            assert all(theirs not in r["text"] for r in MM.relevant(who, "niche", MM.ABOUT))
            assert all(theirs not in r["fact"] for r in AM.relevant(who, "what's my niche"))
    restart()
    with tenancy.use(t):                                                     # same database, fresh module state (new process)
        assert [r["text"] for r in MM.list_("ann", ["fact"])] == ["My niche is roofers in Leeds"]
        assert [r["text"] for r in MM.list_("bob", ["fact"])] == ["My niche is dentists in Hull"]
        assert "dentists" not in MM.block("ann", "my niche") and "roofers" not in MM.block("bob", "my niche")
        assert MM.list_("bob", ["goal"]) == [] and len(MM.list_("ann", ["goal"])) == 1
        # provenance travels with every row: source, thread, timestamp, key
        p = MM.list_("ann", ["fact"])[0]["provenance"]
        assert p["source"] == "auto" and p["thread"] == 1 and p["key"] == "my niche" and p["timestamp"] and p["version"] == 1

def test_two_clients_in_one_workspace_never_contaminate_each_other_even_after_restart():
    t = tenant()
    with tenancy.use(t):
        a, _ = CM.add(OWNER, "DEMO Acme Fitness", research=False); b, _ = CM.add(OWNER, "DEMO Bright Dental", research=False)
        CM.add_note(OWNER, a["id"], "launch is 1 Dec, no discounting"); CM.add_note(OWNER, b["id"], "they only want morning calls")
        CM.set_field(OWNER, a["id"], "offer", "12-week dad bod programme"); CM.set_field(OWNER, b["id"], "offer", "Invisalign consults")
    restart()
    with tenancy.use(t):
        ba = CM.block(OWNER, "write hooks for DEMO Acme Fitness"); bb = CM.block(OWNER, "write hooks for DEMO Bright Dental")
        assert "no discounting" in ba and "dad bod" in ba and "morning calls" not in ba and "Invisalign" not in ba
        assert "morning calls" in bb and "Invisalign" in bb and "no discounting" not in bb and "dad bod" not in bb
        cx = CM.context_for(OWNER, "plan for DEMO Acme Fitness")
        assert cx["client"]["id"] == a["id"] and all(i.startswith(f"client:{a['id']}") for i in cx["ids"]) and f"client:{a['id']}:offer" in cx["ids"]
        # a client-field provenance: who wrote it, when, which version
        prov = CM.get(OWNER, a["id"])["profile"]["offer"]["user_prov"]
        assert prov["by"] == "boss" and prov["source"] == "user" and prov["version"] == 1 and prov["at"]
        # another user of the same workspace sees neither client
        assert CM.block({"role": "coach", "username": "someone-else"}, "hooks for DEMO Acme Fitness") == ""

def test_another_tenant_cannot_read_the_first_tenants_memory():
    a, b = tenant("Alpha"), tenant("Beta")
    with tenancy.use(a):
        i = MM.save("boss", "fact", "My price is £3,000 for 12 weeks", "remembered")
        c, _ = CM.add(OWNER, "DEMO Acme Fitness", research=False); CM.add_note(OWNER, c["id"], "note about launch timing")
        MM.delete("boss", MM.save("boss", "fact", "My niche is plumbers", "auto", 1, key="my niche"))
    with tenancy.use(b):                                                     # same username, other workspace: nothing at all
        assert MM.list_("boss") == [] and MM.get("boss", i) is None and MM.block("boss", "what's my price") == "" and MM.recall_answer("boss") is None
        assert MM.history("boss", i) == [] and MM.tombstone("boss", "my niche") is None
        assert AM.context_for("boss", "hooks for DEMO Acme Fitness about my price") == {"block": "", "ids": []}
        assert CM.list_clients(OWNER) == [] and CM.get(OWNER, c["id"]) is None
        assert audit("memory.") == []                                        # not even the audit trail crosses
    with tenancy.use(a):
        assert MM.get("boss", i)["text"] == "My price is £3,000 for 12 weeks" and MM.tombstone("boss", "my niche")

# ------------------------------------------------------------------ correction supersedes, provenance kept
def test_correction_supersedes_stale_fact_across_restart_and_edit_records_provenance():
    t = tenant()
    with tenancy.use(t):
        v1 = MM.save("ann", "fact", "My niche is roofers", "auto", 1, key="my niche")
    restart()
    with tenancy.use(t):
        v2 = MM.save("ann", "fact", "My niche is plumbers", "auto", 2, key="my niche")
        assert v2 != v1
        assert [r["text"] for r in MM.list_("ann", ["fact"])] == ["My niche is plumbers"]          # new version wins everywhere
        assert "roofers" not in MM.block("ann", "my niche") and "roofers" not in MM.recall_answer("ann")
        assert all("roofers" not in r["fact"] for r in AM.relevant("ann", "what's my niche"))
        old = MM.get("ann", v1)                                                                      # old row kept, marked superseded
        assert old and old["superseded_by"] == v2 and old["provenance"]["superseded_by"] == v2
        new = MM.get("ann", v2)
        assert new["version"] == 2 and new["lineage"] == v1 and new["provenance"]["corrected_from"] == v1 and new["provenance"]["thread"] == 2
        hist = MM.history("ann", v2)
        assert [h["text"] for h in hist] == ["My niche is roofers", "My niche is plumbers"] and [h["superseded"] for h in hist] == [True, False]
        # the member's own edit: a third version with edit provenance; editing via the stale id still corrects the live head
        e = MM.edit("ann", v1, "My niche is HVAC companies")
        assert e["version"] == 3 and e["source"] == "edited" and e["provenance"]["edited_from"] == v1 and e["provenance"]["by"] == "ann"
        assert [r["text"] for r in MM.list_("ann", ["fact"])] == ["My niche is HVAC companies"]
        assert MM.get("ann", v2)["superseded_by"] == e["id"]
        assert any(a["action"] == "memory.edit" for a in audit("memory."))
        # deleting by any id in the lineage removes every version
        assert MM.delete("ann", v1) and MM.list_("ann", ["fact"]) == [] and MM.get("ann", e["id"]) is None and MM.history("ann", v2) == []

def test_client_field_correction_keeps_superseded_version_and_note_deletion_is_honoured():
    with tenancy.use(tenant()):
        c, _ = CM.add(OWNER, "DEMO Acme Fitness", research=False)
        CM.set_field(OWNER, c["id"], "offer", "8-week programme at £197"); CM.set_field(OWNER, c["id"], "offer", "12-week programme at £297")
        off = CM.get(OWNER, c["id"])["profile"]["offer"]
        assert off["user"] == "12-week programme at £297" and off["user_prov"]["version"] == 2
        assert off["history"][0]["text"] == "8-week programme at £197" and off["history"][0]["superseded"] is True
        assert "£197" not in CM.block(OWNER, "hooks for DEMO Acme Fitness") and "£297" in CM.block(OWNER, "hooks for DEMO Acme Fitness")
        CM.add_note(OWNER, c["id"], "hates long copy"); CM.add_note(OWNER, c["id"], "launch is 1 Dec")
        assert CM.delete_note(OWNER, c["id"], "hates long copy") == 1
        b = CM.block(OWNER, "hooks for DEMO Acme Fitness"); assert "hates long copy" not in b and "launch is 1 Dec" in b
        assert "note:0" in " ".join(CM.context_for(OWNER, "DEMO Acme Fitness")["ids"]) and CM.delete_note(OWNER, c["id"], "never there") == 0
        assert any(h["kind"] == "note_deleted" for h in CM.history(OWNER, c["id"]))

# ------------------------------------------------------------------ deletion honoured everywhere + cancels in-flight writes
def test_deletion_during_a_long_turn_cancels_the_pending_write_for_that_key():
    t = tenant()
    with tenancy.use(t):
        started = time.time() - 30                                           # a research/agent turn that began half a minute ago
        i = MM.save("ann", "fact", "My niche is roofers", "auto", 1, key="my niche")
        assert "roofers" in MM.block("ann", "my niche")
        assert MM.delete("ann", i)                                           # the member deletes it while the turn is still running
        ts = MM.tombstone("ann", "my niche"); assert ts and ts >= started
        path, out = db.path(), {}
        def late_write():
            with db.use(path): out["id"] = MM.save("ann", "fact", "My niche is roofers (from research)", "auto", 1, key="my niche", started=started)
        th = threading.Thread(target=late_write); th.start(); th.join(5)
        assert out["id"] is None                                             # cancelled: nothing written back
        assert MM.list_("ann") == [] and MM.block("ann", "my niche") == "" and MM.recall_answer("ann") is None
        assert AM.relevant("ann", "what's my niche") == [] and AM.direct("ann", "what's my niche?") is None
        cancelled = [a for a in audit("memory.write_cancelled")]
        assert cancelled and json.loads(cancelled[0]["detail"])["deleted_at"] == ts and "roofers" not in json.dumps(cancelled)
        # an auto write for the same key without a start time is cancelled too (the deletion is newer than any pending write)
        assert MM.save("ann", "fact", "My niche is roofers", "auto", 3, key="my niche") is None
        # an explicit later statement by the member beats the deletion and clears the tombstone
        j = MM.save("ann", "fact", "My niche is solar installers", "remembered", 4, key="my niche")
        assert j and MM.tombstone("ann", "my niche") is None and "solar" in MM.block("ann", "my niche")
        # ...but an explicit write that STARTED before the deletion is still cancelled
        assert MM.delete("ann", j)
        assert MM.save("ann", "fact", "My niche is solar installers", "remembered", 4, key="my niche", started=started) is None
        assert any(a["action"] == "memory.delete" for a in audit("memory."))

def test_forget_everything_leaves_tombstones_and_nothing_returns():
    with tenancy.use(tenant()):
        MM.save("ann", "fact", "My niche is roofers", "auto", 1, key="my niche"); MM.save("ann", "conversation", "Chat about roofers", "auto", 1, key="thread:1")
        assert MM.delete_all("ann") == 2 and MM.list_("ann") == [] and MM.tombstone("ann", "thread:1") and MM.tombstone("ann", "my niche")
        assert MM.save("ann", "conversation", "Chat about roofers again", "auto", 1, key="thread:1") is None   # the running turn's summary stays gone
        assert MM.recall_answer("ann") is None and AM.context_for("ann", "roofers") == {"block": "", "ids": []}

# ------------------------------------------------------------------ caps
def test_caps_prune_oldest_low_value_rows_with_an_audit_line_but_keep_goals_and_corrections(monkeypatch):
    monkeypatch.setattr(MM, "ROW_CAP", 6)
    with tenancy.use(tenant()):
        g = MM.save("ann", "goal", "My goal is to sign 5 roofing firms", "auto", 1, key="goal")
        f1 = MM.save("ann", "fact", "My niche is roofers", "auto", 1, key="my niche")
        f2 = MM.save("ann", "fact", "My niche is plumbers", "auto", 1, key="my niche")           # a correction (version 2)
        MM.save("ann", "fact", "I sell a £3k retainer", "auto", 1)                          # plain, low-ish value fact
        for n in range(8):
            MM.save("ann", "conversation", f"Chat {n} about roofing ads and DEMO numbers", "auto", n, key=f"thread:{n}")
        live = MM.list_("ann", limit=1000)
        assert len(live) <= 6
        ids = {r["id"] for r in live}
        assert g in ids and f2 in ids                                                              # goal and correction survive
        assert MM.get("ann", f1)["superseded_by"] == f2                                            # the superseded history of the correction survives too
        convs = [r for r in live if r["kind"] == "conversation"]
        assert convs and all(int(r["text"].split()[1]) >= 4 for r in convs)                        # the oldest conversations went first
        pr = audit("memory.prune"); assert pr
        d = json.loads(pr[-1]["detail"]); assert d["removed"] >= 1 and d["kinds"].get("conversation") and d["protected_kept"] is True
        assert "roofing" not in json.dumps(pr)                                                     # the audit line names counts/kinds, never text
    # byte cap, same rules
    monkeypatch.setattr(MM, "ROW_CAP", 2000); monkeypatch.setattr(MM, "BYTE_CAP", 400)
    with tenancy.use(tenant()):
        g = MM.save("bob", "goal", "My goal is to hit £20k a month by March", "auto", 1, key="goal")
        for n in range(6): MM.save("bob", "coaching", f"Coaching gist {n}: " + "keep the offer simple and the call short " * 3, "auto", n)
        live = MM.list_("bob", limit=1000)
        assert sum(len(r["text"]) for r in live) <= 400 and g in {r["id"] for r in live} and audit("memory.prune")

def test_client_notes_cap_prunes_oldest_with_audit(monkeypatch):
    monkeypatch.setattr(CM, "MAX_NOTES", 3)
    with tenancy.use(tenant()):
        c, _ = CM.add(OWNER, "DEMO Acme Fitness", research=False)
        for n in range(5): CM.add_note(OWNER, c["id"], f"note {n}")
        notes = [n["text"] for n in CM.get(OWNER, c["id"])["profile"]["notes"]]
        assert notes == ["note 2", "note 3", "note 4"]
        assert audit("client_memory.prune_notes") and any(h["kind"] == "pruned" for h in CM.history(OWNER, c["id"]))

# ------------------------------------------------------------------ no secrets
def test_secret_like_text_is_refused_with_an_audit_line_and_never_stored():
    with tenancy.use(tenant()):
        bad = ["my api key is sk-abcdefghijklmnopqrstuv", "token AbCdEfGhIjKlMnOpQrStUvWxYz0123456789", "my password is hunter2", "card 4111111111111111"]
        for s in bad:
            with pytest.raises(ValueError): MM.save("ann", "fact", s, "remembered")
            with pytest.raises(ValueError): AM.add("ann", s)
        i = MM.save("ann", "fact", "My niche is roofers", "remembered")
        with pytest.raises(ValueError): MM.edit("ann", i, bad[0])
        c, _ = CM.add(OWNER, "DEMO Acme Fitness", research=False)
        with pytest.raises(ValueError): CM.add_note(OWNER, c["id"], bad[1])
        with pytest.raises(ValueError): CM.set_field(OWNER, c["id"], "offer", bad[0])
        assert MM.extract("remember my api key is sk-abcdefghijklmnopqrstuv") == []
        rows = db.q("SELECT text FROM member_memory") + [{"text": json.dumps(CM.get(OWNER, c["id"])["profile"])}]
        assert all("sk-abcdef" not in r["text"] and "AbCdEfGh" not in r["text"] and "hunter2" not in r["text"] and "4111" not in r["text"] for r in rows)
        ref = audit("memory.refused_secret") + audit("client_memory.refused_secret")
        assert len(ref) >= len(bad) + 3 and "sk-abcdef" not in json.dumps(ref) and "hunter2" not in json.dumps(ref)   # audited, never echoed

# ------------------------------------------------------------------ profile-to-generator interface
def test_context_for_returns_the_block_and_ids_that_exist():
    with tenancy.use(tenant()):
        f = MM.save("ann", "fact", "My niche is roofers in Leeds", "auto", 1, key="my niche")
        g = MM.save("ann", "goal", "My goal is to sign 5 roofing firms", "auto", 1, key="goal")
        p = MM.save("ann", "preference", "I prefer short punchy copy", "auto", 1)
        cv = MM.save("ann", "conversation", "Chat \"Roofing ads\" (1 message from you): you asked about roofing ads for roofers", "auto", 7, key="thread:7")
        q = "how should I target roofers with my ads?"
        cx = MM.context_for("ann", q, tid=1)
        assert cx["block"] == MM.block("ann", q, tid=1) and cx["block"]                            # block() behaviour unchanged
        have = {r["id"] for r in MM.list_("ann")}
        assert cx["ids"] and set(cx["ids"]) <= have and f in cx["ids"] and g in cx["ids"] and p in cx["ids"] and cv in cx["ids"]
        assert len(cx["ids"]) == len(set(cx["ids"])) and cx["block"].count("roofers in Leeds") == 1
        AM.add("ann", "my close rate is about 25%")
        c, _ = CM.add(OWNER, "DEMO Acme Fitness", research=False)
        ax = AM.context_for("boss", "write hooks for DEMO Acme Fitness")
        assert AM.scoped(ax["block"], "write hooks for DEMO Acme Fitness") == AM.block("boss", "write hooks for DEMO Acme Fitness") and f"client:{c['id']}" in ax["ids"]
        ax = AM.context_for("ann", "what's my close rate for roofers?")
        assert AM.scoped(ax["block"], "what's my close rate for roofers?") == AM.block("ann", "what's my close rate for roofers?") and set(i for i in ax["ids"] if isinstance(i, int)) <= {r["id"] for r in MM.list_("ann")}
        assert any("close rate" in r["text"] for r in MM.list_("ann") if r["id"] in ax["ids"])
        assert MM.delete("ann", f)
        assert f not in MM.context_for("ann", q)["ids"] and "Leeds" not in MM.context_for("ann", q)["block"]  # a deleted id is never handed out
        assert MM.context_for("nobody", q) == {"block": "", "ids": []} and MM.context_for("", q) == {"block": "", "ids": []}
