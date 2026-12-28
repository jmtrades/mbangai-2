/* attribution-v1: the owner's ONE support queue (operator_ai/support.py). Help requests, thumbs-downs, agent errors, guardrail
   flags, missed check-ins and quiet members, oldest SLA first. Replies are posted inside the member's workspace only after you
   press the button; check-in nudges go to the Approval queue and still need your tap there. Nothing here emails anyone. */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { Field, Input, TextArea } from "@/components/form";
import { SupportAssistant } from "@/components/support";

type Item = { key: string; kind: string; label: string; tid: string; workspace: string; member: string; summary: string; demo: boolean;
  sla: "ok" | "due_soon" | "breached"; sla_due: number; age_h: number; suggested_reply: string; known_issue: string | null;
  actions: string[]; nudge_waiting?: boolean };
type Issue = { id: number; title: string; body: string; status: string; created: number };
type Q = { items: Item[]; total: number; breached: number; done: number; test_workspaces_excluded?: number; counts: Record<string, number>; labels: Record<string, string>; issues: Issue[] };

const TONE = { ok: "neutral", due_soon: "warn", breached: "bad" } as const;
function left(due: number) {
  const s = due - Date.now() / 1000, h = Math.abs(s) / 3600;
  const t = h < 1 ? `${Math.max(1, Math.round(h * 60))}m` : h < 48 ? `${Math.round(h)}h` : `${Math.round(h / 24)}d`;
  return s < 0 ? `${t} over` : `${t} left`;
}

export default function SupportQueue(_: { me: Me; go: (k: string) => void }) {
  const q = useAsync(() => api<Q>("/api/owner/support/queue?fresh=1"), []);
  const [kind, setKind] = React.useState("");
  if (q.error) return <ErrorBox error={q.error} />;
  if (!q.data) return <Skeleton className="h-64" />;
  const d = q.data, items = kind ? d.items.filter((x) => x.kind === kind) : d.items;
  return (
    <div className="grid gap-6">
      <PageHeader eyebrow="Control" title="Support queue"
        subtitle="Everything that needs a person, in one list, the most overdue first. Replies appear inside the member's workspace when you press Send; nothing is emailed."
        actions={<><Demo title="Sample-workspace rows are fictional and carry a Demo badge" /><Badge tone={d.breached ? "bad" : "ok"}>{d.breached} past SLA</Badge><Badge>{d.total} open</Badge>{d.test_workspaces_excluded ? <Badge>{d.test_workspaces_excluded} test workspaces not counted</Badge> : null}<Button size="sm" onClick={q.reload}>Refresh</Button></>} />
      <Card><CardHeader title="AI Support Assistant" subtitle="Members get instant answers from this assistant in Help and the I'm stuck panel, before anything reaches this queue. Try it here." />
        <SupportAssistant endpoint="/api/owner/support/chat" /></Card>
      <div className="flex flex-wrap gap-2" role="group" aria-label="Filter by type">
        <Button size="sm" variant={kind ? "ghost" : "primary"} onClick={() => setKind("")}>All {d.total}</Button>
        {Object.entries(d.counts).filter(([, n]) => n).map(([k, n]) => (
          <Button key={k} size="sm" variant={kind === k ? "primary" : "ghost"} onClick={() => setKind(k)}>{d.labels[k]} {n}</Button>))}
      </div>
      {items.length ? <div className="grid gap-3">{items.map((x) => <Row key={x.key} x={x} reload={q.reload} />)}</div>
        : <Card><Empty title="Nothing waiting" hint="New help requests, thumbs-downs, errors and missed check-ins show up here." /></Card>}
      <Issues issues={d.issues} reload={q.reload} />
    </div>
  );
}

function Row({ x, reload }: { x: Item; reload: () => void }) {
  const [text, setText] = React.useState(x.suggested_reply); const [open, setOpen] = React.useState(false);
  const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(false);
  const act = async (action: string) => {
    setBusy(true); setErr(undefined);
    try { await api("/api/owner/support/act", { key: x.key, action, text }); reload(); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  return (
    <Card className="p-5" data-support-item={x.kind}>
      <div className="flex flex-wrap items-center gap-2">
        <Badge tone={TONE[x.sla]}>{left(x.sla_due)}</Badge><Badge>{x.label}</Badge>
        {x.demo && <Badge tone="warn">Demo</Badge>}{x.known_issue && <Badge tone="warn">Known issue</Badge>}
        <span className="text-[13px] font-medium">{x.member || "Member"}</span>
        {x.workspace && x.workspace.trim().toLowerCase() !== x.member?.trim().toLowerCase() && <span className="text-[12px] text-muted-foreground">· {x.workspace}</span>}
      </div>
      <p className="mt-2 text-[14px]">{x.summary}</p>
      {err !== undefined && <div className="mt-2"><ErrorBox error={err} /></div>}
      {open ? (
        <div className="mt-3 grid gap-2">
          <TextArea rows={3} value={text} onChange={(e) => setText(e.target.value)} aria-label="Reply" />
          <div className="flex flex-wrap gap-2">
            {x.actions.includes("reply") && <Button size="sm" variant="primary" disabled={busy} onClick={() => act("reply")}>Send in-app reply</Button>}
            {x.actions.includes("nudge") && (x.nudge_waiting ? <Badge>Nudge already in the Approval queue</Badge>
              : <Button size="sm" variant="primary" disabled={busy} onClick={() => act("nudge")}>Add nudge to Approval queue</Button>)}
            <Button size="sm" variant="ghost" disabled={busy} onClick={() => act("resolve")}>Resolve without reply</Button>
            <Button size="sm" variant="ghost" onClick={() => setOpen(false)}>Cancel</Button>
          </div>
        </div>
      ) : <div className="mt-3"><Button size="sm" onClick={() => setOpen(true)}>{x.actions.includes("nudge") ? "Review nudge" : "Review reply"}</Button></div>}
    </Card>
  );
}

function Issues({ issues, reload }: { issues: Issue[]; reload: () => void }) {
  const [title, setTitle] = React.useState(""); const [body, setBody] = React.useState(""); const [err, setErr] = React.useState<unknown>();
  const save = async (p: unknown) => { setErr(undefined); try { await api("/api/owner/support/issues", p); setTitle(""); setBody(""); reload(); } catch (e) { setErr(e); } };
  return (
    <Card className="p-5">
      <CardHeader title="Known issues" subtitle="Active issues show as a banner for every member, so they don't each have to ask." />
      <ul className="mt-3 grid gap-2">{issues.map((i) => (
        <li key={i.id} className="flex items-center justify-between gap-3 text-[14px]"><span>{i.title}</span>
          <Button size="sm" variant="ghost" onClick={() => save({ id: i.id, status: "resolved" })}>Mark fixed</Button></li>))}
        {!issues.length && <li className="text-[13px] text-muted-foreground">No active issues. Members see no banner.</li>}</ul>
      <div className="mt-4 grid gap-2 md:grid-cols-[1fr_2fr_auto] md:items-end">
        <Field label="Title"><Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="Funnel publishing is slow" /></Field>
        <Field label="What members should know"><Input value={body} onChange={(e) => setBody(e.target.value)} placeholder="We're on it; drafts are safe." /></Field>
        <Button variant="primary" disabled={title.trim().length < 4} onClick={() => save({ title, body })}>Post banner</Button>
      </div>
      {err !== undefined && <div className="mt-2"><ErrorBox error={err} /></div>}
    </Card>
  );
}
