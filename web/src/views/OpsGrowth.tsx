/* Every member, their OWN data: lead magnets, referrals, content calendar, positioning, creative brief and cold pitch on the real
   /api/ops routes (docs/API_OPS_CONTRACT.md sections 10, 14, 15, 18). Intros, posts, deliveries and pitches are approval-queue drafts. */
import type { Me } from "@/lib/api";
import { Demo } from "@/components/ui";
import { OpsScreen, plain, type OpsPanel, type Rec } from "@/components/OpsKit";

const MAGNET = { k: "magnet", label: "Lead magnet key", req: true };

export const PANELS: OpsPanel[] = [
  {
    key: "magnets", label: "Lead magnets", role: "ops_member",
    intro: "Register the free resources you actually host, see the gaps in your ladder, record opt-ins with consent and deliver them. Delivery is a draft for approval. If your delivery path isn't set up yet, it is held and you see why.",
    views: [
      { path: "/api/ops/lead-magnets/ladder", label: "Your ladder" },
      { path: "/api/ops/lead-magnets/weekly-plan", label: "Weekly email plan" },
      { path: "/api/ops/lead-magnets/{magnet}", label: "One lead magnet", fields: [MAGNET] },
      { path: "/api/ops/lead-magnets/captures/{cid}", label: "One opt-in", fields: [{ k: "cid", label: "Capture id", t: "int", req: true }] },
    ],
    actions: [
      { id: "lm-reg", label: "Register a resource", method: "POST", path: "/api/ops/lead-magnets/assets", fields: [MAGNET, { k: "title", label: "Title", req: true },
        { k: "tier", label: "Tier", t: "select", req: true, opts: ["quick_resource", "free_training", "webinar"], dflt: "quick_resource" },
        { k: "location", label: "Where it is hosted (link)", req: true }, { k: "keyword", label: "Comment keyword" }] },
      { id: "lm-cap", label: "Record an opt-in", method: "POST", path: "/api/ops/lead-magnets/{magnet}/captures", fields: [MAGNET, { k: "recipient", label: "Recipient", req: true },
        { k: "source", label: "Source", t: "select", req: true, opts: ["opt_in_form", "comment_keyword"], dflt: "opt_in_form" },
        { k: "consent.given", label: "They ticked consent themselves", t: "bool" }, { k: "consent.text", label: "Consent wording they saw" }] },
      { id: "lm-ful", label: "Deliver an opt-in", method: "POST", path: "/api/ops/lead-magnets/captures/{cid}/fulfil", outgoing: true, fields: [{ k: "cid", label: "Capture id", t: "int", req: true }] },
      { id: "lm-path", label: "Approve your delivery path", method: "POST", path: "/api/ops/lead-magnets/{magnet}/paths", role: "ops_owner", fields: [MAGNET, { k: "channel", label: "Channel", t: "select", opts: ["email"] }] },
      { id: "lm-wd", label: "Withdraw someone (stop all sends)", method: "POST", path: "/api/ops/lead-magnets/withdraw", fields: [{ k: "recipient", label: "Recipient", req: true }, { k: "channel", label: "Channel" }] },
    ],
  },
  {
    key: "referrals", label: "Referrals", role: "ops_member",
    intro: "Map the people who know your buyers, agree terms in writing, and draft introductions for approval.",
    list: { path: "/api/ops/referrals", pick: "contacts", empty: "No referral contacts yet", emptyHint: "Add someone you know, or paste a list to map.",
      title: (x: Rec) => String(x.name ?? x.id), sub: (x: Rec) => [x.stage ?? x.status, x.how_known].filter(Boolean).map((v) => plain(String(v))).join(" · ") },
    views: [{ path: "/api/ops/referrals", label: "Summary and terms" }],
    actions: [
      { id: "ref-add", label: "Add a contact", method: "POST", path: "/api/ops/referrals/contacts", fields: [{ k: "name", label: "Name", req: true },
        { k: "how_known", label: "How you know them", req: true }, { k: "company", label: "Company" }, { k: "channel", label: "Channel" }] },
      { id: "ref-map", label: "Map contacts from text", method: "POST", path: "/api/ops/referrals/map", fields: [{ k: "text", label: "Names and how you know them", t: "long", req: true }] },
      { id: "ref-terms", label: "Set referral terms", method: "PUT", path: "/api/ops/referrals/terms", fields: [{ k: "pct", label: "Percentage", t: "number" },
        { k: "earned_on", label: "Earned on" }, { k: "pay_timing", label: "Paid when" }] },
      { id: "ref-agreed", label: "Record terms agreed (selected contact)", method: "POST", path: "/api/ops/referrals/contacts/{cid}/terms-agreed", needsPick: true,
        fields: [{ k: "written_record", label: "Where the written agreement is", req: true }] },
      { id: "ref-intro", label: "Draft an introduction (selected contact)", method: "POST", path: "/api/ops/referrals/contacts/{cid}/intro", needsPick: true, outgoing: true },
      { id: "ref-adv", label: "Move the selected contact on", method: "POST", path: "/api/ops/referrals/contacts/{cid}/advance", needsPick: true, fields: [
        { k: "to", label: "New stage", req: true }, { k: "evidence", label: "Evidence", req: true }, { k: "amount", label: "Amount", t: "number" }] },
    ],
  },
  {
    key: "content", label: "Content calendar", role: "ops_member",
    intro: "Register footage and assets you have the rights to, then build a calendar from them. Queued posts are drafts: approving is not publishing.",
    list: { path: "/api/ops/content/calendars", empty: "No calendars yet", emptyHint: "Build your first calendar below." },
    views: [{ path: "/api/ops/content/assets", label: "Your registered assets" }],
    actions: [
      { id: "ce-asset", label: "Register an asset", method: "POST", path: "/api/ops/content/assets", fields: [{ k: "kind", label: "Kind", req: true }, { k: "title", label: "Title", req: true },
        { k: "ref", label: "Where it is (link or file ref)", req: true }, { k: "rights", label: "Rights" }, { k: "rights_evidence", label: "Rights evidence" }] },
      { id: "ce-cal", label: "Build a calendar", method: "POST", path: "/api/ops/content/calendar", outgoing: true, fields: [{ k: "days", label: "Days", t: "int", dflt: "14" },
        { k: "networks", label: "Networks (one per line)", t: "list", dflt: "instagram" }, { k: "resources", label: "What you have to work with", t: "long" },
        { k: "queue", label: "Queue the posts as drafts", t: "bool", dflt: true }] },
    ],
  },
  {
    key: "positioning", label: "Positioning and pitches", role: "ops_member",
    intro: "Your offer positioning, a creative brief for your ads, and cold pitches built only from facts you checked. A pitch that still needs a person or is blocked says why.",
    list: { path: "/api/ops/cold-pitch", empty: "No cold pitches yet", emptyHint: "Build one from a prospect's checked facts below." },
    views: [
      { path: "/api/ops/positioning", label: "Latest positioning", empty404: "No positioning saved yet", emptyNull: "No positioning saved yet" },
      { path: "/api/ops/creative-brief", label: "Creative briefs" },
    ],
    actions: [
      { id: "pos", label: "Work out positioning", method: "POST", path: "/api/ops/positioning", fields: [{ k: "member.offer", label: "Offer", req: true },
        { k: "member.avatar", label: "Who it is for" }, { k: "member.pain", label: "Their main pain", t: "long" }, { k: "member.price", label: "Price" },
        { k: "research", label: "Research notes or links (one per line)", t: "list" }] },
      { id: "possave", label: "Save positioning to my profile", method: "POST", path: "/api/ops/positioning/save", fields: [] },
      { id: "usp", label: "Check a USP line", method: "POST", path: "/api/ops/positioning/usp-check", fields: [{ k: "text", label: "USP", t: "long", req: true }, { k: "price_known", label: "Price is known", t: "bool" }] },
      { id: "cb", label: "Write a creative brief", method: "POST", path: "/api/ops/creative-brief", fields: [{ k: "testimonials", label: "Testimonials you have (one per line)", t: "list" },
        { k: "buying_reasons", label: "Why people buy (one per line)", t: "list" }, { k: "awareness", label: "Audience awareness" }, { k: "action", label: "Action wanted" },
        { k: "competitors", label: "Competitors (one per line)", t: "list" }] },
      { id: "cp", label: "Build a cold pitch", method: "POST", path: "/api/ops/cold-pitch", fields: [{ k: "prospect.name", label: "Prospect", req: true }, { k: "prospect.url", label: "Their link" },
        { k: "prospect.facts", label: "Checked facts (a list in JSON format)", t: "json", hint: '[{"text": "...", "url": "...", "fetched_at": "...", "inspected": true}]' },
        { k: "member.offer", label: "Your offer" }, { k: "process", label: "Your process (one step per line)", t: "list", req: true }, { k: "cta.ask", label: "The ask" }] },
      { id: "cp-q", label: "Queue the selected pitch", method: "POST", path: "/api/ops/cold-pitch/{pid}/queue", needsPick: true, outgoing: true, note: "Only a pitch marked ready can be queued." },
    ],
  },
  {
    key: "workflows", label: "Step-by-step workflows", role: "ops_member",
    intro: "The worked procedures behind your agent. Fit one to your business, or check a draft against it. Nothing here is sent anywhere.",
    list: { path: "/api/ops/sop/workflows", title: (x) => String(x.title ?? x.workflow ?? "workflow"), sub: (x) => `${String(x.workflow ?? "")}: ${String(x.purpose ?? "")}`, empty: "No workflows are available yet" },
    actions: [
      { id: "sop-adapt", label: "Fit a workflow to my business", method: "POST", path: "/api/ops/sop/workflows/{wf}/adapt", fields: [{ k: "wf", label: "Workflow key", req: true }] },
      { id: "sop-check", label: "Check a draft against a workflow", method: "POST", path: "/api/ops/sop/workflows/{wf}/check", fields: [{ k: "wf", label: "Workflow key", req: true }, { k: "output", label: "Your draft", t: "long", req: true }] },
    ],
  },
  {
    key: "funnels", label: "Book and challenge funnels", role: "ops_member",
    intro: "Plan a book funnel or a challenge, and check the copy. These are drafts: nothing is published or sent from here.",
    list: { path: "/api/ops/challenge/manifests", empty: "No challenge plans yet", emptyHint: "Build one below" },
    actions: [
      { id: "bf", label: "Plan a book funnel", method: "POST", path: "/api/ops/book-funnel", fields: [{ k: "member.offer", label: "Offer", req: true }, { k: "member.avatar", label: "Who it is for" }] },
      { id: "bf-c", label: "Check book funnel copy", method: "POST", path: "/api/ops/book-funnel/copy-check", fields: [{ k: "text", label: "Copy", t: "long", req: true }, { k: "book_format", label: "Book format", req: true }] },
      { id: "ch-fit", label: "Is a challenge a fit?", method: "POST", path: "/api/ops/challenge/fit", fields: [{ k: "plan", label: "Plan (JSON)", t: "json", req: true }] },
      { id: "ch-man", label: "Build a challenge plan", method: "POST", path: "/api/ops/challenge/manifest", fields: [{ k: "plan", label: "Plan (JSON)", t: "json", req: true }] },
    ],
  },
  {
    key: "profile-funnel", label: "Profile funnel", role: "ops_member",
    intro: "Line your profile up with your offer, keep what you saw from competitors with its source, and check copy for claims you can't back up.",
    list: { path: "/api/ops/profile-funnel/observations", empty: "No competitor notes yet", emptyHint: "Add one with its source" },
    actions: [
      { id: "pf-a", label: "Check my profile against my offer", method: "POST", path: "/api/ops/profile-funnel/align", fields: [{ k: "member.offer", label: "Offer", req: true }, { k: "member.avatar", label: "Who it is for" }] },
      { id: "pf-auth", label: "Check an authority claim", method: "POST", path: "/api/ops/profile-funnel/authority-check", fields: [{ k: "text", label: "Claim", t: "long", req: true }] },
      { id: "pf-c", label: "Check profile copy", method: "POST", path: "/api/ops/profile-funnel/copy-check", fields: [{ k: "draft", label: "Draft", t: "long", req: true }] },
      { id: "pf-o", label: "Add a competitor note", method: "POST", path: "/api/ops/profile-funnel/observations", fields: [{ k: "competitor", label: "Competitor", req: true }, { k: "change", label: "What changed", req: true }, { k: "url", label: "Source link", req: true },
        { k: "observed_at", label: "Date seen (YYYY-MM-DD)", req: true }, { k: "source_text", label: "Text from the source", t: "long", req: true }, { k: "quote", label: "Exact quote", req: true }] },
    ],
  },
  {
    key: "local-seo", label: "Local SEO pages", role: "ops_member",
    intro: "Draft service-area pages from true facts about real locations. A page you can't back with facts stays out. Publishing has its own approval.",
    list: { path: "/api/ops/local-seo/plans", empty: "No local SEO plans yet", emptyHint: "Draft one below" },
    actions: [
      { id: "seo", label: "Draft a plan", method: "POST", path: "/api/ops/local-seo/plans", fields: [{ k: "facts", label: "Facts per location (JSON)", t: "json", req: true }, { k: "pairs", label: "Location and service pairs (JSON)", t: "json", req: true, hint: '[["Leeds", "boiler repair"]]' }, { k: "domain", label: "Your domain" }] },
    ],
  },
  {
    key: "checks", label: "Ad and funnel checks", role: "ops_member",
    intro: "Advice on the numbers you give. These checks don't touch an ad account and don't send anything.",
    actions: [
      { id: "ck-kill", label: "Should this ad stop?", method: "POST", path: "/api/ops/checks/ad-kill", fields: [{ k: "row", label: "Ad numbers (JSON)", t: "json", req: true, hint: '{"cpr": 40, "target": 50, "ctr": 0.9}' }] },
      { id: "ck-bud", label: "Check a budget change", method: "POST", path: "/api/ops/checks/ad-budget", fields: [{ k: "current_daily", label: "Daily budget now", t: "number", req: true }, { k: "proposed_daily", label: "Proposed daily budget", t: "number", req: true }, { k: "approved_daily_cap", label: "Approved daily cap", t: "number", req: true },
        { k: "current_days", label: "Days planned now", t: "int", req: true }, { k: "proposed_days", label: "Proposed days", t: "int", req: true }, { k: "approved_days", label: "Approved days", t: "int", req: true }, { k: "profitable", label: "Profitable", t: "bool" }, { k: "learning_window_days", label: "Learning window (days)", t: "int", req: true }, { k: "days_running", label: "Days running", t: "int", req: true }] },
      { id: "ck-pro", label: "Check ad text for refused tactics", method: "POST", path: "/api/ops/checks/ad-prohibited", fields: [{ k: "text", label: "Text", t: "long", req: true }] },
      { id: "ck-em", label: "Plan emails before a booked call", method: "POST", path: "/api/ops/checks/booked-email-plan", note: "A plan to review. Nothing is scheduled or sent.", fields: [{ k: "booking_at", label: "Call time (YYYY-MM-DDTHH:MM)", req: true }, { k: "now", label: "Now (YYYY-MM-DDTHH:MM)", req: true }, { k: "existing_reminders", label: "Reminders already set", t: "int" }] },
      { id: "ck-web", label: "Lay out a recurring webinar month", method: "POST", path: "/api/ops/checks/webinar-calendar", fields: [{ k: "spec", label: "Webinar plan (JSON)", t: "json", req: true }, { k: "year", label: "Year", t: "int" }, { k: "month", label: "Month", t: "int" }] },
      { id: "ck-com", label: "Which community platform fits?", method: "POST", path: "/api/ops/checks/community-platform", fields: [{ k: "context", label: "Your community today (JSON)", t: "json", req: true }] },
      { id: "ck-split", label: "Check a spend split", method: "POST", path: "/api/ops/checks/spend-split", role: "ops_lead", fields: [{ k: "allocations", label: "Percent per cohort or channel (JSON)", t: "json", req: true }] },
    ],
  },
  {
    key: "sales-review", label: "Sales conversation review", role: "ops_member",
    intro: "Paste a call or chat you're allowed to review. You get what worked and what to change. It stays in your workspace.",
    actions: [
      { id: "convo", label: "Review a conversation", method: "POST", path: "/api/ops/sales-review", fields: [{ k: "text", label: "Transcript", t: "long", req: true }, { k: "rep", label: "Who was selling" }] },
    ],
  },
];

export default function OpsGrowth({ me }: { me: Me; go: (k: string) => void }) {
  return <OpsScreen me={me} eyebrow="Your growth kit" title="Leads, referrals and content" subtitle="Your own lead magnets, referral partners, content calendar and positioning. Only you see your records. Anything outgoing waits for approval." panels={PANELS} demo={<Demo />} />;
}
