import * as React from "react";
import { Check, Info, X } from "lucide-react";
import { api, type Me } from "@/lib/api";
import { neutral } from "@/lib/scrub";
import { cn } from "@/lib/utils";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useIsDemo, useStaffSources } from "@/components/ui";
import { SourceList, type Source } from "@/components/sources";
import { LineFixes, type Fix } from "@/views/Coaching";

interface Rule { key: string; label: string; weight: number; pass: boolean; source: Source | null; fix?: string }
interface Block { label: string; match: string; group?: string; blocking: boolean }
interface Result {
  kind: string; label: string; score: number; pass_bar: number; passed: boolean; status: string; rules: Rule[]; blocking: Block[]; review?: Block[];
  line_fixes: Fix[] | null; rewrites: { cap: number; used: number; active: boolean; token_budget: number; stopped: string | null };
  counts?: { pass: number; fail: number; total: number; line_notes: number }; ai?: { on: boolean; used: boolean };
}
const KINDS: [string, string][] = [["auto", "Auto-detect"], ["dm_opener", "Outbound DM / first message"], ["follow_up", "Follow-up message"], ["cold_video_pitch", "Cold video pitch script"],
  ["vsl_script", "VSL script"], ["show_up_sequence", "Show-up / reminder sequence"], ["generic", "Other client-facing copy"]];
const DEMO_TEXT = "Hi Sam (DEMO), just following up on my last message. Are you still interested? I have 15 min free tomorrow if you want to jump on a quick call.";

