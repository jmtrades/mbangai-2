"""Fictional, isolated accounts. No contact with the live service or any merchant."""

import sqlite3
from operator_ai import db, member_memory as M, memory, router
from tests.test_parity_v3 import client, _no_ai
from tests.test_agent import turn

COACH = "5k fitness coach, $120 cost per booked call, 35% show rate — what should I fix first this week?"
HOOK = "Critique this Meta ad hook ruthlessly and rewrite it: 'Are you an accounting firm owner who wants more clients? Click below to learn our system.' Then draft a 3-step appointment-setter follow-up sequence to turn a new lead into a booked call (hold for approval, do not send)."
RESEARCH = "Research accounting firm owners' biggest pain points right now and give me 5 Meta ad angles."


def test_rate_only_question(monkeypatch):
    _no_ai(monkeypatch)
    c = client("owner")
    _, m = turn(c, COACH)
    t = m["text"].lower()
    assert (
        "show rate" in t
        and "48 hours" in t
        and "sample" in t
        and "342.86" in t
        and "insufficient" not in t
    ), t
    assert router.metrics(COACH)["sample_size_unknown"]


def test_hook_sequence_has_no_pipeline_side_effects(monkeypatch):
    from operator_ai import agent_lead

    _no_ai(monkeypatch)
    c = client("owner")
    counts = lambda: [
        db.q(f"select count(*) n from {table}", one=True)["n"]
        for table in ("leads", "queue")
    ]
    before = counts()
    _, m = turn(c, HOOK)
    assert counts() == before
    assert (
        not router.eligible_lead(HOOK)
        and agent_lead.parse_lead(HOOK)["name"] == "New lead"
    )
    t = m["text"].lower()
    assert (
        "critique" in t
        and "rewrites" in t
        and "setter sequence" in t
        and t.count("3.") >= 2
    ), t
    assert any(e.get("t") == "deliverable" for e in m["meta"]["events"])


def test_research_then_angles(monkeypatch):
    from operator_ai import deep_research

    _no_ai(monkeypatch)
    c = client("owner")
    calls = []

    def run(query, **kw):
        calls.append(query)
        return {
            "sources": [
                {
                    "url": "https://example.org/research",
                    "snippet": "DEMO sample report on practice management",
                    "title": "Sample report",
                }
            ]
        }

    monkeypatch.setattr(deep_research, "run", run)
    _, m = turn(c, RESEARCH)
    t = m["text"]
    assert (
        "accounting firm owners" in calls[0]
        and "5." in t
        and "https://example.org/research" in t
    ), t
    assert not any(
        x in t.lower()
        for x in ("dental", "free demo", "doubling profit", "*headline:*")
    )


def test_metadata_migration_and_client_isolation():
    assert not M.extract("My client is a high-ticket fitness coach $5k")
    assert not M.extract("Example: My niche is coaching.")
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    conn.executescript("""create table member_memory(id integer primary key,username,kind,text,updated,archived,archived_why,superseded_by,source,prov,key);
    create table deliverables(id integer primary key,skill,title,request,markdown);
    insert into deliverables values(1,'ads','Ad angles Earlier in this chat the owner said secret','Build ads LOCKED NAMES FROM THE OFFER','Keep this');
    """)
    for name in ["A", "A", "B"]:
        conn.execute(
            "insert into member_memory(username,kind,text,updated,source) values(?, 'deliverable','Ad angles (deliverable #1, /api/mbang/deliverables/1) Lessons: hidden',2,'auto')",
            (name,),
        )
    assert memory.migrate(conn) == {"titles": 1, "cleaned": 3, "archived": 1}
    assert memory.migrate(conn, True)["archived"] == 1
    assert memory.migrate(conn, True) == {"titles": 0, "cleaned": 0, "archived": 0}
    assert tuple(
        conn.execute("select title,request,markdown from deliverables").fetchone()
    ) == ("Ad angles", "Build ads", "Keep this")
    assert [
        r[0]
        for r in conn.execute("select text from member_memory where archived is null")
    ] == ["Ad angles", "Ad angles"]
    conn.close()


FUNNEL = "Build me a VSL funnel for DEMO Peak Ledger Coaching helping accounting firm owners add $30k/mo. Offer price is $6,000. Make it bespoke and ready to share."
ROI = "Build an interactive ROI calculator web app for DEMO Peak Ledger Coaching with inputs for current monthly revenue and average client fee showing projected added revenue over 6 months in USD ($)."


