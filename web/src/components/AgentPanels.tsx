/* Sweep 15 Dec 2026: "Schedules and reports" and "My assistants" used to only put words in the chat box.
 * Each now opens a real view: the list, its state, and the safe actions (pause / resume, use in chat).
 * Nothing here sends a chat message: the buttons that hand over to the chat pre-fill the box and the member sends. */
import * as React from "react";
import { api, send, timeLimit } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { Button, Empty, ErrorBox } from "@/components/ui";

const A = `${ASK_API}/agent`;
export const PANEL_TIMEOUT_MS = 20000;
const SLOW = "This is taking longer than it should. Check your connection and try again.";

export type AgentPanel = "" | "sched" | "asst";
/** which panel a hash asks for: #/agent?sched=1 or #/agent?asst=1 */
export const panelFromHash = (h: string): AgentPanel => (h.startsWith("#/agent?sched") ? "sched" : h.startsWith("#/agent?asst") ? "asst" : "");

type Run = { at: number; status: string; thread_id?: number | null };
type Schedule = { id: string; title: string; label: string; active: boolean; next_run?: number | null; thread_id?: number | null; runs: Run[] };
type Assistant = { id: string; name: string; job?: string | null; starters?: string[] | null; chats?: number };

function useList<T>(url: string) {
  const [items, setItems] = React.useState<T[] | null>(null);
  const [err, setErr] = React.useState<unknown>();
  const seq = React.useRef(0);
  const load = React.useCallback(() => {
    const n = ++seq.current; setErr(undefined); setItems(null);
    timeLimit(api<{ items: T[] }>(url), PANEL_TIMEOUT_MS, SLOW).then(
      (r) => { if (n === seq.current) setItems(Array.isArray(r?.items) ? r.items : []); },
      (e) => { if (n === seq.current) setErr(e); });
  }, [url]);
  React.useEffect(load, [load]);
  return { items, setItems, err, load };
}

function Frame({ kicker, title, lead, children }: { kicker: string; title: string; lead: string; children: React.ReactNode }) {
  return (
    <div className="mx-auto w-full max-w-[820px] px-4 pt-8 pb-12 sm:px-6">
      <p className="text-[11.5px] font-medium tracking-[0.14em] text-muted-foreground uppercase">{kicker}</p>
      <h1 className="font-display mt-2 text-[28px] leading-[1.1]">{title}</h1>
      <p className="mt-2 text-[13.5px] text-muted-foreground">{lead}</p>
      <div className="mt-6 grid gap-3">{children}</div>
    </div>
  );
}

const Loading = ({ label }: { label: string }) => <p role="status" className="rounded-[12px] border border-border bg-card px-4 py-3 text-[13.5px] text-muted-foreground">{label}</p>;
const Failed = ({ error, retry }: { error: unknown; retry: () => void }) => (
  <div className="grid gap-3" data-testid="panel-error"><ErrorBox error={error} /><div><Button size="sm" onClick={retry} data-testid="panel-retry">Retry</Button></div></div>
);
/** Schedules are set in UK time ("Every Monday at 08:00 (UK time)"), so run times read in UK time too, whatever the device is set to. */
export const ukWhen = (t?: number | null) => (t ? `${new Date(t * 1000).toLocaleString("en-GB", { weekday: "short", day: "numeric", month: "short", hour: "2-digit", minute: "2-digit", timeZone: "Europe/London" })} UK time` : "");
const runWord = (s: string) => (s === "running" ? "working" : s === "failed" || s === "error" ? "didn't finish" : s === "stopped" ? "stopped" : "done");

