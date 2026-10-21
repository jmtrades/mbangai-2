/* Mirrors operator_ai/runtime.py NAME_SCRUB + SOURCE_SCRUB: a last line of defence so student-facing views never show the
   programme owner's or third-party source names, even if a stored answer slipped through. */
const NAME = /\b(?:david\s+)?(?:joël\s+|joel\s+)?(?:ambang|m\s?-?\s?bang)(?:'s)?\b/gi;
const SOURCE = /\b(?:jeremy\s+haynes|haynes|jeremy\s+ai|jason\s+fladlien|fladlien|rapid\s+crush|devin)(?:'s)?\b|\bmegalodon(?:\s+marketing)?\b|\bjeremyhaynes\.com\b/gi;
export const scrub = (s: string | undefined | null) => (s ?? "").replace(NAME, "the programme").replace(SOURCE, "[source]");
export const hasBanned = (s: string) => { NAME.lastIndex = 0; SOURCE.lastIndex = 0; return NAME.test(s) || SOURCE.test(s); };
/** The diagnostic engine's wording is written for internal docs; screens speak about "your material" and name no one. */
export const neutral = (s?: string | null) => scrub((s ?? "")
  .replace(/no MBang benchmark/gi, "no benchmark in your material")
  .replace(/\bHis material\b/g, "Your material").replace(/\bhis material\b/g, "your material")
  .replace(/\bHis only\b/g, "The only").replace(/\bhis only\b/g, "the only")
  .replace(/\b(?:from )?his SOPs\b/g, (m) => m.replace("his", "the")).replace(/\bHis SOPs\b/g, "The SOPs"));
