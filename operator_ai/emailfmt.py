"""t980u: deterministic email layout. A "**Subject:**" line is always its own line, with the body starting below it after a blank line, whatever
the writer returned (a subject that ran into the first sentence, a subject glued to the line before it, a body that began on the next line).
Also finds which emails an edit changed, so the preview in chat shows the saved version of those emails and nothing else."""
import re

SUBJ = re.compile(r"(?m)^([ \t]*\*\*Subject:\*\*[ \t]*)([^\n]*)$")
LONG = 90   # a real subject line is short; anything longer has body text glued on
_SENT = re.compile(r"(?<=[.!?])\s+(?=[A-Z\"'(\[])")
_CAMEL = re.compile(r"(?<=[a-z])\s+(?=[A-Z][a-z]+\b)")


def _split_subject(s):
    s = s.strip()
    if len(s) <= LONG: return s, ""
    for rx in (_SENT, _CAMEL):
        for m in rx.finditer(s):
            if m.start() >= 15 and m.start() <= LONG + 20:
                return s[:m.start()].strip().rstrip(" -:"), s[m.end():].strip()
    return s, ""


def fix_subject_lines(text):
    """Returns the text with every **Subject:** on its own line, followed by a blank line and then the body."""
    t = str(text or "")
    if "**Subject:**" not in t: return t
    t = re.sub(r"(?<=[^\s])[ \t]+(?=\*\*Subject:\*\*)", "\n\n", t)       # glued to the sentence before it
    def one(m):
        subj, rest = _split_subject(m.group(2))
        return m.group(1) + subj + (("\n\n" + rest) if rest else "")
    t = SUBJ.sub(one, t)
    t = re.sub(r"(?m)^([ \t]*\*\*Subject:\*\*[^\n]*)\n(?!\n|[ \t]*\*\*(?:Preview|Preheader)|\Z)", r"\1\n\n", t)
    return t


_EMAIL = re.compile(r"(?ms)(?:^##[^\n]*\n)?^[ \t]*\*\*Subject:\*\*.*?(?=^(?:##[^\n]*\n)?[ \t]*\*\*Subject:\*\*|^##\s|^---|^_(?:Drafted by|AI-generated|Built for you|No sources)|\Z)")


def emails(md):
    return [m.group(0).strip() for m in _EMAIL.finditer(fix_subject_lines(md))]


def changed(old, new):
    """The emails in `new` that are not word-for-word in `old` (whole emails, in order)."""
    before = {re.sub(r"\s+", " ", e) for e in emails(old)}
    return [e for e in emails(new) if re.sub(r"\s+", " ", e) not in before]
