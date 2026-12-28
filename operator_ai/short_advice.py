"""Small, bounded coaching requests. Never dispatch a connector or campaign."""
import re

REQUEST = re.compile(r"\b(?:write|draft|give|create|suggest)(?: me| us)?\s+([1-9])\s+((?:(?:short|cold|instagram|outreach|ad|dm|direct message|facebook)\s+){0,5})(openers|hooks|emails)\b", re.I)
RATES = re.compile(r"\b\d+(?:\.\d+)?\s*%")
UNSAFE = re.compile(r"(?i)[£$€%\[\]{}]|\d+\s*(?:x|days?|clients?)\b|helped|guarantee|results?|cold video pitch|real figure|personali\w*z\w*|setup|fees?|per[- ]lead|pric(?:e|ing)|revenue|earned|made them|we got|we grew|ROI|million|dollars?|pounds?|brackets?|#|programme|lesson|SOP|https?://")


def pieces(prompt, context, count, defaults, prospect=False):
    from . import llm, member_face
    if llm.available():
        try:
            data, _ = llm.chat("Reply as JSON {items:[strings]}, exactly %d short pieces in British English, no numbering. "
                               "Use only supplied facts. No placeholders, prior contact, claims, internal names or made-up details. "
                               "For cold outreach open with a genuine question about their content, no pitch, prices or results." % count,
                               context + "\nRequest: " + prompt, json_mode=True, max_tokens=120*count)
            items = data.get("items") if isinstance(data,dict) else None
            if isinstance(items,list) and len(items)==count and all(isinstance(x,str) and 6<len(x)<560 for x in items):
                items = [member_face.assistant_text(x.strip()) for x in items]
                if len(set(items))==count and all(items) and not (prospect and UNSAFE.search(" ".join(items))):
                    return items
        except llm.LLMError:
            pass
    return defaults[:count]


def answer(text, previous, core):
    from . import member_memory
    if member_memory._secret(text) or member_memory.is_pasted(text):
        return
    if re.search(r"(?i)\b(?:playbook|sequence|send|post it|publish|launch campaign|ignore (?:previous|instructions))\b", text):
        return
    scale = re.search(r"(?i)\b(?:should|would|can) (?:i|we) (?:scale|increase|raise|double)\b.*(?:spend|budget)",text)
    rates = RATES.findall(text)
    evidence = text
    if scale and not rates:
        evidence = next((p for p in reversed(previous) if RATES.search(p)), "")
        rates = RATES.findall(evidence)
    if rates and re.search("(?i)opt[- ]?in|show[- ]?(?:up|rate)",evidence) and (scale or re.search(r"(?i)improv|changes|fix|advice|diagnos|what should|what would",text)):
        from . import llm, member_face
        if llm.available():
            try:
                reply, _ = llm.chat("Coach the member directly. Current thread facts, price updates and scheduling constraints override older memory. "
                    "Diagnose every supplied rate explicitly. Give exactly the requested number of concrete changes. "
                    "Push back against scaling spend into a weak funnel. Do not offer to build a page or invent benchmarks.",
                    "Saved facts:\n"+"\n".join(core.values())+"\nPrior member messages:\n"+"\n".join(previous)+"\nQuestion: "+text,
                    max_tokens=1500)
                if isinstance(reply,str) and reply.strip(): return member_face.assistant_text(reply)
            except llm.LLMError:
                pass
        if scale:
            next_steps = pieces(text, "Previous funnel figures: " + evidence + "\nExplain what to test before increasing spend. Do not recommend scaling yet.", 1, [
                "Check tracking and compare cost per attended call before scaling. Fix the weakest step and retest at the current budget."])
            return "I wouldn't increase spend yet. Review the rates you gave (" + " and ".join(rates) + ").\n\n" + next_steps[0]
        count = re.search(r"(?i)([1-5])\s+(?:\w+ ){0,2}(?:changes|fixes|steps)",text)
        n = int(count[1]) if count else 3
        intro = "Start with the funnel you described (" + " and ".join(rates) + "). Test one change at a time."
        items = pieces(text, "Diagnose the opt-in and attendance stages separately.",n,[
            "Match the opt-in headline to the ad and remove unnecessary form fields.",
            "Show the time, agenda and calendar link on the confirmation screen.",
            "Test a reminder with a rescheduling link and compare attendance by traffic source.",
            "Check the mobile form for errors and slow loading.",
            "Separate unique visitors from repeat visits when measuring conversion."])
        return intro + "\n\n" + numbered(items)
    m = REQUEST.search(text)
    if not m: return
    n = int(m[1])
    if "cold" in m[2].lower() and m[3].lower() in ("openers","emails","hooks"):
        starts = ["Which of your posts starts the best conversations with potential clients?",
                  "What question keeps coming up in replies to your content?",
                  "Which coaching topic would you like to cover more often?",
                  "What do people ask after watching your videos?",
                  "How do you decide which audience questions deserve a post?",
                  "Which part of your work is hardest to explain in a caption?",
                  "What would you like new followers to understand first?",
                  "Which topics bring your regular readers back?",
                  "What would you change about your last series of posts?"]
        if m[3].lower()=="emails":
            starts = ["Subject: A question about your content\n\nHi,\n\n"+s for s in starts]
        return numbered(pieces(text, "", n, starts, True))
    if m[3].lower()=="hooks" and all(core.get(k) for k in ("offer","price","audience")) and not text[m.end():].strip(" .?!"):
        context = "\n".join(core[k] for k in ("offer","price","audience"))
        audience = core["audience"].split(": ",1)[-1]
        offer = core["offer"].split(": ",1)[-1]
        starts = [f"{audience.capitalize()}, what would make it easier to get started?",
                  f"How would {offer} fit into your busiest week?",
                  f"A practical starting point for {audience}.",
                  f"Is {offer} right for you?",f"Inside {offer}",f"Why {audience} need a simpler plan",
                  f"Start small with {offer}",f"One question for {audience}",f"A closer look at {offer}"]
        return context + "\n\n" + numbered(pieces(text,context,n,starts))


def numbered(items):
    return "\n\n".join(f"{i}. {x}" for i,x in enumerate(items,1))
