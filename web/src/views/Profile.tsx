import * as React from "react";
import { api, send, when, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { Field, Input, TextArea } from "@/components/form";

interface Section { id: string; title: string; fields: { id: string; label: string }[] }
interface Profile { subject: string; data: Record<string, string | number>; demo: boolean; updated?: number; filled?: number; total?: number; missing?: string[]; sections: Section[] }

export default function ProfileView(_: { me: Me; go: (k: string) => void }) {
  const p = useAsync(() => api<Profile>("/api/profile"), []);
  const [draft, setDraft] = React.useState<Record<string, string>>({});
  const [saved, setSaved] = React.useState(""); const [err, setErr] = React.useState<unknown>();
  React.useEffect(() => { if (p.data) setDraft(Object.fromEntries(Object.entries(p.data.data).map(([k, v]) => [k, String(v ?? "")]))); }, [p.data]);
  const save = async () => { setErr(undefined); try { await send("PUT", "/api/profile", { data: draft }); setSaved("Saved. Skills and workers read this, so you don't retype it."); p.reload(); } catch (e) { setErr(e); } };
  if (p.error) return <ErrorBox error={p.error} />;
  if (!p.data) return <Skeleton className="h-64" />;
  const filled = Object.values(draft).filter((v) => v.trim()).length, total = p.data.sections.reduce((n, s) => n + s.fields.length, 0);
  return (
    <>
      <PageHeader title="Business profile" subtitle={<>Your business in one place: offer, numbers, audience and goals. Every skill, worker and channel (web, Telegram, voice) reads it. {p.data.demo && <Demo className="ml-1 align-middle" />}</>}
        actions={<div className="flex items-center gap-2"><Badge tone={filled >= total * 0.7 ? "ok" : "warn"}>{filled} of {total} filled</Badge><Button size="sm" onClick={async () => { await api("/api/profile/demo", {}); p.reload(); }}>Load DEMO profile</Button><Button size="sm" variant="primary" onClick={save}>Save</Button></div>} />
      {saved && <p className="mb-3 text-[12.5px] text-ok">{saved}</p>}
      {err !== undefined && <div className="mb-3"><ErrorBox error={err} /></div>}
      <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
        {p.data.sections.map((s) => (
          <Card key={s.id}>
            <CardHeader title={s.title} />
            <div className="grid gap-3">{s.fields.map((f) => (
              <Field key={f.id} label={f.label}>
                {/(story|notes|offer_desc|why|goal_detail|description)/.test(f.id) ? <TextArea rows={3} value={draft[f.id] ?? ""} onChange={(e) => setDraft({ ...draft, [f.id]: e.target.value })} /> :
                  <Input value={draft[f.id] ?? ""} onChange={(e) => setDraft({ ...draft, [f.id]: e.target.value })} />}
              </Field>))}</div>
          </Card>
        ))}
      </div>
      {p.data.updated ? <p className="mt-3 text-[11.5px] text-muted-foreground">Last saved {when(p.data.updated)}</p> : null}
    </>
  );
}