def test_funnel_published_facts_and_hero(monkeypatch):
    from operator_ai import tenancy, vslfunnel as v
    from tests.exec_fakes import tenant, OWNER

    _no_ai(monkeypatch)
    with tenancy.use(tenant()):
        a = v.merge_answers(FUNNEL, {})
        assert a["who"] == "accounting firm owners"
        assert a["price"] == "$6,000" and a["client_outcome_revenue"] == "add $30k/mo"
        assert a["business_name"] == "Peak Ledger Coaching"
        assert not v.parse_free("ready to share.").get("who")
        assert not v.pick_price("generate an extra $20k/mo")
        assert v.parse_lines("Business name: Acorn")["business_name"] == "Acorn"
        bad = ["Not for people looking for a quick fix.", "Word " * 32 + "read"]
        monkeypatch.setattr(v, "ai_copy", lambda *args: {"headlines": bad})
        m = v.build(OWNER, a)
        assert v.hero_ok(m["copy"]["headline"]) and not any(map(v.hero_ok, bad))
        page = v.render_page(m, "watch", {"utm": {}})
        assert "Peak Ledger Coaching" in page
        assert "engagement letters" in page and "timesheets" in page
        assert not v.hero_ok("How to get plan for monthly growth")
        for bad_fragment in (
            "[Proof",
            "[Video",
            "DEMO Peak",
            "treat the symptom",
            "30k/mo",
            "get plan for",
            "clear plan to plan",
        ):
            assert bad_fragment not in page
        qa = v.qa_score(m)
        assert qa["score"] >= 90 and not qa["hard_fails"], qa


def test_roi_chat_exact_spec(monkeypatch):
    from operator_ai import tools_builder as tb

    _no_ai(monkeypatch)
    c = client("owner")
    assert tb.detect(ROI) == "calc"
    tid, m = turn(c, ROI)
    assert "Revenue calculator" in m["text"], m["text"]
    import re

    page = c.get(re.search(r"/s/[a-z0-9]+/app", m["text"])[0])
    assert page.status_code == 200
    for token in (
        "Current monthly revenue",
        "Average client fee",
        "Projected added revenue over 6 months",
        "Peak Ledger Coaching",
        "fee*wins*6",
        "$",
    ):
        assert token in page.text
    assert all(
        x not in page.text
        for x in ("ready-made template", "£", "DEMO Peak", "Sales calls/month")
    )
    assert "connect-src 'none'" in page.headers["Content-Security-Policy"]


def test_render_summary_counts_actual_media():
    from operator_ai import agent, verifier

    cards = [
        dict(job={"kind": k}, angle=a)
        for k, a in zip(
            ("image", "image", "image", "video"), ("Fees", "Time", "Margin", "Time")
        )
    ]
    assert (
        agent._render_summary(cards)
        == "3 images and 1 motion ad · Fees · Time · Margin. Check each card for its current status."
    )
    assert (
        verifier.ad_line("_Bring your accounts_ [PROOF: a real story]")
        == "Bring your accounts"
    )
    for line in (
        "Stop guessing.",
        "Real owners are doubling profit",
        "Consultants saw 200% more sales",
    ):
        assert not verifier.ad_line(line)


def test_checkpoint_owner_and_controls(monkeypatch):
    from operator_ai.planner import checkpoints as cp
    from types import SimpleNamespace
    from fastapi import HTTPException
    import pytest

    _no_ai(monkeypatch)
    c = client("owner")
    tid, m = turn(c, COACH)
    mid = m["id"]
    row = db.q("SELECT * FROM chat_queue WHERE mid=?", (mid,), one=True)
    user = {"username": row["username"]}
    assert cp.inspect(tid, mid, user)["steps"]
    with pytest.raises(HTTPException) as ex:
        cp.inspect(tid, mid, {"username": "DEMO other"}, "kill")
    assert ex.value.status_code == 404
    db.x("UPDATE chat_queue SET state='queued' WHERE mid=?", (mid,))
    job = SimpleNamespace(tid=tid, mid=mid, user=user, queue_claim="DEMO-test")
    assert cp.claim(job) and not cp.claim(job)
    for action, state in [
        ("pause", "paused"),
        ("resume", "running"),
        ("kill", "stopped"),
        ("resume", "stopped"),
    ]:
        assert cp.inspect(tid, mid, user, action)["state"] == state
    db.x("UPDATE chat_queue SET state='running',updated=0 WHERE mid=?", (mid,))
    assert cp.inspect(tid, mid, user)["needs_review"]


