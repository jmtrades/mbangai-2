"""parity_pack@1 (methodgap-v1): done-for-you tools that close the remaining AI-mentor parity gaps. Deterministic and in-house:
no model, no network, nothing sent anywhere. Every output is a draft or a calculation the member reviews.
  digest(text, kind)          group chat / call transcript -> short + long summary, decisions, action items, open questions, readout
  grade(answers, key, rubric) assignment / exam grading: multiple choice + long-form rubric coverage -> pass/fail with feedback
  spar(idea)                  challenge an idea instead of agreeing: assumptions, tough questions, riskiest bet, 48h test, kill criteria
  closer_capacity(...)        how full closers' calendars should be; fatigue and hire triggers
  offer_ladder(...)           DIY / done-with-you / done-for-you ladder around a core offer with ascension triggers (no income claims)
  simplify(text)              plain-language pass: reading grade before/after, long sentences split, jargon swapped
  strategist                  step-by-step guided flows that will not advance until each checklist question is answered
"""
import json, math, re
from collections import Counter

VERSION = "parity_pack@1"
STOP = set("""a an the and or but if of to for in on at by with from as is are was were be been being it its this that these those i you he she we they me him her us them my your our their
morning evening afternoon quick update updates all his hers ours theirs so do does did done have has had not no yes ok okay just really very can could would should will shall may might must there here then than also too about into over
under up down out off again more most some any all each few other such only own same what which who whom when where why how get got going go lol yeah hey hi thanks thank""".split())

def _sents(text):
    t = re.sub(r"\s+", " ", text or "").strip()
    return [s.strip() for s in re.split(r"(?<=[.!?])\s+(?=[A-Z0-9\"'])", t) if len(s.strip().split()) >= 3]

def _lines(text):
    out = []
    for ln in (text or "").splitlines():
        ln = ln.strip()
        if not ln: continue
        m = re.match(r"^(?:\[?[\d:/ ,.-]{4,22}\]?\s*[-–]?\s*)?([A-Z][\w .'-]{0,30}?)\s*:\s+(.+)$", ln)
        out.append((m.group(1).strip(), m.group(2).strip()) if m else ("", ln))
    return out

def _kw(text):
    return [w for w in re.findall(r"[a-z][a-z'-]{2,}", (text or "").lower()) if w not in STOP]

DECIDE = re.compile(r"(?:^|\b)(?:(?:also|and|so|ok|okay|one more|another|final|last|big|key)[,!]?\s+)?decision(?:\s+made)?(?:\s+\w+){0,4}\s*[:\-–!,]|\b(?:decided|(?:let's|we)\s+decide\b|decide on|(?:we|all|everyone) agreed|agreed (?:to|on)|we(?:'ll| will) go with|going with|final(?:ly)? (?:call|decision)|let's go with|settled on|approved|lock(?:ed)?(?:\s+(?:that|it|this))?\s+in)\b", re.I)
# "let's decide on X — I say 20%" is a proposal, not a locked decision.
DECIDE_HEDGE = re.compile(r"\b(?:i say|i think|i(?:'m| am) thinking|maybe|perhaps|what (?:about|if)|could we|should we)\b", re.I)
ACTION = re.compile(r"\b(?:i(?:'ll| will)|we(?:'ll| will)|you(?:'ll| will)|can you|please|need to|needs to|to ?do|action|next step|by (?:monday|tuesday|wednesday|thursday|friday|tomorrow|end of (?:day|week))|deadline)\b", re.I)
DAY = r"(?:mon|tue|tues|wed|wednes|thu|thur|thurs|fri|sat|satur|sun)(?:day)?"
DUE = re.compile(r"\b(?:by|before|on|due|due by|due on|due in|in|for|aim for|until)\s+((?:(?:next|this)\s+)?" + DAY + r"|tomorrow|tonight|today|end of (?:the |this |next )?(?:day|week|month)|(?:this|next) week|\d{1,3} (?:days?|weeks?)|\d{1,2}(?:st|nd|rd|th)?(?: of)? (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)\w*)\b", re.I)

LABEL = re.compile(r"^\s*(?:(?:oh,? |and |also |anyway,? |so )*)(?:(?:also )?action(?: items?)?(?: for (?:me|you|the team))?|todo|to-do|decision(?: time)?|question(?: for (?:the )?(?:group|team|everyone))?|q|update|fyi|btw|random q|quick q|chit[- ]?chat|one thing|reminder)\s*[:\-–]\s*", re.I)
SOCIAL = re.compile(r"\b(?:weekend|netflix|tv|show|episode|series|movie|film|game|match|holiday|vacation|lunch|coffee|birthday|weather|lol|haha|😂|🎉)\b", re.I)
ACK = re.compile(r"^\s*(?:let's do (?:it|that|this)|do it|works for me|yes|yeah|yep|yup|no|nope|nah|not yet|sure|ok|okay|perfect|great|good (?:idea|point|call)|love (?:that|it)|totally|agreed?|agree|on it|will do|done|sounds good|pretty good|definitely|absolutely|haha|lol|omg yes|i vote|count me in)\b", re.I)

def _is_ack(text):
    """True only for a clear ACK. 'Sounds good but check the calendar' is a hedge, not agreement."""
    c = (text or "").strip()
    if not c or not ACK.match(c): return False
    if re.match(r"^\s*(?:no|nope|nah|not yet)\b", c, re.I): return False
    if re.search(r"\b(?:but|however|except|unless|although|though)\b", c, re.I) and len(c.split()) > 3:
        return False
    return not SOCIAL.search(c)
SOLICIT = re.compile(r"^(?:(?:hey|hi|ok|okay|so|also|quick)\b[,! ]*)?(?:ideas|any ideas|thoughts|any thoughts|what do you (?:all |guys |folks )?think|what about|how about)(?:\s+(?:for|on|about|re)\b.*)?\s*\??$", re.I)
CONFIRM_Q = re.compile(r"^(?:sound(?:s)? good|right|ok(?:ay)?|cool|deal|fair|agree(?:d)?|yes\??|yeah\??|yep\??)\s*\??$", re.I)
ASK_HELP = re.compile(r"^(?:@?[A-Z][a-z]+\s*,?\s+)?(?:any chance|free to|able to|up for)\b", re.I)
ASSISTANT = re.compile(r"\b(?:assistant|ai(?:\s+tool)?|bot|chatgpt|copilot)\b", re.I)
COMMIT = re.compile(r"\b(?:i(?:'ll| will| can (?:take|own|handle|do|lead|cover|sort|line up|set up|draft|write|create|build|book|send|get|make|prepare|reach out)| am going to|'m going to|'m on it)|on it|i've got (?:it|this))\b|^(?:not yet,? )?will (?:\w+)", re.I)

KICKOFF = re.compile(r"^(?:(?:hey|hi|hello|morning|good morning|ok|okay|alright|right)\b[^.!?]{0,25}?[,!]?\s*)?let's (?:plan|align|discuss|talk|chat|sync|kick off|go over|catch up|get started|brainstorm|figure out)\b(?![^.!?]*\b(?:by|before|due)\b)", re.I)
TAILQ = re.compile(r"\s+(?=(?:one|quick|a|another) question\b)|\s*[\U0001F300-\U0001FAFF\u2600-\u27BF]+\s*(?=[A-Z])", re.I)

def _clean(x):
    c = LABEL.sub("", x.strip()).strip(); return c[:1].upper() + c[1:] if c else c

NOT_NAMES = {"and", "also", "so", "ok", "okay", "hey", "hi", "guys", "team", "everyone", "folks", "all", "anyone", "someone", "quick", "btw"}


def _agree_names(U, j, i, sp, window=4):
    """Speakers who ACK the utterance at j. Stops if a new decision, new question, or substantive non-ACK appears first.
    A lock-in that is also an ACK ("yes, let's lock that in") counts as agreement, not an interrupt."""
    out = []
    for (i2, s2, x) in U[j + 1:j + 1 + window]:
        if i2 <= i or s2 == sp: continue
        c2 = _clean(x)
        if not c2: continue
        is_ack = _is_ack(c2)
        if (DECIDE.search(c2) or re.match(r"^\s*decision\b", c2, re.I)) and not is_ack:
            break
        if c2.rstrip().endswith("?") and len(c2.split()) >= 4:
            break
        if is_ack:
            out.append(s2); continue
        if len(c2.split()) > 5:
            break
    return out

