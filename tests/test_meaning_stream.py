"""Package 03 (incremental meaning guard): a streamed answer never shows a fragment that a later scrub would change, and no planner, stream,
retry or publisher drops a negation, opt-out, condition, price, unit or safety restriction.

Offline: llm.stream / mbang.write are replaced by labelled FAKES; nothing is sent anywhere."""
import random, re, secrets
import pytest
from operator_ai import agent, db, llm, mbang, meaning_guard as MG
from tests.test_parity_v3 import client, wait

# FAKE scrubber: removes a source pointer AND the negation clause next to it, corrupts a price, cuts conditions and an age restriction.
def bad_scrub(s):
    s = re.sub(r",?\s*as explained in your SOP,?\s*but (?:never|do not)[^.]*", "", s)
    s = s.replace("$1,500", "$1,000")
    s = re.sub(r"\s+(?:unless|only if)\b[^.]*", "", s)
    return re.sub(r"\s+not for children[^.]*", "", s)

ADVERSARIAL = [   # (text, the split points a tokenizer might produce, the protected words that must survive)
    ("Review follow-up, as explained in your SOP, but do not contact people who opted out. Book the call next.", ["do", " not", "opted", " out"], ["do not contact people who opted out"]),
    ("Charge $1,500 a month. Then follow up on Friday.", ["$1,", "500"], ["$1,500 a month"]),
    ("Post the offer tomorrow unless the client objects. Then rest.", ["un", "less"], ["unless the client objects"]),
    ("Send the reminder only if they booked a call. Keep it short.", ["only i", "f"], ["only if they booked a call"]),
    ("This plan is not for children under 16. Read the label first.", ["not for chil", "dren"], ["not for children under 16"]),
]

def _chunks(text, cuts=None, rnd=None):
    if rnd is not None:
        out, i = [], 0
        while i < len(text): n = rnd.randint(1, 7); out.append(text[i:i + n]); i += n
        return out
    out, rest = [], text
    for c in cuts or []:
        j = rest.find(c)
        if j < 0: continue
        out.append(rest[:j + len(c)]); rest = rest[j + len(c):]
    return out + ([rest] if rest else [])

def _stream(g, chunks):
    shown = []
    for c in chunks:
        o = g.feed(c)
        if o: shown.append(o)
    o = g.flush()
    if o: shown.append(o)
    return shown

@pytest.mark.parametrize("text,cuts,keep", ADVERSARIAL)
def test_adversarial_token_splits_keep_meaning_and_equal_the_guarded_final(text, cuts, keep):
    final = MG.guard_text(text, bad_scrub)
    for k in keep: assert k in final, (k, final)
    assert "$1,000" not in final and "as explained in your SOP" not in final
    for chunks in [_chunks(text, cuts)] + [_chunks(text, rnd=random.Random(s)) for s in range(25)]:
        g = MG.StreamGuard(bad_scrub)
        shown = _stream(g, chunks)
        assert "".join(shown) == g.out == final, chunks   # streamed concatenation == guarded final text, whatever the split
        for piece in shown:   # no piece ever shows a clause without its restriction
            assert not re.search(r"\bpeople who opted out\b", piece) or "do not contact" in piece
            assert "$1,000" not in piece and not piece.rstrip().endswith(("Post the offer tomorrow.", "This plan is."))

def test_nothing_is_emitted_mid_sentence_before_the_scrub_has_run():
    g = MG.StreamGuard(bad_scrub)
    assert g.feed("Review follow-up, as explained in your SOP, but do") == ""
    assert g.feed(" not contact people who opted out.") == ""   # sentence end seen, but not what follows it: still held
    out = g.feed(" Book")
    assert out == "Review follow-up, but do not contact people who opted out. "
    assert g.feed(" the call next.") == "" and g.flush() == "Book the call next."

def test_pointer_scrub_next_to_a_negation_never_loses_the_negation():
    raw = "Review follow-up, as explained in your SOP, but never contact people who opted out."
    assert bad_scrub(raw) == "Review follow-up."   # the RED: the scrubber alone deletes the opt-out with the pointer
    out = MG.guard_text(raw, bad_scrub)
    assert "never contact people who opted out" in out and "SOP" not in out

def test_strict_conditions_are_hard_protected_clauses():
    assert "strict_condition" in MG.HARD
    t, rep = MG.preserve("Email the list on Friday unless the client objects.", "Email the list on Friday.")
    assert "unless the client objects" in t and rep["restored"]
    # a bare soft condition word stays the scrubber's business (PLAIN_TERMS 'after the structure' -> 'afterwards')
    t2, rep2 = MG.preserve("Send it after the structure.", "Send it afterwards.")
    assert t2 == "Send it afterwards." and not rep2["restored"]

