/* Buyer workspace: guided setup (business → voice → knowledge → integrations → team). Each step saves on its own; any can be skipped. */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Badge, Button, Demo, Card, CardHeader, ErrorBox, PageHeader, PageLoading, useAsync } from "@/components/ui";
import { Field, Input, Select, TextArea } from "@/components/form";
import { InviteForm, KnowledgeAdd } from "@/components/buyer";
import { canOpenSetupWizard, openSetupWizard } from "@/components/Welcome";
import { example } from "@/lib/currency";

interface CField { id: string; label: string; secret: boolean; required: boolean; set: boolean }
interface Integ { id: string; label: string; mode: string; ready: boolean; how: string; fields: CField[]; tested: boolean; note: string }
interface SetupState {
  steps: { key: string; done: boolean }[]; finished: boolean; sample: boolean;
  business: Record<string, string>; voice: Record<string, string>; voice_rules: string[];
  knowledge_docs: number; team_members: number; integrations: Integ[]; ai: { budget: number; note: string };
}
const LABEL: Record<string, string> = { business: "Your business", voice: "Assistant voice", knowledge: "Your knowledge", integrations: "Integrations", team: "Team and students" };

export default function Setup({ me, go }: { me: Me; go: (k: string) => void }) {
  const s = useAsync(() => api<SetupState>("/api/tenant/setup"), []);
  const [step, setStep] = React.useState<string | null>(null);
  const [err, setErr] = React.useState<unknown>();
  if (s.error) return <ErrorBox error={s.error} />;
  if (!s.data) return <PageLoading title="Get started" rows={3} />;   // G33: the title paints at once
  const d = s.data; const ro = d.sample;
  const cur = step ?? (d.steps.find((x) => !x.done)?.key ?? "team");
  const idx = d.steps.findIndex((x) => x.key === cur);
  const save = async (key: string, data?: unknown) => {
    setErr(undefined);
    try { await api("/api/tenant/setup", { step: key, data }); await s.reload(); const nxt = d.steps[d.steps.findIndex((x) => x.key === key) + 1]; setStep(nxt ? nxt.key : key); }
    catch (e) { setErr(e); }
  };
  const finish = async () => { setErr(undefined); try { await api("/api/tenant/setup", { step: "done" }); go("command"); } catch (e) { setErr(e); } };
  const doneN = d.steps.filter((x) => x.done).length;
  return (
    <div className="grid gap-6">
      <PageHeader eyebrow="Workspace" title="Get started" subtitle={d.finished
        ? (doneN === d.steps.length ? "All steps done. Change anything here any time." : `Setup's finished. ${doneN} of ${d.steps.length} steps filled in; the rest are optional, add them any time.`)
        : `${doneN} of ${d.steps.length} steps done. Each step saves on its own and you can come back any time.`}
        actions={<><Demo title="Sample workspace: example data" />{canOpenSetupWizard(me) && !ro && <Button data-testid="open-setup-wizard" onClick={openSetupWizard} aria-label="Open the setup wizard">Open the setup wizard</Button>}{d.finished ? <Badge tone="ok">Setup finished</Badge> : <Button variant="primary" onClick={finish} disabled={ro} aria-label={`Finish setup (${doneN} of ${d.steps.length} steps done)`}>Finish setup</Button>}</>} />
      {ro && <p role="note" className="text-[13px] text-muted-foreground">This is the shared sample workspace, so setup is read-only. Create your own workspace to edit it.</p>}
      <ol className="grid gap-2 sm:grid-cols-5" aria-label="Setup steps">{d.steps.map((x, i) => (
        <li key={x.key}><button type="button" onClick={() => setStep(x.key)} aria-current={x.key === cur ? "step" : undefined}
          aria-label={`Step ${i + 1} of ${d.steps.length}: ${LABEL[x.key]}${x.done ? ", done" : d.finished ? ", optional" : ", not done yet"}`}
          className={`w-full rounded-[12px] px-3 py-2.5 text-left ring-1 ${x.key === cur ? "ring-2 ring-ring" : "ring-border"}`}>
          <span className="block text-[11.5px] text-muted-foreground">Step {i + 1}</span>
          <span className="flex items-center justify-between gap-2 text-[13px] font-medium">{LABEL[x.key]}{x.done ? <Badge tone="ok">Done</Badge> : d.finished ? <Badge>Optional</Badge> : null}</span>
        </button></li>))}</ol>
      <p className="text-[13px] text-muted-foreground">Spending limits (ad cap, credits cap, standing approval) live in <button type="button" className="underline underline-offset-2 hover:text-foreground" onClick={() => go("settings/autonomy")}>Settings → Autonomy</button>. Until you set them, every action waits for your approval.</p>
      <p className="text-[13px] text-muted-foreground">No mailbox to connect? Approved emails can go out on your behalf once you verify your reply-to address in <button type="button" className="underline underline-offset-2 hover:text-foreground" onClick={() => go("settings/sending")}>Settings → Sending</button>. Optional.</p>
      {err !== undefined && <ErrorBox error={err} />}
      {cur === "business" && <Business d={d} ro={ro} onSave={(b) => save("business", b)} />}
      {cur === "voice" && <Voice d={d} ro={ro} onSave={(v) => save("voice", v)} reload={s.reload} />}
      {cur === "knowledge" && <Card><CardHeader title="Your knowledge" subtitle={`${d.knowledge_docs} document${d.knowledge_docs === 1 ? "" : "s"} so far. Answers for your coaches and students cite this material. ${d.ai.note}`} actions={<Button size="sm" onClick={() => go("knowledge")} aria-label="Open the Your knowledge screen">Open Your knowledge</Button>} />
        <KnowledgeAdd onDone={s.reload} readOnly={ro} /><StepFoot onNext={() => save("knowledge")} ro={ro} /></Card>}
      {cur === "integrations" && <Card><CardHeader title="Integrations" subtitle="Everything works in practice mode first: drafts, no live sends. Add a key only when you want a connection; it's stored encrypted and never shown again." />
        <ul className="grid gap-3" aria-label="Integrations">{d.integrations.map((x) => <IntegRow key={x.id} x={x} ro={ro} onDone={s.reload} />)}</ul><StepFoot onNext={() => save("integrations")} ro={ro} /></Card>}
      {cur === "team" && <Card><CardHeader title="Team and students" subtitle={`${d.team_members} member${d.team_members === 1 ? "" : "s"} so far. Create a one-time code for each coach, setter, closer or student and share it yourself.`} actions={<Button size="sm" onClick={() => go("team")} aria-label="Open the Team screen">Open Team</Button>} />
        <InviteForm onDone={s.reload} readOnly={ro} /><StepFoot onNext={() => save("team")} ro={ro} last /></Card>}
      {idx > 0 && <span className="sr-only">Step {idx + 1}</span>}
    </div>
  );
}