def digest(text, kind="group"):
    """Summarise a group chat export or a call transcript. Extractive and sentence-level (only sentences that were actually said,
    attributed to the person who said them), so nothing is invented. Decisions, action items and questions are separate lists."""
    if not (text or "").strip() or len((text or "").split()) < 12: raise ValueError("Paste the chat export or call transcript (a few lines at least).")
    L = _lines(text); speakers = Counter(s for s, _ in L if s); names = {s.split()[0].lower(): s for s in speakers}
    U = []   # (msg index, speaker, sentence)
    for i, (sp, m) in enumerate(L):
        # Keep "discount... 20% off?" together: don't split on ellipsis.
        m_ = re.sub(r"\.{3,}", "…", m)
        parts = [p.strip().replace("…", "...") for p in re.split(r"(?<=[.!?])\s+", m_) if p.strip()] or [m]
        U += [(i, sp, p) for p in parts]
    freq = Counter(w for _, _, u in U for w in _kw(_clean(u)) if "'" not in w and w not in ("action", "item", "items", "decision", "question"))
    def score(u):
        k = [w for w in _kw(u) if w in freq]; return sum(freq[w] for w in set(k)) / (1 + math.log(1 + len(k))) if len(k) >= 3 else 0
    decisions, actions, questions, ideas, used = [], [], [], [], set()
    for j, (i, sp, u) in enumerate(U):
        c = _clean(u); low = c.lower()
        if not c: continue
        if re.match(r"^(?:due|aim for|by|deadline)\b", low) and len(c.split()) <= 6 and actions and actions[-1]["owner"] in (sp, *[a for a in names.values()]) and not actions[-1]["due"]:
            d = DUE.search(c) or re.search(r"(" + DAY + r"|tomorrow|tonight|today)", c, re.I)
            if d and any(i2 == i for i2, _, _ in U[max(0, j - 2):j]): actions[-1]["due"] = d.group(1); continue
        if COMMIT.search(c) and c.rstrip().endswith("?") and not re.match(r"^(?:who|what|when|where|why|how|which|can you|could you)\b", low):
            c = c.rstrip("?").rstrip() + "."
        # Labelled decisions that happen to end with "?" ("let's decide on the promo - 20% off?")
        # LABEL may strip "Decision time -" from c; still honour the raw label on u.
        if (DECIDE.search(c) or re.match(r"^\s*decision(?:\s+time)?\s*[:\-–!,]", u, re.I) or re.match(r"^\s*decision(?:\s+made)?\b", u, re.I)) and c.rstrip().endswith("?"):
            agree = _agree_names(U, j, i, sp)
            what = c.rstrip("?").rstrip() + ("." if not c.rstrip("?").endswith((".", "!")) else "")
            if agree:
                what = what.rstrip(".") + " → agreed by " + ", ".join(sorted(set(agree)))
            decisions.append({"who": sp, "what": what[:240]}); used.add(j); continue
        if c.rstrip().endswith("?"):
            if re.search(r"\bdue\b", low) and actions and actions[-1]["owner"] == sp and not actions[-1]["due"]:
                d = DUE.search(c)
                if d: actions[-1]["due"] = d.group(1); continue
            req = re.search(r"\b(?:can|could|would) you\b", c, re.I)
            voc = re.match(r"^(?:(?i:and|also|so|ok|okay) )?@?([A-Z][a-z]+)\s*,?\s+(?:can|could|would) you\b", c) or \
                re.match(r"^(?:(?i:and|also|so|ok|okay) )?@?([A-Z][a-z]+)\s*,?\s+you (?:follow|send|call|draft|check|book|handle|take|do|update)\b", c)
            if voc and voc.group(1).lower() in names and not req: req = voc
            if req and len(c.split()) >= 4 and not re.match(r"^(?:who|what|when|where|why|how|which)\b", low):
                vn = voc.group(1) if voc and voc.group(1).lower() not in NOT_NAMES else ""
                ow = names.get(vn.lower(), vn) if vn else None        # "And Lisa, can you check...": Lisa owns it even if she isn't in the chat
                nxt = next((s2 for _, s2, _ in U[j + 1:j + 4] if s2 and s2 != sp), "")
                task = re.sub(r"^(?:(?i:and|also|so|ok|okay)\s+)?@?(?:[A-Z][a-z]+\s*,?\s+)?(?i:can|could|would)\s+you\s+(?:please\s+)?", "", c).rstrip("?").strip()
                task = (task[:1].upper() + task[1:]) if task and task != c else c
                if ASSISTANT.search(c) or (ow or nxt or "").lower() in ("assistant", "ai", "bot"):
                    questions.append({"who": sp, "question": c[:240], "answered": False}); used.add(j); continue   # ask to the AI, not a team action
                d = DUE.search(c); actions.append({"owner": ow or nxt or "unassigned", "task": task[:240], "due": d.group(1) if d else "", "req": i, "by": sp}); used.add(j); continue
            # Solicits / confirm-tags / help-asks are never decisions (even if someone ACKs below).
            if SOCIAL.search(c) or SOLICIT.match(low) or CONFIRM_Q.match(low) or ASK_HELP.match(c):
                if CONFIRM_Q.match(low) and decisions:
                    # "Sound good?" after a decision is just confirmation — attach ACK names, don't add a new decision
                    agree = _agree_names(U, j, i, sp, window=3)
                    if agree and "→ agreed" not in decisions[-1]["what"]:
                        decisions[-1]["what"] = decisions[-1]["what"].rstrip(".") + " → agreed by " + ", ".join(sorted(set(agree)))
                continue
            agree = _agree_names(U, j, i, sp)
            prior = " ".join(_clean(x) for _, _, x in U[max(0, j - 2):j])
            offer_q = bool(re.search(r"%|£|\$|\boff\b|\bpromo\b|\bdiscount\b", low)) or bool(re.search(r"\bneed to decide\b|\bdecide on\b", prior, re.I))
            short_prop = (len(c.split()) <= 8 and offer_q
                          and not re.match(r"^(?:who|what|when|where|why|how|which|did|does|is|are|has|have|anyone|quick question)\b", low))
            real_prop = (bool(re.search(r"\b(?:should we|shall we|do we|can we)\b", low)) and len(c.split()) >= 5
                         and not SOLICIT.match(low) and not re.match(r"^quick question\b", low))
            if (real_prop or short_prop) and (agree or re.search(r"\bi vote yes\b", low)) and not SOCIAL.search(c):
                selfv = re.search(r"\bi vote yes\b", low) or any(s2 == sp and i2 == i and re.search(r"\bi vote (?:yes|for it)\b", x, re.I) for (i2, s2, x) in U[j + 1:j + 2])
                who = sorted(set(([sp] if selfv else []) + agree)); what = c
                if actions and actions[-1].get("_i") == i and re.search(r"\bneed to decide\b", actions[-1]["task"], re.I):
                    what = f"{actions.pop()['task'].rstrip('.')}: {c}"
                elif re.search(r"\bneed to decide\b|\bdecide on\b", prior, re.I) and short_prop:
                    what = f"{prior.rstrip('.')}: {c}"
                for i2, s2, x2 in U[j + 1:j + 4]:
                    c2 = _clean(x2)
                    if DECIDE.search(c2) or re.match(r"^\s*(?:okay\s+|yes[!.,]?\s*)?decision\b", c2, re.I):
                        what = c2; break
                decisions.append({"who": sp, "what": f"{what} → agreed by {', '.join(who)}"}); continue
            if SOCIAL.search(c) or re.match(r"^(?:what do you (?:all |guys )?think|thoughts|any thoughts|ideas|any ideas|right|agreed|ok|okay)\s*\??$", low): continue
            if len(c.split()) >= 4 or re.search(r"\bdue\b", low):
                later = [(s2, x) for (i2, s2, x) in U[j + 1:] if i2 > i and s2 != sp and not x.rstrip().endswith("?")][:3]
                qk = {w for w in _kw(c) if len(w) > 3}
                overlap = [len(qk & set(_kw(x))) for _, x in later[:2]]
                ack_hit = bool(later and ACK.match(_clean(later[0][1])) and not COMMIT.search(_clean(later[0][1])))
                # A later "I'll design the promo" shares one word with "mini session promo?" — that is NOT an answer.
                answered = ack_hit or any(n >= 2 for n in overlap)
                if re.search(r"\bshould we\b|\bshall we\b", low) and not ack_hit:
                    answered = False   # open proposals stay open unless someone clearly ACKs
                if not (re.search(r"\bdue\b", low) and answered): questions.append({"who": sp, "question": c[:240], "answered": answered})
            continue
        if DECIDE.search(c) or re.match(r"^\s*decision\s*[:\-–!,]", u, re.I):
            # Hedge ("let's decide — I say 20%") is a proposal, not a lock-in.
            if DECIDE_HEDGE.search(c) and not re.match(r"^\s*decision(?:\s+made)?\b", c, re.I) and not re.search(r"\bagreed (?:to|on)\b|\block(?:ed)?(?:\s+(?:that|it|this))?\s+in\b", c, re.I):
                ideas.append({"who": sp, "idea": c[:240]}); continue
            what = c
            bare = bool(re.match(r"^(?:(?:ok|okay|cool|great|perfect|yes|yeah)[,!. ]*)*(?:decided|decision made)\.?$", c, re.I))
            lock_only = bool(re.match(r"^(?:(?:yes|yeah|yep|ok|okay|sure|great|perfect)[,!. ]*)*(?:let's |we )?(?:lock(?:ed)?(?:\s+(?:that|it|this))?\s+in|go with that)\.?$", c, re.I))
            if (bare or lock_only) and decisions:
                if sp not in decisions[-1]["what"]:
                    decisions[-1]["what"] = decisions[-1]["what"].rstrip(".") + f" → confirmed by {sp}"
                used.add(j); continue
            if decisions and re.search(r"\bshould we\b|\blet's decide\b|\bshall we\b|decision time\b", decisions[-1]["what"], re.I):
                prior = decisions[-1]["what"]
                prior_kw = set(_kw(prior)) - {"should", "decide", "decision", "time", "ads", "yes", "vote"}
                new_kw = set(_kw(what))
                # Prefer the richer topic statement; short lock-ins only confirm.
                if bare or lock_only or (len(what.split()) <= 10 and len(prior_kw - new_kw) >= 2):
                    if sp not in prior:
                        decisions[-1]["what"] = prior.rstrip(".") + f" → locked by {sp}"
                else:
                    decisions[-1] = {"who": sp, "what": what[:240]}
            else:
                decisions.append({"who": sp, "what": what[:240]})
            used.add(j)
            if re.search(r"\bdecision made\b", c, re.I):
                # Concrete "decision made" supersedes earlier "let's decide…" soft proposals (even if they already had a %)
                decisions[:] = [d for d in decisions[:-1] if not re.search(r"\blet's (?:also )?decide\b|\bshould we\b", d["what"], re.I)] + decisions[-1:]
            continue
        voc = re.match(r"^(?:(?i:and|also|so|ok|okay) )?@?([A-Z][a-z]+)\s*,\s+(.+)$", c)
        if voc and voc.group(1).lower() in names and re.search(r"\b(?:please|follow up|send|draft|call|post|book|update|check|make|set up|handle|write|create|review|by \w+)\b", c, re.I):
            d = DUE.search(c); actions.append({"owner": names[voc.group(1).lower()], "task": (voc.group(2)[:1].upper() + voc.group(2)[1:])[:240], "due": d.group(1) if d else ""}); used.add(j); continue
        if KICKOFF.match(c): continue
        tb = re.match(r"^let's (?:touch base|regroup|reconvene|meet again|check in|sync again|catch up)\b.*?\b((?:next|this)\s+" + DAY + r"|tomorrow|next week|" + DAY + r")\b", c, re.I)
        if tb: decisions.append({"who": sp, "what": f"Next check-in: {tb.group(1)}"}); used.add(j); continue
        tp = re.match(r"^([A-Z][a-z]+)\s+(?:will|is going to|is on|to)\s+(.{6,})$", c)
        if tp and tp.group(1).lower() in names:
            d = DUE.search(c); t2 = tp.group(2).rstrip(".!"); actions.append({"owner": names[tp.group(1).lower()], "task": t2[:1].upper() + t2[1:], "due": d.group(1) if d else ""}); used.add(j); continue      # "Hey team, let's align on the Q3 campaign" frames the chat; it is not an idea or a task
        if COMMIT.search(c) and not re.search(r"\bif (?:someone|anyone|nobody)\b|\bif (?:we|you|they|the team) (?:decide|go ahead|go with|agree|approve|want|need)\b", c, re.I):
            c = TAILQ.split(c)[0].strip() or c     # "On it next week 😅 One question though - should we..." -> the commitment only
            d = DUE.search(c) or re.search(r"\b(tonight|tomorrow|today|this week|next week)\b", c, re.I)
            task = c
            core_ = re.sub(r"^(?:sure|yes|yep|ok|okay|sure thing|no problem|will do)[,!. ]+", "", low)
            pend = next((a for a in reversed(actions[-3:]) if a.get("req") is not None and a["owner"] == sp and i - a["req"] <= 3), None)
            if pend and (core_ != low or re.search(r"\b(?:that|those|it|them|the page|this)\b", low)):
                if d and not pend["due"]: pend["due"] = d.group(1)          # "Sure, I'll get the page ready by Friday" answers the request above
                used.add(j); continue
            if re.match(r"^(?:i(?: can|'ll| will) (?:take|own|handle|do|lead|cover|sort) (?:that|it|this)|on it[.!]?$|i've got (?:it|this))", core_) and len(c.split()) <= 8:
                back = [(k2, x) for k2, (i2, s2, x) in reversed(list(enumerate(U[max(0, j - 4):j], max(0, j - 4)))) if s2 != sp]
                prev = next((x for _, x in back if x.rstrip().endswith("?") or re.search(r"\b(?:need to|needs to|should|must)\b", x, re.I)), back[0][1] if back else "")
                if any(a["owner"] == sp for a in actions[-2:]): continue   # "sure, on it" confirms the request already listed for them
                wq = re.search(r"\bwho(?:'s| is)?\s+(?:owns?|owning|handles?|handling|takes?|taking|doing|does|updating|updates|can (?:own|take|do|handle))\s+(.+?)\?*$", _clean(prev), re.I) if prev else None
                if wq:
                    verb = re.search(r"\bwho(?:'s| is)?\s+(\w+)", _clean(prev), re.I).group(1).lower()
                    verb = {"owns": "Own", "own": "Own", "owning": "Own", "handles": "Handle", "handling": "Handle", "takes": "Take", "taking": "Take", "updating": "Update", "updates": "Update"}.get(verb, "Do")
                    task = f"{verb} {wq.group(1).rstrip('?. ')}"
                    for q in questions:
                        if q["question"] == _clean(prev)[:240]: q["answered"] = True
                elif prev: task = f"{c} (re: {_clean(prev)[:120]})"
            actions.append({"owner": sp or "unassigned", "task": task[:300], "due": d.group(1) if d else ""}); used.add(j); continue
        if (re.search(r"\b(?:we|you) (?:need to|needs to|must|have to)\b", c, re.I) and len(c.split()) >= 5
            and not re.search(r"\b(?:need to|needs to) (?:plan|discuss|align|talk|figure|decide|think)\b", c, re.I)) or \
           (re.search(r"\blet's (?!do (?:it|this))\w+", c, re.I) and DUE.search(c) and not SOCIAL.search(c)):     # "let's finalise the calendar by Wed"
            d = DUE.search(c); actions.append({"owner": "unassigned (raised by " + (sp or "someone") + ")", "task": c[:240], "due": d.group(1) if d else "", "_i": i}); used.add(j)
        elif re.search(r"\b(?:we|you) should\b|\blet's\b|\bmaybe\b|\bwhat if\b", c, re.I) and len(c.split()) >= 5 and not re.search(r"\blet's do (?:it|this)\b", c, re.I) and not SOCIAL.search(c):
            # "Agreed. Also let's update the website…" / "Agreed, we should target X" = decision, not a soft idea.
            if re.match(r"^(?:agreed|yes|yeah|yep|sounds good|perfect|great|cool)[,!. ]+", low) and re.search(r"\b(?:let's|we (?:should|will|'ll)|we(?:'ll| will) go)\b", low):
                decisions.append({"who": sp, "what": c[:240]}); used.add(j); continue
            ideas.append({"who": sp, "idea": c[:240]})
    _names = {str(s).lower() for s in speakers}   # live 300: a call summary listed 'Themes: stuck, send, mike, jumping, ...' (speaker names and filler)
    themes = [w for w, _ in freq.most_common(30) if len(w) > 3 and w.lower() not in _names][:8]; top = set(themes[:10])
    plain = [(_clean(u), sp) for k, (i, sp, u) in enumerate(U) if not _clean(u).endswith("?") and not SOCIAL.search(u) and not ACK.match(_clean(u) + " ") or (len(_clean(u).split()) > 6 and not SOCIAL.search(u) and not _clean(u).endswith("?"))]
    ranked = sorted(range(len(plain)), key=lambda k: -score(plain[k][0]))
    keep = [k for k in ranked if score(plain[k][0]) > 0 and top & set(_kw(plain[k][0]))]
    short = [d["what"] for d in decisions[:2]]
    short += [plain[k][0] for k in sorted(keep[:4]) if plain[k][0] not in short][:3 - len(short)]
    long_ = [plain[k][0] for k in sorted(keep[:10])]
    nd, na, nq = len(decisions), len(actions), sum(1 for q in questions if not q["answered"])
    readout = (f"Here's the {'call' if kind == 'call' else 'group'} summary. " + " ".join(short) +
               (f" {nd} decision{' was' if nd == 1 else 's were'} made." if nd else "") +
               (f" There {'is' if na == 1 else 'are'} {na} action item{'' if na == 1 else 's'}." if na else "") +
               (f" {nq} question{' still needs' if nq == 1 else 's still need'} an answer." if nq else ""))
    return {"version": VERSION, "kind": kind, "messages": len(L), "speakers": dict(speakers.most_common(12)), "themes": themes,
            "short": short, "long": long_, "decisions": decisions[:15], "actions": [{"owner": a["owner"], "task": a["task"], "due": ("in " + a["due"]) if re.match(r"^\d+ (?:days?|weeks?)$", a["due"] or "") else a["due"]} for a in actions[:25]],
            "open_questions": [q for q in questions if not q["answered"]][:15], "ideas": ideas[:10], "answered_questions": sum(1 for q in questions if q["answered"]),
            "readout": readout[:1500], "note": "Built only from what was said; nothing added. Owners come from who said it or who was asked; check before sharing."}

