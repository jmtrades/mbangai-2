"""Package 08: prospect discovery + qualification shortlist, evidence shape. Offline: fixture HTML only (the fetcher and the search are
monkeypatched; browser_service._get is a sentinel that fails the test if anything tries the network).

Covers: deduplicated identity; verifiable facts (URL + fetch timestamp + source-limitation flag); login walls / bot checks / robots / private
URLs refused and flagged, never fetched or bypassed; ICP-tied fit evidence; explicit missing-data flags; no fabricated contact details;
research mode writes nothing; save is the separate step and tenant-isolated; two members with different ICPs get different shortlists
from the same fixture pool; prospect_scan verify/stale-snapshot flags."""
import json, re, time, pytest
from operator_ai import prospect_finder as pf, prospect_scan as ps, browser_service as bs, db, tenancy
from tests.exec_fakes import tenant, OWNER

ICP_A = {"niche": "fitness coach for busy dads", "min_followers": 1000, "max_followers": 200000}
ICP_B = {"niche": "business coach for agency owners", "keywords": ["systems"], "min_followers": 5000}

def _ig(handle, name, desc, links=()):
    a = "".join(f'<a href="{l}">l</a>' for l in links)
    return (f"<html><head><title>{name} (@{handle}) • Instagram photos and videos</title>"
            f'<meta property="og:title" content="{name} (@{handle}) • Instagram photos and videos">'
            f'<meta property="og:description" content="{desc}"></head><body><h1>{name}</h1><p>{desc}</p>{a}</body></html>')

# the shared public-page pool (FIXTURE HTML, labelled DEMO; nothing here is fetched from the network)
POOL = {
    "https://www.instagram.com/dadcoach_sam/": _ig("dadcoach_sam", "Sam | Online Coach To Busy Dads", "12.5K Followers, 300 Following - Fitness coach for busy dads. Apply below.", ["https://stan.store/sam"]),
    "https://www.instagram.com/agencyscale_jo/": _ig("agencyscale_jo", "Jo | Business Coach", "40K Followers - Business coach for agency owners: systems that scale. Book a call.", ["https://calendly.com/jo/intro"]),
    "https://www.instagram.com/yoga.gal/": _ig("yoga.gal", "Yoga Gal", "900K Followers - yoga for everyone"),
    "https://www.instagram.com/locked_profile/": "<html><head><title>Instagram</title><meta property='og:title' content='Instagram'></head><body>Log in to see photos</body></html>",
    "https://www.instagram.com/botcheck_coach/": "<html><head><title>Just a moment...</title></head><body>Verify you are human to continue</body></html>",
    "https://joindadscamp.example/": ("<html><head><title>Dads Camp | Fitness coaching for busy dads</title><meta name='description' content='Fitness coaching for busy dads. Book a call.'></head>"
                                      "<body><p>Fitness coaching for busy dads.</p><p>Questions? Email hello@joindadscamp.example or call us: +44 20 7946 0000</p>"
                                      "<a href='mailto:hello@joindadscamp.example'>mail</a><a href='https://calendly.com/dadscamp/call'>Book a call</a></body></html>"),
    "https://agencyops.example/": ("<html><head><title>AgencyOps | Systems for agency owners</title><meta name='description' content='We help agency owners scale with systems. Book a call.'></head>"
                                   "<body><p>We help agency owners install systems. Apply to work with us.</p><a href='https://agencyops.example/apply'>Apply</a></body></html>"),
}
HITS = {
    "instagram": [
        {"title": "Sam | Online Coach To Busy Dads (@dadcoach_sam) • Instagram", "url": "https://instagram.com/DadCoach_Sam", "snippet": "12K Followers. Fitness coach for busy dads. Email sam@example.com or +44 7700 900123"},
        {"title": "Sam (@dadcoach_sam) • Instagram", "url": "https://www.instagram.com/dadcoach_sam/?hl=en", "snippet": "dup"},
        {"title": "Sam (@dadcoach_sam)", "url": "https://m.instagram.com/dadcoach_sam/", "snippet": "dup mobile"},
        {"title": "Jo | Business Coach (@agencyscale_jo) • Instagram", "url": "https://www.instagram.com/agencyscale_jo/", "snippet": "40K Followers. Business coach for agency owners"},
        {"title": "Yoga Gal (@yoga.gal)", "url": "https://www.instagram.com/yoga.gal/", "snippet": "900K followers yoga for everyone"},
        {"title": "Locked (@locked_profile)", "url": "https://www.instagram.com/locked_profile/", "snippet": "fitness coach dads"},
        {"title": "Bot (@botcheck_coach)", "url": "https://www.instagram.com/botcheck_coach/", "snippet": "fitness coach dads"},
        {"title": "Robots (@robots_coach)", "url": "https://www.instagram.com/robots_coach/", "snippet": "fitness coach"},
        {"title": "Login", "url": "https://www.instagram.com/accounts/login/?next=/dadcoach_sam/", "snippet": "log in"},
        {"title": "post", "url": "https://www.instagram.com/p/AbC123/", "snippet": "a post"},
    ],
    "website": [
        {"title": "Dads Camp | Fitness coaching for busy dads", "url": "https://joindadscamp.example/plans", "snippet": "Fitness coaching for busy dads."},
        {"title": "AgencyOps", "url": "https://agencyops.example/", "snippet": "Systems for agency owners"},
        {"title": "Intranet", "url": "https://intranet.corp/", "snippet": "internal"},
        {"title": "Local", "url": "http://localhost/admin", "snippet": "internal"},
        {"title": "Members login", "url": "https://coach.example/login", "snippet": "sign in"},
    ],
}
FETCHED = []

