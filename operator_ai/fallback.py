"""P9 #3 / #36: one honest fallback wrapper. A template / built-in answer (no AI wrote it) costs 0 credits, says so plainly, and carries
ai:false. Every coach, chat, review, builder and agent fallback goes through mark() (or label() for plain text) so the member never pays
for, or mistakes, a template for an AI answer.

void_charge() cancels the credit charge of the one_charge() box the current answer is being counted in (coach answer or chat turn):
the tokens a failed AI attempt used are absorbed by the platform (the $ ledger still records real spend for the owner), the member is
not debited."""
import re

LABEL = "Built-in version (no AI used, no credits)"
MARK = f"_{LABEL}._"
# Texts the product's own templates start with (older wording kept so saved answers are recognised too).
_TEMPLATE = re.compile(r"^\s*(?:\*\*[^*\n]{0,200}\*\*\s*)?_?(?:Built-in version \(no AI used|Built-in method guidance|Quick reply \(the full AI writer"
                       r"|Your workspace docs don't cover this yet|This AI feature isn't switched on)", re.I)
_TEMPLATE_ANY = re.compile(r"standard webinar template \(a fallback\)|AI drafting is off in this workspace|This AI feature isn't switched on", re.I)


def is_template_text(text):
    t = text or ""
    return bool(_TEMPLATE.search(t) or _TEMPLATE_ANY.search(t))


def label(text):
    """The text with the plain built-in label first (once)."""
    t = text or ""
    if LABEL.lower() in t.lower(): return t
    return f"{MARK}\n\n{t}" if t else MARK


def void_charge():
    """Cancel the pending credit charge of the current one_charge() box (nothing is debited when it settles). Returns True if a box was voided."""
    done = False
    try:
        from . import usage
        act = usage._ACTION.get()
        if isinstance(act, dict): act["void"] = True; done = True   # a fixed-price build (usage.billed): released, not charged
        box = usage._ONE.get()
        if box is not None:
            with usage._ONE_LOCK:
                box["void"] = True; box["credits"] = 0
            done = True
    except Exception:
        pass
    return done


def mark(out, text_key="answer"):
    """Mark a dict result as a built-in fallback: ai False, visible label on the text, cost_credits 0, pending charge voided."""
    if not isinstance(out, dict): return out
    if isinstance(out.get(text_key), str): out[text_key] = label(out[text_key])
    out.update({"ai": False, "fallback": True, "fallback_label": LABEL, "cost_credits": 0})
    void_charge()
    return out


def is_fallback(out, text_key="answer"):
    if isinstance(out, dict) and out.get("replayed"): return False   # a replay is the earlier real AI answer (labelled 'Replayed'), not a template
    return isinstance(out, dict) and (out.get("fallback") is True or out.get("ai") is False or out.get("mode") == "rules"
                                      or is_template_text(out.get(text_key) if isinstance(out.get(text_key), str) else ""))