def digest_markdown(r):
    L = [f"## {'Call' if r['kind'] == 'call' else 'Group chat'} summary ({r['messages']} messages)", "", "**In short**"] + [f"- {s}" for s in r["short"]]
    if r["themes"] and r["kind"] != "call": L += ["", "**Themes:** " + ", ".join(r["themes"])]   # live 300: a keyword list adds nothing to a two-person call
    L += ["", "**Decisions**"] + ([f"- {d['what']}" + (f" ({d['who']})" if d["who"] else "") for d in r["decisions"]] or ["- none recorded"])
    L += ["", "**Action items**", "| Owner | Task | Due |", "|---|---|---|"] + ([f"| {a['owner']} | {a['task']} | {a['due'] or '-'} |" for a in r["actions"]] or ["| - | none recorded | - |"])
    if r.get("ideas"): L += ["", "**Ideas raised (not yet agreed)**"] + [f"- {x['idea']}" + (f" ({x['who']})" if x["who"] else "") for x in r["ideas"]]
    L += ["", "**Questions still open**"] + ([f"- {q['question']}" + (f" ({q['who']})" if q["who"] else "") for q in r["open_questions"]] or ["- none"])
    L += ["", "**Longer summary**"] + [f"- {s}" for s in r["long"]]
    L += ["", "**Read-aloud version** (send it to voice for an audio note):", "", "> " + r["readout"], "", f"_{r['note']}_"]
    return "\n".join(L) + "\n"