def fake_search(q, n): return HITS["instagram" if "instagram" in q else "website"]

def fake_fetch(url, *a, **k):
    FETCHED.append(url)
    if "robots_coach" in url: raise bs.BrowseError("robots.txt asks bots not to read that page", "robots")
    htm = POOL.get(url)
    if htm is None: raise bs.BrowseError("That page didn't answer.", "network")
    t, body, meta, links = bs.parse_html(htm, url)
    return {"url": url, "final_url": url, "status": 200, "title": t, "text": body, "meta": meta, "links": links, "wall": bs.wall_kind(t, body, url)}

@pytest.fixture(autouse=True)
def _offline(monkeypatch):
    def boom(*a, **k): raise AssertionError("network attempted")
    monkeypatch.setattr(bs, "_get", boom); monkeypatch.setattr(bs, "search", boom); monkeypatch.setattr(bs, "fetch", boom)
    monkeypatch.setattr(ps, "_fetch", boom)
    FETCHED.clear()

def run(icp, limit=8, report=None):
    return pf.find(icp, ["instagram", "website"], limit=limit, enrich_pages=True, search=fake_search, fetch=fake_fetch, report=report)

# ------------------------------------------------------------------ identity
def test_identity_normalised_and_deduplicated():
    a = pf.identity("instagram", "DadCoach_Sam.", "https://instagram.com/DadCoach_Sam."); b = pf.identity("instagram", "dadcoach_sam", "https://m.instagram.com/dadcoach_sam/")
    assert a["key"] == b["key"] == "instagram:dadcoach_sam"
    assert pf.identity("twitter", "CoachJo")["key"] == pf.identity("x", "coachjo")["key"] == "x:coachjo"
    assert pf.identity("website", "", "https://WWW.JoinDadsCamp.example/plans")["key"] == pf.identity("website", "", "https://joindadscamp.example/")["key"] == "website:joindadscamp.example"
    assert pf.profile_of("https://twitter.com/CoachJo", "x")[2] == pf.profile_of("https://x.com/coachjo/", "x")[2] == "https://x.com/coachjo/"
    rows = run(ICP_A)
    keys = [r["identity"]["key"] for r in rows]
    assert len(keys) == len(set(keys)) and keys.count("instagram:dadcoach_sam") == 1
    sam = next(r for r in rows if r["identity"]["key"] == "instagram:dadcoach_sam")
    assert sam["url"] == "https://www.instagram.com/dadcoach_sam/" and len(sam["also_seen_as"]) == 2 and all(isinstance(x, str) for x in sam["also_seen_as"])

