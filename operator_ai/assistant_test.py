"""Round on 53d72055, C-4: "Test it: can I cancel 2 hours before?" right after an assistant was made or changed in this chat.

It used to go to the coach (quick_answer), which knew nothing of the assistant and answered in sales-call tone, against the rule the
member had just added ("cancellations need 24 hours notice"). The test question is now put to THAT assistant for this one turn: its
instructions are in the prompt (agent_assistants.ACTIVE), a service assistant keeps its plain service tone (capability_copy), and the
chat is not bound to the assistant, so the next ordinary message goes to the main chat as before."""
import re

_LEAD = r"^\s*(?:(?:ok(?:ay)?|great|thanks|perfect|nice|cool|right|now|then|and|so|please|can you|could you|let'?s|i want to|i'd like to)[,.!]?\s+)*"
_IT = r"(?:it|that|this|her|him|them|(?:the|my|this|that)\s+(?:new\s+)?(?:assistant|bot|helper|agent)|(?:the|my)\s+[\w' -]{2,40}?\s+(?:assistant|bot|helper))"
TEST_IT = re.compile(_LEAD + r"(?:test|try|ask|check|quiz)\s+" + _IT + r"(?:\s+out)?(?:\s+(?:with|on|by asking|using)(?:\s+this)?)?\s*[:,\-–—]?\s*(?P<q>.*)$", re.I | re.S)


def resolve(user, tid, text):
    """-> (assistant, the question to put to it) when `text` asks to test the assistant this chat just made or changed; else None."""
    m = TEST_IT.match(text or "")
    if not m or not tid: return None
    try:
        from . import agent_assistants as AA, thread_followups as TF
        a = TF.last_artefact(tid)   # the newest thing this chat made: only an assistant counts as "it" here
        if not a or a.get("type") != "assistant": return None
        row = AA.get(user, a["id"])
    except Exception: return None
    if not row: return None
    q = (m.group("q") or "").strip().strip("\"'“”").strip()
    return row, (q or "What can you do for me?")


def rules_note(a):
    """The line added to the assistant's brief for a test turn: answer as the assistant would answer the person it serves, from its rules."""
    return ("This is the owner testing the assistant: answer the question exactly as the assistant would answer the person it serves, "
            "following every rule in its instructions (a rule beats a guess: if a rule says no, the answer is no, said kindly, with the rule).")


_WORD = re.compile(r"[a-z]{4,}")
_STEM = lambda w: re.sub(r"(?:ations?|ation|ing|ed|es|s)$", "", w)
def from_rules(a, q):
    """With the model off: the rule in the assistant's instructions that the question is about, quoted; else a plain 'not covered'."""
    rules = [r.strip() for r in re.split(r"(?<=[.!?])\s+|\n", str(a.get("instructions") or "")) if r.strip()]
    want = {_STEM(w) for w in _WORD.findall((q or "").lower())} - {"what", "when", "where", "which", "does", "have", "with", "that", "this", "before", "after", "hour"}
    best, score = None, 0
    for r in rules:
        if not re.match(r"(?i)always:|never:|rule:", r): continue   # only the rules the owner added, not the job description
        have = {_STEM(w) for w in _WORD.findall(r.lower())}
        s = sum(1 for w in want if any(w[:5] == h[:5] for h in have))   # "cancel" and "cancellations" are the same word here
        if s > score: best, score = r, s
    if best: return "Here is the rule I follow on that: " + re.sub(r"(?i)^(?:always|rule):\s*", "", best).rstrip(".") + "."
    from . import capability_copy as CC
    return CC.SERVICE_FALLBACK


def answer(turn, a, q):
    """One reply from the assistant under test, from its own instructions only: no coach, no course sources, no tools."""
    from . import capability_copy as CC, llm
    from .runtime import scrub
    service = CC.is_service(a)
    turn.emit({"t": "plan", "how": "assistant_test", "tools": []})
    system = (f"You are \"{a.get('name')}\", an assistant whose job is: {a.get('job') or 'to help the people this business serves'}.\n"
              f"YOUR INSTRUCTIONS (follow every rule; a rule beats a guess):\n{a.get('instructions') or ''}\n\n"
              + (CC.SERVICE_PROMPT + "\n\n" if service else "")
              + "Answer the question below as you would answer the person you serve, in one to four short sentences. If a rule in your instructions "
                "answers it, the answer is that rule (if the rule means no, say no kindly and state the rule). If your instructions don't cover it, "
                "say you don't have that detail and offer to pass the question to the team. Never invent a price, a time or a policy.")
    text = None
    if llm.available():
        try:
            out = llm.chat(system, q, temperature=0.2, max_tokens=300)
            text = (out[0] if isinstance(out, tuple) else out) or None
        except llm.LLMError as e:
            llm.friendly(e)
    if not text or not str(text).strip(): text = from_rules(a, q)
    text = scrub(str(text).strip())
    if service: text = CC.service_tone(text)
    turn.say(f"**{a.get('name')}** would answer:\n\n{text}")
    return True
