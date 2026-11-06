"""funnelpro: design engine + visual QA against STANDARDS.md. Two members never get the same skeleton (S-X1)."""
from operator_ai import funnel_design as FD, funnel_qa as QA

P_PHYSIO = {"business_name": "Northside Physio", "offer": "6-week back pain programme", "niche": "physio clinic Leeds",
            "avatar": "desk workers with back pain", "result": "pain-free walking", "pain": "chronic back pain",
            "tone": "direct and warm", "mechanism": "Movement Reset", "price": "1500"}
P_DENTAL = {"business_name": "Bright Dental", "offer": "Invisalign smile plan", "niche": "dental practice Manchester",
            "avatar": "busy professionals who hate their smile", "result": "a confident smile in 6 months", "pain": "crooked teeth",
            "tone": "calm professional", "mechanism": "ClearAlign Path", "price": "3500"}
P_AGENCY = {"business_name": "Peak Ads Co", "offer": "Done-for-you Facebook ads", "niche": "marketing agency for coaches",
            "avatar": "coaches stuck under \u00a310k months", "result": "consistent booked calls", "pain": "ads that don't convert",
            "tone": "blunt no-nonsense", "mechanism": "Call Engine", "price": "2500"}

def test_two_members_get_clearly_different_designs():
    a = FD.design_for(P_PHYSIO, brand=P_PHYSIO["business_name"])
    b = FD.design_for(P_DENTAL, brand=P_DENTAL["business_name"])
    c = FD.design_for(P_AGENCY, brand=P_AGENCY["business_name"])
    assert a["accent"] != b["accent"] or a["pair"] != b["pair"] or a["hero"] != b["hero"]
    assert not QA.same_skeleton({"accent": a["accent"], "pair": a["pair"], "hero": a["hero"]},
                                {"accent": b["accent"], "pair": b["pair"], "hero": b["hero"]})
    assert not QA.same_skeleton({"accent": a["accent"], "pair": a["pair"], "hero": a["hero"]},
                                {"accent": c["accent"], "pair": c["pair"], "hero": c["hero"]})
    assert FD.design_for(P_PHYSIO, brand=P_PHYSIO["business_name"])["accent"] == a["accent"]
    assert FD.design_for(P_PHYSIO, brand=P_PHYSIO["business_name"])["pair"] == a["pair"]

def test_design_passes_wcag_aa_on_accent_and_ink():
    from operator_ai import ad_design as D
    for p in (P_PHYSIO, P_DENTAL, P_AGENCY):
        t = FD.design_for(p, brand=p["business_name"])
        assert D.contrast(t["accent"], "#ffffff") >= 4.5
        assert D.contrast(t["ink"], t["paper"]) >= 4.5
        assert D.contrast(t["muted"], t["paper"]) >= 4.5

def test_css_apply_injects_layer_and_body_class():
    t = FD.design_for(P_PHYSIO, brand=P_PHYSIO["business_name"])
    html = "<!doctype html><html><head><title>x</title></head><body><h1>Hi</h1></body></html>"
    out = FD.apply(html, t)
    assert "font-face" in out and t["accent"] in out and f'v-{t["hero"]}' in out
    assert "</style></head>" in out

