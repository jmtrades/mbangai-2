import { ov } from "@/lib/brand";
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { n } from "@/lib/format";
import { neutral } from "@/lib/scrub";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync, useIsDemo, WorkspaceContext } from "@/components/ui";
import { AdClient } from "@/components/AdClient";
import AdGenerator from "@/components/AdGenerator";
import FilmStudio from "@/components/FilmStudio";
import YourAds from "@/components/YourAds";
import { AdCards, BuildPanel } from "@/components/BuildPanel";
import { AiOffNote, EvidenceList, ExternalList, Md, RunLabel, useLatestRun, useStart, type Evidence, type External } from "@/components/agent";

interface Insight { id: string; name: string; status: string; spend: number; impressions: number; clicks: number; ctr: number; leads: number; booked_calls: number; cost_per_call: number | null; frequency: number }
interface Diag { id: string; name: string; flags: [string, string, string][] }
interface AdsOut {
  mode: string; read_only: boolean; account: { id: string; name: string; adapter: string }; insights: Insight[]; diagnostics: Diag[]; diagnosis: string;
  creatives: { name: string; headline: string; primary_text: string; allowed: boolean; guardrail: unknown[] }[];
  actions: { id: number; op: string; status: string; needs_approval: boolean; name?: string }[]; evidence: Evidence[]; external?: External[];
}
const MODES: [string, string, string][] = [["diagnose", "Diagnose", "Read-only: reads the account and lists what it would change. Nothing is written."],
  ["propose", "Propose changes", "Queues pauses and budget changes for your approval."], ["build", "Build a new test", "Creates test ads paused at zero budget. Going live takes your tap."]];
const FLAG: Record<string, string> = { ctr_low: "Click rate low", loser: "Spending without booked calls", freq_low: "Too few impressions per lead", winner: "Winner", freq_high: "Shown too often" };

