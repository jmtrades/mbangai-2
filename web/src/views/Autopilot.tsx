/* addendum c87a9f85 OB-3 / OB-9: what Autopilot is running at #/autopilot. Each job shows its timeline: what was read, what was
   decided and why, in plain words, plus what's waiting for the member. Changes to accounts wait in Approvals; nothing here sends or
   spends. A job without its account connected shows one honest blocked step (no credits used). */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { InboxSetter } from "@/components/InboxSetter";
import { AutopilotRules } from "@/components/AutopilotRules";

function GoalInput({placeholder="Book 5 calls this month with a $20/day ad spend cap", ...props}: React.ComponentProps<"textarea">) {
  return <textarea rows={2} maxLength={300} className="min-w-0 flex-1 basis-[220px] rounded-md border border-border bg-background px-3 py-2 text-[13px]" aria-label="Your goal" placeholder={placeholder} {...props} />;
}

interface Entry { at: number; text: string; status: string }
interface Job { id: number; domain: string; name: string; status: string; next_check: number; blocked: { reason?: string; connect?: string; charged?: number; not_built?: boolean }; timeline: Entry[];
  caps?: { daily_budget_cap?: number; monthly_spend_cap?: number; max_step_pct?: number }; goal?: { calls?: number; period?: string; currency?: string; target_roas?: number } }
interface Report { did: string[]; worked: string[]; killed: string[]; scaling: string[]; next: string[]; needs_you: string[] }

