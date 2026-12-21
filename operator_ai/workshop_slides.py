"""Rules-only teaching decks built from confirmed creator inputs."""
import re

from . import deck_action, member_context, workshop_activity


def confirmed(user):
    cid = member_context.FOR_CLIENT.get()
    if not cid or not user:
        return {}
    client = member_context._client(member_context._who(user), cid)
    return {k: v for k, v in client.get("facts", {}).items() if k not in client.get("unverified", ())}


def _parts(raw, *, repeat=False):
    seen = set()
    for part in re.split(r"[;•\n]|→|->", str(raw or "")):
        line = " ".join(part.split()).strip(" .")
        if line and (repeat or line.casefold() not in seen):
            seen.add(line.casefold())
            yield line


def workshop(facts, title=""):
    from .full_build import _one_line

    def value(key):
        return _one_line(facts.get(key), 100).rstrip(" .")

    def parts(key):
        return list(_parts(facts.get(key), repeat=key == "mechanism"))

    steps = parts("mechanism")
    audience, offer, result, pain = map(value, ("avatar", "offer", "result", "pain"))
    if not (steps and audience and offer and result and pain):
        return None
    questions = parts("objections")
    contents = parts("deliverables")
    slides = []

    def add(beat, head, body, note):
        slides.append(dict(beat=beat, headline=head[:1].upper() + head[1:], body=body, notes=note))

    # Choose a run of show from what can be taught. Never invent a case study,
    # testimonial, price or booking path to fill a missing field.
    lab = len(steps) >= 3
    clinic = not lab and bool(questions)
    activities = [workshop_activity.exercise(step) for step in steps] if lab else []
    first = activities[0] if activities else None
    title = title or (result if lab else questions[0] if clinic else pain)
    title = title[:1].upper() + title[1:]
    add("Live workshop" if lab else "Open clinic" if clinic else "Field study", title,
        [audience, offer], "Ask the room to bring one example from their own work.")
    if clinic:
        if len(questions) == 1:
            add("Opening poll", "How would you answer this today?",
                ["I could show someone.", "I need to see it first."],
                f"Read the question aloud. {questions[0]} Ask for a show of hands and revisit the vote after the demonstration.")
        else:
            add("Opening poll", "What made you hesitate?", questions, "Let the room pick the first question. Save the others for the close.")
    elif first:
        add("Starting point", pain, [first.title], f"Take an example from {audience}. {first.revisit}")
    else:
        add("Starting point", pain if lab else "Where do you notice it first?",
            ["Recall the last time it happened.", "What did you try next?"], f"Take one example from {audience}. Keep their wording.")
    if first:
        add("Goal", f"One task for {audience}", [result, *contents[:1]], "Show what the room will make or examine.")
        add("Diagnosis", first.check, [*questions[:2], pain], first.revisit)
    else:
        add("Goal", "What would you like to see change?" if lab else result,
            [result if lab else "What would count as progress in your example?"], "Describe an observable change without promising a result.")
        add("Diagnosis", "Where did you lose the sequence?" if lab else "What gets in the way?" if clinic else "What else changed?", [pain, "Which part can you test today?"], "Ask for a specific moment when this becomes a problem.")
    if lab:
        add("Walkthrough", f"How {offer} works", [f"Step {i}. {t}" for i, t in enumerate(steps, 1)],
            "Run through the sequence once before pausing for practice.")
        for i, step in enumerate(steps, 1):
            activity = activities[i - 1]
            if activity and activity not in activities[:i - 1]:
                prompts = list(activity.prompts)
                note = f"{activity.check} {activity.revisit}"
            elif i == 1:
                prompts = [f"Start with {contents[0]}." if contents else pain, "What would you need to repeat this step?"]
                note = f"Demonstrate the setup. Ask someone to point out where this can happen. {pain}"
            elif i == len(steps):
                prompts = [result, "What changed from your first attempt?"]
                note = f"Ask for an observation that supports or challenges the goal. {result}"
            else:
                prompts = [f"From step {i - 1} — {steps[i - 2]}", "What has to stay the same?" if i == 2 else
                           "What would change if you skipped this step?" if i == 3 else "What can you check before continuing?"]
                note = f"Show how this step sets up the next one. {steps[i]}"
            add(f"Practice {i}", step, prompts, note)
            if i == 1:
                add("Checkpoint", "Where could this go wrong?", [pain, first.revisit if first else "What can you check before moving on?"],
                    f"Invite a volunteer to check the setup before the next action. {steps[i]}")
            elif i == len(steps) - 1:
                add("Prediction", activities[-1].title if activities[-1] else "What do you expect to see?", [result, "Write down one sign you could look for."],
                    f"Collect predictions before you demonstrate the last step. {steps[-1]}")
        add("Rehearsal", "Rebuild the sequence from memory", ["Where did you start?", "Which step changed the outcome?"],
            f"Give the room a quiet minute. Then reveal the order. {' → '.join(steps)}")
    elif clinic:
        add("Evidence", "What would answer the question?", [questions[0], "What could you observe or measure?"],
            f"Ask which evidence would settle the question. Keep the initial observation separate. {pain}")
        add("Demonstration", steps[0], steps[1:] or ["Which part answers your original question?"], "Show the method from the audience's point of view.")
        add("Hot seat", questions[1] if len(questions) > 1 else "Where would you need help?",
            [pain, "Which detail would you check first?"], f"Test one explanation against the example. {steps[0]}")
        add("Reality check", "What did the demonstration settle?", [questions[0], "What still needs testing?"], "Revisit the opening poll.")
        add("Your situation", "What changes in your own setup?", [pain, "Which materials or conditions are different for you?"],
            "Ask for one constraint you did not cover.")
        add("Decision", "Can you try it with what you have?", ["What you already have", "What you would need", "Who could help you check it"],
            "Invite participants to make a short inventory.")
        add("First attempt", "Choose one question to take away", questions, "Tie that question to the next attempt.")
    else:
        add("Demonstration", steps[0], steps[1:] or ["Watch for the first visible difference."], f"Demonstrate how this addresses {pain}.")
        add("Prediction", "What do you expect to change?", ["Write down your prediction.", "Pick one detail you can check."],
            "Take two predictions from the room before revealing the example.")
        add("Experiment", "Change one thing", [f"Before: {pain}", "After: What changed when you tried this?"],
            "Keep the starting conditions the same. Describe what actually happened, even if nothing changed.")
        add("Observation", "Did the result surprise you?", ["Your prediction", "What you saw", "What you still need to check"],
            "Invite two observations. Separate what people noticed from their explanations.")
        add("Second pass", "Try it with your own example", steps, "Give the audience time to try the method.")
        add("Debrief", "What would you keep?", ["One part to repeat", "One part to change"], "Compare the two attempts.")
        add("Field notes", "Leave a record you can use", ["Starting conditions", "What you changed", "What you observed"],
            "Read back the room's example using their words.")
    add("Troubleshooting", "What if the problem comes back?", [pain, "Where would you restart?"], f"Return to the first action. {steps[0]}")
    add("Reflection", "How close did you get?", [result], "Ask for one observation that supports their answer.")
    add("Takeaway", "Your next practice session", steps, "Have each participant choose one thing to repeat independently.")
    invitation = f"Inside {offer}" if lab else "Bring your question to the workshop" if clinic else "Take the experiment further"
    invitation_body = [*contents[:1], steps[-1]] if lab else [offer, steps[-1]]
    add("Invitation", invitation, invitation_body, "Explain the difference between independent practice and the offer.")
    add("Who it suits", audience, [pain, result], "Describe who could benefit and where the limits are.")
    if contents:
        add("Included", offer, contents, "Show one real item from the offer. Only describe what is included.")
    else:
        add("Fit check", "What help would be useful?", steps, "Identify the stage they want help with. Confirm the scope before inviting them to join.")
    discussion = questions or [contents[0] if contents else steps[0], "What would you like to see in more detail?"]
    add("Discussion", "What would you ask before joining?", discussion,
        "Answer using confirmed terms. Flag anything that still needs checking.")
    add("Decision", "Where will you start?" if lab else "Which question matters most?" if clinic else "What will you test next?", questions[:1] or [steps[0]], "Give the room time to decide if they want help.")
    action, target = deck_action.invitation(facts, f"Ask about {offer}")
    add("Next step", _one_line(action, 100), [offer] if target or facts.get("funnel") else [result], "Share the real sign-up details once and pause.")
    return title, slides


