import * as React from "react";
import { api, newClientId, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, ErrorBox, PageHeader, Skeleton, preloadViewRead, useAsync, useIsDemo } from "@/components/ui";
import { canOpenSetupWizard, openSetupWizard } from "@/components/Welcome";
import { DATA_COPY, PendingDelete, type Pending } from "@/components/DeletionRequests";
import { PersonaliseCard } from "@/components/Personalise";
import { AutonomySection, preloadAutonomy } from "@/views/Office";
import { SendingSection } from "@/components/SendingCard";
import { AutoDialSection } from "@/components/AutoDialCard";
import { VideoLinkConsent } from "@/components/VideoLinkConsent";
import { n } from "@/lib/format";
import { cn } from "@/lib/utils";

interface S {
  brand: string; lead_weights: Record<string, number>; hot_threshold: number; warm_threshold: number; risk_checkin_days: number; risk_min_outreach: number;
  ads_target_cost_per_call: number; llm_concurrency: number; show_source_names?: boolean;
  demo_story?: { cohort: string; students: number; at: string } | null; scale_test?: { students: number; checkins: number; tested?: string } | null;
}
const readSettings = (signal: AbortSignal) => api<S>("/api/settings", undefined, undefined, signal);
export function preloadSettings(me: Me) {
  if (me.user.role === "owner") preloadAutonomy();
  preloadViewRead("workspace-settings", readSettings);
}

const NUM: [keyof S, string, string][] = [
  ["hot_threshold", "Hot lead score", "Score 0-100. At or above goes to a closer."],
  ["warm_threshold", "Warm lead score", "Score 0-100. At or above goes to a setter."],
  ["risk_checkin_days", "Check-in gap", "Days without a check-in before a student is flagged."],
  ["risk_min_outreach", "Minimum weekly outreach", "Messages a week; below this a student is flagged."],
  ["ads_target_cost_per_call", "Target cost per booked call", "Use this target to see which ads are costing too much per booking."],
  ["llm_concurrency", "Parallel work", "How many leads or students are processed at once."],
];
const WEIGHT: Record<string, string> = { revenue: "Monthly revenue", capital: "Capital to invest", timeline: "Timeline", decision: "Decision-maker", bottleneck: "Clear bottleneck" };

