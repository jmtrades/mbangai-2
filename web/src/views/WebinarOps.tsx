import { ClientScope, useClientScope } from "@/components/ClientScope";
import { offlineStatus } from "@/lib/scrub";
import { ov } from "@/lib/brand";
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { n } from "@/lib/format";
import { neutral } from "@/lib/scrub";
import { Badge, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useIsDemo } from "@/components/ui";
import { BuildPanel } from "@/components/BuildPanel";
import { WebinarAttendance } from "@/components/WebinarAttendance";
import { CostLines } from "@/components/credits";
import { AiOffNote, EvidenceList, ExternalList, Inline, Md, RunButton, RunLabel, plain, useLatestRun, useStart, type Evidence, type External } from "@/components/agent";

type Scen = { registrants: number; show_rate: number; attendees: number; at_offer: number; applications: number };
type Msg = string | { when?: string; channel?: string; body?: string; text?: string };
interface WebOut {
  for_client?: string;
  forecast: Partial<Record<"conservative" | "expected" | "strong", Scen>> & { ask?: string; needs?: string; assumptions?: Record<string, string>; label?: string };
  pack: { run_of_show?: Msg[]; show_up_sequence?: Msg[]; chat_moderation?: Msg[]; offer_moment?: Msg[]; replay_sequence?: Msg[]; close_sequence?: Msg[]; notes?: string };
  queued: number[]; attendees: { name: string; minutes: number; chat_msgs: number; clicked_offer: boolean; applied: boolean; heat: number }[];
  handoff: { contact: string | null; name: string; heat: number }[]; evidence: Evidence[]; external?: External[]; attendee_note?: string | null; crm_note?: string; ads_note?: string; ai?: boolean; fallback_label?: string; ai_note?: string | null;
}
const FIELDS: [string, string, string | number][] = [["title", "Webinar title", "DEMO: How coaches fill their calendar without discounting"], ["registrants", "Registered so far", 140], ["days_left", "Days to go", 6],
  ["daily_registrations", "New sign-ups a day", 30], ["show_rate", "Show rate (0-1)", 0.3], ["length_min", "Length (minutes)", 75]];
const ROWS: [keyof Scen, string][] = [["registrants", "Registrants"], ["show_rate", "Show rate"], ["attendees", "Live attendees"], ["at_offer", "Still there at the offer"], ["applications", "Applications"]];
const SECTIONS: [keyof WebOut["pack"], string][] = [["run_of_show", "Run of show"], ["show_up_sequence", "Show-up reminders"], ["chat_moderation", "Chat prompts"], ["offer_moment", "Offer moment"], ["replay_sequence", "Replay sequence"], ["close_sequence", "Close sequence"]];
const txt = (m: Msg) => (typeof m === "string" ? m : `${m.when ? m.when + (m.channel ? ` (${m.channel})` : "") + ": " : ""}${m.body ?? m.text ?? ""}`);

