"""Webinar chain, delivery half (SPEC_MBANG_v2.md §6 row 7; parity matrix §12 P1). Three more steps after replay + follow-up:
  7. Ad angles + creative brief  (client asset: the student's own ads; built PAUSED, nothing launched)
  8. Sales follow-up              (booked-call show-up + post-call + quiet-lead rescue; goes to the student's prospects -> outreach rules)
  9. Outbound openers             (cold/warm first messages + value follow-ups; outreach rules: no link, no price, one ask)
Zero AI: templates whose structure comes from the owner's material (course rulebook, signed Show Rate guide, Direct Response Ad
Creation SOP, Cuban Link SOP). Every rule citation is resolved to file + line by critique.resolve() and tested."""
import re
from .critique import cite, COMMON, SELFISH, LINK, _has, RUBRICS

RB = "Programme rulebook (course)"; SR = "Show Rate & Connection Rate guide (signed)"; DR = "Direct Response Ad Creation SOP (library)"
CL = "Cuban Link Method SOP"; CVP = "Perfect Cold Video Pitch (signed)"

def c(file, quote, title): return {"file": file, "line": 0, "quote": quote, "title": title}

def ad_angles_creative(d):
    s = d["steps"]
    angles = [
        ("Pain-led", f"Still {d['pain'].split(' or ')[0]}? There's a plan built around a working week.",
         f"Most {d['avatar']} try harder, not smarter. The {d['mechanism']} is {s[0]}, {s[1]} and {s[2]}."),
        ("Mechanism-led", f"The 3-part {d['mechanism']} for {d['avatar']}.",
         f"Three parts, one working week: {s[0]}, {s[1]}, {s[2]}. The free workshop walks through all three."),
        ("Identity-led", f"For {d['avatar']} who want to {d['emotional'].replace('feel ', 'feel ')}.",
         f"{d['host']} coaches {d['avatar']} only. The workshop shows the exact week-one plan."),
    ]
    L = [f"AD ANGLES + CREATIVE BRIEF ({d['brand']} workshop). Drafts only: ads are built PAUSED and nothing is launched or spent.",
         f"Traffic plan: cold traffic goes to the free workshop first; registrants and engagers are retargeted with the call-booking funnel.",
         "One distinctive message repeated across every ad: the workshop gives you the week-one plan.", ""]
    for i, (name, hook, reason) in enumerate(angles, 1):
        L += [f"## Angle {i}: {name}",
              f"Script (hook -> reasons -> CTA):",
              f"  Hook (first 3-5 s, on-screen text): {hook}",
              f"  Reasons: {reason} Real student results appear only with written permission.",
              f"  CTA: Save your seat for the free workshop on {d['date']}.",
              f"Shot list: 1) {d['host']} to camera, close-up, hook as on-screen text; 2) screen of the week-one plan; 3) {d['host']} at a desk, 10-second routine; 4) end card with the workshop date.",
              f"UGC prompt (for a real client who has agreed to film): film on your phone, say in your own words what changed in your week, no scripted numbers.",
              ""]
    L += ["Ad set loading: about 10 images/videos, 5 headlines and 5 primary texts per ad set, key message in the first two sentences.",
          "Headlines (5): " + " | ".join([f"Free workshop for {d['avatar']}", f"The {d['mechanism']}", "Week-one plan, live", f"{d['date']}, {d['time']}", "Save your seat"]),
          "Primary texts (5): one per angle above, plus a short reminder version and a question version.",
          "Testing: split-test until the data decides; simple phone-shot ads often beat polished ones. Watch cost per registration for 72 hours before changing anything.",
          "Retargeting: registrants who don't book see a short video and a static reminder pointing to the booked call."]
    body = "\n".join(L)
    cites = [c("course/rulebook.md", "Put cold traffic into a webinar first, then retarget registrants and engagers with a call-booking funnel.", RB),
             c("course/rulebook.md", "Structure ad scripts as a problem-led hook, a relatable story with reasons, then a CTA.", RB),
             c("course/rulebook.md", "Load ads with about 10 images/videos, 5 headlines and 5 primary texts, putting the key message in the first two sentences.", RB),
             c("course/rulebook.md", "Pick one distinctive message or angle and repeat it consistently.", RB),
             c("course/rulebook.md", "Split-test until the data decides; simple ads often beat polished ones.", RB),
             c("course/rulebook.md", "Apply the 72-hour rule: if cost per result keeps rising over 72 hours, start the ad-fatigue protocol at once.", RB),
             c("sops/direct_response_ad_creation.txt", "The Basic Ad Flow: Hook → Reasons → CTA", DR)]
    if d.get("voice_outline"):   # the student's voice note -> Canva-ready deck brief (text only; nothing created in Canva)
        from . import voice_deck
        body += "\n\n" + voice_deck.canva_brief(d["voice_outline"], d.get("brand", "the programme"))
    return body, cites, "AI would write 10-20 hook variants in the avatar's own words and pick by the rubric; templates give three angles and leave the filming to the host."

