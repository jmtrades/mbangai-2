import * as React from "react";
import { Plus, ShieldCheck, Trash2 } from "lucide-react";
import { api, fileToB64, when, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Stat, useAsync, useIsDemo } from "@/components/ui";
import { Field, Input, Select, TextArea, ScoreBar, Tabs } from "@/components/form";
import { SourceList, type Source } from "@/components/sources";
import { CallDeep, type CallDeepT } from "@/components/DeepReview";

interface Party { name: string; role: string; consented: boolean; method: string; at: string }
interface Stage { key: string; label: string; score: number; lines: { line: number; text: string }[]; rules: Source[] }
interface Objection { type: string; line: number; said: string; isolated: boolean }
interface Drill { id: number; objection: string; drill: string; practice: string; target: string; rules: Source[] }
interface Review { call_id: number; call_ref: string; rep: string; source: string; overall: number; talk_share_pct: number; stages: Stage[]; objections: Objection[];
  biggest_leak: { key: string; label: string; why: string; lines: { line: number; text: string }[]; rules: Source[] } | null; drills: Drill[]; deep?: CallDeepT; ai_slot: { reason: string; would_add: string }; consent: { parties: Party[] }; demo?: boolean }
interface Trend { rep: string; calls: number; avg_overall: number; trend: number; most_common_leak: string | null; open_drills: number; stage_avg: Record<string, number> }
interface CallsList { calls: { id: number; call_ref: string; rep: string; overall: number; leak: string; created: number; transcript_deleted: number; consent_id: number }[]; trends: Trend[]; drills: { id: number; rep: string; objection: string; drill: Drill }[] }

// t985u: the review is one request, so the page says what is happening and for how long instead of a still button.
function useElapsed(on: boolean) {
  const [s, setS] = React.useState(0);
  React.useEffect(() => { if (!on) { setS(0); return; } const t0 = Date.now(); const id = window.setInterval(() => setS(Math.round((Date.now() - t0) / 1000)), 1000); return () => window.clearInterval(id); }, [on]);
  return s;
}
function progressLine(rec: boolean, s: number) {
  const step = rec ? (s < 20 ? "Uploading and reading the recording" : s < 90 ? "Turning the recording into words" : "Scoring each stage and writing the better lines")
    : (s < 8 ? "Reading the transcript" : s < 30 ? "Scoring each stage and the objections" : "Writing the better lines and next steps");
  return `${step}… ${s}s${s > 150 ? ". Long calls take a few minutes; you can leave this page open." : ""}`;
}

const METHODS: [string, string][] = [["verbal_on_recording", "Said yes on the recording"], ["written", "In writing"], ["e-sign", "E-signature"], ["form", "Booking form tick-box"]];
const now = () => { const d = new Date(); d.setMinutes(d.getMinutes() - d.getTimezoneOffset()); return d.toISOString().slice(0, 16); };   // local time for datetime-local
const SAMPLE = "Closer: Thanks for jumping on. What made you book the call today?\nProspect: My show rate is bad, about a third of people turn up.\nCloser: What have you tried so far, and what happens if nothing changes over the next six months?\nProspect: I lose money on ads and I burn out every quarter.\nCloser: Here's how the programme works, step by step, for your situation, including weekly reviews and the scripts.\nProspect: Sounds good but I need to think about it, and honestly the price is a lot for me right now.\nCloser: Okay. It's a great programme and lots of people love it. Do you want to start today?\nProspect: Let me get back to you next week on it.";

