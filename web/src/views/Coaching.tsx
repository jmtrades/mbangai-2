import * as React from "react";
import { Check, X } from "lucide-react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useIsDemo } from "@/components/ui";
import { SourceList, type Source } from "@/components/sources";
import { neutral } from "@/lib/scrub";
import { cn } from "@/lib/utils";

interface Example { kind: string; label: string; text: string }
interface DemoSet { label: string; kinds: Record<string, string>; examples: Example[] }
export interface Fix { line: number; quote: string | null; match?: string; rule: string; issue: string; fix: string; cites: Source[]; blocking?: boolean; gap?: boolean }
interface Rule { key: string; label: string; weight: number; pass: boolean; source: Source | null; fix?: string }
interface Result {
  kind: string; label: string; score: number; pass_bar: number; passed: boolean; status: string; lines_flagged: number;
  guardrail_mode: string; line_fixes: Fix[]; rules: Rule[]; rewrite: { status: string; reason: string }; excluded?: { title?: string; note: string }[]; blocked?: string | null; formula?: string;
}

export default function Coaching({ me }: { me: Me; go: (k: string) => void }) {
  const ws = !!me.tenant;   // a client workspace has no owner examples: start blank
  const pitch = useIsDemo();   // pitch demo: fictional examples; real owner: your own sent openers (names removed)
  const [demo, setDemo] = React.useState<DemoSet | null>(null);
  const [kind, setKind] = React.useState("auto");
  const [text, setText] = React.useState("");
  const [isDemo, setIsDemo] = React.useState(false);
  const [res, setRes] = React.useState<Result | null>(null);
  const [busy, setBusy] = React.useState(true);
  const revision = React.useRef(0);
  const edit = () => {
    revision.current += 1;
    setRes(null); setErr(undefined); setBusy(false);
  };
  const [err, setErr] = React.useState<unknown>();

  const check = React.useCallback(async (t: string, k: string, d: boolean) => {
    const id = ++revision.current;
    setBusy(true); setErr(undefined); setRes(null);
    try {
      const result = await api<Result>("/api/coaching", { text: t, kind: k, demo: d });
      if (revision.current === id) setRes(result);
    } catch (e) {
      if (revision.current === id) setErr(e);
    } finally {
      if (revision.current === id) setBusy(false);
    }
  }, []);
  // Rules only, same input -> same fixes: open on the first DEMO example so the page shows what it does.
  React.useEffect(() => {
    let active = true;
    const id = revision.current;
    api<DemoSet>("/api/coaching/demo").then((d) => {
      if (!active) return;
      setDemo(d);
      if (revision.current !== id || id !== 0) return;
      const e = !ws && d.examples?.[0];
      if (e) { setKind(e.kind); setText(e.text); setIsDemo(pitch); check(e.text, e.kind, pitch); }
      else setBusy(false);
    }, (e) => {
      if (active && revision.current === id) { setBusy(false); if (!ws) setErr(e); }
    });
    return () => { active = false; };
  }, [check, pitch, ws]);
  const load = (e: Example) => { setKind(e.kind); setText(e.text); setIsDemo(pitch); check(e.text, e.kind, pitch); };

  return (
    <>
      <PageHeader title="Coaching"
        subtitle="Paste one DM, follow-up, video pitch script, profile bio, caption or reminder. Each fix quotes your line, says what's wrong and how to fix it, based on the programme's training. Rules only: nothing is rewritten by AI, sent or posted." />
      <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
        <Card className="xl:sticky xl:top-6">
          <form onSubmit={(e) => { e.preventDefault(); check(text, kind, isDemo); }} className="grid gap-3">
            <label className="grid gap-1.5 text-[12px] font-medium text-muted-foreground">What is it?
              <select value={kind} onChange={(e) => { edit(); setKind(e.target.value); }} className="h-9 w-full min-w-0 rounded-[10px] bg-card px-2.5 text-[13px] font-normal text-foreground ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)]">
                <option value="auto">Work it out for me</option>
                {Object.entries(demo?.kinds ?? {}).map(([k, l]) => <option key={k} value={k}>{l}</option>)}
              </select>
            </label>
            <label className="grid gap-1.5 text-[12px] font-medium text-muted-foreground">Your draft
              <textarea value={text} onChange={(e) => { edit(); setText(e.target.value); setIsDemo(false); }} rows={9} placeholder="Paste it here"
                className="w-full resize-y rounded-[12px] bg-card px-3 py-2.5 text-[13.5px] font-normal leading-[1.6] text-foreground ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)]" />
            </label>
            <div className="flex flex-wrap items-center gap-2">
              <Button type="submit" variant="primary" size="sm" disabled={busy || text.trim().length < 10}>{busy ? "Checking…" : "Get fixes"}</Button>
              {isDemo && <Demo title={demo?.label} />}
            </div>
          </form>
          <div className="mt-5 border-t border-border pt-4">
            <p className="mb-2 flex items-center gap-2 text-[12px] font-medium">Examples <Demo /></p>
            <p className="mb-2.5 text-[12px] text-muted-foreground">{demo ? neutral(demo.label) : ""}</p>
            <div className="flex flex-wrap gap-1.5">
              {(demo?.examples ?? []).map((e) => (
                <button key={e.kind} type="button" onClick={() => load(e)}
                  className={cn("rounded-full px-2.5 py-1 text-[12px] ring-1 transition-colors", isDemo && kind === e.kind && text === e.text ? "bg-foreground text-background ring-foreground" : "text-muted-foreground ring-border hover:text-foreground")}>
                  {demo?.kinds[e.kind] ?? e.label}
                </button>
              ))}
            </div>
          </div>
        </Card>
        <div className="grid min-w-0 grid-cols-[minmax(0,1fr)] gap-4">
          {err !== undefined && <ErrorBox error={err} />}
          {!res ? (busy ? <Card aria-busy><Skeleton className="mb-3 h-8 w-40" /><Skeleton className="mb-2 h-20" /><Skeleton className="h-20" /></Card>
            : err === undefined ? <Empty title="Your fixes show here" hint="Paste a draft and press Get fixes." /> : null)
            : <ResultView r={res} demo={isDemo} busy={busy} />}
        </div>
      </div>
    </>
  );
}

