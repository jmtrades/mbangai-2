"""CORRECTIONS C-08 (NEW-47): "Write me 3 Meta ad hooks for my 12-week fat loss programme for dads over 40." got ~20 templated hooks,
the topic cut to "loss programme" and "getting 12-week fat loss programme wrong". Now: the count asked for, the topic as a natural noun
phrase (never "fat" cut off), each hook graded (>= 85) and, when none pass, "nothing was made", charged 0. 50 seeded requests.
CONTROLLED: no network, no AI (the model variants are off)."""
import random

import pytest

from operator_ai import hook_lab as H

TOPICS = ["12-week fat loss programme", "fat loss coaching", "6-week strength plan", "online dental patient funnel", "1:1 money coaching",
          "post-natal fitness programme", "golf swing course", "28-day sugar reset", "marathon training plan", "small business bookkeeping"]
AUDS = ["dads over 40", "busy mums", "new runners", "dentists", "freelancers"]
ASKS = ["Write me {n} Meta ad hooks for my {t} for {a}.", "Give me {n} hooks for {t} aimed at {a}", "I need {n} ad hooks about my {t} for {a}",
        "{n} hooks for my {t} please, it's for {a}"]
NUMW = {3: "three", 5: "five", 10: "ten"}


def seeded(k=50, seed=8):
    rnd = random.Random(seed); out = []
    for _ in range(k):
        n = rnd.choice([1, 2, 3, 4, 5, 6, 10]); nn = NUMW.get(n, str(n)) if rnd.random() < 0.3 else str(n)
        t, a = rnd.choice(TOPICS), rnd.choice(AUDS)
        out.append((rnd.choice(ASKS).format(n=nn, t=t, a=a), n, t, a))
    return out


@pytest.mark.parametrize("ask,n,topic,aud", seeded())
def test_C08_count_topic_and_grade(ask, n, topic, aud):
    assert H.requested_count(ask) == n
    b = H.brief_from({"topic": topic, "audience": aud})
    picked = H.pick(H.hooks(b)["hooks"], b, n)
    assert len(picked) <= n and picked, (ask, len(picked))
    for h in picked:
        assert not H.truncated(h["hook"], topic), h["hook"]
        assert H.grade(h["hook"], b) >= 85, h
    assert "loss programme" not in " ".join(h["hook"] for h in picked if "fat loss programme" not in h["hook"])


def test_C08_short_topic_keeps_the_noun_phrase():
    assert H.short_topic("12-week fat loss programme") == "fat loss programme"
    assert H.truncated("Most dads over 40 struggle with loss programme", "12-week fat loss programme")
    assert not H.truncated("Most dads over 40 struggle with their fat loss programme", "12-week fat loss programme")
    assert H.requested_count("Write me hooks for my programme") is None


def test_C08_chat_tool_returns_the_count_or_charges_nothing(monkeypatch):
    from operator_ai import agent  # noqa: F401  (agent_methodlab registers its tools on agent)
    from operator_ai import agent_methodlab as M

    class T:
        user_text = "Write me 3 Meta ad hooks for my 12-week fat loss programme for dads over 40."
        def __init__(self): self.said = []
        def step(self, *a, **k): pass
        def say(self, s, **k): self.said.append(s)
        def emit(self, *a, **k): pass
    monkeypatch.setattr(M, "_profile", lambda u: {})
    monkeypatch.setattr(M, "_ai_variants", lambda *a, **k: [])
    monkeypatch.setattr(M, "_save", lambda *a, **k: 1)
    t = T(); r = M.t_hooks(t, 1, {}, "qa-test")
    assert r["count"] == 3 and "## 3 hooks" in t.said[-1], t.said
    assert "loss programme" not in t.said[-1].replace("fat loss programme", ""), t.said[-1]
    monkeypatch.setattr(H, "pick", lambda *a, **k: [])
    t = T(); r = M.t_hooks(t, 1, {}, "qa-test")
    assert r["count"] == 0 and "nothing was charged" in t.said[-1]
