// Product branding. The ONLY UI file allowed to spell the product name (scripts/check.mjs exempts it, like lib/scrub.ts).
// Addendum section 1 (8 Nov 2026): the customer-facing product is exactly "MBang AI" on every surface: owner instance, programme
// members, buyer workspaces and the public front door. A member's OWN business name (tenant name, white-label pages they publish)
// is theirs and is shown as theirs; platform chrome always says PRODUCT_BRAND. No line here may imply that a named teacher owns,
// endorses, personally operates or speaks through the product.
export const PRODUCT_BRAND = "MBang AI";
export const PRODUCT_AGENT = { mbang_ai: PRODUCT_BRAND };
/** Kept as aliases so existing screens keep compiling: every workspace now shows the one product name. */
export const OWNER_BRAND = PRODUCT_BRAND;
export const NEUTRAL_BRAND = PRODUCT_BRAND;
/** Product name for this session: the same product name in every workspace. */
export const brandFor = (_workspace?: unknown) => PRODUCT_BRAND;
/** Fixed AI disclosure line under reviews (never model text). */
export const disclosureFor = (_workspace?: unknown) => `Written by ${PRODUCT_BRAND}, an AI assistant. Not a person.`;
/** Fixed product disclosure for chat chrome (the UI's own line, not the server's, so every workspace reads the same product name). */
export const AI_LINE = `${PRODUCT_BRAND} is an AI assistant, not a person.`;
export const OWNER_DOOR = {
  kicker: `${PRODUCT_BRAND} · AI for coaching businesses`,
  lead: "Ask it what you'd ask",
  accent: "your coach.",
  tail: "Get a straight answer.",
  foot: "Answers tailored to your business in a direct coaching style. It's an AI assistant, not a person. Drafts, never sends.",
};
// Ask-anything orchestrator (operator_ai/api_mbang.py): API root and feature key live here so screens never spell internal ids.
export const ASK_API = "/api/assistant";   // neutral alias of /api/mbang (operator_ai/app.py _assist_alias)
export const ASK_FEATURE = "mbang";

// Owner-voice copy: the owner instance and programme members get the direct coaching style; buyer workspaces get the plain line.
// App sets this once from /api/me before rendering screens.
let ownerVoice = true;
export const setOwnerVoice = (b: boolean) => { ownerVoice = b; };
export const ov = (owner: string, neutral: string) => (ownerVoice ? owner : neutral);
/** Method labels for the customise/ask controls (visible citations are no longer promised, so none of these say "cited"). */
export const METHOD_LABEL = { ownerShort: "The proven approach", ownerRebuild: "Rebuild on the proven approach", ownerAsk: " Build it on the proven approach, step by step." };

/** 4 Dec 2026, the one named exception to "no line may imply a named teacher speaks through the product": the founder approved these
 * first-person landing lines and both numbers word for word (Junior t913s5736, copy brief t914ua0). They appear ONLY in the public
 * landing hero and FAQ, next to "An AI assistant, not a person". Member answers, the app and the server scrub are unchanged. */
export const FOUNDER_HERO = {
  headline: "My brain, on demand, 24/7, and it actually does the work.",
  headlineLead: "My brain, on demand, 24/7, and it",
  headlineMetal: "actually does the work.",
  intro: "I'm Joël Mbang. We did over $30 million in webinar sales, and we have seven offers that scaled past a million dollars a month.",
  body: "MBang AI is trained on all of our SOPs, it tells you exactly what to do, and it can actually do the work, audit your webinars, build your slides, write your pages, your ads and your follow-ups, so you never go to sleep with the same problem.",
  faqWhat: "It's my brain on demand, 24/7. It's trained on all of our SOPs, it tells you exactly what to do, and it can actually do the work: audit your webinars, build your slides, write your pages, your ads and your follow-ups. Anything that sends or spends waits for your yes.",
};

/** 13 Nov 2026: the public contact address shown on the logged-out landing (a receiving address; the app never mails it). */
export const CONTACT_EMAIL = "hello@mbangai.com";
