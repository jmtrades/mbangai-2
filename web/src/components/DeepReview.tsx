/* The full AI reviews (call review and work reviewer): verdict, scorecard, rewritten lines, objection handling, next steps, sources. */
import * as React from "react";
import { Copy } from "lucide-react";
import { Badge, Button, Card, CardHeader, NeutralContext, useStaffSources } from "@/components/ui";
import { ScoreBar } from "@/components/form";
import { SourceList, type Source } from "@/components/sources";
import { brandFor, disclosureFor } from "@/lib/brand";

type Src = Source & { ref?: string };
// The AI disclosure is fixed copy, not model text (run outputs are white-label scrubbed, which would mangle the product name).
function Disclosure() {
  return <p className="mt-3 text-[11.5px] text-muted-foreground">{disclosureFor(React.useContext(NeutralContext))}</p>;
}
export interface CallDeepT {
  verdict: string; score: number | null; disclosure: string; sources: Src[];
  scorecard: { stage: string; score: number; why: string; best_line: string; missed: string }[];
  working: string[]; moments: { line: number | null; said: string; better: string; why: string }[];
  objections: { objection: string; line: number | null; type: string; handled: string; better_reply: string; move: string }[];
  next_steps: string[]; follow_up: { subject: string; body: string; note: string }; practice: string[];
}
export interface WorkDeepT {
  verdict: string; working: string[]; fixes: { title: string; before: string; after: string; why: string }[]; rewrite: string; next_moves: string[];
  sources: Src[]; disclosure: string;
}

const tone = (s: number, hi = 10): "ok" | "warn" | "bad" => (s / hi >= 0.7 ? "ok" : s / hi >= 0.45 ? "warn" : "bad");
const Lines = ({ t }: { t: string }) => <div className="grid gap-1.5 text-[13.5px] leading-relaxed">{t.split(/\n+/).filter(Boolean).map((l, i) => <p key={i}>{l}</p>)}</div>;
function CopyBtn({ text }: { text: string }) {
  const [label, setLabel] = React.useState("Copy");
  return <Button size="sm" variant="ghost" onClick={async () => {
    try { await navigator.clipboard.writeText(text); setLabel("Copied"); }
    catch { setLabel("Select and copy"); }
    setTimeout(() => setLabel("Copy"), 2500);
  }}><Copy size={13} />{label}</Button>;
}
const Sources = ({ items }: { items: Src[] }) => {
  const show = useStaffSources();
  if (!show || !items.length) return null;
  return <Card><CardHeader title="Sources" subtitle="The SOPs and lessons the [S#] references point to." />
  <SourceList items={items.map((s) => ({ ...s, title: `${s.ref ?? ""} ${s.title ?? ""}`.trim() }))} /></Card>;
};
const Bullets = ({ items }: { items: string[] }) => <ul className="grid list-disc gap-1.5 pl-5 text-[13px]">{items.filter(Boolean).map((x, i) => <li key={i}>{x}</li>)}</ul>;

