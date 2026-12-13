import * as React from "react";
import { Paperclip, Phone, Plus, Share2, Search, FolderPlus, Archive } from "lucide-react";
import { api, send, fileToB64, when, type Me } from "@/lib/api";
import { Badge, Button, Card, CardHeader, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync, useStaffSources } from "@/components/ui";
import { Field, GoLive, Input, Select } from "@/components/form";
import { Md } from "@/components/agent";
import { SourceList, type Source } from "@/components/sources";
import { cn } from "@/lib/utils";
import { FileButtons } from "@/components/OfficeCards";

interface Project { name: string; threads: number; memories: number }
interface Thread { id: number; title: string; project: string; source: string; updated: number }
interface Upload { id: number; name: string; method: string; status: string; words: number; what_i_read?: { lines: number; first_lines: string[]; note: string } }
interface Msg { id: number; role: string; text: string; created: number; pending?: boolean; meta: { citations?: Source[]; covered?: string; label?: string; uploads?: Upload[]; voice?: boolean; files?: { fmt: string; url: string }[]; file_title?: string } }
interface ThreadFull extends Thread { messages: Msg[]; uploads: Upload[] }
interface Memory { id: number; fact: string; project: string; source: string }

export default function Chat({ me }: { me: Me; go: (k: string) => void }) {
  const [project, setProject] = React.useState("general");
  const [q, setQ] = React.useState("");
  const projects = useAsync(() => api<Project[]>("/api/projects"), []);
  const threads = useAsync(() => api<Thread[]>(`/api/threads?project=${encodeURIComponent(project)}&q=${encodeURIComponent(q)}`), [project, q]);
  const [tid, setTid] = React.useState<number | null>(null);
  const [voice, setVoice] = React.useState(false);
  const mem = useAsync(() => api<Memory[]>(`/api/memories?project=${encodeURIComponent(project)}`), [project]);
  const newProject = async () => { const n = prompt("Project name (keeps this client's chats and memory separate)"); if (n) { const r = await api<{ name: string }>("/api/projects", { name: n }); projects.reload(); setProject(r.name); setTid(null); } };
  const newChat = async () => { const r = await api<{ id: number }>("/api/threads", { project }); threads.reload(); setTid(r.id); setVoice(false); };

  return (
    <>
      <PageHeader title="Chat" subtitle={<>Ask MBang AI anything — strategy, funnels, ads, sales, or daily execution. Attach files or screenshots, and keep each client in its own project. <Demo className="ml-1 align-middle" /></>}
        actions={<div className="flex gap-2"><Button size="sm" onClick={() => setVoice(true)}><Phone size={14} />Voice call</Button><Button size="sm" variant="primary" onClick={newChat}><Plus size={14} />New chat</Button></div>} />
      <div className="grid grid-cols-1 items-start gap-5 lg:grid-cols-[240px_minmax(0,1fr)] xl:grid-cols-[240px_minmax(0,1fr)_240px]">
        <Card className="p-3">
          <div className="flex items-center gap-2">
            <Select aria-label="Project" value={project} onChange={(e) => { setProject(e.target.value); setTid(null); }}>
              {(projects.data ?? [{ name: "general", threads: 0, memories: 0 }]).map((p) => <option key={p.name} value={p.name}>{p.name === "general" ? "General" : p.name} ({p.threads})</option>)}
            </Select>
            <Button size="sm" variant="ghost" aria-label="New project" onClick={newProject}><FolderPlus size={15} /></Button>
          </div>
          <div className="relative mt-2"><Search size={14} className="absolute top-2.5 left-2.5 text-muted-foreground" /><Input aria-label="Search chats" placeholder="Search chats" value={q} onChange={(e) => setQ(e.target.value)} className="pl-8" /></div>
          <ul className="mt-3 grid gap-0.5">
            {threads.loading && !threads.data && <Skeleton className="h-16" />}
            {threads.data?.map((t) => (
              <li key={t.id}><button onClick={() => { setTid(t.id); setVoice(false); }} className={cn("w-full rounded-[10px] px-2.5 py-1.5 text-left text-[13px] outline-none focus-visible:ring-2 focus-visible:ring-ring", tid === t.id ? "bg-[var(--color-bg-secondary)] ring-1 ring-border" : "hover:bg-[var(--color-bg-secondary)]")}>
                <span className="block truncate font-medium">{t.title}</span>
                <span className="text-[11.5px] text-muted-foreground">{t.source === "voice" ? "Voice call · " : t.source === "telegram" ? "Telegram · " : ""}{when(t.updated)}</span>
              </button></li>
            ))}
            {threads.data?.length === 0 && <li className="px-2.5 py-2 text-[12.5px] text-muted-foreground">No chats in this project yet.</li>}
          </ul>
        </Card>
        {voice ? <VoiceCall onEnded={(t) => { setVoice(false); threads.reload(); setTid(t); }} /> : tid ? <ThreadView key={tid} id={tid} staff={["owner", "coach"].includes(me.user.role)} onChange={() => { threads.reload(); mem.reload(); }} /> :
          <Card><Empty art title="Start a chat" hint="Pick a chat on the left, or start a new one. You can attach a PDF, DOCX, CSV, text file or a screenshot." /><div className="mt-4 flex justify-center"><Button variant="primary" size="sm" onClick={newChat}><Plus size={14} />New chat</Button></div></Card>}
        <Card className="hidden xl:block">
          <CardHeader title="Project memory" subtitle={`What the coach keeps for ${project === "general" ? "General" : project}. Only this project sees it.`} />
          <MemoryList items={mem.data} onDelete={async (id) => { await send("DELETE", `/api/memories/${id}`); mem.reload(); }} />
          <form className="mt-3 flex gap-2" onSubmit={async (e) => { e.preventDefault(); const f = new FormData(e.currentTarget); const fact = String(f.get("fact") || ""); if (!fact.trim()) return; await api("/api/memories", { project, fact }); (e.target as HTMLFormElement).reset(); mem.reload(); }}>
            <Input name="fact" placeholder="Add a fact" aria-label="Add a fact" /><Button size="sm" type="submit">Add</Button>
          </form>
          <p className="mt-3 text-[11.5px] text-muted-foreground">Signed in as {me.user.display}. Memory is visible and editable by you; your coach can review it.</p>
        </Card>
      </div>
    </>
  );
}

