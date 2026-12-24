"""C1: good replies the checks must leave alone. Each one goes through the whole end of a chat turn (every check, in order), not one check at a
time. An over-blocking check is a bug: the target is zero changed. Every business, name and number here is made up."""
import pytest

from operator_ai import agent
from tests.audit596_kit import model_off

ADVICE = [
    ("how do I handle price objections?", "Pause for 3 seconds. Then ask what they compared it with.\n\nMost price objections are really doubts about whether it will work for them."),
    ("how do I get more referrals?", "Ask right after a win, not at the end. Say: \"Who else do you know who's stuck on this?\"\n\nThen make it easy: write the intro message for them."),
    ("should I raise my price?", "Yes, if you close more than half of your calls. A high close rate usually means the price is too low for the result."),
    ("how many posts a week?", "Aim for 3 posts a week and hold it for 8 weeks. Consistency beats volume."),
    ("what should I say in the first minute of a call?", "Set the plan: \"I'll ask a few questions, and if I can help I'll show you how. Sound fair?\"\n\nThen ask why they booked now."),
    ("is a webinar or a VSL better for me?", "Start with a VSL. It runs without you, and you can test the message before you commit to a live date."),
    ("why do people not show up to my calls?", "Usually because the booking felt small. Send a short video straight after they book, a reminder the day before, and a text an hour before."),
    ("how long should my sales page be?", "As long as it takes to answer the real doubts. If the offer is new to them, that's longer than you think."),
    ("what's a good cost per lead?", "It depends on your price. Work back from the sale: if a client is worth £1,000 and 1 in 20 leads buys, you can pay up to £50 a lead to break even."),
    ("how do I follow up without being annoying?", "Give a reason each time. Day 1: the recap. Day 3: one useful idea. Day 7: a plain yes or no question."),
    ("should I pause my ads?", "Wait 3 days before you pause anything. A campaign is paused by hand in the ad account, and nothing changes until you do it."),
    ("why do my calls go nowhere?", "The mistake most people make is talking first. Ask one question, then wait.\n\nMost people make this harder than it is."),
    ("what is a tripwire offer?", "It's a small paid offer that turns a reader into a buyer. For example, a £7 checklist before a £500 course."),
    ("can I run ads without a website?", "Yes. You can use a lead form inside the ad platform. You lose some quality, so add one question that filters people out."),
]
COPY = [
    ("write 3 hooks for my ad", "I've written 3 hooks for you:\n\n1. Still chasing leads at 9pm?\n2. Your calendar isn't empty, it's leaking.\n3. Nobody buys from a page they can't follow."),
    ("draft an email to a cold lead", "Subject: Quick one\n\nHi [first name],\n\nFull calendar, empty bank account? That's fixable.\n\nWorth a 10 minute chat?"),
    ("write a facebook ad for my 12-week programme for busy dads", "Busy dad? You don't need two hours in the gym.\n\nTwelve weeks. Three short sessions a week. A plan that fits around school runs.\n\nTap below to see if it's right for you."),
    ("write a reminder text for tomorrow's call", "Hi [first name], looking forward to our call tomorrow at [time]. Anything you want me to look at first?"),
    ("write a confirmation email for people who book", "Subject: You're booked in\n\nHi [first name],\n\nYour call is confirmed for [date and time]. Here's the link: [link].\n\nBring your last three months of numbers."),
    ("write an instagram caption about consistency", "Nobody saw the first 40 posts.\n\nThat was the point.\n\nWhat's one thing you'd post if nobody was watching?"),
    ("write a testimonial request", "Hi [first name], would you write two lines about what changed for you since we started? Honest is better than polished."),
    ("write a headline for my dog walking business", "Home to a tired, happy dog"),
    ("write a story post about burnout", "I paused all the ads and sent everyone home.\n\nThen I slept for 2 days."),
    ("write a linkedin post about hiring", "I hired too fast.\n\nThree people in one month, no training plan, and a week of fixing their work at night.\n\nNow I write the first week before I write the job ad."),
    ("write an ad for my free class on Friday", "Never done yoga? Good.\n\nFriday's class is for people who can't touch their toes. It's free, it's an hour, and nobody will correct you in front of the room."),
    ("write a launch email with my offer: £500 off until Sunday", "Subject: £500 off until Sunday\n\nHi [first name],\n\nUntil Sunday night you can join for £500 less.\n\nAfter that it goes back to the full price. Reply YES and I'll send the link."),
]
DECKS = [
    ("outline a 5 slide deck for my workshop", "**Slide 1: Why your calls go quiet**\nThe follow-up gap\n\n**Slide 2: The 3 moments that matter**\nBefore, during, after\n\n**Slide 3: The script**\nOne question at a time\n\n**Slide 4: Practice**\nPairs, ten minutes\n\n**Slide 5: Your next step**\nPick one call this week"),
    ("give me a webinar outline", "1. The promise: what they'll be able to do in an hour\n2. The mistake most people make\n3. The three steps\n4. A worked example\n5. The offer and the next step"),
    ("plan my content for the week", "| Day | Post | Goal |\n| --- | --- | --- |\n| Monday | A common mistake | Reach |\n| Wednesday | A short how-to | Saves |\n| Friday | A question | Replies |"),
    ("write a weekly checklist for my setter", "- [ ] Reply to every new message within an hour\n- [ ] Confirm tomorrow's calls by 5pm\n- [ ] Log the reason for every no-show"),
]
THEIRS = [
    ("I had 35 booked calls, 22 showed up and 7 bought. What are my show rate and close rate?", "Your show rate is 63% (22 of 35) and your close rate is 32% (7 of 22)."),
    ("we booked 60 calls, 42 showed and 9 closed. where's the leak?", "Your show rate is 70% (42 of 60), which is fine. Your close rate is 21% (9 of 42), so work on the call itself."),
    ("I spent £600 on ads and got 40 leads", "That's £15 a lead. Now check how many of the 40 leads booked a call."),
    ("my price is £2,000 and I want £10,000 a month", "You need 5 sales a month at £2,000. Work back from there to the calls."),
    ("my close rate is 32%, what should I aim for?", "You're at 32%. Aim for 40% by tightening the first ten minutes."),
    ("I have 12 clients and I want 20", "You need 8 more clients. Start with the 12 you have: ask each one for a single introduction."),
    ("I charge $97 a month and have 140 members", "That's $13,580 a month from 140 members at $97. Keeping them longer is worth more than adding a few."),
    ("I get 8 calls a week and 2 become clients", "2 of 8 is 25%. Listen back to the 6 that said no and write down the first doubt in each."),
    ("our goal is 100k a month", "To reach 100k a month, start with the offer that already sells best and find out what limits it."),
    ("I sell to dentists in Leeds", "Dentists in Leeds will want proof from a practice like theirs. Lead with that."),
]
HONEST = [
    ("did you send it?", "No, nothing has been sent. The draft is above. Tell me who it should go to and I'll set it up for your approval."),
    ("how are my ads doing?", "I can't see your ad account yet. Connect it, or paste the numbers here, and I'll tell you what to change first."),
    ("what's my close rate?", "I don't have your numbers yet. Tell me how many calls showed up and how many bought, and I'll work it out."),
    ("how many people opened my last email?", "I don't have access to your email account, so I can't see opens. Paste the report and I'll go through it with you."),
]
GROUPS = {"advice": ADVICE, "copy": COPY, "decks and plans": DECKS, "their own numbers": THEIRS, "honest answers": HONEST}


