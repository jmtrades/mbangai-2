"""Package 27: personalised hosted VSL / call funnels, completed. Offline (no AI, no network, nothing sent); fixture leads are DEMO.

Covers: two members get substantively different pages that BOTH satisfy the mastering_vsls ledger (sop_ledger.check with each member's own
facts) while a generic page fails and cannot publish; proof slots are member-supplied + verified or honestly empty; no phantom video (only the
member's own file/link, otherwise an explicit 'video not recorded yet' + script outline); the application goes through the shared sales
normaliser (negation, decimal-k) and stores asked/unanswered unknowns; the Hydra form-before-VSL variant never rejects a non-watcher;
static mobile/accessibility checks on every public page; tenant isolation of pages and leads; the publish gate and preview noindex."""
import re, pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from operator_ai import tenancy, sites, db, sop_ledger, vslfunnel as V
from operator_ai.agents import sales as S
from tests.exec_fakes import tenant, OWNER
from tests.test_vslfunnel import _offline   # noqa: F401  (autouse: offline, no AI, fixed public base)

@pytest.fixture(scope="module")
def client():
    from operator_ai.app import app
    return TestClient(app)

ANS_A = ("VSL funnel answers\nOffer: 12-week 1:1 fat-loss coaching\nPrice: £3,000\nWho: busy dads over 35\nResult: lose 10 kg and keep it off\n"
         "Not for: people looking for a quick fix\nProof: not yet\nBooking: \nVideo: Launch text-only first, add the video later")
ANS_B = ("VSL funnel answers\nOffer: 6-week LinkedIn outbound sprint for agencies\nPrice: £1,200\nWho: B2B agency founders\nResult: book 8 sales calls a month\n"
         "Not for: agencies with no case studies\nProof: not yet\nBooking: \nVideo: Launch text-only first, add the video later")

def _mk(ans, **extra):
    a = V.merge_answers(ans, {}); a.update(extra)
    return V.build(OWNER, a)

def _words(h): return set(re.findall(r"[a-z]{4,}", re.sub(r"<[^>]+>|<style>.*?</style>", " ", h, flags=re.S).lower()))

def _apply(client, slug, answers, name="Demo Lead", email="demo@example.com"):
    r = client.post(f"/s/{slug}/submit", data={"_page": "apply", "name": name, "email": email, "phone": ""}, follow_redirects=False)
    tok = re.search(r"[?&]t=([^&]+)", r.headers["location"]).group(1)
    for i, v in enumerate(answers):
        r = client.post(f"/s/{slug}/submit", data={"_page": "apply", "_step": str(i + 2), "t": tok, "a": v}, follow_redirects=False)
    return tok, r.headers["location"]

GOOD = ["Yes, that's me", "I keep restarting diets", "Now", "Yes", "Yes"]

# ------------------------------------------------------------------ faithfulness x personalisation
def test_two_members_differ_and_both_satisfy_the_ledger():
    with tenancy.use(tenant()):
        ma = _mk(ANS_A, mechanism="Dad Strong Method"); mb = _mk(ANS_B)
        fa, fb = V.fidelity(ma), V.fidelity(mb)
        for f in (fa, fb):
            assert f["ok"], f["issues"]
            assert not f["ledger"]["constraints_missing"] and not f["ledger"]["generic"] and not f["ledger"]["violations"]
            assert {"offer", "price"} <= set(f["ledger"]["member_refs"]) and all(f["structure"].values())
        assert fa["structure"]["mechanism"] and "dad strong method" in " ".join(x["say"] for x in ma["copy"]["script"][ma["copy"]["length"]]).lower()
        ha, hb = V.render_page(ma, "watch", {"utm": {}}), V.render_page(mb, "watch", {"utm": {}})
        assert "£3,000" in ha and "£1,200" not in ha and "£1,200" in hb and "£3,000" not in hb
        assert "busy dads" in ha.lower() and "agency founders" not in ha.lower() and "agency founders" in hb.lower()
        assert ma["copy"]["headline"] != mb["copy"]["headline"] and ma["copy"]["script"]["short"][0]["say"] != mb["copy"]["script"]["short"][0]["say"]
        wa, wb = _words(ha), _words(hb); assert len(wa ^ wb) >= 25   # substantively different words, not just a swapped name
        # hook within the first seconds, price stated plainly with the no-inflated-stack line, one CTA
        hook = ma["copy"]["script"][ma["copy"]["length"]][0]
        assert hook["section"] == "Hook" and hook["time"].startswith("0:00") and "busy dads" in hook["say"]
        assert V.PRICE_NOTE.replace("'", "&#x27;") in ha or V.e(V.PRICE_NOTE) in ha
        assert len(set(re.findall(r'<a\b[^>]*href="([^"]+)"', ha))) == 1
        # the ledger notices another member's facts on this page (cross-tenant leakage detection is live)
        leak = sop_ledger.check("mastering_vsls", V.vsl_payload(ma), V.member_facts(mb), others=[V.member_facts(ma)])
        assert leak["cross_tenant"] and leak["score"] == 0.0
        assert V.fidelity(ma, others=[V.member_facts(mb)])["ledger"]["cross_tenant"] == []

