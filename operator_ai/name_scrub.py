"""Personal-name scrub for member-facing text (domains-v1 polish).

agent.client_net() only removes the protected list (MBang, Haynes, Fladlien, Devin). Course and SOP excerpts also name authors,
coaches, students and callers ("use Edwards' alternative proof", "as Gary Halbert said", "Sarah asked..."). Members and buyer
tenants never see any personal name, so member-side excerpts and citations go through scrub() as well.

Heuristic (no NER model on the box), tuned to over-scrub rather than leak:
  1. protected names, any case
  2. honorific + name ("Mr Smith", "Dr. Jones")
  3. "Firstname Lastname" where the first word is a common first name, or the pair follows an attribution cue
  4. a common first name on its own
  5. capitalised possessives ("Edwards'", "Halbert's") unless the word is a known non-person (platform, month, acronym...)
  6. a capitalised word after an attribution cue ("according to X", "X said", "by X", "author X")
Replacements are neutral ("the author", "the author's") so the sentence still reads."""
import re

# v5 decision 1: the product name "MBang AI" (and "MBang AI's") is the brand and stays; "MBang" as a person, MGO, Megalodon and the
# Bank-for-Bang misspelling go. brand_rule.fix_brand() first turns the misspelt product name back into the product name.
PROTECTED = re.compile(r"\bM[\s-]?Bang(?:'s|’s|s)?\b(?!\s+AI\b)|\bMGO\b|\bMegalodon(?:\s+Marketing)?\b|\bM-?Bank\b|\bJeremy(?:\s+Haynes)?(?:'s)?\b|\bHaynes(?:'s|')?\b|\bFladlien(?:'s|')?\b|\bDevin(?:'s|')?\b|\bJunior(?:'s)?\b|\bBilly(?:'s)?\b", re.I)
FIRST = set("""aaron adam adrian alan alex alexander alice alison amanda amy andrew andy angela anna anne anthony ashley ben benjamin beth bill bob
brad brandon brian bruce carl carol caroline charles charlie chris christina christopher claire colin craig dan daniel dave david dean debbie dennis
derek diana donald doug douglas ed edward elizabeth emily emma eric ethan frank fred gary george grace graham greg harry heather helen henry ian jack
jacob jake james jamie jane jason jay jeff jennifer jenny jessica jim jimmy joe john johnny jon jonathan jordan joseph josh joshua julia julie justin
karen kate katie keith kelly ken kevin kim kyle laura lauren lee leo linda lisa louise lucy luke maria mark martin mary matt matthew michael michelle
mike nathan neil nick nicole oliver olivia pat patrick paul peter phil rachel ray rebecca richard rick rob robert roger ross russell ryan sam samantha
sarah scott sean simon sophie stephen steve steven stuart sue susan tim tom tommy tony tyler victoria will william zach alex russ dan grant tai
ryan alen sabri cole iman hormozi""".split())
NOT_PERSON = set("""facebook meta google instagram youtube tiktok linkedin twitter kajabi wistia calendly zoom stripe shopify clickfunnels gohighlevel
highlevel hubspot slack whatsapp amazon apple microsoft netlify porkbun vsl vsls uk us usa eu cta ctas sop sops ai crm roas cpa cpl kpi kpis faq
monday tuesday wednesday thursday friday saturday sunday january february march april may june july august september october november december
the this that these those it its i we you they he she our your their my his her one step phase core concept principle example rule section part
course programme program offer client clients business company team brand market framework method system funnel page ad ads webinar""".split())
CUE = r"(?i:according\s+to|per|written\s+by|author|copywriter|coach|mentor|founder|ceo|legend|guru|says?|said|asked|told|wrote|teaches|taught|quoting|quotes?)"
_W = r"[A-Z][a-z]+(?:-[A-Z][a-z]+)?"

def _np(w): return w.lower().strip("'’s") not in NOT_PERSON and w.lower() not in NOT_PERSON
def scrub(text):
    t = text or ""
    if not t: return t
    from .brand_rule import fix_brand
    t = PROTECTED.sub("the author", fix_brand(t))
    t = re.sub(rf"\b(?:Mr|Mrs|Ms|Miss|Dr|Sir|Prof)\.?\s+{_W}(?:'s|’s|')?", lambda m: "the author's" if m.group(0)[-1] in "s'’" and re.search(r"(?:'s|’s|')$", m.group(0)) else "the author", t)
    def pair(m):
        a, b = m.group(1), m.group(2)
        if a.lower() in FIRST and _np(b): return "the author" + ("'s" if m.group(3) else "")
        return m.group(0)
    t = re.sub(rf"\b({_W})\s+({_W})((?:'s|’s|'))?(?=\W|$)", pair, t)
    t = re.sub(rf"(\b{CUE}\s+)({_W})(\s+{_W})?\b", lambda m: m.group(1) + "the author" if _np(m.group(2)) else m.group(0), t, flags=0)
    t = re.sub(rf"\b({_W})\s+(?=(?:said|says|asked|told|wrote|teaches|taught)\b)", lambda m: "the author " if _np(m.group(1)) else m.group(0), t)
    t = re.sub(rf"\b({_W})(?:'s|’s|s'|')(?=\W|$)", lambda m: "the author's" if _np(m.group(1)) and _np(m.group(0)) else m.group(0), t)
    t = re.sub(r"\b([A-Za-z][a-z]+)\b", lambda m: "the author" if m.group(1)[0].isupper() and m.group(1).lower() in FIRST and m.group(1).lower() not in NOT_PERSON else m.group(0), t)
    t = re.sub(r"\bthe author(?:\s+the author)+", "the author", t)
    return re.sub(r"(^|[.!?]\s+)the author", lambda m: m.group(1) + "The author", t)
