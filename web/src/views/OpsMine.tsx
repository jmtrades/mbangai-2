/* Every member, private to them: practice plan, thinking time and their own refund requests on the real /api/ops routes
   (docs/API_OPS_CONTRACT.md sections 16, 21, 6). The practice plan is the member's only: not even the owner can open it. */
import { when, type Me } from "@/lib/api";
import { Demo } from "@/components/ui";
import { OpsScreen, type OpsPanel, type Rec } from "@/components/OpsKit";

const MINE = { k: "scope", label: "Scope", fixed: "platform_member" };

export const PANELS: OpsPanel[] = [
  {
    key: "practice", label: "Practice plan", role: "ops_member",
    intro: "Private to you. Pick one skill to practise, check in when you have, pause or opt out any time. A week with no check-in counts as unknown, never as a miss.",
    views: [{ path: "/api/ops/practice-plan", label: "Your plan", empty404: "You don't have a practice plan yet" }],
    actions: [
      { id: "pp-build", label: "Build or rebuild my plan", method: "POST", path: "/api/ops/practice-plan", fields: [
        { k: "consent.plan", label: "I want a practice plan", t: "bool" }, { k: "consent.review", label: "A coach may review my practice", t: "bool" },
        { k: "goals", label: "What you want to get better at (one per line)", t: "list" }, { k: "chosen", label: "Skill id (when asked to choose)" },
        { k: "minutes", label: "Minutes per session", t: "int" }, { k: "sessions_week", label: "Sessions per week", t: "int" }] },
      { id: "pp-in", label: "Check in", method: "POST", path: "/api/ops/practice-plan/check-in", fields: [{ k: "report.did_it", label: "I did the practice", t: "bool" }, { k: "report.note", label: "Note", t: "long" }] },
      { id: "pp-pause", label: "Pause", method: "POST", path: "/api/ops/practice-plan/pause", fields: [{ k: "until", label: "Until (YYYY-MM-DD)" }] },
      { id: "pp-resume", label: "Resume", method: "POST", path: "/api/ops/practice-plan/resume" },
      { id: "pp-opt", label: "Opt out", method: "POST", path: "/api/ops/practice-plan/opt-out", fields: [{ k: "reason", label: "Reason (optional)" }] },
      { id: "pp-ev", label: "Add evidence", method: "POST", path: "/api/ops/practice-plan/evidence", fields: [{ k: "item.ref", label: "Reference" },
        { k: "item.kind", label: "Kind", t: "select", opts: ["text", "audio", "visual"] }, { k: "item.content", label: "Content", t: "long" }, { k: "item.consent", label: "I consent to this being kept", t: "bool" }] },
    ],
  },
  {
    key: "thinking", label: "Thinking time", role: "ops_member",
    intro: "Questions worth thinking about for your business right now, a place to work through one, and time blocks around your real commitments.",
    list: { path: "/api/ops/thinking-time/sessions", empty: "No thinking sessions yet", emptyHint: "Ask for questions, then work through one.",
      title: (x: Rec) => String((x.data as Rec | undefined)?.question ?? x.ref ?? x.id) },
    actions: [
      { id: "tt-q", label: "Questions for me now", method: "POST", path: "/api/ops/thinking-time/questions", fields: [{ k: "commitments", label: "Commitments (JSON list)", t: "json", hint: '[{"title": "...", "due": "YYYY-MM-DD", "hours": ...}]' }] },
      { id: "tt-s", label: "Work through a question", method: "POST", path: "/api/ops/thinking-time/sessions", fields: [{ k: "question", label: "Question", t: "long", req: true },
        { k: "answers", label: "Your answers (one per line)", t: "list" }, { k: "perspectives", label: "Other perspectives (one per line)", t: "list" }, { k: "done", label: "I'm done with this one", t: "bool" }] },
      { id: "tt-b", label: "Plan time blocks", method: "POST", path: "/api/ops/thinking-time/blocks", fields: [{ k: "items", label: "What needs time (JSON list)", t: "json", req: true },
        { k: "working_hours", label: "Working hours (start, end)", t: "list", dflt: "09:00, 17:00" }, { k: "thinking_minutes", label: "Thinking minutes", t: "int" }] },
      { id: "tt-r", label: "Rank options", method: "POST", path: "/api/ops/thinking-time/rank", fields: [{ k: "candidates", label: "Options (JSON list)", t: "json", req: true }, { k: "assumptions", label: "Assumptions (one per line)", t: "list" }] },
    ],
  },
  {
    key: "my-refunds", label: "My refund requests", role: "ops_member",
    intro: "Ask about a charge for your own membership and follow its status. If you want to cancel, that is honoured straight away, before anything else.",
    list: { path: "/api/ops/refunds", empty: "You have no refund requests", emptyHint: "Open one below if something about a charge isn't right.",
      title: (x: Rec) => `${String(x.category ?? "request")} · opened ${typeof x.opened === "number" ? when(x.opened) : "date not recorded"}`,
      sub: (x: Rec) => `status: ${String(x.state ?? "not recorded")}${x.cancel_status ? ` · cancellation ${String(x.cancel_status)}` : ""}`,
      query: [{ ...MINE, q: true }, { k: "open_only", label: "Open only", t: "bool", dflt: false }] },
    actions: [
      { id: "my-rf", label: "Open a request", method: "POST", path: "/api/ops/refunds", fields: [MINE,
        { k: "category", label: "What it is about", t: "select", req: true, opts: ["billing", "refund", "cancel", "access", "technical", "other"], dflt: "refund" },
        { k: "charge_ref", label: "Charge reference (if you have it)" }, { k: "reason", label: "What happened", t: "long" },
        { k: "wants_cancel", label: "I want to cancel my membership", t: "bool" }, { k: "hardship", label: "This is causing me hardship", t: "bool" },
        { k: "no_offers", label: "Please don't make me retention offers", t: "bool" }] },
      { id: "my-wd", label: "Withdraw the selected request", method: "POST", path: "/api/ops/refunds/{case_id}/withdraw", needsPick: true, fields: [MINE] },
    ],
  },
];

export default function OpsMine({ me }: { me: Me; go: (k: string) => void }) {
  return <OpsScreen me={me} eyebrow="Private to you" title="My practice" subtitle="Your practice plan, your thinking time and your own requests. Your workspace owner can't open your practice plan or thinking sessions. Objection role-play and drills are on Practice calls." panels={PANELS} demo={<Demo />} />;
}
