"""IDEATION role: campaign / offer / angle / hook ideas from the course material + the member's own profile and memory, ranked with reasoning."""
from __future__ import annotations
from . import core

def ideas(request, user, n=8):
    f = core.facts(user["username"]); mem = core.memory_lines(user["username"])
    ev = core.ground(request, ["offer ideas angles campaign", "lead magnet", "hooks angles"])
    base = [
        ("Offer", f"Done-with-you 30-day sprint: {f['promise']}", 5, 4, 3, "Short commitment lowers risk; maps to a clear promise"),
        ("Lead magnet", f"'{f['niche'].title()} scorecard' quiz -> personalised plan", 4, 5, 4, "Quizzes segment leads and feed the setter's qualifying questions"),
        ("Campaign", "Webinar -> call funnel with 3 reminder emails", 5, 3, 3, "Teaches before selling; course playbook favours education-first"),
        ("Angle", f"Contrarian: 'more leads won't fix it, follow-up will'", 4, 5, 5, "Cheap to test as hooks; challenges a belief the avatar holds"),
        ("Hook set", "5 pain hooks from member's own words (DMs/calls)", 4, 5, 5, "Voice-of-customer copy usually beats invented phrasing"),
        ("Campaign", "Retarget video viewers with a 3-step process ad", 3, 5, 4, "Warm traffic, low CPM; needs pixel + video views"),
        ("Offer", f"Paid diagnostic call that credits towards {f['offer']}", 4, 3, 4, "Filters tyre-kickers; covers setter cost"),
        ("Content", "Weekly 'teardown' post of a public ad in the niche", 3, 4, 5, "Authority builder; feeds organic + retargeting pools"),
    ]
    if mem:
        base.append(("From your memory", f"Build around what you told me: {mem[0][:90]}", 5, 4, 4, "Uses your saved goals/preferences"))
    scored = sorted(base, key=lambda x: -(x[2] * 0.45 + x[3] * 0.35 + x[4] * 0.2))[:n]
    rows = [(i + 1, t, idea, imp, conf, ease, round(imp * 0.45 + conf * 0.35 + ease * 0.2, 2), why) for i, (t, idea, imp, conf, ease, why) in enumerate(scored)]
    md = (f"# Ranked ideas for {f['offer']} ({f['niche']})\n\nScored ICE-style: impact 45%, confidence 35%, ease 20%.\n\n" +
          core.table(rows, ["#", "Type", "Idea", "Impact", "Confidence", "Ease", "Score", "Why"]) +
          "\n\n**Next step:** say 'copywriter: write ads for idea 1' or 'media buyer: plan a campaign for idea 1'.")
    return md, ev, rows
