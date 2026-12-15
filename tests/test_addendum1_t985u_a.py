"""Addendum 1 to the t985u sweep (live failures, 7 Dec 2026), items 6 to 10.

6  an invoice for "my client Acme Gym Ltd" names Acme Gym Ltd in the Word, PDF and preview files (was: "[Client name]")
7  every block of an exported PDF wraps inside the page margins (the intro paragraph ran off the right edge)
8  the content calendar only uses objections from the member's own real call reviews, and says why in plain words
9  a connected-app read is free and never an "Approved send"; a page load never reads a third party for the weekly summary
10 a typed "publish it" targets the page named on the approval card that is open in the chat

No model call and no network in any of these."""
import datetime as dt, io, json, re, zipfile, zlib
import pytest
from zoneinfo import ZoneInfo
from operator_ai import build_kit, content_engine as CE, db, exec_hub as hub, invoice_doc as INV, pdfout, tenancy
from tests.exec_fakes import net, tenant, OWNER  # noqa: F401


# ------------------------------------------------------------------------------------------------ helpers
def pdf_runs(pdf):
    """Every text run in a pdfout PDF: (page, font, size, x, y, text)."""
    out = []
    for page, m in enumerate(re.finditer(rb"stream\n(.*?)\nendstream", pdf, re.S)):
        raw = zlib.decompress(m.group(1))
        for t in re.finditer(rb"/(F[12]) ([\d.]+) Tf ([\d.]+) ([\d.]+) Td \(((?:\\.|[^\\)])*)\) Tj", raw):
            txt = re.sub(rb"\\(.)", rb"\1", t.group(5)).decode("cp1252")
            out.append((page, t.group(1).decode(), float(t.group(2)), float(t.group(3)), float(t.group(4)), txt))
    return out


def assert_inside_margins(pdf):
    runs = pdf_runs(pdf)
    assert runs, "no text found in the PDF"
    for page, font, size, x, y, txt in runs:
        right = x + pdfout._w(txt, size, font == "F2")
        assert x >= pdfout.M - 0.01, (txt, x)
        assert right <= pdfout.W - pdfout.M + 0.5, f"runs past the right margin by {right - (pdfout.W - pdfout.M):.1f}pt on page {page + 1}: {txt!r}"
        assert pdfout.M / 2 <= y <= pdfout.H, (txt, y)
    return runs


def docx_text(b):
    with zipfile.ZipFile(io.BytesIO(b)) as z:
        return re.sub(r"<[^>]+>", " ", z.read("word/document.xml").decode("utf-8"))


# ------------------------------------------------------------------------------------------------ item 6: invoice client
@pytest.mark.parametrize("ask,who", [
    ("Make me an invoice for my client Acme Gym Ltd for £3,000 for 12 weeks of coaching", "Acme Gym Ltd"),
    ("create an invoice, the client is called Smith and Sons Ltd. They paid $500", "Smith and Sons Ltd"),
    ("I need an invoice for my customer John Smith for 3 sessions at £90", "John Smith"),
    ("draft an invoice made out to Peak Performance Studio for 2000 pounds", "Peak Performance Studio"),
    ("make me an invoice for Acme Gym for £300", "Acme Gym"),
])
def test_invoice_names_the_client_the_member_gave(ask, who):
    assert INV._client(ask) == who


@pytest.mark.parametrize("ask", ["make me an invoice for a client who paid 3000", "make an invoice for my client for £300 coaching",
                                 "invoice for a customer, they paid on Monday"])
def test_invoice_never_invents_a_client(ask):
    assert INV._client(ask) is None


def test_invoice_files_carry_the_named_client(monkeypatch):
    from operator_ai import system_builder as SB
    got = {}
    def save(user, fmt, title, files, meta): got.update(files); return {"id": "b1"}
    monkeypatch.setattr(SB, "save", save)
    res = INV.build({"username": "nobody-addendum1", "role": "student"}, "Make me an invoice for my client Acme Gym Ltd for £3,000")
    assert "[Client name]" not in res["text"]
    docx = next(v for k, v in got.items() if k.endswith(".docx")); pdf = next(v for k, v in got.items() if k.endswith(".pdf")); page = next(v for k, v in got.items() if k.endswith(".html"))
    page = page.decode() if isinstance(page, bytes) else page
    pdf_text = " ".join(r[5] for r in pdf_runs(pdf))
    for name, text in (("Word", docx_text(docx)), ("PDF", pdf_text), ("preview", page)):
        assert "Acme Gym Ltd" in text, name
        assert "[Client name]" not in text, name
        assert "3,000.00" in text, name
    assert_inside_margins(pdf)