export default function Calls(_: { me: Me; go: (k: string) => void }) {
  const [tab, setTab] = React.useState<"review" | "trends" | "drills">("review");
  const list = useAsync(() => api<CallsList>("/api/calls"), []);
  return (
    <>
      <PageHeader title="Call review" subtitle={<>Score a sales call against the programme's own sales rules, find the single biggest leak, track each rep over time and turn every objection into a practice drill. Consent from everyone on the call comes first. <Demo className="ml-1 align-middle" /></>}
        actions={<Tabs value={tab} onChange={setTab} items={[["review", "Review a call"], ["trends", "Rep trends"], ["drills", "Drills"]]} />} />
      {tab === "review" && <ReviewCall onDone={list.reload} />}
      {tab === "trends" && <Trends data={list.data} />}
      {tab === "drills" && <Drills data={list.data} onDone={list.reload} />}
    </>
  );
}

function ReviewCall({ onDone }: { onDone: () => void }) {
  const isDemo = useIsDemo();   // pitch demo: fictional call pre-filled; real owner: an empty, consent-first form
  const [ref, setRef] = React.useState(isDemo ? "Discovery call, Priya (DEMO)" : ""); const [rep, setRep] = React.useState(isDemo ? "Ana (DEMO)" : "");
  const [parties, setParties] = React.useState<Party[]>(isDemo ? [{ name: "Ana (DEMO)", role: "rep", consented: false, method: "verbal_on_recording", at: now() }, { name: "Priya Shah (DEMO)", role: "prospect", consented: false, method: "verbal_on_recording", at: now() }]
    : [{ name: "", role: "rep", consented: false, method: "verbal_on_recording", at: now() }, { name: "", role: "prospect", consented: false, method: "verbal_on_recording", at: now() }]);
  const [consentId, setConsentId] = React.useState<number | null>(null);
  const [transcript, setTranscript] = React.useState(isDemo ? SAMPLE : ""); const [audio, setAudio] = React.useState<File | null>(null);
  const [res, setRes] = React.useState<Review | null>(null); const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState<unknown>();
  const allYes = parties.length >= 2 && parties.every((p) => p.name.trim() && p.consented && p.at);
  const upd = (i: number, p: Partial<Party>) => { setParties(parties.map((x, k) => (k === i ? { ...x, ...p } : x))); setConsentId(null); };
  const record = async () => { setErr(undefined); try { setConsentId((await api<{ consent_id: number }>("/api/calls/consent", { call_ref: ref, parties })).consent_id); } catch (e) { setErr(e); } };
  const sample = () => { setRef("Discovery call, Priya (DEMO)"); setRep("Ana (DEMO)"); setTranscript(SAMPLE); setAudio(null); setConsentId(null);
    setParties([{ name: "Ana (DEMO)", role: "rep", consented: true, method: "verbal_on_recording", at: now() }, { name: "Priya Shah (DEMO)", role: "prospect", consented: true, method: "verbal_on_recording", at: now() }]); };
  // t985u: one file box. Plain text is shown in the transcript box; captions, Word, PDF, audio and video are read on the server (after the consent check).
  const MAX_FILE = 40 * 1024 * 1024;
  const pick = async (f?: File | null) => {
    setErr(undefined);
    if (!f) { setAudio(null); return; }
    if (f.size > MAX_FILE) { setAudio(null); setErr(new Error("That file is over 40 MB. Upload just the audio, or paste the transcript instead.")); return; }
    if (/\.(txt|md)$/i.test(f.name) || f.type === "text/plain") { setTranscript(await f.text()); setAudio(null); } else setAudio(f);
  };
  const isRec = !!audio && !/\.(vtt|srt|docx|pdf)$/i.test(audio.name);
  const secs = useElapsed(busy);
  const review = async () => { setErr(undefined); setBusy(true);
    try { setRes(await api<Review>("/api/calls/review", { consent_id: consentId, rep, ...(audio ? { file_b64: await fileToB64(audio), file_name: audio.name } : { transcript }), demo: isDemo })); onDone(); } catch (e) { setErr(e); } finally { setBusy(false); } };
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <div className="grid gap-4">
        <Card>
          <CardHeader title="1. Consent" subtitle="Nothing is transcribed, scored or stored until every person on the call has agreed, and you've recorded when and how." actions={consentId ? <Badge tone="ok"><ShieldCheck size={12} />Consent recorded</Badge> : <Badge tone="warn">Not recorded</Badge>} />
          <div className="grid gap-3">
            <Field label="Which call"><Input value={ref} onChange={(e) => { setRef(e.target.value); setConsentId(null); }} /></Field>
            {parties.map((p, i) => (
              <div key={i} className="border-t border-rule grid gap-2 py-3">
                <div className="grid grid-cols-[minmax(0,1fr)_120px_auto] gap-2">
                  <Input aria-label="Name" value={p.name} onChange={(e) => upd(i, { name: e.target.value })} placeholder="Name" />
                  <Select aria-label="Role" value={p.role} onChange={(e) => upd(i, { role: e.target.value })}><option value="rep">Rep</option><option value="prospect">Prospect</option><option value="other">Other</option></Select>
                  <Button size="sm" variant="ghost" aria-label="Remove person" onClick={() => setParties(parties.filter((_, k) => k !== i))} disabled={parties.length <= 2}><Trash2 size={14} /></Button>
                </div>
                <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
                  <Select aria-label="How" value={p.method} onChange={(e) => upd(i, { method: e.target.value })}>{METHODS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}</Select>
                  <Input aria-label="When" type="datetime-local" value={p.at} onChange={(e) => upd(i, { at: e.target.value })} />
                </div>
                <label className="flex items-center gap-2 text-[13px]"><input type="checkbox" checked={p.consented} onChange={(e) => upd(i, { consented: e.target.checked })} />{p.name || "This person"} agreed to the call being recorded and reviewed</label>
              </div>
            ))}
            <div className="flex flex-wrap gap-2">{!isDemo && <Button size="sm" variant="ghost" onClick={sample}>Practice example (not your data)</Button>}<Button size="sm" onClick={() => setParties([...parties, { name: "", role: "other", consented: false, method: "verbal_on_recording", at: now() }])}><Plus size={14} />Add person</Button><Button size="sm" variant="primary" disabled={!allYes || !!consentId} onClick={record}>Record consent</Button></div>
          </div>
        </Card>
        <Card>
          <CardHeader title="2. The call" subtitle="Paste the transcript, or upload the transcript file or the recording." />
          <div className="grid gap-3">
            <Field label="Rep"><Input value={rep} onChange={(e) => setRep(e.target.value)} /></Field>
            <Field label="Transcript" hint="One line per turn, e.g. 'Closer: ...' / 'Prospect: ...'"><TextArea rows={8} value={transcript} onChange={(e) => setTranscript(e.target.value)} disabled={!!audio} /></Field>
            <Field label="Or a file" hint="Transcript (.txt, .vtt, .srt, Word, PDF) or the recording (audio or video, up to 40 MB)"><input type="file" accept=".txt,.md,.vtt,.srt,.docx,.pdf,audio/*,video/*,.mp3,.m4a,.wav,.mp4,.mov,text/plain" onChange={(e) => void pick(e.target.files?.[0])} className="max-w-full text-[12.5px]" /></Field>
            {audio && <p className="text-[12.5px] text-muted-foreground">Using {audio.name}. <button type="button" className="underline" onClick={() => setAudio(null)}>Use the pasted transcript instead</button></p>}
            <div><Button variant="primary" size="sm" onClick={review} disabled={!consentId || busy}>{busy ? (isRec ? "Transcribing and reviewing…" : "Reviewing the call…") : "Review the call"}</Button>{!consentId && <span className="ml-2 text-[12px] text-muted-foreground">Record consent first.</span>}</div>
            {busy && <p role="status" aria-live="polite" className="text-[12.5px] text-muted-foreground">{progressLine(isRec, secs)}</p>}
            {err !== undefined && <ErrorBox error={err} />}
          </div>
        </Card>
      </div>
      {res ? <Result r={res} /> : <Card><Empty title={isDemo ? "No review yet" : "No calls reviewed yet"} hint={isDemo ? "Record consent, then review. The DEMO transcript is pre-filled." : "Add everyone on the call, tick their consent and record it. Then upload the recording (transcribed on this server) or paste the transcript."} /></Card>}
    </div>
  );
}