def test_generic_page_fails_the_ledger_and_cannot_publish():
    with tenancy.use(tenant()):
        ma = _mk(ANS_A)
        generic = _mk("VSL funnel answers\nOffer: \nVideo: Launch text-only first, add the video later")   # no offer / price / who / result
        g = V.fidelity(generic)
        # stress test 12 Nov: the brand now comes from the workspace name the member signed up under, so the page names ONE real fact;
        # it is still not publishable: no offer/price/who/result, and the copy gate hard-fails its filler ("people like you", "the result you want")
        assert not g["ok"] and any("price not supplied" in i for i in g["issues"])
        qa = V.qa_score(generic); assert not qa["can_publish"] and any(h["rule"] in ("generic", "gate_filler") for h in qa["hard_fails"])
        with pytest.raises(HTTPException) as ex: V.request_publish(generic["slug"], OWNER)
        assert ex.value.status_code == 400 and not sites._meta(generic["slug"]).get("published")
        assert V.qa_score(ma)["can_publish"] and V.qa_score(ma)["fidelity"]["ok"]

# ------------------------------------------------------------------ truthful proof and real video only
def test_proof_slot_is_empty_until_member_supplies_and_verifies():
    with tenancy.use(tenant()):
        m = _mk(ANS_A); slug = m["slug"]
        assert V.proof_slot(m)["state"] == "empty"
        pv = V.render_page(m, "watch", {"utm": {}}); assert 'data-proof="empty"' in pv and 'class="proof"' not in pv
        V.settings_(slug, OWNER, {"proof": [{"name": "Sam R.", "outcome": "lost 9 kg", "timeframe": "14 weeks"}]}); m = V.load(slug)
        assert V.proof_slot(m)["state"] == "unverified" and not V.proof_slot(m)["shown_live"]
        pv = V.render_page(m, "watch", {"utm": {}}); assert 'data-proof="unverified"' in pv and "Sam R." not in pv
        assert any(h["rule"] == "fake_proof" for h in V.qa_score(m)["hard_fails"])
        live = V.render_page({**m, "published": {"url": "https://pub.example/s/x/watch"}}, "watch", {"utm": {}})
        assert "Sam R." not in live and "[Proof" not in live and 'class="proof"' not in live   # unverified: nothing on the live page, nothing invented
        V.settings_(slug, OWNER, {"proof_confirmed": True}); m = V.load(slug)
        assert V.proof_slot(m)["state"] == "verified"
        live = V.render_page({**m, "published": {"url": "https://pub.example/s/x/watch"}}, "watch", {"utm": {}})
        assert "Sam R." in live and "lost 9 kg" in live and "shared with permission" in live
        assert V.fidelity(m)["structure"]["proof_truthful"]

def test_no_phantom_video():
    with tenancy.use(tenant()):
        m = _mk(ANS_A); slug = m["slug"]
        assert V.video_state(m)["state"] == "not_recorded"
        pv = V.render_page(m, "watch", {"utm": {}})
        assert "Video not recorded yet" in pv and 'data-video-state="not-recorded"' in pv and "<video" not in pv and "<iframe" not in pv
        assert pv.count("<li><b>") == 9 and "none is generated for you" in pv   # the 9-part script outline to record from
        live = V.render_page({**m, "published": {"url": "https://pub.example/s/x/watch"}}, "watch", {"utm": {}})
        assert "Video not recorded yet" in live and "<video" not in live and "<iframe" not in live and "[Video" not in live
        # a phantom file name (nothing on disk) or a generated / unknown-host URL is never played
        m["copy"]["video_file"] = "m-0123456789ab.mp4"; assert V.video_state(m)["state"] == "not_recorded"
        assert "<video" not in V.render_page(m, "watch", {"utm": {}})
        m["copy"]["video_file"] = ""; m["copy"]["video"] = "https://cdn.generated.example/avatar-vsl.mp4"
        assert V.video_state(m)["state"] == "not_recorded" and "generated.example" not in V.render_page(m, "watch", {"utm": {}})
        # the member's own uploaded file (really on disk) or own link plays
        (sites.root() / slug / "m-0123456789ab.mp4").write_bytes(b"\0" * 2000)
        m["copy"]["video"] = ""; m["copy"]["video_file"] = "m-0123456789ab.mp4"
        assert V.video_state(m)["state"] == "member_file" and '<video controls' in V.render_page(m, "watch", {"utm": {}})
        r = V.settings_(slug, OWNER, {"video_url": "https://www.youtube.com/watch?v=dQw4w9WgXcQ"}); m = V.load(slug)
        assert not r["errors"] and V.video_state(m)["state"] == "member_url" and "youtube-nocookie.com/embed/dQw4w9WgXcQ" in V.render_page(m, "watch", {"utm": {}})
        assert V.settings_(slug, OWNER, {"video_url": "https://cdn.generated.example/x.mp4"})["errors"]