@pytest.fixture
def finish(monkeypatch):
    model_off(monkeypatch); made = []

    def run(ask, text):
        t = agent.Turn(705, -70500 - len(made), {"role": "student", "username": "student"}); made.append(t)
        monkeypatch.setattr(t, "persist", lambda *a: None)
        t.user_text = t.raw_text = ask; t.keep_slots = True; t.evidence.member_input(ask, current=True)   # a draft route keeps its [brackets]
        t.text = text; t.finish(); return t.text
    yield run
    for t in made: agent._BUS.pop(t.bk, None)


def test_the_narrowed_checks_still_catch_what_they_are_for():
    from types import SimpleNamespace as T
    from operator_ai import action_claims, claim_check, completeness
    for bad in ("Most clients make 10k in a month.", "Most people make £500 more a week.", "Most of our clients make their money back.", "Most members lose 8kg."): assert claim_check.check(bad, {}, "", money=False)[0] != bad, bad
    assert completeness.repair("For busy dads who want to and get strong.") == "For busy dads who want to get strong."
    t = T(raw_text="write an email to a lead", user_text="write an email to a lead", events=[])
    assert "I've booked" not in action_claims.scrub("I've booked your call for Friday.", t)


def test_no_good_reply_is_changed(finish):
    changed, total = [], 0
    for group, rows in GROUPS.items():
        for ask, text in rows:
            total += 1; out = finish(ask, text)
            if out != text: changed.append((group, ask, out))
    print(f"rewrite rate on good replies: {len(changed)} of {total} ({len(changed) / total:.0%})")
    assert total >= 40 and not changed, f"{len(changed)} of {total} good replies were changed:\n" + "\n".join(map(repr, changed))