function Result({ r }: { r: Review }) {
  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader title={`${r.call_ref}`} subtitle={`${r.rep} · ${r.source} · consent from ${r.consent.parties.map((p) => p.name).join(", ")}`} actions={r.demo !== false ? <Demo /> : <Badge tone="ok">Your call</Badge>} />
        <div className="grid grid-cols-3 gap-4"><Stat label="Overall (rules)" value={`${r.overall}/10`} tone={r.overall >= 6 ? "ok" : r.overall >= 4 ? "warn" : "bad"} /><Stat label="Rep talk share" value={`${r.talk_share_pct}%`} tone={r.talk_share_pct > 65 ? "warn" : undefined} /><Stat label="Objections raised" value={r.objections.length} /></div>
      </Card>
      {r.deep ? <CallDeep d={r.deep} /> : <p className="text-[12.5px] text-muted-foreground">The full AI review is unavailable right now{r.ai_slot.reason ? ` (${r.ai_slot.reason})` : ""}; the rules check below still applies.</p>}
      {r.deep && <p className="mt-2 text-[12px] font-medium uppercase tracking-wide text-muted-foreground">Rules check (keyword evidence, cited)</p>}
      {r.biggest_leak && <Card className="ring-[color-mix(in_oklab,var(--bad)_35%,var(--border))]">
        <CardHeader title={`Biggest leak: ${r.biggest_leak.label}`} subtitle={r.biggest_leak.why} />
        {r.biggest_leak.lines.length > 0 && <ul className="mb-3 grid gap-1 text-[12.5px]">{r.biggest_leak.lines.map((l) => <li key={l.line}><span className="text-muted-foreground">Line {l.line}:</span> {l.text}</li>)}</ul>}
        <SourceList items={r.biggest_leak.rules} />
      </Card>}
      <Card>
        <CardHeader title="Stage by stage" subtitle="Each stage is scored against the programme's rule for it (cited) using the rep's own lines." />
        <ul className="grid gap-4">{r.stages.map((s) => (
          <li key={s.key}><div className="flex items-center justify-between gap-3 text-[13px]"><span className="font-medium">{s.label}</span><span className="flex items-center gap-2 tabular-nums"><ScoreBar value={s.score} />{s.score}/10</span></div>
            {s.lines.length > 0 && <p className="mt-1 text-[12px] text-muted-foreground">Heard on line {s.lines.map((l) => l.line).join(", ")}</p>}
            <SourceList className="mt-1.5" items={s.rules} compact /></li>))}</ul>
      </Card>
      {r.drills.length > 0 && <Card>
        <CardHeader title="Drills from this call" subtitle="Every objection the prospect raised becomes a practice drill for the rep." />
        <ul className="grid gap-3">{r.drills.map((d) => <li key={d.id} className="border-t border-rule py-3 text-[13px]"><p className="font-medium capitalize">{d.objection}</p><p className="mt-1">{d.drill}</p><p className="mt-1 text-muted-foreground">{d.practice}</p><p className="mt-1 text-[12px]">Target: {d.target}</p></li>)}</ul>
      </Card>}
      {!r.deep && <p className="text-[12px] text-muted-foreground">Rules only: keyword evidence per stage, not a judgement of tone. AI pass: {r.ai_slot.reason}. Would add: {r.ai_slot.would_add}</p>}
    </div>
  );
}

