/* L-41 (option B): owner-set launch credit grants. Platform owner only (the server refuses everyone else). Creating one shows the
   total exposure first and needs a confirm; a grant can be paused, which stops new members getting it. No grant exists by default. */
import * as React from "react";
import { api } from "@/lib/api";
import { count } from "@/lib/format";
import { Badge, Button, Card, CardHeader, Empty, ErrorBox, Skeleton, useAsync } from "@/components/ui";
import { Field, Input, Select } from "@/components/form";

type Grant = { id: number; name: string; amount: number; applies_to: string; members: string[]; expires_at: number | null; active: boolean;
  recurrence?: string; applied_to: number; credits_given: number;
  exposure: { eligible_now: number; credits_now: number; per_new_member: number; per?: string; worst_case_usd?: number } };
type Template = { name: string; amount: number; applies_to: string; recurrence: string; reason: string };

const WHO: Record<string, string> = { new_members: "New members from now", all_members: "All members", programme_members: "Programme members", list: "Only the workspaces listed" };

export function LaunchGrants() {
  const g = useAsync(() => api<{ grants: Grant[] }>("/api/owner/credit-grants"), []);
  const tpl = useAsync(() => api<{ templates: Record<string, Template> }>("/api/owner/credit-grants/templates"), []);
  const health = useAsync(() => api<{ new_member_covered: boolean; line: string }>("/api/owner/credit-grants/health"), []);   // C-01
  const [form, setForm] = React.useState({ name: "Launch credits", amount: "3000", applies_to: "new_members", members: "", days: "30", recurrence: "none" });
  const monthly = form.recurrence === "monthly";
  const [confirm, setConfirm] = React.useState<string>(""); const [err, setErr] = React.useState<unknown>(); const [note, setNote] = React.useState("");
  const body = () => ({ name: form.name, amount: Number(form.amount), applies_to: form.applies_to, recurrence: form.recurrence, expires_days: monthly ? null : Number(form.days) || null,
    members: form.members.split(/[\s,]+/).filter(Boolean) });
  const preview = async () => {
    setErr(undefined);
    try {
      const p = await api<{ exposure: Grant["exposure"] }>("/api/owner/credit-grants/preview", body());
      const per = p.exposure.per_new_member ? ` plus ${p.exposure.per_new_member.toLocaleString()} for each new member who signs up` : "";
      const usd = p.exposure.worst_case_usd !== undefined ? ` Worst-case AI cost: $${p.exposure.worst_case_usd.toLocaleString(undefined, { maximumFractionDigits: 2 })}${monthly ? " a month" : ""}.` : "";
      setConfirm(`This gives ${Number(form.amount).toLocaleString()} credits${monthly ? " every month" : ""} to ${count(p.exposure.eligible_now, "member workspace")} now: ${p.exposure.credits_now.toLocaleString()} credits${monthly ? " a month" : ""}${per}.${usd} Create it?`);
    } catch (e) { setErr(e); }
  };
  const create = async () => {
    setErr(undefined);
    try { await api("/api/owner/credit-grants", body()); setConfirm(""); setNote("Grant created. Members get it the next time they open Credits, and new members at sign-up."); g.reload(); health.reload(); }
    catch (e) { setErr(e); }
  };
  const toggle = async (x: Grant) => {
    setErr(undefined);
    try { await api(`/api/owner/credit-grants/${x.id}/${x.active ? "pause" : "resume"}`, {}); g.reload(); health.reload(); } catch (e) { setErr(e); }
  };
  return (
    <Card>
      <CardHeader title="Launch credits" subtitle="Give members credits from you, once each, with an end date. Spent before anything they pay for. Pausing stops new members getting it; credits already given stay until their end date." />
      {health.data && <p data-testid="grant-health" className={`mb-4 border-l-2 py-1 pl-4 text-[13.5px] ${health.data.new_member_covered ? "border-ok" : "border-warn"}`}>{health.data.line}</p>}
      {note && <p role="status" className="mb-4 border-l-2 border-ok py-1 pl-4 text-[13.5px]">{note}</p>}
      {err !== undefined && <div className="mb-4"><ErrorBox error={err} /></div>}
      {g.error ? <ErrorBox error={g.error} /> : !g.data ? <Skeleton className="h-24" /> : !g.data.grants.length ? <Empty title="No launch credits set" /> :
        <div className="mb-6 max-w-full overflow-x-auto"><table className="w-full text-left text-[13px] [&_td]:px-2 [&_th]:px-2"><thead className="text-muted-foreground"><tr><th className="py-2 font-medium">Grant</th><th className="py-2 font-medium">Who</th><th className="py-2 text-right font-medium">Each</th><th className="py-2 text-right font-medium">Given to</th><th className="py-2 text-right font-medium">Credits given</th><th className="py-2 font-medium">Ends</th><th /></tr></thead>
          <tbody>{g.data.grants.map((x) => (
            <tr key={x.id} className="border-t border-rule">
              <td className="py-2.5">{x.name} {x.active ? <Badge tone="ok">On</Badge> : <Badge tone="warn">Paused</Badge>}</td>
              <td>{WHO[x.applies_to] ?? x.applies_to}</td><td className="text-right">{x.amount.toLocaleString()}</td>
              <td className="text-right">{x.applied_to}</td><td className="text-right">{x.credits_given.toLocaleString()}</td>
              <td>{x.recurrence === "monthly" ? "Every month" : x.expires_at ? new Date(x.expires_at * 1000).toLocaleDateString() : "No end date"}</td>
              <td><Button size="sm" onClick={() => toggle(x)}>{x.active ? "Pause" : "Resume"}</Button></td>
            </tr>))}</tbody></table></div>}
      {tpl.data && !Object.keys(tpl.data.templates).length && <p>Monthly plan allowances are changed with <strong>Publish allowances</strong> on Client credits.</p>}
      {tpl.data && Object.entries(tpl.data.templates).map(([k, t]) => (
        <div key={k} className="mb-3 flex flex-wrap items-center gap-2 text-[13px]"><span className="text-muted-foreground">Template:</span>
          <Button size="sm" onClick={() => { setConfirm(""); setForm({ ...form, name: t.name, amount: String(t.amount), applies_to: t.applies_to, recurrence: t.recurrence }); }}>{t.name}: {t.amount.toLocaleString()} a month</Button></div>))}
      <div className="grid gap-3 sm:grid-cols-2">
        <Field label="Name"><Input value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} /></Field>
        <Field label="Credits per member"><Input inputMode="numeric" value={form.amount} onChange={(e) => setForm({ ...form, amount: e.target.value })} /></Field>
        <Field label="Who gets it"><Select value={form.applies_to} onChange={(e) => setForm({ ...form, applies_to: e.target.value })}>{Object.entries(WHO).map(([k, v]) => <option key={k} value={k}>{v}</option>)}</Select></Field>
        <Field label="Repeats"><Select value={form.recurrence} onChange={(e) => setForm({ ...form, recurrence: e.target.value })}><option value="none">Once</option><option value="monthly">Every month (ends with each member's cycle, no rollover)</option></Select></Field>
        {!monthly && <Field label="Days until it ends"><Input inputMode="numeric" value={form.days} onChange={(e) => setForm({ ...form, days: e.target.value })} /></Field>}
        {form.applies_to === "list" && <Field label="Workspace ids" hint="Separated by spaces or commas"><Input value={form.members} onChange={(e) => setForm({ ...form, members: e.target.value })} /></Field>}
      </div>
      {confirm ? <div className="mt-4 grid gap-3"><p className="text-[13.5px]">{confirm}</p><div className="flex gap-2"><Button variant="primary" onClick={create}>Yes, create it</Button><Button variant="ghost" onClick={() => setConfirm("")}>Cancel</Button></div></div>
        : <div className="mt-4"><Button onClick={preview}>Check what it costs</Button></div>}
    </Card>
  );
}