export default function Settings(_: { me: Me; go: (k: string) => void }) {
  // Give the stop control and preferences priority over the secondary reads.
  // Deep links and a slow or failed limits read must never strand another section.
  const owner = _.me.user.role === "owner";
  const [ready, setReady] = React.useState(() => !owner || location.hash.startsWith("#/settings/"));
  const release = React.useCallback(() => setReady(true), []);
  React.useEffect(() => {
    if (ready) return;
    const timer = window.setTimeout(release, 1000);
    return () => window.clearTimeout(timer);
  }, [ready, release]);
  const limits = owner ? <AutonomySection onInitialRead={release} /> : null;   // fix prompt v2: Spending limits / Autonomy, owner only
  const pitch = useIsDemo();
  const st = useAsync(readSettings, [], "workspace-settings", { retryReadTimeout: true, initialView: true });
  const [draft, setForm] = React.useState<S | null>(null);
  const [saved, setSaved] = React.useState<string | null>(null);
  const [err, setErr] = React.useState<unknown>();
  const [busy, setBusy] = React.useState(false);
  const saving = React.useRef(false);
  const form = draft ?? st.data;
  // Keep the approval controls at the same React tree position while
  // preferences load. Remounting them restarted reads and discarded edits.
  const layout = "grid max-w-[880px] grid-cols-[minmax(0,1fr)] gap-4";
  if (!form || !st.data) return (
    <>
      <PageHeader title="Settings" />
      <div className={layout}>
        {limits}
        {st.error ? <ErrorBox error={st.error} onRetry={st.reload} /> : <Skeleton className="h-96" />}
      </div>
    </>
  );

  const orig = st.data;
  const wsum = Object.values(form.lead_weights).reduce((a, b) => a + (Number(b) || 0), 0);
  const changed = (Object.keys(form) as (keyof S)[]).filter((k) => !["demo_story", "scale_test"].includes(k) && k in orig && JSON.stringify(form[k]) !== JSON.stringify(orig[k]));
  const score = (v: number) => Number.isInteger(v) && v >= 0 && v <= 100;
  const weightsOK = wsum === 100 && Object.values(form.lead_weights).every(score);
  const problem = !form.brand.trim() || form.brand.length > 40 ? "Enter a brand name of up to 40 characters."
    : !weightsOK ? "Use whole percentages from 0 to 100 for each answer. Together they must add up to 100."
    : !score(form.hot_threshold) || !score(form.warm_threshold) ? "Use whole lead scores from 0 to 100."
    : form.warm_threshold >= form.hot_threshold ? "The warm score must be lower than the hot score."
    : ![form.risk_checkin_days, form.risk_min_outreach].every(v => Number.isSafeInteger(v) && v >= 0) ? "Use whole numbers of zero or more for check-ins and outreach."
    : !(form.ads_target_cost_per_call > 0 && Number.isFinite(form.ads_target_cost_per_call)) ? "Set a target cost per booking above zero."
    : form.llm_concurrency !== undefined && !(Number.isSafeInteger(form.llm_concurrency) && form.llm_concurrency >= 1) ? "Set parallel work to at least one whole task."
    : "";
  const valid = !problem;
  const save = async () => {
    if (saving.current || !valid || !changed.length) return;
    saving.current = true;
    setBusy(true); setErr(undefined); setSaved(null);
    const controller = new AbortController();
    const deadline = window.setTimeout(() => controller.abort(), 8000);
    try {
      const next = await api<S>("/api/settings", Object.fromEntries(changed.map((k) => [k, form[k]])), newClientId(), controller.signal);
      if (!next || typeof next.brand !== "string" || !next.lead_weights || changed.some(k => JSON.stringify(next[k]) !== JSON.stringify(form[k]))) {
        throw new Error("We couldn't confirm the saved settings. Check them before trying again.");
      }
      if (!st.acceptSaved(next)) st.reload();
      setForm(null);
      setSaved(`Saved ${changed.length} change${changed.length === 1 ? "" : "s"}. New settings apply on the next run.`);
    } catch (e) { setErr(e); } finally {
      window.clearTimeout(deadline);
      saving.current = false;
      setBusy(false);
    }
  };
  const set = <K extends keyof S>(k: K, v: S[K]) => {
    setForm({ ...form, [k]: v }); setSaved(null); setErr(undefined);
  };

  return (
    <>
      <PageHeader title="Settings" subtitle="Choose when a lead needs attention and what you want to pay per booking. New settings apply on the next run."
        actions={canOpenSetupWizard(_.me) ? <Button data-testid="open-setup-wizard" onClick={openSetupWizard}>Open the setup wizard</Button> : undefined} />
      <div className={layout}>
        {limits}
        {ready ? <PersonaliseCard /> : <Skeleton className="h-32" />}
        {ready && !pitch && owner && <SendingSection />}
        {ready && !pitch && owner && <AutoDialSection platformOwner={!_.me.tenant} />}
        <section aria-label="Business preferences" className="grid min-w-0 gap-4">
          <fieldset disabled={busy} className="grid min-w-0 gap-4">
            <Card>
              <CardHeader title="Brand" subtitle="Shown on every page and in drafts" />
              <input value={form.brand} maxLength={40} onChange={(e) => set("brand", e.target.value)} aria-label="Brand name"
                className="h-9 w-full max-w-sm rounded-[10px] bg-card px-2.5 text-[14px] ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)]" />
            </Card>
            <Card>
              <CardHeader title="Lead scoring" subtitle="How much each answer on the application counts. Weights must add up to 100." actions={<Badge tone={weightsOK ? "ok" : "bad"}>Total {wsum} / 100</Badge>} />
              <div className="grid grid-cols-[repeat(2,minmax(0,1fr))] gap-3 sm:grid-cols-5">
                {Object.entries(form.lead_weights).map(([k, v]) => (
                  <label key={k} className="grid min-w-0 gap-1 text-[12px] text-muted-foreground">{WEIGHT[k] ?? k}
                    <input type="number" min={0} max={100} value={v} onChange={(e) => set("lead_weights", { ...form.lead_weights, [k]: Number(e.target.value) })}
                      className="h-9 w-full min-w-0 rounded-[10px] bg-card px-2.5 text-[14px] text-foreground tabular-nums ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)]" />
                  </label>))}
              </div>
            </Card>
            <Card>
              <CardHeader title="Thresholds" />
              <div className="grid grid-cols-1 gap-4 sm:grid-cols-2">
                {NUM.filter(([k]) => form[k] !== undefined).map(([k, l, h]) => (   /* L-07: members get no llm_concurrency */
                  <label key={k} className="grid gap-1 text-[13px] font-medium">{l}
                    <input type="number" min={k === "llm_concurrency" ? 1 : 0} max={k.endsWith("_threshold") ? 100 : undefined} step={k === "ads_target_cost_per_call" ? "any" : 1} value={form[k] as number} onChange={(e) => set(k, Number(e.target.value) as never)}
                      className="h-9 w-full min-w-0 max-w-40 rounded-[10px] bg-card px-2.5 text-[14px] font-normal tabular-nums ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)]" />
                    <span className="text-[12px] font-normal text-muted-foreground">{h}</span>
                  </label>))}
              </div>
              {problem && <p role="alert" className="mt-3 text-[12.5px] text-bad">{problem}</p>}
            </Card>
            {!_.me.tenant && _.me.user.role === "owner" && <Card data-testid="source-names-setting">
              <CardHeader title="Source names on owner pages" subtitle="Your knowledge, Knowledge import, Owner console and Live. When off, these pages say “Library source A”, “Library source B” and so on instead of the real source names. Members never see source names either way." />
              <label className="flex items-center gap-2 text-[13.5px]"><input type="checkbox" checked={form.show_source_names !== false} onChange={(e) => set("show_source_names", e.target.checked)} />Show source names on my owner pages</label>
            </Card>}
          </fieldset>
          {(changed.length > 0 || busy || saved || err !== undefined) && (
            <div className="sticky bottom-0 z-[2] flex flex-wrap items-center gap-2 rounded-[14px] border border-border bg-background p-3">
              {(changed.length > 0 || busy) && <>
                <Button variant="primary" className="min-h-[44px]" disabled={!valid || busy} onClick={save}>
                  {busy ? "Saving…" : `Save ${changed.length} change${changed.length === 1 ? "" : "s"}`}
                </Button>
                <Button variant="ghost" className="min-h-[44px]" disabled={busy}
                  onClick={() => { setForm(null); setErr(undefined); setSaved(null); }}>Discard</Button>
              </>}
              {saved && <span role="status" className="text-[13px] text-ok">{saved}</span>}
              {err !== undefined && <ErrorBox error={err} />}
            </div>
          )}
        </section>
        {pitch ? <DemoCard s={orig} onDone={st.reload} /> : <Card data-testid="connections-link"><CardHeader title="Connections" subtitle="Your CRM, ads, payments, calendars, messaging and every other tool now have their own page." /><Button size="sm" onClick={() => { location.hash = "#/connections"; }}>Open Connections</Button></Card>}
        {ready && !pitch && owner && <PrivacyCard />}
        {ready && !pitch && owner && <VideoLinkConsent />}
      </div>
    </>
  );
}