# ------------------------------------------------------------------------------------------------ item 7: PDF stays inside the margins
INTRO = ("This plan is written for independent gym owners who are stuck under forty new members a month and want a steadier flow of "
         "trial sign-ups without discounting. It covers the offer, the three ad angles, the follow-up messages and the weekly numbers "
         "to watch, and every figure in it is either yours or marked as a placeholder for you to fill in before anything goes live.")


def test_exported_pdf_wraps_every_block_inside_the_margins():
    blocks = [("h1", "A 12-week member growth plan for independent gym owners who want steadier trial sign-ups, written out in full " * 2),
              ("p", INTRO), ("h2", "What to do in week one, in the order to do it, including the parts most owners skip because they look optional " * 2),
              ("li", "Write " + "one clear line about who the offer is for and what changes for them " * 6),
              ("check", "Supercalifragilistic" * 12 + " is one unbroken token"), ("p", "Second paragraph. " + "It keeps going with ordinary words until it must wrap. " * 9),
              ("note", "Fill in anything in [square brackets] before you send it. " * 6), ("p", "Quotes ‘like this’, “these”, a dash — and £3,000… " * 8)]
    pdf = build_kit.pdf_bytes(blocks, "Plan")
    runs = assert_inside_margins(pdf)
    text = " ".join(r[5] for r in runs)
    assert "before anything goes live." in text                          # the intro is all there, not cut at 110 characters
    assert text.count("stuck under forty new members") == 1              # and written once (not once in the header and again in the body)
    assert len([r for r in runs if r[2] == 22]) >= 2                     # the long title wrapped onto more lines


def test_a_short_intro_still_sits_in_the_header():
    pdf = build_kit.pdf_bytes([("h1", "Invoice INV-1"), ("p", "From: Peak Studio"), ("p", "Bill to: Acme Gym Ltd")], "Invoice INV-1")
    runs = assert_inside_margins(pdf)
    assert [r[5] for r in runs if r[2] == 10.5 and r[4] > pdfout.H - 118] == ["From: Peak Studio"]


def test_pdfout_header_tiles_table_and_footer_stay_inside_the_margins():
    d = pdfout.Doc("Client report: " + "Northern Strength and Conditioning Collective " * 3, "7 December 2026  ·  " + "a long workspace label " * 12, "Brand " * 40)
    d.h("Heading " * 30); d.p(INTRO * 3); d.bullets([INTRO, "short"]); d.note(INTRO)
    d.tiles([("A label that is far too long for a tile", "1,234,567,890,123", "a hint that is also far too long for the tile it is in")] * 4)
    d.table(["Column " * 8] * 5, [[INTRO] * 5] * 70)
    pdf = d.bytes()
    assert_inside_margins(pdf)
    assert len(re.findall(rb"/Type /Page ", pdf)) >= 2


def test_width_tables_are_the_real_helvetica_metrics():
    assert pdfout._w("Hello", 10) == pytest.approx(22.78)                 # 722 + 556 + 222 + 222 + 556
    assert pdfout._w("Hello", 10, True) == pytest.approx(24.45)           # 722 + 556 + 278 + 278 + 611: bold is 7% wider here, not 5%
    assert pdfout._w("…", 10) == pytest.approx(10.0)


# ------------------------------------------------------------------------------------------------ item 8: content calendar
Z = ZoneInfo("Europe/London")
MEMBER = {"username": "gymowner-a1", "role": "student", "id": 71}


@pytest.fixture
def calls_db():
    from operator_ai import call_review, growth_systems as G
    db.init(); G._init(); CE._init(); call_review.init()
    db.x("DELETE FROM drills"); db.x("DELETE FROM calls")
    def call(cid, by, demo, objection):
        db.x("INSERT INTO calls(id,consent_id,call_ref,rep,source,transcript,result,overall,created,reviewed_by,demo) VALUES(?,?,?,?,?,?,?,?,?,?,?)",
             (cid, 1, f"c{cid}", "Rep", "transcript", "x", "{}", 5, 0, by, demo))
        db.x("INSERT INTO drills(rep,call_id,objection,drill,created) VALUES('Rep',?,?,'{}',0)", (cid, objection))
    yield call
    db.x("DELETE FROM drills"); db.x("DELETE FROM calls")