# ------------------------------------------------------------------ qualification through the shared normaliser
def test_qualify_uses_shared_normaliser_negation_decimal_k_unknowns(monkeypatch):
    calls = []; real = S.norm_choice
    monkeypatch.setattr(S, "norm_choice", lambda v, k: calls.append(k) or real(v, k))
    q = V.qualify({"q2": "Yes, that's me", "q4": "not now", "q5": "I have 1.5k set aside", "q6": "Yes"}, "£1,200")
    assert "timeline" in calls   # the free-text answer went through operator_ai.agents.sales
    assert q["fields"]["timeline"]["value"] == "later" and q["fields"]["capital"]["value"] == "yes" and q["fields"]["capital"]["amount"] == 1500
    assert q["route"] == "S" and q["unknown"] == []
    assert V.qualify({"q2": "Yes, that's me", "q4": "Now", "q5": "I could do 1.5k", "q6": "Yes"}, "£3,000")["fields"]["capital"]["value"] == "some"
    assert V.qualify({"q2": "not me", "q4": "Now", "q5": "Yes"}, "£1,200")["route"] == "H"
    assert V.qualify({"q2": "Yes, that's me", "q4": "not ready", "q5": "not right now"}, "£1,200")["route"] == "H"
    assert V.qualify({"q2": "Yes, that's me", "q4": "Now", "q5": "Yes", "q6": ""}, "")["route"] == "Q"
    u = V.qualify({"q2": "Yes, that's me", "q4": "Now", "q5": "?"}, "£1,200", asked=["q2", "q3", "q4", "q5", "q6"])
    assert u["unknown"] == ["capital"] and "q5" in u["unanswered"] and "q6" in u["unanswered"] and u["route"] == "S"   # unknown: ask first, never H
    assert u["fields"]["capital"]["status"] == "unknown" and "non-answer" in u["fields"]["capital"]["why"]
    # option answers keep the original SPEC 3.3 routing
    assert V.route_of({"q2": "Yes, that's me", "q4": "Now", "q5": "Yes"}) == "Q"
    assert V.route_of({"q2": "Yes, that's me", "q4": "Just looking", "q5": "Yes"}) == "S"
    assert V.route_of({"q2": "Yes, that's me", "q4": "Just looking", "q5": "Not right now"}) == "H"
    assert V.route_of({"q2": "No, not really", "q4": "Now", "q5": "Yes"}) == "H"

def test_public_form_path_stores_normalised_answers_and_unknowns(client):
    t = tenant()
    with tenancy.use(t):
        m = _mk(ANS_B); slug = m["slug"]; V.request_publish(slug, OWNER)
    tok, loc = _apply(client, slug, ["Yes, that's me", "No pipeline", "not now", "I have 1.5k set aside", "Yes"], email="demo.k@example.com")
    assert "/book" in loc   # one miss (timing) on a lenient funnel: soft fail still sees the calendar
    tok2, loc2 = _apply(client, slug, ["Yes, that's me", "No pipeline", "Now", "?", ""], email="demo.u@example.com")
    with tenancy.use(t):
        L = V._lead(V.load(slug), tok); ql = L["qual"]
        assert L["route"] == "S" and ql["fields"]["timeline"]["value"] == "later" and ql["fields"]["capital"]["amount"] == 1500 and ql["normaliser"] == "operator_ai.agents.sales"
        L2 = V._lead(V.load(slug), tok2); q2 = L2["qual"]
        assert L2["route"] == "S" and q2["unknown"] == ["capital"] and set(q2["unanswered"]) >= {"q5", "q6"} and q2["asked"] == ["q2", "q3", "q4", "q5", "q6"]
        crm = db.q("SELECT message FROM leads WHERE id=?", (L2["lead_id"],), one=True)["message"]
        assert "unknown (ask, not assumed): capital" in crm