# ------------------------------------------------------------------ facts: URL + timestamp + limitation
def test_every_fact_has_url_timestamp_and_limitation_flag():
    rows = run(ICP_A)
    assert rows, "fixture pool produced no rows"
    for r in rows:
        assert r["facts"], r["url"]
        for f in r["facts"]:
            assert f["source_url"].startswith("http") and re.fullmatch(r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}Z", f["fetched_at"]), f
            assert f["source_limitation"] in pf.LIMITATIONS or f["source_limitation"] is None
        assert r["source_limitation"] in pf.LIMITATIONS or r["source_limitation"] is None
    by = {r["identity"]["key"]: r for r in rows}
    sam = by["instagram:dadcoach_sam"]
    assert sam["verified"] and sam["source_limitation"] is None and sam["fetched_at"]
    page_facts = [f for f in sam["facts"] if f["source_limitation"] is None]
    assert {f["claim"] for f in page_facts} >= {"page title", "display name", "public followers count", "public offer/booking link"}
    assert all(f["source_url"] == sam["url"] for f in page_facts)
    assert next(f for f in page_facts if f["claim"] == "public followers count")["value"] == 12500
    snippet_facts = [f for f in sam["facts"] if f["source_limitation"] == "search_snippet_only"]
    assert snippet_facts and all(f["basis"] in ("search_result", "search_query") for f in snippet_facts)

def test_login_wall_bot_check_robots_flagged_not_bypassed():
    rows = run(ICP_A, limit=12)
    by = {r["identity"]["key"]: r for r in rows}
    locked, bot, robots = by["instagram:locked_profile"], by["instagram:botcheck_coach"], by["instagram:robots_coach"]
    assert locked["verified"] is False and locked["source_limitation"] == "login_wall" and "not bypassed" in locked["enrich_note"] and "display_name" not in locked
    assert bot["verified"] is False and bot["source_limitation"] == "bot_check"
    assert robots["verified"] is False and robots["source_limitation"] == "robots_refusal"
    for r in (locked, bot, robots):
        att = [f for f in r["facts"] if f["basis"] == "fetch_attempt"]
        assert len(att) == 1 and att[0]["source_limitation"] == r["source_limitation"] and att[0]["source_url"] == r["url"]
        assert any(m["field"] == "page" and r["source_limitation"].replace("_", " ") in m["note"].replace("_", " ") for m in r["missing"])
        assert "page not read" in r["reasons"]
        assert not [f for f in r["facts"] if f["source_limitation"] is None]   # nothing claimed as read from a page that was not read

def test_private_internal_and_login_urls_are_never_fetched():
    rep = {}
    rows = run(ICP_A, limit=12, report=rep)
    urls = [r["url"] for r in rows]
    assert not any("intranet.corp" in u or "localhost" in u or "login" in u for u in urls)
    assert not any("intranet.corp" in u or "localhost" in u or "/login" in u or "accounts/login" in u for u in FETCHED)
    refused = {x["url"]: x for x in rep["refused"]}
    assert refused["https://intranet.corp/"]["source_limitation"] == "refused_private_url" and "not fetched" in refused["https://intranet.corp/"]["note"]
    assert any("localhost" in u and x["source_limitation"] == "refused_private_url" for u, x in refused.items())
    assert any(x["source_limitation"] == "login_wall" and "accounts/login" in x["url"] for x in rep["refused"])
    assert pf.refusal("https://coach.example/login") == ("login_wall", "login/sign-in URL: not fetched, not bypassed")
    assert pf.refusal("https://10.0.0.5/")[0] == "refused_private_url" and pf.refusal("https://user:pw@coach.example/")[0] == "refused_private_url"
    assert pf.refusal("https://joindadscamp.example/") is None
    # enrich() refuses up front too: no fetch call at all
    c = pf.enrich({"url": "https://www.instagram.com/accounts/login/", "handle": ""}, fetch=fake_fetch)
    assert c["source_limitation"] == "login_wall" and c["verified"] is False and "https://www.instagram.com/accounts/login/" not in FETCHED
    assert rep["mode"] == "research" and rep["writes"] == 0