def test_calendar_only_uses_the_members_own_real_call_reviews(calls_db):
    calls_db(1, "someone-else", 1, "trust")                 # a practice / test call
    calls_db(2, "another-member", 0, "partner")             # a real call, but another person's review
    calls_db(3, MEMBER["username"], 0, "price")             # this member's real call
    calls_db(4, MEMBER["username"], 0, "price")
    db.x("INSERT INTO drills(rep,call_id,objection,drill,created) VALUES('Rep',999,'time','{}',0)")   # a drill with no call behind it
    got = CE.collect_objections(MEMBER)
    assert [o["text"] for o in got] == ["It's too expensive right now"], got
    assert got[0]["source"] == "call reviews: 2 calls"    # the record of where it came from stays (never shown to the member)


def test_calendar_reason_is_plain_member_copy(calls_db):
    calls_db(3, MEMBER["username"], 0, "price"); calls_db(4, MEMBER["username"], 0, "price"); calls_db(5, MEMBER["username"], 0, "think")
    cal = CE.build_calendar(MEMBER, {"offer": "12-week strength programme", "avatar": "gym owners"}, days=14, networks=["instagram"],
                            objections=CE.collect_objections(MEMBER, extra=["They say they can train on their own"]), assets=[],
                            now=dt.datetime(2026, 12, 7, 10, 0, tzinfo=Z), queue=False)
    md = CE.calendar_markdown(cal)
    shown = md + json.dumps([{k: v for k, v in it.items() if k in ("pillar", "why", "caption")} for it in cal["items"]]) + json.dumps(cal["rows"]) \
        + json.dumps([{"label": p["label"], "why": p["why"]} for p in cal["pillars"]])
    for raw in ("recorded objection", "call reviews:", "call(s)", "member: listed", "objection tracker:"):
        assert raw not in shown, raw
    assert "buyers raised this on 2 of your sales calls" in md
    assert "a buyer raised this on one of your sales calls" in md
    assert "you told me your buyers say this" in md
    assert CE.objection_why("objection tracker: 'price'") == "it is logged in your objection tracker"


# ------------------------------------------------------------------------------------------------ item 9: reads are free, never a send
REVIEWED_READS = {   # every op that runs with no approval card and only reads. A new ungated op must be added here (a read) or to
    # exec_hub.UNGATED_WRITES (it changes something), so it is never billed or labelled by accident.
    "activecampaign": {"find_contact"}, "airtable": {"list_bases", "list_tables", "list_records"}, "asana": {"list_workspaces"}, "booking": {"events", "slots"},
    "calendly": {"event_types", "link", "find_booking"}, "canva": {"list_brand_templates", "job_status"}, "clickfunnels": {"list_contacts"},
    "clickup": {"list_workspaces", "list_lists"}, "close": {"find_leads"}, "community_discord": {"list_channels"}, "community_live": {"probe"},
    "dropbox": {"list_folder"}, "figma": {"get_file", "export_nodes"}, "google_ads": {"perf"}, "keap": {"find_contacts"},
    "kit": {"list_tags", "list_sequences"}, "klaviyo": {"list_lists", "list_flows"}, "linkedin_ads": {"list_campaigns"},
    "mailchimp": {"list_audiences", "list_tags", "list_automations"}, "microsoft_calendar": {"events"}, "monday": {"list_boards"},
    "notify": {"list_channels"}, "notion": {"query_database", "search", "read_page"}, "pinterest": {"list_boards"}, "pinterest_ads": {"list_campaigns"},
    "pipedrive": {"find", "deals", "pipelines"}, "salesforce": {"query"}, "sheets": {"list_files"}, "social_meta": {"inbox"},
    "social_schedule": {"queue"}, "square_pay": {"payments"}, "stripe_pay": {"payments"}, "tiktok_ads": {"perf"},
    "tiktok_content": {"list_videos", "post_status"}, "typeform": {"list_forms", "read_responses"}, "vimeo": {"list_videos"},
    "whop": {"list_businesses", "list_products", "payments", "list_memberships"},
}


def test_every_ungated_op_is_classified_as_a_read_or_a_write():
    hub.load_areas()
    for aid, a in hub.AREAS.items():
        if aid == "ghl_full": continue   # GoHighLevel is classified by its own policy table
        for op, o in a["ops"].items():
            if o.get("gate") is not None:
                assert not hub.is_read(aid, op), (aid, op)
                continue
            known_read = op in REVIEWED_READS.get(aid, set()); known_write = (aid, op) in hub.UNGATED_WRITES
            assert known_read != known_write, f"{aid}.{op} runs with no approval card: add it to REVIEWED_READS (it only reads) or exec_hub.UNGATED_WRITES"
            assert hub.is_read(aid, op) is known_read, (aid, op)
    assert hub.is_read("ghl_full", "pipeline") and not hub.is_read("ghl_full", "upsert_contact") and not hub.is_read("ghl_full", "message")
    assert not hub.is_read("whop", "no_such_op")