def test_liveness_while_store_loads_and_refusal_on_failure(monkeypatch):
    import asyncio
    from fastapi import FastAPI
    from httpx import AsyncClient, ASGITransport
    from operator_ai import container_app

    async def exercise(ok):
        check = asyncio.Event()

        async def hydrate():
            await check.wait()
            return ok

        monkeypatch.setattr(container_app, "hydrate", hydrate)
        inner = FastAPI()

        @inner.get("/ready")
        async def ready():
            return {"ready": True}

        gate = container_app.Bootstrap(inner)
        async with (
            gate.lifespan(),
            AsyncClient(
                transport=ASGITransport(app=gate), base_url="http://demo.invalid"
            ) as http,
        ):
            assert (await http.get("/health")).status_code == 200
            assert (await http.get("/ready")).status_code == 503
            assert (await http.post("/api/agent")).status_code == 503
            check.set()
            for _ in range(20):
                await asyncio.sleep(0)
                if gate.state != "loading":
                    break
            assert (await http.get("/ready")).status_code == (200 if ok else 503)
            if not ok:
                assert (await http.get("/health")).status_code == 503

    asyncio.run(exercise(False))
    asyncio.run(exercise(True))


def test_database_policy(tmp_path):
    from operator_ai import storage

    path = tmp_path / "DEMO.db"
    with storage.connect(path) as c:
        assert c.execute("PRAGMA journal_mode").fetchone()[0] == "wal"
        assert c.execute("PRAGMA busy_timeout").fetchone()[0] == 15000
        assert c.execute("PRAGMA synchronous").fetchone()[0] == 1
        c.execute("CREATE TABLE example(id INTEGER PRIMARY KEY)")
    with storage.connect(path, readonly=True) as ro:
        assert ro.execute("PRAGMA query_only").fetchone()[0] == 1


AD_SET = (
    "Generate 3 Meta ad images and a short motion ad for DEMO Peak Ledger Coaching."
)


def test_mixed_media_ad_prompt(monkeypatch):
    from operator_ai import agent

    _no_ai(monkeypatch)
    client("owner")
    with db.use(db.DB):
        plan, _ = agent.plan(AD_SET, 0, {"username": "owner", "role": "owner"})
        assert [(c.get("tool"), c.get("skill")) for c in plan.get("calls", [])] == [
            ("build", "ads")
        ], plan


def test_confident_router_beats_metric_mentions(monkeypatch):
    question = "Write a post on how to fix a 35% show rate"
    monkeypatch.setattr(
        router, "extract", lambda *_: router.Intent("other", {}, 0.95, "structured")
    )
    assert router.classify(question, None, {}) is None


def test_unavailable_scope_must_not_open_sandbox(monkeypatch):
    from operator_ai import test_accounts, tenancy, connections

    def unavailable(*args):
        raise RuntimeError("unknown workspace")

    monkeypatch.setattr(tenancy, "is_client", unavailable)
    assert test_accounts.ghl_location_reason("DEMO-production")
    monkeypatch.setattr(connections, "get", unavailable)
    assert test_accounts.propose_block("ghl_full", "ghl", "live", "read", {})


def test_proof_and_generic_language():
    from operator_ai import verifier, rubrics

    for phrase in rubrics.AI_WORDS:
        assert verifier.inspect("Try " + phrase + " today.")
    assert verifier.inspect("A 5% conversion rate.", "35% conversion rate.")
    assert not verifier.inspect("A 35% conversion rate.", "35% conversion rate.")


def test_hosted_script_grant_changes_per_response(monkeypatch):
    from operator_ai import tools_builder as tools
    import re

    _no_ai(monkeypatch)
    m = {
        "slug": "demo-local",
        "tool": "calc",
        "title": "DEMO calculator",
        "params": {
            "brand": "<script>untrusted</script>",
            "currency": "$",
            "spec": tools.revenue_scenario(ROI),
        },
    }
    first, policy = tools.hosted(m, "app")
    nonce = re.search(r"script-src \'nonce-([^\']+)\'", policy)[1]
    assert first.count(nonce) == 1 and f'<script nonce="{nonce}">' in first
    assert (
        "<script>untrusted" not in first and "script-src 'unsafe-inline'" not in policy
    )
    again, policy2 = tools.hosted(m, "app")
    assert nonce not in again + policy2
    assert nonce not in tools.html_for(m, "app")