# ------------------------------------------------------------------ contact details: literal or nothing
def test_contact_details_only_when_literally_on_a_fetched_page():
    rows = run(ICP_A, limit=12)
    by = {r["identity"]["key"]: r for r in rows}
    sam = by["instagram:dadcoach_sam"]
    blob = json.dumps(sam)
    assert "sam@example.com" not in blob and "7700 900123" not in blob         # search snippet is never a source of contact details
    assert sam["public_contact"] == [] and any(m["field"] == "contact" and "none guessed" in m["note"] for m in sam["missing"])
    assert not re.search(r"info@|contact@|hello@", blob)                       # nothing pattern-built from name + domain
    camp = by["website:joindadscamp.example"]
    kinds = {c["kind"]: c for c in camp["public_contact"]}
    assert kinds["email"]["value"] == "hello@joindadscamp.example" and kinds["email"]["source_url"] == "https://joindadscamp.example/" and kinds["email"]["verbatim"] is True
    assert kinds["email"]["fetched_at"] == camp["fetched_at"] and kinds["phone"]["value"].startswith("+44 20 7946")
    assert all(f["verbatim"] and f["source_url"] == camp["url"] for f in camp["facts"] if "printed on the page" in f["claim"])
    assert not any(m["field"] == "contact" for m in camp["missing"])
    locked = by["instagram:locked_profile"]
    assert locked["public_contact"] == [] and any(m["field"] == "contact" and "page not read" in m["note"] for m in locked["missing"])

# ------------------------------------------------------------------ fit evidence tied to ICP fields + missing flags
def test_fit_evidence_names_icp_fields_and_quotes_public_text():
    rows = run(ICP_B, limit=12)
    assert rows
    for r in rows:
        assert r["fit_evidence"], r["url"]
        for e in r["fit_evidence"]:
            assert all(part in pf.ICP_FIELDS for part in e["icp_field"].split("/")), e
            assert e["status"] in ("supported", "not_supported", "unknown") and e["source_url"] == r["url"]
            if e["status"] == "supported" and e["icp_field"] in ("niche", "keywords") and "public text says" in e["evidence"]: assert '"' in e["evidence"]
    by = {r["identity"]["key"]: r for r in rows}
    jo = by["instagram:agencyscale_jo"]
    niche = [e for e in jo["fit_evidence"] if e["icp_field"] == "niche" and e["status"] == "supported"]
    assert niche and "agency" in niche[0]["evidence"].lower()
    assert any(e["icp_field"] == "keywords" and e["status"] == "supported" and "systems" in e["evidence"] for e in jo["fit_evidence"])
    assert any(e["icp_field"] == "min_followers" and e["status"] == "supported" and "40,000" in e["evidence"] for e in jo["fit_evidence"])
    yoga = by["instagram:yoga.gal"]
    assert any(e["icp_field"] == "niche" and e["status"] == "unknown" for e in yoga["fit_evidence"])
    assert {m["field"] for m in yoga["missing"]} >= {"niche", "keywords", "offer", "contact"}
    bot = by["instagram:botcheck_coach"]                                   # snippet-only: no count -> unknown, flagged, not scored as a hit
    assert any(e["icp_field"] == "min_followers" and e["status"] == "unknown" for e in bot["fit_evidence"])
    assert any(m["field"] == "followers" for m in bot["missing"]) and all(e["source_limitation"] == "bot_check" for e in bot["fit_evidence"])

