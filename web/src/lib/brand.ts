// Product branding. The ONLY UI file allowed to name the owner (scripts/check.mjs exempts it, like lib/scrub.ts).
// Owner instance + pitch demo: "MBang AI". Buyer workspaces and the public front door: the neutral name, never the owner's.
export const OWNER_BRAND = "MBang AI";
export const NEUTRAL_BRAND = "Operator";
export const OWNER_DOOR = {
  kicker: "MBang AI · built on MBang's method",
  lead: "Ask it like you'd ask",
  accent: "him.",
  tail: "Get the method, cited.",
  foot: "Answers in his voice, from his lessons, with the lesson named. Drafts, never sends.",
};
// Ask-anything orchestrator (operator_ai/api_mbang.py): API root and feature key live here so screens never spell the owner's name.
export const ASK_API = "/api/mbang";
export const ASK_FEATURE = "mbang";
