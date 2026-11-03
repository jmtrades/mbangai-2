"""Top-names enrichment layer (27 Oct): registered as licence_pending with neutral labels, ranked below every owner corpus, routed by
topic, layered AFTER the programme's own passages, names/brands scrubbed, income claims stripped, sales-call drills graded."""
from types import SimpleNamespace as NS
from operator_ai import kb_sources, index, layers, runtime, tools, sales_line

NAMES = ["belfort", "lopez", "gadzhi", "hormozi", "brunson", "kennedy", "jordan", "tai ", "iman", "alex", "russell", "wolf", "clickfunnels"]

def test_corpora_registered_neutral_and_below_owner():
    owner_min = min(index.CORPUS_WEIGHT[c] for c in ("course", "sops", "kajabi", "owner_public", "owner_notes"))
    for cid in kb_sources.TOPNAMES:
        m = kb_sources.CORPORA[cid]
        assert m["licence_status"] == kb_sources.PUBLIC_UNLICENSED and m["urls"] and m["author"]
        assert not any(n.strip() in m["method_label"].lower() for n in NAMES), m["method_label"]
        assert index.CORPUS_WEIGHT[cid] < owner_min
        assert "youtube" not in " ".join(m["urls"])                # no YouTube lane (bot check never bypassed)

def test_scrub_names_brands_and_stt_spellings():
    s = runtime.scrub("Jordan Belfort's Straight Line System, Alex Hormozi ($100M Offers), Iman Gadzhi, Tai Lopez, Russell Brunson on ClickFunnels, "
                      "Dan Kennedy at Magnetic Marketing, The Wolf of Wall Street, Hermozi, Belford, Ty Lopez")
    low = s.lower()
    for n in ["belfort", "belford", "hormozi", "hermozi", "gadzhi", "lopez", "brunson", "kennedy", "clickfunnels", "magnetic marketing", "wolf of wall street", "$100m offers"]:
        assert n not in low, (n, s)
    keep = "Move in a straight line to the close. Alexander from Jordanian Belfast sales."
    assert runtime.scrub(keep) == keep
    assert "[source author]" in runtime.scrub_ref("Tai here, and Jordan says loop it.", "licence_pending")
    assert runtime.scrub_ref("Tai here", "owner") == "Tai here"

def test_income_claims_stripped():
    t = runtime.strip_income_claims("I made $4 million last year. Then you loop back. My client does 50k per month. This was a seven-figure launch. Ask again.")
    assert "$4" not in t and "50k" not in t and "seven-figure" not in t and "Then you loop back." in t and "Ask again." in t

def test_routing_for_demo_questions():
    pub = lambda q: [c for c in layers.route(q) if c != kb_sources.LIBRARY]   # haynes-kb-v1: the paid ads library joins on top when it fits
    assert pub("How should I handle 'I need to think about it' on a sales call?")[0] == "ref_sales_line"
    assert "ref_agency" in layers.route("How do I land my first agency clients with outreach?")
    assert "ref_offers" in layers.route("How should I structure an offer so it converts?")
    assert layers.route("What colour is the sky?") == []

def _r(cid, corpus, lic="licence_pending", score=5.0):
    return {"score": score, "chunk": NS(id=cid, doc_id=cid.split("#")[0], corpus=corpus, licence_status=lic, title=cid, text="x", kind="doc",
                                      quality="ok", path=f"/tmp/{cid}", line_start=1, line_end=2, method_label="Sales-call method")}

def test_blend_programme_first_and_capped(monkeypatch):
    res = [_r("e1#1", "ref_sales_line"), _r("c1#1", "course", "owner"), _r("w1#1", "ref_webinars"), _r("e2#1", "ref_offers"),
           _r("e3#1", "ref_sales_line"), _r("e4#1", "ref_scale"), _r("k1#1", "kajabi", "owner")]
    monkeypatch.setattr(layers, "_doc_ids", lambda corp: {"x"})
    out, info = layers.blend("handle an objection on a sales call", res, limit=12, recall=lambda *a, **k: [])
    lay = [layers.layer_of(r["chunk"]) for r in out]
    assert lay[:2] == ["programme", "programme"] and lay[2] == "reference"
    assert lay.count("enrichment") <= layers.MAX_ENRICH and lay[-1] == "enrichment"
    assert getattr(out[3]["chunk"], "corpus") == "ref_sales_line"         # routed layer first among enrichment
    # main recall missed the routed layer: a targeted search adds it
    out2, info2 = layers.blend("handle an objection on a sales call", [_r("c1#1", "course", "owner")], recall=lambda *a, **k: [_r("e9#1", "ref_sales_line")])
    assert info2["added"] == ["e9#1"] and out2[0]["chunk"].corpus == "course"

def test_evidence_marks_enrichment_and_strips_claims(monkeypatch):
    monkeypatch.setattr(tools, "_ts", lambda c: {})
    r = _r("e1#1", "ref_sales_line"); r["chunk"].text = "Jordan Belfort here. I made $50 million selling. Isolate the objection, then loop."
    ev = tools.evidence_from([r, _r("c1#1", "course", "owner")], query="objection")
    assert ev[0]["layer"] == "enrichment" and "layer" not in ev[1]
    assert "belfort" not in ev[0]["quote"].lower() and "$50" not in ev[0]["quote"] and "Isolate the objection" in ev[0]["quote"]
    assert "[ENRICHMENT: Sales-call method]" in tools.fmt_evidence(ev)

def test_sales_line_grader():
    good = sales_line.grade("Totally fair. Other than timing, is there anything else holding you back? Based on what you told me, shall we book the start date?")
    bad = sales_line.grade("Our programme is the best on the market and you will love it.")
    assert good["score"] >= 5 and bad["score"] <= 2 and bad["next"]
    pushy = sales_line.grade("I guarantee you'll make your money back, only $500, shall we?")
    assert pushy["blocked"]
    c = sales_line.score_call(["Hi, what made you book?", "Other than that, anything else?", "Shall we book the kickoff?"], ["We need leads."] * 3)
    assert c["isolations"] >= 1 and c["clear_ask_at_end"] and 0 <= c["score"] <= c["max"]
    assert len(sales_line.DRILLS) >= 8 and all(n not in " ".join(p for _, p in sales_line.DRILLS).lower() for n in NAMES)

def test_internal_layer_tag_never_reaches_the_answer():
    from operator_ai import layers
    assert layers.clean_answer("**ENRICHMENT drill:** loop it back [S3]") == "**Extra drill:** loop it back [S3]"
    assert "ENRICHMENT" not in layers.clean_answer("ENRICHMENT adds: one more step [ENRICHMENT: Sales-call method] [S2]")
    assert layers.focus_query("How do I handle objections on a sales call?", "ref_sales_line").split()[:3] == ["objections", "sales", "call"]


def test_spoken_deal_figures_are_stripped():
    from operator_ai.runtime import strip_income_claims
    s = strip_income_claims("And today I'll teach four methods. Aryan who recently closed a 4,000 deal in a week. Build a list first.")
    assert "4,000" not in s and "Build a list first." in s and "four methods" in s
    assert "12,000 a month" not in strip_income_claims("He now does 12,000 a month. Next.")
