import * as React from "react";
import { api, type Me } from "@/lib/api";
import { n } from "@/lib/format";
import { neutral } from "@/lib/scrub";
import { Badge, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { BuildPanel } from "@/components/BuildPanel";
import { AiOffNote, EvidenceList, Inline, Pre, RunButton, RunLabel, plain, useLatestRun, useStart, type Evidence } from "@/components/agent";

interface BoardTask { id: string; key: string; title: string; state: string; blocked_reason?: string | null; deliverable?: string | null; link?: string | null }
interface Client { id: number | string; name: string; niche: string; offer: string; student: string; source?: "my_clients" | "academy"; board?: { tasks: BoardTask[]; summary?: { label?: string } } }
const STATE: Record<string, string> = { planned: "Not started", in_progress: "In progress", blocked: "Blocked", done: "Done" };
const plainReason = (r: string) => r.replace(/\s*\([A-Za-z]*(?:Error|Exception)\)/g, "");
type Scen = Record<string, number>;
interface FulOut { model: Record<"conservative" | "expected" | "strong", Scen>; pack: { launch_plan: string[]; ad_hooks: string[]; vsl_outline: string[]; client_report: string }; queued: number[]; evidence: Evidence[] }
const MODEL: [string, string, number][] = [["monthly_goal", "Monthly goal (your currency, example)", 20000], ["offer_value", "Offer value (your currency, example)", 3000], ["close_rate", "Close rate", 0.2],
  ["show_rate", "Show rate", 0.6], ["book_rate", "Booking rate", 0.1], ["cost_per_lead", "Cost per lead (your currency, example)", 15]];
const COLS: [string, string][] = [["leads", "Leads"], ["booked_calls", "Booked calls"], ["shows", "Shows"], ["sales", "Sales"], ["ad_spend", "Ad spend"], ["close_rate", "Close"], ["show_rate", "Show"], ["book_rate", "Book"]];

export default function Fulfilment({ me, go }: { me: Me; go: (k: string) => void }) {
  const clients = useAsync(() => api<Client[]>("/api/clients"));
  const latest = useLatestRun<FulOut>("fulfilment");
  const [cid, setCid] = React.useState<string | null>(null);
  const member = !!me.tenant && !me.tenant.sample;
  const [m, setM] = React.useState<Record<string, string>>(Object.fromEntries(MODEL.map(([k, , v]) => [k, String(v)])));
  const { start, busy, error } = useStart<FulOut>("/api/fulfilment", (r) => latest.setRun(r));
  const list = clients.data ?? [];
  const cur = list.find((c) => String(c.id) === cid) ?? list[0];
  const run = latest.run, o = run?.output;
  const inp = run?.input as { name?: string; student?: string } | undefined;
  const go_ = () => cur && start({ name: cur.name, niche: cur.niche, offer: cur.offer, student: cur.student, demo: 1, model: m });
  return (
    <>
      <PageHeader title="Client fulfilment" subtitle="For a student's client: works back from the monthly goal to leads, calls and ad spend, then drafts the launch plan, ad hooks, VSL outline and the weekly client report for approval." actions={<Demo title={member ? "Model numbers are examples" : "Fictional clients and numbers"} />} />
      {cur && <div className="mb-4"><BuildPanel skill="client_plan" match={cur.name} title={`Delivery plan: ${neutral(cur.name)}`} button="Generate the delivery plan"
        hint="Milestones for the next 12 weeks, this week's next actions with owners, the bottleneck to watch and the check-in cadence, written for this client. Pick a different client on the left to switch."
        defaultText={`Build the client delivery plan for ${cur.name} (niche: ${cur.niche || "not set"}; offer: ${cur.offer || "not set"}; run by ${cur.student || "me"}). 90-day milestones with dates and the number each one moves, next 7 days of actions with an owner each, the bottleneck to watch, and the check-in and reporting cadence. Treat any figures as planning assumptions (demo data), not results. Model inputs (demo, from the panel): monthly goal ${m.monthly_goal}; offer value ${m.offer_value}; close rate ${m.close_rate}; show rate ${m.show_rate}; booking rate ${m.book_rate}; cost per lead ${m.cost_per_lead}.`} /></div>}
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,4fr)_minmax(0,8fr)]">
        <Card className="self-start">
          <CardHeader title="Client" />
          {clients.error !== undefined ? <ErrorBox error={clients.error} /> : !clients.loading && list.length === 0 ? (
            <p className="text-[13px] text-muted-foreground">{member ? <>No clients yet. Add the businesses you build for on <button className="underline underline-offset-2" onClick={() => go("my-clients")}>My clients</button>, then say “Build everything for my client …” in chat to start their board.</> : "No client records in this workspace yet. A client appears here once a student adds one."}</p>
          ) : (
            <select value={cur ? String(cur.id) : ""} onChange={(e) => setCid(e.target.value)} aria-label="Client" className="h-9 w-full rounded-[10px] bg-card px-2.5 text-[13px] ring-1 ring-border">
              {list.map((c) => <option key={String(c.id)} value={String(c.id)}>{neutral(c.name)}{c.student ? ` · ${plain(c.student)}` : ""}</option>)}
            </select>
          )}
          <p className="mt-4 mb-2 text-[12px] text-muted-foreground">Model assumptions (demo numbers, internal; rates are 0-1)</p>
          <div className="grid grid-cols-2 gap-2.5">
            {MODEL.map(([k, l]) => (
              <label key={k} className="grid gap-1 text-[12px] font-medium text-muted-foreground">{l}
                <input inputMode="decimal" value={m[k]} onChange={(e) => setM({ ...m, [k]: e.target.value })} className="h-9 w-full min-w-0 rounded-[10px] bg-card px-2.5 text-[13px] font-normal text-foreground ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
              </label>
            ))}
          </div>
          <div className="mt-3 flex items-center gap-2"><RunButton label="Build the client pack" busyLabel="Building…" busy={busy} disabled={!cur} onClick={go_} /><Demo /></div>
          <AiOffNote className="mt-3" what="Building a pack" />
          {error !== undefined && <div className="mt-3"><ErrorBox error={error} /></div>}
        </Card>
        <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4 self-start">
          {cur?.source === "my_clients" && <Card>
            <CardHeader title={`Build board: ${neutral(cur.name)}`} subtitle={cur.board?.tasks.length ? `${cur.board.tasks.filter((t) => t.state === "done").length} of ${cur.board.tasks.length} done` : undefined} />
            {!cur.board?.tasks.length ? <p className="text-[13px] text-muted-foreground">No build yet. Say “Build everything for my client {cur.name}” in chat to draft their offer, funnel pages, ads, VSL, onboarding plan and first report.</p> :
              <ul className="grid gap-1.5 text-[13px]">{cur.board.tasks.map((t) => (
                <li key={t.id} className="flex flex-wrap items-center gap-2"><span className="min-w-0 flex-1">{t.title}</span>
                  <Badge tone={t.state === "done" ? "ok" : t.state === "blocked" ? "warn" : "neutral"}>{STATE[t.state] ?? "Not started"}</Badge>
                  {t.deliverable && <a className="text-[12.5px] underline underline-offset-2" href={`#/deliverables?id=${t.deliverable}`}>Open</a>}
                  {t.state === "blocked" && t.blocked_reason && <span className="w-full text-[12px] text-muted-foreground">{plainReason(t.blocked_reason)}</span>}</li>))}</ul>}
          </Card>}
          {latest.error !== undefined ? <ErrorBox error={latest.error} /> : latest.loading ? <Card><Skeleton className="h-48" /></Card> : !o || !run ? <Card><Empty title="No client pack yet" hint="Pick a client and build the pack." /></Card> : (
            <>
              <Card className="p-0">
                <div className="px-5 pt-5"><CardHeader title={`Money model${inp?.name ? `: ${neutral(inp.name)}` : ""}`} subtitle={<RunLabel run={run} />} actions={<Demo title="Assumptions, not results" />} /></div>
                <div className="overflow-x-auto"><table className="w-full min-w-[620px] text-[13px]">
                  <thead><tr className="border-b border-border text-left text-[12px] text-muted-foreground"><th className="px-5 py-2 font-medium">Scenario</th>{COLS.map(([k, l]) => <th key={k} className="text-right font-medium last:pr-5">{l}</th>)}</tr></thead>
                  <tbody className="divide-y divide-border">{(["conservative", "expected", "strong"] as const).map((s) => (
                    <tr key={s}><td className="px-5 py-2 capitalize">{s}</td>{COLS.map(([k]) => <td key={k} className="text-right tabular-nums last:pr-5">{/rate/.test(k) ? `${Math.round((o.model[s][k] ?? 0) * 100)}%` : n(o.model[s][k])}</td>)}</tr>
                  ))}</tbody>
                </table></div>
                <p className="px-5 py-3 text-[12px] text-muted-foreground">Demo assumptions worked backwards from the monthly goal. Not results.</p>
              </Card>
              <div className="grid gap-4 lg:grid-cols-2">
                <Card><CardHeader title="Launch plan" /><ol className="grid list-decimal gap-1.5 pl-5 text-[13px] leading-[1.55] marker:text-muted-foreground">{o.pack.launch_plan.map((x, i) => <li key={i}><Inline text={neutral(x)} /></li>)}</ol></Card>
                <Card>
                  <CardHeader title="Ad hook drafts" />
                  <ul className="grid gap-1.5 text-[13px]">{o.pack.ad_hooks.map((x, i) => <li key={i} className="border-l-2 border-border pl-2.5">{neutral(x)}</li>)}</ul>
                  <div className="mt-5"><CardHeader title="VSL outline" /></div>
                  <ol className="grid gap-1 text-[13px] text-muted-foreground">{(o.pack.vsl_outline ?? []).map((x, i) => <li key={i}>{neutral(x)}</li>)}</ol>
                </Card>
              </div>
              <Card>
                <CardHeader title="Client report draft" subtitle="Waiting for approval; any $ figure is labelled demo data" actions={me.features.includes("queue") && o.queued.length ? <button className="text-[12.5px] underline underline-offset-2" onClick={() => go(`queue?item=${o.queued[o.queued.length - 1]}`)}>Open in queue</button> : undefined} />
                <Pre text={o.pack.client_report} />
              </Card>
              <Card><CardHeader title="What it rests on" /><EvidenceList items={o.evidence} max={6} /></Card>
            </>
          )}
        </div>
      </div>
    </>
  );
}