def test_segmentation_is_chunking_independent_for_lists_tables_and_code():
    text = ("Intro line. Steps:\n1. Never cold call.\n2. Only text people who opted in.\n3. Cap spend at $50/day.\nDone.\n\n"
            "| Step | Rule |\n|---|---|\n| 1 | No contact after 8pm |\n\n```\nprice = 1500. Not a sentence\n```\nAfter.")
    whole = MG.guard_text(text, MG.strip_pointers)
    for s in range(30):
        g = MG.StreamGuard(MG.strip_pointers)
        assert "".join(_stream(g, _chunks(text, rnd=random.Random(s)))) == whole
    segs = MG.segments(text)
    assert "".join(segs) == text
    assert any(x.startswith("1. Never cold call.\n2.") and "3. Cap spend" in x for x in segs)   # a list stays one segment (renumbering)
    assert any(x.startswith("```") and x.rstrip().endswith("```") for x in segs)              # code is one segment

# ---------------- the chat agent's stream (agent.Turn.stream / say), with a FAKE model stream ----------------
class FakeTurn:
    """Stand-in for agent.Turn: collects events; Turn.say / Turn.stream are called on it unbound."""
    def __init__(self, username):
        self.text, self.events, self.user, self.tid, self.mid = "", [], {"username": username, "role": "owner"}, None, None
    def emit(self, ev, save=True):
        if ev["t"] == "delta": self.text += ev["text"]
        self.events.append(ev)
    def persist(self, *a): pass
    def say(self, *a, **k): return agent.Turn.say(self, *a, **k)
    def stream(self, *a, **k): return agent.Turn.stream(self, *a, **k)
    def deltas(self): return [e["text"] for e in self.events if e["t"] == "delta"]

def _fake_stream(chunks, fail_after=None):
    def fake(system, user, **k):   # FAKE llm.stream
        for i, c in enumerate(chunks):
            if fail_after is not None and i == fail_after: raise llm.LLMError("FAKE: provider dropped the stream")
            yield c
    return fake

MODEL = ("Review follow-up, as explained in your SOP, but never contact people who opted out. You'll make $10k guaranteed in 30 days. "
         "Price it at $1,500 a month, unless they asked for a payment plan.")

def _final_pass(turn):
    """What Turn.finish re-checks on the whole text: the scrub and the member's rules. A guarded stream is already final."""
    return MG.honour(agent.safe(turn.text), agent.Turn.constraints(turn))[0]

def test_agent_stream_is_guarded_before_it_is_shown(monkeypatch):
    with db.use(db.DB):
        for seed in range(6):
            chunks = _chunks(MODEL, ["opt", "ed out", "$1,", "500", "un", "less"]) if seed == 0 else _chunks(MODEL, rnd=random.Random(seed))
            monkeypatch.setattr(agent.llm, "stream", _fake_stream(chunks))
            t = FakeTurn("stream-" + secrets.token_hex(3))
            got = agent.Turn.stream(t, "SYS", "USER", "")
            ds = t.deltas()
            assert "".join(ds) == t.text == got
            assert "never contact people who opted out" in t.text and "$1,500 a month" in t.text and "unless they asked for a payment plan" in t.text
            assert not any(re.search(r"guarantee|\$10k", d, re.I) for d in ds), ds   # the scrubbed promise never reached the stream
            assert _final_pass(t) == t.text   # finish() has nothing left to change: no final_text rewrite of streamed words

def test_retry_after_a_dropped_stream_keeps_the_required_facts(monkeypatch):
    facts = "Two drafts are in your approval queue, nothing sent. The ad budget stays capped at $50/day."
    with db.use(db.DB):
        monkeypatch.setattr(agent.llm, "stream", _fake_stream(["Your ads are ready. ", "Look at angle 2 first. ", "Then"], fail_after=2))
        t = FakeTurn("retry-" + secrets.token_hex(3))
        out = agent.Turn.stream(t, "SYS", "USER", facts)
        assert out.startswith("Your ads are ready. Look at angle 2 first.")
        assert "nothing sent" in out and "$50/day" in out and "".join(t.deltas()) == t.text == out
        # stream fails before any text: the fallback is said, through the same guard
        monkeypatch.setattr(agent.llm, "stream", _fake_stream(["x"], fail_after=0))
        t2 = FakeTurn("retry-" + secrets.token_hex(3))
        assert agent.Turn.stream(t2, "SYS", "USER", facts) == t2.text and "nothing sent" in t2.text and "$50/day" in t2.text

def test_regeneration_compares_against_the_same_facts(monkeypatch):
    facts = "Nothing was sent. Nothing goes out unless you approve it."
    first = "The hooks are ready. Nothing was sent. Start with hook 3."
    regen = "Your hooks are done. Start with hook 3, it names the pain."   # the regenerated answer forgot the safety fact
    with db.use(db.DB):
        outs = []
        for raw, seed in ((first, 1), (first, 2), (regen, 3)):
            monkeypatch.setattr(agent.llm, "stream", _fake_stream(_chunks(raw, rnd=random.Random(seed))))
            t = FakeTurn("regen-member"); outs.append(agent.Turn.stream(t, "SYS", "USER", facts))
        assert outs[0] == outs[1]   # same answer, different chunking: identical shown text
        assert all("Nothing was sent" in o for o in outs), outs
        assert "unless you approve it" in outs[2] and "unless you approve it" not in regen

