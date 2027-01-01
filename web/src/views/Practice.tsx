/* B9: objection and script practice for every member, on their own data only (operator_ai/member_practice.py, /api/practice/*).
   Role-play runs in the member's own AI chat thread (the same chat path and price as any chat message; agent_roleplay keeps the AI in
   the prospect's role). Drills, feedback on your own copy, rehearsal scoring and opener checks are rules only: no AI, no credits. */
import * as React from "react";
import { ClientScope, useClientScope } from "@/components/ClientScope";
import { api, newClientId, type Me } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { creditsChanged } from "@/lib/credits";
import { count, n } from "@/lib/format";
import { cn } from "@/lib/utils";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, Stat, useAsync } from "@/components/ui";
import { Field, Input, Tabs, TextArea } from "@/components/form";
import { Md } from "@/components/agent";

const A = `${ASK_API}/agent`;
type Tab = "roleplay" | "drills" | "feedback" | "rehearsal" | "openers";
const TABS: [Tab, string][] = [["roleplay", "Role-play"], ["drills", "Objection drills"], ["feedback", "Feedback on your copy"], ["rehearsal", "Rehearsal"], ["openers", "Your openers"]];

function useAction<T>() {
  const [res, setRes] = React.useState<T | null>(null); const [err, setErr] = React.useState<unknown>(); const [busy, setBusy] = React.useState(false);
  const run = async (f: () => Promise<T>) => { setErr(undefined); setBusy(true); try { setRes(await f()); } catch (e) { setErr(e); } finally { setBusy(false); } };
  return { res, err, busy, run };
}

export default function Practice({ me }: { me: Me; go: (k: string) => void }) {
  const [tab, setTab] = React.useState<Tab>(() => {
    const want = new URLSearchParams(location.hash.split("?")[1] ?? "").get("tab");
    return (TABS.find(([k]) => k === want)?.[0] ?? "roleplay") as Tab;
  });
  const scope = useClientScope();
  void me;
  return (
    <>
      <PageHeader eyebrow="Private to you" title="Practice calls" subtitle="Practise your objections and scripts on your own offer. Role-play uses the AI in your own chat; drills, feedback, rehearsal and opener checks are free rules-based checks. Nothing here is sent to anyone." actions={<Demo />} />
      <Tabs className="mb-6 max-w-full" value={tab} onChange={setTab} items={TABS} />
      {tab === "roleplay" && <><ClientScope {...scope} /><Roleplay key={scope.client} client={scope.client} /></>}
      {tab === "drills" && <Drills />}
      {tab === "feedback" && <Feedback />}
      {tab === "rehearsal" && <Rehearsal />}
      {tab === "openers" && <Openers />}
    </>
  );
}

// ------------------------------------------------------------------------------------------------ role-play
interface Obj { text: string; source: string; start: string }
interface RP { offer: string; who: string; price: string; objections: Obj[]; missing: string[]; note: string | null; rules: string[]; how: string }
interface Msg { id: number; role: "user" | "assistant"; text: string; meta: { status?: string } }