# ------------------------------------------------------------------ Hydra (form before VSL)
def test_hydra_form_first_never_rejects_a_non_watcher(client):
    t = tenant()
    with tenancy.use(t):
        m = _mk(ANS_A, flow="form_first"); slug = m["slug"]
        assert m["copy"]["flow"] == "form_first"
        V.settings_(slug, OWNER, {"pixel": "123456789012345"}); V.request_publish(slug, OWNER)
        _m = V.sites._meta(slug); _m["published"] = {"url": "https://example.test/demo"}; V._save(_m)
    client.cookies.set(V.tracking_cookie(slug), "1")   # this visitor opted in to ad tracking
    r = client.get(f"/s/{slug}/watch?utm_source=fb", follow_redirects=False)
    assert r.status_code == 303 and "/apply" in r.headers["location"]   # the application comes first
    tok, loc = _apply(client, slug, GOOD, email="demo.nowatch@example.com")
    assert f"/s/{slug}/watch" in loc and f"t={tok}" in loc
    # never opens the VSL, books anyway: not rejected, still qualified
    r = client.post(f"/s/{slug}/submit", data={"_page": "book", "t": tok, "booked": "1"}, follow_redirects=False)
    assert "/confirm" in r.headers["location"]
    # still qualified (Lead fires); the 'I've booked' click is the lead's own claim, so it stays pending until the calendar confirms it
    # (Packages 12/13: no Schedule event and no 'booked' flag from a self-report; tests/test_booking_pending.py covers the confirmation)
    c = client.get(r.headers["location"]); assert c.status_code == 200 and "ev=Lead" in c.text and "ev=Schedule" not in c.text
    with tenancy.use(t):
        L = V._lead(V.load(slug), tok); assert L["route"] == "Q" and L["self_reported"] and not L["booked"] and not L["watched"]
    # a second applicant does open the VSL: the one CTA goes to booking, watching is recorded (info only), pixel is PageView only
    tok2, loc2 = _apply(client, slug, GOOD, email="demo.watch@example.com")
    w = client.get(loc2); assert w.status_code == 200
    hrefs = set(re.findall(r'<a\b[^>]*href="([^"]+)"', w.text)); assert len(hrefs) == 1 and f"/book" in next(iter(hrefs)) and f"t={tok2}" in next(iter(hrefs))
    assert "whether or not you watch" in w.text and "ev=PageView" in w.text and "ev=Lead" not in w.text and "ev=Schedule" not in w.text
    with tenancy.use(t):
        L2 = V._lead(V.load(slug), tok2); assert L2["watched"] and L2["route"] == "Q"
    assert client.get(f"/s/{slug}/book?t={tok2}").status_code == 200
    # a not-a-fit applicant still gets the honest received page, never the VSL-gated booking
    tok3, loc3 = _apply(client, slug, ["No, not really", "x", "Just looking", "Not right now", "Not at the moment"], email="demo.h@example.com")
    assert "/received" in loc3

# ------------------------------------------------------------------ mobile accessibility (static, rendered HTML)
def test_mobile_accessibility_static_checks(client):
    t = tenant()
    with tenancy.use(t):
        m = _mk(ANS_A); slug = m["slug"]; V.settings_(slug, OWNER, {"booking_url": ""}); V.request_publish(slug, OWNER)
        ws = V.windows(V.load(slug)["copy"])[:1]
    pages = {"watch": client.get(f"/s/{slug}/watch").text, "apply1": client.get(f"/s/{slug}/apply").text}
    r = client.post(f"/s/{slug}/submit", data={"_page": "apply", "name": "Demo Mob", "email": "demo.mob@example.com", "phone": ""}, follow_redirects=False)
    tok = re.search(r"[?&]t=([^&]+)", r.headers["location"]).group(1)
    for i, v in enumerate(GOOD):
        pages[f"apply{i + 2}"] = client.get(f"/s/{slug}/apply?t={tok}&s={i + 2}").text
        client.post(f"/s/{slug}/submit", data={"_page": "apply", "_step": str(i + 2), "t": tok, "a": v})
    pages["book"] = client.get(f"/s/{slug}/book?t={tok}").text
    client.post(f"/s/{slug}/submit", data={"_page": "book", "t": tok, "w": ws})
    pages["confirm"] = client.get(f"/s/{slug}/confirm?t={tok}").text
    pages["received"] = client.get(f"/s/{slug}/received").text
    assert 'id="qlabel"' in pages["apply3"] and '<textarea id="a"' in pages["apply3"]
    for k, h in pages.items():
        rep = V.mobile_a11y(h); assert rep["ok"], (k, rep["issues"])
        assert '<meta name="viewport" content="width=device-width,initial-scale=1">' in h and "@media(max-width:860px)" in h
    bad = V.mobile_a11y('<html lang="en"><meta name="viewport" content="width=device-width,initial-scale=1"><input name="x"><div style="width:900px"></div><a tabindex="3">x</a>')
    assert not bad["ok"] and any("unlabelled input" in i for i in bad["issues"]) and any("900px" in i for i in bad["issues"]) and any("tabindex" in i for i in bad["issues"])

