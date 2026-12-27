/* Typed progress in chat (addendum section 10). Renders durable task events (operator_ai/task_events.py via /api/progress/*) inline in
   the chat: what is being done now, milestones, observations, approvals and interventions needed, blockers, retries and verified or
   unknown outcomes. Delivery is deduplicated by seq (see taskProgressModel.ts); after a reconnect the client asks only for newer events.
   A task whose heartbeat stops reads "No recent activity", never "working". Showing an event never re-runs anything. */
import * as React from "react";
import { AlertTriangle, CheckCircle2, CircleDashed, CircleHelp, Hand, Loader2, OctagonX, X, ShieldQuestion, type LucideIcon } from "lucide-react";
import { cn } from "@/lib/utils";
import { emptyProgress, mergeEvents, taskView, tasksForThread, KIND_TEXT, type ProgressEvent, type ProgressState, type TaskProjection } from "@/components/taskProgressModel";

const P = "/api/progress";
const RECENT_S = 20 * 60;   // finished tasks stay visible for 20 minutes

async function get<T>(url: string): Promise<T> {
  const r = await fetch(url, { credentials: "same-origin", cache: "no-store" });
  if (!r.ok) throw new Error(String(r.status));
  return (await r.json()) as T;
}

export function useTaskProgress(active = true, threadId: number | null = null) {
  const [st, setSt] = React.useState<ProgressState>(emptyProgress);
  const [tasks, setTasks] = React.useState<TaskProjection[]>([]);
  const [skew, setSkew] = React.useState(0);          // server clock minus client clock (seconds)
  const [lost, setLost] = React.useState(false);       // polls failing: shown, and tasks fall back to the heartbeat check
  const lastSeq = React.useRef(0);
  React.useEffect(() => { lastSeq.current = 0; setSt(emptyProgress()); setTasks([]); }, [threadId]);
  React.useEffect(() => {
    if (!active) return;
    let stop = false, t: ReturnType<typeof setTimeout> | null = null;
    const threadQ = threadId == null ? "" : String(threadId);
    const tick = async () => {
      if (stop) return;
      if (document.visibilityState === "visible") {
        try {
          const [e, k] = await Promise.all([
            get<{ events: ProgressEvent[]; last_seq: number; server_time: number }>(`${P}/events?after=${lastSeq.current}`),
            get<{ tasks: TaskProjection[]; server_time: number }>(`${P}/tasks?limit=8&thread=${encodeURIComponent(threadQ)}`),
          ]);
          if (stop) return;
          // Validate here, before the deferred state updater runs outside this try/catch.
          if (!Array.isArray(e?.events) || !Array.isArray(k?.tasks) || !Number.isFinite(k.server_time)) {
            throw new Error("Incomplete progress response");
          }
          setSt((s) => { const n = mergeEvents(s, e.events); lastSeq.current = n.lastSeq; return n; });
          setTasks(tasksForThread(k.tasks, threadId)); setSkew(k.server_time - Date.now() / 1000); setLost(false);
        } catch { if (!stop) setLost(true); }
      }
      if (!stop) t = setTimeout(tick, 2500);
    };
    tick();
    return () => { stop = true; if (t) clearTimeout(t); };
  }, [active, threadId]);
  return { st, tasks, skew, lost };
}

const ICON: Record<string, LucideIcon> = {
  outcome_verified: CheckCircle2, outcome_unknown: CircleHelp, approval_requested: ShieldQuestion, intervention_needed: Hand,
  blocker: AlertTriangle, failed: OctagonX, canceled: OctagonX,
};
const TONE: Record<string, string> = {
  Confirmed: "text-ok", "Needs you": "text-warn", Waiting: "text-muted-foreground", "Outcome unknown": "text-warn", "No recent activity": "text-warn",
  Cancelled: "text-muted-foreground", Stopped: "text-bad", Working: "text-signal", Preparing: "text-muted-foreground",
};
const fmt = (t: number) => new Date(t * 1000).toLocaleTimeString([], { hour: "2-digit", minute: "2-digit", second: "2-digit" });

export function TaskProgressFeed({ progress, onOpenComputer }: { progress: ReturnType<typeof useTaskProgress>; onOpenComputer?: () => void }) {
  const { st, tasks, skew, lost } = progress;
  const [, re] = React.useState(0);
  React.useEffect(() => { const i = setInterval(() => re((x) => x + 1), 5000); return () => clearInterval(i); }, []);
  const now = Date.now() / 1000 + skew;
  const [hidden, hide] = React.useState<string[]>([]);
  const key = (t: TaskProjection) => t.task_id + "/" + t.updated;
  const shown = tasks.filter((t) => !t.final || (!hidden.includes(key(t)) && now - (t.updated ?? 0) < RECENT_S)).slice(0, 4);
  if (!shown.length) return null;
  return (
    <section aria-label="Task progress" className="my-5 grid w-full min-w-0 max-w-full grid-cols-1 gap-3">
      {lost && <p role="status" className="text-[12px] text-warn">Lost contact with the server; progress will catch up when it's back. Nothing is repeated.</p>}
      {shown.map((t) => {
        const v = taskView(t, st.events, now);
        return (
          <article key={t.task_id} aria-live={v.final ? "off" : "polite"} className="min-w-0 max-w-full overflow-hidden rounded-[14px] border border-border bg-card px-4 py-3">
            <header className="flex items-center gap-2">
              {v.working ? <Loader2 size={15} className="animate-spin text-signal" aria-hidden /> : <CircleDashed size={15} className="text-muted-foreground" aria-hidden />}
              <p className="min-w-0 flex-1 truncate text-[13.5px] font-medium">{v.title}</p>
              <span role="status" className={cn("text-[12px] font-medium", TONE[v.label] ?? "text-muted-foreground")}>{v.label}</span>
              {v.final && <button type="button" aria-label="Dismiss finished task" className="grid size-9 shrink-0 place-items-center rounded-full hover:bg-muted"
                onClick={() => hide((ids) => [...ids.slice(-31), key(t)])}><X size={16} /></button>}
            </header>
            <ol className="mt-2 grid gap-1.5">
              {v.lines.map((e) => {
                const I = ICON[e.kind];
                return (
                  <li key={e.seq} className="flex gap-2 text-[13px] leading-[1.45]">
                    <span className="w-[62px] shrink-0 pt-px text-[11px] tabular-nums text-muted-foreground">{fmt(e.recorded)}</span>
                    {I ? <I size={14} className={cn("mt-0.5 shrink-0", e.kind === "outcome_verified" ? "text-ok" : e.kind === "failed" ? "text-bad" : "text-warn")} />
                      : <span className="mt-[7px] size-1.5 shrink-0 rounded-full bg-muted-foreground/50" aria-hidden />}
                    <span className="min-w-0 [overflow-wrap:anywhere]"><span className="sr-only">{KIND_TEXT[e.kind] ?? e.kind}: </span>{e.summary}</span>
                  </li>
                );
              })}
            </ol>
            {v.note && <p className="mt-2 rounded-[10px] bg-muted px-3 py-2 text-[12.5px]">{v.note}</p>}
            {!v.final && (t.source ?? "").startsWith("member_") && onOpenComputer && (
              <button onClick={onOpenComputer} className="mt-2 text-[12.5px] text-signal underline-offset-2 hover:underline">Open the computer pane</button>
            )}
          </article>
        );
      })}
    </section>
  );
}