export default function AdsOps({ me, go }: { me: Me; go: (k: string) => void }) {
  const [showEditor, setShowEditor] = React.useState(false);
  const pitch = useIsDemo(); const ws = React.useContext(WorkspaceContext);
  const acct = useAsync(() => api<{ account: { id: string; name: string } | null; mode: string; allowlist?: string[]; needs?: string }>("/api/ads/account"));
  const latest = useLatestRun<AdsOut>("ads_ops");
  const [brief, setBrief] = React.useState(pitch ? "DEMO coaching offer: webinar registrations + booked strategy calls" : "");
  const touched = React.useRef(false);
  const [activeClient, setActiveClient] = React.useState<string>();
  React.useEffect(() => {
    if (pitch || activeClient === undefined) return;
    touched.current = false;
    setBrief("");
    const task = new AbortController();
    api<{ brief?: string }>("/api/prefill/ads_brief?client=" + encodeURIComponent(activeClient), undefined, undefined, task.signal)
      .then(p => { if (!task.signal.aborted && !touched.current) setBrief(p.brief ?? ""); }).catch(() => null);
    return () => task.abort();
  }, [pitch, activeClient]);
  const needs = !pitch && acct.data && !acct.data.account ? acct.data.needs ?? "needs Meta Business Manager admin login" : null;
  const { start, busy, error } = useStart<AdsOut>("/api/ads/run", (r) => latest.setRun(r));
  const run = latest.run, o = run?.output;
  return (
    <>
      <PageHeader title="Ads ops" subtitle={ov("Reads your ad account against the ad rules, shows you exactly where money's leaking and builds new tests paused at zero spend. Nothing moves budget without you.", "Reads the ad account against your ad rules, flags what's wasting money, and builds tests that start paused at zero budget. Budget changes wait for you.")} actions={<Demo title="Practice account with fictional data" />} />
      <Card className="mb-4">
        <div className="flex flex-wrap items-center gap-2 text-[13px]">
          {!acct.data ? <span role="status">{acct.error ? "Cannot check your ad account." : "Checking ad account…"}</span> : needs ? <><Badge tone="warn">{needs}</Badge><span className="text-muted-foreground">Add the Meta key in Connections, then run Diagnose (read-only). The webinar and VSL side already runs on your data.</span></> : <>
          {["demo","practice","mock","sandbox"].includes(acct.data.mode) && <Badge tone="warn">Practice account (no real spend, sample numbers)</Badge>}
          <span className="text-muted-foreground">{acct.data?.account ? `${neutral(acct.data.account.name)} · ${acct.data.account.id}` : "…"} · fictional data, no real money. No real ad account is connected.</span></>}
        </div>
      </Card>
      <AdClient onClient={setActiveClient}>{(client, initialBrief) => <>
      {(me.user.role === "owner" || (!ws && me.user.role === "coach")) && <FilmStudio client={client} initialBrief={initialBrief} />}
      <div className="mb-6"><BuildPanel client={client} skill="ads" title="Make ads" button="Make ads"
        hint="Draft three angles with three ads each, video scripts, shot lists and a test plan. Pick a concept below to make the visuals."
        defaultText={client ? `Make ads for this client.\n${initialBrief}` : "Make ads for my main offer: cold traffic to the webinar / booked call"} extra={(d) => <AdCards did={d.id} client={client} />} /></div>
      {(me.user.role === "owner" || me.user.role === "coach") && <YourAds client={client} initialBrief={initialBrief} />}
      {(me.user.role === "owner" || (!ws && me.user.role === "coach")) && <details className="mb-4" onToggle={e => setShowEditor(e.currentTarget.open)}>
        <summary className="cursor-pointer rounded-md border px-4 py-3 text-sm font-medium">Create a film from a brief, edit an image or use a video reference</summary>
        {showEditor && <AdGenerator key={client} client={client} initialBrief={initialBrief} />}
      </details>}
      </>}</AdClient>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,4fr)_minmax(0,8fr)]">
        <Card className="self-start">
          <CardHeader title="Run the agent" />
          <label className="grid gap-1 text-[12px] font-medium text-muted-foreground">Brief
            <input value={brief} onChange={(e) => { touched.current = true; setBrief(e.target.value); }} className="h-9 w-full min-w-0 rounded-[10px] bg-card px-2.5 text-[13px] font-normal text-foreground ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
          </label>
          <ul className="mt-3 grid gap-2.5">
            {MODES.map(([k, l, h]) => (
              <li key={k} className="grid gap-1"><Button variant={k === "diagnose" ? "primary" : "default"} disabled={busy || !!needs} title={needs ?? undefined} onClick={() => start({ brief, mode: k })}>{busy ? "Working…" : l}</Button><span className="text-[12px] text-muted-foreground">{h}</span></li>
            ))}
          </ul>
          <AiOffNote className="mt-3" />
          {error !== undefined && <div className="mt-3"><ErrorBox error={error} /></div>}
          {me.features.includes("actions") && <button className="mt-3 text-[12.5px] underline underline-offset-2" onClick={() => go("actions")}>See every change and roll back in Actions</button>}
        </Card>
        <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4 self-start">
          {latest.error !== undefined ? <ErrorBox error={latest.error} /> : latest.loading ? <Card><Skeleton className="h-48" /></Card> : !o || !run ? <Card><Empty title="Not run yet" hint="Diagnose is read-only; start there." /></Card> : (
            <>
              <Card>
                <CardHeader title={`Latest run: ${MODES.find((m) => m[0] === o.mode)?.[1] ?? o.mode}`} subtitle={<RunLabel run={run} />} actions={o.read_only ? <Badge tone="ok">Read-only</Badge> : undefined} />
                <Md text={o.diagnosis} />
              </Card>
              <Card className="p-0">
                <div className="px-5 pt-5"><CardHeader title="Ad sets, last 7 days" subtitle="Fictional practice data" /></div>
                <div className="overflow-x-auto"><table className="w-full min-w-[680px] text-[13px] [&_td:not(:first-child)]:pl-4 [&_th:not(:first-child)]:pl-4">
                  <thead><tr className="border-b border-border text-left text-[12px] text-muted-foreground"><th className="px-5 py-2 font-medium">Ad set</th><th className="text-right font-medium">Spend</th><th className="text-right font-medium">CTR</th><th className="text-right font-medium">Freq.</th><th className="text-right font-medium">Booked</th><th className="px-5 font-medium">Flags</th></tr></thead>
                  <tbody className="divide-y divide-border">
                    {o.insights.map((x) => {
                      const d = o.diagnostics.find((y) => y.id === x.id);
                      return (
                        <tr key={x.id} className="align-top">
                          <td className="px-5 py-2.5"><span className="font-medium">{neutral(x.name)}</span><span className="block text-[11.5px] text-muted-foreground">{x.status.toLowerCase()}</span></td>
                          <td className="py-2.5 text-right tabular-nums">{n(x.spend)}</td><td className="text-right tabular-nums">{x.ctr}%</td><td className="text-right tabular-nums">{x.frequency}</td><td className="text-right tabular-nums">{x.booked_calls}</td>
                          <td className="px-5 py-2.5"><div className="flex flex-wrap gap-1">{(d?.flags ?? []).map(([k, why], i) => <span key={i} title={neutral(why)}><Badge tone={k === "winner" ? "ok" : "warn"}>{FLAG[k] ?? k}</Badge></span>)}</div>
                            {(d?.flags ?? []).length ? <p className="mt-1 text-[11.5px] text-muted-foreground">{neutral(d!.flags[0][1])}</p> : null}</td>
                        </tr>
                      );
                    })}
                  </tbody>
                </table></div>
                <p className="px-5 py-3 text-[12px] text-muted-foreground">Spend in the practice account's currency; all numbers are fictional.</p>
              </Card>
              {o.creatives?.length ? (
                <Card>
                  <CardHeader title="Creative drafts" subtitle="Checked by the copy rules before they can be built" />
                  <ul className="grid gap-3 md:grid-cols-3">
                    {o.creatives.map((c, i) => (
                      <li key={i} className="border-t border-rule py-3 text-[13px]"><p className="font-medium">{neutral(c.headline)}</p><p className="mt-1 text-muted-foreground">{neutral(c.primary_text)}</p><p className="mt-2"><Badge tone={c.allowed ? "ok" : "bad"}>{c.allowed ? "Passes copy rules" : "Held by copy rules"}</Badge></p></li>
                    ))}
                  </ul>
                </Card>
              ) : null}
              <Card>
                <CardHeader title="Changes" subtitle={o.read_only ? "Diagnose writes nothing" : `${o.actions.filter((a) => a.needs_approval).length} waiting for your approval`} />
                {o.actions.length ? <ul className="divide-y divide-border text-[13px]">{o.actions.slice(0, 8).map((a) => <li key={a.id} className="flex justify-between gap-3 py-2"><span className="min-w-0 truncate">{a.op.replace(/_/g, " ")}{a.name ? ` · ${neutral(a.name)}` : ""}</span><Badge tone={a.status === "executed" ? "ok" : a.status === "awaiting_approval" ? "warn" : "neutral"}>{a.status.replace(/_/g, " ")}</Badge></li>)}</ul> : <p className="text-[13px] text-muted-foreground">No changes in this run.</p>}
              </Card>
              <Card>
                <CardHeader title="What it rests on" />
                <EvidenceList items={o.evidence} max={5} />
                {o.external?.length ? <div className="mt-3"><ExternalList items={o.external} /></div> : null}
              </Card>
            </>
          )}
        </div>
      </div>
    </>
  );
}
