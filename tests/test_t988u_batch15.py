"""t988u batch 15 (22:02 UK): one label per review progress step, facts lifted from pasted reviews archived (kept, not used),
a bare 'review my landing page' names the page it reviewed (or asks which one)."""
import secrets, time
from operator_ai import db, member_memory as MM
from tests import audit596_kit as K


def test_review_plan_labels_are_distinct_and_merged_once():
    from operator_ai import agent as A, runtime
    steps = ["Identify asset type", "Load the course rubric for that type", "Run rule checks (length, hook, CTA, AI words, compliance)",
             "Retrieve the course passage behind each rule", "Score each criterion with exact fixes + citations", "Verify citations and compute the score"]
    labs = [runtime.member_step(s) for s in steps]
    assert len(labs) == len(set(labs)), labs
    merged = A._dedupe_plan([{"step": "Checking it", "status": "done"}, {"step": "Other", "status": "done"}, {"step": "checking it.", "status": "todo"}])
    assert [m["step"] for m in merged] == ["Checking it", "Other"] and merged[0]["status"] == "doing"
    assert A._dedupe_plan([{"step": "a", "status": "done"}, {"step": "A", "status": "done"}]) == [{"step": "a", "status": "done"}]
    assert A.REVIEW_LABEL["email"] == "Reviewing your email" and all("proven structure" not in v for v in A.REVIEW_LABEL.values())


def _thread(user, text):
    tid = db.x("INSERT INTO threads(username, title) VALUES(?, ?)", (user, "t"))
    db.x("INSERT INTO messages(thread_id, role, text, created) VALUES(?, 'user', ?, ?)", (tid, text, time.time()))
    return tid


def test_facts_lifted_from_a_pasted_call_are_archived_not_deleted(tmp_path):
    u = "mm15-" + secrets.token_hex(3)
    with db.use(str(tmp_path / "w.db")):
        from operator_ai import threads; threads.init()
        MM.ensure()
        tr = ("please review this call\nRep: Hi Sarah, thanks for hopping on.\nSarah: No problem, I run a yoga studio, about 60 members.\n"
              "Rep: Our programme is 12 weeks, it's $3,000 and we add 20 members minimum.\nSarah: I need to think.")
        t1 = _thread(u, tr); t2 = _thread(u, "I sell a $5k consulting offer to dentists")
        t3 = _thread(u, "how did my sales call go? I coach chiropractors")
        a = MM.save(u, "fact", "I run a yoga studio, about 60 members", "auto", t1)
        b = MM.save(u, "fact", "Our programme is 12 weeks, it's $3,000 and we add 20 members minimum", "auto", t1)
        keep = MM.save(u, "fact", "I sell a $5k consulting offer to dentists", "auto", t2)
        keep2 = MM.save(u, "fact", "I coach chiropractors", "auto", t3)   # typed in the request line itself, not pasted
        conv = MM.save(u, "conversation", "Chat \"review this call\": you asked about Sarah's yoga studio", "auto", t1, key=f"thread:{t1}")
        n_before = db.q("SELECT COUNT(*) n FROM member_memory WHERE username=?", (u,), one=True)["n"]
        nf, nc = MM.archive_pasted()
        assert nf == 2 and nc >= 1, (nf, nc)
        assert db.q("SELECT COUNT(*) n FROM member_memory WHERE username=?", (u,), one=True)["n"] == n_before   # nothing deleted
        live = {r["id"] for r in MM.list_(u)}
        assert a not in live and b not in live and keep in live and keep2 in live
        assert db.q("SELECT archived_why FROM member_memory WHERE id=?", (b,), one=True)["archived_why"] == "pasted_review"
        assert conv in live and MM.get(u, conv)["source"] == MM.PASTED_SOURCE
        blk = MM.block(u, "what should i charge for my yoga studio programme, 12 weeks $3,000?")
        assert "$3,000" not in blk and "yoga studio" not in blk, blk
        assert MM.archive_pasted() == (0, 0)   # idempotent


def test_is_pasted_covers_reviews_and_transcripts():
    assert MM.is_pasted("Rep: hi\nSam: hey\nRep: so\nSam: ok")
    assert MM.is_pasted("thoughts?\n\nAttention gym owners: still relying on referrals? Our system books 15+ appointments a month on autopilot, "
                        "with no contracts and no ad spend needed upfront from you at all.")
    assert not MM.is_pasted("I sell a $3k coaching offer to gym owners")


def _pages(monkeypatch, user, n):
    from operator_ai import sites
    cp = {"headline": "Get 20 new gym members in 30 days without ads", "sub": "A done-for-you referral system for independent gyms that fills classes",
          "cta": "Book your free strategy call today", "bullets": ["Fill classes", "Keep members longer", "No contracts"]}
    metas = {f"pg{i}": {"slug": f"pg{i}", "title": f"Gym Growth Page {i}", "username": user, "copy": cp, "kind": "vsl", "thread_id": None} for i in range(n)}
    monkeypatch.setattr(sites, "mine", lambda u: [{"slug": s, "kind": "vsl", "title": m["title"], "url": f"/s/{s}/index"} for s, m in metas.items()])
    monkeypatch.setattr(sites, "_meta", lambda slug: metas[slug])


def test_bare_review_my_landing_page_names_the_one_page(monkeypatch):
    K.model_off(monkeypatch)
    c = K.client("owner"); me = K.me(c)
    _pages(monkeypatch, me["username"], 1)
    tid, m = K.turn(c, "can u reveiw my landing page copy!!")
    t = m.get("text") or ""
    assert "Gym Growth Page 0" in t, t
    labs = {e.get("label") for e in m["meta"].get("events") or [] if e.get("t") == "step" and e.get("tool") == "review_work"}
    assert not any("proven structure" in (l or "") for l in labs), labs


def test_bare_review_with_several_or_no_pages_asks_which(monkeypatch):
    K.model_off(monkeypatch)
    c = K.client("owner"); me = K.me(c)
    _pages(monkeypatch, me["username"], 3)
    tid, m = K.turn(c, "can u review my landing page copy")
    t = m.get("text") or ""
    assert "Which page" in t and "Gym Growth Page 1" in t and not [e for e in m["meta"].get("events") or [] if e.get("kind") == "review"], t
    _pages(monkeypatch, me["username"], 0)
    tid, m = K.turn(c, "can u review my landing page copy")
    t = m.get("text") or ""
    assert "Which page" in t and not [e for e in m["meta"].get("events") or [] if e.get("kind") == "review"], t


def test_which_page_list_has_distinct_whole_word_titles(monkeypatch):
    from operator_ai import sites
    K.model_off(monkeypatch)
    c = K.client("owner"); me = K.me(c)
    cp = {"headline": "x"}
    titles = ["Landing page: Walkthrough Test Co", "Landing page: Walkthrough Test Co", "Answering your questions about building a high-performing referral engine"]
    metas = {f"q{i}": {"slug": f"q{i}", "title": t, "username": me["username"], "copy": cp, "kind": "vsl", "thread_id": None} for i, t in enumerate(titles)}
    monkeypatch.setattr(sites, "mine", lambda u: [{"slug": k, "kind": "vsl", "title": m["title"]} for k, m in metas.items()])
    monkeypatch.setattr(sites, "_meta", lambda slug: metas[slug])
    tid, m = K.turn(c, "can u review my landing page copy")
    t = m.get("text") or ""
    assert t.count("Landing page: Walkthrough Test Co") == 1 and "high-performing re\"" not in t and "…" in t, t