function DemoCard({ s, onDone }: { s: S; onDone: () => void }) {
  const [state, setState] = React.useState<{ busy?: boolean; text?: string; err?: unknown }>({});
  const reset = async () => {
    if (!confirm("Reset the fictional DEMO workspace to a clean story? The database is backed up first. Old DEMO drafts are archived and the history stays in the audit log. No AI is used.")) return;
    setState({ busy: true });
    try {
      const o = await api<{ students_now: number; leads_now: number; waiting_now: number; story_questions: number }>("/api/demo/reset", {});
      setState({ text: `Done: ${o.students_now} students, ${o.leads_now} leads, ${o.waiting_now} drafts waiting, ${o.story_questions} student questions.` }); onDone();
    } catch (e) { setState({ err: e }); }
  };
  return (
    <Card className={cn("border border-dashed border-border ring-0")}>
      <CardHeader title="Demo workspace" subtitle="Before a walkthrough, put the fictional data back to a clean, believable story" actions={<Demo />} />
      <ul className="mb-4 grid gap-1 text-[13px] text-muted-foreground">
        <li>{s.demo_story ? `${n(s.demo_story.students)} fictional students with six weeks of check-ins (reset ${s.demo_story.at})` : "A small fictional cohort with six weeks of check-ins"}; 37 leads from the last month.</li>
        <li>A handful of drafts waiting, the latest webinar chain, and realistic student questions answered from saved answers.</li>
        <li>The practice ad account restored. The database is backed up first; no AI is used.</li>
        {s.scale_test && <li>The {n(s.scale_test.students)}-student load test{s.scale_test.tested ? ` from ${s.scale_test.tested}` : ""} is kept only as a labelled scale-test note.</li>}
      </ul>
      <div className="flex flex-wrap items-center gap-3">
        <Button onClick={reset} disabled={state.busy}>{state.busy ? "Resetting…" : "Reset demo to clean story"}</Button>
        {state.text && <span role="status" className="text-[13px] text-ok">{state.text}</span>}
      </div>
      {state.err !== undefined && <div className="mt-3"><ErrorBox error={state.err} /></div>}
    </Card>
  );
}