def test_connections_snapshot_is_bounded_and_isolated(monkeypatch):
    import pytest
    from tests.exec_fakes import tenant
    from operator_ai import connections as c, tenancy

    a, b = tenant(), tenant()
    reads = []
    original = c._load

    def counted():
        reads.append(c._scope())
        return original()

    with tenancy.use(a):
        c.status(for_member=True)
        monkeypatch.setattr(c, "_load", counted)
        c.status(for_member=True)
        assert 1 <= len(reads) <= 6
        c.save("calendly", {"token": "DEMO"}, "test")

        def inspect(*args):
            assert c.has("calendly")
            with tenancy.use(b):
                assert not c.has("calendly")
            assert c.has("calendly")
            raise RuntimeError("interrupt card construction")

        monkeypatch.setattr(c, "_status_cards", inspect)
        with pytest.raises(RuntimeError, match="interrupt card"):
            c.status()
        assert getattr(c._CARD_READ, "ready", None) is None
        c.set_state("calendly", "revoked", "test")
        assert not c.has("calendly")


def test_disk_boot_keeps_event_loop_available(monkeypatch):
    import asyncio
    import threading
    from operator_ai import app, request_log

    async def run():
        release = threading.Event()
        entered = asyncio.Event()
        loop = asyncio.get_running_loop()

        def schema():
            loop.call_soon_threadsafe(entered.set)
            assert release.wait(timeout=4)

        monkeypatch.setattr(app, "_start", schema)
        monkeypatch.setattr(app, "_boot_workers", lambda: None)
        monkeypatch.setattr(app, "_stop_background", lambda: None)
        monkeypatch.setattr(
            app._browser_api, "start_internal_listener", lambda application: None
        )
        monkeypatch.setattr(request_log, "start_buffer", lambda: None)
        monkeypatch.setattr(request_log, "stop_buffer", lambda: None)

        async def start():
            async with app.lifespan(app.app):
                pass

        startup = asyncio.create_task(start())
        try:
            await asyncio.wait_for(entered.wait(), timeout=2)
            assert not startup.done()
            assert await app.health()
        finally:
            release.set()
            await startup

    asyncio.run(run())


def test_call_cohort_and_workspace_answers_after_coaching_selection(monkeypatch):
    network = _no_ai(monkeypatch)
    c = client("student")
    for question, required in [
        (
            "Should I lower ad spend? We have 80 bookings, 24 attended and 6 sales this month. Show the maths.",
            ("24/80 = 30%", "6/24 = 25%", "6/80 = 7.5%", "margin"),
        ),
        (
            "What should I fix with 70 bookings, 28 attended and 7 sales?",
            ("28/70 = 40%", "7/28 = 25%", "7/70 = 10%"),
        ),
        (
            "What should I fix if 28 out of 30 scheduled calls happened but just one buyer closed?",
            ("28/30 = 93.33%", "1/28 = 3.57%", "27 attended calls"),
        ),
        ("How do I change my account to light mode?", ("sun or moon", "light", "dark")),
        (
            "Explain how I can connect my calendar.",
            ("Connections", "Test connection", "read access", "time zone"),
        ),
        (
            "How do I transfer an enquiry to a human appointment setter?",
            ("Autopilot", "Take over", "Handed to you", "Resume on next DM"),
        ),
        (
            "How can I use a custom domain for a saved landing page?",
            ("Custom domain", "DNS records", "email records", "published"),
        ),
        ("Show my approvals.", ("role", "Approvals", "Nothing was sent")),
    ]:
        _, m = turn(c, question)
        assert all(v in m["text"] for v in required), (question, m["text"])
        assert not any(
            e.get("kind") in ("nav", "sources", "approval") for e in m["meta"]["events"]
        )
    assert not network


def test_coaching_evidence_rejects_ambiguous_numbers():
    from operator_ai.planner.coach_context import (
        call_sample,
        explain_calls,
        product_help,
    )

    known = "80 bookings, 24 attended and 6 sales"
    for q in [
        "my target is " + known,
        "webinar " + known,
        known + " versus last week",
        known + " and 3 purchases",
        "5 bookings, 6 attended and 1 sale",
        "80 bookings, 20-24 attended and 6 sales",
        "80 bookings, 24 attended and 6% sales",
        "80 bookings last week, 24 attended and 6 sales this week",
        "about " + known,
        "100 bookings, 24 attended and 50 sales",
        "0 bookings, 0 attended and 0 sales",
    ]:
        assert call_sample(q) == {}, q
    sample = explain_calls(call_sample("8 bookings, 0 attended, 0 sales"))
    assert "no close rate" in sample and "sample is small" in sample
    assert not product_help("How do I set light mode on Instagram?")
    assert not product_help("How can I link a content calendar to a landing page?")
    assert not product_help("Can you transfer a phone call to a human for this lead?")
    assert not product_help("How do I change my landing page to dark mode?")
    assert not product_help(
        "Can you write a guide about custom domain setup for a page?"
    )