export default function WebinarOps(props: {me: Me; go: (k: string) => void}) {
  const scope = useClientScope();
  return <><ClientScope {...scope} /><WebinarOpsPanel key={scope.client} {...props} client={scope.client} /></>;
}
function WebinarOpsPanel({ me, client, go }: {me: Me; go: (k: string) => void; client: string}) {
  const latest = useLatestRun<WebOut>("webinar_ops", r => (r.output?.for_client || "") === client);
  const pitch = useIsDemo() && !client;
  const touched = React.useRef(new Set<string>());
  const [f, setF] = React.useState<Record<string, string | number>>(Object.fromEntries(FIELDS.map(([k, , v]) => [k, pitch ? v : ""])));
  const [label, setLabel] = React.useState(""); const [csv, setCsv] = React.useState("");
  const [instr, setInstr] = React.useState(""); const [mode, setMode] = React.useState<"method" | "scratch">("method"); const [rev, setRev] = React.useState("");
  React.useEffect(() => {   // real owner: pre-fill from Live (Skool sign-ups, your own show rate); the pitch demo keeps its fictional numbers
    if (pitch) return;
    api<{ label: string; fields?: Record<string, string | number> }>("/api/prefill/webinar_ops?client=" + encodeURIComponent(client)).then((p) => { if (p.fields) setF((current) => {
      const next = { ...current };
      for (const [key, value] of Object.entries(p.fields ?? {})) {
        if (!touched.current.has(key)) next[key] = value;
      }
      return next;
    }); setLabel(p.label); }).catch(() => null);
  }, [pitch]);
  const { start, busy, error } = useStart<WebOut>("/api/webinar", (r) => latest.setRun(r));
  const run = latest.run, o = run?.output;
  const body = () => ({ for_client: client, ...Object.fromEntries(Object.entries(f).map(([k, v]) => [k, k === "title" || isNaN(Number(v)) ? v : Number(v)])), ...(csv ? { attendees_csv: csv } : {}), mode, ...(instr.trim() ? { instructions: instr.trim() } : {}) });
  return (
    <>
      <PageHeader title="Webinar ops" subtitle={ov("Tells you who'll actually show, plans the run of show, writes the reminders, replay and close emails, and hands the hot ones to sales. Every message waits for you.", "Forecasts show-up, plans the run of show, drafts reminders, replay and close sequences, and hands hot attendees to sales. Every message waits for approval.")} />
      {/* A21: the cost of each webinar path, against the live balance, before anything starts */}
      <CostLines className="mb-3" items={[{ key: "webinar_script", label: "Build my webinar (script and slides)", note: "charged by the AI work it takes" },
        { key: "webinar_build", label: "Hosted webinar (pages, room and reminders, run for you)", note: "ask for it in the AI chat" }]} />
      <div className="mb-6"><BuildPanel client={client} skill="webinar" title="Build my webinar" button="Build my webinar"
        hint="Writes the whole thing: word-for-word presenter script, a slide deck (.pptx + browser), registration page, confirmation and reminder emails, replay and follow-up. About a minute."
        defaultText="Build my webinar: a 60-minute webinar (recorded or live, I'll choose) that sells my main offer to cold traffic" /></div>
      {!pitch && <ScheduledWebinars client={client} />}
      {!pitch && (client ? <WebinarAttendance client={client} /> : <WebinarAttendance />)}
      <h2 className="mb-3 font-display text-[22px]">Forecast and run of show</h2>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,4fr)_minmax(0,8fr)]">
        <Card className="self-start">
          <CardHeader title="Next webinar" actions={<Demo />} />
          <div className="grid grid-cols-2 gap-2.5">
            {FIELDS.map(([k, l]) => (
              <label key={k} className={k === "title" ? "col-span-2 grid gap-1 text-[12px] font-medium text-muted-foreground" : "grid gap-1 text-[12px] font-medium text-muted-foreground"}>{l}
                <input value={String(f[k])} onChange={(e) => { touched.current.add(k); setF({ ...f, [k]: e.target.value }); }} className="h-9 w-full min-w-0 rounded-[10px] bg-card px-2.5 text-[13px] font-normal text-foreground ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
              </label>
            ))}
          </div>
          {!pitch && <>
            {label && <p className="mt-3 text-[12px] text-muted-foreground">{label}</p>}
            <label className="mt-3 grid gap-1 text-[12px] font-medium text-muted-foreground">After the webinar: attendee export (CSV)
              <input type="file" accept=".csv,text/csv" className="text-[12.5px] font-normal" onChange={async (e) => { const fl = e.target.files?.[0]; setCsv(fl ? await fl.text() : ""); }} />
              <span className="font-normal">Columns: minutes watched, chat messages, clicked the offer, applied (name or email optional; replaced by anonymous ids).</span></label>
          </>}
          <label className="mt-3 grid gap-1 text-[12px] font-medium text-muted-foreground">Your instructions for the AI (optional)
            <textarea aria-label="Instructions for the webinar pack" rows={2} maxLength={800} value={instr} onChange={(e) => setInstr(e.target.value)} placeholder="e.g. 45 minutes, more aggressive on the offer, aimed at dentists"
              className="w-full min-w-0 rounded-[10px] bg-card p-2.5 text-[13px] font-normal text-foreground ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" /></label>
          <div role="radiogroup" aria-label="How to build it" className="mt-2 flex flex-wrap gap-3 text-[12.5px]">
            <label className="flex items-center gap-1.5"><input type="radio" checked={mode === "method"} onChange={() => setMode("method")} />On the proven approach</label>
            <label className="flex items-center gap-1.5"><input type="radio" checked={mode === "scratch"} onChange={() => setMode("scratch")} />Fully custom from scratch</label>
          </div>
          <div className="mt-3"><RunButton label="Plan this webinar" busyLabel="Planning…" busy={busy} onClick={() => start(body())} /></div>
          <AiOffNote className="mt-3" what="Planning" />
          {error !== undefined && <div className="mt-3"><ErrorBox error={error} /></div>}
        </Card>
        <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4 self-start">
          {latest.error !== undefined ? <ErrorBox error={latest.error} /> : latest.loading ? <Card><Skeleton className="h-48" /></Card> : !o || !run ? <Card><Empty title="No forecast yet" hint="Fill in the numbers and plan the webinar to see a forecast. Your scheduled webinars are listed separately." /></Card> : (
            <>
              <Card>
                <CardHeader title="Forecast" subtitle={<RunLabel run={run} />} actions={<Demo title="Forecast from fictional numbers" />} />
                {o.forecast.ask ? <p role="note" className="text-[13.5px]">{o.forecast.ask} <span className="text-muted-foreground">No forecast until you answer: numbers aren't guessed.</span></p> : <div className="overflow-x-auto"><table className="w-full min-w-[420px] text-[13px]">
                  <thead><tr className="text-left text-[12px] text-muted-foreground"><th className="py-2 font-medium" />{(["conservative", "expected", "strong"] as const).map((k) => <th key={k} className="text-right font-medium capitalize">{k}</th>)}</tr></thead>
                  <tbody className="divide-y divide-border">{ROWS.map(([k, l]) => (
                    <tr key={k}><td className="py-2 text-muted-foreground">{l}</td>{(["conservative", "expected", "strong"] as const).map((s) => <td key={s} className="text-right tabular-nums">{k === "show_rate" ? `${Math.round(o.forecast[s]![k] * 100)}%` : n(o.forecast[s]![k])}</td>)}</tr>
                  ))}</tbody>
                </table></div>}
                {o.forecast.assumptions && Object.keys(o.forecast.assumptions).length ? <ul className="mt-2 grid gap-0.5 text-[12px] text-muted-foreground">{Object.entries(o.forecast.assumptions).map(([k, v]) => <li key={k}>{k.replace(/_/g, " ")}: {v}</li>)}</ul> : null}
                <p className="mt-2 text-[12px] text-muted-foreground">A forecast from the numbers above, not a result.</p>
              </Card>
              <Card>
                <CardHeader title="Webinar pack" subtitle={`${n(o.queued.length)} messages drafted for approval`} actions={me.features.includes("queue") && o.queued.length ? <button className="text-[12.5px] underline underline-offset-2" onClick={() => go(`queue?item=${o.queued[0]}`)}>Open in queue</button> : undefined} />
                {o.ai_note ? <p role="note" data-testid="fallback-notice" className="mb-3 rounded-[10px] border border-amber-300 bg-amber-50 px-3 py-2 text-[12.5px] text-amber-900"><strong>{offlineStatus(o.fallback_label || "Draft · no AI credits used")}.</strong> {o.ai_note}</p> : null}
                <div data-testid="customise-ai" className="mb-4 rounded-[12px] p-3 ring-1 ring-[color-mix(in_oklab,var(--signal)_30%,transparent)]">
                  <p className="mb-1 text-[13px] font-semibold">Customise with AI</p>
                  <textarea aria-label="What to change in this pack" rows={2} maxLength={800} value={rev} onChange={(e) => setRev(e.target.value)} placeholder="e.g. make the offer moment more direct, add a text reminder 10 minutes before"
                    className="w-full min-w-0 rounded-[10px] bg-card p-2.5 text-[13px] ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
                  <div className="mt-2"><RunButton label="Revise this pack" busyLabel="Revising…" busy={busy} onClick={() => rev.trim() && start({ ...body(), instructions: rev.trim(), revise_run: run.id })} /></div>
                  <p className="mt-1 text-[11.5px] text-muted-foreground">A new version is drafted from this one; the earlier version stays in History. Nothing is sent.</p>
                </div>
                <div className="grid gap-4 md:grid-cols-2">
                  {SECTIONS.filter(([k]) => (o.pack[k] as Msg[] | undefined)?.length).map(([k, l]) => (
                    <div key={k}><p className="mb-1.5 text-[12px] font-medium text-muted-foreground">{l}</p>
                      <ul className="grid gap-1.5 text-[13px] leading-[1.5]">{(o.pack[k] as Msg[]).map((m, i) => <li key={i} className="border-l-2 border-border pl-2.5"><Inline text={neutral(txt(m))} /></li>)}</ul></div>
                  ))}
                </div>
                {o.pack.notes ? <div className="mt-4 border-t border-border pt-3"><Md text={o.pack.notes} className="text-muted-foreground" /></div> : null}
              </Card>
              <Card>
                <CardHeader title="Hand-off to sales" subtitle={pitch ? "Hottest attendees first; setters pick them up in the CRM (practice)" : (o.crm_note ?? "Hottest attendees first")} />
                {!pitch && !o.handoff.length && <Empty title="No attendees scored yet" hint={o.attendee_note ?? "Upload the attendee export after the webinar."} />}
                <ul className="divide-y divide-border">
                  {o.handoff.slice(0, 10).map((h, hi) => (
                    <li key={h.contact ?? hi} className="flex items-center justify-between gap-3 py-2 text-[13px]"><span>{plain(h.name)}</span><span className="flex items-center gap-2"><span className="tabular-nums text-muted-foreground">heat {h.heat}</span><Badge tone={h.heat >= 60 ? "bad" : h.heat >= 40 ? "warn" : "neutral"}>{h.heat >= 60 ? "Hot" : h.heat >= 40 ? "Warm" : "Cool"}</Badge></span></li>
                  ))}
                </ul>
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

/* master v2 I-3: every webinar this workspace has (GET /api/webinar), each with a real "Pick a date and time" control that posts what the
   Schedule API accepts. A recording is never called live; reminder emails are drafts in the approval queue, nothing is sent. */
type Ev = { id: string; title: string; status: string; variant: string; variant_label: string; when: { label: string; picked: boolean; local?: string; tz?: string; starts?: number }; site?: { slug?: string } | null };
const KINDS: [string, string][] = [["recorded", "Recorded, shown at a set time (not live)"], ["live", "Live session"], ["on_demand", "On demand, watch any time (not live)"]];
function ScheduledWebinars({ client }: { client: string }) {
  const [evs, setEvs] = React.useState<Ev[] | null>(null);
  const load = React.useCallback(() => { api<{ webinars: Ev[] }>("/api/webinar?client=" + encodeURIComponent(client)).then((r) => setEvs(r.webinars), () => setEvs([])); }, []);
  React.useEffect(load, [load]);
  if (!evs || !evs.length) return null;
  return (
    <div className="mb-6 grid gap-3">
      <h2 className="font-display text-[22px]">Your webinars</h2>
      {evs.map((e) => <EvRow key={e.id} ev={e} onSaved={load} />)}
    </div>
  );
}
/* v3 L-D1: the picker shows the saved date (in the event's own timezone), so "Change the date" starts from it */
function pickerValue(w: Ev["when"]): string {
  if (!w.picked) return "";
  if (w.local) return w.local;
  if (!w.starts) return "";
  try {
    const p = Object.fromEntries(new Intl.DateTimeFormat("en-GB", { timeZone: w.tz || "Europe/London", year: "numeric", month: "2-digit", day: "2-digit", hour: "2-digit", minute: "2-digit", hourCycle: "h23" })
      .formatToParts(new Date(w.starts * 1000)).map((x) => [x.type, x.value]));
    return `${p.year}-${p.month}-${p.day}T${p.hour}:${p.minute}`;
  } catch { return ""; }
}
function EvRow({ ev, onSaved }: { ev: Ev; onSaved: () => void }) {
  const [val, setVal] = React.useState(() => pickerValue(ev.when)); const [tz, setTz] = React.useState(ev.when.tz || "Europe/London");
  const [variant, setVariant] = React.useState(ev.variant === "live" || ev.variant === "on_demand" ? ev.variant : "recorded");
  const [busy, setBusy] = React.useState(false); const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState("");
  const save = async () => {
    setBusy(true); setErr(""); setMsg("");
    try { const r = await api<{ message?: string }>(`/api/webinar/${ev.id}/schedule`, variant === "on_demand" ? { variant, tz } : { date: val, tz, variant }); setMsg(r.message || "Saved."); onSaved(); }
    catch (x) { setErr(x instanceof Error ? x.message : "Couldn't save that date"); } finally { setBusy(false); }
  };
  return (
    <Card>
      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        <b className="mr-2">{ev.title}</b>
        <Badge>{ev.when.picked ? `Scheduled: ${ev.when.label}` : "Not scheduled yet"}</Badge>
        <span className="text-muted-foreground">{ev.variant_label}</span>
      </div>
      <div className="mt-3 flex flex-wrap items-center gap-2 text-[12.5px]">
        <span className="font-medium">{ev.when.picked ? "Change the date" : "Pick a date and time"}</span>
        <select aria-label="Kind of session" value={variant} onChange={(e) => setVariant(e.target.value)} className="rounded-[8px] border border-border bg-background px-2 py-1">
          {KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</select>
        {variant !== "on_demand" && <input type="datetime-local" aria-label="Date and time" value={val} onChange={(e) => setVal(e.target.value)} className="rounded-[8px] border border-border bg-background px-2 py-1" />}
        <input aria-label="Timezone" value={tz} onChange={(e) => setTz(e.target.value)} className="w-[140px] rounded-[8px] border border-border bg-background px-2 py-1" />
        <button type="button" disabled={busy || (!val && variant !== "on_demand")} onClick={save} className="rounded-full bg-foreground px-3 py-1 font-medium text-background disabled:opacity-50">{busy ? "Saving" : "Save"}</button>
      </div>
      {msg && <p role="status" className="mt-2 text-[12px] text-muted-foreground">{msg}</p>}
      {err && <p role="alert" className="mt-2 text-[12px] text-destructive">{err}</p>}
    </Card>
  );
}