export default function Critique(_: { me: Me; go: (k: string) => void }) {
  const pitch = useIsDemo();
  const [kind, setKind] = React.useState(pitch ? "follow_up" : "dm_opener");
  const [text, setText] = React.useState(pitch ? DEMO_TEXT : "");
  const [mine, setMine] = React.useState<{ label: string; text: string }[]>([]);
  const [res, setRes] = React.useState<Result | null>(null);
  const [busy, setBusy] = React.useState(true);
  const revision = React.useRef(0);
  const edit = () => {
    revision.current += 1;
    setRes(null); setErr(undefined); setBusy(false);
  };
  const [err, setErr] = React.useState<unknown>();
  const check = React.useCallback(async (t: string, k: string) => {
    const id = ++revision.current;
    setBusy(true); setErr(undefined); setRes(null);
    try {
      const result = await api<Result>("/api/critique", { text: t, kind: k });
      if (revision.current === id) setRes(result);
    } catch (e) {
      if (revision.current === id) setErr(e);
    } finally {
      if (revision.current === id) setBusy(false);
    }
  }, []);
  React.useEffect(() => {
    if (pitch) { check(DEMO_TEXT, "follow_up"); return; }
    let active = true;
    api<{ examples: { label: string; text: string }[] }>("/api/prefill/coaching").then((p) => {
      if (!active) return;
      setMine(p.examples ?? []);
      if (revision.current !== 0) return;
      const e = p.examples?.[0];
      if (e) { setText(e.text); setKind("dm_opener"); check(e.text, "dm_opener"); }
      else setBusy(false);
    }).catch(() => { if (active && revision.current === 0) setBusy(false); });
    return () => { active = false; };
  }, [check, pitch]);
  const isDemo = pitch && text === DEMO_TEXT;
  const showSources = useStaffSources();
  return (
    <>
      <PageHeader title="Self-critique" subtitle={showSources
        ? "Checks a draft against the rules from your signed SOPs plus the copy guardrails. Fails go to a person. Rules only: free, and nothing is rewritten by AI."
        : "Checks a draft against your copy rules. Fails go to a person. Rules only: free, and nothing is rewritten by AI."} />
      <div className="grid gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,7fr)]">
        <Card className="self-start">
          <form onSubmit={(e) => { e.preventDefault(); check(text, kind); }}>
            <label className="text-[12px] font-medium text-muted-foreground" htmlFor="ck">Draft type</label>
            <select id="ck" value={kind} onChange={(e) => { edit(); setKind(e.target.value); }} className="mt-1 mb-3 h-9 w-full rounded-[10px] bg-card px-2.5 text-[13px] ring-1 ring-border">
              {KINDS.map(([k, l]) => <option key={k} value={k}>{l}</option>)}
            </select>
            <label className="text-[12px] font-medium text-muted-foreground" htmlFor="ct">Draft</label>
            <textarea id="ct" value={text} onChange={(e) => { edit(); setText(e.target.value); }} className="mt-1 min-h-[160px] w-full rounded-[12px] bg-card p-3 text-[13.5px] leading-[1.55] ring-1 ring-border outline-none focus-visible:ring-2 focus-visible:ring-ring" />
            <div className="mt-3 flex flex-wrap items-center gap-2">
              <Button type="submit" variant="primary" disabled={busy || text.trim().length < 10}>{busy ? "Checking…" : "Check"}</Button>
              {pitch && !isDemo && <button type="button" className="text-[12.5px] text-muted-foreground underline underline-offset-2" onClick={() => { setText(DEMO_TEXT); setKind("follow_up"); check(DEMO_TEXT, "follow_up"); }}>Load the demo draft</button>}
              {isDemo && <Demo title="Fictional draft written to show common mistakes" />}
              {!pitch && mine.slice(0, 4).map((e, i) => <button key={i} type="button" className="text-[12px] text-muted-foreground underline underline-offset-2" onClick={() => { setText(e.text); setKind("dm_opener"); check(e.text, "dm_opener"); }}>{e.label.slice(0, 48)}</button>)}
            </div>
          </form>
          <p className="mt-3 text-[12px] text-muted-foreground">Rules only: the same draft always gets the same score. No credits are used. Nothing is rewritten by AI, sent or posted.</p>
        </Card>
        <div className="grid min-w-0 gap-4">
          {err !== undefined && <ErrorBox error={err} />}
          {!res ? (busy ? <Card aria-busy={busy}><p role="status" className="mb-3 text-[13px] text-muted-foreground">Checking…</p><Skeleton className="mb-3 h-8 w-40" /><Skeleton className="h-28" /></Card>
            : <Empty title="Your score shows here" hint="Paste a draft and press Check." />) : (
            <div className={cn("grid gap-4 transition-opacity", busy && "opacity-60")}>
              <Card>
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div>
                    <p className="text-[12px] text-muted-foreground">{neutral(res.label)}</p>
                    <p className="mt-1 flex items-baseline gap-2"><span className={cn("text-[34px] leading-none font-semibold tabular-nums tracking-[-0.02em]", res.passed && "text-ok")}>{res.score}</span><span className="text-[13px] text-muted-foreground">/100 · pass mark {res.pass_bar}</span></p>
                  </div>
                  <div className="flex items-center gap-1.5">{isDemo && <Demo />}<Badge tone={res.status === "pass" ? "ok" : "warn"}>{res.status === "pass" ? "Passes your standards" : "Goes to a person"}</Badge></div>
                </div>
                {res.status !== "pass" && <p className="mt-3 text-[12.5px] text-muted-foreground">{res.blocking.length ? "A copy rule blocks it. " : res.review?.length ? "A deadline or capacity line needs a person to confirm it's real. " : ""}{res.rewrites.stopped ? `Rewrites: ${neutral(res.rewrites.stopped)}.` : ""}</p>}
                {res.blocking.length ? (
                  <ul className="mt-3 grid gap-1">{res.blocking.map((b, i) => <li key={i} className="text-[13px]"><span className="font-medium text-bad">{neutral(b.label)}</span>{b.match ? <span className="text-muted-foreground"> · “{neutral(b.match)}”</span> : null}</li>)}</ul>
                ) : null}
              </Card>
              {res.line_fixes?.length ? <Card><CardHeader title="Line notes" subtitle={`${res.line_fixes.length} note${res.line_fixes.length === 1 ? "" : "s"} on specific lines, separate from the rules below`} /><LineFixes fixes={res.line_fixes} unit="note" /></Card> : null}
              <Card>
                <CardHeader title="Rules" subtitle={ruleCount(res)} />
                <ul className="grid gap-3">
                  {res.rules.map((r) => (
                    <li key={r.key} className="grid grid-cols-[18px_minmax(0,1fr)_auto] gap-x-2 border-t border-border pt-3 text-[13px] first:border-0 first:pt-0">
                      {r.weight === 0 ? <Info className="mt-0.5 h-4 w-4 text-muted-foreground" aria-label="Info" /> : r.pass ? <Check className="mt-0.5 h-4 w-4 text-ok" aria-label="Pass" /> : <X className="mt-0.5 h-4 w-4 text-bad" aria-label="Fail" />}
                      <div className="min-w-0">
                        <p className="font-medium">{neutral(r.label)}</p>
                        {r.fix && !r.pass ? <p className="mt-0.5 text-muted-foreground">Fix: {neutral(r.fix)}</p> : null}
                        {r.source ? <SourceList items={[r.source]} compact className="mt-1" /> : null}
                      </div>
                      <span className="text-[12px] tabular-nums text-muted-foreground">{r.weight} pts</span>
                    </li>
                  ))}
                </ul>
                <p className="mt-4 text-[12px] text-muted-foreground">{res.rewrites.active ? `AI rewrites: ${res.rewrites.used} of ${res.rewrites.cap} used` : "AI rewrites: not part of this check (rules only, no credits)"}{res.ai ? ` · AI answers elsewhere in your workspace: ${res.ai.on ? "on" : "paused"}` : ""}</p>
              </Card>
            </div>
          )}
        </div>
      </div>
    </>
  );
}

/** G32: "N of M pass" and "K to fix" come from the one rules list, so they can never disagree. */
function ruleCount(r: Result): string {
  const pass = r.counts?.pass ?? r.rules.filter((x) => x.pass).length, total = r.counts?.total ?? r.rules.length;
  return `${pass} of ${total} pass · ${total - pass} to fix`;
}