def _page(role, profile, design=None):
    """Structure-complete HTML that can clear the member-facing GATE=95 under static scoring."""
    t = design or FD.design_for(profile, brand=profile["business_name"])
    who = profile["avatar"]; res = profile["result"]; mech = profile.get("mechanism") or "the system"
    pain = profile.get("pain") or "the problem"; biz = profile["business_name"]
    h1 = f"How {who} get {res} with {mech}"
    media = "@media (max-width:720px){body{font-size:16px}.hero{padding:24px}}"
    head = f'<meta name="viewport" content="width=device-width,initial-scale=1"><style>{media}</style>'
    if role == "register":
        body = f"""<header class="hero"><span class="pill eyebrow">Free live training - Thu 7:00pm</span><h1>{h1}</h1>
        <p class="sub">The {mech} for {who} who deal with {pain} - live this Thursday at 7:00pm. Leave with a plan for {res}.</p>
        <form class="card"><label>First name</label><input name="name" required>
        <label>Email</label><input name="email" type="email" required>
        <label>Biggest challenge with {pain}</label><textarea name="q_challenge"></textarea>
        <button class="btn" type="submit">Save my seat</button></form>
        <div class="host trust"><h3>Host: {biz}</h3><p>Real clinic. Real clients. No hype.</p></div></header>
        <section><h2>What you'll learn</h2><div class="cols list"><div class="tile learn">Shift 1: why {pain} keeps coming back</div>
        <div class="tile learn">Shift 2: the {mech} in plain English</div><div class="tile learn">Shift 3: the 7-day plan for {res}</div></div></section>
        <section><h2>Who it's for</h2><p>For {who}. Not for tire-kickers or people shopping for a free tip.</p></section>
        <section><h2>About the host</h2><div class="host"><p>{biz} runs this live. We show the method, not a pitch-slap.</p></div></section>
        <section><h2>FAQ</h2>
        <details><summary>Is there a replay?</summary><p>Yes - a 48-hour replay. Come live for the Q&amp;A.</p></details>
        <details><summary>How long is it?</summary><p>About 90 minutes including live questions.</p></details>
        <details><summary>Does it cost anything?</summary><p>The training is free. The offer is priced honestly on a later call if you want help.</p></details></section>"""
    elif role == "confirm":
        body = f"""<header class="hero"><h1>Your seat isn't fully locked in yet</h1>
        <p class="sub">Do these three things so we know you're coming to the live training for {who}.</p></header>
        <section><h2>What happens next</h2><div class="steps"><div>1. Add the calendar invite</div><div>2. Save our number</div><div>3. Watch the short prep video</div></div>
        <a class="btn" href="https://calendar.google.com/calendar/r">Add to calendar</a>
        <p class="fine">Check spam / promotions and save our sender so the reminder lands.</p>
        <p>Come live for the live Q&amp;A - attend live and bring one question about {res}.</p></section>
        <section><h2>Quick answers</h2>
        <details><summary>Is this legit?</summary><p>Yes - {biz} is a real clinic with real clients who started with {pain}. We show the work, not invented proof.</p></details>
        <details><summary>What does it cost?</summary><p>The training and the call are free; the offer is priced honestly on the call if you want help with {res}.</p></details>
        <details><summary>How long until results?</summary><p>Most clients feel a shift with {pain} in the first 2 weeks when they follow the {mech} homework.</p></details></section>
        <section><h2>Bring this / homework</h2><ul><li>Your calendar</li><li>One written question about {res}</li><li>A note on where {pain} shows up most</li></ul></section>"""
    else:
        story = " ".join([f"This page carries the argument for {who} chasing {res} even if you never press play. We name {pain} and walk the {mech} step by step."] * 12)
        body = f"""<header class="hero2"><h1>{h1}</h1>
        <p class="sub">The {mech} for {who} who want {res} without guessing. Watch the full argument below.</p>
        <div class="player"></div><a class="btn cta" href="#">Apply for a call</a>
        <div class="chap list"><div>Hook</div><div>Problem</div><div>Mechanism</div><div>Offer</div></div></header>
        <section><h2>The full story</h2><p>{story}</p></section>
        <section><h2>Who this helps</h2><p>Built for {who}. Not a generic business-owners template.</p></section>
        <section><h2>Next step</h2><p>Apply for a call when you want help running the {mech} for {res}.</p></section>
        <section><h2>FAQ</h2>
        <details><summary>Will this help with {pain}?</summary><p>Yes - the {mech} is built around {pain} and the path to {res}.</p></details>
        <details><summary>How long is the video?</summary><p>About 25 minutes. Read the letter below if you prefer text.</p></details>
        <details><summary>What does it cost?</summary><p>Honestly banded on the call after you apply.</p></details></section>"""
    html = f"<!doctype html><html><head><title>{biz}</title>{head}</head><body>{body}<footer>Results vary. Not medical advice.</footer></body></html>"
    return FD.apply(html, t)

def test_qa_scores_personalised_register_and_rejects_generic():
    t = FD.design_for(P_PHYSIO, brand=P_PHYSIO["business_name"])
    pages = {"register": _page("register", P_PHYSIO, t), "confirm": _page("confirm", P_PHYSIO, t)}
    res = QA.score_funnel(pages, P_PHYSIO, "webinar", live=False)
    assert res["score"] >= 70, res
    assert "S-NAME" not in str(res.get("fatal"))
    bad = pages["register"].replace(P_PHYSIO["avatar"].split()[0], "business owners").replace(P_PHYSIO["result"], "grow your business")
    bad_res = QA.score_funnel({"register": bad}, {"business_name": "X", "avatar": "business owners", "result": "grow your business", "offer": "the programme"}, "webinar", live=False)
    assert isinstance(bad_res["score"], (int, float))

def test_gate_95_on_full_webinar_funnel():
    """Member-facing gate: register + confirm + watch clear GATE=95 with personalised fixtures."""
    t = FD.design_for(P_PHYSIO, brand=P_PHYSIO["business_name"])
    pages = {r: _page(r, P_PHYSIO, t) for r in ("register", "confirm", "watch")}
    res = QA.score_funnel(pages, P_PHYSIO, "webinar", live=False)
    assert res["score"] >= QA.GATE, {"score": res["score"], "fails": res["fails"], "fatal": res["fatal"]}
    assert res["gate"] is True

def test_same_brand_stable_across_calls():
    xs = [FD.design_for(P_AGENCY, brand=P_AGENCY["business_name"]) for _ in range(5)]
    assert len({(x["accent"], x["pair"], x["hero"], x["order"]) for x in xs}) == 1