function ResultView({ r, demo, busy }: { r: Result; demo: boolean; busy: boolean }) {
  const failing = r.rules.filter((x) => !x.pass);
  return (
    <div className={cn("grid grid-cols-[minmax(0,1fr)] gap-4 transition-opacity", busy && "opacity-60")}>
      <Card>
        <div className="flex flex-wrap items-start justify-between gap-3">
          <div>
            <p className="text-[12px] text-muted-foreground">{r.label}</p>
            <p className="mt-1 flex items-baseline gap-2"><span className={cn("text-[34px] leading-none font-semibold tabular-nums tracking-[-0.02em]", r.passed ? "text-ok" : "text-foreground")}>{r.score}</span><span className="text-[13px] text-muted-foreground">/100 · pass mark {r.pass_bar}</span></p>
          </div>
          <div className="flex items-center gap-1.5">{demo && <Demo />}<Badge tone={r.passed ? "ok" : "warn"}>{r.passed ? "Good to go" : `${r.line_fixes.length} fix${r.line_fixes.length === 1 ? "" : "es"} on ${r.lines_flagged} line${r.lines_flagged === 1 ? "" : "s"}`}</Badge></div>
        </div>
        {r.blocked ? <p className="mt-3 text-[13px] font-medium text-bad">{neutral(r.blocked)}</p> : null}
        <p className="mt-3 text-[12px] text-muted-foreground">Copy rules applied: {neutral(r.guardrail_mode)}.</p>
      </Card>

      {r.line_fixes.length ? (
        <LineFixes fixes={r.line_fixes} />
      ) : <Card><Empty title="Nothing to fix" hint="Every line passes the rules for this kind of draft." /></Card>}

      <Card>
        <CardHeader title="Whole-draft checklist" subtitle={`${r.rules.length - failing.length} of ${r.rules.length} pass`} />
        <ul className="grid gap-2">
          {[...failing, ...r.rules.filter((x) => x.pass)].map((x) => (
            <li key={x.key} className="grid grid-cols-[18px_minmax(0,1fr)_auto] gap-x-2 text-[13px]">
              {x.pass ? <Check aria-label="passes" className="mt-0.5 size-4 text-ok" /> : <X aria-label="fails" className="mt-0.5 size-4 text-bad" />}
              <div className="min-w-0">
                <p className={x.pass ? "text-muted-foreground" : ""}>{neutral(x.label)}</p>
                {!x.pass && x.fix && <p className="text-[12px] text-muted-foreground">{neutral(x.fix)}</p>}
              </div>
              <span className="text-[11.5px] text-muted-foreground tabular-nums">{x.weight} pts</span>
            </li>
          ))}
        </ul>
        {r.excluded?.length ? <details className="mt-4 text-[12px] text-muted-foreground"><summary className="cursor-pointer select-none">{r.excluded.length} passage{r.excluded.length > 1 ? "s" : ""} set aside</summary><p className="mt-1">{r.excluded[0].note.replace(/^Not used:\s*/i, "")}</p></details> : null}
        <p className="mt-4 text-[12px] text-muted-foreground">Rule-based check: no AI used, 0 credits. Fixes are rule-based instructions with short examples.</p>
      </Card>
    </div>
  );
}

