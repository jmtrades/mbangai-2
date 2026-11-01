// Product branding. The ONLY UI file allowed to name the owner (scripts/check.mjs exempts it, like lib/scrub.ts).
// Owner instance + pitch demo: "MBang AI". Buyer workspaces and the public front door: the neutral name, never the owner's.
export const OWNER_BRAND = "MBang AI";
export const NEUTRAL_BRAND = "Operator";
/** Product name for this session: the neutral name inside any buyer workspace, the owner brand only on the owner instance. */
export const brandFor = (workspace: unknown) => (workspace ? NEUTRAL_BRAND : OWNER_BRAND);
/** Fixed AI disclosure line under reviews (never model text). */
export const disclosureFor = (workspace: unknown) => (workspace ? "Written by Operator, an AI assistant. Not a person." : "Written by MBang AI, an AI assistant built on MBang's method. Not MBang.");
export const OWNER_DOOR = {
  kicker: "MBang AI · built on MBang's method",
  lead: "Ask it like you'd ask",
  accent: "him.",
  tail: "Get the method, cited.",
  foot: "Answers in his voice, from his lessons, with the lesson named. Drafts, never sends.",
};
// Ask-anything orchestrator (operator_ai/api_mbang.py): API root and feature key live here so screens never spell the owner's name.
export const ASK_API = "/api/assistant";   // neutral alias of /api/mbang (operator_ai/app.py _assist_alias)
export const ASK_FEATURE = "mbang";

// Owner-voice copy: the owner instance speaks in the coach's direct style (still an AI assistant); buyer workspaces get the neutral line.
// App sets this once from /api/me before rendering screens.
let ownerVoice = true;
export const setOwnerVoice = (b: boolean) => { ownerVoice = b; };
export const ov = (owner: string, neutral: string) => (ownerVoice ? owner : neutral);
/** Method labels for the customise/ask controls: owner sees the source named, buyers get the neutral label. */
export const METHOD_LABEL = { ownerShort: "MBang's method", ownerRebuild: "Rebuild on MBang's method (cited)", ownerAsk: " Build it on MBang's method, step by step, with citations." };
