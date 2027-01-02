/* Mirrors operator_ai/runtime.py NAME_SCRUB + SOURCE_SCRUB: a last line of defence so student-facing views never show the
   programme owner's or third-party source names, even if a stored answer slipped through. */
/* Addendum section 1: the product name "MBang AI" is platform branding, not a person, so the name scrub leaves it intact. */
const NAME = /\b(?:(?:david|dani[eë]l|jo[eë]l|juel)\s+){0,3}(?:ambang|m\s?-?\s?bang)(?:'s)?\b(?!\s+AI\b)/gi;
/* Mirrors operator_ai/provenance.py: no "Presented by ..." byline and no ownership claim on methods MBang hasn't confirmed as his own. */
const BYLINE = /\bpresented\s+by\s+(?:(?:david|dani[eë]l|jo[eë]l|juel)\s+){0,3}(?:ambang|m\s?-?\s?bang)\b\s*/gi;
const UNCONF = String.raw`hammer[\s-]?(?:them|dam)|thunder[\s-]?dome|venus\s*fly\s*trap|if\s+this\s+then\s+that|mastermind\s+(?:program(?:me)?|model)`;
const CLAIM = new RegExp(String.raw`\b(?:(?:(?:david|dani[eë]l|jo[eë]l|juel)\s+){0,3}(?:m\s?-?\s?bang|ambang)|david|\[course author\]|the course author|the programme owner|his)(?:'s|’s)?\s+(?:own\s+)?((?:${UNCONF})(?:\s+(?:method|strategy|framework|system|sop))?)`, "gi");
const GENERIC = /\b(?:(?:(?:david|dani[eë]l|jo[eë]l|juel)\s+){0,3}(?:m\s?-?\s?bang|ambang)|\[course author\]|the course author)(?:'s|’s)\s+(?:own\s+)?(method|framework|system|strategy)\b/gi;
/* attribution-v1: outside names are stored reversed so the shipped bundle never contains them as literal text. */
const rv = (x: string) => x.split("").reverse().join("");
const [FN, LN, F2, L2] = [rv("ymerej"), rv("senyah"), rv("nosaj"), rv("neildalf")];
const SOURCE = new RegExp(String.raw`\b(?:${FN}\s+${LN}|${LN}|${FN}\s+ai|${F2}\s+${L2}|${L2}|${rv("hsurc dipar").replace(" ", "\\s+")}|${rv("nived")})(?:'s)?\b|\b${rv("nodolagem")}(?:\s+marketing)?\b|\b${FN}${LN}\.com\b|\b${rv("ijabak")}\b`, "gi");
/* Our own tunnel hostnames (published member links) are kept as-is: scrubbing them breaks the link. */
const OWN_HOST = /\b[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:ts\.net|ngrok(?:-free)?\.(?:app|dev|io))\b/gi;
const scrubAs = (s: string | undefined | null, name: string) => {
  const hosts: string[] = [];
  const t = (s ?? "").replace(OWN_HOST, (h) => { hosts.push(h); return `\u0002${hosts.length - 1}\u0002`; });
  return t.replace(BYLINE, "").replace(CLAIM, "the $1").replace(GENERIC, "the $1").replace(NAME, name).replace(SOURCE, "[source]")
    .replace(/\u0002(\d+)\u0002/g, (_, i) => hosts[Number(i)]);
};
export const scrub = (s: string | undefined | null) => scrubAs(s, "the team");
/** Server-built citation labels (attribution-v1) already speak in the right brand: only the outside-name pass runs on them. */
export const sourceOnly = (s?: string | null) => (s ?? "").replace(SOURCE, "[source]");
/** Citation chips drop the programme prefix the server puts on member labels ("<owner> programme, " / "Programme, " /
    "Programme library: "). Lives here, not in the screens, so no UI file spells the owner's name (scripts/check.mjs). */
const PROGRAMME_PREFIX = /^(?:MBang programme|Programme),\s*|^Programme library: /;
export const shortLabel = (s?: string | null) => sourceOnly(s).replace(PROGRAMME_PREFIX, "").replace(PROGRAMME_PREFIX, "");
export const hasBanned = (s: string) => { NAME.lastIndex = 0; SOURCE.lastIndex = 0; return NAME.test(s) || SOURCE.test(s); };
/** The diagnostic engine's wording is written for internal docs; screens speak about "the benchmark" and name no one. */
/** v6 P1-13: programme references and edit marks are never drawn, for a member or the owner, whatever an older saved chat holds. */
const tidySeparators = (s: string) => s
  .replace(/([.!?])(?:[ \t]*;)+[ \t]*/g, "$1 ")
  .replace(/(?:,[ \t]*;|;[ \t]*[,;])(?:[ \t]*[,;])*/g, ";")
  .replace(/^[ \t]*;[ \t]*/gm, "")
  .replace(/[ \t]+;/g, ";");
export const checkLabels = (labels: string[]) => [...new Set(labels.filter(Boolean).map(label =>
  /house rule|sops?\b|lesson|module|transcript|course|programme/i.test(label) ? "Built-in quality check" : neutral(label)).filter(Boolean))];
// Protect link destinations for the entire rewrite, including older saved answers.
const keepLinks = (clean: (s: string) => string) => (s: string) => {
  const links: string[] = [];
  const masked = s.replace(/\[[^\]\n]*\]\((?!your website\))[^)\n]+\)|https?:\/\/[^\s)]+|\/(?:s|api)\/[^\s)]+/gi,
    link => "\uE010" + links.push(link) + "\uE011");
  return clean(masked).replace(/\uE010(\d+)\uE011/g, (whole, i) => links[Number(i) - 1] ?? whole);
};
const draftLabels = keepLinks((s: string) => s
  .replace(/^[ \t]*(?:\*\*|#{1,6}[ \t]*)(?:sources?|evidence|references?|training)\b[^\n]*\((?:owner view|internal|library)\)[\s\S]*?(?=^[ \t]*#{1,6}[ \t]+|(?![\s\S]))/gim, "")
  .replace(/^[ \t>*_#-]*(?:(?:approved terms|proposal)[ \t]*)?(?:\(?price_status\s*:|outcomes\.[\w.]+\s*:|one[ _]cta\s*:\s*(?:fix|ok)\b)[^\n]*/gim, "")
  .replace(/\{(?=[^{}]*"(?:price_status|display|approved|proposed|outcomes|offer_stack|one_cta|price)"\s*:)\s*"[^"\n]+"\s*:(?:[^{}]|\{[^{}]*\})*\}|\(?\bprice_status\s*:\s*[\w-]+\)?/gi, "")
  .replace(/(?:\bnotes?:[ \t]*)?\b(?:use|insert|add|keep|leave|include)\s+(?:the |a )?(?:proof|story|testimonial|result) placeholder(?:\s+as (?:instructed|requested|directed|specified))?[.!]?/gi, "")
  .replace(/\bas covered in (?:module|lesson)\b[^,\n]*,\s*(\w)/gi, (_, c: string) => c.toUpperCase())
  .replace(/\b(?:module|lesson) #?\d+\s*[:–—]\s*[^|\n.!?]{1,120}/gi, "training")
  .replace(/\b(?:module|lesson) #?\d+(?:\s+(?:module|lesson) #?\d+)*/gi, "the material")
  .replace(SOURCE, "recommended")
  .replace(/\b(?:the )?Cuban Link(?: method)?\b/gi, "the warm-introduction approach")
  .replace(/\btemplate copy\b/gi, "starter copy")
  .replace(/\bfrom the built-in (?:template|example), not AI(?: *\([^)\n]*\))?/gi, "as a standard draft (no credits used)")
  .replace(/\bThis is the built-in (?:template|example), not an AI draft\b/gi, "Standard draft (no credits used)")
  .replace(/\ba[ \t]+template\b/gi, word => word[0] === "A" ? "An example" : "an example")
  .replace(/\btemplates?\b/gi, word => (word[0] === "T" ? "Example" : "example") + (word.length === 9 ? "s" : "")));

// Older drafts can still contain outcome promises and unfinished personalisation.
const benefitCopy = (s: string) => s
  .replace(/\[your (?:story here|client['’]s real story)[^\]\n]*\]/gi, "")
  .replace(/\buse (?=(?:at \d{1,2}:\d\d(?::\d\d)?|lines? \d+[-–—]\d+) to\b)/gi, "use this approach ")
  .replace(/(?:\bat\s+\d{1,2}:\d\d:\d\d\b|(?<!\b(?:(?:\w+)?days?|tonight|tomorrow|today|daily|weekly|starts?|meet|call|scheduled|remind me|see you)\s+)\bat\s+\d{1,2}:\d\d\b(?!:|\s*[ap]\.?m)|\(\s*\d{1,2}:\d\d(?::\d\d)?\s*[-–—]\s*\d{1,2}:\d\d(?::\d\d)?\s*\)|\blines?\s+\d+\s*[-–—]\s*\d+\b|\bAI writer is paused\b|\bno sources cited\b)[.!]?[ \t]*(?:[—–-][ \t]*)?/gi, "")
  .replace(/(?<![a-z0-9])built[- ]in (?:templates?|versions?)\s*(?:\(no AI(?: used)?, no credits\)|[·,-]\s*no credits used)/gi, "Draft · no credits used")
  .replace(/\bbuilt[- ]in (?:templates?|versions?)\b/gi, "standard draft")
  .replace(/\bcl_[a-z0-9_-]+\b/gi, "Client")
  .replace(/\b[a-z\d]{10}:\d+[-–—]\d+(?:, \d+[-–—]\d+)?\b/gi, "")
  .replace(/\b(?:numerator|denominator) (?:has no record|is zero(?: \([^)]+\): nothing to measure against)?)\.?/gi, "Not enough data recorded yet to calculate this rate.")
  .replace(/\b(today|day|week_to_date|month_to_date|rolling_90d)\.([a-z]+(?:_[a-z]+)+|leads|cash)\b/gi, (_, period, metric) =>
    ({today: "Today", day: "Daily", week_to_date: "Week-to-date", month_to_date: "Month-to-date", rolling_90d: "90-day"} as Record<string, string>)[period.toLowerCase()] + " " + metric.replace(/_/g, " "))
  .replace(/^[ \t*#]*(?:(?:cold|outreach|loom|video|call) +)*script[ \t]*[\[(][^\n]*\d+\s*(?:s|seconds?|mins?|minutes?|words?)\b[^\n]*$/gim, "")
  .replace(/\b(?:chat\s?gpt|claude|gpt|grok|openai|anthropic|xai|higgsfield|kling|ffmpeg)(?:[- ]?\d+(?:\.\d+)*)?\b(?: AI)?/gi, "the assistant")
  .replace(/\b(?:cure|heal|reverse|eliminate)\s+(?:[\w'-]+\s+){0,5}(?:pain|diabetes|anxiety|arthritis|depression|insomnia)(?: permanently| for good| (?:within|in) \d+ \w+)?/gi, "Discuss treatment options with a qualified clinician")
  .replace(/\bwithout (?:surgery|injections|medication)(?:(?:, | or | and )(?:endless )?(?:surgery|injections|medication|physio visits))*/gi, "with a plan tailored to your needs")
  .replace(/\bpain[- ]free(?:,? [\w-]+){1,4} (?:in|within) \d+ (?:weeks?|days?|months?)\b/gi,
    (_, offset, text) => /\b(?:to|for|towards?)\s+$/i.test(text.slice(0, offset)) ? "more comfortable movement" : "Work towards more comfortable movement")
  .replace(/(?<!no |not |never |without )\b(?:100\s*%\s+)?guaranteed (?:income|results?|outcomes?)\b/gi, "Individual results vary")
  .replace(/\b(?:get|gain|receive|generate|attract)\s+\d+(?:\s*[-–—]\s*\d+)?\s+(?:(?:extra|additional|high[- ]quality|qualified|new) )*(?:referrals?|bookings?|leads?)(?: (?:each|every|per) (?:month|week|day))?/gi, "Explore ways to reach more people")
  .replace(/\b\d+ times? out of \d+\b/gi, "Sometimes")
  .replace(/\[a result you can prove\]\s+(?=partners?\b)/gi, "")
  .replace(/\b(?:lose|drop|shed)\s+\d+(?:\.\d+)?\s*(?:pounds?|lbs?|kgs?|kilograms?)(?: (?:in|within|over) (?:just )?\d+ \w+)?(?: without [^.!?\n]+)?/gi,
    (claim, offset, text) => !/\b(?:in|within|over) (?:just )?\d+/i.test(claim) &&
      /\b(?:how|help(?:s|ing)?|trying to|looking to) [^.!?\n]{0,70} $/i.test(text.slice(0, offset))
      ? claim : "Build habits that support your health")
  .replace(/\b(?:hit|reach|generate|add) (?:an? )?(?:extra|additional) [£$€]\s?\d[\d,]*(?:\.\d+)?k?(?:\s*(?:\/|per )\s*(?:month|mo|week|year))?\s+in (?:\w+ ){0,3}(?:revenue|income|profit)\b/gi,
    v => (v[0] === v[0].toUpperCase() ? "Track" : "track") + " changes in revenue")
  .replace(/(?<!\b(?:goal|target)(?: is)?(?: to)?[:\s*_]*)\b(?:earn|make|generate|hit|add|pull in)\s+(?:an? (?:extra|additional) )?(?:[£$€]|USD|EUR|GBP|AUD|CAD|NZD)\s*\d+(?:[,.]\d+)*[km]?(?:\s*(?:\/|a |per |each |every )(?:month|mo|day|week|year)(?: (?:within|in|over) (?:your |the )?(?:first )?\d+ \w+)?| (?:within|in|over) (?:your |the )?(?:first )?\d+ \w+)/gi, "Set a realistic monthly revenue goal")
  .replace(/\b(?:guaranteed to |we guarantee (?:to )?)(?:double|triple|quadruple) your \w+(?: in \d+ \w+)?(?: or your money back)?/gi, "Find ways to improve conversion")
  .replace(/\b(?:clients|customers) (?:typically )?(?:see|get) (?:a )?\d+(?:\.\d+)?[x×] returns?(?: on (?:ad )?spend)?(?: within \d+ \w+)?/gi, "Clients can track the return on their spend")
  .replace(/\b(?:will|can|could|may) (?:deliver |generate |return )?\d+(?:\.\d+)?[x×] (?:roi|roas|your revenue)(?: in \d+ \w+)?/gi, "can help you track the return on your spend")
  .replace(/\b(?:(?:run|move) pain[- ]free (?:in|within) \d+ weeks?|pain[- ]free(?: \w+)? guarantee)\b/gi,
    (_, offset, text) => /\b(?:to|for|towards?)\s+$/i.test(text.slice(0, offset)) ? "more comfortable movement" : "Work towards more comfortable movement")
  .replace(/\b(returns?|generates?|delivers?|yields?)\s+(?:a\s+)?\d+(?:\.\d+)?(?:\s*[-–—]\s*\d+(?:\.\d+)?)?\s*[x×](?!\w)(?:\s+(?:on\s+)?(?:(?:your|the|their|our)\s+)?(?:investment|ad spend|spend)\b)/gi,
    (_, verb: string) => (verb[0] === verb[0].toUpperCase() ? "Help" : "help") + (/s$/i.test(verb) ? "s" : "") + " you measure the return on your spend")
  .replace(/\b(?:be|become)\s+(?:\[a result you can prove\](?!\()|pain[- ]free (?:in|within) (?:just )?\d+ (?:days?|weeks?|months?)\b)/gi,
    v => (v[0] === "B" ? "Work" : "work") + " toward progress you can track")
  .replace(/\b\d+(?:\.\d+)?\s*(?:%|per\s*cent)\s+more\s+(?:bookings|calls|leads)\b/gi, "a simpler path from enquiry to booking");

export const dropInternal = keepLinks((s: string) => tidySeparators(benefitCopy(draftLabels(s))
  .replace(/\{\{[\w .-]+\}\}/g, m => /first|last|full/i.test(m) ? "[First Name]" : "[Company Name]")
  .replace(/<((?:your |the )?(?:[\w]+ ){0,2}(?:name|link|offer))>/gi, "[$1]")
  .replace(/\[(?:proof placeholder|testimonial|case study)\]/gi, "a verified client example")
  .replace(/\[(?:your |the )?offer(?: name)?\]/gi, "your offer")
  .replace(/\b(?:here\s*:|at|via)\s*\[(?:your |the )?(?:calendar|booking|clinic|practice|reschedule|calendly|scheduling|call|cta|schedule|application|website) link\](?!\()/gi, "on the booking page")
  .replace(/\[new times?\](?!\()/gi, "another time")
  .replace(/\[time\](?!\()/gi, "the agreed time")
  .replace(/\[(?:date|day)\](?!\()/gi, "the agreed day")
  .replace(/\[expert\](?!\()/gi, "the team")
  .replace(/\[specific result\](?!\()/gi, "the outcome you want")
  .replace(/\[(?:your |the )?(?:calendar|booking|clinic|practice|reschedule|calendly|scheduling|call|cta|schedule|application|website) link\]/gi, "the booking page")
  .replace(/\[booking link\]/gi, "the booking page").replace(/\[phone(?: number)?\]/gi, "us")
  .replace(/\[client name\] case study/gi, "a verified case study").replace(/\[client name\]/gi, "the client")
  .replace(/\[insert (?!booking link|date\/time)([^\]\n]+?)\]/gi, (_, v: string) => "Add " + v.replace(/ here$/i, ""))
  .replace(/^[ \t]*(?:[-*][ \t]*["“]?[ \t]*(?:\.{3}|…)|(?:[-*][ \t]*)?["“]?(?:(?:\.{3}|…)[ \t]*)?\d+[.)][ \t]*\[\d+:\d\d)[^\n]*/gm, "")
  .replace(/\[\s*\d{1,2}:\d{2}(?::\d{2})?(?:\s*[-–—]\s*\d{1,2}:\d{2}(?::\d{2})?)?\s*\]/g, "")
  .replace(/\buse verified details[.!]?/gi, "")
  .replace(/\[a result you can prove\]/gi, "a clearer path to your goal")
  .replace(/\[Open the preview\]\(your website\)/gi, "")
  .replace(/^([ \t]*(?:[-*] )?[^*\n]{1,55}:)\*\*(?=\s)/gm, "$1")
  .replace(/\b(?:it['’]s|this is|i['’]m)[ \t]+(?:\[[^\]\n]{0,50}\bname\]|_\(add [^)\n]*name[^)\n]*\)_),?[ \t]+here (?:from|at|with|in)[ \t]+/gi, "reaching out from ")
  .replace(/\b(?:it['’]s|this is|i['’]m) +here (?:from|at|with|in) +/gi, "reaching out from ")
  .replace(/\b(?:hi|hello|hey|dear),?[ \t]+\[[^\]\n]{0,60}name\][ \t]*[,!.—–-]?[ \t]*/gi, "")
  .replace(/\b(?:it['’]s|this is|i['’]m)[ \t]+\[[^\]\n]{0,50}\bname\][ \t]*,?[ \t]+(?=(?:from|at|with)\s+\w)/gi, "reaching out ")
  .replace(/\b(?:it['’]s|this is|i['’]m)[ \t]+(?:_\(add [^)\n]*\bname\b[^)\n]*\)_|\[[^\]\n]{0,50}\bname(?:\s*\/\s*company)?\])(?:[ \t]*,?[ \t]*(?:from|at|with)[ \t]+\[[^\]\n]+\])?[ \t]*[.,!;]?[ \t]*(?:and )?/gim, "")
  .replace(/[ \t]*\b(?:from|in|at|for|near|around|across)[ \t]+(?:_\(add (?:your |the )?(?:city|company|location|business|agency)(?:;[^)\n]*)?\)_|\[(?:your |the )?(?:city|company|location|business|agency)(?: name)?\])/gi, "")
  .replace(/(?: (?:from|by|with))? \[(?:your |the )?(?:first |last |full |prospect |owner |contact )?name\](?!\()/gi, "")
  .replace(/^(Hi|Hey|Hello),[ \t]+(?=(?:The|This|Here|We|Just|Can|Do|Would|My|I )\b)/gm, "$1. ")
  .replace(/(?:^|(?<=[.!?])\s+)(?:(?:hi|hello|hey),?\s+)?(?:it['’]s|this is|i['’]m)\s+(?:from|at|with)[ \t]*[.,!?][ \t]*/gim, "")
  .replace(/\[(?:your |the )?(?:business|company|agency|clinic|practice|brand|studio|firm)(?: name)?\]/gi, "your business")
  .replace(/\[(?:your |the )?(?:first |last |full |prospect |owner |client |contact )?name\]/gi, "")
  .replace(/\b[a-z\d]{10}:\d+-\d+(?:, \d+-\d+)?\b/gi, "")
  .replace(/\s*on the offer['’]s method(?![a-z0-9])/gi, "")
  .replace(/\btemplate (?:draft|copy)\b/gi, "first draft")
  .replace(/[ \t]*_(?:From|Related)[^_\n]*programme[^_\n]*_/gi, "")
  .replace(/[ \t]*\[(?:claim removed|cut|rewrite)\s*:[^\]\n]*\]/gi, "")));
const plainWords = (s?: string | null) => dropInternal(s ?? "")
  .replace(/no MBang benchmark/gi, "no fixed benchmark")
  .replace(/\bHis material\b/g, "The benchmark").replace(/\bhis material\b/g, "the benchmark")
  .replace(/\bHis only\b/g, "The only").replace(/\bhis only\b/g, "the only")
  .replace(/\b(from )?his SOPs\b/g, "$1the playbook").replace(/\bHis SOPs\b/g, "The playbook");
// Source-aware attribution retains its internal label. Resolve old nouns
// when rendering the final member copy, after the staff name substitution.
export const displayCopy = (s: string) => s
  .replace(/\bask the programme\b/gi, "Ask the team")
  .replace(/\bprogrammes\b/gi, "offers")
  .replace(/\bprogramme\b/gi, "offer");
export const neutral = (s?: string | null) => displayCopy(scrub(plainWords(s)));
/** Owner instance only: "MBang's method" stays as written there. The product name "MBang AI" survives the scrub in every workspace
    (NAME above), so buyer tenants also read the product name; every other mention of the person is still scrubbed. `owner` is true for
    students and programme members too, so a screen also says whether it may name a source (useStaffSources). Where it may not, it is "the team". */
const KEEP: [RegExp, string][] = [[/\bMBang AI(?![A-Za-z0-9])/g, "\u0001A\u0001"], [/\bMBang['’]s method(?![A-Za-z0-9])/g, "\u0001M\u0001"]];
/** Progress and trace lines a member can see. Lesson, SOP, citation and provider names are taken out. */
// Keep the identity and AI disclosure in old and new conversations. Apply this
// before laying out prose and before copying a response to the clipboard.
// A verified link retains its destination. Only its visible label and body
// copy are rewritten, including when the response came from a saved chat.
export const visibleLabel = keepLinks((s: string) => draftLabels(s)
  .replace(/\b(?:course\s+)?(?:lesson|module)(?:\s+#?\d+)?\s*[:–—]\s*[^|\n.!?]{1,120}/gi, "training")
  .replace(/(?<!\/)(?<!\b(?:due|of|on|off|golf|main|crash) )\bcourse\b(?!\/|\s+(?:of|correction)\b)/gi, "training")
  .replace(/\bprogramme(s?)\b/gi, "offer$1")
  .replace(/\b(?:go\s*high\s*level|highlevel|ghl)\b/gi, "CRM")
  .replace(/\bCRM(?:\s*(?:\(\s*CRM\s*\)|\/\s*CRM\b))+/gi, "CRM")
  .replace(/\[proof\s*:[^\]\n]*\](?!\()/gi, "")
  .replace(/\b(?:BIG|STORY|SECRET|TRANSITION|OFFER|FINAL)_[A-Z0-9_]+\b/gi,
    key => key[0].toUpperCase() + key.slice(1).replaceAll("_", " ").toLowerCase())
  .replace(/\b(?:claude|gpt|grok|anthropic|openai|xai|higgsfield|kling|elevenlabs|ffmpeg|whop)\b/gi, "the service"));

const cleanMarkers = (text: string) => tidySeparators(text
  .replace(/^[ \t]*(?:\d+[.)]|[-*])(?:[ \t]*\[[SE]\d+\])+[ \t]*\.?[ \t]*$/gim, "")
  .replace(/[ \t]+(?:on|in|for|at|to|from|with|by)(?:[ \t]*\[[SE]\d+\])+(?=[ \t]*(?:[.,;:!?]|$))/gim, "")
  .replace(/\[(?:[ESX]\d+|SCORE|method|framework[^\]]*|personali[sz]ed outreach framework)\]/gi, "")
  .replace(/\bInternal note(?: \(not in the message\))?:[^\n]*/gi, "")
  .replace(/\bSOPs\b/gi, "processes").replace(/\bSOP\b/gi, "process"));

export type Verbatim = { start: number; end: number; text: string };

// Server offsets count Unicode code points. Keep the quoted characters through
// both presentation passes, even when a card splits the surrounding paragraph.
export function withQuotes(text: string, spans: Verbatim[] | undefined, clean: (s: string) => string) {
  if (!spans?.length) return clean(text);
  const chars = Array.from(text);
  let out = "", at = 0;
  for (const span of spans) {
    if (span.start < at || chars.slice(span.start, span.end).join("") !== span.text) continue;
    out += clean(chars.slice(at, span.start).join("")) + span.text;
    at = span.end;
  }
  return out + clean(chars.slice(at).join(""));
}

export const assistantProse = (s: string, spans?: Verbatim[]) => withQuotes(s, spans, text => countBadges(keepLinks(cleanProse)(text)));
export function renderedWords(s: string) {
  return s.replace(/\[([^\]\n]+)\]\([^)]+\)/g, "$1").replace(/^\s*\d+[.)]\s+/gm, "")
    .split(/\s+/).filter(w => /[\p{L}\p{N}]/u.test(w)).length;
}

// Count the final copy after editing marks are removed. Instructional limits
// ("up to 30 words") are not badges and must keep their original value.
function countBadges(s: string) {
  return s.replace(/^(.+\S)[ \t]+\(\d+ words?\)[ \t]*$/gim, (original, body: string) => {
    const count = renderedWords(body.replace(/^[*#\s]*(?:hook|headline|copy|script|body)\s*\d*[:*]+\s*/i, ""));
    return count ? body + " (" + count + (count === 1 ? " word)" : " words)") : original;
  });
}

const cleanProse = (s: string) =>
  countBadges(cleanMarkers(dropInternal(s))
   .replace(/^[ \t]*(?:hi|hello|hey)\s+\[(?:first )?name\](?!\()\s*[,!]?[ \t]*/gim, "")
   .replace(/\[insert date\/time & booking link\]/gi, "Please reply to arrange a time.")
   .replace(/\[insert booking link\]/gi, "Please reply to book.").replace(/\s+built on the programme['’]s method\b/gi, "")
   .replace(/\b(?:the )?programme['’]s method\b/gi, "the approach")
   .split(/(\]\(https:\/\/[^)\s]+\))/).map((part, i) => i % 2 ? part : visibleLabel(part)).join(""));

export const memberProgress = (s?: string | null) => dropInternal(s ?? "")
  /* 14 Dec real-user round: taking the word out left "Finding the right", and two trace notes read as internal jargon
     ("AI off: ... (s) checked at the cited line.", "Programme method: ... (provenance: method), charged as a coach answer."). */
  .replace(/Checking the programme['’]s (?:lessons|takeaways)(?: more deeply)?/gi, "Thinking it through")
  .replace(/Writing the answer from the(?: lessons| takeaways)?(?=$|[.,:])/gi, "Writing your answer")
  .replace(/ from the lessons/gi, "")
  .replace(/Finding the right lessons/gi, "Finding what applies")
  .replace(/^AI off: answered from the programme framework[^\n]*$/gim, "Answered from your saved strategy.")
  .replace(/^Programme method: the answer rests on[^\n]*$/gim, "")
  .replace(/\bcited\b/gi, "referenced")
  .replace(/Pulling the playbook from the SOPs and lessons/gi, "Gathering what this needs")
  .replace(/:\s*pull the playbook \(SOPs \+ lessons\)/gi, ": gathering what this needs")
  .replace(/^Check citations,\s*claims and voice$/gim, "Checking claims and voice")
  .replace(/AI spend blocked:[^.]*\.?/gi, "Temporarily unavailable — please try again shortly.")
  .replace(new RegExp(String.raw`\b(?:claude|gpt|grok|anthropic|openai|xai|gohighlevel|highlevel|ghl|${rv("senyah")})\b`, "gi"), "")
  .replace(/[^\n]+/g, cleanMarkers)
  .replace(/\b(?:lessons?|modules?|citations?)\b/gi, "")
  .replace(/programme library/gi, "")
  .replace(/\b(?:(?:the|this|your|our|my)\s+(?:(?:online|video)\s+)?course\b(?!\/|\s+(?:of|correction)\b)|course\s+(?:materials?|lessons?|modules?|content|curriculum|platform|author)\b)/gi, "the material")
  .replace(/\b(?:programme(?:['’]s)?(?! material\.)|higgsfield|kling|ffmpeg|cuban link|built-in version)\b|\[S\d+\]/gi, "")
  .replace(/\(\s*\)/g, "")
  .replace(/\s{2,}/g, " ")
  .replace(/\s+([,.:])/g, "$1")
  .trim();

/** The line as it is drawn. The old trace note names a source; what is shown says what it means for the member. */
export const progressLine = (s?: string | null) => memberProgress(s).replace("Answered from your saved strategy.", "Answered from your saved business info.");

export const neutralFor = (s: string | undefined | null, owner: boolean, sources = owner) => {
  if (!owner) return neutral(s);
  let t = s ?? "";
  for (const [rx, tok] of KEEP) t = t.replace(rx, tok);
  return scrubAs(plainWords(t), sources ? "the programme" : "the team").replace(/\u0001A\u0001/g, "MBang AI").replace(/\u0001M\u0001/g, "MBang's method");
};

// Stored drafts may contain a legacy status as the first line of the answer.
export function draftText(text: string, legacyLabel: string) {
  const start = (text || "").trimStart().replace(/^(?:\*\*|_)?built[- ]in version(?: \(no AI (?:used, )?no credits\))?[._* ]*/i, "");
  if (start !== (text || "").trimStart()) return start;
  for (const label of [legacyLabel, "_" + legacyLabel + "._", "**" + legacyLabel + "**"]) {
    if (start.startsWith(label)) return start.slice(label.length).replace(/^\.?\s*/, "");
  }
  return text;
}

export function offlineStatus(_label: string) {
  return "Draft · no AI credits used";
}

/** v5 P0-10: working notes about retrieval, citations or models are never drawn, whatever an older saved chat holds. */
export const PRIVATE_NOTE = /\blayers?:|\bpassages?\b|\blessons?\b|\bcitations?\b|\bprovenance\b|\bmethod notes?\b|\bframework\b|\b[a-z]+_[a-z_]+\b|\/api\//i;
