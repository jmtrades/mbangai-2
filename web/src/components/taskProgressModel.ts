/* Typed progress in chat (addendum section 10): the client-side model. Pure functions, no React, so the contract is tested under Node
   (tests/test_task_events.py::test_chat_progress_client_contract).
   - Events carry a server-assigned seq. The client keeps the highest seq it has seen and asks only for newer ones after a reconnect;
     anything delivered twice (or late, out of order) is merged by seq, never shown twice.
   - Heartbeats prove liveness; they are never chat lines.
   - The server's per-task display is authoritative; if polls stop arriving, the client still flips a "working" task to
     "No recent activity" once its heartbeat is older than the TTL, so a dead worker never reads as still working.
   - Rendering an event never triggers anything: this model has no callbacks into actions. */

export type ProgressEvent = {
  seq: number; task_id: string; action_id?: string | null; kind: string; phase?: string | null; summary: string;
  actor?: string | null; account?: string | null; final: boolean; effect?: string | null; evidence?: Record<string, unknown>;
  occurred: number; recorded: number; source?: string;
};
export type TaskDisplay = { label: string; stale: boolean; final: boolean; working: boolean; effects_note: string; phase?: string };
export type TaskProjection = {
  task_id: string; title?: string | null; final: boolean; final_kind?: string | null; phase?: string | null;
  heartbeat?: number | null; hb_ttl?: number | null; updated?: number | null; display: TaskDisplay; source?: string | null;
  thread_id?: number | string | null;
};
export type ProgressState = { lastSeq: number; events: ProgressEvent[] };

const MAX_EVENTS = 400;

export function emptyProgress(): ProgressState { return { lastSeq: 0, events: [] }; }

function goalTask(t: TaskProjection): boolean {
  return t.source === "goal" || t.source === "goal_engine" || String(t.task_id || "").startsWith("goal:");
}

/** Goal progress belongs to the chat that started it. A new chat (no id) shows none of it. Other tasks are unchanged. */
export function tasksForThread(tasks: TaskProjection[], threadId: number | null): TaskProjection[] {
  return (tasks || []).filter((t) => {
    if (!goalTask(t)) return true;
    if (threadId == null) return false;
    return t.thread_id != null && String(t.thread_id) === String(threadId);
  });
}

/** Merge a batch (any order, duplicates allowed) into the state. Idempotent: merging the same batch twice changes nothing. */
export function mergeEvents(st: ProgressState, incoming: ProgressEvent[]): ProgressState {
  const bySeq = new Map<number, ProgressEvent>();
  for (const e of st.events) bySeq.set(e.seq, e);
  let last = st.lastSeq, changed = false;
  for (const e of incoming) {
    if (!e || typeof e.seq !== "number") continue;
    if (e.seq > last) last = e.seq;
    if (e.kind === "heartbeat" || bySeq.has(e.seq)) continue;
    bySeq.set(e.seq, e); changed = true;
  }
  if (!changed && last === st.lastSeq) return st;
  const events = [...bySeq.values()].sort((a, b) => a.seq - b.seq).slice(-MAX_EVENTS);
  return { lastSeq: last, events };
}

/** The lines a chat shows (heartbeats excluded; one per seq). */
export function visibleLines(events: ProgressEvent[]): ProgressEvent[] {
  return events.filter((e) => e.kind !== "heartbeat");
}

export const KIND_TEXT: Record<string, string> = {
  action_started: "Started", milestone: "Progress", observation: "Saw", approval_requested: "Needs your approval",
  intervention_needed: "Needs you", blocker: "Blocked", retry_disposition: "Retry", outcome_verified: "Confirmed",
  outcome_unknown: "Outcome unknown", canceled: "Cancelled", failed: "Stopped",
};

/** One task's header: label, working flag (drives the spinner), note about effects after a stop. `now` is server-clock seconds. */
export function taskView(t: TaskProjection, events: ProgressEvent[], now: number) {
  const d = t.display;
  let label = d.label, working = d.working, stale = d.stale;
  const hb = t.heartbeat ?? t.updated ?? null, ttl = t.hb_ttl ?? 45;
  if (!t.final && working && hb != null && now - hb > ttl) { label = "No recent activity"; working = false; stale = true; }
  const mine = events.filter((e) => e.task_id === t.task_id && e.kind !== "heartbeat");
  return { id: t.task_id, title: t.title || mine[0]?.summary || "Task", label, working, stale, final: t.final, note: d.effects_note || "",
           lines: mine.slice(-8) };
}
