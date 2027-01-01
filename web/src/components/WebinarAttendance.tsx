/* OAB-57 P1 (t932u): attendance card on the Webinar ops page. Reads GET /api/webinar/ops/attendance (this member's webinars only,
   names and statuses, no emails or phones). "Triage" puts held rebook / rejoin drafts in Approvals (POST /api/webinar/ops/triage);
   nothing is sent. The auto-rejoin / auto no-show switches only make drafts (POST /api/webinar/ops/{id}/auto, light webinars only). */
import * as React from "react";
import { api } from "@/lib/api";
import { Badge, Button, Card, Stat } from "@/components/ui";

type Counts = { registered: number; demo: number; attended: number; show_rate: number; no_show: number; left_early: number; left_live: number; bought: number };
type Person = { name: string; status: string; watch_min: number; demo: boolean };
type W = { source: string; id: string; title: string; starts: number; live: boolean; over: boolean; auto_call?: boolean; auto_rejoin?: boolean; auto_noshow?: boolean; counts: Counts; people: Person[] };
type TriageRes = { queued: { name: string; kind: string; subject: string; qid: number }[]; practice: number; skipped: [string, string][]; callback_tasks: number; sent: number };

export const STATUS_LABEL: Record<string, string> = {
  registered: "Registered", attended: "Attended", left_live: "Left the live room", left_early: "Left early", no_show: "Didn't show", bought: "Bought", booked: "Booked",
};
const FOLLOW_UP = new Set(["left_live", "left_early", "no_show"]);

function errText(x: unknown) { return x instanceof Error ? x.message : "Something went wrong"; }

