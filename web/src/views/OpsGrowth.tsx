/* Every member, their OWN data: lead magnets, referrals, content calendar, positioning, creative brief and cold pitch on the real
   /api/ops routes (docs/API_OPS_CONTRACT.md sections 10, 14, 15, 18). Intros, posts, deliveries and pitches are approval-queue drafts. */
import type { Me } from "@/lib/api";
import { Demo } from "@/components/ui";
import { OpsScreen, type OpsPanel, type Rec } from "@/components/OpsKit";

const MAGNET = { k: "magnet", label: "Lead magnet key", req: true };

export const PANELS: OpsPanel[] = [
  {
    key: "magnets", label: "Lead magnets", role: "ops_member",
    intro: "Register the free resources you actually host, see the gaps in your ladder, record opt-ins with consent and deliver them. Delivery is a draft for approval, or BLOCKED with the reason when the delivery path isn't set up.",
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
      title: (x: Rec) => String(x.name ?? x.id), sub: (x: Rec) => [x.stage ?? x.status, x.how_known].filter(Boolean).map(String).join(" · ") },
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
      { id: "usp", label: "Check a USP line", method: "POST", path: "/api/ops/positioning/usp-check", fields: [{ k: "text", label: "USP", t: "long", req: true }, { k: "price_known", label: "Price is known", t: "bool" }] },
      { id: "cb", label: "Write a creative brief", method: "POST", path: "/api/ops/creative-brief", fields: [{ k: "testimonials", label: "Testimonials you have (one per line)", t: "list" },
        { k: "buying_reasons", label: "Why people buy (one per line)", t: "list" }, { k: "awareness", label: "Audience awareness" }, { k: "action", label: "Action wanted" },
        { k: "competitors", label: "Competitors (one per line)", t: "list" }] },
      { id: "cp", label: "Build a cold pitch", method: "POST", path: "/api/ops/cold-pitch", fields: [{ k: "prospect.name", label: "Prospect", req: true }, { k: "prospect.url", label: "Their link" },
        { k: "prospect.facts", label: "Checked facts (JSON list)", t: "json", hint: '[{"text": "...", "url": "...", "fetched_at": "...", "inspected": true}]' },
        { k: "member.offer", label: "Your offer" }, { k: "process", label: "Your process (one step per line)", t: "list", req: true }, { k: "cta.ask", label: "The ask" }] },
      { id: "cp-q", label: "Queue the selected pitch", method: "POST", path: "/api/ops/cold-pitch/{pid}/queue", needsPick: true, outgoing: true, note: "Only a pitch marked ready can be queued." },
    ],
  },
];

export default function OpsGrowth({ me }: { me: Me; go: (k: string) => void }) {
  return <OpsScreen me={me} eyebrow="Your growth kit" title="Leads, referrals and content" subtitle="Your own lead magnets, referral partners, content calendar and positioning. Only you see your records. Anything outgoing waits for approval." panels={PANELS} demo={<Demo />} />;
}
