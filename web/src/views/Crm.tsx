import * as React from "react";
import { CalendarPlus, StickyNote, UserPlus } from "lucide-react";
import { api, when, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, ErrorBox, PageHeader, useAsync, useBrand } from "@/components/ui";
import { Field, GoLive, Input, Select, TextArea } from "@/components/form";

interface Stage { id: string; name: string }
interface Contact { id: string; firstName: string; lastName: string; email: string; phone: string; tags: string[]; source: string; notes?: { body: string; created: number }[] }
interface Opp { id: string; name: string; contactId: string; pipelineStageId: string; stage: string; status: string }
interface Slot { start: string; end: string; label: string; calendarId: string }
interface Home { mode: "mock" | "practice" | "live"; gates: string[]; verify: { location: string; label?: string }; pipelines: { id: string; name: string; stages: Stage[] }[];
  opportunities: Opp[]; calendars: { id: string; name: string }[]; slots: Slot[]; contacts: Contact[]; appointments: { id: string; start: string; title: string; contact_id: string; status: string }[] }

export default function Crm({ go }: { me: Me; go: (k: string) => void }) {
  const h = useAsync(() => api<Home>("/api/crm/ghl"), []);
  const [sel, setSel] = React.useState<string>(); const [msg, setMsg] = React.useState<string>(); const [err, setErr] = React.useState<unknown>();
  const d = h.data; const pipe = d?.pipelines[0];
  const propose = async (action: string, args: Record<string, string>, why: string) => {
    setErr(undefined); setMsg(undefined);
    try { const r = await api<{ queue_id: number; mode: string }>("/api/crm/ghl/propose", { action, args, why }); setMsg(`Proposed. Waiting for owner approval (queue #${r.queue_id}, ${r.mode === "live" ? "LIVE CRM" : "practice CRM"}). Nothing changes until it's approved.`); }
    catch (e) { setErr(e); }
  };
  return (
    <>
      <PageHeader title="CRM" subtitle={<>Contacts, pipeline and calendar booking. Review contacts and upcoming bookings. Adding a contact, moving a deal, saving a note or booking a call requires your approval. {d?.mode !== "live" && <Demo className="ml-1 align-middle" />}</>}
        actions={<Button size="sm" onClick={() => go("queue")}>Open the approval queue</Button>} />
      {h.error !== undefined && <ErrorBox error={h.error} />}
      {d && <div className="mb-4 flex flex-wrap items-center gap-2 text-[12.5px]"><Badge tone={d.mode === "live" ? "ok" : "neutral"}>{d.mode === "live" ? "Live connection" : "Practice mode"}</Badge><span className="text-muted-foreground">{d.verify.location}</span>
        {d.mode !== "live" && <GoLive>Live: {d.gates.join("; ")}</GoLive>}</div>}
      {msg && <p className="mb-4 rounded-[12px] bg-[var(--color-bg-secondary)] p-3 text-[13px]">{msg}</p>}
      {err !== undefined && <div className="mb-4"><ErrorBox error={err} /></div>}
      {d && pipe && <div className="grid grid-cols-1 items-start gap-4 xl:grid-cols-[minmax(0,1fr)_340px]">
        <div className="grid gap-4">
          <Card>
            <CardHeader title={pipe.name} subtitle="Opportunities by stage" />
            <div className="grid gap-2 overflow-x-auto md:grid-cols-4 xl:grid-cols-4">{pipe.stages.slice(0, 8).map((s) => {
              const os = d.opportunities.filter((o) => o.pipelineStageId === s.id);
              return <div key={s.id} className="border-t border-rule grid content-start gap-1.5 p-2"><p className="text-[12px] font-medium">{s.name} <span className="text-muted-foreground">· {os.length}</span></p>
                {os.map((o) => <button key={o.id} onClick={() => setSel(o.contactId)} className="rounded-[8px] bg-[var(--color-bg-secondary)] px-2 py-1 text-left text-[12px] hover:ring-1 hover:ring-border">{o.name}</button>)}</div>;
            })}</div>
          </Card>
          {sel && <ContactCard id={sel} stages={pipe.stages} opp={d.opportunities.find((o) => o.contactId === sel)} slots={d.slots} propose={propose} />}
        </div>
        <div className="grid gap-4">
          <NewContact propose={propose} />
          <Card><CardHeader title="Calendar" subtitle={d.calendars.map((c) => c.name).join(", ")} />
            <p className="text-[12px] font-medium">Next free slots</p>
            <ul className="mb-2 grid gap-1 text-[12.5px] text-muted-foreground">{d.slots.length ? d.slots.map((s) => <li key={s.start}>{s.label}</li>) : <li>No available times shown.</li>}</ul>
            <p className="text-[12px] font-medium">Booked</p>
            <ul className="grid gap-1 text-[12.5px] text-muted-foreground">{d.appointments.length ? d.appointments.map((a) => <li key={a.id}>{a.title} · {a.start.slice(0, 16).replace("T", " ")}</li>) : <li>No appointments booked yet.</li>}</ul>
          </Card>
        </div>
      </div>}
    </>
  );
}