function whenLabel(w: W): string {
  if (!w.starts) return "Not scheduled yet";
  try { return new Date(w.starts * 1000).toLocaleString("en-GB", { weekday: "short", day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" }); }
  catch { return ""; }
}

export function AttendanceItem({ w, onChanged }: { w: W; onChanged: () => void }) {
  const [busy, setBusy] = React.useState<"" | "triage" | "auto">(""); const [msg, setMsg] = React.useState(""); const [err, setErr] = React.useState("");
  const [showPeople, setShowPeople] = React.useState(false);
  const c = w.counts; const light = w.source === "webinar";
  const follow = w.people.filter((p) => FOLLOW_UP.has(p.status)).length;
  const triage = async () => {
    setBusy("triage"); setErr(""); setMsg("");
    try {
      const r = await api<TriageRes>("/api/webinar/ops/triage", { id: w.id });
      const bits: string[] = [];
      if (r.queued.length) bits.push(`${r.queued.length} draft${r.queued.length === 1 ? "" : "s"} waiting in Approvals`);
      if (r.callback_tasks) bits.push(`${r.callback_tasks} call-back task${r.callback_tasks === 1 ? "" : "s"} for you`);
      if (r.practice) bits.push(`${r.practice} practice draft${r.practice === 1 ? "" : "s"} for DEMO people (not queued)`);
      if (r.skipped.length) bits.push(`skipped: ${r.skipped.map(([n, why]) => `${n} (${why})`).join("; ")}`);
      setMsg((bits.length ? bits.join(". ") + ". " : "No one to follow up right now. ") + "Nothing has been sent.");
      onChanged();
    } catch (x) { setErr(errText(x)); } finally { setBusy(""); }
  };
  const setAuto = async (k: "auto_rejoin" | "auto_noshow" | "auto_call", on: boolean) => {
    setBusy("auto"); setErr(""); setMsg("");
    try { await api(`/api/webinar/ops/${encodeURIComponent(w.id)}/auto`, { [k]: on }); onChanged(); }
    catch (x) { setErr(errText(x)); } finally { setBusy(""); }
  };
  return (
    <div className="rounded-[12px] border border-border p-3" data-testid="webinar-attendance">
      <div className="flex flex-wrap items-center gap-2 text-[13px]">
        <b className="mr-1">{w.title}</b>
        <Badge>{w.live ? "Live now" : w.over ? "Finished" : whenLabel(w)}</Badge>
        {c.left_live > 0 && <Badge>{c.left_live} left and haven't come back</Badge>}
      </div>
      <div className="mt-3 grid grid-cols-3 gap-3 sm:grid-cols-6">
        <Stat label="Registered" value={c.registered} />
        <Stat label="Attended" value={c.attended} />
        <Stat label="Show rate" value={`${c.show_rate}%`} />
        <Stat label="No-shows" value={c.no_show} tone={c.no_show ? "warn" : undefined} />
        <Stat label="Left early" value={c.left_early} />
        <Stat label="Bought / booked" value={c.bought} tone={c.bought ? "ok" : undefined} />
      </div>
      {c.demo > 0 && <p className="mt-2 text-[12px] text-muted-foreground">{c.demo} of these are DEMO people.</p>}
      <div className="mt-3 flex flex-wrap items-center gap-2 text-[12.5px]">
        <Button size="sm" variant="primary" disabled={!!busy || follow === 0} onClick={triage} title={follow === 0 ? (c.registered ? "No one has missed or left this webinar yet" : "No one has registered yet") : undefined}>{busy === "triage" ? "Drafting" : "Triage no-shows"}</Button>
        {follow === 0 && !busy && <span className="text-muted-foreground">{c.registered ? "No one to follow up yet." : "No registrants yet."}</span>}
        {w.people.length > 0 && <Button size="sm" variant="ghost" onClick={() => setShowPeople((v) => !v)} aria-expanded={showPeople}>{showPeople ? "Hide people" : `Show people (${w.people.length})`}</Button>}
        {light && <>
          <label className="inline-flex items-center gap-1.5">
            <input type="checkbox" checked={!!w.auto_rejoin} disabled={!!busy} onChange={(e) => setAuto("auto_rejoin", e.target.checked)} />
            Auto-draft a rejoin message when someone leaves the live room
          </label>
          {w.auto_rejoin && <label className="inline-flex items-center gap-1.5">
            <input type="checkbox" checked={!!w.auto_call} disabled={!!busy} onChange={(e) => setAuto("auto_call", e.target.checked)} />
            Use my configured Auto-dial workflow for one rejoin call. Enable only if the workflow invites people back to this webinar. Attendees must consent in writing and request a callback in the room.
          </label>}
          <label className="inline-flex items-center gap-1.5">
            <input type="checkbox" checked={!!w.auto_noshow} disabled={!!busy} onChange={(e) => setAuto("auto_noshow", e.target.checked)} />
            Auto-draft no-show follow-ups after it ends
          </label>
        </>}
      </div>
      {showPeople && (
        <ul className="mt-3 grid gap-1 text-[12.5px]">
          {w.people.map((p, i) => (
            <li key={`${p.name}-${i}`} className="flex flex-wrap gap-2">
              <span>{p.name}{p.demo ? " (DEMO)" : ""}</span>
              <span className="text-muted-foreground">{STATUS_LABEL[p.status] || p.status}{p.watch_min ? ` · ${p.watch_min} min` : ""}</span>
            </li>
          ))}
        </ul>
      )}
      {msg && <p role="status" className="mt-2 text-[12px] text-muted-foreground">{msg}</p>}
      {err && <p role="alert" className="mt-2 text-[12px] text-destructive">{err}</p>}
    </div>
  );
}

export function WebinarAttendance({ client = "" }: { client?: string }) {
  const [ws, setWs] = React.useState<W[] | null>(null); const [err, setErr] = React.useState("");
  const load = React.useCallback(() => {
    api<{ webinars: W[] }>("/api/webinar/ops/attendance?client=" + encodeURIComponent(client)).then((r) => { setWs(r.webinars); setErr(""); }, (x) => { setWs([]); setErr(errText(x)); });
  }, [client]);
  React.useEffect(() => {
    load();
    const t = window.setInterval(load, 30000);   // live rooms ping every 15 s; refresh the counts while the page is open
    return () => window.clearInterval(t);
  }, [load]);
  if (ws === null) return null;
  if (!ws.length && !err) return null;
  return (
    <Card className="mb-6">
      <h2 className="font-display text-[22px]">Attendance and follow-up</h2>
      <p className="mt-1 text-[12.5px] text-muted-foreground">Every registrant on your webinars, who attended, who left and who didn't show. Triage drafts rebook and rejoin messages for your approval. Nothing is sent until you approve it.</p>
      {err && <p role="alert" className="mt-2 text-[12px] text-destructive">{err}</p>}
      <div className="mt-3 grid gap-3">{ws.map((w) => <AttendanceItem key={`${w.source}:${w.id}`} w={w} onChanged={load} />)}</div>
    </Card>
  );
}
