"""gp7: copy and replies never invent first-person personal stories or testimonials ("My wife and I…", "I went from…").
A story the member actually told us (their message or saved memory) is kept; otherwise the sentence becomes a clearly marked placeholder.
Member-facing text also never names internal tools (ai_image, review_work, run_python …)."""
import contextvars, re

MEMBER_TEXT = contextvars.ContextVar("story_member_text", default="")
PLACEHOLDER = "[your story here: a real moment from your own experience]"

_FAMILY = r"(?:wife|husband|partner|fianc[ée]e?|girlfriend|boyfriend|kids|son|daughter|family|mum|mom|dad|mother|father|sister|brother|nan|gran|dog)"
STORY = re.compile(
    r"\bmy " + _FAMILY + r" and I\b|\bme and my " + _FAMILY + r"\b"
    r"|\bI went from (?:£|\$|€|\d|zero|nothing|broke|being|barely|struggling|a |an |no |hating|dreading)"
    r"|\bI used to (?:struggle|be (?:broke|stuck|scared|terrified|embarrassed|ashamed|overwhelmed)|hate|dread|spend (?:hours|weekends|every))"
    r"|\bwhen I (?:first )?(?:started|began) (?:out|my|this|in)\b|\bI was (?:once )?(?:broke|stuck|drowning|at rock bottom|struggling|exhausted|embarrassed|ashamed) (?:with|by|about|for|and|until|when)\b"
    r"|\b(?:last|one) (?:year|spring|summer|autumn|winter|christmas|weekend), (?:my|I|we)\b|\b(?:it|this) (?:changed|transformed) my (?:life|garden|business|family|marriage)\b"
    r"|\bI (?:spent|wasted) (?:years|months|\d+ (?:years|months)) (?:trying|struggling|stuck|staring)\b"
    r"|\b(?:true story|here's my story|let me tell you (?:a|my) (?:quick )?story)\b", re.I)
_SENT = re.compile(r"(?<=[.!?])\s+")
_ADVICE = re.compile(r"\b(?:avoid|never|don't|do not|instead of|cut|drop|remove|replace|swap|no (?:fake|invented)|made-up|invented|fake|e\.g\.|for example|like:?\s*$)\b", re.I)

def _told(sent, member):
    """The member told this story themselves: a run of 4+ of the sentence's words appears in their own text."""
    if not member: return False
    w = re.findall(r"[a-z0-9£$']+", sent.lower()); m = " " + " ".join(re.findall(r"[a-z0-9£$']+", member.lower())) + " "
    return any(" " + " ".join(w[i:i + 4]) + " " in m for i in range(max(0, len(w) - 3))) if len(w) >= 4 else False

def scrub_stories(text, member=None):
    """-> text with invented first-person stories replaced by one placeholder per paragraph. Code blocks and coaching about
    stories ('avoid lines like "My wife and I…"') are left alone."""
    if not text or not STORY.search(text): return text
    member = MEMBER_TEXT.get() if member is None else member
    out, fence = [], False
    for line in text.split("\n"):
        if line.strip().startswith("```"): fence = not fence; out.append(line); continue
        if fence or not STORY.search(line): out.append(line); continue
        keep, put = [], False
        for s in _SENT.split(line):
            m = STORY.search(s)
            if m and not _told(s, member) and not _ADVICE.search(s[:m.start()]):
                if not put: keep.append(PLACEHOLDER); put = True
                continue
            keep.append(s)
        out.append(" ".join(keep))
    return "\n".join(out)

def _names():
    names = set()
    try:
        from . import agent
        names |= {k for k in agent.TOOLS if "_" in k}
    except Exception: pass
    try:
        from .agentpc import tools as T
        names |= {k for k in T.TOOLS if "_" in k}
    except Exception: pass
    return names | {"ai_image", "ai_video", "review_work", "run_python", "write_file", "read_file", "list_files", "publish_app", "web_search", "fetch_url", "quick_answer"}

PLAIN = {"ai_image": "AI image editing", "ai_video": "AI video", "review_work": "the review", "run_python": "code", "write_file": "a file",
         "read_file": "the file", "list_files": "the file list", "publish_app": "publishing", "publish_preview": "a preview", "web_search": "a web search",
         "fetch_url": "the page", "quick_answer": "a quick answer", "voice_note": "a voice note", "queue_for_approval": "your approval queue"}
_RX = None
def scrub_tool_names(text):
    """Internal tool identifiers ('I used ai_image', '`review_work`') read as plain words in member-facing text. Code blocks stay as they are."""
    global _RX
    if not text or "_" not in text or not re.search(r"\s", text.strip()): return text   # a bare identifier (card kind, field value) is data, not prose
    if _RX is None:
        _RX = re.compile(r"`?(?<![\w./-])(" + "|".join(sorted(map(re.escape, _names()), key=len, reverse=True)) + r")(?![\w-]|\.\w)`?(?:\s+(?:tool|skill))?")
    out, fence = [], False
    for line in text.split("\n"):
        if line.strip().startswith("```"): fence = not fence; out.append(line); continue
        out.append(line if fence else _RX.sub(lambda m: PLAIN.get(m.group(1), m.group(1).replace("_", " ")), line))
    return "\n".join(out)
