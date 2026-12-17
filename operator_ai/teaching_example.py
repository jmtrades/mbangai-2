"""Offline editorial planning. Examples are exercises, never attributed customer stories.

Use the work a buyer would actually do to choose a scene. A full profile supplies the
subject. A partial profile keeps the existing intake prompts and evidence requirements.
"""
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class Lesson:
    title: str
    opening: str
    bring: str
    question: str
    boundary: str
    takeaway: str
    # Each beat can be taught, filmed or illustrated, without a claim about results.
    beats: tuple[tuple[str, str, str], ...]


def lesson(offer, method, audience, goal):
    if not all(isinstance(v, str) and v.strip() for v in (offer, method, audience, goal)):
        return None
    # When the creator has actually supplied a sequence, let it outrank
    # broad category examples (including two brands in the same niche).
    steps = [s.strip(" .") for s in re.split(r"→|->|[;•\n]", method) if s.strip(" .")]
    if len(steps) >= 3 and all(len(s) <= 100 for s in steps):
        first, middle, last = steps[0], steps[1], steps[-1]
        return Lesson(
            f"Inside {offer}", f"Where would you start if the goal was to {goal}?",
            f"Bring one example from your work on this step — {first}.",
            f"What has to happen before this step — {last}?",
            "A fixed outcome without trying the process", f"A practice plan for {offer}",
            ((first, f"Start on a close-up of this task — {first}.",
              f"Start here — {first}. Pick a real example and say what you need before beginning."),
             (middle, f"Record the handoff from “{first}” to “{middle}” in one take.",
              f"Now try the next step — {middle}. Pause at a decision and explain which detail matters."),
             (last, f"Show the final step — {last}. Keep the original example in view.",
              f"Finish with the final step — {last}. Compare the result against the original goal. What would you change?")))
    work = f"{offer} {method}".lower()
    if re.search(r"\b(proposals?|pricing|quotes?|quoting|estimates?)\b", work):
        return Lesson(
            "The line that changes the quote", "Two briefs look identical. Only one includes a second round of changes.",
            "Bring a recent brief with the names removed.", "Where does the scope become ambiguous?",
            "A universal price list", "A clearer description of what the client is buying",
            (("Mark the handover", "Underline the final deliverable on a blank proposal.",
              "Name what the client receives. Circle any words that could mean different things to each of you."),
             ("Test a revision", "Move a handwritten revision request beside the original brief.",
              "Imagine a request arriving after sign-off. Read the scope back. Can you tell whether the extra work is included?"),
             ("Rewrite the boundary", "Replace the vague line with a concrete example.",
              "Write one sentence describing where this project ends. Now ask a colleague to read it and describe the handover.")))
    if re.search(r"\b(meals?|nutrition|cooking|recipes?|diet|fat[- ]loss)\b", work):
        return Lesson(
            "An evening that ran late", "Dinner was planned for six. You're still on the way home.",
            "Think of the last evening that went off schedule.", "What changed between making the plan and getting home?",
            "An individual prescription", "A backup routine to discuss with your coach",
            (("Rewind the evening", "Set the shopping list next to the clock.",
              "Work backwards from dinner. Mark the first point where the original plan became hard to follow."),
             ("Check the kitchen", "Open a cupboard and frame the ingredients already there.",
              "Imagine the shop is closed. Which parts of the plan are still practical? Which depend on a trip you can't make?"),
             ("Plan for a delay", "Pin a second option under the original menu.",
              "Choose a fallback you could prepare with what you have. Try describing it to someone who shares your kitchen.")))
    if re.search(r"\b(physio(?:therapy)?|rehab(?:ilitation)?|clinic(?:al)?|therap(?:y|ist))\b", work):
        return Lesson(
            "The space between appointments",
            "A week can look straightforward on paper. What happens on the busiest day?",
            "Bring your calendar, with private details covered.",
            "Which part of the week needs more support?",
            "A personal diagnosis or treatment advice during a group session",
            "A short list of questions for your practitioner",
            (("A day you remember", "Open a blank diary beside a pair of everyday shoes.",
              "Think back to the last time your routine changed. Mark the moment it happened. What came just before it?"),
             ("A pattern worth discussing", "Put an ordinary day and a difficult day side by side.",
              "Circle what was different. It could be timing, a change of pace or an extra commitment. A diary entry is a clue, never a diagnosis."),
             ("At your next appointment", "Write one question on a folded page and slip it into the diary.",
              "Finish this sentence in your own words. ‘When my day changes like this, what should I ask about before continuing?’ Keep that for your practitioner.")))
    if re.search(r"\b(audit|teardown|analytics|attribution|retention|onboarding|churn|conversion)\b", work):
        return Lesson(
            "Trace the last completed step",
            "The dashboard shows a drop. It can't tell you what the customer expected next.",
            "Bring a blank copy of your customer journey. Remove identifiers.",
            "At which handoff does the evidence run out?",
            "A forecast without underlying records",
            "A testable hypothesis and a metric to challenge it",
            (("Reconstruct the sequence", "Move a cursor between two anonymised events on a timeline.",
              "Trace a customer from arrival to departure. Label the last completed event, then the next expected action. Leave a gap if that event was never recorded."),
             ("Find a counterexample", "Overlay a second path in a contrasting ink.",
              "Compare a customer who continued with one who left. Did both hit the same obstacle? If so, look for another explanation before changing the flow."),
             ("Specify a test", "Underline the metric and cover the rest of the dashboard.",
              "Choose one handoff. Write down the proposed change, who will see it and which observation would make you abandon the idea.")))
    if re.search(r"\b(drills?|speaking|language|rehearsal|tutoring|improv|conversation)\b", work):
        return Lesson(
            "The surprise in the second line",
            "You've rehearsed the opening. Then the other person goes completely off script.",
            "Pick a tiny story from yesterday. Save the ending.",
            "What can you say when the next line disappears?",
            "Silent study with no speaking practice",
            "A short exchange you can replay with a partner",
            (("Set the scene", "Flip over a postcard and describe the place aloud.",
              "Imagine a café with one empty chair. Tell a partner where you are. Leave them room to interrupt."),
             ("Change the ending", "Slide the chair out of frame as the second voice cuts in.",
              "Imagine the chair is taken. Ask where else you could sit. A gesture and a short phrase will do for the first pass."),
             ("Swap roles", "Turn the camera to the listener for the final exchange.",
              "Try the scene from the other side. This time offer a different seat. Save the phrase that kept the conversation going.")))
    if re.search(r"\b(collection|kit|handmade|skincare|ceramic|shoes|accessories|shop|store|clothing|jewellery)\b", work):
        return Lesson(
            "From shelf to everyday use", "What looks different when you get close?",
            "Pick the place where you would actually use it.",
            "Which detail changes the way you use it?", "A choice based on a catalogue photo alone",
            "A way to compare details under ordinary conditions",
            (("Scale", "Frame the piece beside an everyday object.", "Look for the proportions. What would you need to measure at home?"),
             ("Surface", "Move the piece from window light into shade.", "Compare the finish in both settings. Which detail becomes easier to see?"),
             ("Use", "Film the whole movement in a single take.", "Picture it in your daily routine. Which practical question is still unanswered?")))
    return Lesson(
        f"Inside {method}", f"What would you want to see before choosing {offer}?",
        f"Bring one question about {offer}.",
        "Where would you need help along the way?", "A guaranteed outcome",
        f"A way to assess {offer} against your own goal",
        (("Starting point", "Put a real work sample on the table, with permission.",
          f"Take a typical week for {audience}. Where does the work slow down? Mark the exact task."),
         ("A decision in context", "Show the work in progress and pause at the decision.",
          "Freeze the example here. Name the choices available. Which detail would change your mind?"),
         ("A fair comparison", "Frame the original sample and the revision together.",
          f"Compare the two examples from the perspective of {audience}. Identify a difference you can verify.")))