# ------------------------------------------------------------------ grading
def _norm(s): return re.sub(r"[^a-z0-9 ]", "", (s or "").lower()).strip()

def grade(answers, key=None, rubric=None, pass_mark=70):
    """answers: {qid: answer}; key: {qid: correct option} for multiple choice; rubric: {qid: {"points": [..required ideas..], "min_words": n}}.
    Score = % of available marks. Long-form marks = share of required ideas present (keyword overlap), so the grader explains each miss."""
    answers = answers or {}; key = key or {}; rubric = rubric or {}
    if not answers or not (key or rubric): raise ValueError("Send the answers plus an answer key (multiple choice) and/or a rubric (long form).")
    rows, got, avail = [], 0.0, 0.0
    for q, corr in key.items():
        a = str(answers.get(q, "")).strip(); ok = _norm(a)[:1] == _norm(str(corr))[:1] if len(_norm(str(corr))) == 1 else _norm(a) == _norm(str(corr))
        avail += 1; got += ok
        rows.append({"q": q, "type": "choice", "answer": a or "(blank)", "ok": ok, "marks": f"{int(ok)}/1", "feedback": "" if ok else f"Correct answer: {corr}."})
    for q, rb in rubric.items():
        a = str(answers.get(q, "")); aw = set(_kw(a)); pts = rb.get("points") or []; hit, miss = [], []
        for p in pts:
            pw = [w for w in _kw(p) if len(w) > 3] or _kw(p)
            (hit if pw and sum(1 for w in pw if w in aw or any(x.startswith(w[:5]) for x in aw)) >= max(1, math.ceil(len(pw) * .5)) else miss).append(p)
        share = len(hit) / max(1, len(pts)); short = len(a.split()) < int(rb.get("min_words") or 0)
        if short: share *= .5
        m = float(rb.get("marks") or 3); avail += m; got += share * m
        fb = ([f"Covered: {', '.join(hit)}."] if hit else []) + ([f"Missing: {', '.join(miss)}."] if miss else []) + (["Too short; explain your reasoning in full sentences."] if short else [])
        rows.append({"q": q, "type": "long", "answer": a[:300] or "(blank)", "ok": share >= .7, "marks": f"{share * m:.1f}/{m:g}", "feedback": " ".join(fb)})
    pct = round(100 * got / max(1e-9, avail))
    return {"version": VERSION, "score": pct, "passed": pct >= pass_mark, "pass_mark": pass_mark, "rows": rows,
            "next": "Passed. Move on to the next module." if pct >= pass_mark else "Not yet. Review the material for the missed points, then resubmit."}

def grade_markdown(r):
    L = [f"## Assignment result: {r['score']}% ({'PASS' if r['passed'] else 'NOT YET'}; pass mark {r['pass_mark']}%)", "", "| Q | Marks | Feedback |", "|---|---|---|"]
    L += [f"| {x['q']} | {x['marks']} | {x['feedback'] or 'Correct.'} |" for x in r["rows"]]
    return "\n".join(L + ["", r["next"]]) + "\n"

# ------------------------------------------------------------------ sparring partner
SPAR = [(r"\b(?:everyone|everybody|all (?:businesses|people|owners)|any business|anyone)\b", "Audience too broad", "Who exactly buys first? Name one type of buyer with one urgent problem."),
        (r"\bno (?:competition|competitors|one else)\b|\bnobody (?:else )?(?:does|offers)\b", "Assumes no competition", "What do buyers use today instead, even a spreadsheet or doing nothing? That is your competitor."),
        (r"\b(?:will|would) (?:definitely|easily|surely)\b|\bguaranteed?\b|\bcan't fail\b|\bno[- ]brainer\b", "Certainty without evidence", "What have you seen that proves it, rather than what you expect?"),
        (r"\b(?:viral|go viral|organic(?:ally)? (?:only|alone))\b", "Relies on reach you don't control", "What's the paid or direct-outreach plan if posts don't take off?"),
        (r"\b(?:cheap(?:er|est)?|lowest price|undercut)\b", "Competing on price", "Why would a buyer choose you if someone undercuts you tomorrow?"),
        (r"\b(?:app|software|platform|saas)\b", "Build before demand", "Could you sell it manually (done-for-you) before building anything?"),
        (r"\b(?:quit|all[- ]in|everything into|life savings|loan)\b", "High personal risk", "What's the smallest version you could test without betting everything?")]