function Trends({ data }: { data?: CallsList }) {
  if (!data) return null;
  if (!data.trends.length) return <Card><Empty title="No reviewed calls yet" hint="Review a call to start each rep's trend." /></Card>;
  return (
    <div className="grid gap-4">
      <Card>
        <CardHeader title="Per rep" subtitle="Average across reviewed calls; trend compares the last 3 calls with the earlier ones." actions={<Demo />} />
        <div className="overflow-x-auto"><table className="w-full text-left text-[13px]"><thead className="text-[12px] text-muted-foreground"><tr><th className="py-1.5 font-medium">Rep</th><th className="font-medium">Calls</th><th className="font-medium">Average</th><th className="font-medium">Trend</th><th className="font-medium">Usual leak</th><th className="font-medium">Open drills</th></tr></thead>
          <tbody>{data.trends.map((t) => <tr key={t.rep} className="border-t border-border"><td className="py-2 font-medium">{t.rep}</td><td className="tabular-nums">{t.calls}</td><td className="tabular-nums">{t.avg_overall}</td><td className={t.trend > 0 ? "text-ok tabular-nums" : t.trend < 0 ? "text-bad tabular-nums" : "tabular-nums"}>{t.trend > 0 ? "+" : ""}{t.trend}</td><td>{t.most_common_leak ?? "none"}</td><td className="tabular-nums">{t.open_drills}</td></tr>)}</tbody></table></div>
      </Card>
      <Card>
        <CardHeader title="Reviewed calls" />
        <ul className="grid gap-1.5 text-[13px]">{data.calls.map((c) => <li key={c.id} className="flex flex-wrap justify-between gap-2"><span>{c.call_ref} · {c.rep}</span><span className="text-muted-foreground">{c.overall}/10 · leak: {c.leak ?? "none"} · {when(c.created)}{c.transcript_deleted ? " · transcript deleted (consent withdrawn)" : ""}</span></li>)}</ul>
      </Card>
    </div>
  );
}

function Drills({ data, onDone }: { data?: CallsList; onDone: () => void }) {
  if (!data) return null;
  if (!data.drills.length) return <Card><Empty title="No open drills" hint="Drills appear when a reviewed call has objections." /></Card>;
  return (
    <Card>
      <CardHeader title="Open drills" subtitle="Practise each one, then mark it done." actions={<Demo />} />
      <ul className="grid gap-3">{data.drills.map((d) => <li key={d.id} className="border-t border-rule flex items-start justify-between gap-3 py-3 text-[13px]"><div><p className="font-medium">{d.rep} · <span className="capitalize">{d.objection}</span></p><p className="mt-1">{d.drill.drill}</p><p className="mt-1 text-muted-foreground">{d.drill.practice}</p><SourceList className="mt-1.5" items={d.drill.rules} compact max={2} /></div><Button size="sm" onClick={async () => { await api(`/api/calls/drills/${d.id}/done`, {}); onDone(); }}>Done</Button></li>)}</ul>
    </Card>
  );
}