def _whop(): return tenant("whop", {"token": "wh_user", "company_id": "biz_company0001"}, live=True, area="whop", fund=True)


def _events(kind):
    from operator_ai import usage
    usage._init()
    return db.q("SELECT kind, qty, detail FROM usage_events WHERE kind=?", (kind,))


def test_a_read_is_free_and_never_an_approved_send(net, monkeypatch):
    from operator_ai import credits, oauth_connect as oc
    monkeypatch.setattr(oc, "_secret_file", lambda: {}); monkeypatch.delenv("OPERATOR_WHOP_MODE", raising=False)
    net.on("GET", "/memberships", {"data": [{"id": "mem_1", "status": "active", "product": {"title": "Club"}, "user": {"email": "a@example.invalid"}}]})
    net.on("POST", "checkout_configurations", {"id": "ch_abc123456", "purchase_url": "https://whop.com/checkout/ch_abc123456/", "plan": {"id": "plan_x1"}})
    net.on("GET", "checkout_configurations/ch_abc123456", {"id": "ch_abc123456", "purchase_url": "https://whop.com/checkout/ch_abc123456/"})   # Phase H: the write's read-back before "done"
    with tenancy.use(_whop()):
        assert credits._charged()
        before = credits.balance()
        a = hub.propose("whop", "list_memberships", {}, OWNER)
        assert a["status"] == "done" and a["result"]["count"] == 1, a
        assert credits.balance() == before, "a read took credits"
        assert _events("send") == [] and len(_events(hub.READ_KIND)) == 1
        assert db.q("SELECT id FROM credit_holds") == []
        rows = credits.history(50)
        assert not [r for r in (rows if isinstance(rows, list) else rows.get("rows") or rows.get("items") or []) if "send" in json.dumps(r).lower()], rows
        # an approved write is still what it was: one send, charged
        d = hub.decide(hub.propose("whop", "create_checkout", {"product_id": "prod_course01", "price": 97}, OWNER)["id"], "approved", OWNER)
        assert d["status"] == "done" and len(_events("send")) == 1 and len(_events(hub.READ_KIND)) == 1
        assert d["result"]["confirmed"] is True and net.calls[-1]["method"] == "GET" and net.calls[-1]["url"].endswith("/checkout_configurations/ch_abc123456")   # the read-back is not billed as a read either (count above stays 1)
    assert credits.ROW_LABEL[hub.READ_KIND] == "Connected-app read (free)" and credits.ROW_LABEL["send"] == "Approved send"
    assert credits.cost(hub.READ_KIND) == 0


def test_a_read_runs_with_no_credits_left(net, monkeypatch):
    from operator_ai import oauth_connect as oc, usage
    monkeypatch.setattr(oc, "_secret_file", lambda: {}); monkeypatch.delenv("OPERATOR_WHOP_MODE", raising=False)
    net.on("GET", "/memberships", {"data": []})
    with tenancy.use(_whop()):
        def broke(kind, need=1): raise usage.OutOfCredits(kind, 0, 1)
        monkeypatch.setattr(usage, "check", broke)
        assert hub.propose("whop", "list_memberships", {}, OWNER)["status"] == "done"
        with pytest.raises(hub.ExError): hub.propose("whop", "create_checkout", {"product_id": "prod_course01", "price": 97}, OWNER)


def test_page_load_never_reads_a_third_party_for_the_weekly_summary(net, monkeypatch):
    from operator_ai import agent_integrations as AI, oauth_connect as oc, operator_brain as OB
    import inspect
    monkeypatch.setattr(oc, "_secret_file", lambda: {}); monkeypatch.delenv("OPERATOR_WHOP_MODE", raising=False)
    net.on("GET", "/memberships", {"data": [{"id": "mem_1", "status": "active"}, {"id": "mem_2", "status": "trialing"}]})
    with tenancy.use(_whop()):
        assert AI.weekly_lines(fresh=False) == [] and net.calls == []                    # nothing kept yet: nothing shown, nothing read
        rep = OB.weekly_report("boss", queue=False)                                        # what GET /api/operator/report calls
        assert rep["tools"] == [] and net.calls == []
        lines = AI.weekly_lines(OWNER)                                                     # the member asks for their numbers: one real read
        assert any(x["line"] == "Whop: 2 active memberships." for x in lines), lines
        n = len(net.calls); assert n >= 1
        assert OB.weekly_report("boss", queue=False)["tools"] == [x["line"] for x in lines] and len(net.calls) == n   # the page shows the kept lines
        assert AI.weekly_lines(OWNER) == lines and len(net.calls) == n                     # asked again within 15 minutes: no second read
        monkeypatch.setattr(AI.time, "time", lambda t=AI.time.time(): t + AI.WEEKLY_REUSE_S + 5)
        AI.weekly_lines(OWNER); assert len(net.calls) > n
    assert "queue=False" in inspect.getsource(OB.api_report)