GENERIC_Q = ["Who has already paid for something like this, and how do you know?", "What has to be true for this to work, and which of those is least proven?",
             "What's the one number that tells you it's working within two weeks?", "Why now? What changed that makes buyers act this month?",
             "What would make you stop, and by when?"]

def spar(idea):
    """Push back on an idea instead of agreeing with it. Returns assumptions it rests on, the hard questions, the riskiest bet, a cheap 48-hour test
    and kill criteria. Neutral, specific, never discouraging for its own sake."""
    t = (idea or "").strip()
    if len(t.split()) < 6: raise ValueError("Describe the idea in a sentence or two: what you'll sell, to whom, and how you'll get buyers.")
    flags = [(lab, q) for rx, lab, q in SPAR if re.search(rx, t, re.I)]
    has_num = bool(re.search(r"\d", t)); has_who = bool(re.search(r"\bfor\s+\w+|\btarget(?:ing)?\b|\baudience\b|\bclients?\b|\bcustomers?\b|\bowners?\b", t, re.I))
    has_chan = bool(re.search(r"\b(?:ads?|outreach|dm|email|webinar|youtube|instagram|tiktok|linkedin|referral|seo|cold call)\b", t, re.I))
    has_price = bool(re.search(r"[£$€]\s?\d|\bprice\b|\bper month\b|\b/mo\b|\bfee\b", t, re.I))
    assumptions = [x for x, ok in (("A specific buyer exists and feels the problem now", has_who), ("You can reach them at a cost that works", has_chan),
                                   ("They'll pay your price", has_price), ("Results can be measured quickly", has_num)) if True]
    gaps = [lab for lab, ok in (("who it's for", has_who), ("how you'll reach buyers", has_chan), ("the price", has_price), ("any number or target", has_num)) if not ok]
    qs = [q for _, q in flags] + [q for q in GENERIC_Q if q not in [x for _, x in flags]]
    riskiest = flags[0][0] if flags else ("Unclear " + gaps[0]) if gaps else "Demand at your price"
    test = ("Write a one-paragraph offer and send it to 20 people who fit the buyer. Count replies and calls booked in 48 hours. "
            "If you run ads, cap the test budget in advance and approve it yourself before anything goes live.")
    kill = ["Fewer than 2 of 20 ideal buyers ask for a call", "Nobody agrees to a price or a paid pilot after 5 calls", "Cost to get a call is above what one client is worth to you"]
    return {"version": VERSION, "verdict": "Promising, but untested" if not flags else f"Worth testing once you fix: {', '.join(l for l, _ in flags[:3])}",
            "flags": [{"issue": l, "question": q} for l, q in flags], "missing": gaps, "assumptions": assumptions, "questions": qs[:7],
            "riskiest": riskiest, "test_48h": test, "kill_criteria": kill}

def spar_markdown(r):
    L = [f"## Pressure test: {r['verdict']}", "", "I'm not going to just agree with you; here's where this could break."]
    if r["flags"]: L += ["", "**Weak spots**"] + [f"- **{f['issue']}:** {f['question']}" for f in r["flags"]]
    if r["missing"]: L += ["", "**Not stated yet:** " + ", ".join(r["missing"])]
    L += ["", f"**Riskiest assumption:** {r['riskiest']}", "", "**Answer these before you spend money**"] + [f"{i}. {q}" for i, q in enumerate(r["questions"], 1)]
    L += ["", f"**48-hour test:** {r['test_48h']}", "", "**Stop or rethink if**"] + [f"- {k}" for k in r["kill_criteria"]]
    return "\n".join(L) + "\n"

# ------------------------------------------------------------------ closer capacity
def closer_capacity(booked_per_week, closers, days_per_week=5, max_calls_per_day=6, show_rate=None, target_util=(0.6, 0.8)):
    """How full should closers' calendars be? Rule of thumb used here (editable): a closer stays sharp at up to ~6 calls a day and
    should sit 60-80% booked so there's room for same-day calls. Shows / day comes from the show rate when given."""
    b = float(booked_per_week); c = max(1, int(closers)); dpw = max(1, int(days_per_week)); cap = c * dpw * max_calls_per_day
    if b < 0: raise ValueError("Booked calls can't be negative.")
    sr = None if show_rate in (None, "") else float(str(show_rate).rstrip("%")) / (100 if float(str(show_rate).rstrip("%")) > 1 else 1)
    util = b / cap; per_day = b / (c * dpw); shows = per_day * sr if sr is not None else None
    lo, hi = target_util
    if util > 1: status, do = "over capacity", f"Hire or add a closer now; you need {math.ceil(b / (dpw * max_calls_per_day * hi))} closers to sit at {int(hi*100)}%."
    elif util > hi: status, do = "fatigue risk", "Calendars are too full for quality calls. Start hiring the next closer and protect breaks between calls."
    elif util < lo: status, do = "under-used", "Closers have spare time: push more booked calls (show-up reminders, more ad volume) before hiring anyone."
    else: status, do = "healthy", "Good range. Plan the next hire when you sit above 80% for two weeks in a row."
    return {"version": VERSION, "capacity_per_week": cap, "utilisation": round(util * 100, 1), "calls_per_closer_day": round(per_day, 1),
            "shows_per_closer_day": round(shows, 1) if shows is not None else None, "status": status, "do": do,
            "closers_needed_at_target": max(1, math.ceil(b / (dpw * max_calls_per_day * hi))) if b else 1,
            "assumptions": f"{max_calls_per_day} calls a day max per closer, {dpw} days a week, target {int(lo*100)}-{int(hi*100)}% booked. Change these if your calls are longer."}

def capacity_markdown(r):
    L = [f"## Closer capacity: {r['status']} ({r['utilisation']}% booked)", "", f"- Capacity: {r['capacity_per_week']} calls a week",
         f"- Booked per closer per day: {r['calls_per_closer_day']}"] + ([f"- Shows per closer per day: {r['shows_per_closer_day']}"] if r["shows_per_closer_day"] is not None else [])
    L += [f"- Closers needed at target: {r['closers_needed_at_target']}", "", f"**Do:** {r['do']}", "", f"_{r['assumptions']}_"]
    return "\n".join(L) + "\n"

# ------------------------------------------------------------------ offer ladder
SERVICE_RX = re.compile(r"\b(?:roof\w*|restoration|install\w*|repair\w*|clean\w*|treatment|whitening|implants?|dental|dentist|clinic|practice|photograph\w*|wedding|agency|seo|landscap\w*|plumb\w*|electric\w*|builder|construction|renovation|kitchen|bathroom|salon|spa|physio\w*|legal|accounting|bookkeeping|done[- ]for[- ]you|managed|management|retainer|service|repairs?)\b", re.I)
EDU_RX = re.compile(r"\b(?:course|coaching|programme|program|mentorship|mastermind|membership|academy|bootcamp|challenge|workshop|cohort|lessons?|tutoring|class(?:es)?)\b", re.I)

def offer_kind(core, context=""):
    """'service' for businesses that deliver the work (roofing, dental, agencies), else 'education' (courses, coaching, programmes)."""
    if SERVICE_RX.search(core or ""): return "service"
    if EDU_RX.search(core or ""): return "education"
    return "service" if SERVICE_RX.search(context or "") else "education"

def _first_step(ctx):
    t = (ctx or "").lower()
    if re.search(r"physio|clinic|dental|dentist|chiro|therap|health|practice", t): return "a first assessment or consultation"
    if re.search(r"roof|plumb|electric|build|renovat|kitchen|bathroom|landscap|clean|repair|install", t): return "an on-site inspection with a written assessment"
    if re.search(r"agency|seo|marketing|ads|audit", t): return "a paid audit or strategy session"
    if re.search(r"photo|wedding|video", t): return "a short paid planning session"
    return "a short paid consultation or written plan"