export function SchedulesView({ onAsk, onManage, open }: { onAsk: (t: string) => void; onManage: () => void; open: (id: number) => void }) {
  const { items, setItems, err, load } = useList<Schedule>(`${A}/schedules`);
  const [busy, setBusy] = React.useState("");
  const [actErr, setActErr] = React.useState<unknown>();
  const toggle = async (s: Schedule) => {
    setBusy(s.id); setActErr(undefined);
    try {
      const r = await send<{ schedule: Schedule }>("PATCH", `${A}/schedules/${s.id}`, { active: !s.active });
      setItems((xs) => (xs ? xs.map((x) => (x.id === s.id ? r.schedule : x)) : xs));
    } catch (e) { setActErr(e); } finally { setBusy(""); }
  };
  return (
    <Frame kicker="Schedules and reports" title="Work that runs on a timer" lead="Each run lands in its own chat here. Nothing is emailed or texted.">
      {err !== undefined ? <Failed error={err} retry={load} /> : items === null ? <Loading label="Loading your schedules…" /> : items.length === 0 ? (
        <div data-testid="sched-empty"><Empty title="No schedules yet" hint="Say it plainly in chat, for example: “Every Monday at 8am send me my numbers summary”."
          action={<Button size="sm" variant="primary" data-testid="sched-new" onClick={() => onAsk("Every Monday at 8am send me my numbers summary")}>Set one up in chat</Button>} /></div>
      ) : (
        <>
          {actErr !== undefined && <ErrorBox error={actErr} />}
          {items.map((s) => {
            const last = s.runs?.[0]; const chat = last?.thread_id ?? s.thread_id;
            return (
              <div key={s.id} data-testid="sched-row" className="rounded-[14px] border border-border bg-card px-4 py-3">
                <div className="flex flex-wrap items-start justify-between gap-3">
                  <div className="min-w-0">
                    <p className="text-[14px] font-medium break-words">{s.title}</p>
                    <p className="mt-0.5 text-[12.5px] text-muted-foreground">{s.label}</p>
                  </div>
                  <span className={s.active ? "rounded-full bg-primary-soft px-2.5 py-0.5 text-[11.5px] font-medium" : "rounded-full bg-muted px-2.5 py-0.5 text-[11.5px] text-muted-foreground"}>{s.active ? "On" : "Paused"}</span>
                </div>
                <p className="mt-2 text-[12.5px] text-muted-foreground">
                  {s.active && s.next_run ? `Next run ${ukWhen(s.next_run)}` : s.active ? "Next run not set yet" : "No run planned while paused"}
                  {last ? ` · Last run ${ukWhen(last.at)} (${runWord(last.status)})` : " · Not run yet"}
                </p>
                <div className="mt-3 flex flex-wrap gap-2">
                  <Button size="sm" disabled={busy === s.id} onClick={() => void toggle(s)}>{busy === s.id ? "Saving…" : s.active ? "Pause" : "Resume"}</Button>
                  {chat ? <Button size="sm" onClick={() => open(Number(chat))}>{last ? "Open the last run" : "Open its chat"}</Button> : null}
                </div>
              </div>
            );
          })}
          <div className="flex flex-wrap gap-2"><Button size="sm" onClick={() => onAsk("Every Monday at 8am send me my numbers summary")}>Add another in chat</Button><Button size="sm" onClick={onManage}>Manage in chat</Button></div>
        </>
      )}
    </Frame>
  );
}

export function AssistantsView({ onAsk, onManage }: { onAsk: (t: string) => void; onManage: () => void }) {
  const { items, err, load } = useList<Assistant>(`${A}/assistants`);
  return (
    <Frame kicker="My assistants" title="Helpers with their own job" lead="Each one is an AI helper you made in one sentence. Start a message with @Name to use it.">
      {err !== undefined ? <Failed error={err} retry={load} /> : items === null ? <Loading label="Loading your assistants…" /> : items.length === 0 ? (
        <div data-testid="asst-empty"><Empty title="No assistants yet" hint="Make one in a sentence, for example: “Make me an assistant that writes my reel hooks, short and punchy”."
          action={<Button size="sm" variant="primary" data-testid="asst-new" onClick={() => onAsk("Make me an assistant that writes my reel hooks, short and punchy")}>Make one in chat</Button>} /></div>
      ) : (
        <>
          {items.map((a) => (
            <div key={a.id} data-testid="asst-row" className="rounded-[14px] border border-border bg-card px-4 py-3">
              <p className="text-[14px] font-medium break-words">@{a.name}</p>
              {a.job ? <p className="mt-0.5 text-[12.5px] text-muted-foreground break-words">{a.job}</p> : null}
              <p className="mt-2 text-[12.5px] text-muted-foreground">{a.chats ? `${a.chats} ${a.chats === 1 ? "chat" : "chats"} so far` : "Not used yet"}</p>
              <div className="mt-3 flex flex-wrap gap-2">
                <Button size="sm" variant="primary" onClick={() => onAsk(`@${a.name} `)}>Use in chat</Button>
                {(a.starters ?? []).slice(0, 2).map((t) => <Button key={t} size="sm" onClick={() => onAsk(`@${a.name} ${t}`)}>{t}</Button>)}
              </div>
            </div>
          ))}
          <div className="flex flex-wrap gap-2"><Button size="sm" onClick={() => onAsk("Make me an assistant that ")}>Make another in chat</Button><Button size="sm" onClick={onManage}>Manage in chat</Button></div>
        </>
      )}
    </Frame>
  );
}
