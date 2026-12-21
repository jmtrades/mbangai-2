import * as React from "react";
import { api, type Me, type RunDetail } from "@/lib/api";
import { n } from "@/lib/format";
import { neutral } from "@/lib/scrub";
import { Badge, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { BuildPanel } from "@/components/BuildPanel";
import { AiOffNote, Inline, Pre, RunButton, RunLabel, plain, useStart } from "@/components/agent";

interface BoardTask { id: string; key: string; title: string; state: string; blocked_reason?: string | null; deliverable?: string | null; link?: string | null }
interface Client { id: number | string; name: string; niche: string; offer: string; student: string; source?: "my_clients" | "academy"; board?: { tasks: BoardTask[]; summary?: { label?: string } } }
const STATE: Record<string, string> = { planned: "Not started", in_progress: "In progress", blocked: "Blocked", done: "Done" };
const plainReason = (r: string) => r.replace(/\s*\([A-Za-z]*(?:Error|Exception)\)/g, "");
type Scen = Record<string, number>;
interface FulOut { model: Record<"conservative" | "expected" | "strong", Scen>; pack: { launch_plan: string[]; ad_hooks: string[]; vsl_outline: string[]; client_report: string }; queued: number[]; report_id?: number; bottleneck?: { bottleneck: string; next_step?: string; stages?: { stage: string; observed: string; reference: string }[] } }
const MODEL: [string, string, number][] = [
  ["monthly_goal", "Monthly goal", 20000], ["offer_value", "Offer price", 3000], ["close_rate", "Close rate (%)", 20],
  ["show_rate", "Show rate (%)", 60], ["book_rate", "Booking rate (%)", 10], ["cost_per_lead", "Cost per lead", 15],
];
const COLS: [string, string][] = [["leads", "Leads"], ["booked_calls", "Booked calls"], ["shows", "Shows"], ["sales", "Sales"], ["ad_spend", "Ad spend"], ["close_rate", "Close"], ["show_rate", "Show"], ["book_rate", "Book"]];

const scenarios = ["conservative", "expected", "strong"] as const;
const scenarioName = (key: string) => key[0].toUpperCase() + key.slice(1);
const displayFigure = (key: string, value: number) =>
  key.endsWith("_rate") ? `${n(Math.round(value * 10000) / 100)}%` : n(value);

function Forecast({ model }: { model: FulOut["model"] }) {
  const [selected, setSelected] = React.useState<typeof scenarios[number]>("expected");
  return <>
    <div className="px-4 lg:hidden">
      <div role="group" aria-label="Forecast scenario" className="flex flex-wrap gap-1.5">
        {scenarios.map(s => <button type="button" key={s} aria-pressed={s === selected} onClick={() => setSelected(s)}
          className={`min-h-10 rounded-lg px-2 text-[12px] font-medium ${s === selected ? "bg-foreground text-background" : "bg-muted text-foreground"}`}>{scenarioName(s)}</button>)}
      </div>
      <dl className="mt-4 grid grid-cols-2 gap-x-5 gap-y-3" aria-live="polite">
        {COLS.map(([key, label]) => <div key={key} className="min-w-0 border-t border-border pt-2">
          <dt className="text-xs text-muted-foreground">{label}</dt>
          <dd className="break-words text-lg tabular-nums">{displayFigure(key, model[selected][key])}</dd>
        </div>)}
      </dl>
    </div>
    <div className="hidden overflow-x-auto lg:block">
      <table className="w-full text-[13px]">
        <thead><tr className="border-b border-border text-left text-xs text-muted-foreground"><th className="px-4 py-2 font-medium">Scenario</th>
          {COLS.map(([k, label]) => <th key={k} className="px-2 py-2 text-right font-medium last:pr-4">{label}</th>)}
        </tr></thead>
        <tbody className="divide-y divide-border">{scenarios.map(s =>
          <tr key={s} className={s === "expected" ? "bg-muted/40" : ""}>
            <th className="px-4 py-3 text-left font-normal">{scenarioName(s)}</th>
            {COLS.map(([key]) => <td key={key} className="px-2 text-right tabular-nums last:pr-4">{displayFigure(key, model[s][key])}</td>)}
          </tr>
        )}</tbody>
      </table>
    </div>
  </>;
}

const OBSERVED = [["booked", "Booked calls"], ["attended", "Attended"], ["sales", "Sales"]] as const;
const assumptions = Object.fromEntries(MODEL.map(([k, , v]) => [k, String(v)]));
const identity = (c: Client) => [c.source, c.id].join("/");
const asRate = (key: string) => key.endsWith("_rate");

export default function Fulfilment({ me, go }: { me: Me; go: (k: string) => void }) {
  const clients = useAsync((signal) => api<Client[]>("/api/clients", undefined, undefined, signal));
  const [cid, setCid] = React.useState<string | null>(null);
  const member = !!me.tenant && !me.tenant.sample;
  const list = clients.data ?? [];
  const cur = list.find((c) => identity(c) === cid) ?? list[0];
  const key = cur ? identity(cur) : "";
  const [inputs, setInputs] = React.useState<Record<string, Record<string, string>>>({});
  const [completed, setCompleted] = React.useState<Record<string, RunDetail<FulOut>>>({});
  const latest = useAsync(async (signal) => {
    if (!cur?.source) return null;
    const params = new URLSearchParams({ source: cur.source, client_id: String(cur.id) });
    return api<RunDetail<FulOut> | null>(`/api/fulfilment/latest?${params}`, undefined, undefined, signal);
  }, [key]);
  const { start, busy, error } = useStart<FulOut>("/api/fulfilment", (r) => {
    setCompleted(prev => ({ ...prev, [key]: r }));
    clients.reload();
  });
  const run = completed[key] ?? latest.data, savedOutput = run?.output;
  const o = savedOutput?.pack && scenarios.every(s => savedOutput.model?.[s]) ? savedOutput : null;
  const reportId = o?.report_id ?? o?.queued?.[0];
  const saved = (run?.input as { model?: Record<string, number> } | undefined)?.model;
  const fromSaved = Object.fromEntries(MODEL.filter(([k]) => Number.isFinite(saved?.[k])).map(([k]) =>
    [k, String(Number((Number(saved?.[k]) * (asRate(k) ? 100 : 1)).toFixed(6)))]));
  const m = { ...assumptions, ...fromSaved, ...inputs[key] };
  const restoring = latest.loading && !run && !inputs[key];
  const update = (field: string, value: string) => setInputs(prev => ({
    ...prev, [key]: { ...m, ...prev[key], [field]: value }
  }));
  const hasCounts = OBSERVED.some(([k]) => m[k]?.trim());
  const counts = hasCounts ? Object.fromEntries(OBSERVED.map(([k]) => [k, Number(m[k])])) : undefined;
  const invalidCounts = counts && (OBSERVED.some(([k]) => !/^\d+$/.test(m[k]?.trim() ?? '') || !Number.isInteger(counts[k]) || counts[k] < 0 || counts[k] > 1e9)
    || counts.sales > counts.attended || counts.attended > counts.booked);
  const model = Object.fromEntries(MODEL.map(([k]) => [k, Number(m[k]) / (asRate(k) ? 100 : 1)]));
  const invalidField = MODEL.find(([k]) => !/^(?:\d+\.?\d*|\.\d+)$/.test(m[k]?.trim() ?? "") || !Number.isFinite(model[k]) ||
    (asRate(k) ? model[k] < 0.000001 || model[k] > 1 : model[k] < (k === "cost_per_lead" ? 0 : .01) || model[k] > 1e12));
  const problem = invalidCounts ? "Use whole counts for all three stages. Sales cannot exceed attendance, and attendance cannot exceed bookings."
    : invalidField ? (asRate(invalidField[0]) ? "Use percentages above 0 and up to 100." : "Enter a positive goal and price, and a cost of zero or more.") : "";
  const go_ = () => cur && !restoring && !problem && !busy && start({ client_id: String(cur.id), client_source: cur.source,
    name: cur.name, niche: cur.niche, offer: cur.offer, student: cur.student, demo: 1, model, observations: counts });
  return (
    <>
      <PageHeader title="Client fulfilment" subtitle="Choose a client, estimate the calls and budget needed for their goal, then review the drafts before anything goes out." actions={<Demo title={member ? "Model numbers are examples" : "Fictional clients and numbers"} />} />
      {cur && !restoring && <div className="mb-4"><BuildPanel key={key} skill="client_plan" client={cur.source === "my_clients" ? String(cur.id) : undefined} match={cur.name} title={`Delivery plan: ${neutral(cur.name)}`} button="Generate the delivery plan"
        hint="Milestones for the next 12 weeks, this week's next actions with owners, the bottleneck to watch and the check-in cadence, written for this client. The plan stays with the selected client."
        defaultText={`Build a delivery plan for ${cur.name}.${cur.offer ? " The offer is " + cur.offer + "." : ""}${cur.niche ? " The market is " + cur.niche + "." : ""} 90-day milestones with dates and the number each one moves, next 7 days of actions with an owner each, the bottleneck to watch, and the check-in and reporting cadence. Use the planning figures as assumptions. Only assess performance from supplied recent counts. ${invalidField ? "Ask for the planning figures before estimating a budget." : `Monthly goal ${m.monthly_goal}, offer value ${m.offer_value}, close rate ${m.close_rate}%, show rate ${m.show_rate}%, booking rate ${m.book_rate}%, cost per lead ${m.cost_per_lead}.`}${counts && !invalidCounts ? ` In the same period, ${counts.booked} calls were booked, ${counts.attended} attended and ${counts.sales} closed.` : ""}`} /></div>}
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,4fr)_minmax(0,8fr)]">
        <Card className="min-w-0 self-start">
          <CardHeader title="Client" />
          {clients.error !== undefined ? <ErrorBox error={clients.error} onRetry={clients.reload} /> : clients.loading && !cur ? <Skeleton className="h-10" /> : list.length === 0 ? (
            <p className="text-[13px] text-muted-foreground">{member ? <>No clients yet. Add the businesses you build for on <button className="underline underline-offset-2" onClick={() => go("my-clients")}>My clients</button>, then say “Build everything for my client …” in chat to start their board.</> : "No client records in this workspace yet. A client appears here once a student adds one."}</p>
          ) : (
            <select value={key} disabled={busy} onChange={(e) => setCid(e.target.value)} aria-label="Client" className="h-9 w-full rounded-[10px] bg-card px-2.5 text-[13px] ring-1 ring-border">
              {list.map((c) => <option key={identity(c)} value={identity(c)}>{neutral(c.name)}{c.student ? ` · ${plain(c.student)}` : ""}</option>)}
            </select>
          )}
          {cur && restoring && <Skeleton className="mt-5 h-44" />}
          {cur && !restoring && <>
          <p className="mt-5 text-sm font-medium">Forecast assumptions</p>
          <p className="mb-3 mt-1 text-xs text-muted-foreground">{inputs[key] ? "Planning inputs for this client." : saved ? "Starting from the last pack." : "Start with these examples."} Enter 60 for a 60% rate.</p>
          <div className="grid grid-cols-2 gap-2.5">
            {MODEL.map(([k, l]) => (
              <label key={k} className="grid gap-1 text-[12px] font-medium text-muted-foreground">{l}
                <input inputMode="decimal" value={m[k]} onChange={(e) => update(k, e.target.value)} aria-invalid={invalidField?.[0] === k} className="h-9 w-full min-w-0 rounded-[10px] bg-card px-2.5 text-[13px] font-normal text-foreground ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
              </label>
            ))}
          </div>
          <fieldset className="mt-5 min-w-0 border-t border-border pt-2">
            <legend className="pr-2 text-sm font-medium">Recent results (optional)</legend>
            <p className="mb-3 text-xs text-muted-foreground">Use one group of bookings. Leave all three blank for a forecast only.</p>
            <div className="grid grid-cols-3 gap-2">{OBSERVED.map(([k, label]) =>
              <label key={k} className="grid min-w-0 content-end gap-1 text-xs text-muted-foreground">{label}
                <input inputMode="numeric" value={m[k] ?? ""} placeholder="–" onChange={(e) => update(k, e.target.value)}
                  className="h-10 w-full min-w-0 rounded-lg bg-card px-2 text-sm text-foreground ring-1 ring-border focus-visible:ring-2 focus-visible:ring-ring" />
              </label>)}</div>
          </fieldset>
          {problem && <p role="alert" className="mt-3 text-[13px]">{problem}</p>}
          <div className="mt-3 flex flex-wrap items-center gap-2"><RunButton label="Build the client pack" busyLabel="Building…" busy={busy} disabled={!cur || !!problem} onClick={go_} /><Demo /></div>
          <AiOffNote className="mt-3" what="Building a pack" />
          {error !== undefined && <div className="mt-3"><ErrorBox error={error} /></div>}
          </>}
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
          {cur && (latest.error !== undefined && !run ? <ErrorBox error={latest.error} onRetry={latest.reload} /> : latest.loading && !run ? <Card><Skeleton className="h-48" /></Card> : run && !o ? <Card><Empty title="This pack is incomplete" hint="The previous drafts are still in Deliverables. Review your inputs before creating a new pack." /></Card> : !o || !run ? <Card><Empty title="No client pack yet" hint="Review the forecast assumptions and build a pack for this client." /></Card> : (
            <>
              {o.bottleneck?.next_step && <Card>
                <CardHeader title={o.bottleneck.stages?.length ? "Where to look first" : "What to measure next"} />
                <p className="text-sm">{o.bottleneck.bottleneck}</p>
                <p className="mt-2 text-sm font-medium">{o.bottleneck.next_step}</p>
                {!!o.bottleneck.stages?.length && <dl className="mt-4 grid grid-cols-1 gap-2 sm:grid-cols-2">
                  {o.bottleneck.stages.map(stage => <div key={stage.stage} className="rounded-xl bg-muted/50 p-3">
                    <dt className="text-xs text-muted-foreground">{stage.stage}</dt>
                    <dd className="mt-1 text-base font-medium tabular-nums">{stage.observed}</dd>
                    <dd className="mt-1 text-xs text-muted-foreground">Planning reference {stage.reference}</dd>
                  </div>)}</dl>}
              </Card>}
              <Card className="min-w-0 overflow-hidden p-0">
                <div className="px-5 pt-5"><CardHeader title={`Forecast for ${neutral(cur.name)}`} subtitle={<RunLabel run={run} />} actions={<Demo title="Assumptions, not results" />} /></div>
                <Forecast key={run.id} model={o.model} />
                <p className="px-5 py-3 text-[12px] text-muted-foreground">These projections use the inputs saved when this pack was built.</p>
              </Card>
              <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4 lg:grid-cols-2">
                <Card><CardHeader title="Launch plan" /><ol className="grid break-words list-decimal gap-1.5 pl-5 text-[13px] leading-[1.55] marker:text-muted-foreground">{(o.pack.launch_plan ?? []).map((x, i) => <li key={i}><Inline text={neutral(x)} /></li>)}</ol></Card>
                <Card>
                  <CardHeader title="Ad hook drafts" />
                  {!o.pack.ad_hooks?.length && <p className="text-sm text-muted-foreground">Save the offer and audience in <button onClick={() => go("my-clients")} className="underline">My clients</button> to get hooks based on this business.</p>}
                  <ul className="grid gap-1.5 text-[13px]">{(o.pack.ad_hooks ?? []).map((x, i) => <li key={i} className="border-l-2 border-border pl-2.5">{neutral(x)}</li>)}</ul>
                  {!!o.pack.vsl_outline?.length && <div className="mt-5"><CardHeader title="VSL outline" /></div>}
                  <ol className="grid gap-1 text-[13px] text-muted-foreground">{(o.pack.vsl_outline ?? []).map((x, i) => <li key={i}>{neutral(x)}</li>)}</ol>
                </Card>
              </div>
              <Card>
                <CardHeader title="Client report draft" subtitle="Review the figures and recipient before approving." actions={me.features.includes("queue") && reportId ? <button className="text-[12.5px] underline underline-offset-2" onClick={() => go(`queue?item=${reportId}`)}>Open in queue</button> : undefined} />
                <Pre text={o.pack.client_report} />
              </Card>

            </>
          ))}
        </div>
      </div>
    </>
  );
}
