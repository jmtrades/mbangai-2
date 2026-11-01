import { ov } from "@/lib/brand";
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { n } from "@/lib/format";
import { neutral } from "@/lib/scrub";
import { Badge, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useIsDemo } from "@/components/ui";
import { BuildPanel } from "@/components/BuildPanel";
import { AiOffNote, EvidenceList, ExternalList, Inline, Md, RunButton, RunLabel, plain, useLatestRun, useStart, type Evidence, type External } from "@/components/agent";

type Scen = { registrants: number; show_rate: number; attendees: number; at_offer: number; applications: number };
type Msg = string | { when?: string; channel?: string; body?: string; text?: string };
interface WebOut {
  forecast: Record<"conservative" | "expected" | "strong", Scen>;
  pack: { run_of_show?: Msg[]; show_up_sequence?: Msg[]; chat_moderation?: Msg[]; offer_moment?: Msg[]; replay_sequence?: Msg[]; close_sequence?: Msg[]; notes?: string };
  queued: number[]; attendees: { name: string; minutes: number; chat_msgs: number; clicked_offer: boolean; applied: boolean; heat: number }[];
  handoff: { contact: string | null; name: string; heat: number }[]; evidence: Evidence[]; external?: External[]; attendee_note?: string | null; crm_note?: string; ads_note?: string; ai?: boolean; ai_note?: string | null;
}
const FIELDS: [string, string, string | number][] = [["title", "Webinar title", "DEMO: How coaches fill their calendar without discounting"], ["registrants", "Registered so far", 140], ["days_left", "Days to go", 6],
  ["daily_registrations", "New sign-ups a day", 30], ["show_rate", "Show rate (0-1)", 0.3], ["length_min", "Length (minutes)", 75]];
const ROWS: [keyof Scen, string][] = [["registrants", "Registrants"], ["show_rate", "Show rate"], ["attendees", "Live attendees"], ["at_offer", "Still there at the offer"], ["applications", "Applications"]];
const SECTIONS: [keyof WebOut["pack"], string][] = [["run_of_show", "Run of show"], ["show_up_sequence", "Show-up reminders"], ["chat_moderation", "Chat prompts"], ["offer_moment", "Offer moment"], ["replay_sequence", "Replay sequence"], ["close_sequence", "Close sequence"]];
const txt = (m: Msg) => (typeof m === "string" ? m : `${m.when ? m.when + (m.channel ? ` (${m.channel})` : "") + ": " : ""}${m.body ?? m.text ?? ""}`);