export function LineFixes({ fixes, unit = "issue" }: { fixes: Fix[]; unit?: string }) {
  return (
        <ol className="grid grid-cols-[minmax(0,1fr)] gap-3">
          {groupByLine(fixes).map((g) => (
            <li key={g.key}>
              <Card className="p-4">
                <div className="mb-2 flex flex-wrap items-center gap-1.5">
                  <Badge>{g.gap ? "Missing" : `Line ${g.line}`}</Badge>
                  <span className="text-[12px] text-muted-foreground">{g.items.length} {unit}{g.items.length === 1 ? "" : "s"}</span>
                  {g.items.some((f) => f.blocking) && <Badge tone="bad">Blocked by the copy rules</Badge>}
                </div>
                {g.quote && <blockquote className="mb-3 border-l-2 border-border pl-3 text-[13.5px] leading-[1.55]"><Highlight text={g.quote} matches={g.items.map((f) => f.match ?? "")} /></blockquote>}
                <ol className="grid grid-cols-[minmax(0,1fr)] gap-3">
                  {g.items.map((f, k) => (
                    <li key={k} className={cn("grid grid-cols-[minmax(0,1fr)] gap-1.5 text-[13px] leading-[1.55]", k > 0 && "border-t border-border pt-3")}>
                      <p className="flex flex-wrap items-baseline gap-1.5"><span className="font-medium">{neutral(f.issue)}</span>{f.blocking && <Badge tone="bad">Blocks</Badge>}</p>
                      <p><span className="text-[12px] font-medium text-muted-foreground">Fix: </span>{neutral(f.fix)}</p>
                      <SourceList items={f.cites} className="mt-1" />
                    </li>
                  ))}
                </ol>
              </Card>
            </li>
          ))}
        </ol>
  );
}

function groupByLine(fixes: Fix[]) {
  const out: { key: string; line: number; gap: boolean; quote: string | null; items: Fix[] }[] = [];
  for (const f of fixes) {
    const key = f.gap ? `gap-${f.line}` : `line-${f.line}`;
    const g = out.find((x) => x.key === key);
    if (g) g.items.push(f); else out.push({ key, line: f.line, gap: !!f.gap, quote: f.quote, items: [f] });
  }
  for (const g of out) g.items.sort((a, b) => Number(!!b.blocking) - Number(!!a.blocking));
  return out;
}

function Highlight({ text, matches }: { text: string; matches: string[] }) {
  const low = text.toLowerCase(); const spans: [number, number][] = [];
  for (const m of matches) {
    if (!m || m.length >= text.length) continue;
    const at = low.indexOf(m.toLowerCase());
    if (at >= 0 && !spans.some(([a, b]) => at < b && at + m.length > a)) spans.push([at, at + m.length]);
  }
  spans.sort((a, b) => a[0] - b[0]);
  const parts: React.ReactNode[] = []; let i = 0;
  spans.forEach(([a, b], k) => {
    parts.push(neutral(text.slice(i, a)));
    parts.push(<mark key={k} className="rounded-[3px] bg-[color-mix(in_oklab,var(--warn)_16%,transparent)] px-0.5 text-foreground">{text.slice(a, b)}</mark>);
    i = b;
  });
  parts.push(neutral(text.slice(i)));
  return <>“{parts}”</>;
}