def test_two_members_different_icps_get_different_shortlists_from_one_pool():
    a = run(ICP_A, limit=3); b = run(ICP_B, limit=3)
    ka, kb = [r["identity"]["key"] for r in a], [r["identity"]["key"] for r in b]
    assert ka != kb and ka[0] != kb[0]
    assert ka[0] in ("instagram:dadcoach_sam", "website:joindadscamp.example") and kb[0] in ("instagram:agencyscale_jo", "website:agencyops.example")
    assert "agency" in b[0]["reasons"] or "business" in b[0]["reasons"]
    assert "fitness" in a[0]["reasons"] or "dads" in a[0]["reasons"]
    # fix-all P0-5: a row carries the requested niche only when the niche was found in its public text
    assert all(r["niche"] == (ICP_A["niche"] if r.get("niche_match") else "") for r in a) and all(r["niche"] == (ICP_B["niche"] if r.get("niche_match") else "") for r in b)
    assert any(r["niche"] == ICP_A["niche"] for r in a) and any(r["niche"] == ICP_B["niche"] for r in b)

# ------------------------------------------------------------------ research mode writes nothing; save is separate + tenant-isolated
def _counts():
    pf._ensure()
    return {t: db.q(f"SELECT COUNT(*) AS c FROM {t}", one=True)["c"] for t in ("queue", "w5_prospects", "leads", "audit")}

def test_research_mode_performs_no_sends_and_no_crm_writes(monkeypatch):
    from operator_ai import agent_ops
    monkeypatch.setattr(agent_ops, "crm_write", lambda *a, **k: (_ for _ in ()).throw(AssertionError("CRM written during research")))
    t = tenant()
    with tenancy.use(t):
        before = _counts()
        rows = run(ICP_A, limit=5)
        assert rows and all(r["mode"] == "research" and r["contacted"] is False and r["crm_written"] is False for r in rows)
        assert _counts() == before
        assert not db.q("SELECT 1 FROM queue WHERE agent='prospect_finder'")
        assert pf.recent() == []

def test_save_is_the_separate_step_and_shortlists_are_tenant_isolated():
    t1, t2 = tenant(), tenant()
    with tenancy.use(t1):
        rows = run(ICP_A, limit=3)
        out = pf.save(rows, OWNER, run="p08-a")
        assert all(o["queue_id"] for o in out) and all((o["crm"] or {}).get("mode") in ("mock", "local") and not (o["crm"] or {}).get("queued") for o in out)   # workspace CRM, never live
        for o in out:
            q = db.q("SELECT * FROM queue WHERE id=?", (o["queue_id"],), one=True)
            assert q["status"] in ("pending", "blocked_guardrail") and "not sent" in q["channel"]
            meta = json.loads(q["meta"]); assert meta["source_urls"] and all(u.startswith("http") for u in meta["source_urls"])
        assert not db.q("SELECT 1 FROM queue WHERE run_id='p08-a' AND status IN ('sent','approved')")
        saved1 = pf.recent()
        assert {s["identity"] for s in saved1} == {r["identity"]["key"] for r in rows}
        top = next(s for s in saved1 if s["identity"] == "instagram:dadcoach_sam")
        assert top["source_limitation"] is None and top["fetched_at"] and top["evidence"]["facts"] and top["evidence"]["fit_evidence"] and "missing" in top["evidence"]
    with tenancy.use(t2):
        assert pf.recent() == [] and not db.q("SELECT 1 FROM queue WHERE agent='prospect_finder'")
        out2 = pf.save(run(ICP_B, limit=2), OWNER, run="p08-b", crm=False)
        assert all(o["crm"] is None and o["crm_written"] is False for o in out2)
        assert {s["identity"] for s in pf.recent()} == {o["identity"]["key"] for o in out2}
        assert all(s["run"] == "p08-b" for s in pf.recent()) and len(pf.recent()) == len(out2)   # only t2's own save, none of t1's rows
    with tenancy.use(t1):
        assert {s["identity"] for s in pf.recent()} == {r["identity"]["key"] for r in rows} and all(s["run"] == "p08-a" for s in pf.recent())   # t2's save did not leak into t1
        assert not db.q("SELECT 1 FROM queue WHERE run_id='p08-b'")