export function CallDeep({ d }: { d: CallDeepT }) {
  const brand = brandFor(React.useContext(NeutralContext));
  const showSources = useStaffSources();
  return (
    <div className="grid gap-4">
      <Card className="ring-[color-mix(in_oklab,var(--accent)_30%,var(--border))]">
        <CardHeader title={`${brand} review: the verdict`} actions={d.score != null ? <Badge tone={tone(d.score, 100)}>{d.score}/100</Badge> : undefined} />
        <Lines t={d.verdict} />
        <Disclosure />
      </Card>
      {d.scorecard.length > 0 && <Card>
        <CardHeader title="Scorecard" subtitle={showSources ? "Each stage of the call." : "Each stage of the call."} />
        <ul className="grid gap-4">{d.scorecard.map((s, i) => <li key={i} className="text-[13px]">
          <div className="flex items-center justify-between gap-3"><span className="font-medium">{s.stage}</span><span className="flex items-center gap-2 tabular-nums"><ScoreBar value={s.score} />{s.score}/10</span></div>
          <p className="mt-1">{s.why}</p>
          {s.best_line && <p className="mt-1 text-muted-foreground">Best line: “{s.best_line}”</p>}
          {s.missed && <p className="mt-1 text-muted-foreground">Missing: {s.missed}</p>}
        </li>)}</ul>
      </Card>}
      {d.working.length > 0 && <Card><CardHeader title="What worked" /><Bullets items={d.working} /></Card>}
      {d.moments.length > 0 && <Card>
        <CardHeader title="Top fixes: say this instead" subtitle="The moments that cost the most, with the line to use next time." />
        <ul className="grid gap-3">{d.moments.map((m, i) => <li key={i} className="border-t border-rule pt-3 text-[13px]">
          <p className="text-muted-foreground">{m.line ? `Line ${m.line}: ` : ""}“{m.said}”</p>
          <p className="mt-1.5 font-medium">Say: “{m.better}”</p>
          <p className="mt-1 text-muted-foreground">{m.why}</p>
        </li>)}</ul>
      </Card>}
      {d.objections.length > 0 && <Card>
        <CardHeader title="Objection handling" subtitle="Every objection the prospect raised, how it went, and the reply to use." />
        <ul className="grid gap-3">{d.objections.map((o, i) => <li key={i} className="border-t border-rule pt-3 text-[13px]">
          <div className="flex items-center gap-2"><Badge>{o.type}</Badge><span className="text-muted-foreground">{o.line ? `Line ${o.line}: ` : ""}“{o.objection}”</span></div>
          {o.handled && <p className="mt-1.5">How it went: {o.handled}</p>}
          {o.better_reply && <p className="mt-1 font-medium">Reply: “{o.better_reply}”</p>}
          {o.move && <p className="mt-1 text-muted-foreground">The move: {o.move}</p>}
        </li>)}</ul>
      </Card>}
      {d.next_steps.length > 0 && <Card><CardHeader title="Next steps for the rep" /><Bullets items={d.next_steps} />
        {d.practice.length > 0 && <><p className="mt-4 text-[12px] font-medium text-muted-foreground">Role-play drills</p><Bullets items={d.practice} /></>}</Card>}
      {d.follow_up.body && <Card>
        <CardHeader title="Follow-up message" subtitle={d.follow_up.note} actions={<CopyBtn text={`${d.follow_up.subject}\n\n${d.follow_up.body}`} />} />
        {d.follow_up.subject && <p className="text-[13px] font-medium">{d.follow_up.subject}</p>}
        <div className="mt-2 whitespace-pre-wrap text-[13px]">{d.follow_up.body}</div>
      </Card>}
      <Sources items={d.sources} />
    </div>
  );
}

export function WorkDeep({ d }: { d: WorkDeepT }) {
  const brand = brandFor(React.useContext(NeutralContext));
  return (
    <div className="grid gap-4">
      <Card className="ring-[color-mix(in_oklab,var(--accent)_30%,var(--border))]">
        <CardHeader title={`${brand} review: the verdict`} />
        <Lines t={d.verdict} />
        <Disclosure />
      </Card>
      {d.working.length > 0 && <Card><CardHeader title="What already works" /><Bullets items={d.working} /></Card>}
      {d.fixes.length > 0 && <Card>
        <CardHeader title="Rewritten lines" subtitle="Before and after, biggest impact first. Paste the after." />
        <ul className="grid gap-3">{d.fixes.map((f, i) => <li key={i} className="border-t border-rule pt-3 text-[13px]">
          <div className="flex items-center justify-between gap-2"><p className="font-medium">{i + 1}. {f.title}</p><CopyBtn text={f.after} /></div>
          {f.before && <p className="mt-1.5 text-muted-foreground line-through decoration-[color-mix(in_oklab,var(--bad)_50%,transparent)]">{f.before}</p>}
          <p className="mt-1.5 whitespace-pre-wrap">{f.after}</p>
          <p className="mt-1 text-[12.5px] text-muted-foreground">{f.why}</p>
        </li>)}</ul>
      </Card>}
      {d.rewrite && <Card><CardHeader title="The full rewrite" actions={<CopyBtn text={d.rewrite} />} /><div className="whitespace-pre-wrap text-[13px] leading-relaxed">{d.rewrite}</div></Card>}
      {d.next_moves.length > 0 && <Card><CardHeader title="The move" subtitle="What to do next." /><Bullets items={d.next_moves} /></Card>}
      <Sources items={d.sources} />
    </div>
  );
}
