"""Scoped editing of numbered deliverables. A channel ordinal is not a step index."""
import re

ITEM = re.compile(r"\b(email|sms|ad|slide)\s*#?\s*([1-9]\d?)\b", re.I)
HEAD = re.compile(r"(?m)^#{1,6}\s+([^\n]+)$")


def readable(text):
    return text.replace("{first_name}", "[first name]").replace("{book_url}", "[booking link]")


def _sections(md, channel):
    heads = list(HEAD.finditer(md))
    for i, h in enumerate(heads):
        if re.search(rf"(?i)(?:^|·\s*|^\d+[.)]\s*){channel}\b", h[1].strip("* ")):
            yield h, heads[i+1].start() if i+1 < len(heads) else len(md)


def apply(md, instruction, target, edit):
    channel, ordinal = target.groups()
    sections = list(_sections(md, channel))
    unchanged = md, [], ""
    if len(sections) < int(ordinal):
        return unchanged
    heading, end = sections[int(ordinal)-1]
    start = heading.end()
    body = md[start:end].strip()
    if not body: return unchanged
    shorter = re.search(r"half as long|shorter|shorten|halve", instruction, re.I)
    half = re.search(r"half as long|halve", instruction, re.I)
    audit = re.search(r"\b(\d+)[ -]minute audit", instruction, re.I)
    budget = max(1, len(body.split()) // 2 if half else len(body.split()) - 1)
    for attempt in range(2):
        prompt = instruction + "\nOnly this section is editable. Preserve its channel and do not add headings."
        if shorter: prompt += f" Maximum {budget} words."
        if attempt: prompt += " Retry with a real change within the word limit."
        new, changes, _ = edit(body, prompt)
        new = new.strip()
        if audit:
            if not re.search(rf"(?i)\b{audit[1]}[ -]minute audit", new): continue
            link = f"[your {audit[1]}-minute audit booking link]"
            new = new.replace("{book_url}", link)
            if not re.search(r"https?://|\[your .*?booking link\]", new):
                new += " " + link
        if not changes or not new or new == body or HEAD.search(new): continue
        if shorter and len(new.split()) > budget: continue
        result = md[:start] + md[start:end].replace(body, new, 1) + md[end:]
        step = re.match(r"(\d+)\.", heading[1])
        if step:
            row = rf"(?im)^(\|\s*{step[1]}\s*\|[^|\n]*\|\s*{channel}\s*\|)[^\n]*"
            preview = " ".join(readable(new).replace("|", "/").split())
            result = re.sub(row, lambda m, preview=preview: m[1] + " " + preview + " |", result, count=1)
        return result, [{"before": readable(body)[:400], "after": readable(new)[:400]}], f"Updated {target[0]}."
    return unchanged