def sales_followup(d):
    body = f"""SALES FOLLOW-UP ({d['brand']}). Drafts only, nothing is sent. Goes to the student's own leads, so outreach rules apply (no amounts, one ask, value first).
## A. Booked a strategy call (from the workshop)
1. Text, straight after booking: Hi, it's {d['host']}. Saw you booked a time, looking forward to it. Reply YES so I know this number reaches you.
2. Selfie video text, same day (20 seconds, by first name): what we'll cover on the call and the one thing to have ready.
3. Email, day before: a short breakdown video on the week-one plan, so the call starts from their situation, not from zero.
4. Text, 2 hours before: Still good for today? Here's the call link.
## B. After the call, no decision yet
5. Day 1: one useful idea from the call written up for them (their plan, their numbers), no nudge.
6. Day 3: a 2-minute video answering the main question they raised on the call.
7. Day 7: a short checklist for their first week, and: want me to hold a spot on the next intake?
## C. Quiet leads (no-shows, "let me think", unanswered questions): lead rescue
For each quiet lead: best guess at why they went quiet (from the notes), one angle, a text under 300 characters and an email under 120 words, ranked by who to contact first (most recent engaged first). Every draft is labelled DRAFT and waits for approval.
Example (no-show): Text: Missed you earlier, no stress. Want a 2-minute video on the week-one plan for your schedule?
"""
    cites = [c("sops/show_rate_sales_guide.txt", "Selfie Videos:", SR),
             c("sops/show_rate_sales_guide.txt", "Quick personable video texts work well too for getting the response rate higher and increasing the show rate.", SR),
             c("sops/show_rate_sales_guide.txt", "Always go by the golden rule of earning the call with value first", SR),
             c("course/rulebook.md", "Make every follow-up add value (an asset, an idea, a relevant insight), never a bare 'just checking in'.", RB)]
    return body, cites, "AI would write each quiet lead's text and email from their own notes and call transcript; the template gives the cadence and one example per case."

def outbound_openers(d):
    body = f"""OUTBOUND OPENERS ({d['brand']}). Drafts only, nothing is sent. Warm list first, then cold. No link and no amounts in a first message; one ask.
Before each message: write one line on how this differs from the spam they already get.
## Warm (past clients, friends of clients, people who engaged with the workshop)
1. Hey, saw your post about the early-morning training slot. Still doing that? I put together a 3-part week plan for people with desk jobs and thought of you.
2. Hey, you came to one of my live sessions last spring. I've turned the Q&A into a short week-one plan. Want it?
## Cold (people whose own content shows the problem)
3. Your reel about eating at your desk made me laugh, that was me 8 years ago. I made a short breakdown of how I fixed lunch on workdays. Want me to send it?
4. Noticed you post your Sunday meal prep. One small tweak would save you the Wednesday slump. Want the idea?
## Value follow-ups (every 3-4 days, no call ask)
5. Made you a 1-minute video on the plate method for a 9-to-5. Want the link?
6. Found a simple 40-minute training split that fits your schedule. Happy to share it.
Micro-yes before any link: only after they say yes, send the resource, then ask if a short chat about their plan would help.
## Personal video pitch (after a yes to "want the breakdown?")
Build it as a cold pitch artifact (cold_pitch.build): open on their own page, one strategy, the process to leads and revenue, your own verified proof only, then ask for a short call. Say what you actually reviewed; anything you could not open is named as not reviewed, never described as watched. Record it yourself (no synthetic presenter). 5-15 minutes.
"""
    cites = [c("course/rulebook.md", "Open DMs with a human, creative, contextual line that refers to something specific from their content.", RB),
             c("sops/cold_video_pitch.txt", "I like to pitch people on a strategy", CVP),
             c("course/rulebook.md", "Exhaust warm contacts and connections before starting straight cold outreach.", RB),
             c("course/rulebook.md", "Before each cold message, define how it differs from the spam they already get.", RB),
             c("sops/show_rate_sales_guide.txt", "Always go by the golden rule of earning the call with value first", SR)]
    return body, cites, "AI would research each prospect's real posts and write a unique line 1 per person; templates give the pattern and example lines only."

_NUM = re.compile(r"^\s*\d+\.\s+(.*)$", re.M)
def _openers(t): return [m.group(1) for m in _NUM.finditer(t)]

