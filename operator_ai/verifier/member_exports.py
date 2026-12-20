"""Present generated material without exposing private research or changing saved originals."""

import re

from . import INTERNAL, LEAK, WRAPPER
from .. import attribution


def outline(source, user):
    """Keep the speaker's own line references. Never carry private evidence into notes or a design brief."""
    if not attribution.hide_lessons(user):
        return source
    slides = [
        {key: value for key, value in slide.items() if key != "library"}
        for slide in source["slides"]
    ]
    return {
        **{key: value for key, value in source.items() if key != "canva_brief"},
        "slides": slides,
        "note": "Check each bullet against the indicated line in your recording or transcript.",
    }


def guidance(value):
    value = attribution.no_lessons_text(attribution.no_ref_marks(str(value or "")))
    value = re.sub(r"(?im)^Course: [^.\n]+\.(?: Key point: )?", "", value)
    lines = []
    for line in value.splitlines():
        if any(rx.search(line) for rx in (LEAK, WRAPPER, INTERNAL)):
            continue
        if re.search(r"(?i)\b(?:what the course says|course (?:support|material|guidance)|lessons? #?\d+|SOPs?|modules? #?\d+)\b", line):
            continue
        lines.append(line)
    return "\n".join(lines).strip()


def sheet_rows(knowledge, user):
    if attribution.hide_lessons(user):
        return [{"Recommendation": point} for p in knowledge.get("key_points", []) if (point := guidance(p))]
    return [
        {"ref": p["ref"], "title": p["title"], "lines": p["lines"], "quote": p["quote"][:300]}
        for p in knowledge["passages"]
    ]


def _step(step):
    if step.get("tool") != "kb_search":
        return {**step, "why": guidance(step.get("why"))}
    # The model may have copied a title into the planned search. Keep neither the query nor its sources.
    out = {k: step[k] for k in ("tool", "n", "ms", "status") if k in step}
    out["why"] = "Check relevant guidance"
    if "status" in out:
        if out["status"] != "ok":
            message = "Could not check the guidance."
        elif (step.get("output") or {}).get("passages"):
            message = "Found relevant guidance."
        else:
            message = "No matching guidance found."
        out.update(input={}, summary=message)
    return out


def workspace_run(source, user):
    if not attribution.hide_lessons(user):
        return source
    result = dict(source)
    for field in ("steps", "plan"):
        result[field] = [_step(step) for step in source.get(field, [])]
    if source.get("answer"):
        result["answer"] = guidance(source["answer"]) or "I couldn’t verify an answer. Please narrow the question."
    return result