export default function WebinarOps({ me, go }: { me: Me; go: (k: string) => void }) {
  const latest = useLatestRun<WebOut>("webinar_ops");
  const pitch = useIsDemo();
  const [f, setF] = React.useState<Record<string, string | number>>(Object.fromEntries(FIELDS.map(([k, , v]) => [k, pitch ? v : ""])));
  const [label, setLabel] = React.useState(""); const [csv, setCsv] = React.useState("");
  React.useEffect(() => {   // real owner: pre-fill from Live (Skool sign-ups, your own show rate); the pitch demo keeps its fictional numbers
    if (pitch) return;
    api<{ label: string; fields?: Record<string, string | number> }>("/api/prefill/webinar_ops").then((p) => { if (p.fields) setF(p.fields); setLabel(p.label); }).catch(() => null);
  }, [pitch]);
  const { start, busy, error } = useStart<WebOut>("/api/webinar", (r) => latest.setRun(r));
  const run = latest.run, o = run?.output;
  const body = () => ({ ...Object.fromEntries(Object.entries(f).map(([k, v]) => [k, k === "title" || isNaN(Number(v)) ? v : Number(v)])), ...(csv ? { attendees_csv: csv } : {}) });
  return (
    <>
      <PageHeader title="Webinar ops" subtitle={ov("Tells you who'll actually show, plans the run of show, writes the reminders, replay and close emails, and hands the hot ones to sales. Every message waits for you.", "Forecasts show-up, plans the run of show, drafts reminders, replay and close sequences, and hands hot attendees to sales. Every message waits for approval.")} />
      <div className="mb-6"><BuildPanel skill="webinar" title="Build my webinar" button="Build my webinar"
        hint="Writes the whole thing: word-for-word presenter script, a slide deck (.pptx + browser), registration page, confirmation and reminder emails, replay and follow-up. About a minute."
        defaultText="Build my webinar: a 60-minute live webinar that sells my main offer to cold traffic" /></div>
      <h2 className="mb-3 font-display text-[22px]">Forecast and run of show</h2>
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4 xl:grid-cols-[minmax(0,4fr)_minmax(0,8fr)]">
        <Card className="self-start">
          <CardHeader title="Next webinar" actions={<Demo />} />
          <div className="grid grid-cols-2 gap-2.5">
            {FIELDS.map(([k, l]) => (
              <label key={k} className={k === "title" ? "col-span-2 grid gap-1 text-[12px] font-medium text-muted-foreground" : "grid gap-1 text-[12px] font-medium text-muted-foreground"}>{l}
                <input value={String(f[k])} onChange={(e) => setF({ ...f, [k]: e.target.value })} className="h-9 w-full min-w-0 rounded-[10px] bg-card px-2.5 text-[13px] font-normal text-foreground ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
              </label>
            ))}
          </div>
          {!pitch && <>
            {label && <p className="mt-3 text-[12px] text-muted-foreground">{label}</p>}
            <label className="mt-3 grid gap-1 text-[12px] font-medium text-muted-foreground">After the webinar: attendee export (CSV)
              <input type="file" accept=".csv,text/csv" className="text-[12.5px] font-normal" onChange={async (e) => { const fl = e.target.files?.[0]; setCsv(fl ? await fl.text() : ""); }} />
              <span className="font-normal">Columns: minutes, chat_msgs, clicked_offer, applied (name or email optional; replaced by anonymous ids).</span></label>
          </>}
          <div className="mt-3"><RunButton label="Plan this webinar" busyLabel="Planning…" busy={busy} onClick={() => start(body())} /></div>
          <AiOffNote className="mt-3" what="Planning" />
          {error !== undefined && <div className="mt-3"><ErrorBox error={error} /></div>}
        </Card>
        <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4 self-start">
          {latest.error !== undefined ? <ErrorBox error={latest.error} /> : latest.loading ? <Card><Skeleton className="h-48" /></Card> : !o || !run ? <Card><Empty title="No webinar planned yet" hint="Fill in the numbers and plan the webinar." /></Card> : (
            <>
              <Card>
                <CardHeader title="Forecast" subtitle={<RunLabel run={run} />} actions={<Demo title="Forecast from fictional numbers" />} />
                <div className="overflow-x-auto"><table className="w-full min-w-[420px] text-[13px]">
                  <thead><tr className="text-left text-[12px] text-muted-foreground"><th className="py-2 font-medium" />{(["conservative", "expected", "strong"] as const).map((k) => <th key={k} className="text-right font-medium capitalize">{k}</th>)}</tr></thead>
                  <tbody className="divide-y divide-border">{ROWS.map(([k, l]) => (
                    <tr key={k}><td className="py-2 text-muted-foreground">{l}</td>{(["conservative", "expected", "strong"] as const).map((s) => <td key={s} className="text-right tabular-nums">{k === "show_rate" ? `${Math.round(o.forecast[s][k] * 100)}%` : n(o.forecast[s][k])}</td>)}</tr>
                  ))}</tbody>
                </table></div>
                <p className="mt-2 text-[12px] text-muted-foreground">A forecast from the numbers above, not a result.</p>
              </Card>
              <Card>
                <CardHeader title="Webinar pack" subtitle={`${n(o.queued.length)} messages drafted for approval`} actions={me.features.includes("queue") && o.queued.length ? <button className="text-[12.5px] underline underline-offset-2" onClick={() => go(`queue?item=${o.queued[0]}`)}>Open in queue</button> : undefined} />
                {o.ai_note ? <p className="mb-3 rounded-[10px] bg-muted px-3 py-2 text-[12.5px] text-muted-foreground">{o.ai_note}</p> : null}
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