RUBRICS.update({
 "ad_creative_brief": {"label": "Ad angles + creative brief", "prospect": False, "client_asset": True, "rules": [
   ("flow", "Every angle has hook -> reasons -> CTA", 25, lambda t: t.lower().count("hook (") >= 3 and t.lower().count("reasons:") >= 3 and t.count("CTA:") >= 3,
    cite("course/rulebook.md", 0, "Structure ad scripts as a problem-led hook, a relatable story with reasons, then a CTA.", RB), "Give each angle a hook, reasons and a CTA."),
   ("cold_to_webinar", "Cold traffic to the workshop first, retarget to the booked call", 15, _has(r"cold traffic"), cite("course/rulebook.md", 0, "Put cold traffic into a webinar first, then retarget registrants and engagers with a call-booking funnel.", RB), "Send cold traffic to the workshop; retarget to the call."),
   ("loading", "Ad set loading: ~10 creatives, 5 headlines, 5 primary texts", 15, _has(r"10 images/videos"), cite("course/rulebook.md", 0, "Load ads with about 10 images/videos, 5 headlines and 5 primary texts, putting the key message in the first two sentences.", RB), "Load the ad set fully."),
   ("shot_list", "A shot list per angle", 15, lambda t: t.lower().count("shot list") >= 3, cite("course/rulebook.md", 0, "Make personal-brand content human and close-up rather than distant and transactional.", RB), "Add a shot list for each angle."),
   ("paused", "Built paused, nothing launched", 15, _has(r"\bpaused\b"), {"file": None, "line": None, "quote": None, "title": "house rule (ours, not from his SOPs)"}, "Say the ads are built paused."),
   ("real_proof", "Proof only with permission (no invented results)", 15, _has(r"with (?:written )?permission"), cite("sops/mastering_vsls.txt", 83, "Include real testimonials that are believable and relatable", "Mastering VSLs (signed)"), "Use only real, permission-based proof."),
 ] + COMMON},
 "sales_followup": {"label": "Sales follow-up (booked, post-call, quiet leads)", "prospect": True, "rules": [
   ("not_selfish", "No selfish follow-ups", 25, lambda t: not any(re.search(p, t, re.I) for p in SELFISH), cite("sops/show_rate_sales_guide.txt", 351, "Following up", SR), "Make each message useful."),
   ("selfie", "Selfie video text before the call", 20, _has(r"selfie video"), cite("sops/show_rate_sales_guide.txt", 0, "Selfie Videos:", SR), "Add a selfie video text."),
   ("value_first", "Value before the ask", 20, _has(r"breakdown|checklist|idea|video"), cite("sops/show_rate_sales_guide.txt", 357, "Always go by the golden rule of earning the call with value first", SR), "Lead with value."),
   ("rescue", "Quiet leads get a reason, an angle, and ranked drafts", 20, _has(r"rank"), {"file": None, "line": None, "quote": None, "title": "house rule (ours, not from his SOPs)"}, "Add the quiet-lead rescue step."),
   ("short_text", "Texts under 300 characters", 15, lambda t: all(len(x) <= 300 for x in re.findall(r"Text[^:]*:\s*(.+)", t)), {"file": None, "line": None, "quote": None, "title": "house rule (ours, not from his SOPs)"}, "Shorten the texts."),
 ] + COMMON},
 "outbound_openers": {"label": "Outbound openers + value follow-ups", "prospect": True, "rules": [
   ("no_link", "No link in any opener", 20, lambda t: not LINK.search(t), {"file": None, "line": None, "quote": None, "title": "house rule (ours, not from his SOPs)"}, "Remove links from first messages."),
   ("contextual", "Each cold opener refers to something specific from their content", 20, lambda t: sum(bool(re.search(r"\byour (?:post|reel|video|story|content)\b|\bsaw your\b|\bnoticed you\b", o, re.I)) for o in _openers(t)[:4]) >= 3,
    cite("course/rulebook.md", 0, "Open DMs with a human, creative, contextual line that refers to something specific from their content.", RB), "Open on something specific they posted."),
   ("warm_first", "Warm list before cold", 15, lambda t: t.lower().find("## warm") != -1 and t.lower().find("## warm") < t.lower().find("## cold"),
    cite("course/rulebook.md", 0, "Exhaust warm contacts and connections before starting straight cold outreach.", RB), "Start with the warm list."),
   ("one_ask", "One ask per message", 15, lambda t: all(o.count("?") <= 1 for o in _openers(t)), cite("sops/show_rate_sales_guide.txt", 436, "I’ll send the link to my calendar then, ok?", SR), "One question per message."),
   ("not_selfish", "No call request in openers", 15, lambda t: not any(re.search(p, t, re.I) for p in SELFISH), cite("sops/show_rate_sales_guide.txt", 352, "Want to jump on a quick call together?", SR), "No call ask in a first message."),
   ("short", "Openers 45 words or fewer", 15, lambda t: all(len(o.split()) <= 45 for o in _openers(t)), {"file": None, "line": None, "quote": None, "title": "house rule (ours, not from his SOPs)"}, "Cut each opener."),
 ] + COMMON},
})

# (key, label, critique kind, builder, evidence queries, queue flags)
STEPS = [("ad_creative", "Ad angles + creative brief", "ad_creative_brief", ad_angles_creative, ["ad creative hook reasons cta", "webinar ads retargeting registrants"], {"client_asset": True, "prospect_facing": False}),
         ("sales_followup", "Sales follow-up", "sales_followup", sales_followup, ["value driven follow up selfie video", "no show follow up booked call"], {"client_asset": False, "prospect_facing": True}),
         ("outbound_openers", "Outbound openers", "outbound_openers", outbound_openers, ["dm opener contextual line", "cold outreach warm list first"], {"client_asset": False, "prospect_facing": True, "opener": False})]   # opener-format rule is Junior's own offer, not for students
