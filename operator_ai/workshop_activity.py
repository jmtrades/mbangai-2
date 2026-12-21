"""Offline exercises for confirmed processes. No inferred client facts or model calls.

A classification exercise needs examples to sort, a decision made under
uncertainty needs a prediction before the reveal, and so on. Interpret the
actions in the brief, never the user’s chat as an instruction to run a tool.
"""
from __future__ import annotations

from dataclasses import dataclass
import re


@dataclass(frozen=True)
class Activity:
    title: str
    prompts: tuple[str, ...]
    check: str
    revisit: str


def exercise(step: str) -> Activity | None:
    instruction = step.strip().rstrip(".")
    verb, _, subject = instruction.partition(" ")
    verb = verb.lower()
    if not subject or len(subject) > 85:
        return None

    def divide(pattern):
        parts = re.split(pattern, subject, maxsplit=1, flags=re.I)
        if len(parts) == 2 and all(len(p.strip()) >= 3 for p in parts):
            return tuple(p.strip() for p in parts)

    if verb in {"distinguish", "separate", "differentiate", "compare", "contrast"}:
        pair = divide(r"\s+(?:from|with|against|versus|and|to)\s+")
        if pair:
            left, right = pair
            return Activity("What would change your mind?",
                            (f"Find one clue for {left}.", f"Find one clue for {right}.",
                             "Which clue could fit both explanations?"),
                            "Which observation settles the difference?",
                            "Swap examples with a partner. Can they tell the two cases apart?")
    if verb in {"turn", "translate", "transform", "convert", "map"}:
        pair = divide(r"\s+(?:into|onto|to)\s+")
        if pair:
            source, target = pair
            return Activity("What has to survive the change?",
                            (f"Before: {source}", f"After: {target}", "Circle the detail you carried through."),
                            "Which original detail has no place in the new version?",
                            "Work backwards. Can someone recover the original priorities from your draft?")
    if verb in {"group", "sort", "classify", "organise", "organize", "rank"}:
        pair = divide(r"\s+(?:by|according to)\s+")
        if pair:
            items, rule = pair
            return Activity("Which item is hardest to place?",
                            (f"Collect the {items.removeprefix('the ')}.", f"Sort by {rule.split(',')[0]}.",
                             "Set aside anything that fits two groups.", "Write a rule for the tie."),
                            "Does the rule still work for the item you set aside?",
                            "Shuffle the examples. Ask someone else to sort them with your rule.")
    if verb in {"record", "write", "predict", "note", "document", "choose", "set"}:
        pair = divide(r"\s+before\s+")
        if pair:
            decision, reveal = pair
            return Activity("What could you know at the time?",
                            (f"1. Write down {decision}.", "2. Mark the point where your information stops.",
                             f"3. Read it back before {reveal}."),
                            "Did the decision use anything you only learned later?",
                            "Cover the outcome. Would you make the same choice on the evidence available then?")
    if verb in {"mark", "schedule", "plan", "reserve", "place", "block"}:
        pair = divide(r"\s+before\s+")
        if pair:
            item, limit = pair
            return Activity("What has to go on the calendar first?",
                            (f"Block out {item}.", f"Before {limit}, which slot is still free?"),
                            "Where does the first conflict appear?",
                            "Move one commitment. Which part of the plan can move with it?")
    if verb in {"list", "audit", "identify", "trace", "review"}:
        return Activity("Which case would you investigate first?",
                        (f"Choose one example from your list of {subject}.",),
                        "Who was involved the last time it happened?",
                        "Trace a second case. Where do the two accounts diverge?")
    if verb in {"draft", "write", "prepare", "sketch", "outline", "compose"}:
        return Activity("What should the first draft let someone do?",
                        (f"Make a rough version of {subject}.", "Give it to a partner without an explanation."),
                        "Which part did the reader have to ask about?",
                        "Revise just the line that made the reader hesitate.")
    if verb in {"check", "measure", "weigh", "test", "inspect"}:
        return Activity("What will you check twice?",
                        (f"First pass: {subject}", "Second pass: what changed when you repeated the check?"),
                        "What could have changed between the two readings?",
                        "Repeat the check under the same conditions. Compare your notes.")
    return None