# ------------------------------------------------------------------ prospect_scan: offline verify flags + stale snapshot
def test_scan_verify_flags_limitations_offline():
    def fetch(url):
        FETCHED.append(url)
        if "agencyscale_jo" in url: return 200, POOL["https://www.instagram.com/agencyscale_jo/"]
        if "locked_profile" in url: return 200, POOL["https://www.instagram.com/locked_profile/"]
        if "forbidden" in url: return 403, "<title>Forbidden</title>"
        raise OSError("no route")
    cands = [{"name": "Jo", "handle": "agencyscale_jo", "url": "https://www.instagram.com/agencyscale_jo/", "niche": "business"},
             {"name": "Locked", "handle": "locked_profile", "url": "https://www.instagram.com/locked_profile/", "niche": "x"},
             {"name": "Forbidden", "url": "https://forbidden.example/", "niche": "x"},
             {"name": "Down", "url": "https://down.example/", "niche": "x"},
             {"name": "Private", "url": "https://intranet.corp/", "niche": "x"},
             {"name": "Login", "url": "https://www.instagram.com/accounts/login/", "niche": "x"}]
    rows = ps.verify(cands, sleep=0, fetch=fetch)
    by = {r["name"]: r for r in rows}
    assert by["Jo"]["ok"] and by["Jo"]["source_limitation"] is None and by["Jo"]["evidence_url"] == cands[0]["url"]
    assert re.fullmatch(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC", by["Jo"]["verified_at"]) and by["Jo"]["fetched_at"] == by["Jo"]["verified_at"]   # timestamp not mangled by clean()
    assert not by["Locked"]["ok"] and by["Locked"]["source_limitation"] == "login_wall"
    assert by["Forbidden"]["source_limitation"] == "blocked" and by["Down"]["source_limitation"] == "unreachable"
    assert by["Private"]["source_limitation"] == "refused_private_url" and by["Login"]["source_limitation"] == "login_wall"
    assert "https://intranet.corp/" not in FETCHED and "https://www.instagram.com/accounts/login/" not in FETCHED
    assert ps.clean({"verified_at": "2026-10-29 13:24 UTC", "fit": "call +44 7700 900123"}) == {"verified_at": "2026-10-29 13:24 UTC", "fit": "call [removed]"}

def test_stale_snapshot_is_flagged(monkeypatch):
    old = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(time.time() - 60 * 86400))
    fresh = time.strftime("%Y-%m-%d %H:%M UTC", time.gmtime(time.time() - 2 * 86400))
    row = {"name": "Jo", "platform": "instagram", "url": "https://www.instagram.com/agencyscale_jo/", "niche": "business coach", "followers": "40K", "offer": "call", "fit": "agency owners", "verified_at": old}
    def fake_load(gen):
        d = {"label": ps.LABEL, "generated": gen, "prospects": [row], "source": "snapshot"}; d["status"] = ps.snapshot_status(d); return d
    monkeypatch.setattr(ps, "load", lambda: fake_load(old))
    rows, gen = ps.match("business coach", 5)
    assert gen == old and rows[0]["source_limitation"] == "stale_snapshot" and rows[0]["evidence_url"] == row["url"] and rows[0]["fetched_at"] == old
    assert "Stale snapshot" in ps.section("business coach") and old in ps.section("business coach")
    monkeypatch.setattr(ps, "load", lambda: fake_load(fresh))
    rows, _ = ps.match("business coach", 5)
    assert rows[0]["source_limitation"] is None and "Stale snapshot" not in ps.section("business coach")
    assert ps.snapshot_status({"generated": "", "prospects": [row]})["stale"] is True                     # undated = treated as stale
    assert ps.snapshot_status({"generated": fresh, "prospects": [row]})["age_days"] == pytest.approx(2, abs=0.2)
    real = ps.load(); assert real["source"] in ("live", "snapshot", "none") and "stale" in real["status"]   # committed snapshot carries a status too
