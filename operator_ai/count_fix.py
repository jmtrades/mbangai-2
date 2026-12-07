"""t980u hunt: "Here are 8 ready-to-use Instagram DM openers" above a list of 3. A number in the lead-in that names the items of the numbered
list right below it is made to match the list."""
import re

_WORDS = {"two": 2, "three": 3, "four": 4, "five": 5, "six": 6, "seven": 7, "eight": 8, "nine": 9, "ten": 10, "eleven": 11, "twelve": 12}
_NOUN = (r"(?:openers?|hooks?|emails?|messages?|posts?|scripts?|captions?|headlines?|variations?|ideas?|texts?|subject lines?|dms?|ads?|"
         r"questions?|templates?|replies|angles?|reels?|stories|options?|versions?)")
_PAT = re.compile(r"\b(\d{1,2}|" + "|".join(_WORDS) + r")\b(?P<mid>(?:\s+[\w'-]+){0,4}?\s+" + _NOUN + r")\b", re.I)
_ITEM = re.compile(r"^\s*(?:\d{1,2})[.)]\s+\S")


def _run_len(lines, start):
    n = 0; j = start; gaps = 0
    while j < len(lines) and gaps <= 1:
        if _ITEM.match(lines[j]): n += 1; gaps = 0
        elif not lines[j].strip(): gaps += 1
        else: break
        j += 1
    return n


def fix(md):
    if not md or not re.search(r"(?m)^\s*\d{1,2}[.)]\s", md): return md
    lines = md.split("\n"); fence = False
    for i, ln in enumerate(lines):
        if ln.strip().startswith("```"): fence = not fence
        if fence or _ITEM.match(ln) or not ln.strip() or ln.lstrip().startswith(("#", "|", ">")): continue
        m = _PAT.search(ln)
        if not m: continue
        j = i + 1
        while j < len(lines) and not lines[j].strip() and j - i <= 2: j += 1
        if j >= len(lines) or not _ITEM.match(lines[j]): continue
        n = _run_len(lines, j)
        said = _WORDS.get(m.group(1).lower()) or int(m.group(1))
        if n < 2 or said == n or n > 30: continue
        lines[i] = ln[:m.start(1)] + str(n) + ln[m.end(1):]
    return "\n".join(lines)