function StepFoot({ onNext, ro, last }: { onNext: () => void; ro: boolean; last?: boolean }) {
  return <div className="mt-5 flex justify-end border-t border-border pt-4"><Button onClick={onNext} disabled={ro} aria-label={last ? "Mark this setup step done" : "Mark this setup step done and go to the next step"}>{last ? "Mark this step done" : "Done, next step"}</Button></div>;
}

function Business({ d, ro, onSave }: { d: SetupState; ro: boolean; onSave: (b: Record<string, string>) => void }) {
  const [b, setB] = React.useState(d.business); const set = (k: string, v: string) => setB((o) => ({ ...o, [k]: v }));
  return (
    <Card><CardHeader title="Your business" subtitle="Used to tailor answers, qualification and reviews. Keep it plain; no income claims." />
      <form className="grid gap-3" aria-label="Your business details" onSubmit={(e) => { e.preventDefault(); onSave(b); }}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Business name"><Input value={b.name ?? ""} onChange={(e) => set("name", e.target.value)} maxLength={120} /></Field>
          <Field label="Price point" hint={`Optional, e.g. ${example("1,500")} programme`}><Input value={b.price ?? ""} onChange={(e) => set("price", e.target.value)} maxLength={120} /></Field>
        </div>
        <Field label="Your offer" hint="What clients get, how it's delivered, how long."><TextArea rows={3} value={b.offer ?? ""} onChange={(e) => set("offer", e.target.value)} maxLength={600} /></Field>
        <Field label="Ideal client" hint="Who it's for and who it isn't for. Setters qualify leads against this."><TextArea rows={3} value={b.icp ?? ""} onChange={(e) => set("icp", e.target.value)} maxLength={600} /></Field>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Where your audience is" hint="Optional"><Input value={b.audience ?? ""} onChange={(e) => set("audience", e.target.value)} maxLength={600} /></Field>
          <Field label="Goal for the next 90 days" hint="Optional"><Input value={b.goal ?? ""} onChange={(e) => set("goal", e.target.value)} maxLength={120} /></Field>
        </div>
        <Field label="Where you are now" hint="Optional. The coach and your next steps start from here.">
          <Select value={b.stage ?? ""} onChange={(e) => set("stage", e.target.value)}>
            <option value="">Not answered</option><option value="none">No clients yet</option><option value="first">1–3 clients</option>
            <option value="steady">Steady clients</option><option value="scaling">Scaling with a team</option>
          </Select></Field>
        <p className="text-[12px] text-muted-foreground">Saving here updates your Business profile too; both screens show the same details.</p>
        <div className="flex justify-end"><Button type="submit" variant="primary" disabled={ro}>Save and continue</Button></div>
      </form></Card>
  );
}