def apply_to_event(plan, facts):
    """Adapt the teaching beats in place. Preserve segment timing, permissions,
    the registration sequence and whether the event has staffed Q&A."""
    from .webinar_system import _ok
    from .full_build import _one_line

    def usable(key):
        val = _one_line(facts.get(key), 135)
        if plan["variant"] != "live" and re.search(r"\blive\b", val, re.I):
            return ""
        return val if val and _ok(val, 135) else ""

    def parts(key):
        lines = list(_parts(facts.get(key), repeat=key == "mechanism"))
        # Validate each step in full. An incomplete process can change the instruction.
        if any(not _ok(x, 135) or (plan["variant"] != "live" and re.search(r"\blive\b", x, re.I)) for x in lines):
            return []
        return lines

    method, pain, goal = parts("mechanism"), usable("pain"), usable("result")
    if not (method and pain and goal):
        return
    questions, contents, action = parts("objections"), parts("deliverables"), usable("funnel")
    plan["hook"] = pain
    plan["promise"] = f"Your goal for this session — {goal}"
    plan["slides"][0]["bullets"][0] = plan["promise"]
    if action:
        plan["cta"] = action
    lessons = [s for s in plan["slides"] if s["segment"] in ("content", "content2")]
    if not lessons:
        return
    if len(method) >= len(lessons):
        # Keep the course timing while sharing all steps across the teaching slots.
        teaching = []
        for i in range(len(lessons)):
            start = i * len(method) // len(lessons)
            end = (i + 1) * len(method) // len(lessons)
            prompt = goal if end == len(method) else "Try it on your own example."
            teaching.append((method[start], [*([pain] if not i else []), *method[start + 1:end], prompt]))
    elif len(lessons) == 2:
        teaching = [(pain, ["What have you already tried?"]), (method[0], [goal])]
    else:
        teaching = [(pain, ["Where do you notice this first?", "What have you already tried?"]),
                    ("The demonstration", method), (goal, ["What changed?", "What would you repeat?"])]
    for slide, (head, body) in zip(lessons, teaching):
        slide.update(title=head, bullets=body, notes=f"Show this part using one example from the room. Relate it to the problem — {pain}")
    if len(lessons) == 3:
        plan["shifts"] = [f"Shift {i}: {s['title']}" for i, s in enumerate(lessons, 1)]
    for slide in plan["slides"]:
        segment = slide["segment"]
        if segment == "beliefs" and questions:
            slide.update(title="Questions to consider", bullets=questions, notes="Address the audience’s questions using a real example.")
        if segment == "offer" and contents:
            if slide["title"] == "Everything you get":
                slide["bullets"] = contents
            elif plan["template"] == "warm":
                slide["bullets"] = contents + slide["bullets"][1:]
        if segment == "close" and action:
            slide.update(title=action, bullets=[plan["offer"]], notes=f"Demonstrate this one action. {action}")
        elif segment == "pitch3" and action:
            slide["bullets"][-1] = action
