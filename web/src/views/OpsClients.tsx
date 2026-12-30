/* Owner + coach: reporting and EOD, retention, lifecycle, fulfilment tasks on the real /api/ops routes
   (docs/API_OPS_CONTRACT.md sections 2, 3, 9, 19). Missing numbers read "no record", never a guess. */
import type { Me } from "@/lib/api";
import { Demo } from "@/components/ui";
import { OpsScreen, type OpsPanel, type Rec } from "@/components/OpsKit";

const CLIENT = { k: "client", label: "Client", req: true, clientPicker: true };
const CID = { k: "cid", label: "Client id", req: true };

export const PANELS: OpsPanel[] = [
  {
    key: "reporting", label: "Reporting and EOD", role: "ops_lead",
    intro: "Record each client's numbers as they come in, read the month so far, and check who has filed their end-of-day. A number nobody recorded shows as 'no record'.",
    views: [
      { path: "/api/ops/reporting/clients/{client}/report", label: "Client report", fields: [CLIENT, { k: "tz", label: "Time zone", q: true, dflt: "UTC" }] },
      { path: "/api/ops/reporting/clients/{client}/measurements", label: "Recorded measurements", empty404: "No measurements recorded for this client", fields: [CLIENT] },
    ],
    actions: [
      { id: "rep-add", label: "Record measurements", method: "POST", path: "/api/ops/reporting/clients/{client}/measurements", fields: [CLIENT,
        { k: "measurements", label: "Measurements (JSON list)", t: "json", req: true, hint: '[{"name": "calls_booked", "value": ..., "as_of": "YYYY-MM-DD", "person": "..."}]' }] },
      { id: "rep-eod", label: "Check end-of-day completeness", method: "POST", path: "/api/ops/reporting/eod", fields: [CLIENT,
        { k: "expected", label: "Who should report (one per line)", t: "list", req: true }, { k: "day", label: "Day (YYYY-MM-DD)", req: true }, { k: "tz", label: "Time zone" }] },
      { id: "rep-eodcfg", label: "Check EOD every day", method: "POST", path: "/api/ops/reporting/eod/config", fields: [CLIENT,
        { k: "expected", label: "Who should report (one per line)", t: "list", req: true }, { k: "tz", label: "Time zone" }] },
      { id: "rep-export", label: "Export the report to Sheets", method: "POST", path: "/api/ops/reporting/clients/{client}/export", role: "ops_owner", outgoing: true,
        note: "Goes through the owner's approval tap; if Sheets is not connected the response says what to set up.",
        fields: [CLIENT, { k: "period", label: "Period", t: "select", opts: ["month_to_date"] }, { k: "tz", label: "Time zone" }] },
    ],
  },
  {
    key: "retention", label: "Retention", role: "ops_lead",
    intro: "Record the evidence you have for a client, read the retention plan, and queue the touchpoints as drafts. Unknown pillars stay unknown.",
    views: [
      { path: "/api/ops/retention/clients/{cid}", label: "Retention plan", empty404: "No evidence recorded for this client yet", fields: [CID] },
      { path: "/api/ops/retention/onboarding-sequence", label: "Onboarding sequence to adapt", role: "ops_member" },
    ],
    actions: [
      { id: "ret-ev", label: "Record evidence", method: "PUT", path: "/api/ops/retention/clients/{cid}/evidence", fields: [CID,
        { k: "evidence", label: "Evidence (JSON object)", t: "json", req: true }, { k: "merge", label: "Merge with what is stored", t: "bool", dflt: true }] },
      { id: "ret-q", label: "Queue the touchpoint drafts", method: "POST", path: "/api/ops/retention/clients/{cid}/drafts", outgoing: true, fields: [CID] },
    ],
  },
  {
    key: "lifecycle", label: "Lifecycle", role: "ops_lead",
    intro: "Plan a contact's sequence, enrol it (owner), read its steps and respect their preferences. Steps become approval-queue drafts when they fall due.",
    list: { path: "/api/ops/lifecycle/plans", empty: "No lifecycle plans", emptyHint: "Plan the first contact's sequence below.",
      sub: (x: Rec) => [x.status, (x.data as Rec | undefined)?.planned ? "sequence planned" : ""].filter(Boolean).join(" · ") },
    views: [
      { path: "/api/ops/lifecycle/sequences/{seq_id}/steps", label: "Sequence steps", fields: [{ k: "seq_id", label: "Sequence id", t: "int", req: true }] },
      { path: "/api/ops/lifecycle/preferences/{recipient}", label: "Recipient preferences", fields: [{ k: "recipient", label: "Recipient (email or phone)", req: true }] },
    ],
    actions: [
      { id: "lc-plan", label: "Plan a sequence", method: "POST", path: "/api/ops/lifecycle/plans", fields: [
        { k: "contact.name", label: "Contact name" }, { k: "contact.email", label: "Contact email" }, { k: "contact.phone", label: "Contact phone" },
        { k: "contact.source", label: "Source" }, { k: "contact.stage", label: "Stage" }, { k: "contact.consent.email", label: "Has given email consent", t: "bool" },
        { k: "kind", label: "Kind" }, { k: "channel", label: "Channel", t: "select", opts: ["email", "sms"] }] },
      { id: "lc-enroll", label: "Enrol the selected plan", method: "POST", path: "/api/ops/lifecycle/plans/{pid}/enroll", role: "ops_owner", needsPick: true },
      { id: "lc-cancel", label: "Cancel a sequence", method: "POST", path: "/api/ops/lifecycle/sequences/{seq_id}/cancel", role: "ops_owner", fields: [
        { k: "seq_id", label: "Sequence id", t: "int", req: true }, { k: "why", label: "Why" }] },
      { id: "lc-pref", label: "Save recipient preferences", method: "PUT", path: "/api/ops/lifecycle/preferences/{recipient}", fields: [
        { k: "recipient", label: "Recipient (email or phone)", req: true }, { k: "frequency", label: "Frequency" }, { k: "channels", label: "Channels (one per line)", t: "list" },
        { k: "topics", label: "Topics (one per line)", t: "list" }, { k: "timezone", label: "Time zone" }] },
    ],
  },
  {
    key: "fulfilment", label: "Fulfilment tasks", role: "ops_lead",
    intro: "Plan a client's delivery tasks and move each one through its states. A task can't complete without an artifact and a readback; the response says what is missing.",
    views: [
      { path: "/api/ops/fulfilment/clients/{client}", label: "Client tasks", fields: [CLIENT] },
      { path: "/api/ops/fulfilment/tasks/{tid}", label: "One task", fields: [{ k: "tid", label: "Task id", req: true }] },
    ],
    actions: [
      { id: "fs-plan", label: "Plan tasks", method: "POST", path: "/api/ops/fulfilment/clients/{client}/plan", fields: [CLIENT,
        { k: "tasks", label: "Tasks (JSON list)", t: "json", req: true }, { k: "sop", label: "Delivery steps (one per line)", t: "list" }] },
      { id: "fs-assign", label: "Assign a task", method: "POST", path: "/api/ops/fulfilment/tasks/{tid}/assign", fields: [{ k: "tid", label: "Task id", req: true }, { k: "owner", label: "Owner", req: true }] },
      { id: "fs-start", label: "Start a task", method: "POST", path: "/api/ops/fulfilment/tasks/{tid}/start", fields: [{ k: "tid", label: "Task id", req: true }] },
      { id: "fs-block", label: "Mark a task blocked", method: "POST", path: "/api/ops/fulfilment/tasks/{tid}/block", fields: [{ k: "tid", label: "Task id", req: true }, { k: "reason", label: "Reason", req: true }] },
      { id: "fs-art", label: "Attach an artifact", method: "POST", path: "/api/ops/fulfilment/tasks/{tid}/artifact", fields: [{ k: "tid", label: "Task id", req: true },
        { k: "kind", label: "Kind" }, { k: "ref", label: "Reference", req: true }, { k: "ok", label: "Artifact is ok", t: "bool" }, { k: "detail", label: "Detail" }] },
      { id: "fs-read", label: "Record a readback", method: "POST", path: "/api/ops/fulfilment/tasks/{tid}/readback", fields: [{ k: "tid", label: "Task id", req: true },
        { k: "source", label: "Source", req: true }, { k: "ok", label: "Readback matched", t: "bool" }, { k: "detail", label: "Detail" }] },
      { id: "fs-q", label: "Record a quality check", method: "POST", path: "/api/ops/fulfilment/tasks/{tid}/quality", fields: [{ k: "tid", label: "Task id", req: true },
        { k: "check", label: "Check", req: true }, { k: "passed", label: "Passed", t: "bool" }, { k: "note", label: "Note" }] },
      { id: "fs-done", label: "Complete a task", method: "POST", path: "/api/ops/fulfilment/tasks/{tid}/complete", fields: [{ k: "tid", label: "Task id", req: true }] },
    ],
  },
];

export default function OpsClients({ me }: { me: Me; go: (k: string) => void }) {
  return <OpsScreen me={me} eyebrow="Owner and coaches" title="Client operations" subtitle="Reporting, end-of-day checks, retention, lifecycle sequences and delivery tasks for your clients. Outgoing steps wait for approval." panels={PANELS} demo={<Demo />} />;
}
