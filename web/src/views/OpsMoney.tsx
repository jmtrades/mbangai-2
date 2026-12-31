/* Owner: revenue share, refund cases, ecommerce and experiments, on the real /api/ops routes (docs/API_OPS_CONTRACT.md sections 1, 6, 7, 8).
   Money never moves from here: invoices, refund hand-offs, recovery messages and experiment launches become approval-queue drafts. */
import type { Me } from "@/lib/api";
import { Demo } from "@/components/ui";
import { OpsScreen, type OpsPanel, type Rec } from "@/components/OpsKit";

const S = (x: Rec, k: string) => (x[k] === undefined || x[k] === null ? "" : String(x[k]));
const SCOPE = { k: "scope", label: "Scope", t: "select" as const, req: true, opts: ["customer_event", "platform_member"], dflt: "customer_event" };

export const PANELS: OpsPanel[] = [
  {
    key: "revshare", label: "Rev-share agreements", role: "ops_owner",
    intro: "Draft the terms, approve a version, then settle a period into a statement. An invoice only goes to the approval queue once the terms are owner-approved and something is due.",
    list: { path: "/api/ops/rev-share/agreements", empty: "No agreements yet", emptyHint: "Create the first one below. It starts as a draft." },
    views: [{ path: "/api/ops/rev-share/statements", label: "Statements", fields: [{ k: "agreement", label: "Agreement id (optional)", q: true }] }],
    actions: [
      { id: "rs-create", label: "New agreement", method: "POST", path: "/api/ops/rev-share/agreements", fields: [
        { k: "client", label: "Client", req: true }, { k: "percentage", label: "Percentage", t: "number" }, { k: "retainer", label: "Retainer", t: "number" },
        { k: "basis", label: "Basis", t: "select", opts: ["gross", "net"] }, { k: "net_definition", label: "Net definition" },
        { k: "attributable_revenue", label: "Attributable revenue" }, { k: "attribution_window_days", label: "Attribution window (days)", t: "int" },
        { k: "currency", label: "Currency" }, { k: "regulated_sector", label: "Regulated sector", t: "bool" },
        { k: "milestones", label: "Milestones (JSON list)", t: "json", hint: '[{"name": "...", "amount": 0, "evidence": "..."}]' }] },
      { id: "rs-version", label: "New version of the selected agreement", method: "POST", path: "/api/ops/rev-share/agreements/{aid}/versions", needsPick: true,
        fields: [{ k: "changes", label: "Changes (JSON object of term fields)", t: "json", req: true }] },
      { id: "rs-approve", label: "Approve the current version", method: "POST", path: "/api/ops/rev-share/agreements/{aid}/approve", needsPick: true },
      { id: "rs-settle", label: "Settle a period into a statement", method: "POST", path: "/api/ops/rev-share/agreements/{aid}/statements", needsPick: true,
        note: "Receipts and refunds come from your own records. Unknowns stay unknown: the statement says what it could not work out.",
        fields: [{ k: "period_data", label: "Period data (JSON)", t: "json", req: true, hint: '{"period": "YYYY-MM", "receipts": [], "refunds": [], "payments_received": []}' }] },
      { id: "rs-invoice", label: "Queue the invoice for a statement", method: "POST", path: "/api/ops/rev-share/statements/{sid}/invoice", outgoing: true,
        fields: [{ k: "sid", label: "Statement id", req: true }] },
      { id: "rs-fit", label: "Audience fit check", method: "POST", path: "/api/ops/rev-share/audience-fit", fields: [
        { k: "ticket", label: "Ticket price", t: "number" }, { k: "audience_relationship", label: "Audience relationship" },
        { k: "case_studies", label: "Case studies", t: "int" }, { k: "offer_quality", label: "Offer quality" }] },
    ],
  },
  {
    key: "refunds", label: "Refund cases", role: "ops_lead",
    intro: "Open, assess and propose refunds against the agreed terms. Approving and handing off is the owner's, and never by the person who proposed it. The hand-off is a draft in the approval queue: no refund is executed here.",
    list: { path: "/api/ops/refunds", empty: "No refund cases", emptyHint: "Nothing open in this scope. Untick 'open only' to include closed cases.",
      title: (x) => `${S(x, "customer_ref")} · ${S(x, "category")}`, sub: (x) => [S(x, "state"), S(x, "severity"), x.amount_minor != null ? `${S(x, "amount_minor")} ${S(x, "currency")} (minor units)` : "amount not recorded"].filter(Boolean).join(" · "),
      query: [SCOPE, { k: "open_only", label: "Open only", t: "bool", dflt: true }] },
    actions: [
      { id: "rf-open", label: "Open a case", method: "POST", path: "/api/ops/refunds", fields: [SCOPE, { k: "customer_ref", label: "Customer ref", req: true },
        { k: "charge_ref", label: "Charge ref" }, { k: "category", label: "Category", t: "select", opts: ["billing", "refund", "cancel", "access", "technical", "content", "coaching", "other"] },
        { k: "severity", label: "Severity", t: "select", opts: ["emergency", "urgent", "high", "normal", "low"] }, { k: "reason", label: "Reason", t: "long" },
        { k: "wants_cancel", label: "Wants to cancel (honoured at once)", t: "bool" }, { k: "hardship", label: "Hardship", t: "bool" }, { k: "no_offers", label: "No retention offers", t: "bool" }] },
      { id: "rf-assess", label: "Assess against the terms", method: "POST", path: "/api/ops/refunds/{case_id}/assess", needsPick: true, fields: [SCOPE,
        { k: "terms.policy", label: "Policy", t: "select", req: true, opts: ["full", "prorata", "none", "custom"] }, { k: "terms.source", label: "Where the terms come from", req: true },
        { k: "terms.window_days", label: "Window (days)", t: "int" }] },
      { id: "rf-propose", label: "Propose", method: "POST", path: "/api/ops/refunds/{case_id}/propose", needsPick: true, fields: [SCOPE,
        { k: "amount_minor", label: "Amount (minor units)", t: "int" }, { k: "kind", label: "Kind" }, { k: "note", label: "Note", t: "long" }] },
      { id: "rf-approve", label: "Approve (owner, not the proposer)", method: "POST", path: "/api/ops/refunds/{case_id}/approve", role: "ops_owner", needsPick: true,
        fields: [SCOPE, { k: "confirm", label: "I confirm this approval", t: "bool" }, { k: "amount_minor", label: "Amount (minor units)", t: "int" }] },
      { id: "rf-deny", label: "Deny", method: "POST", path: "/api/ops/refunds/{case_id}/deny", needsPick: true, fields: [SCOPE, { k: "reason", label: "Reason", t: "long", req: true }] },
      { id: "rf-ret", label: "Retention options", method: "POST", path: "/api/ops/refunds/{case_id}/retention-options", needsPick: true, fields: [SCOPE] },
      { id: "rf-handoff", label: "Hand off to the refund executor", method: "POST", path: "/api/ops/refunds/{case_id}/handoff", role: "ops_owner", needsPick: true, outgoing: true, fields: [SCOPE] },
      { id: "rf-execute", label: "Refund through Stripe (needs a final approval)", method: "POST", path: "/api/ops/refunds/{case_id}/execute", role: "ops_owner", needsPick: true, outgoing: true, fields: [SCOPE] },
      { id: "rf-settle", label: "Check the refund's outcome with Stripe", method: "POST", path: "/api/ops/refunds/{case_id}/settle", role: "ops_owner", needsPick: true, fields: [SCOPE] },
      { id: "rf-reply", label: "Draft a reply to the customer", method: "POST", path: "/api/ops/refunds/{case_id}/reply", needsPick: true, outgoing: true, fields: [SCOPE, { k: "text", label: "Reply", t: "long", req: true }] },
    ],
    views: [{ path: "/api/ops/refunds/{case_id}/export", label: "Export the selected case (scrubbed)", needsPick: true, fields: [{ ...SCOPE, q: true }] }],
  },
  {
    key: "ecommerce", label: "Ecommerce", role: "ops_owner",
    intro: "Your catalogue, copy checks and recovery proposals. A catalogue stays unverified until the provider reads it back; a proposal goes to the approval queue once.",
    list: { path: "/api/ops/ecommerce/proposals", empty: "No proposals yet", emptyHint: "Proposals appear after you ask for a recovery, product ad or complementary offer." },
    views: [{ path: "/api/ops/ecommerce/catalogue", label: "Catalogue", empty404: "No catalogue loaded yet", fields: [{ k: "store_id", label: "Store id", q: true, dflt: "main" }] }],
    actions: [
      { id: "ec-put", label: "Load a catalogue manifest", method: "PUT", path: "/api/ops/ecommerce/catalogue", fields: [{ k: "manifest", label: "Manifest (JSON)", t: "json", req: true,
        hint: '{"catalog_id": "...", "provider": "...", "products": [...]}' }] },
      { id: "ec-copy", label: "Check product copy", method: "POST", path: "/api/ops/ecommerce/copy-check", fields: [{ k: "text", label: "Copy", t: "long", req: true }, { k: "product_id", label: "Product id" }] },
      { id: "ec-event", label: "Record a store event", method: "POST", path: "/api/ops/ecommerce/events", fields: [
        { k: "event_id", label: "Event id", req: true }, { k: "kind", label: "Kind", t: "select", req: true, opts: ["viewed", "add_to_cart", "checkout", "purchased", "refund"] },
        { k: "member_id", label: "Customer id", req: true }, { k: "product_id", label: "Product id", req: true }, { k: "variant_id", label: "Variant id", req: true },
        { k: "price", label: "Price", t: "number", req: true }, { k: "currency", label: "Currency", req: true }, { k: "at", label: "When (ISO time)", req: true }] },
      { id: "ec-prop", label: "Propose a message or ad", method: "POST", path: "/api/ops/ecommerce/proposals", fields: [
        { k: "kind", label: "Kind", t: "select", req: true, opts: ["recovery", "product_ad", "complementary"] }, { k: "member_id", label: "Customer id", req: true },
        { k: "channel", label: "Channel", t: "select", opts: ["email", "sms", "ads", "chat"] }, { k: "consent", label: "Consent (JSON)", t: "json", hint: '{"email": true}' }] },
      { id: "ec-submit", label: "Submit the selected proposal for approval", method: "POST", path: "/api/ops/ecommerce/proposals/{pid}/submit", needsPick: true, outgoing: true },
    ],
  },
  {
    key: "experiments", label: "Experiments", role: "ops_owner",
    intro: "Plan a test with its limits, read results, cancel or propose the launch. The launch is a draft in the approval queue; a cancelled, unapproved or expired plan is refused.",
    list: { path: "/api/ops/experiments", empty: "No experiments yet", emptyHint: "Write the hypothesis and limits below." },
    views: [{ path: "/api/ops/experiments/{xid}", label: "Selected experiment", needsPick: true }],
    actions: [
      { id: "xp-create", label: "New experiment", method: "POST", path: "/api/ops/experiments", fields: [
        { k: "hypothesis", label: "Hypothesis", t: "long", req: true }, { k: "factor", label: "Factor tested", req: true }, { k: "account", label: "Ad account" },
        { k: "control", label: "Control (JSON)", t: "json", req: true, hint: '{"name": "A", "content": "..."}' }, { k: "variants", label: "Variants (JSON list)", t: "json", req: true },
        { k: "audience.cohort", label: "Audience cohort", req: true }, { k: "allocation", label: "Allocation (JSON)", t: "json", req: true, hint: '{"A": 0.5, "B": 0.5}' },
        { k: "metric", label: "Metric (JSON)", t: "json", req: true, hint: '{"name": "...", "numerator": "...", "denominator": "..."}' },
        { k: "limits", label: "Limits (JSON)", t: "json", req: true, hint: '{"max_spend": 0, "currency": "GBP", "start": "...", "end": "...", "approved": true}' }] },
      { id: "xp-eval", label: "Evaluate the selected experiment", method: "POST", path: "/api/ops/experiments/{xid}/evaluate", needsPick: true,
        fields: [{ k: "observations", label: "Observations (JSON)", t: "json", req: true, hint: '{"arms": {"A": {"numerator": 0, "denominator": 0}}}' }] },
      { id: "xp-cancel", label: "Cancel the selected experiment", method: "POST", path: "/api/ops/experiments/{xid}/cancel", needsPick: true, fields: [{ k: "reason", label: "Reason" }] },
      { id: "xp-propose", label: "Propose the launch", method: "POST", path: "/api/ops/experiments/{xid}/propose", needsPick: true, outgoing: true,
        fields: [{ k: "adapter", label: "Ad platform", t: "select", req: true, opts: ["meta_ads", "tiktok_ads", "google_ads"] }, { k: "payload", label: "Payload (JSON)", t: "json" }] },
    ],
  },
  {
    key: "cohort", label: "Cohort economics", role: "ops_lead",
    intro: "Work out what a cohort can really carry, from cash received rather than booked. These are your numbers: nothing changes in an ad account from here.",
    actions: [
      { id: "coh", label: "Check readiness to scale", method: "POST", path: "/api/ops/cohort-economics/readiness", fields: [{ k: "cohort", label: "Cohort numbers (JSON)", t: "json", req: true }] },
      { id: "coh-r", label: "Minimum ROAS", method: "POST", path: "/api/ops/cohort-economics/minimum-roas", fields: [{ k: "expenses", label: "Expenses", t: "number", req: true }, { k: "ad_spend", label: "Ad spend", t: "number", req: true }, { k: "target_margin", label: "Target margin", t: "number", req: true }] },
    ],
  },
  {
    key: "parity", label: "Agent parity status", role: "ops_owner",
    intro: "What the bundled agent product has here, and what's still missing. Read only.",
    views: [{ path: "/api/ops/grok-parity", label: "Status" }],
    actions: [],
  },
];

export default function OpsMoney({ me }: { me: Me; go: (k: string) => void }) {
  return <><a className="underline" href="#/connections">Manage payment tools in Connections</a><OpsScreen me={me} eyebrow="Owner · money" title="Revenue and refunds" subtitle="Rev-share terms and statements, refund cases, your store and experiments. Every outgoing step waits in the approval queue." panels={PANELS} demo={<Demo />} /></>;
}