/* F-100 (UK GDPR): Download my data + request deletion, for the owner of a member workspace. The platform owner's own workspace
   can't be exported or deleted from here, so the card hides itself there. */
interface WSState { client: boolean; delete_phrase: string; pending_delete?: Pending | null }
function PrivacyCard() {
  const d = useAsync(signal => api<WSState>("/api/office/workspace-data?privacy_only=1", undefined, undefined, signal), [], undefined, { retryReadTimeout: true });
  const [x, setX] = React.useState(""); const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(false);
  if (d.error !== undefined) return <ErrorBox error={d.error} onRetry={d.reload} />;
  if (!d.data?.client) return null;
  const phrase = d.data.delete_phrase;
  const del = async () => {
    setBusy(true); setErr(undefined);
    try { const r = await api<{ code: string; message?: string }>("/api/office/workspace-data/delete-account", { confirm: x }); setMsg(r.message ?? DATA_COPY.deleteDone(r.code)); setX(""); d.reload(); }
    catch (e) { setErr(e); } finally { setBusy(false); }
  };
  return (
    <Card>
      <CardHeader title="Privacy & data" subtitle="Download a copy of everything this workspace holds, or request its deletion." />
      <div className="grid gap-4">
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center sm:justify-between">
          <p className="text-[13.5px] text-muted-foreground">{DATA_COPY.exportBody}</p>
          <a href="/api/office/workspace-data/export" download className="inline-flex h-9 shrink-0 items-center justify-center rounded-[10px] px-3 text-[14px] font-medium ring-1 ring-border hover:bg-muted">{DATA_COPY.exportTitle}</a>
        </div>
        <p className="text-[13.5px] text-muted-foreground">{DATA_COPY.deleteBody}</p>
        {d.data.pending_delete ? <PendingDelete p={d.data.pending_delete} onDone={(m) => { setMsg(m); d.reload(); }} /> :
        <div className="flex flex-col gap-2 sm:flex-row sm:items-center">
          <input className="h-9 w-full max-w-xs rounded-[10px] bg-card px-2.5 text-[14px] ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)]"
            placeholder={`Type ${phrase}`} aria-label={DATA_COPY.deleteAria} value={x} onChange={(e) => setX(e.target.value)} />
          <Button variant="danger" onClick={del} disabled={busy || x.trim().toUpperCase() !== phrase}>{DATA_COPY.deleteButton}</Button>
        </div>}
        {msg && <p role="status" className="text-[13px] text-ok">{msg}</p>}
        {err !== undefined && <ErrorBox error={err} />}
      </div>
    </Card>
  );
}