# ------------------------------------------------------------------------------------------------ item 10: publish targets the open card
MD = "# Back pain class\n\nA landing page for a physio clinic's back pain class.\n\n## Who it is for\nPeople with lower back pain."


def test_publish_it_targets_the_page_on_the_open_card(monkeypatch):
    from operator_ai import sites
    from tests.audit596_kit import EX, cards, client, me, model_off, pending, turn
    monkeypatch.delenv("OPERATOR_DRAFT_PREVIEW_OPEN", raising=False)
    monkeypatch.setenv("OPERATOR_PUBLIC_URL", "https://app.example.test")
    monkeypatch.setattr(hub, "SYNC", True)
    model_off(monkeypatch)
    o = client("owner"); uo = me(o)
    for q in pending("ex-hosted_site"):
        with db.use(db.DB): db.x("UPDATE queue SET status='rejected' WHERE id=?", (q["id"],))
    tid, _ = turn(o, "hello")
    with db.use(db.DB):
        other = sites.build("landing", uo, MD, "Five day challenge page")                      # built elsewhere
        here = sites.build("landing", uo, MD, "Back pain landing page", thread_id=tid)          # this chat's own page (what "it" used to mean)
        card = sites.request_change(other["slug"], uo, "publish", {"base": "https://app.example.test"}, thread_id=tid)   # the card open in this chat
    assert card["status"] == "awaiting" and card["payload"]["slug"] == other["slug"]
    _, m = turn(o, "publish it", tid)
    with db.use(db.DB):
        waiting = [a for a in hub.recent("hosted_site", 50) if a["status"] in ("awaiting", "running", "done") and a["op"] == "publish"]
        assert {a["payload"]["slug"] for a in waiting} == {other["slug"]}, [(a["payload"]["slug"], a["status"]) for a in waiting]
        assert not (sites._meta(here["slug"]).get("published") or {}).get("url") and not (sites._meta(other["slug"]).get("published") or {}).get("url")
    shown = cards(m, "ex_action")
    assert [c["action"]["id"] for c in shown] == [card["id"]], shown                            # the same card, for the same page
    assert "Five day challenge page" in m["text"] and "Back pain landing page" not in m["text"], m["text"]
    r = o.post(f"{EX}/actions/{card['id']}/decide", json={"decision": "approved"})
    assert r.status_code == 200 and r.json()["status"] == "done", r.text
    with db.use(db.DB):
        assert (sites._meta(other["slug"]).get("published") or {}).get("url", "").startswith("https://app.example.test/s/" + other["slug"])
        assert not (sites._meta(here["slug"]).get("published") or {}).get("url")
    # with no card open, "publish it" means this chat's own page again
    _, m2 = turn(o, "publish it", tid)
    assert [c["action"]["payload"]["slug"] for c in cards(m2, "ex_action")] == [here["slug"]], m2["text"]


# ------------------------------------------------------------------------------------------------ PR2 review: hidden writes are not free reads
def test_hidden_writes_are_not_free_reads():
    hub.load_areas()
    assert not hub.is_read("email_send", "replies")          # adds to the suppression list and skips queued sequence emails
    assert not hub.is_read("calendly", "link", {"single_use": True})   # creates a one-time scheduling link
    assert hub.is_read("calendly", "link", {})
    assert not hub.is_read("ghl_full", "upsert_contact")
    # a "read" key can never make a gated op (send / spend) a free read
    for aid, a in hub.AREAS.items():
        for op, o in a["ops"].items():
            if o.get("gate") is not None:
                saved = o.get("read", "__none__")
                o["read"] = True
                try: assert not hub.is_read(aid, op), (aid, op)
                finally:
                    if saved == "__none__": o.pop("read", None)
                    else: o["read"] = saved
