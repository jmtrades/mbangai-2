"""A short pasted script merits line edits, even below the minimum for a score."""

import re

from .. import verifier


def extract(text):
    head, sep, body = (
        re.split(r"([:.?!\n])", text, maxsplit=1)
        if re.search(r"[:.?!\n]", text)
        else (text, "", "")
    )
    if (
        not sep
        or len(head.split()) > 18
        or not re.search(r"\b(?:script|transcript|voiceover|voice.over)\b", head, re.I)
    ):
        return ""
    if not re.search(
        r"\b(?:critique|review|rate|improve|feedback|check|rewrite)\b", head, re.I
    ):
        return ""
    body = body.strip(" \t\r\n‘’“”'\"")
    if re.match(
        r"(?:can you|please|i (?:have|haven|need|want|did|don|can)|i['’]ve|no link|the link|what |how |tell me|focus on)\b",
        body,
        re.I,
    ):
        return ""
    return body if len(body.split()) >= 6 else ""


def edit(text):
    first, *rest = re.split(r"(?<=[.?!])\s+", text.strip())
    if verifier.inspect(text) or re.search(r"https?://|[\[\]<>*]|[\w.]+@\w", text):
        return "I’d leave the claim or private detail out of this cut. Show one action on screen and explain what the viewer should look for. Which step can you demonstrate without disclosing customer information?"
    # Keep the speaker, qualifiers and scope intact. Move a time cue to the opening shot.
    time = re.search(
        r"\s+((?:each|every|on) (?:Monday|Tuesday|Wednesday|Thursday|Friday|Saturday|Sunday|morning|evening|day|week|month))\.?$",
        first,
        re.I,
    )
    if time and first.startswith(("Our ", "We ", "The ")):
        opening = (
            time[1][0].upper()
            + time[1][1:]
            + ", "
            + first[0].lower()
            + first[1 : time.start()]
            + "."
        )
        note = "Move the timing to the first beat. Show the work happening as you say it, with any customer details hidden."
    else:
        opening = re.sub(
            r"^(?:hi (?:there|everyone)[,! ]+|(?:today |in this video[ ,]+)?(?:i’m|i'm|we’re|we're) going to (?:show you |talk about )?)",
            "",
            first,
            flags=re.I,
        ).strip()
        opening = opening or first
        opening = opening[0].upper() + opening[1:]
        note = "Start on the action the viewer can see. Cut the introduction and hold that shot long enough to see what changed."
    end = " ".join(rest)
    direct = re.sub(r"^(?:here (?:is|are)|here['’]s) how to\s+", "", end, flags=re.I)
    if direct and direct != end:
        end = direct[0].upper() + direct[1:]
        note += " Replace the promise of instructions with the action itself. Show exactly where to take it."
    elif not end:
        note += " End with one next step the viewer can take. Where should they go after the clip?"
    return (
        f"**First edit**\n\n{note}\n\n**Spoken version**\n\n“{opening} {end}”".replace(
            " ”", "”"
        )
    )
