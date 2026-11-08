/* Owner: CRM migration plans (dry run before anything), community drafts and moderation previews, and the ops worker run
   (docs/API_OPS_CONTRACT.md sections 13, 20, 22). Applying a migration produces an action list for approval; nothing is moved here. */
import type { Me } from "@/lib/api";
import { Demo } from "@/components/ui";
import { OpsScreen, type OpsPanel } from "@/components/OpsKit";

const ACC = [{ k: "account", label: "Community account", req: true }, { k: "channel", label: "Channel", req: true }];

export const PANELS: OpsPanel[] = [
  {
    key: "migration", label: "Migration", role: "ops_owner",
    intro: "Map your old platform onto the new one, dry-run it against a snapshot, approve with your authority, then apply: applying gives an action list in the approval queue, or the reasons it was refused.",
    list: { path: "/api/ops/migration/plans", empty: "No migration plans", emptyHint: "Create a plan from your source and destination accounts below." },
    views: [{ path: "/api/ops/migration/plans/{mid}", label: "Selected plan", needsPick: true }],
    actions: [
      { id: "mig-new", label: "New migration plan", method: "POST", path: "/api/ops/migration/plans", fields: [
        { k: "source_platform", label: "Source platform", req: true }, { k: "source_account_id", label: "Source account id", req: true },
        { k: "dest_location_id", label: "Destination location id", req: true }, { k: "dest_platform", label: "Destination platform" },
        { k: "field_map", label: "Field map (JSON)", t: "json" }, { k: "stage_map", label: "Stage map (JSON)", t: "json" }, { k: "tag_map", label: "Tag map (JSON)", t: "json" }] },
      { id: "mig-dry", label: "Dry-run the selected plan", method: "POST", path: "/api/ops/migration/plans/{mid}/dry-run", needsPick: true,
        fields: [{ k: "snapshot", label: "Source snapshot (JSON)", t: "json", req: true }, { k: "target_snapshot", label: "Target snapshot (JSON)", t: "json" }] },
      { id: "mig-appr", label: "Approve the selected plan", method: "POST", path: "/api/ops/migration/plans/{mid}/approve", needsPick: true, fields: [
        { k: "authority", label: "Your authority for this account", req: true }, { k: "backup_verified", label: "Backup verified", t: "bool" },
        { k: "rollback_acknowledged", label: "Rollback plan acknowledged", t: "bool" }, { k: "builder_clearance", label: "Builder clearance given", t: "bool" }] },
      { id: "mig-apply", label: "Apply the selected plan", method: "POST", path: "/api/ops/migration/plans/{mid}/apply", needsPick: true, outgoing: true },
    ],
  },
  {
    key: "community", label: "Community", role: "ops_owner",
    intro: "Draft community posts for approval, record opt-outs and permissions, and preview moderation (reversible steps first). Nothing is posted or removed from here.",
    views: [{ path: "/api/ops/community/manifest", label: "What this workspace may do", fields: ACC.map((f) => ({ ...f, q: true })) }],
    actions: [
      { id: "co-draft", label: "Draft a post", method: "POST", path: "/api/ops/community/drafts", outgoing: true, fields: [...ACC, { k: "text", label: "Post", t: "long", req: true },
        { k: "kind", label: "Kind" }, { k: "confirmed", label: "Promises you have confirmed (one per line)", t: "list" }] },
      { id: "co-probe", label: "Check what the bot may do in this group", method: "POST", path: "/api/ops/community/probe", fields: [...ACC] },
      { id: "co-post", label: "Post to the connected group (needs your approval)", method: "POST", path: "/api/ops/community/post", outgoing: true, fields: [...ACC, { k: "text", label: "Post", t: "long", req: true }] },
      { id: "co-perm", label: "Record a permission", method: "POST", path: "/api/ops/community/permissions", fields: [...ACC, { k: "actor", label: "Who", req: true },
        { k: "capability", label: "Capability", req: true }, { k: "granted", label: "Granted", t: "bool" }] },
      { id: "co-opt", label: "Record an opt-out", method: "POST", path: "/api/ops/community/opt-out", fields: [...ACC, { k: "member_ref", label: "Member", req: true }] },
      { id: "co-mod", label: "Preview moderation", method: "POST", path: "/api/ops/community/moderation-preview", fields: [...ACC,
        { k: "report", label: "Report (JSON)", t: "json", req: true, hint: '{"message_ref": "...", "author_ref": "...", "text": "...", "reason": "...", "rule_id": "..."}' },
        { k: "rules", label: "Rules (JSON list)", t: "json", req: true, hint: '[{"id": "...", "text": "..."}]' }] },
    ],
  },
  {
    key: "worker", label: "Scheduled checks", role: "ops_owner",
    intro: "Run the scheduled ops checks for this workspace now: due lifecycle steps become drafts, EOD and retention are re-checked, stale practice plans are flagged (no nudge is sent).",
    actions: [{ id: "tick", label: "Run the checks now", method: "POST", path: "/api/ops/worker/tick" }],
  },
];

export default function OpsMigration({ me }: { me: Me; go: (k: string) => void }) {
  return <OpsScreen me={me} eyebrow="Owner · systems" title="Migration and community" subtitle="Move from your old platform safely, run your community's drafts through approval, and run the scheduled checks on demand." panels={PANELS} demo={<Demo />} />;
}
