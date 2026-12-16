/* agentpc-v1: the member's own computer. A private sandbox with their files, code, a read-only browser and the programme tools.
   Ask for a job here (it runs in a chat, so the steps show live) or straight in the normal chat. Files download from here. */
import * as React from "react";
import { ArrowUpRight, CalendarDays, ChartNoAxesCombined, Globe, NotebookPen, Cpu, Download, FileText, HardDrive, Loader2, Play, RefreshCw, Trash2, Upload } from "lucide-react";
import { api, ApiError, timeLimit, type Me } from "@/lib/api";
import { ErrorBox, PageHeader } from "@/components/ui";
import { brandFor } from "@/lib/brand";

type Any = Record<string, unknown>;
interface F { path: string; bytes: number; mtime: number }
interface T { id: number; ts: number; text: string; status: string; steps: number; files: string; summary: string }
interface S { enabled: boolean; available: boolean; brand: string; today: { tasks: number; compute_min: number }; limits: Record<string, number>; disk_used_mb: number; running_now: number; box?: Any }
const A = "/api/agentpc";
const btn = "inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium hover:border-foreground/30 disabled:opacity-50";
const kb = (n: number) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
const EXAMPLES = [
  { icon: Globe, label: "Research competitors", prompt: "Compare three competitors for my offer using public sources. Include links, dates and gaps in a report." },
  { icon: ChartNoAxesCombined, label: "Review ad spend", prompt: "Analyse the ad stats CSV I uploaded. Show me spend, cost per lead and which ads need more data before I decide." },
  { icon: CalendarDays, label: "Plan a content calendar", prompt: "Build a 30 day content calendar spreadsheet for my audience. Include a hook, format and next step for each idea." },
  { icon: NotebookPen, label: "Draft a follow-up", prompt: "Write a CRM follow-up email sequence for my leads. Keep it as a draft for review." },
];

function Settings({ reload }: { reload: () => void }) {
  const [s, setS] = React.useState<Record<string, unknown> | null>(null); const [msg, setMsg] = React.useState("");
  React.useEffect(() => { api<{ settings: Record<string, unknown> }>(`${A}/settings`).then((r) => setS(r.settings)).catch(() => setS(null)); }, []);
  if (!s) return null;
  const keys: [string, string][] = [["agentpc_max_concurrent", "Jobs at once (whole box)"], ["agentpc_cpu", "CPU cores per job"], ["agentpc_mem_mb", "Memory per job (MB)"],
    ["agentpc_browser_mem_mb", "Memory per browser job (MB)"], ["agentpc_disk_mb", "Disk per member (MB)"], ["agentpc_step_timeout_s", "Seconds per step"],
    ["agentpc_task_steps", "Steps per task"], ["agentpc_task_minutes", "Minutes per task"], ["agentpc_daily_tasks", "Tasks per member per day"], ["agentpc_daily_compute_min", "Compute minutes per member per day"]];
  const save = () => api<{ settings: Record<string, unknown> }>(`${A}/settings`, s).then((r) => { setS(r.settings); setMsg("Saved."); reload(); }).catch((e) => setMsg(e instanceof ApiError ? e.message : "Try again."));
  return (
    <section className="rounded-xl border border-border bg-card p-4">
      <h3 className="mb-2 text-[13px] font-semibold">Owner settings: member computers</h3>
      <label className="mb-3 flex items-center gap-2 text-[13px]"><input type="checkbox" checked={!!s.agentpc_enabled} onChange={(e) => setS({ ...s, agentpc_enabled: e.target.checked })} /> Member computers switched on</label>
      <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">
        {keys.map(([k, l]) => (<label key={k} className="flex items-center justify-between gap-2 text-[12.5px]"><span>{l}</span>
          <input className="w-24 rounded border border-border bg-background px-2 py-1 text-right" type="number" step="any" value={String(s[k] ?? "")} onChange={(e) => setS({ ...s, [k]: Number(e.target.value) })} /></label>))}
      </div>
      <div className="mt-3 flex items-center gap-3"><button type="button" className={btn} onClick={save}>Save</button><span className="text-[12px] text-muted-foreground">{msg}</span></div>
    </section>);
}

