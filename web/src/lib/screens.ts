/* Launch 11 Dec (Junior, t1046u/t1048u): every screen this person can open, for the visible Search box in the menu, header and sidebar.
   App.tsx fills it once the signed-in screens are known; SimpleMenu and the chat rail read it. */
export interface SearchItem { key: string; label: string; group: string; kw?: string }
let items: SearchItem[] = [];
export function setSearchScreens(xs: SearchItem[]) { items = xs; }
export function searchScreens(): SearchItem[] { return items; }
/** Extra words a screen answers to, so "meta", "stripe" or "password" finds the right page. */
export const SCREEN_KEYWORDS: Record<string, string> = {
  connections: "connectors integrations connect apps google gmail calendar sheets whop calendly kit keap pipedrive salesforce clickup discord meta facebook instagram highlevel ghl gohighlevel crm slack stripe paypal tiktok",
  settings: "account preferences autonomy domains memory profile",
  billing: "plan payment card invoices subscription whop",
  credits: "plan usage top up balance",
  help: "support guides stuck faq",
  support: "support tickets help",
  security: "password 2fa two-factor mfa",
  queue: "approvals drafts approve",
  playbooks: "offer ads vsl webinar outreach script plan",
  webinar: "webinar funnel registration",
};