export function MemoryList({ items, onDelete }: { items?: Memory[]; onDelete: (id: number) => void }) {
  if (!items) return <Skeleton className="h-12" />;
  if (!items.length) return <p className="text-[12.5px] text-muted-foreground">Nothing saved yet. Workers save useful facts here after a run.</p>;
  return <ul className="grid gap-1.5">{items.map((m) => <li key={m.id} className="group flex items-start justify-between gap-2 text-[12.5px]"><span>{m.fact}<span className="block text-[11px] text-muted-foreground">from {m.source}</span></span><button aria-label="Forget" onClick={() => onDelete(m.id)} className="text-[11.5px] text-muted-foreground underline underline-offset-2 opacity-70 hover:opacity-100">Forget</button></li>)}</ul>;
}

function ThreadView({ id, onChange, staff = false }: { id: number; onChange: () => void; staff?: boolean }) {
  const showSources = useStaffSources() && staff;
  const t = useAsync(() => api<ThreadFull>(`/api/threads/${id}`), [id]);
  const [text, setText] = React.useState(""); const [files, setFiles] = React.useState<Upload[]>([]);
  const [busy, setBusy] = React.useState(false); const [reading, setReading] = React.useState(false); const [err, setErr] = React.useState<unknown>(); const [shared, setShared] = React.useState("");
  const pending = t.data?.messages.some((m) => m.pending);
  React.useEffect(() => { if (!pending) return; const h = setTimeout(t.reload, 900); return () => clearTimeout(h); }, [pending, t.data]); // eslint-disable-line
  const attach = async (fl: FileList | null) => {
    if (!fl?.length) return; setReading(true); setErr(undefined);
    try { const added: Upload[] = []; for (const f of Array.from(fl).slice(0, 5)) added.push(await api<Upload>("/api/uploads", { name: f.name, data_b64: await fileToB64(f), thread_id: id })); setFiles((x) => [...x, ...added]); }
    catch (e) { setErr(e); } finally { setReading(false); }
  };
  const submit = async (e: React.FormEvent) => {
    e.preventDefault(); if (!text.trim() && !files.length) return; setBusy(true); setErr(undefined);
    try { await api(`/api/threads/${id}/messages`, { text, upload_ids: files.map((f) => f.id) }); setText(""); setFiles([]); t.reload(); onChange(); } catch (e2) { setErr(e2); } finally { setBusy(false); }
  };
  if (t.error) return <ErrorBox error={t.error} />;
  if (!t.data) return <Card><Skeleton className="h-40" /></Card>;
  return (
    <Card className="flex min-h-[560px] flex-col">
      <CardHeader title={t.data.title} subtitle={`${t.data.project === "general" ? "General" : t.data.project} · ${t.data.messages.length} messages`}
        actions={<div className="flex gap-1">
          <Button size="sm" variant="ghost" onClick={async () => { const n = prompt("Rename chat", t.data!.title); if (n) { await send("PATCH", `/api/threads/${id}`, { title: n }); t.reload(); onChange(); } }}>Rename</Button>
          <Button size="sm" variant="ghost" onClick={async () => { const r = await api<{ token: string }>(`/api/threads/${id}/share`, {}); setShared(`${location.origin}/api/shared/${r.token}`); }}><Share2 size={14} />Share</Button>
          <Button size="sm" variant="ghost" aria-label="Archive" onClick={async () => { await send("PATCH", `/api/threads/${id}`, { archived: true }); onChange(); }}><Archive size={14} /></Button>
        </div>} />
      {shared && <p className="mb-3 rounded-[10px] bg-[var(--color-bg-secondary)] px-3 py-2 text-[12px] text-muted-foreground">Read-only link for signed-in team members (nothing is published): <span className="font-mono text-foreground">{shared}</span></p>}
      <ol className="grid min-w-0 flex-1 grid-cols-1 content-start gap-4">
        {t.data.messages.map((m) => (
          <li key={m.id} className={cn("min-w-0 max-w-[78ch] break-words", m.role === "user" && "justify-self-end rounded-[14px] bg-[var(--color-bg-secondary)] px-3.5 py-2.5 ring-1 ring-border")}>
            {m.role === "assistant" && m.pending ? <p className="text-[13px] text-muted-foreground">Thinking…</p> :
              m.role === "assistant" ? <><Md text={m.text} />{!!m.meta.files?.length && <div className="mt-2.5"><FileButtons files={m.meta.files} /></div>}<div className="mt-2 flex flex-wrap gap-1.5">{showSources && m.meta.covered && m.meta.covered !== "yes" && <Badge tone="neutral">{m.meta.citations?.length ? "Lessons + general expertise" : "General expertise"}</Badge>}</div>{showSources && <SourceList className="mt-2" items={m.meta.citations} compact max={5} />}</> :
              <><p className="text-[13.5px] whitespace-pre-wrap">{m.text}</p>{m.meta.uploads?.map((u) => <p key={u.id} className="mt-1 text-[11.5px] text-muted-foreground">Attached {u.name} · {u.words} words read</p>)}</>}
          </li>
        ))}
        {t.data.messages.length === 0 && <Empty title="Ask your first question" hint="For example: how do I get more people to show up to calls?" />}
      </ol>
      {files.length > 0 && <div className="mt-4 grid gap-2">{files.map((f) => <WhatIRead key={f.id} u={f} onRemove={() => setFiles((x) => x.filter((y) => y.id !== f.id))} />)}</div>}
      {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
      <form onSubmit={submit} className="mt-6 flex items-end gap-2 border-y border-rule py-3">
        <label className="grid h-9 w-9 shrink-0 cursor-pointer place-items-center rounded-[10px] hover:bg-[var(--color-bg-secondary)]" title="Attach a file or screenshot">
          <Paperclip size={16} aria-hidden /><span className="sr-only">Attach</span>
          <input type="file" multiple className="sr-only" accept=".txt,.md,.csv,.json,.pdf,.docx,.srt,.vtt,.html,.png,.jpg,.jpeg,.webp" onChange={(e) => attach(e.target.files)} />
        </label>
        <textarea value={text} onChange={(e) => setText(e.target.value)} rows={2} placeholder={reading ? "Reading your file…" : "Message the coach"} aria-label="Message"
          onKeyDown={(e) => { if (e.key === "Enter" && !e.shiftKey) { e.preventDefault(); submit(e); } }}
          className="min-h-9 flex-1 resize-none rounded-[8px] bg-transparent px-1 py-1.5 text-[13.5px] outline-none focus-visible:ring-2 focus-visible:ring-ring" />
        <Button type="submit" variant="primary" size="sm" disabled={busy || reading || (!text.trim() && !files.length)}>{busy ? "Sending…" : "Send"}</Button>
      </form>
      <p className="mt-2 text-[11.5px] text-muted-foreground">Files are read on this server (text extraction and local OCR, no AI). Each answer says whether AI wrote it and what it cost.</p>
    </Card>
  );
}

function WhatIRead({ u, onRemove }: { u: Upload; onRemove: () => void }) {
  return (
    <div className="border-l-2 border-rule pl-4 py-2 text-[12px]">
      <div className="flex items-center justify-between gap-2"><span className="font-medium">{u.name}</span><span className="flex items-center gap-2"><Badge tone={u.status === "ok" ? "ok" : "warn"}>{u.status === "ok" ? `${u.words} words read` : u.status === "no_text" ? "No text found" : "Not supported"}</Badge><button className="underline underline-offset-2" onClick={onRemove}>Remove</button></span></div>
      {u.what_i_read && <><p className="mt-1 text-muted-foreground">What I read{u.method === "ocr_local" ? " (local OCR)" : ""}: {u.what_i_read.first_lines.slice(0, 3).join(" · ").slice(0, 220) || "nothing"}</p>{u.what_i_read.note && <p className="text-muted-foreground">{u.what_i_read.note}</p>}</>}
    </div>
  );
}

interface Turn { who: "caller" | "coach"; text: string; label?: string; citations?: Source[] }
function VoiceCall({ onEnded }: { onEnded: (thread: number) => void }) {
  const [consent, setConsent] = React.useState(false); const [sid, setSid] = React.useState<number | null>(null);
  const [turns, setTurns] = React.useState<Turn[]>([]); const [say, setSay] = React.useState(""); const [busy, setBusy] = React.useState(""); const [err, setErr] = React.useState<unknown>();
  const [quota, setQuota] = React.useState<{ used_min: number; quota_min: number; left_min: number } | null>(null);
  const [recap, setRecap] = React.useState<{ recap: string; thread_id: number; actions: string[] } | null>(null);
  const start = async () => { setErr(undefined); try { const r = await api<{ session_id: number; quota: typeof quota }>("/api/voice/start", { consent }); setSid(r.session_id); setQuota(r.quota); } catch (e) { setErr(e); } };
  const talk = async (e: React.FormEvent) => { e.preventDefault(); if (!say.trim() || !sid) return; const text = say; setSay(""); setTurns((x) => [...x, { who: "caller", text }]); setBusy("One moment…");
    try { const r = await api<{ answer: string; label: string; citations: Source[]; quota: typeof quota }>(`/api/voice/${sid}/say`, { text }); setTurns((x) => [...x, { who: "coach", text: r.answer, label: r.label, citations: r.citations }]); setQuota(r.quota); } catch (e2) { setErr(e2); } finally { setBusy(""); } };
  const end = async () => { try { setRecap(await api(`/api/voice/${sid}/end`, {})); } catch (e) { setErr(e); } };
  return (
    <Card>
      <CardHeader title="Voice call" subtitle="Talk to the coach. The transcript is saved as a chat and a recap goes to the approval queue." actions={<GoLive>Simulated: needs a voice provider</GoLive>} />
      {!sid && <div className="grid max-w-[60ch] gap-3">
        <label className="flex items-start gap-2 text-[13px]"><input type="checkbox" checked={consent} onChange={(e) => setConsent(e.target.checked)} className="mt-1" />I agree to this call being transcribed and saved to my chats. I can delete it later.</label>
        <div><Button variant="primary" size="sm" disabled={!consent} onClick={start}><Phone size={14} />Start call</Button></div>
        <p className="text-[12px] text-muted-foreground">In this build there is no audio: type what you would say. The speech-to-text and voice come from a provider once one is connected.</p>
      </div>}
      {sid && !recap && <>
        <ol className="grid gap-3">{turns.map((t, i) => <li key={i} className={cn("max-w-[70ch] text-[13.5px]", t.who === "caller" && "justify-self-end rounded-[14px] bg-[var(--color-bg-secondary)] px-3 py-2 ring-1 ring-border")}>{t.text}{t.label && <span className="mt-1 block text-[11.5px] text-muted-foreground">{t.label}</span>}{t.citations && <SourceList className="mt-1" items={t.citations} compact max={3} />}</li>)}</ol>
        {busy && <p className="mt-3 text-[13px] text-muted-foreground">{busy}</p>}
        <form onSubmit={talk} className="mt-4 flex gap-2"><Input value={say} onChange={(e) => setSay(e.target.value)} placeholder="Say something" aria-label="Say something" /><Button type="submit" size="sm" disabled={!!busy}>Say</Button><Button type="button" size="sm" variant="danger" onClick={end}>End call</Button></form>
        {quota && <p className="mt-2 text-[11.5px] text-muted-foreground">Minutes this month: {quota.used_min} of {quota.quota_min}</p>}
      </>}
      {recap && <div className="grid gap-3"><Field label="Recap (queued for approval, not sent)"><pre className="rounded-[12px] bg-[var(--color-bg-secondary)] p-3 text-[12.5px] whitespace-pre-wrap">{recap.recap}</pre></Field><div><Button size="sm" variant="primary" onClick={() => onEnded(recap.thread_id)}>Open the saved chat</Button></div></div>}
      {err !== undefined && <div className="mt-3"><ErrorBox error={err} /></div>}
    </Card>
  );
}