def offer_ladder(core, price=None, audience="", context="", entry_price=""):
    """Build a value ladder around the core offer: a low-ticket DIY entry, the core done-with-you programme and a done-for-you tier,
    with what each includes, price bands relative to the core price, and when to offer the next step. No income or results claims."""
    core = (core or "").strip()
    if len(core) < 4: raise ValueError("Tell me the core offer (what you sell now) and, ideally, its price.")
    p = None
    if price not in (None, ""):
        m = re.search(r"[\d,.]+\s*k?", str(price).lower())
        if m:
            v = m.group(0).replace(",", "").strip(); p = float(v[:-1]) * 1000 if v.endswith("k") else float(v)
    cur = next((x for x in "£$€" if x in str(price or "")), "")
    def band(lo, hi):
        rel = f"{lo:g}-{hi:g}x your core price" if lo >= 1 else f"{lo*100:g}-{hi*100:g}% of your core price"
        return f"suggested {cur}{int(round(p * lo, -1)):,}-{cur}{int(round(p * hi, -1)):,} ({rel})" if p else f"suggested {rel}"
    who = audience or "your buyers"
    kind = offer_kind(core, context)
    if kind == "service":
        C = core[0].upper() + core[1:]
        tiers = [{"tier": "Entry (small first step)", "what": f"Suggested: a low-cost first step tied to {core} (for example {_first_step(context + ' ' + core)}), credited against {core} if they go ahead.", "price": band(.03, .12),
                  "purpose": "Gets you in the door and shows how you work, with low risk for the buyer.", "next": f"Offer {core} once the assessment shows what needs doing."},
                 {"tier": "Core (the main job)", "what": f"{C} as you deliver it now, with a clear scope, timeline and one named point of contact.", "price": cur + f"{int(p):,}" if p else "your current price",
                  "purpose": "Your main offer and where most revenue comes from.", "next": "Offer the premium option at quote stage for buyers who want more cover or less hassle."},
                 {"tier": "Premium (core plus ongoing care)", "what": f"Suggested: {core} plus extras you choose, for example priority booking, a follow-up check-in and a written aftercare plan (set the terms yourself).", "price": band(1.3, 1.8),
                  "purpose": "For buyers who want peace of mind and will pay for it.", "next": "Offer a yearly care or maintenance plan after the job is signed off."}]
        if entry_price: tiers[0]["price"] = f"{entry_price} (your figure)"
        if re.search(r"\b(?:two|2)\s+upsells?\b|\bupsells?\b.{0,20}\b(?:two|2)\b", context or "", re.I):
            tiers.insert(2, {"tier": "Upsell 1 (add-on at quote)", "what": f"Suggested: a one-off add-on sold with {core} (for example a premium material upgrade or same-week start), priced as a clear extra.", "price": band(.15, .35),
                             "purpose": "Raises average order value without changing the core job.", "next": f"Offer the premium ongoing-care tier after {core} is booked."})
            tiers[3]["tier"] = "Upsell 2 (premium / ongoing)"
        return {"version": VERSION, "core": core, "audience": who, "kind": kind, "tiers": tiers,
                "rules": ["Each step up should save the buyer time, risk or hassle, not just add extras.", "Credit the entry step against the main job so it never feels like a fee to get a quote.",
                          "Only include aftercare or checks you can actually deliver.", "Never promise income or specific results at any tier."]}
    tiers = [{"tier": "Entry (DIY)", "what": f"Suggested: a short self-serve version of {core}, for example templates, a recorded walkthrough and a checklist.", "price": band(.01, .05),
              "purpose": "Lets buyers try your method cheaply and self-select.", "next": "Offer the core programme once they finish the first module or get a first small result."},
             {"tier": "Core (done with you)", "what": f"{core[0].upper() + core[1:]} with live calls, feedback on their work and accountability.", "price": cur + f"{int(p):,}" if p else "your current price",
              "purpose": "Your main offer; where most results come from.", "next": "Offer done-for-you when they're short on time, or a renewal once the main outcome is reached."},
             {"tier": "Premium (done for you)", "what": f"Suggested: your team does the {core.split()[0] if len(core.split()) < 3 else 'core'} work for them, with a weekly update.", "price": band(2, 4),
              "purpose": "For buyers with budget and no time.", "next": "Retainer or renewal after the first 90 days, based on real results."}]
    if entry_price: tiers[0]["price"] = f"{entry_price} (your figure)"
    return {"version": VERSION, "core": core, "audience": who, "kind": kind, "tiers": tiers,
            "rules": ["Each step up should save the buyer time or effort, not just add content.", "Offer the next step after a result, not before.",
                      "Keep the entry offer simple; one outcome, one format.", "Never promise income or specific results at any tier."]}

def ladder_markdown(r):
    L = [f"## Offer ladder around: {r['core']}", "", "_Suggested tiers and price bands (anything marked 'suggested' is a starting idea, not something you told me); change them to match what you actually deliver._", "", "| Tier | What they get | Price | Why it exists | When to offer the next step |", "|---|---|---|---|---|"]
    L += [f"| {t['tier']} | {t['what']} | {t['price']} | {t['purpose']} | {t['next']} |" for t in r["tiers"]]
    return "\n".join(L + ["", "**Rules**"] + [f"- {x}" for x in r["rules"]]) + "\n"

# ------------------------------------------------------------------ comment-to-DM sequence (drafts only)
KW_STOP = {"the", "my", "our", "and", "for", "with", "your", "free", "guide", "a", "an", "to", "of", "in", "on", "programme", "program", "course"}
def comment_dm(offer, keyword="", audience="", link_label=""):
    """Draft an Instagram comment-to-DM flow: one trigger keyword, the post CTA, public reply variants and a 3-step DM sequence
    (deliver, qualify, invite), with rules. Drafts only: sending needs the member's Instagram connection and their approval of each step."""
    offer = (offer or "").strip()
    if len(offer) < 4: raise ValueError("Tell me what you're giving away or selling (e.g. a free checklist, a webinar, a call).")
    kw = re.sub(r"[^A-Za-z0-9]", "", keyword or "").upper()[:12]
    if not kw:
        words = [w for w in re.findall(r"[A-Za-z]{3,}", offer) if w.lower() not in KW_STOP]
        kw = (min(words, key=len) if words else "INFO").upper()[:12]
    who = audience.strip() or "people who want this"
    thing = link_label.strip() or offer
    return {"version": VERSION, "offer": offer, "keyword": kw, "audience": who,
            "post_cta": f"Comment \"{kw.capitalize()}\" and I'll send you {thing} in your DMs.",
            "public_replies": [f"Sent! Check your DMs", f"Just sent it over, check your message requests if you can't see it", f"On its way to your inbox now"],
            "dm_steps": [{"when": "Straight after the comment", "message": f"Hey! Here's {thing} you asked for: [LINK]. Quick question so I can point you to the right part: what are you working on right now?"},
                         {"when": "1 day later, only if no reply", "message": f"Did you get a chance to look at {thing}? Anything I can clear up?"},
                         {"when": "After they reply", "message": "Thanks for sharing. If it's useful, I can walk you through how this would apply to you on a short call. Want the link?"}],
            "rules": ["One keyword per post; keep it short and easy to spell.", "Reply within Instagram's 24-hour messaging window; never message people who didn't comment.",
                      "Every follow-up stops the moment they reply or say no.", "No income or results promises in any message.",
                      "These are drafts: sending needs your Instagram connection and your approval of the sequence."],
            "fill_in": ["[LINK]"]}

def comment_dm_public(r):
    """Only the words people will see (post CTA, public replies, DMs), for compliance checks."""
    return "\n".join([r["post_cta"]] + r["public_replies"] + [d["message"] for d in r["dm_steps"]])

def comment_dm_markdown(r):
    L = [f"## Comment-to-DM flow: {r['offer']}", "", f"**Trigger keyword:** {r['keyword']}", f"**Post call to action:** {r['post_cta']}", "",
         "**Public replies (rotate so they don't look automated)**"] + [f"- {x}" for x in r["public_replies"]]
    L += ["", "| Step | When | Message |", "|---|---|---|"] + [f"| {i} | {d['when']} | {d['message']} |" for i, d in enumerate(r["dm_steps"], 1)]
    L += ["", "**Rules**"] + [f"- {x}" for x in r["rules"]] + ["", "_Fill in before use: " + ", ".join(r["fill_in"]) + "_"]
    return "\n".join(L) + "\n"