const STATUS: Record<string, [string, "ok" | "warn" | undefined]> = {
  running: ["Running", "ok"], blocked: ["Needs a connection", "warn"], needs_member: ["Needs you", "warn"], paused: ["Paused", undefined], stopped: ["Stopped", undefined],
};
const when = (t: number) => new Date(t * 1000).toLocaleString(undefined, { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" });

export default function AutopilotView({ me, go }: { me: Me; go: (k: string) => void }) {
  const cur = ({ GBP: "£", USD: "$", EUR: "€", AUD: "A$", CAD: "C$", NZD: "NZ$" } as Record<string,string>)[me.currency?.toUpperCase() || "USD"] ?? (me.currency ? me.currency.toUpperCase() + " " : "");
  const jobs = useAsync(() => api<{ jobs: Job[] }>("/api/operator/jobs"), []);
  const rep = useAsync(() => api<Report>("/api/operator/report"), []);
  const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(0);
  const [goal, setGoal] = React.useState("");
  // t985u: the page was read once, so a job's checks, a pause from another tab or a "needs you" never showed until a manual reload.
  // While a job is live and this tab is in front, re-read every 20 seconds.
  const live = (jobs.data?.jobs ?? []).some((j) => j.status === "running" || j.status === "blocked" || j.status === "needs_member");
  React.useEffect(() => {
    if (!live) return;
    const id = window.setInterval(() => { if (document.visibilityState === "visible" && busy === 0) { jobs.reload(); rep.reload(); } }, 20000);
    return () => window.clearInterval(id);
  }, [live, busy]); // eslint-disable-line
  const [reply, setReply] = React.useState("");   // L-06 / L-31: one question, or what a job needs before it can run
  // LB-09 / AP-07: start Autopilot from here with the goal in the member's own words (chat and onboarding use the same route)
  const startGoal = async () => {
    setErr(undefined); setBusy(-1);
    setReply("");
    try {
      const r = await api<{ jobs: unknown[]; question?: string | null; needs?: { domain: string; reason?: string; connect?: string }[]; build?: boolean }>("/api/operator/start", { goal, source: "start_card" });
      if (r.question) setReply(r.question);
      else if (r.needs?.length) setReply(r.needs.map((n) => n.reason || (n.connect === "meta" ? "Connect Meta first, then start this again." : "Connect the account first.")).join(" ") + " Nothing was started and nothing was charged.");
      else if (r.build) setReply("That sounds like something to build rather than run. Ask for it in chat and I’ll make it.");
      else { setGoal(""); jobs.reload(); rep.reload(); }
    } catch (e) { setErr(e); } finally { setBusy(0); }
  };
  const [source, setSource] = React.useState("leads");
  const startRecovery = async () => {
    setErr(undefined); setBusy(-3); setReply("");
    try {
      const j = await api<Job>("/api/operator/pipeline", { source });
      setReply(j.status === "running" ? "Daily recovery is on. Review drafts in Approvals." : "Recovery is paused. Resume the existing job below.");
      jobs.reload(); rep.reload();
    } catch (e) { setErr(e); } finally { setBusy(0); }
  };
  const capLine = (j: Job) => {
    const c = j.caps || {}; const code = String(j.goal?.currency || "").toUpperCase();   // C-14: a symbol, not "USD 3/day cap"
    const cur = ({ GBP: "£", USD: "$", EUR: "€", AUD: "A$", CAD: "C$", NZD: "NZ$" } as Record<string, string>)[code] ?? (code ? `${code} ` : "");
    const xs = [c.daily_budget_cap ? `${cur}${c.daily_budget_cap}/day cap` : "", c.monthly_spend_cap ? `${cur}${c.monthly_spend_cap}/month cap` : "",
      j.goal?.target_roas ? `Target ${j.goal.target_roas}× ROAS` : "",
      j.goal?.calls ? `goal: ${j.goal.calls} calls${j.goal.period ? ` this ${j.goal.period}` : ""}` : ""].filter(Boolean);
    return xs.join(" · ");
  };
  const act = async (id: number, what: "pause" | "resume" | "stop") => {
    setErr(undefined); setBusy(id);
    try { await api(`/api/operator/jobs/${id}/${what}`, {}); jobs.reload(); rep.reload(); } catch (e) { setErr(e); } finally { setBusy(0); }
  };
  // AP-07: pause / resume / stop every job at once (stop leaves your accounts as they are and only ends future checks)
  const all = async (what: "pause" | "resume" | "stop") => {
    setErr(undefined); setBusy(-2);
    try { await api(`/api/operator/all/${what}`, {}); jobs.reload(); rep.reload(); } catch (e) { setErr(e); } finally { setBusy(0); }
  };
  if (jobs.error) return <ErrorBox error={jobs.error} />;
  if (!jobs.data) return <Skeleton className="h-48" />;
  const list = jobs.data.jobs; const r = rep.data;
  const recovery = list.find((j) => j.domain === "pipeline" && j.status !== "stopped" && j.name.endsWith(source === "leads" ? "Workspace leads" : "Connected CRM"));
  return (
    <>
      <PageHeader title="Autopilot" subtitle="What I'm running for you, what I decided and why. Changes to your accounts wait for your OK in Approvals, except for enabled rules such as pausing a losing ad." />
      {err !== undefined && <div className="mb-3"><ErrorBox error={err} /></div>}
      {reply && <p role="status" className="mb-3 border-l-2 border-warn py-1 pl-4 text-[13.5px]">{reply}</p>}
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
      <Card className="mb-4" data-testid="autopilot-start">
        <CardHeader title="Start Autopilot" subtitle="Your goal in your own words, with your spend cap. I set up one job per part and show it below." />
        <div className="flex flex-wrap items-center gap-2">
          <GoalInput value={goal} placeholder={cur ? "Book 5 calls this month with a " + cur + "20/day ad spend cap" : undefined} onChange={(e) => setGoal(e.target.value)} />
          <Button variant="primary" disabled={busy === -1 || !goal.trim()} onClick={startGoal}>Start</Button>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-x-3 gap-y-1 text-[13px]">
          <button type="button" className="font-medium underline underline-offset-4" disabled={busy === -1}
            onClick={() => setGoal("Manage my Meta ads, target 3x ROAS, $100/day cap")}>Try a return on ad spend goal</button>
          <span className="text-muted-foreground">Edit the example before starting. I check three full days of Meta purchase data and draft new creative when returns fall short. You approve budget changes.</span>
        </div>
      </Card>
      {me.user.role === "owner" && (
        <Card className="mb-4" data-testid="lead-recovery">
          <CardHeader title="Daily lead recovery" subtitle="Once a day, prepare up to 10 follow-ups for open leads quiet for at least three days. Each draft uses a resource from your profile and waits for approval." />
          <div className="flex flex-wrap items-center gap-2">
            <select className="min-w-0 flex-1 basis-[200px] rounded-md border border-border bg-background px-3 py-2 text-[13px]" value={source} onChange={(e) => setSource(e.target.value)} aria-label="Lead source">
              <option value="leads">Workspace leads</option>
              <option value="crm">Connected CRM opportunities</option>
            </select>
            {recovery ? <Badge tone={recovery.status === "running" ? "ok" : "warn"}>{recovery.status === "running" ? "Running" : "Paused"}</Badge>
              : <Button variant="primary" disabled={busy !== 0} onClick={startRecovery}>Start daily recovery</Button>}
            <Button onClick={() => go("queue")}>Open Approvals</Button>
          </div>
        </Card>
      )}
      {me.user.role === "owner" && <InboxSetter go={go} />}
      {list.some((j) => j.status !== "stopped") && (
        <div className="mb-3 flex flex-wrap items-center gap-2" data-testid="autopilot-all">
          <Button disabled={busy === -2} onClick={() => all("pause")}>Pause all</Button>
          <Button disabled={busy === -2} onClick={() => all("resume")}>Resume all</Button>
          <Button disabled={busy === -2} onClick={() => all("stop")}>Stop all</Button>
          <span className="text-[12px] text-muted-foreground">Stopping leaves your ads, pages and messages as they are. It only ends my checks.</span>
        </div>
      )}
      {list.length === 0 ? (
        <Card><p className="text-[13px] text-muted-foreground">Nothing is running yet. Start one above, or tell me the goal in chat.</p></Card>
      ) : list.map((j) => {
        const [label, tone] = STATUS[j.status] || [j.status.replace(/_/g, " "), undefined];   // QA audit D10: never a raw status key
        return (
          <Card key={j.id} className="mb-4" data-testid="operator-job">
            <CardHeader title={j.name} subtitle={j.status === "running" ? `Next check ${when(j.next_check)}` : j.blocked?.reason || ""}
              actions={<span className="flex flex-wrap items-center gap-2"><Badge tone={tone}>{label}</Badge>
                {j.status === "running" ? <Button disabled={busy === j.id} onClick={() => act(j.id, "pause")}>Pause</Button>
                  : j.status !== "blocked" && j.status !== "stopped" ? <Button disabled={busy === j.id} onClick={() => act(j.id, "resume")}>Resume</Button> : null}
                {j.status !== "stopped" && <Button disabled={busy === j.id} onClick={() => act(j.id, "stop")}>Stop</Button>}</span>} />
            {capLine(j) && <p className="mb-2 text-[12.5px] text-muted-foreground">{capLine(j)}</p>}
            {j.status === "blocked" && (j.blocked?.not_built
              ? <p className="mb-3 text-[12.5px] text-muted-foreground">No credits were used. This part can't run yet.</p>
              : <p className="mb-3 text-[12.5px] text-muted-foreground">No credits were used. It starts by itself once the account is connected.
                {j.blocked?.connect ? <> <Button className="ml-2" onClick={() => { window.location.href = `/api/oauth/${encodeURIComponent(j.blocked.connect ?? "")}/start`; }}>Connect</Button></> : null}</p>)}
            <ol className="grid gap-2 border-l border-border pl-3">
              {j.timeline.slice().reverse().slice(0, 30).map((e, i) => (
                <li key={i} className="min-w-0 text-[13px] [overflow-wrap:anywhere]"><span className="text-[11.5px] tabular-nums text-muted-foreground">{when(e.at)}</span>
                  <p>{e.text}</p></li>))}
            </ol>
          </Card>
        );
      })}
      {me.user.role === "owner" && <AutopilotRules />}
    </>
  );
}
