"""One rule for numbering a list in a reply (evening round 15 Dec, item 4: the hooks list read "1. 1. 1." in chat).

Three places renumber "1. / 2) " items after a guard dropped a line or the model skipped a number (agent._renumber,
meaning_guard._renumber, agents.coach._renumber). Each one restarted the count at any plain line, so a list whose items carry a line
of explanation ("1. the hook / Why it works: ... / 2. the next hook") came out as 1, 1, 1.

The rule here:
  - top-level items (no indent) are counted 1, 2, 3 in order; the number the writer typed is not trusted (a gap or a repeat is fixed);
  - a plain line, an indented line or a blank line between two items does NOT end the list;
  - a heading ("# ...", or a whole-line "**Title**") ends it;
  - an item typed as "1" after a plain line starts a new list (two separate lists in one reply both start at 1), unless the writer
    typed "1" for every item (three or more in a row, or the only two items in the text): that is one list, numbered lazily."""
import re

ITEM = re.compile(r"^(\s*)(\d{1,3})([.)])(\s+)")
_HEAD = re.compile(r"^\s*(?:#{1,6}\s+\S|\*\*[^*\n]{1,120}\*\*:?\s*$)")


def renumber(lines):
    """lines -> the same lines with top-level numbered items counted in order."""
    lines = list(lines)
    items = []        # (line index, typed number, plain line since the previous item, heading since the previous item)
    brk = head = False
    for i, l in enumerate(lines):
        m = ITEM.match(l)
        if m and not m.group(1):
            items.append((i, int(m.group(2)), brk, head)); brk = head = False
        elif _HEAD.match(l): head = True
        elif l.strip() and not l.startswith((" ", "\t")): brk = True
    if not items: return lines
    n_items = len(items)
    # which items typed as "1" after a plain line are lazy numbering (the same list going on) rather than a new list
    lazy = set()
    k = 0
    while k < n_items:
        j = k
        while j + 1 < n_items and items[j + 1][1] == 1 and items[j][1] == 1 and items[j + 1][2] and not items[j + 1][3]: j += 1
        run = j - k + 1
        if run >= 3 or (run == 2 and n_items == 2): lazy.update(range(k + 1, j + 1))
        k = j + 1
    n = 0
    for idx, (i, typed, brk, head) in enumerate(items):
        if idx == 0 or head or (typed == 1 and brk and idx not in lazy): n = 1
        else: n += 1
        m = ITEM.match(lines[i])
        lines[i] = f"{n}{m.group(3)}{m.group(4)}" + lines[i][m.end():]
    return lines


def renumber_text(text):
    return "\n".join(renumber(str(text or "").split("\n")))