# ------------------------------------------------------------------ plain-language simplifier
JARGON = {"utilize": "use", "utilise": "use", "leverage": "use", "facilitate": "help", "optimize": "improve", "optimise": "improve", "synergy": "teamwork",
          "paradigm": "model", "holistic": "complete", "robust": "strong", "scalable": "repeatable", "streamline": "speed up", "methodology": "method",
          "commence": "start", "endeavor": "try", "endeavour": "try", "approximately": "about", "subsequently": "then", "in order to": "to",
          "at this point in time": "now", "due to the fact that": "because", "a large number of": "many", "prior to": "before", "in the event that": "if",
          "cutting-edge": "new", "best-in-class": "leading", "game-changing": "big", "revolutionary": "new", "empower": "help", "actionable": "practical",
          "synergize": "combine", "synergise": "combine", "methodologies": "methods", "mitigate": "reduce", "exponential": "big", "ever-evolving": "changing",
          "seamless": "smooth", "seamlessly": "smoothly", "enhanced": "better", "fortified": "stronger", "in the dynamic realm of": "in", "in the realm of": "in", "strategically positioned to": "set up to",
          "value creation": "value", "best practices": "proven steps", "value proposition": "offer",
          "core competencies": "strengths", "going forward": "from now on", "moving forward": "from now on", "touch base": "talk", "circle back": "come back",
          "deep dive": "close look", "end-to-end": "complete", "mission-critical": "essential", "bespoke": "custom", "numerous": "many", "additional": "more",
          "assistance": "help", "demonstrate": "show", "require": "need", "sufficient": "enough", "terminate": "end", "transformative": "big",
          "transformational": "big", "world-class": "strong", "state-of-the-art": "modern", "next-generation": "new", "impactful": "useful", "incentivize": "reward",
          "incentivise": "reward", "omnichannel": "across channels", "ecosystem": "system", "utilization": "use", "utilisation": "use", "bandwidth": "time"}

def _syl(w):
    w = w.lower(); g = re.findall(r"[aeiouy]+", w); n = len(g) - (1 if w.endswith("e") and len(g) > 1 else 0); return max(1, n)

def grade_level(text):
    S = _sents(text) or [text]; W = re.findall(r"[A-Za-z']+", text or "")
    if not W: return 0.0
    return round(0.39 * len(W) / len(S) + 11.8 * sum(_syl(w) for w in W) / len(W) - 15.59, 1)

JARGON.update({"harness": "use", "catalyze": "drive", "catalyse": "drive", "synergistic": "joint", "proprietary": "our own", "data-driven": "data-led",
               "thought leadership": "expert content", "scalability": "growth", "stewardship": "management", "maximization": "growth", "maximisation": "growth",
               "core competency": "main work", "core competencies": "main strengths", "administrative overhead": "admin", "cultivation": "building", "cultivate": "build",
               "amplification": "boost", "amplify": "boost", "orchestration": "planning", "velocity": "speed", "granular": "detailed", "actionable": "practical",
               "ideate": "brainstorm", "bespoke": "custom", "curated": "chosen", "hyper-competitive": "crowded", "forward-thinking": "ambitious",
               "precision-targeted": "targeted", "evergreen": "lasting", "solutions": "services",
               "frameworks": "systems", "framework": "system", "protocols": "steps", "regulatory exposure": "legal risk", "fiscal": "money", "best-in-class": "top",
               "game-changing": "big", "revolutionary": "new", "unparalleled": "strong", "world-class": "top", "next-level": "better", "end-to-end": "full",
               "paradigm shift": "big change", "deep dive": "close look", "circle back": "follow up", "touch base": "check in", "bandwidth": "time", "low-hanging fruit": "quick wins"})

def rewrite_ok(src, new):
    """An AI rewrite is used only if it adds no numbers, money, percentages or names that weren't in the source and keeps the gist length."""
    if not isinstance(new, str) or len(new.split()) < max(5, len(src.split()) * .3) or len(new.split()) > len(src.split()) * 1.6: return False
    num = lambda x: set(re.findall(r"\d+(?:[.,]\d+)?", x))
    if num(new) - num(src): return False
    caps = lambda x: {w for w in re.findall(r"(?<![.!?]\s)(?<!^)\b[A-Z][a-z]{2,}\b", x)}
    low = set(re.findall(r"[a-z][a-z'-]+", src.lower()))           # same word, only re-cased (sentence start, bullet) is not a new name
    return not ({w for w in caps(new) - caps(src) if w.lower() not in low} - {"This", "That", "They", "We", "You", "Our", "It", "These", "Your", "Then", "And", "But", "So", "If"})

def simplify(text, max_words=18, rewrite=None):
    t = (text or "").strip()
    if len(t.split()) < 5: raise ValueError("Paste the message or copy to simplify.")
    if rewrite and rewrite_ok(t, rewrite):   # in-house AI rewrite (prompt copy.simplify), checked; stats are recounted on it
        res = re.sub(r"\s+", " ", rewrite.strip()); new = _sents(res) or [res]
        def _w(x):
            ss = [y for y in re.split(r"(?<=[.!?])\s+", x.strip()) if re.search(r"\w", y)]; return len(ss), round(len(re.findall(r"[\w'-]+", x)) / max(1, len(ss)), 1)
        (sb, wb), (sa, wa) = _w(t), _w(res)
        return {"version": VERSION, "grade_before": grade_level(t), "grade_after": grade_level(res), "text": res, "sentences_before": sb, "sentences_after": sa,
                "wps_before": wb, "wps_after": wa, "swaps": [], "sentences_split": 0, "rewritten": True,
                "passive": re.findall(r"\b(?:is|are|was|were|been|being|be)\s+\w+ed\b(?:\s+by\b)?", res, re.I)[:8],
                "still_long": [x for x in new if len(x.split()) > max_words + 6][:5], "tip": "Aim for short sentences, everyday words and one idea per sentence."}
    out, swaps = t, []
    for k, v in sorted(JARGON.items(), key=lambda x: -len(x[0])):
        multi = " " in k or "-" in k; stem = k[:-1] if k.endswith("e") and not multi else k
        rx = re.compile(r"\b" + re.escape(stem) + (r"()\b" if multi else r"(e|es|ed|ing)?\b" if stem != k else r"(s|ed|ing)?\b"), re.I)
        if rx.search(out):
            def rep(m, v=v):
                suf = (m.group(1) or "").lower(); suf = "" if suf == "e" else ("s" if suf == "es" else suf)
                w = v if (" " in v or not suf) else (v[:-1] if v.endswith("e") and suf[:1] in ("e", "i") else v) + suf
                return w[0].upper() + w[1:] if m.group(0)[0].isupper() else w
            swaps.append(f"{k} → {v}"); out = rx.sub(rep, out)
    out = re.sub(r",\s+thereby\s+(\w+ing)\b", r". This helps with \1", out, flags=re.I)
    out = re.sub(r"\s+that not only\s+(.+?)\s+but also\s+", r". They \1. They also ", out, flags=re.I)
    out = re.sub(r",\s+(?:allowing|enabling|empowering|helping)\s+([\w' -]{1,40}?)\s+to\s+", r". That means \1 can ", out, flags=re.I)
    out = re.sub(r",\s+(?:ensuring|allowing|enabling)\s+", ". That means ", out, flags=re.I)
    out = re.sub(r",\s+which\s+", ". This ", out, flags=re.I)
    S, split = _sents(out) or [out], 0; new = []
    for s in S:
        if len(s.split()) > max_words:
            parts = re.split(r",\s+(?:and\s+(?=(?:we|you|they|it|this|that|our|your|their|i|he|she|the team)\b)|but|so|which|because)\s+|;\s+|\s+—\s+|\s+-\s+", s, maxsplit=2, flags=re.I)
            if len(parts) > 1:
                split += 1; parts = [p.strip().rstrip(".") for p in parts if p.strip()]
                new += [p[0].upper() + p[1:] + "." for p in parts]; continue
        new.append(s)
    res = " ".join(new)
    res = re.sub(r"\b([Aa])n ([b-df-hj-np-tv-z])", r"\1 \2", res); res = re.sub(r"\b([Aa]) ([aeio])", r"\1n \2", res)
    passive = re.findall(r"\b(?:is|are|was|were|been|being|be)\s+\w+ed\b(?:\s+by\b)?", res, re.I)
    long_left = [s for s in new if len(s.split()) > max_words]
    def _wps(x):
        ss = [y for y in re.split(r"(?<=[.!?])\s+", x.strip()) if re.search(r"\w", y)]; return len(ss), round(len(re.findall(r"[\w'-]+", x)) / max(1, len(ss)), 1)
    (sb, wb), (sa, wa) = _wps(t), _wps(res)
    return {"version": VERSION, "grade_before": grade_level(t), "grade_after": grade_level(res), "text": res,
            "sentences_before": sb, "sentences_after": sa, "wps_before": wb, "wps_after": wa, "swaps": swaps, "sentences_split": split,
            "passive": passive[:8], "still_long": long_left[:5], "tip": "Aim for grade 6-8: short sentences, everyday words, one idea per sentence."}