function Roleplay({ client }: { client: string }) {
  const d = useAsync(() => api<RP>("/api/practice/roleplay?for_client=" + encodeURIComponent(client)), [client]);
  const [pick, setPick] = React.useState(0);
  const [tid, setTid] = React.useState<number | null>(null);
  const [msgs, setMsgs] = React.useState<Msg[]>([]);
  const [line, setLine] = React.useState("");
  const [active, setActive] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<unknown>();
  const timer = React.useRef<number | undefined>(undefined);
  React.useEffect(() => () => window.clearInterval(timer.current), []);

  const follow = (t: number, mid: number) => {
    window.clearInterval(timer.current);
    timer.current = window.setInterval(async () => {
      try {
        const m = await api<Msg>(`${A}/threads/${t}/messages/${mid}`);
        setMsgs((ms) => (ms.some((x) => x.id === mid) ? ms.map((x) => (x.id === mid ? m : x)) : [...ms, m]));
        if (m.meta?.status !== "running") { window.clearInterval(timer.current); setBusy(false); creditsChanged(); }
      } catch { /* keep polling quietly; the turn keeps running on the server */ }
    }, 900);
  };
  const start = async () => {
    const o = d.data?.objections[pick]; if (!o) return;
    setErr(undefined); setBusy(true); setMsgs([{ id: -1, role: "user", text: o.start, meta: {} }]); setActive(o.text);
    try {
      const r = await api<{ id: number; message_id: number }>(`${A}/threads`, { text: o.start, for_client: client || null, client_id: newClientId() });
      setTid(r.id); follow(r.id, r.message_id);
    } catch (e) { setErr(e); setBusy(false); }
  };
  const say = async (text: string) => {
    if (!tid || !text.trim()) return;
    setErr(undefined); setBusy(true);
    setMsgs((ms) => [...ms, { id: -Date.now(), role: "user", text, meta: {} }]);
    try {
      const r = await api<{ message_id: number }>(`${A}/threads/${tid}/messages`, { text, client_id: newClientId() });
      setLine(""); follow(tid, r.message_id);
    } catch (e) { setErr(e); setBusy(false); }
  };

  if (d.error) return <ErrorBox error={d.error} />;
  if (!d.data) return <div role="status">Loading practice calls…<Skeleton className="h-64" /></div>;
  const o = d.data.objections[pick];
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,4fr)_minmax(0,7fr)]">
      <Card>
        <CardHeader title="Pick an objection" subtitle={d.data.offer ? `Your offer: ${d.data.offer}${d.data.price ? ` (${d.data.price})` : ""}${d.data.who ? `, for ${d.data.who}` : ""}` : "Choose an objection to practise your response."} />
        {d.data.note && <p className="mb-3 text-[12.5px] text-muted-foreground">{d.data.note}</p>}
        <ul className="grid gap-1.5">
          {d.data.objections.map((x, i) => (
            <li key={i}>
              <button type="button" onClick={() => setPick(i)} aria-pressed={i === pick} disabled={busy}
                className={cn("w-full rounded-[10px] px-3 py-2 text-left text-[13px] ring-1 ring-border", i === pick ? "bg-[var(--color-bg-secondary)] font-medium" : "bg-card")}>
                "{x.text}"<span className="block text-[11.5px] font-normal text-muted-foreground">{x.source === "objection library (course)" ? "objection practice library" : x.source}</span>
              </button>
            </li>
          ))}
        </ul>
        <div className="mt-3"><Button variant="primary" onClick={start} disabled={busy || !o}>{tid ? "Start again with this one" : "Start the role-play"}</Button></div>
        <ul className="mt-4 grid list-disc gap-0.5 pl-5 text-[12.5px] text-muted-foreground">{d.data.rules.map((r) => <li key={r}>{r}</li>)}</ul>
        <p className="mt-3 text-[12px] text-muted-foreground">{d.data.how}</p>
      </Card>
      <Card>
        <CardHeader title="The call" subtitle="The prospect is played by the AI. Type your reply as you'd say it. Type or tap 'Score me' when you want feedback." />
        {!tid ? <Empty title="No role-play running" hint="Pick an objection and start. It also shows in your chats, so you can carry on there." /> : (
          <div className="grid gap-3">
            <ol className="grid gap-2" aria-live="polite">
              {msgs.map((m, i) => (
                <li key={m.id} className={cn("rounded-[12px] p-3 text-[13.5px]", m.role === "user" ? "bg-[var(--color-bg-secondary)]" : "ring-1 ring-border")}>
                  <p className="mb-1 text-[11.5px] font-medium text-muted-foreground">{m.role === "user" ? (i === 0 ? "Set-up" : "You") : "Prospect (played by the AI)"}</p>
                  {m.role === "user" && i === 0 ? <p className="text-muted-foreground">Objection: "{active}"</p>
                    : m.text ? <Md text={m.text} /> : <p className="text-muted-foreground">{m.meta?.status === "running" ? "Thinking…" : "No reply."}</p>}
                </li>
              ))}
            </ol>
            <form className="grid gap-2" onSubmit={(e) => { e.preventDefault(); say(line); }}>
              <TextArea rows={3} value={line} onChange={(e) => setLine(e.target.value)} aria-label="Your reply" placeholder="Your reply to the prospect" />
              <div className="flex flex-wrap gap-2">
                <Button type="submit" variant="primary" size="sm" disabled={busy || !line.trim()}>{busy ? "Waiting…" : "Send"}</Button>
                <Button type="button" size="sm" disabled={busy || msgs.length < 2} onClick={() => say("score me")}>Score me</Button>
              </div>
            </form>
          </div>
        )}
        {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
      </Card>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ drills
interface DCard { id: number; objection: string; prompt: string; answer_rules: string[]; source: string }
function Drills() {
  const d = useAsync(() => api<{ due: DCard[]; total: number; mastered: number; scoring: string; mastery_rule: string }>("/api/practice/drills"), []);
  const [ans, setAns] = React.useState(""); const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState<unknown>();
  if (d.error) return <ErrorBox error={d.error} />; if (!d.data) return <div role="status">Loading practice calls…<Skeleton className="h-48" /></div>;
  const c = d.data.due[0];
  const grade = async (gr: string) => {
    setErr(undefined);
    try {
      const r = await api<{ next_in_days: number; guard: { blocked: boolean } | null; rubric?: { score: number; max: number; next: string } }>(`/api/practice/drills/${c.id}`, { grade: gr, answer: ans });
      setMsg((r.guard?.blocked ? "Your line broke a rule (a price, a promise or a claim), so this card comes back today." : `Next time in ${count(r.next_in_days, "day")}.`) + (r.rubric ? ` Sales-call score ${r.rubric.score}/${r.rubric.max}. Next: ${r.rubric.next}` : ""));
      setAns(""); d.reload?.();
    } catch (e) { setErr(e); }
  };
  return (
    <Card>
      <CardHeader title={`${n(d.data.due.length)} due · ${n(d.data.mastered)} of ${n(d.data.total)} mastered`} subtitle={d.data.scoring} />
      {!c ? <Empty title="Nothing due" hint="Come back tomorrow. Cards from your own reviewed calls join your deck automatically." /> : (
        <div className="grid gap-3">
          <p className="text-[12px] text-muted-foreground">{c.source === "objection library (course)" ? "objection practice library" : c.source} · {c.objection}</p>
          <p className="text-[15px] font-medium">{c.prompt}</p>
          <TextArea rows={3} value={ans} onChange={(e) => setAns(e.target.value)} aria-label="Your line (optional)" placeholder="Say it out loud, then type your line (optional)" />
          <ul className="grid gap-0.5 text-[12.5px] text-muted-foreground">{c.answer_rules.map((r) => <li key={r}>{r}</li>)}</ul>
          <div className="flex gap-2">{[["again", "Again"], ["good", "Good"], ["easy", "Easy"]].map(([k, l]) => <Button key={k} size="sm" variant={k === "good" ? "primary" : "default"} onClick={() => grade(k)}>{l}</Button>)}</div>
        </div>)}
      {msg && <p role="status" className="mt-3 text-[12.5px] text-ok">{msg}</p>}
      {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
      <p className="mt-3 text-[12px] text-muted-foreground">{d.data.mastery_rule}</p>
    </Card>
  );
}

// ------------------------------------------------------------------------------------------------ feedback (roast of your own copy)
interface RoastOut { title: string; version: number; score: number; issues: { rule: string; label: string; quote: string; weight: number }[]; top_fix: string | null; delta: { score_change: number; fixed: string[]; new: string[]; from_version: number } | null; history: { version: number; score: number }[]; words: number }
function Feedback() {
  const docs = useAsync(() => api<{ history: { title: string; v: number }[]; note: string }>("/api/practice/roast/docs"), []);
  const [title, setTitle] = React.useState(""); const [text, setText] = React.useState("");
  const a = useAction<RoastOut>();
  const go = () => a.run(async () => { const r = await api<RoastOut>("/api/practice/roast", { text, title: title || "Untitled" }); docs.reload?.(); return r; });
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <Card>
        <CardHeader title="Your copy" subtitle="Paste a sales page, script or email of your own. Same title = next version, so you can see what your fix changed." />
        <div className="grid gap-3">
          <Field label="Title"><Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Sales call script v1" /></Field>
          <Field label="Text"><TextArea rows={10} value={text} onChange={(e) => setText(e.target.value)} /></Field>
          <div><Button variant="primary" size="sm" onClick={go} disabled={a.busy || text.trim().length < 40}>{a.busy ? "Checking…" : "Check it"}</Button></div>
          {a.err !== undefined && <ErrorBox error={a.err} />}
          {!!docs.data?.history.length && <p className="text-[12px] text-muted-foreground">Your documents: {docs.data.history.map((h) => `${h.title} (v${h.v})`).join(", ")}</p>}
        </div>
      </Card>
      {!a.res ? <Card><Empty title="Nothing checked yet" hint="Every issue names the rule it breaks; the score only moves when you change the text." /></Card> : (
        <Card>
          <CardHeader title={`${a.res.title} · v${a.res.version}`} subtitle={`${n(a.res.words)} words${a.res.top_fix ? ` · fix first: ${a.res.top_fix}` : ""}`} actions={<Badge tone={a.res.score >= 80 ? "ok" : a.res.score >= 50 ? "warn" : "bad"}>{a.res.score}/100</Badge>} />
          {a.res.delta && <p className="mb-3 text-[12.5px]">{a.res.delta.score_change >= 0 ? "+" : ""}{a.res.delta.score_change} since v{a.res.delta.from_version}{a.res.delta.fixed.length ? ` · fixed: ${a.res.delta.fixed.join(", ")}` : ""}{a.res.delta.new.length ? ` · new: ${a.res.delta.new.join(", ")}` : ""}</p>}
          {!a.res.issues.length ? <p className="text-[13px] text-ok">No rule broken.</p> : <ul className="grid gap-2">{a.res.issues.map((i, k) => (
            <li key={k} className="border-l-2 border-[var(--warn)] pl-2.5 text-[13px]"><span className="font-medium">{i.label}</span>{i.quote && <span className="block text-[12px] text-muted-foreground">"{i.quote}"</span>}</li>))}</ul>}
          <p className="mt-3 text-[12px] text-muted-foreground">The score is a rules check on your text (0-100), not a prediction of results.</p>
        </Card>)}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ rehearsal (typed transcript)
interface Reh { title: string; words: number; minutes: number; wpm: number | null; pace: string; filler_rate_pct: number; checks: { key: string; label: string; pass: boolean }[]; score: number; history: { id: number; title: string; score: number }[] }
function Rehearsal() {
  const [title, setTitle] = React.useState(""); const [text, setText] = React.useState(""); const [mins, setMins] = React.useState("");
  const a = useAction<Reh>();
  const go = () => a.run(() => api<Reh>("/api/practice/rehearsal", { title, transcript: text, minutes: mins ? Number(mins) : undefined }));
  return (
    <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,5fr)_minmax(0,6fr)]">
      <Card>
        <CardHeader title="Rehearsal" subtitle="Paste the transcript of a run-through of your call or presentation (60+ words). Pace, filler words and structure are counted." />
        <div className="grid gap-3">
          <Field label="Title"><Input value={title} onChange={(e) => setTitle(e.target.value)} placeholder="e.g. Discovery call run-through" /></Field>
          <Field label="Transcript"><TextArea rows={8} value={text} onChange={(e) => setText(e.target.value)} /></Field>
          <Field label="Length in minutes (for pace)"><Input inputMode="decimal" value={mins} onChange={(e) => setMins(e.target.value)} /></Field>
          <div><Button variant="primary" size="sm" onClick={go} disabled={a.busy || text.split(/\s+/).length < 60}>{a.busy ? "Scoring…" : "Score it"}</Button></div>
          {a.err !== undefined && <ErrorBox error={a.err} />}
        </div>
      </Card>
      {!a.res ? <Card><Empty title="No rehearsal scored yet" hint="Checks the structure: the promise, who it's for, your story, the framework, asking permission, the offer, one clear next step and questions." /></Card> : (
        <Card>
          <CardHeader title={a.res.title} subtitle={`${n(a.res.words)} words · ${a.res.minutes} min`} actions={<Badge tone={a.res.score >= 75 ? "ok" : "warn"}>{a.res.score}/100</Badge>} />
          <div className="mb-3 grid grid-cols-2 gap-3"><Stat label={`Pace: ${a.res.pace}`} value={a.res.wpm ? `${a.res.wpm} wpm` : "–"} /><Stat label="Filler words per 100" value={a.res.filler_rate_pct} /></div>
          <ul className="grid gap-1 text-[13px]">{a.res.checks.map((c) => <li key={c.key} className="flex items-center gap-2"><Badge tone={c.pass ? "ok" : "warn"}>{c.pass ? "Yes" : "Missing"}</Badge>{c.label}</li>)}</ul>
          {a.res.history.length > 1 && <p className="mt-3 text-[12px] text-muted-foreground">Your recent scores: {a.res.history.slice(0, 5).map((h) => `${h.score}`).join(", ")}</p>}
        </Card>)}
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ openers
function Openers() {
  const d = useAsync(() => api<{ openers: { id: number; line: string; status: string; flags: string[] }[]; rules: string[]; note: string }>("/api/practice/openers"), []);
  if (d.error) return <ErrorBox error={d.error} />; if (!d.data) return <div role="status">Loading practice calls…<Skeleton className="h-48" /></div>;
  return (
    <Card>
      <CardHeader title="Your openers, checked" subtitle={d.data.note} />
      <ul className="mb-3 grid list-disc gap-0.5 pl-5 text-[12.5px] text-muted-foreground">{d.data.rules.map((r) => <li key={r}>{r}</li>)}</ul>
      {!d.data.openers.length ? <Empty title="No openers yet" hint="Ask the AI chat for cold DM openers. they show here with any rule they break." /> : (
        <ul className="grid gap-2">{d.data.openers.map((o) => (
          <li key={o.id} className="rounded-[10px] p-2.5 text-[13px] ring-1 ring-border">{o.line || "(empty)"}
            <span className="mt-1 flex flex-wrap gap-1">{o.flags.length ? o.flags.map((f) => <Badge key={f} tone="warn">{f}</Badge>) : <Badge tone="ok">No rule broken</Badge>}</span>
          </li>))}</ul>)}
    </Card>
  );
}
