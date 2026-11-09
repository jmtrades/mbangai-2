/* Owner (and coach for cadence): hiring pipeline, team capacity and team cadence on the real /api/ops routes
   (docs/API_OPS_CONTRACT.md sections 4 and 5). Job posts and outreach become approval-queue drafts; decisions are drafts for the owner. */
import type { Me } from "@/lib/api";
import { Demo } from "@/components/ui";
import { OpsScreen, type OpsPanel } from "@/components/OpsKit";

export const PANELS: OpsPanel[] = [
  {
    key: "hiring", label: "Hiring pipeline", role: "ops_owner",
    intro: "One scorecard per role, then applicants, a shortlist and decisions. Job posts and outreach wait in the approval queue; a post with an income claim is blocked. Every decision stays yours.",
    list: { path: "/api/ops/hiring/roles", empty: "No open roles", emptyHint: "Write the scorecard for your first role below." },
    views: [
      { path: "/api/ops/hiring/roles/{rid}/shortlist", label: "Shortlist for the selected role", needsPick: true },
      { path: "/api/ops/hiring/roles/{rid}/application-form", label: "Application form for the selected role", needsPick: true },
    ],
    actions: [
      { id: "h-role", label: "New role scorecard", method: "POST", path: "/api/ops/hiring/roles", fields: [
        { k: "role", label: "Role", req: true }, { k: "mission", label: "Mission", t: "long" }, { k: "outcomes", label: "Outcomes (one per line)", t: "list" },
        { k: "competencies", label: "Competencies (one per line)", t: "list" }, { k: "non_negotiables", label: "Non-negotiables (one per line)", t: "list" },
        { k: "pay", label: "Pay" }] },
      { id: "h-post", label: "Draft the job post", method: "POST", path: "/api/ops/hiring/roles/{rid}/job-post", needsPick: true, outgoing: true, fields: [{ k: "channel", label: "Where it will be posted" }] },
      { id: "h-apply", label: "Add an applicant", method: "POST", path: "/api/ops/hiring/roles/{rid}/applicants", needsPick: true, fields: [
        { k: "application.name", label: "Name", req: true }, { k: "application.text", label: "Application text", t: "long", req: true }] },
      { id: "h-out", label: "Draft outreach to a candidate", method: "POST", path: "/api/ops/hiring/roles/{rid}/outreach", needsPick: true, outgoing: true, fields: [
        { k: "candidate.name", label: "Candidate name", req: true }, { k: "candidate.url", label: "Profile link" }, { k: "candidate.why", label: "Why them", t: "long" }, { k: "channel", label: "Channel" }] },
      { id: "h-dec", label: "Draft a decision", method: "POST", path: "/api/ops/hiring/roles/{rid}/decisions", needsPick: true, fields: [
        { k: "person", label: "Person", req: true }, { k: "kind", label: "Decision", t: "select", req: true, opts: ["offer", "decline", "extend_trial", "end_trial", "promote", "end_employment"] },
        { k: "evidence", label: "Evidence (one per line)", t: "list" }] },
    ],
  },
  {
    key: "capacity", label: "Team capacity", role: "ops_owner",
    intro: "Your own numbers in, the bottleneck out: hiring need, enablement, demand, or unknown when the numbers are missing. Nothing is hired or spent.",
    list: { path: "/api/ops/team/capacity", empty: "No capacity models yet", emptyHint: "Run the model below with your own numbers." },
    actions: [
      { id: "cap", label: "Run the capacity model", method: "POST", path: "/api/ops/team/capacity", fields: [{ k: "numbers", label: "Your numbers (JSON)", t: "json", req: true,
        hint: '{"goal_revenue": ..., "price": ..., "team": [{"name": "...", "role": "...", "hours_per_day": ...}]}' }] },
      { id: "plan", label: "Team plan for a role", method: "POST", path: "/api/ops/team/plan", fields: [{ k: "role", label: "Role" }, { k: "numbers", label: "Your numbers (JSON)", t: "json", req: true }] },
    ],
  },
  {
    key: "cadence", label: "Team cadence", role: "ops_lead",
    intro: "Meetings, hand-offs, progression and workload splits from your team's real records. Proposals only; the owner decides.",
    views: [{ path: "/api/ops/team-cadence", label: "Latest operating plan", empty404: "No operating plan yet", emptyNull: "No operating plan yet" }],
    actions: [
      { id: "cad", label: "Build the operating plan", method: "POST", path: "/api/ops/team-cadence", fields: [{ k: "member", label: "Team facts (JSON)", t: "json", req: true,
        hint: '{"sales_cycle_days": ..., "timezone": "...", "team": [{"name": "...", "role": "...", "workdays_per_week": ..., "start_hour": ..., "end_hour": ...}]}' }] },
      { id: "cad-h", label: "Check a hand-off", method: "POST", path: "/api/ops/team-cadence/handoff", fields: [
        { k: "task.assignee", label: "Assignee" }, { k: "task.outcome", label: "Outcome" }, { k: "task.how", label: "How", t: "long" }, { k: "task.deadline", label: "Deadline" },
        { k: "task.resources", label: "Resources" }, { k: "task.blockers", label: "Blockers" }] },
      { id: "cad-p", label: "Progression review", method: "POST", path: "/api/ops/team-cadence/progression", fields: [
        { k: "person", label: "Person", req: true }, { k: "records", label: "Records (JSON list)", t: "json", req: true }] },
      { id: "cad-s", label: "Workload split", method: "POST", path: "/api/ops/team-cadence/split", fields: [{ k: "workload", label: "Workload records (JSON)", t: "json", req: true }] },
      { id: "cad-m", label: "Missed-target review", method: "POST", path: "/api/ops/team-cadence/missed-target", fields: [
        { k: "person", label: "Person", req: true }, { k: "target", label: "Target", t: "number" }, { k: "actual", label: "Actual", t: "number" },
        { k: "days_observed", label: "Days observed", t: "int" }, { k: "sales_cycle_days", label: "Sales cycle (days)", t: "int" }, { k: "notes", label: "Notes", t: "long" }] },
    ],
  },
  {
    key: "cleaner", label: "Neglected leads", role: "ops_owner",
    intro: "Move leads nobody has touched to one named person, on the record. A sweep only drafts messages: every one waits in the approval queue.",
    list: { path: "/api/ops/cleaner-transfers", empty: "No leads have been moved yet" },
    actions: [
      { id: "cl-c", label: "Who owns this lead's commission?", method: "POST", path: "/api/ops/checks/commission-owner", role: "ops_lead", fields: [{ k: "lead_id", label: "Lead", req: true }, { k: "original_owner", label: "Original owner" }, { k: "transfers", label: "Recorded transfers (JSON)", t: "json" }] },
      { id: "cl-a", label: "Move neglected leads", method: "POST", path: "/api/ops/cleaner/assign", fields: [{ k: "cleaner", label: "Who takes them", req: true }, { k: "older_than_days", label: "Untouched for how many days", t: "int" }, { k: "reason", label: "Reason" }] },
      { id: "cl-s", label: "Draft reactivation messages", method: "POST", path: "/api/ops/cleaner/{cleaner}/sweep", outgoing: true, fields: [{ k: "cleaner", label: "Who has them", req: true }] },
    ],
  },
];

export default function OpsTeam({ me }: { me: Me; go: (k: string) => void }) {
  return <OpsScreen me={me} eyebrow="Team" title="Hiring and team" subtitle="Roles, applicants and decisions; capacity from your own numbers; the team's operating rhythm. Drafts for the owner, never automatic." panels={PANELS} demo={<Demo />} />;
}
