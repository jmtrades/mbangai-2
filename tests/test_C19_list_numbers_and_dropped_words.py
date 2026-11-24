"""CORRECTIONS C-19 (NEW-54): a guard that removes a claim left "1. ... / 3. ... / 4." and "busy dads 30-45 who want to and get
strong". The removal stays; the text around it is repaired: ordered lists renumbered, empty joints closed. CONTROLLED: no AI."""
from operator_ai import completeness as C, output_guard as OG


def test_C19_renumbers_a_list_with_a_gap():
    md = "Cost per call:\n\n1. Track every booked call.\n3. Divide spend by calls.\n4. Compare weekly.\n"
    out = C.repair(md)
    assert "1. Track" in out and "2. Divide" in out and "3. Compare" in out and "4." not in out, out


def test_C19_leaves_deliberate_numbering_alone():
    for md in ("Step 3. Do this.\n", "3. Third only\n4. Fourth\n", "1. a\n2. b\n3. c\n", "```\n1. x\n3. y\n```\n"):
        assert C.repair(md) == md, md


def test_C19_closes_dropped_word_joints():
    assert C.repair("For busy dads 30-45 who want to and get strong.") == "For busy dads 30-45 who want to get strong."
    assert C.repair("Coaches who want and and grow.") == "Coaches who want and grow."
    assert C.repair("Offer clarity , then proof .") == "Offer clarity, then proof."


def test_C19_guard_output_is_repaired():
    out = OG.guard("1. Book calls.\n3. Follow up.\n", None, "")[0]
    assert "2. Follow up." in out, out


def test_C19_streamed_list_is_renumbered(monkeypatch):
    from operator_ai import agent, llm
    ans = "Here is how:\n\n1. Track every call.\n3. Divide spend by calls.\n4. Compare weekly.\n\nThen:\n\n3. A separate note.\n"
    monkeypatch.setattr(llm, "stream", lambda *a, **k: iter([ans[i:i + 5] for i in range(0, len(ans), 5)]))
    monkeypatch.setattr(agent.time, "sleep", lambda *_: None)

    class T:
        text = ""; user_text = "how do I work out cost per call?"
        def emit(self, ev, save=True):
            if ev.get("t") == "delta": self.text += ev["text"]
        def persist(self): pass
        def constraints(self): return []
    t = T(); agent.Turn.stream(t, "sys", "q", "fallback")
    assert "1. Track" in t.text and "2. Divide" in t.text and "3. Compare" in t.text and "3. A separate note" in t.text, t.text