export default function Computer({ me, go }: { me: Me; go: (k: string) => void }) {
  const [st, setSt] = React.useState<S | null>(null); const [files, setFiles] = React.useState<F[]>([]); const [tasks, setTasks] = React.useState<T[]>([]);
  const [text, setText] = React.useState(""); const [busy, setBusy] = React.useState(false); const [err, setErr] = React.useState("");
  const [problem, setProblem] = React.useState("");
  const [loading, setLoading] = React.useState(true);
  const [uploading, setUploading] = React.useState(false);
  const editor = React.useRef<HTMLTextAreaElement>(null);
  const pending = React.useRef(false);
  const sending = React.useRef(false);
  const queued = React.useRef(false);
  const mounted = React.useRef(false);
  const load = React.useCallback(async () => {
    if (!mounted.current || document.hidden) return;
    if (pending.current) { queued.current = true; return; }
    pending.current = true;
    const read = <D,>(path: string) => timeLimit(api<D>(A + path), 16000, "Request timed out");
    const [status, list, jobs] = await Promise.allSettled([
      read<S>("/status"), read<{ items: F[] }>("/files"), read<{ items: T[] }>("/tasks"),
    ]);
    pending.current = false;
    if (!mounted.current) return;
    const missing: string[] = [];
    if (status.status === "fulfilled") setSt(status.value); else { missing.push("status"); setSt(null); }
    if (list.status === "fulfilled") setFiles(list.value.items); else missing.push("files");
    if (jobs.status === "fulfilled") setTasks(jobs.value.items); else missing.push("jobs");
    setLoading(false);
    setProblem(missing.length ? `Couldn't refresh ${missing.join(" and ")}. Showing any previously loaded items.` : "");
    if (queued.current) { queued.current = false; void load(); }
  }, []);
  React.useEffect(() => {
    mounted.current = true; void load();
    const tick = () => { if (!pending.current) void load(); };
    const interval = setInterval(tick, 8000);
    document.addEventListener("visibilitychange", tick);
    return () => { mounted.current = false; clearInterval(interval); document.removeEventListener("visibilitychange", tick); };
  }, [load]);
  const start = async (t: string) => {
    if (!t.trim() || !st?.enabled || sending.current || uploading) return;
    if (t.trim().length > 8000) { setErr("Shorten your request to 8,000 characters or upload the details as a file."); return; }
    sending.current = true; setBusy(true); setErr("");
    try {
      const r = await api<{ thread_id: number }>(`${A}/tasks`, { text: t.trim() });
      if (mounted.current) { setText((v) => v === t ? "" : v); location.hash = `#/agent?t=${r.thread_id}`; }
    } catch (e) { setErr(e instanceof ApiError ? e.message : "Couldn't start the job. Your request is still here."); }
    finally { sending.current = false; setBusy(false); }
  };
  const upload = (f: File) => { if (f.size > 5 * 1048576) { setErr("Max 5 MB per file."); return; }
    setErr(""); setUploading(true);
    const rd = new FileReader();
    rd.onerror = rd.onabort = () => { setErr("Couldn't read this file. Try again."); setUploading(false); };
    rd.onload = () => { const b64 = String(rd.result).split(",")[1] ?? "";
      api(`${A}/files/upload`, { name: f.name, b64 }).then(load).catch((e) => setErr(e instanceof ApiError ? e.message : "Upload failed.")).finally(() => setUploading(false)); }; rd.readAsDataURL(f); };
  const wipe = () => { if (!confirm("Wipe every file on your computer? This can't be undone.")) return; api(`${A}/wipe`, {}).then(load).catch(() => setErr("Couldn't wipe.")); };
  const owner = me.user.role === "owner" && !me.tenant;
  const L = st?.limits ?? {};
  return (
    <div className="mx-auto max-w-4xl space-y-4 p-4">
      <PageHeader eyebrow={brandFor(me.tenant)} title="Your computer"
        subtitle="Describe the result you want. Follow each step in chat and download finished files here." />
      <div className="flex flex-wrap items-center justify-between gap-2 text-[13px]">
        <span role="status" className="min-w-0 text-muted-foreground">{loading ? "Connecting…" : problem || (st?.available && st.enabled ? "Connected" : st?.enabled ? "Computer unavailable. Some tools may still work in chat." : "Offline")}</span>
        <button type="button" className={btn} onClick={() => void load()}><RefreshCw size={14} /> Refresh</button>
      </div>
      {err && <ErrorBox error={err} />}
      {st && !st.enabled && <div className="rounded-xl border border-border bg-card p-3 text-[13px]">Member computers are switched off right now.</div>}
      <section className="rounded-2xl border border-border bg-card p-4 transition-colors focus-within:border-signal">
        <textarea ref={editor} aria-label="What do you want done?" className="ask-input min-h-32 w-full resize-y bg-transparent p-1 text-base leading-relaxed outline-none" placeholder="What do you want done? e.g. Research my top 4 competitors and give me a report file"
          value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && !e.nativeEvent.isComposing && (e.metaKey || e.ctrlKey)) { e.preventDefault(); void start(text); } }} />
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <button type="button" className="inline-flex min-h-11 items-center justify-center gap-2 rounded-full bg-primary px-5 text-sm font-semibold text-primary-foreground hover:brightness-110 disabled:opacity-50" disabled={busy || uploading || !text.trim() || !st?.enabled} onClick={() => start(text)}>{busy ? <Loader2 size={13} className="animate-spin" /> : <Play size={13} />} Run it on my computer</button>
          <label className={btn + " cursor-pointer focus-within:ring-2 focus-within:ring-signal"}><Upload size={13} /> {uploading ? "Uploading…" : "Upload a file · 5 MB max"}<input type="file" disabled={uploading || busy} className="sr-only" onChange={(e) => { const file = e.target.files?.[0]; e.target.value = ""; if (file) upload(file); }} /></label>
          <button type="button" className={btn} onClick={() => go("agent")}>Open the chat</button>
        </div>
        {text.length > 7400 && <p role="status" className="mt-2 text-xs text-warn">{text.length.toLocaleString()} / 8,000 characters</p>}
      </section>
      {!text && <div className="grid grid-cols-1 gap-2 sm:grid-cols-2">{EXAMPLES.map(({ label, prompt, icon: Icon }) => (
        <button key={label} type="button" className="flex items-center gap-3 rounded-xl border border-border px-4 py-3 text-left text-sm hover:border-signal/60 hover:bg-card"
          onClick={() => { setText(prompt); editor.current?.focus(); }}>
          <Icon size={17} className="shrink-0 text-signal" /><span className="flex-1">{label}</span>
          <ArrowUpRight size={15} className="text-muted-foreground" />
        </button>
      ))}</div>}
      {st && <section className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {[[<Cpu size={13} key="c" />, "Tasks today", `${st.today.tasks} / ${L.daily_tasks}`], [<Cpu size={13} key="m" />, "Compute today", `${st.today.compute_min} / ${L.daily_compute_min} min`],
          [<HardDrive size={13} key="d" />, "Disk", `${st.disk_used_mb} / ${L.disk_mb} MB`], [<RefreshCw size={13} key="r" />, "Jobs running now", `${st.running_now} / ${L.max_concurrent}`]].map(([i, l, v]) => (
          <div key={String(l)} className="rounded-xl border border-border bg-card p-3"><div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">{i}{l}</div><div className="mt-1 text-[15px] font-semibold">{v}</div></div>))}
      </section>}
      <section className="rounded-xl border border-border bg-card p-4">
        <div className="mb-2 flex items-center justify-between"><h3 className="text-[13px] font-semibold">Files ({files.length})</h3>
          {files.length > 0 && <button type="button" className={btn} onClick={wipe}><Trash2 size={13} /> Wipe my computer</button>}</div>
        {files.length === 0 ? <p className="text-[12.5px] text-muted-foreground">{loading ? "Loading files…" : problem.includes("files") ? "Files unavailable. Refresh to try again." : "Uploaded files and finished work appear here."}</p> :
          <ul className="divide-y divide-border">{files.slice(0, 200).map((f) => (
            <li key={f.path} className="flex items-center justify-between gap-2 py-1.5 text-[12.5px]"><span className="flex min-w-0 items-center gap-1.5"><FileText size={13} className="shrink-0 text-muted-foreground" /><span className="truncate">{f.path}</span></span>
              <span className="flex shrink-0 items-center gap-3 text-muted-foreground">{kb(f.bytes)}<a className="inline-flex items-center gap-1 text-foreground hover:underline" href={`${A}/files/download?path=${encodeURIComponent(f.path)}`} target="_blank" rel="noreferrer"><Download size={12} />Download</a></span></li>))}</ul>}
      </section>
      <section className="rounded-xl border border-border bg-card p-4">
        <h3 className="mb-2 text-[13px] font-semibold">Recent jobs</h3>
        {tasks.length === 0 ? <p className="text-[12.5px] text-muted-foreground">{loading ? "Loading jobs…" : problem.includes("jobs") ? "Jobs unavailable. Refresh to try again." : "No jobs yet."}</p> :
          <ul className="space-y-2">{tasks.map((t) => (<li key={t.id} className="text-[12.5px]"><div className="flex flex-wrap items-center justify-between gap-2"><span className="truncate font-medium">{t.text.replace(/^Computer:\s*/i, "")}</span>
            <span className="shrink-0 text-muted-foreground">{t.status} · {t.steps} steps · {new Date(t.ts * 1000).toLocaleString()}</span></div>
            {t.summary && <p className="mt-0.5 line-clamp-2 text-muted-foreground">{t.summary}</p>}</li>))}</ul>}
      </section>
      {owner && <Settings reload={load} />}
      <p className="text-[11.5px] text-muted-foreground">Your computer is a locked-down sandbox: it can't see anyone else's files or the server, the browser only reads pages (no forms, no logins), and anything that would send, post or spend goes to the approval queue first.</p>
    </div>);
}