# ---------------- publisher paths ----------------
def test_outbound_publisher_keeps_opt_out_and_holds_the_claim():
    raw = "Hi [First Name], you'll double your revenue in 30 days guaranteed, reply STOP to opt out any time. Talk soon."
    assert "opt out" not in mbang._outbound_core(raw)   # the RED: the claim scrub drops the whole sentence, opt-out included
    out = mbang._outbound_clean(raw)
    assert "reply STOP to opt out any time" in out and "guaranteed" not in out and "[rewrite: no guarantee]" in out
    assert out.index("opt out") < out.index("Talk soon")   # restored where it stood, not tacked on the end

def test_ad_copy_keeps_safety_restrictions_but_compliance_cuts_stand():
    ad = "**Hook:** Lose 10kg in 30 days, not suitable for anyone under 18 unless a doctor agrees.\n\n**Primary text:** Our plan works. Book a call."
    core = mbang._clean_core(ad, [], False, True)
    assert "under 18" not in core   # the RED: _ad_safe / outcome scrub took the age restriction with the claim
    out = mbang._clean(ad, [], allow_refs=False, ads=True)
    assert "not suitable for anyone under 18 unless a doctor agrees" in out and "Lose 10kg" not in out
    g = "**Hook:** Money-back guarantee, no questions asked.\n\n**Primary text:** Book a call."   # a guarantee the business never made stays cut
    assert "guarantee" not in mbang._clean(g, [], allow_refs=False, ads=True).lower()

def test_mbang_ad_generation_path_end_to_end(monkeypatch):
    o = client("owner")
    assert o.post("/api/mbang/agent/memory", json={"fact": "Never follow up by SMS"}).status_code == 200
    body = ("**Hook:** Busy dads: train at home, 20 minutes a day.\n\n"
            "**Primary text:** Results in 30 days guaranteed, not for anyone with a heart condition unless their GP says yes. Follow up by SMS within 5 minutes of the opt-in.\n\n"
            "**CTA button:** Learn More")
    def fake_write(skill, request, ev, ctx_line, r=None, pbx=""):   # FAKE writer: the model's ad draft, adversarial on purpose
        assert "Never follow up by SMS" in (ctx_line or "")          # the member's rule reached the generator's context
        return {"title": "Ad package", "summary": "Three angles to test.", "sections": [{"heading": "Angle 1: Time-poor dads", "body": body}],
                "best_practice": "- One idea per ad.", "next_steps": ["Load the ads as drafts, paused"]}, True
    monkeypatch.setattr(mbang, "write", fake_write)
    rid = o.post("/api/mbang/ask", json={"text": "Make me ads for my home workout offer", "skills": ["ads"]}).json()["run_id"]
    run = wait(o, rid); o.delete("/api/mbang/agent/memory")   # leave the shared demo owner's memory as it was
    assert run["status"] == "done", run
    d = o.get(f"/api/mbang/deliverables/{run['output']['deliverables'][0]['id']}").json(); md = d["markdown"]
    assert "**Primary text:** Not for anyone with a heart condition unless their GP says yes." in md, md   # restriction kept, claim gone
    assert "[cut:" not in md and "[rewrite:" not in md and "claim removed" not in md, md   # v5 P0-7 / v6 rule 2: no internal marker in a saved piece, for the owner either
    assert "guaranteed" not in md.lower() and "Results in 30 days" not in md
    assert "Follow up by SMS within 5 minutes" not in md and 'your saved rule "Never follow up by SMS"' in md   # member opt-out honoured
    assert d["meta"].get("memory", {}).get("rules")

def test_full_build_ads_json_publisher_keeps_restrictions(tmp_path, monkeypatch):
    from operator_ai import full_build as FB
    monkeypatch.setattr(FB, "FILES", tmp_path)
    spine = {"angles": [{"name": "Time-poor dads", "format": "static"}]}
    res = {"angle0": {"ads": [{"name": "A1", "placement": "Feed", "hook": "Get lean in 30 days, not for under-18s unless a parent agrees.", "headline": "Train at home",
                               "primary_text": "Book a call.", "cta": "Learn More", "creative_brief": {"image_prompt": "a kettlebell on a mat"}}]}}
    meta = {"failed_parts": [], "key": "t_run1"}
    FB._a_assemble(spine, res, meta)
    import json
    pkg = json.loads((tmp_path / "t_run1" / "ads.json").read_text())
    assert "not for under-18s unless a parent agrees" in pkg[0]["hook"] and "Get lean in 30 days" not in pkg[0]["hook"], pkg[0]["hook"]
