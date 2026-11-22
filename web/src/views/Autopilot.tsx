/* addendum c87a9f85 OB-3 / OB-9: what Autopilot is running at #/autopilot. Each job shows its timeline: what was read, what was
   decided and why, in plain words, plus what's waiting for the member. Changes to accounts wait in Approvals; nothing here sends or
   spends. A job without its account connected shows one honest blocked step (no credits used). */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";

interface Entry { at: number; text: string; status: string }
interface Job { id: number; domain: string; name: string; status: string; next_check: number; blocked: { reason?: string; connect?: string; charged?: number }; timeline: Entry[] }
interface Report { did: string[]; worked: string[]; killed: string[]; scaling: string[]; next: string[]; needs_you: string[] }

const STATUS: Record<string, [string, "ok" | "warn" | undefined]> = {
  running: ["Running", "ok"], blocked: ["Needs a connection", "warn"], needs_member: ["Needs you", "warn"], paused: ["Paused", undefined],
};
const when = (t: number) => new Date(t * 1000).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export default function AutopilotView({ go }: { me: Me; go: (k: string) => void }) {
  const jobs = useAsync(() => api<{ jobs: Job[] }>("/api/operator/jobs"), []);
  const rep = useAsync(() => api<Report>("/api/operator/report"), []);
  const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(0);
  const act = async (id: number, what: "pause" | "resume") => {
    setErr(undefined); setBusy(id);
    try { await api(`/api/operator/jobs/${id}/${what}`, {}); jobs.reload(); rep.reload(); } catch (e) { setErr(e); } finally { setBusy(0); }
  };
  if (jobs.error) return <ErrorBox error={jobs.error} />;
  if (!jobs.data) return <Skeleton className="h-48" />;
  const list = jobs.data.jobs; const r = rep.data;
  return (
    <>
      <PageHeader title="Autopilot" subtitle="What I'm running for you, what I decided and why. Changes to your accounts wait for your OK in Approvals." />
      {err !== undefined && <div className="mb-3"><ErrorBox error={err} /></div>}
      {r && (r.needs_you.length > 0 || r.did.length > 0) && (
        <Card className="mb-4" data-testid="operator-week">
          <CardHeader title="This week" />
          {([["What needs you", r.needs_you], ["What I did", r.did], ["What I'm scaling", r.scaling], ["What I stopped", r.killed]] as [string, string[]][])
            .filter(([, xs]) => xs.length).map(([h, xs]) => (
              <div key={h} className="mb-3 last:mb-0"><p className="text-[12px] font-medium text-muted-foreground">{h}</p>
                <ul className="mt-1 grid gap-1 text-[13px]">{xs.slice(0, 6).map((x, i) => <li key={i}>{x}</li>)}</ul></div>))}
          {r.needs_you.length > 0 && <Button className="mt-2" onClick={() => go("queue")}>Open Approvals</Button>}
        </Card>
      )}
      {list.length === 0 ? (
        <Card><p className="text-[13px] text-muted-foreground">Nothing is running yet. Ask in chat to run your ads, funnel, webinar or outreach and it shows up here.</p></Card>
      ) : list.map((j) => {
        const [label, tone] = STATUS[j.status] || [j.status, undefined];
        return (
          <Card key={j.id} className="mb-4" data-testid="operator-job">
            <CardHeader title={j.name} subtitle={j.status === "running" ? `Next check ${when(j.next_check)}` : j.blocked?.reason || ""}
              actions={<span className="flex items-center gap-2"><Badge tone={tone}>{label}</Badge>
                {j.status === "running" ? <Button disabled={busy === j.id} onClick={() => act(j.id, "pause")}>Pause</Button>
                  : j.status !== "blocked" ? <Button disabled={busy === j.id} onClick={() => act(j.id, "resume")}>Resume</Button> : null}</span>} />
            {j.status === "blocked" && <p className="mb-3 text-[12.5px] text-muted-foreground">No credits were used. It starts by itself once the account is connected.
              {j.blocked?.connect ? <> <Button className="ml-2" onClick={() => go("settings")}>Connect</Button></> : null}</p>}
            <ol className="grid gap-2 border-l border-border pl-3">
              {j.timeline.slice().reverse().slice(0, 30).map((e, i) => (
                <li key={i} className="text-[13px]"><span className="text-[11.5px] tabular-nums text-muted-foreground">{when(e.at)}</span>
                  <p>{e.text}</p></li>))}
            </ol>
          </Card>
        );
      })}
    </>
  );
}