function Voice({ d, ro, onSave, reload }: { d: SetupState; ro: boolean; onSave: (v: Record<string, string>) => void; reload: () => void }) {
  const [v, setV] = React.useState<Record<string, string>>(Object.fromEntries(Object.entries(d.voice).map(([k, x]) => [k, x ?? ""])));
  const set = (k: string, x: string) => setV((o) => ({ ...o, [k]: x }));
  const [err, setErr] = React.useState<unknown>();
  const reset = async () => { setErr(undefined); try { const r = await api<SetupState>("/api/tenant/voice/reset", {}); setV(Object.fromEntries(Object.entries(r.voice).map(([k, x]) => [k, x ?? ""]))); reload(); } catch (e) { setErr(e); } };
  return (
    <Card><CardHeader title="Assistant voice" subtitle="How the assistant introduces itself and sounds to your students and leads. Write it in your own words." actions={<Button size="sm" variant="ghost" onClick={reset} disabled={ro} aria-label="Reset assistant voice to defaults">Reset to defaults</Button>} />
      <form className="grid gap-3" aria-label="Assistant voice settings" onSubmit={(e) => { e.preventDefault(); onSave(v); }}>
        <div className="grid gap-3 sm:grid-cols-2">
          <Field label="Assistant name"><Input value={v.assistant_name} onChange={(e) => set("assistant_name", e.target.value)} maxLength={80} /></Field>
          <Field label="Your name as students see it"><Input value={v.owner_display_name} onChange={(e) => set("owner_display_name", e.target.value)} maxLength={80} /></Field>
        </div>
        <Field label="Speaking style" hint="e.g. warm, direct, short sentences, British spelling"><TextArea rows={2} value={v.speaking_style} onChange={(e) => set("speaking_style", e.target.value)} /></Field>
        <Field label="Extra instructions" hint="Optional house rules: what to always or never do."><TextArea rows={3} value={v.instructions} onChange={(e) => set("instructions", e.target.value)} /></Field>
        <Field label="When a question needs a human"><TextArea rows={2} value={v.no_answer_message} onChange={(e) => set("no_answer_message", e.target.value)} /></Field>
        {d.voice_rules.length > 0 && <div className="border-l-2 border-rule pl-4 py-2.5"><p className="text-[12.5px] font-medium">Always applied</p><ul className="mt-1 list-disc pl-5 text-[12.5px] text-muted-foreground">{d.voice_rules.map((r) => <li key={r}>{r}</li>)}</ul></div>}
        {err !== undefined && <ErrorBox error={err} />}
        <div className="flex justify-end"><Button type="submit" variant="primary" disabled={ro}>Save and continue</Button></div>
      </form></Card>
  );
}

function IntegRow({ x, ro, onDone }: { x: Integ; ro: boolean; onDone: () => void }) {
  const [open, setOpen] = React.useState(false); const [vals, setVals] = React.useState<Record<string, string>>({});
  const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState<unknown>();
  const save = async () => { setErr(undefined); try { await api(`/api/owner/connections/${x.id}`, { values: vals }); setVals({}); setMsg("Saved. Stored encrypted; it won't be shown again. Live sending stays off."); onDone(); } catch (e) { setErr(e); } };
  return (
    <li className="border-t border-rule py-3">
      <div className="flex flex-wrap items-center justify-between gap-2"><span className="text-[13px] font-medium">{x.label}</span>
        <span className="flex items-center gap-2"><Badge tone={x.tested ? "ok" : x.ready ? "neutral" : "warn"}>{x.tested ? "Connected" : x.ready ? "Key saved" : "Practice mode"}</Badge>
          <Button size="sm" aria-expanded={open} aria-controls={`integ-${x.id}`} aria-label={`${open ? "Close" : x.ready ? "Manage" : "Add key for"} ${x.label}`} onClick={() => setOpen((o) => !o)}>{open ? "Close" : x.ready ? "Manage" : "Add key"}</Button></span></div>
      {open && <div id={`integ-${x.id}`} role="group" aria-label={`${x.label} key`} className="mt-3 grid gap-2">
        <p className="text-[12.5px] text-muted-foreground">{x.how}</p>
        {x.fields.map((f) => <Field key={f.id} label={`${f.label}${f.required ? "" : " (optional)"}`} hint={f.set ? "Saved. Enter a new value to replace it." : undefined}>
          <Input type={f.secret ? "password" : "text"} autoComplete="off" value={vals[f.id] ?? ""} onChange={(e) => setVals((o) => ({ ...o, [f.id]: e.target.value }))} /></Field>)}
        <div><Button size="sm" variant="primary" onClick={save} disabled={ro || !Object.values(vals).some(Boolean)} aria-label={`Save ${x.label} key`}>Save key</Button></div>
        <p className="text-[12px] text-muted-foreground">{x.note}</p>
        {msg && <p role="status" className="text-[12.5px] text-ok">{msg}</p>}{err !== undefined && <ErrorBox error={err} />}
      </div>}
    </li>
  );
}
