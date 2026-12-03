/* P1-8 (fix-all 81b79317, R16): ONE label set for drafting messages to a lead, used by the Leads buttons, the Pipeline card and the
   Help docs. A lead you haven't been in touch with gets "Draft outreach" (a first message + follow-ups); a lead you've already
   contacted gets "Draft follow-up" (one follow-up draft). Both only ever create drafts in the approval queue. */
export const DRAFT_OUTREACH = "Draft outreach";
export const DRAFT_FOLLOWUP = "Draft follow-up";
/** Lead statuses that mean the member has already been in touch with them. */
export const CONTACTED_STATUSES = ["contacted", "replied", "booking_offered", "booked"];
/** A draft that counts as having been in touch once you approved (or sent) it. */
export const CONTACT_KINDS = ["opener", "reply", "follow-up", "booking"];
export const contacted = (status: string | null | undefined, drafts: { kind: string; status: string }[] = []) =>
  CONTACTED_STATUSES.includes(status ?? "") ||
  drafts.some((d) => (CONTACT_KINDS.includes(d.kind) || d.kind.startsWith("follow-up")) && ["approved", "sent", "done"].includes(d.status));

/* LB-13: status and source values are read by meaning, so no internal value name (or provider name) is written into the web bundle.
   A message "delivered_<something>" that isn't delivered_live was a practice send (nothing left the server). A creative made neither
   in-house nor as a professional render (no source, or "pro") is an AI image or video. */
export const practiceSent = (s?: string | null) => !!s && s.startsWith("delivered_") && s !== "delivered_live";
export const aiMade = (s?: string | null) => !!s && s !== "inhouse" && s !== "pro";