function ContactCard({ id, stages, opp, slots, propose }: { id: string; stages: Stage[]; opp?: Opp; slots: Slot[]; propose: (a: string, x: Record<string, string>, why: string) => void }) {
  const brand = useBrand();
  const c = useAsync(() => api<Contact>(`/api/crm/ghl/contacts/${encodeURIComponent(id)}`), [id]);
  const [note, setNote] = React.useState(""); const [stage, setStage] = React.useState(opp?.pipelineStageId ?? ""); const [slot, setSlot] = React.useState(slots[0]?.start ?? "");
  const x = c.data;
  return (
    <Card>
      <CardHeader title={x ? `${x.firstName} ${x.lastName}` : "Contact"} subtitle={x ? `${x.email} · ${x.phone} · ${x.tags.join(", ")}` : ""} />
      {c.error !== undefined && <ErrorBox error={c.error} />}
      {x && <div className="grid gap-3 text-[13px] md:grid-cols-3">
        <div className="grid content-start gap-2"><Field label="Move stage"><Select value={stage} onChange={(e) => setStage(e.target.value)}>{stages.map((s) => <option key={s.id} value={s.id}>{s.name}</option>)}</Select></Field>
          <div><Button size="sm" disabled={!opp || stage === opp.pipelineStageId} onClick={() => opp && propose("move_stage", { opp_id: opp.id, stage_id: stage }, `Stage update from ${brand}`)}>Propose move</Button></div></div>
        <div className="grid content-start gap-2"><Field label="Add a note"><TextArea rows={2} value={note} onChange={(e) => setNote(e.target.value)} /></Field>
          <div><Button size="sm" disabled={!note.trim()} onClick={() => { propose("add_note", { contact_id: x.id, body: note }, `Note from ${brand}`); setNote(""); }}><StickyNote size={13} />Propose note</Button></div></div>
        <div className="grid content-start gap-2"><Field label="Book a call"><Select value={slot} onChange={(e) => setSlot(e.target.value)}>{slots.map((s) => <option key={s.start} value={s.start}>{s.label}</option>)}</Select></Field>
          <div><Button size="sm" variant="primary" disabled={!slot} onClick={() => { const s = slots.find((y) => y.start === slot)!; propose("book", { calendar_id: s.calendarId, contact_id: x.id, start: s.start, end: s.end, title: `Strategy call: ${x.firstName} ${x.lastName}` }, `Booking from ${brand}`); }}><CalendarPlus size={13} />Propose booking</Button></div></div>
        {!!x.notes?.length && <ul className="grid gap-1 text-[12px] text-muted-foreground md:col-span-3">{x.notes.map((n, i) => <li key={i}>{when(n.created)} · {n.body}</li>)}</ul>}
      </div>}
    </Card>
  );
}

function NewContact({ propose }: { propose: (a: string, x: Record<string, string>, why: string) => void }) {
  const brand = useBrand();
  const [f, setF] = React.useState({ first: "", last: "", email: "", phone: "" });
  const set = (k: keyof typeof f) => (e: React.ChangeEvent<HTMLInputElement>) => setF({ ...f, [k]: e.target.value });
  return (
    <Card><CardHeader title="New contact" subtitle="Creates a contact and a 'New lead' opportunity after approval." />
      <div className="grid grid-cols-2 gap-2">
        <Field label="First name"><Input value={f.first} onChange={set("first")} /></Field><Field label="Last name"><Input value={f.last} onChange={set("last")} /></Field>
        <Field label="Email"><Input value={f.email} onChange={set("email")} placeholder="name@example.com" /></Field><Field label="Phone"><Input value={f.phone} onChange={set("phone")} placeholder="+447700900…" /></Field>
      </div>
      <div className="mt-2"><Button size="sm" disabled={!f.first.trim()} onClick={() => { propose("create_contact", f, `New lead from ${brand}`); setF({ first: "", last: "", email: "", phone: "" }); }}><UserPlus size={13} />Propose contact</Button></div>
    </Card>
  );
}