def _band(g):
    return "easy" if g <= 8 else "fairly easy" if g <= 10 else "moderate" if g <= 13 else "hard"

def simplify_markdown(r):
    L = ["## Plain-language version", "", r["text"], ""]      # counts stay in the saved meta, not the message (Tier C v2: read as invented stats)
    if r.get("rewritten"):
        L += ["_Rewritten in plain English with no facts added; check names and details before you send it._"]
        return "\n".join(L) + "\n"
    if r["swaps"]: L += ["**Words swapped:** " + "; ".join(r["swaps"])]
    if r["sentences_split"]: L += [f"**Long sentences split:** {r['sentences_split']}"]
    if r["passive"]: L += ["**Passive phrases to make active:** " + "; ".join(r["passive"])]
    if r["still_long"]: L += ["", "**Still long (rewrite by hand):**"] + [f"- {s}" for s in r["still_long"]]
    return "\n".join(L + ["", f"_{r['tip']}_"]) + "\n"

# ------------------------------------------------------------------ step-by-step strategist
FLOWS = {
 "ad_launch": {"title": "Ad launch strategist", "steps": [
   ("offer", "What exactly are you selling, and what's the price?", "Ads can't fix an unclear offer; the copy and the targeting both come from it."),
   ("audience", "Who is it for? Describe one buyer: role, situation, and the problem they feel now.", "Specific buyers make specific ads; broad ones waste spend."),
   ("destination", "Where does the ad send people (booking page, webinar sign-up, application)? Paste the link or describe it.", "The page decides what the ad must promise."),
   ("tracking", "Which ONE conversion event will judge this campaign (e.g. booked call, sign-up)? Is it firing?", "One priority event per domain keeps optimisation clean."),
   ("proof", "What real proof can the ads use (results, reviews, credentials)? Say 'none yet' if none.", "We never invent proof; without it we use curiosity and mechanism angles."),
   ("budget", "What daily test budget are you comfortable with, and for how many days?", "A capped test protects you; any spend change is sent to you for approval."),
   ("creatives", "How many video or image ads can you produce this week?", "Plan 3-5 different messages, not 3-5 versions of the same one.")]},
 "offer": {"title": "Offer strategist", "steps": [
   ("buyer", "Who buys this, and what are they trying to achieve in the next 90 days?", "Offers are built from the buyer's goal, not your features."),
   ("problem", "What stops them today? List their top three obstacles.", "Each obstacle becomes a component of the offer."),
   ("mechanism", "What's your method in a sentence: how do you get them there differently?", "The method is why they choose you over the alternatives."),
   ("delivery", "How is it delivered (DIY, done with you, done for you) and over what time frame?", "Delivery sets the price and the capacity."),
   ("price", "What price are you thinking of, and what do buyers pay for alternatives today?", "Price against the value of the outcome, not your hours."),
   ("risk", "What risk-reversal can you honestly offer (pilot, milestone, first-step refund)?", "Reduce the buyer's risk without promising results.")]},
 "webinar": {"title": "Webinar strategist", "steps": [
   ("topic", "What's the one problem the webinar solves for the viewer?", "One problem per webinar; more dilutes the pitch."),
   ("audience", "Who should attend, and what do they already know?", "Sets the starting point and the language."),
   ("offer", "What's the next step you'll offer at the end (call, programme, trial)?", "The content should lead naturally into it."),
   ("beliefs", "What three beliefs must viewers hold to say yes?", "Each teaching segment shifts one belief."),
   ("proof", "What real stories or results can you share (with permission)?", "Real proof only; we leave slots for it instead of inventing it."),
   ("date", "When will it run, and is it live or evergreen?", "Drives the reminder sequence and show-up plan.")]}}

def _sfile(user):
    from . import agent_memory
    return agent_memory.scope_dir("strategist") / (re.sub(r"[^a-zA-Z0-9_.-]", "_", user or "anon")[:60] + ".json")

def strat_state(user):
    try: return json.loads(_sfile(user).read_text())
    except Exception: return None

def strat_save(user, st):
    p = _sfile(user)
    if st is None:
        try: p.unlink()
        except FileNotFoundError: pass
        return
    p.write_text(json.dumps(st))

WEAK = re.compile(r"^\s*(?:idk|i don'?t know|not sure|dunno|skip|n/?a|\?+|no idea|whatever|maybe|tbd)\s*[.!]?\s*$", re.I)

def strat_step(flow, answers, answer=None):
    """Pure function: given the flow, the answers so far and a new answer, return (answers, next_question | None, problem | None).
    An answer that's empty, a shrug, or too short for the question is refused and the same question is asked again."""
    F = FLOWS[flow]["steps"]; answers = dict(answers or {})
    pending = next((s for s in F if s[0] not in answers), None)
    problem = None
    if answer is not None and pending:
        a = answer.strip()
        if not a or WEAK.match(a) or (len(a.split()) < 2 and pending[0] not in ("proof", "budget", "creatives", "date", "price")):
            problem = "I need a real answer to this one before we move on; it changes everything after it. " + pending[2]
        else:
            answers[pending[0]] = a[:600]; pending = next((s for s in F if s[0] not in answers), None)
    return answers, pending, problem

def strat_plan(flow, a):
    t = FLOWS[flow]["title"]
    if flow == "ad_launch":
        plan = [f"Offer: {a['offer']}", f"Buyer: {a['audience']}", f"Send traffic to: {a['destination']}", f"Judge on one event: {a['tracking']} (check it fires before launch).",
                "Angles: " + ("lead with your real proof in warm/retargeting; " if not re.match(r"none", a["proof"], re.I) else "no proof yet, so lead with mechanism and curiosity angles; ")
                + "test 3-5 different messages.", f"Test budget: {a['budget']}. Prepared as a draft; nothing launches or changes spend until you approve it.",
                f"Creative output this week: {a['creatives']}. Separate short cuts and long videos into different ad sets.",
                "Day 3 check: frequency under 3, click-through above 1%; refresh hooks before touching budget."]
    elif flow == "offer":
        plan = [f"Buyer and 90-day goal: {a['buyer']}", f"Obstacles to solve: {a['problem']}", f"Your method: {a['mechanism']}", f"Delivery: {a['delivery']}",
                f"Price: {a['price']} (anchor against the cost of the problem and today's alternatives)", f"Risk-reversal: {a['risk']} (no results or income guarantees)",
                "Next: write the offer page headline from the buyer's goal, then pressure-test it with five buyer calls."]
    else:
        plan = [f"Problem solved: {a['topic']}", f"Audience: {a['audience']}", f"End offer: {a['offer']}", f"Beliefs to shift (one segment each): {a['beliefs']}",
                f"Proof slots: {a['proof']}", f"Run: {a['date']}", "Next: build slides with speaker notes, the registration page and the show-up reminders."]
    return {"title": t, "plan": plan}

def strat_markdown(flow, answers, pending, problem=None, done=None):
    F = FLOWS[flow]; n = len(F["steps"]); k = len(answers)
    if done:
        return "\n".join([f"## {done['title']}: plan", "", f"All {n} checkpoints answered.", ""] + [f"{i}. {x}" for i, x in enumerate(done["plan"], 1)]) + "\n"
    L = [f"## {F['title']} · step {k + 1} of {n}", ""]
    if problem: L += [f"_{problem}_", ""]
    L += [f"**{pending[1]}**", "", f"Why it matters: {pending[2]}", "", "_Reply with your answer, or say 'stop strategist' to leave._"]
    return "\n".join(L) + "\n"