def test_saved_funnel_reply_matches_preview_without_promising_publication(monkeypatch):
    _no_ai(monkeypatch)
    c = client("student")
    _, reply = turn(c, FUNNEL)
    previews = [
        ev["funnel"] for ev in reply["meta"]["events"]
        if ev.get("kind") == "vsl_funnel" and ev.get("t") == "card"
    ]
    assert len(previews) == 1
    preview = previews[0]
    assert preview["preview"] == f"/s/{preview['slug']}/watch"
    assert not preview["published"] and preview["qa"]["can_publish"]
    text = reply["text"].lower()
    assert "private preview" in text and "approve & go live" in text, text
    assert "no page" not in text and "video ad" not in text
    assert "is live" not in text and "is published" not in text
    assert "recording" in text and "approval" in text


def test_only_a_real_funnel_preview_can_support_a_built_page_claim():
    from operator_ai import claims_ready

    built = "Your funnel is built as a private preview."
    card = {"t": "card", "kind": "vsl_funnel"}
    valid = dict(card, funnel={"slug": "demo", "preview": "/s/demo/watch"})
    assert claims_ready.scrub(built, [valid]) == built
    assert "No video ad was made" in claims_ready.scrub("Your video ad is ready.", [valid])
    for ev in (
        card,
        dict(card, funnel={"slug": "demo", "preview": "/s/other/watch"}),
        {**valid, "kind": "vsl_intake"},
        {**valid, "t": "step"},
    ):
        assert "No page was made" in claims_ready.scrub(built, [ev])


def test_thread_and_client_indexes_preserve_scope_and_history(tmp_path, monkeypatch):
    from operator_ai import agent, client_memory as clients, threads

    user = {"username": "DEMO-index-A", "role": "student"}
    mine = user["username"]
    other = "DEMO-index-B"
    with db.use(tmp_path / "DEMO-index.sqlite"):
        db.init()
        threads.init()
        threads.init()
        # A historical unnamed chat is visible only if it has a message.
        for tid, name, title, project, hidden, archived in (
            (1, mine, "New chat", "personal", 0, 0),
            (2, other, "Consultation", "personal", 0, 0),
            (3, mine, "New chat", "personal", 0, 0),
            (4, mine, "Consultation", "other", 0, 0),
            (5, mine, "New chat", "personal", 1, 0),
            (6, mine, "Consultation", "personal", 0, 1),
        ):
            db.x("INSERT INTO threads(id, username, title, project, source, updated, test, archived) VALUES(?,?,?,?,?,?,?,?)",
                 (tid, name, title, project, agent.SOURCE, tid, hidden, archived))
            if tid != 3:
                db.x("INSERT INTO messages(thread_id,text) VALUES(?,?)", (tid, "Consultation details"))
        queries = []
        original = db.q

        def capture(sql, args=(), one=False):
            if "FROM threads WHERE username" in sql or "FROM client_profiles WHERE owner" in sql:
                queries.append([r["detail"] for r in original("EXPLAIN QUERY PLAN " + sql, args)])
            return original(sql, args, one)

        monkeypatch.setattr(db, "q", capture)
        for fetch in (agent.list_threads, threads.list_threads):
            assert [r["id"] for r in fetch(user)] == [4, 1]
            assert [r["id"] for r in fetch(user, project="personal", q="consultation")] == [1]
            assert fetch(user, q="nothing here") == []
        assert len(queries) == 6
        for plan in queries:
            assert not any(p.startswith(("SCAN messages", "SCAN threads")) for p in plan)
            assert any("message_thread_order" in p for p in plan)
            assert any("timeline" in p for p in plan)
        clients._init()
        for i, owner, status in ((1, mine, "active"), (2, other, "active"), (3, mine, "active"), (4, mine, "removed")):
            db.x("INSERT INTO client_profiles(id, owner, name, slug, updated, status) VALUES(?,?,?,?,?,?)",
                 (str(i), owner, "DEMO profile", str(i), i, status))
        rows = clients.list_clients(user)
        assert [r["id"] for r in rows] == ["3", "1"]
        assert any("client_recent" in p for p in queries[-1])
        assert [r["id"] for r in clients.list_clients(user, True)] == ["3", "1", "4"]
        for i, owner in enumerate((mine, other, mine)):
            db.x("INSERT INTO client_history(client_id, owner, text) VALUES(?,?,?)", ("1", owner, str(i)))
        assert [r["text"] for r in clients.history(user, "1")] == ["2", "0"]