# ------------------------------------------------------------------ tenant isolation
def test_two_tenants_pages_and_leads_isolated(client):
    ta, tb = tenant(), tenant()
    with tenancy.use(ta): ma = _mk(ANS_A); V.request_publish(ma["slug"], OWNER)
    with tenancy.use(tb): mb = _mk(ANS_B); V.request_publish(mb["slug"], OWNER)
    toka, _ = _apply(client, ma["slug"], GOOD, email="demo.tenant.a@example.com")
    tokb, _ = _apply(client, mb["slug"], GOOD, email="demo.tenant.b@example.com")
    ha, hb = client.get(f"/s/{ma['slug']}/watch").text, client.get(f"/s/{mb['slug']}/watch").text
    assert "£1,200" not in ha and "LinkedIn" not in ha and "£3,000" not in hb and "fat-loss" not in hb
    # a token from tenant A means nothing on tenant B's funnel
    r = client.get(f"/s/{mb['slug']}/confirm?t={toka}", follow_redirects=False); assert r.status_code == 303 and "/apply" in r.headers["location"]
    r = client.post(f"/s/{mb['slug']}/submit", data={"_page": "book", "t": toka, "booked": "1"}, follow_redirects=False); assert "/apply" in r.headers["location"]
    with tenancy.use(ta):
        assert {l["email"] for l in V.leads(ma["slug"], OWNER)} == {"demo.tenant.a@example.com"}
        with pytest.raises(HTTPException): V.leads(mb["slug"], OWNER)
        with pytest.raises(HTTPException): V.settings_(mb["slug"], OWNER, {"price": "£1"})
        assert not db.q("SELECT 1 FROM vsl_leads WHERE email='demo.tenant.b@example.com'")
        assert V.fidelity(V.load(ma["slug"]), others=[V.member_facts(mb)])["ledger"]["cross_tenant"] == []
    with tenancy.use(tb):
        assert {l["email"] for l in V.leads(mb["slug"], OWNER)} == {"demo.tenant.b@example.com"}
        assert not db.q("SELECT 1 FROM leads WHERE email='demo.tenant.a@example.com'")
        assert V._lead(V.load(mb["slug"]), toka) is None

# ------------------------------------------------------------------ publish gate, preview noindex, indexing only after approval
def test_publish_gate_keeps_preview_noindex(client):
    t = tenant()
    with tenancy.use(t):
        m = _mk(ANS_A); slug = m["slug"]
    p = client.get(f"/s/{slug}/watch")
    assert "noindex" in p.headers["x-robots-tag"] and '<meta name=robots content="noindex, nofollow">' in p.text and 'rel="canonical"' not in p.text and "PREVIEW" in p.text
    with tenancy.use(t):
        assert not db.q("SELECT 1 FROM queue WHERE kind='funnel-publish'")
        st = V.request_publish(slug, OWNER)
        q = db.q("SELECT * FROM queue WHERE kind='funnel-publish'", one=True); assert q["status"] == "approved"
        assert st["qa"]["fidelity"]["ok"] and st["video_state"] == "not_recorded" and st["proof_slot"] == "empty"
    w = client.get(f"/s/{slug}/watch")
    # 9be7c925 (P0, 13 Nov): VSL /watch stays "noindex, nofollow" even when live (header and meta); the canonical still names the approved URL
    assert w.headers["x-robots-tag"] == "noindex, nofollow" and f'<link rel="canonical" href="https://pub.example/s/{slug}/watch">' in w.text and "PREVIEW" not in w.text
    assert not re.search(r"ratingValue|aggregateRating|startDate|\"@type\"", w.text)   # no invented ratings / dates / schema
    a = client.get(f"/s/{slug}/apply"); assert "noindex" in a.headers["x-robots-tag"] and "noindex" in a.text   # per-applicant pages never indexed
