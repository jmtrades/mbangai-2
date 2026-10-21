"""Beyond parity (SPEC §14): one test per feature, on FICTIONAL Live rows in tmp files. Real owner only; rules only (AI budget 0);
guardrails on every output; prospect-facing drafts keep the no-price rule; drafts go to the approval queue only."""
import base64, csv, json, os, re, time
import pytest
from fastapi.testclient import TestClient
HDR = ["Business name", "IG handle", "Date found", "DM sent (Y/N)", "DM sent at", "Reply (Y/N)", "Call booked (Y/N)", "Call at", "Sender", "Opening move",
       "Preview line (first ~40 chars)", "Outreach version", "Opener chars", "Outcome (positive/neutral/negative/none)", "Quality conversation (Y/N)", "Booking link sent (Y/N)", "Showed (Y/N)", "Closed at"]

@pytest.fixture(scope="module")
def c(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("b")
    rows = []
    for i in range(24):   # 12 'reaction to reel' (4 replies), 12 'their words back' (1 reply), two senders, one booked, one over-cap day
        typ = "Reaction to reel" if i % 2 == 0 else "Their words back"
        rep = "Y" if (typ.startswith("Reaction") and i % 6 == 0) or i == 1 else "N"
        rows.append([f"Fictional Studio {i}", f"@fict_{i}", "2026-10-12", "Y", f"2026-10-{13 + (i % 3)} 10:00", rep, "Y" if i == 0 else "N", "2026-10-22 15:00" if i == 0 else "",
                     "Sender A" if i < 18 else "Sender B", typ, "Loved the reel", "v4", "90", "positive" if rep == "Y" else "none", rep, rep if i == 0 else "", "", ""])
    with open(tmp / "t.csv", "w", newline="") as f: w = csv.writer(f); w.writerow(HDR); w.writerows(rows)
    (tmp / "s.csv").write_text("date,time_uk,handle,route,device,text,warning\n2026-10-20,10:00,fict_1,DM,phone,hi,\n")
    (tmp / "d").mkdir()
    (tmp / "k.csv").write_text("timestamp,members,visitors_30d,signups_30d,conversion_pct,mrr,engagement_pct,src_direct,src_skool,src_facebook,src_instagram,level,level2_status,notes\n"
                               "2026-10-12 09:00 BST,20,80,2,2.5,$150,35,1,1,1,1,1,locked,x\n2026-10-20 09:00 BST,27,92,3,3.3,$194,30,1,1,1,1,1,locked,x\n")
    (tmp / "strategy").mkdir(); (tmp / "strategy" / "offer.md").write_text("I help coaches unlock growth. We guarantee results. Book a call, DM me, click the link, apply now.")
    os.environ.update(OPERATOR_LIVE_TRACKER=str(tmp / "t.csv"), OPERATOR_LIVE_SEND_LOG=str(tmp / "s.csv"), OPERATOR_LIVE_DOSSIERS=str(tmp / "d"),
                      OPERATOR_LIVE_SKOOL=str(tmp / "k.csv"), OPERATOR_LIVE_PAUSE=str(tmp / "none.flag"), OPERATOR_LIVE_STRATEGY_DIR=str(tmp / "strategy"))
    from operator_ai.app import app
    from operator_ai import auth
    TestClient(app).__enter__()
    auth.create_user("beyond-owner", "owner", "Owner", pw="test-only-pw", demo=False)
    o = TestClient(app); o.__enter__(); assert o.post("/api/auth/login", json={"username": "beyond-owner", "password": "test-only-pw"}).status_code == 200
    d = TestClient(app); d.__enter__(); assert d.post("/api/auth/demo", json={"role": "owner"}).status_code == 200
    return {"o": o, "d": d}

def test_pitch_demo_and_students_cannot_open_the_lab(c):
    assert c["d"].get("/api/beyond").status_code == 403 and c["d"].get("/api/beyond/openers").status_code == 403
    assert "beyond" not in c["d"].get("/api/me").json()["features"] and "beyond" in c["o"].get("/api/me").json()["features"]
    assert len(c["o"].get("/api/beyond").json()["features"]) == 13

def test_1_roast_loop_scores_versions_and_shows_the_delta(c):
    o = c["o"]
    r1 = o.post("/api/beyond/roast", json={"doc": "offer.md"}).json()
    rules = {i["rule"] for i in r1["issues"]}
    assert {"guardrail", "vague", "i_help", "many_ctas"} <= rules and r1["version"] == 1 and r1["rewrite"]["status"] == "needs AI budget"
    r2 = o.post("/api/beyond/roast", json={"title": "offer.md", "text": "Your calendar is full of no-shows. Here is the three-step fix we use on every funnel. DM me SCALE and I'll send the checklist."}).json()
    assert r2["version"] == 2 and r2["score"] > r1["score"] and "guardrail" in r2["delta"]["fixed"]
    assert o.post("/api/beyond/roast", json={"doc": "../../etc/passwd"}).status_code == 400

def test_2_opener_lab_reply_rate_by_opener(c):
    d = c["o"].get("/api/beyond/openers").json()
    t = {r["value"]: r for r in d["rows"] if r["dimension"] == "type"}
    assert t["reaction_reel"]["sent"] == 12 and t["reaction_reel"]["replied"] == 4 and t["their_words"]["replied"] == 1
    assert d["best"]["value"] == "reaction_reel" and t["reaction_reel"]["ci95"][0] < 33.3 < t["reaction_reel"]["ci95"][1]

def test_3_weekly_funnel_tracker(c):
    w = c["o"].get("/api/beyond/funnel").json()["weeks"]
    assert sum(x["first_dms"] for x in w) == 24 and all("conversion" in x for x in w)

def test_4_booking_ladder_drafts_only_no_price(c):
    o = c["o"]; d = o.get("/api/beyond/ladder").json()
    assert len(d["booked"]) == 1 and d["booked"][0]["id"].isalnum() and "Fictional" not in json.dumps(d)
    assert all(not re.search(r"\$\d", x["text"]) and not x["guard"]["blocked"] for x in d["booked"][0]["drafts"])
    q = o.post("/api/beyond/ladder/queue", json={}).json()
    ids = q["booked"][0]["queued"]; assert ids
    items = [i for i in o.get("/api/queue?limit=300").json() if i["id"] in ids]
    assert items and all(i["status"] == "pending" for i in items)                       # waiting for approval; nothing sent

def test_5_skool_engine_drafts_for_junior_to_post(c):
    s = c["o"].post("/api/beyond/skool/queue", json={}).json()
    assert s["plan"] and s["queued"] and "post" in s["rule"] and all(not p["guard"]["blocked"] for p in s["plan"])

T = " ".join(["By the end of this workshop you'll leave with the plan. This is for coaches with an offer. When I started I struggled.",
              "Step one is the niche, the framework has three parts. You might be thinking this takes time; good question.",
              "Is it ok if I share how we work together? Here is the offer: book a call to see if it fits."] * 3)
def test_6_rehearsal_scorer_structure_pace_and_local_audio(c, monkeypatch):
    o = c["o"]
    r = o.post("/api/beyond/rehearsal", json={"title": "Run 1", "transcript": T, "minutes": 1}).json()
    assert all(x["pass"] for x in r["checks"]) and r["wpm"] and r["delivery_feedback"]["status"] == "needs AI budget"
    from operator_ai import beyond
    lines = [{"start": i * 10.0, "text": s} for i, s in enumerate(T.split(". "))]
    monkeypatch.setattr(beyond, "_whisper", lambda data, name: (lines, 300.0))
    r2 = o.post("/api/beyond/rehearsal", json={"title": "Run 2", "audio_b64": base64.b64encode(b"fake").decode()}).json()
    assert r2["transcribed"].startswith("local") and r2["offer_at_pct"] is not None and r2["minutes"] == 5.0

def test_7_goal_calculator_uses_real_rates_and_the_cap(c):
    g = c["o"].post("/api/beyond/goal", json={"monthly_goal": 6000, "deal_value": 3000}).json()
    assert g["need_per_month"]["deals"] == 2 and g["rates"]["reply"]["source"].startswith("your data") and g["cap_per_sender_per_day"] == 5
    assert "assumption" in g["rates"]["close"]["source"] and isinstance(g["feasible"], bool)
    assert c["o"].post("/api/beyond/goal", json={"monthly_goal": "x", "deal_value": 1}).status_code == 400

def test_8_drill_bank_spaced_repetition_and_guardrails(c):
    o = c["o"]; d = o.get("/api/beyond/drills").json(); card = d["due"][0]
    r = o.post(f"/api/beyond/drills/{card['id']}", json={"grade": "good", "answer": "Totally fair. What would need to be true for this to work?"}).json()
    assert r["next_in_days"] >= 1
    card2 = o.get("/api/beyond/drills").json()["due"][0]
    r2 = o.post(f"/api/beyond/drills/{card2['id']}", json={"grade": "easy", "answer": "It's only $500 and we guarantee results"}).json()
    assert r2["guard"]["blocked"] and r2["next_in_days"] == 0                            # a price/guarantee in the answer sends the card back

def test_9_setter_league_counts_only_five_a_day(c):
    l = c["o"].get("/api/beyond/league").json()
    a = next(r for r in l["league"] if r["name"] == "Sender A")
    assert l["cap"] == 5 and a["days_over_cap"] >= 1 and a["sends_counted"] < 18 and len(l["league"]) <= 5

def test_10_retention_star(c):
    s = c["o"].get("/api/beyond/star").json()
    assert s["of"] == 5 and 0 <= s["stars"] <= 5 and {p["key"] for p in s["points"]} >= {"growth", "engagement"}

def test_11_weekly_digest_goes_to_the_queue_only(c):
    o = c["o"]; r = o.post("/api/beyond/digest", json={}).json()
    q = [i for i in o.get("/api/queue?limit=300").json() if i["id"] == r["queue_id"]][0]
    assert q["status"] == "pending" and q["channel"].startswith("internal") and "Fictional" not in q["body"]

def test_12_provenance_panel(c):
    p = c["o"].get("/api/beyond/provenance").json()
    assert p["corpora"] and "licence_pending" in p["labels"] and "source_unconfirmed" in p["labels"] and p["exclusions"]["base44"] == "blocked"

def test_13_caption_deep_links_owner_only(c):
    from operator_ai import beyond, db
    assert beyond.deep_link("ref_webinars:ytm-abcDEF12345", "12:34") == "https://www.youtube.com/watch?v=abcDEF12345&t=754s"
    assert beyond.deep_link("ref_webinars:ytm-abcDEF12345", "1:02:03").endswith("t=3723s") and beyond.deep_link("course:x", "1:00") is None
    rid = db.x("INSERT INTO runs(agent,title,status,input,output,started) VALUES('coach','Coach: q','done','{}',?,?)",
               (json.dumps({"citations": [{"ref": "S1", "doc_id": "ref_webinars:ytm-abcDEF12345", "at": "00:42", "title": "Clip"}]}), time.time()))
    assert c["o"].get(f"/api/beyond/links/{rid}").json()["links"][0]["link"].endswith("t=42s")
    assert c["d"].get(f"/api/beyond/links/{rid}").status_code == 403
