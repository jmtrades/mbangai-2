import { refreshFailed } from "@/components/ActionNotice";
/* agentpc-v1: the member's own computer. A private sandbox with their files, code, a read-only browser and the programme tools.
   Ask for a job here (it runs in a chat, so the steps show live) or straight in the normal chat. Files download from here. */
import * as React from "react";
import { Cpu, Download, FileText, HardDrive, Loader2, Play, RefreshCw, Trash2, Upload } from "lucide-react";
import { api, ApiError, type Me } from "@/lib/api";
import { ErrorBox, PageHeader } from "@/components/ui";
import { brandFor } from "@/lib/brand";

type Any = Record<string, unknown>;
interface F { path: string; bytes: number; mtime: number }
interface T { id: number; ts: number; text: string; status: string; steps: number; files: string; summary: string }
interface S { enabled: boolean; available: boolean; brand: string; today: { tasks: number; compute_min: number }; limits: Record<string, number>; disk_used_mb: number; running_now: number; box?: Any }
const A = "/api/agentpc";
const btn = "inline-flex items-center gap-1.5 rounded-full border border-border bg-card px-3 py-1.5 text-[12.5px] font-medium hover:border-foreground/30 disabled:opacity-50";
const kb = (n: number) => (n > 1048576 ? `${(n / 1048576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);
const EXAMPLES = ["Research my competitors and give me a report file", "Scrape https://example.com into a CSV", "Build a 30 day content calendar spreadsheet",
  "Analyse my ad stats CSV (attach it in chat) and tell me what to cut", "Write a CRM follow-up email sequence for my leads", "Build me a webinar funnel and give me the live link"];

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
  const load = React.useCallback(() => {
    api<S>(`${A}/status`).then(setSt).catch((e) => setErr(e instanceof ApiError ? e.message : "Couldn't load your computer."));
    api<{ items: F[] }>(`${A}/files`).then((r) => setFiles(r.items)).catch(() => refreshFailed("Could not refresh your files. Retrying automatically."));
    api<{ items: T[] }>(`${A}/tasks`).then((r) => setTasks(r.items)).catch(() => refreshFailed("Could not refresh your tasks. Retrying automatically."));
  }, []);
  React.useEffect(() => { load(); const t = setInterval(load, 8000); return () => clearInterval(t); }, [load]);
  const start = (t: string) => { if (!t.trim()) return; setBusy(true); setErr("");
    api<{ thread_id: number }>(`${A}/tasks`, { text: t }).then((r) => { location.hash = `#/agent?t=${r.thread_id}`; })
      .catch((e) => setErr(e instanceof ApiError ? e.message : "Try again.")).finally(() => setBusy(false)); };
  const upload = (f: File) => { if (f.size > 5 * 1048576) { setErr("Max 5 MB per file."); return; }
    const rd = new FileReader(); rd.onload = () => { const b64 = String(rd.result).split(",")[1] ?? "";
      api(`${A}/files/upload`, { name: f.name, b64 }).then(load).catch((e) => setErr(e instanceof ApiError ? e.message : "Upload failed.")); }; rd.onerror = () => setErr("Could not read the file. Select it again."); rd.readAsDataURL(f); };
  const wipe = () => { if (!confirm("Wipe every file on your computer? This can't be undone.")) return; api(`${A}/wipe`, {}).then(load).catch(() => setErr("Couldn't wipe.")); };
  const owner = me.user.role === "owner" && !me.tenant;
  const L = st?.limits ?? {};
  return (
    <div className="mx-auto max-w-4xl space-y-4 p-4">
      <PageHeader eyebrow="Your computer" title={`${brandFor(me.tenant)}'s computer for you`}
        subtitle="Your own private machine: your files, real code, a read-only web browser and every tool in the app. Ask for the job; I plan it, run each step and hand back the files and links." />
      {err && <ErrorBox error={err} />}
      {st && !st.enabled && <div className="rounded-xl border border-border bg-card p-3 text-[13px]">Member computers are switched off right now.</div>}
      <section className="rounded-xl border border-border bg-card p-4">
        <textarea aria-label="What do you want done?" className="h-24 w-full resize-none rounded-lg border border-border bg-background p-3 text-[14px]" placeholder="What do you want done? e.g. Research my top 4 competitors and give me a report file"
          value={text} onChange={(e) => setText(e.target.value)} onKeyDown={(e) => { if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) start(text); }} />
        <div className="mt-2 flex flex-wrap items-center gap-2">
          <button type="button" className={btn} disabled={busy || !st?.enabled} onClick={() => start(text)}>{busy ? <Loader2 size={13} className="animate-spin" /> : <Play size={13} />} Run it on my computer</button>
          <label className={btn + " cursor-pointer"}><Upload size={13} /> Upload a file<input type="file" className="hidden" onChange={(e) => e.target.files?.[0] && upload(e.target.files[0])} /></label>
          <button type="button" className={btn} onClick={() => go("agent")}>Open the chat</button>
        </div>
        <div className="mt-3 flex flex-wrap gap-1.5">{EXAMPLES.map((x) => <button key={x} type="button" className="rounded-full border border-border px-2.5 py-1 text-[11.5px] text-muted-foreground hover:text-foreground" onClick={() => setText(x)}>{x}</button>)}</div>
      </section>
      {st && <section className="grid grid-cols-2 gap-2 sm:grid-cols-4">
        {[[<Cpu size={13} key="c" />, "Tasks today", `${st.today.tasks} / ${L.daily_tasks}`], [<Cpu size={13} key="m" />, "Compute today", `${st.today.compute_min} / ${L.daily_compute_min} min`],
          [<HardDrive size={13} key="d" />, "Disk", `${st.disk_used_mb} / ${L.disk_mb} MB`], [<RefreshCw size={13} key="r" />, "Jobs running now", `${st.running_now} / ${L.max_concurrent}`]].map(([i, l, v]) => (
          <div key={String(l)} className="rounded-xl border border-border bg-card p-3"><div className="flex items-center gap-1.5 text-[11px] text-muted-foreground">{i}{l}</div><div className="mt-1 text-[15px] font-semibold">{v}</div></div>))}
      </section>}
      <section className="rounded-xl border border-border bg-card p-4">
        <div className="mb-2 flex items-center justify-between"><h3 className="text-[13px] font-semibold">Files ({files.length})</h3>
          {files.length > 0 && <button type="button" className={btn} onClick={wipe}><Trash2 size={13} /> Wipe my computer</button>}</div>
        {files.length === 0 ? <p className="text-[12.5px] text-muted-foreground">Nothing here yet. Everything I make for you lands here.</p> :
          <ul className="divide-y divide-border">{files.slice(0, 200).map((f) => (
            <li key={f.path} className="flex items-center justify-between gap-2 py-1.5 text-[12.5px]"><span className="flex min-w-0 items-center gap-1.5"><FileText size={13} className="shrink-0 text-muted-foreground" /><span className="truncate">{f.path}</span></span>
              <span className="flex shrink-0 items-center gap-3 text-muted-foreground">{kb(f.bytes)}<a className="inline-flex items-center gap-1 text-foreground hover:underline" href={`${A}/files/download?path=${encodeURIComponent(f.path)}`} target="_blank" rel="noreferrer"><Download size={12} />Download</a></span></li>))}</ul>}
      </section>
      <section className="rounded-xl border border-border bg-card p-4">
        <h3 className="mb-2 text-[13px] font-semibold">Recent jobs</h3>
        {tasks.length === 0 ? <p className="text-[12.5px] text-muted-foreground">No jobs yet.</p> :
          <ul className="space-y-2">{tasks.map((t) => (<li key={t.id} className="text-[12.5px]"><div className="flex items-center justify-between gap-2"><span className="truncate font-medium">{t.text.replace(/^Computer:\s*/i, "")}</span>
            <span className="shrink-0 text-muted-foreground">{t.status} · {t.steps} steps · {new Date(t.ts * 1000).toLocaleString()}</span></div>
            {t.summary && <p className="mt-0.5 line-clamp-2 text-muted-foreground">{t.summary}</p>}</li>))}</ul>}
      </section>
      {owner && <Settings reload={load} />}
      <p className="text-[11.5px] text-muted-foreground">Your computer is a locked-down sandbox: it can't see anyone else's files or the server, the browser only reads pages (no forms, no logins), and anything that would send, post or spend goes to the approval queue first.</p>
    </div>);
}
