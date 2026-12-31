import * as React from "react";
import { api, ApiError, type Me } from "@/lib/api";
import { Badge, Button, Card, Demo, Empty, ErrorBox, PageHeader, Skeleton, useAsync, useStaffSources } from "@/components/ui";
import { agentName, ago, n, titleCase, when } from "@/lib/format";
import { scrub, visibleLabel } from "@/lib/scrub";
import { cn } from "@/lib/utils";

interface Flag { group?: string; rule: string; match?: string; at?: number }
interface Cite { file?: string; line?: number; quote?: string; title?: string }
interface Meta {
  guardrail?: { blocked: boolean; flags: Flag[]; review?: Flag[] };
  citations?: Cite[]; critique?: { score: number; status: string; failing: string[] };
  ai_slot?: { status: string; token_budget: number; would_add?: string };
  delivery?: { ok?: boolean; sent?: boolean; text?: string; at?: number };
  delivery_held?: { state: string; text: string; at?: number; send_at?: number; action?: string };
  booking_status?: string; booking_id?: string; calendar?: string; reproposed_queue_id?: number;
  depends_on?: number; preview_only?: boolean; client_asset?: boolean; prospect_facing?: boolean; risk?: number; client?: string;
  // method_internal is deliberately absent: it names sources and is never rendered here.
}
export interface Item {
  id: number; run_id: number | null; agent: string; kind: string; channel: string; recipient: string; subject: string | null;
  body: string | null; meta: Meta; status: string; created: number | string; decided: number | string | null; decided_by: string | null; note: string | null; demo: number;
  to_label?: string;   // who it is for in plain words, or "No recipient yet"
  needs_recipient?: boolean; approve_disabled?: boolean; approve_disabled_reason?: string;   // audit 596beae5 item 3: a send addressed to nobody can't be approved
}
type Decided = Item & { delivery?: string; delivery_ok?: boolean; delivery_sent?: boolean; delivery_state?: string };
const HELD: Record<string, string> = {
  scheduled: "Scheduled", waiting: "Waiting for the owner", practice: "Practice: not sent", expired: "Not sent: time passed",
  unknown: "Unknown: check your Sent folder", cancelled: "Cancelled", saved: "Saved in your CRM", skipped: "Not sent", not_sent: "Not sent",
};

const STATUS: Record<string, [string, "neutral" | "ok" | "warn" | "bad"]> = {
  pending: ["Waiting for you", "warn"], blocked_guardrail: ["Held by copy rules", "bad"], approved: ["Approved", "ok"], rejected: ["Rejected", "neutral"],
};
/** The tabs never overlap, so their counts add up to All (v5 P2-1). */
const DECIDED = ["pending", "blocked_guardrail", "approved", "rejected"];
const FILTERS = [
  ["open", "Needs a decision", (i: Item) => i.status === "pending"],
  ["blocked_guardrail", "Held by copy rules", (i: Item) => i.status === "blocked_guardrail"],
  ["approved", "Approved", (i: Item) => i.status === "approved"],
  ["rejected", "Rejected", (i: Item) => i.status === "rejected"],
  ["other", "Closed", (i: Item) => !DECIDED.includes(i.status)],
  ["all", "All", () => true],
] as const;
type Counts = Record<"pending" | "blocked_guardrail" | "approved" | "rejected" | "other" | "all", number>;
const COUNT_KEY = { open: "pending", blocked_guardrail: "blocked_guardrail", approved: "approved", rejected: "rejected", other: "other", all: "all" } as const;
const ORDER = ["sales", "onboarding", "webinar_ops", "webinar_chain", "accountability", "fulfilment", "actions"];
const isOpen = (i: Item) => i.status === "pending" || i.status === "blocked_guardrail";
const isChange = (i: Item) => i.kind.endsWith("-change");
const isBooking = (i: Item) => i.kind === "calendar-book";
const isGoalChange = (i: Item) => i.kind === "goal-external-change";   // a real connected account, never the practice adapter
const ts = (x: number | string | null) => Number(x) || 0;
/** "show-up email/sms sequence" -> "Show-up email/SMS sequence" (sentence case, like the rest of the UI). */
const kindLabel = (k: string) => { const s = k.replace(/_/g, " ").replace(/\bmbang ai\b/gi, "MBang AI").replace(/\bsms\b/gi, "SMS"); return s.charAt(0).toUpperCase() + s.slice(1); };
/** Subjects of demo items start with "[DEMO]"; the DEMO pill already says it. */
const subj = (s: string | null) => scrub(s).replace(/\bmbang ai\b/gi, "MBang AI").replace(/^\[DEMO\]\s*/, "");

function hashParam(k: string) { return new URLSearchParams(location.hash.split("?")[1] ?? "").get(k); }
function setHashParam(k: string, v: string | null) {
  const [path, q] = location.hash.split("?"); const p = new URLSearchParams(q ?? "");
  if (v === null) p.delete(k); else p.set(k, v);
  history.replaceState(null, "", `${location.pathname}${path}${p.size ? `?${p}` : ""}`);
}

export default function Queue({ me }: { me: Me; go: (k: string) => void }) {
  const { data, error, loading, reload } = useAsync(() => api<Item[]>("/api/queue?limit=300"), []);
  const counts = useAsync(() => api<Counts>("/api/queue/counts").catch(() => null), []);   // one source for every tab; the list stops at 300
  const refresh = () => { reload(); counts.reload(); };
  const [filter, setFilter] = React.useState<string>(() => hashParam("show") ?? "open");
  const [sel, setSel] = React.useState<number | null>(() => Number(hashParam("item")) || null);
  const detailRef = React.useRef<HTMLDivElement>(null);
  const items = data ?? [];
  const pred = (FILTERS.find((f) => f[0] === filter) ?? FILTERS[0])[2];
  const shown = items.filter(pred).sort((a, b) => {
    const oa = ORDER.indexOf(a.agent), ob = ORDER.indexOf(b.agent);
    return (oa < 0 ? 99 : oa) - (ob < 0 ? 99 : ob) || Number(b.status === "blocked_guardrail") - Number(a.status === "blocked_guardrail") || b.id - a.id;
  });
  const groups = shown.reduce<[string, Item[]][]>((g, i) => { const last = g[g.length - 1]; if (last && last[0] === i.agent) last[1].push(i); else g.push([i.agent, [i]]); return g; }, []);
  const current = items.find((i) => i.id === sel) ?? shown[0] ?? null;
  const pick = (id: number) => { setSel(id); setHashParam("item", String(id)); if (matchMedia("(max-width: 1023px)").matches) requestAnimationFrame(() => detailRef.current?.scrollIntoView({ block: "start" })); };
  const choose = (f: string) => { setFilter(f); setHashParam("show", f === "open" ? null : f); setSel(null); setHashParam("item", null); };

  return (
    <>
      <PageHeader title="Approval queue"
        subtitle="Every draft waits here for your OK. Approve one and it goes out through the account you connected. With no account connected, or in practice mode, nothing is sent: it is marked ready for you to send by hand."
        actions={<div className="flex items-center gap-2">{items.length > 0 && items.every((i) => i.demo) && <Demo title="Every draft here is fictional demo data" />}<Button size="sm" onClick={refresh}>Refresh</Button></div>} />
      {loading && !data ? <div role="status" className="flex items-center gap-2 py-6"><span className="size-4 animate-spin rounded-full border-2 border-current border-t-transparent" />Loading approvals…</div> : error ? <ErrorBox error={error} /> : (
        <>
          <div role="tablist" aria-label="Filter by status" className="mb-4 flex flex-wrap gap-1.5">
            {FILTERS.map(([k, label, p]) => {
              const c = counts.data?.[COUNT_KEY[k]] ?? items.filter(p).length;
              if (k === "other" && !c && filter !== "other") return null;
              return (
                <button key={k} role="tab" aria-selected={filter === k} onClick={() => choose(k)}
                  className={cn("inline-flex h-8 items-center gap-2 rounded-[10px] px-3 text-[13px] ring-1 transition-colors", filter === k ? "bg-foreground text-background ring-foreground" : "bg-card text-foreground ring-border hover:bg-muted")}>
                  {label}<span className={cn("tabular-nums text-[12px]", filter === k ? "opacity-70" : "text-muted-foreground")}>{loading ? "–" : n(c)}</span>
                </button>
              );
            })}
          </div>
          <div className="grid grid-cols-1 items-start gap-4 lg:grid-cols-[minmax(300px,380px)_minmax(0,1fr)]">
            <Card className="p-0 lg:sticky lg:top-6 lg:max-h-[calc(100vh-3rem)] lg:overflow-y-auto">
              {loading ? <div className="grid gap-2 p-4">{[0, 1, 2, 3, 4].map((k) => <Skeleton key={k} className="h-14" />)}</div>
                : shown.length === 0 ? <div className="p-4"><Empty title={filter === "open" ? "Nothing needs a decision" : "Nothing here"} hint={filter === "open" ? "New drafts appear here when an agent runs." : "Try another filter."} /></div>
                : groups.map(([agent, rows]) => (
                  <div key={agent} className="border-b border-border last:border-b-0">
                    <p className="sticky top-0 z-[1] flex items-center justify-between bg-[var(--color-bg-secondary)] px-4 py-1.5 text-[11.5px] font-medium text-muted-foreground">
                      <span>{agentName(agent)}</span><span className="tabular-nums">{rows.length}</span>
                    </p>
                    <ul>
                      {rows.map((i) => (
                        <li key={i.id}>
                          <button onClick={() => pick(i.id)} aria-current={current?.id === i.id}
                            className={cn("grid w-full grid-cols-[minmax(0,1fr)] gap-1 border-l-2 px-4 py-2.5 text-left transition-colors", current?.id === i.id ? "border-l-foreground bg-muted" : "border-l-transparent hover:bg-muted/60")}>
                            <span className="flex items-center gap-2">
                              <span className="min-w-0 flex-1 truncate text-[13px] font-medium">{kindLabel(i.kind)}</span>
                              <Badge tone={(STATUS[i.status] ?? ["", "neutral"])[1]}>{(STATUS[i.status] ?? [titleCase(i.status)])[0]}</Badge>
                            </span>
                            <span className="flex items-center gap-2 text-[12px] text-muted-foreground">
                              <span className="min-w-0 flex-1 truncate">{subj(i.subject) || scrub(i.to_label ?? i.recipient).replace(/^[‘’'"]+/, "")}</span>
                              <span className="shrink-0 tabular-nums">{ago(ts(i.created))}</span>
                            </span>
                          </button>
                        </li>
                      ))}
                    </ul>
                  </div>
                ))}
            </Card>
            <div ref={detailRef} className="min-w-0 scroll-mt-4">
              {loading ? <Card><Skeleton className="h-64" /></Card>
                : current ? <Detail key={current.id} item={current} role={me.user.role} onDone={refresh} />
                : <Card><Empty title="Select a draft" hint="Pick an item on the left to read and decide on it." /></Card>}
            </div>
          </div>
        </>
      )}
    </>
  );
}

/** What happened to an approved message: sent (the provider accepted it), or held / waiting / practice / not sent, with Cancel send
 *  for a held email while its send time is still ahead. */
function SendState({ item, onDone }: { item: Item; onDone: () => void }) {
  const h = item.meta.delivery_held; const d = item.meta.delivery;
  const [busy, setBusy] = React.useState(false);
  const [msg, setMsg] = React.useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  if (!h && !d?.text) return null;
  const cancel = async () => {
    if (!confirm("Cancel this email? It won't be sent.")) return;
    setBusy(true); setMsg(null);
    try { await api(`/api/queue/${item.id}/cancel-send`, {}); setMsg({ tone: "ok", text: "Cancelled. This email won't be sent." }); onDone(); }
    catch (e) { setMsg({ tone: "bad", text: e instanceof Error ? e.message : "That didn't work; it's still scheduled." }); }
    setBusy(false);
  };
  const sent = !h && d?.sent !== false;
  const tone = sent ? "ok" : h?.state === "expired" || h?.state === "unknown" || h?.state === "not_sent" ? "bad" : "warn";
  return (
    <div data-testid="send-state" className="flex flex-wrap items-start justify-between gap-3 rounded-[12px] p-3.5 ring-1 ring-border">
      <div className="grid min-w-0 gap-1">
        <span><Badge tone={tone}>{sent ? "Sent" : HELD[h?.state ?? ""] ?? "Not sent"}</Badge></span>
        {h?.state === "scheduled" && h.send_at ? <p className="text-[13px] font-medium">Sends at {when(h.send_at)}</p> : null}
        <p className="break-words text-[12.5px] text-muted-foreground">{scrub(h?.text ?? d?.text ?? "")}</p>
        {msg && <p role="status" className={cn("text-[12.5px]", msg.tone === "bad" && "text-bad")}>{msg.text}</p>}
      </div>
      {h?.state === "scheduled" && (
        <Button size="sm" variant="danger" disabled={busy} onClick={() => void cancel()}>{busy ? "Cancelling…" : "Cancel send"}</Button>
      )}
    </div>
  );
}

/** A booking made through the one calendar port: which calendar it uses, whether it is booked, and Cancel as the rollback (owner). */
function BookingState({ item, role, onDone }: { item: Item; role: string; onDone: () => void }) {
  const [busy, setBusy] = React.useState(false);
  const [msg, setMsg] = React.useState<{ tone: "ok" | "bad"; text: string } | null>(null);
  const st = item.meta.booking_status;
  const cancel = async () => {
    if (!confirm("Cancel this booking? It is removed from the calendar.")) return;
    setBusy(true); setMsg(null);
    try { await api(`/api/queue/${item.id}/cancel-booking`, {}); setMsg({ tone: "ok", text: "Cancelled. The booking was removed from the calendar." }); onDone(); }
    catch (e) { setMsg({ tone: "bad", text: e instanceof Error ? e.message : "That didn't work; the booking is still there." }); }
    setBusy(false);
  };
  const label = st === "booked" ? "Booked" : st === "cancelled" ? "Cancelled" : st === "slot_taken" ? "Time was taken" : "Not booked yet";
  const tone = st === "booked" ? "ok" : st === "slot_taken" ? "bad" : "neutral";
  return (
    <div data-testid="booking-state" className="flex flex-wrap items-start justify-between gap-3 rounded-[12px] p-3.5 ring-1 ring-border">
      <div className="grid min-w-0 gap-1">
        <span className="flex flex-wrap items-center gap-2"><Badge tone={tone}>{label}</Badge>{item.demo ? <Demo /> : null}</span>
        <p className="text-[13px] font-medium">{scrub(item.channel)}</p>
        <p className="break-words text-[12.5px] text-muted-foreground">
          {item.demo ? "Demo calendar: bookings are practice only. Nobody is invited and nothing is sent."
            : "Approving creates the event on this calendar and emails the invite. Nothing is booked before that."}
          {st === "slot_taken" ? " That time was taken before approval, so nothing was booked; a new time is waiting for a decision." : ""}
        </p>
        {msg && <p role="status" className={cn("text-[12.5px]", msg.tone === "bad" && "text-bad")}>{msg.text}</p>}
      </div>
      {st === "booked" && role === "owner" && (
        <Button size="sm" variant="danger" disabled={busy} onClick={() => void cancel()}>{busy ? "Cancelling…" : "Cancel booking"}</Button>
      )}
    </div>
  );
}

function Detail({ item, role, onDone }: { item: Item; role: string; onDone: () => void }) {
  const showSources = useStaffSources();
  const [body, setBody] = React.useState(item.body ?? "");
  const [note, setNote] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [result, setResult] = React.useState<{ tone: "ok" | "bad" | "neutral"; text: string } | null>(null);
  const [err, setErr] = React.useState<unknown>();
  const edited = body !== (item.body ?? "");
  const g = item.meta.guardrail; const blocked = item.status === "blocked_guardrail";
  const ownerOnly = (isChange(item) || isBooking(item)) && role !== "owner";
  const open = isOpen(item);
  const [instr, setInstr] = React.useState("");
  const [revBusy, setRevBusy] = React.useState(false);
  const revise = async () => {
    if (!instr.trim()) { setResult({ tone: "bad", text: "Type what to change first." }); return; }
    setRevBusy(true); setResult(null);
    try {
      const r = await api<Item & { meta: Meta & { ai_revised?: { summary?: string } } }>(`/api/queue/${item.id}/revise`, { instruction: instr.trim() });
      setBody(r.body ?? ""); setInstr("");
      setResult({ tone: "ok", text: `Rewritten with AI. ${r.meta.ai_revised?.summary ? scrub(r.meta.ai_revised.summary) + " " : ""}Still a draft: nothing is sent until you approve. Undo brings back the earlier text.` });
    } catch (e) { setResult({ tone: "bad", text: e instanceof ApiError || e instanceof Error ? e.message : "That didn't work, so nothing changed." }); }
    setRevBusy(false);
  };

  const decide = async (decision: "approved" | "rejected") => {
    setBusy(true); setErr(undefined); setResult(null);
    try {
      const r = await api<Decided>(`/api/queue/${item.id}/decide`, { decision, note: note || undefined, ...(edited && !isChange(item) ? { body } : {}) });
      if (r.status === "blocked_guardrail") setResult({ tone: "bad", text: "Still held: the copy rules flagged the edited text. Change the highlighted wording and try again." });
      else if (decision === "rejected") setResult({ tone: "neutral", text: "Rejected. The draft stays here for the record." });
      else if (r.delivery && !isChange(item)) setResult({ tone: r.delivery_ok === false ? "bad" : r.delivery_sent ? "ok" : "neutral", text: `Approved. ${visibleLabel(scrub(r.delivery)).replace(/Applied on the MOCK [^:]+: .*/i, "Practice action completed. Nothing was sent.")}` });
      else setResult({ tone: "ok", text: isGoalChange(item) ? "Approved. Running now: the goal carries out exactly this change and reads it back; see Goals for the result." : isChange(item) ? "Approved. The change ran on the practice account and can be reverted from Actions." : "Approved. Nothing was sent: the message is ready to send by hand." });
      onDone();
    } catch (e) { setErr(e instanceof ApiError && e.status === 403 ? new Error("Only the owner can approve changes to an ad account.") : e); }
    finally { setBusy(false); }
  };

  return (
    <Card className="p-0">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-border px-5 py-4">
        <div className="min-w-0">
          <p className="text-[12px] text-muted-foreground">{agentName(item.agent)} · {kindLabel(item.kind)}</p>
          <h2 className="mt-0.5 text-[16px] font-semibold tracking-[-0.01em] break-words">{subj(item.subject) || kindLabel(item.kind)}</h2>
        </div>
        <div className="flex items-center gap-1.5">
          {item.demo ? <Demo /> : null}
          <Badge tone={(STATUS[item.status] ?? ["", "neutral"])[1]}>{(STATUS[item.status] ?? [titleCase(item.status)])[0]}</Badge>
        </div>
      </header>

      <dl className="grid grid-cols-1 gap-x-6 gap-y-2 border-b border-border px-5 py-3 text-[13px] sm:grid-cols-2">
        <Field k="To" v={scrub(item.to_label ?? item.recipient).replace(/^[‘’'"]+/, "") || "No recipient yet"} wide />
        <Field k="Channel" v={item.channel?.replace(/_/g," ").replace(/^./, c => c.toUpperCase())} />
        <Field k="Drafted" v={when(ts(item.created))} />
        {item.decided ? <Field k="Decided" v={`${when(ts(item.decided))}${item.decided_by ? ` by ${item.decided_by}` : ""}`} /> : <Field k="Decided" v="Waiting for you" />}
        {item.meta.depends_on ? <Field k="Comes after" v="An earlier draft in this queue" /> : null}
        {item.meta.risk !== undefined ? <Field k="Student risk" v={String(item.meta.risk)} /> : null}
      </dl>

      <div className="grid gap-4 px-5 py-4">
        {isBooking(item) && <BookingState item={item} role={role} onDone={onDone} />}
        {item.status === "approved" && <SendState item={item} onDone={onDone} />}
        {blocked && g?.flags?.length ? (
          <div role="alert" className="rounded-[12px] border border-[color-mix(in_oklab,var(--bad)_30%,var(--border))] bg-[color-mix(in_oklab,var(--bad)_5%,transparent)] p-3.5">
            <p className="text-[13px] font-semibold text-bad">Held by the copy rules</p>
            <p className="mt-0.5 text-[12.5px] text-muted-foreground">This draft can't be approved as written. Edit the wording below; the rules check it again when you approve.</p>
            <ul className="mt-2.5 grid gap-1.5">
              {g.flags.map((f, k) => <li key={k} className="text-[13px]"><span className="font-medium">{scrub(f.rule)}</span>{f.match ? <> · <Context body={item.body ?? ""} match={f.match} /></> : null}</li>)}
            </ul>
          </div>
        ) : null}
        {!blocked && g?.review?.length ? (
          <div className="rounded-[12px] border border-[color-mix(in_oklab,var(--warn)_30%,var(--border))] bg-[color-mix(in_oklab,var(--warn)_6%,transparent)] p-3.5">
            <p className="text-[13px] font-semibold">Check before approving</p>
            <p className="mt-0.5 text-[12.5px] text-muted-foreground">A deadline or limited capacity with no stated reason. Approve only if it's real; better, add why it exists.</p>
            <ul className="mt-2 grid gap-1">{g.review.map((f, k) => <li key={k} className="text-[13px]"><Context body={item.body ?? ""} match={f.match ?? ""} /></li>)}</ul>
          </div>
        ) : null}
        {isChange(item) && (
          <p className="border-l-2 border-rule pl-4 py-3 text-[12.5px] text-muted-foreground">
            {isGoalChange(item) ? <>This is a change to a connected account, not a message. Approving allows exactly the change below on that account and nothing else; the goal then reads it back.</> : <>This is a change to an ad account, not a message. Approving runs it on the <span className="font-medium text-foreground">practice account</span> only, and it can be reverted. {ownerOnly && "Only the owner can approve it."}</>}
          </p>
        )}

        <label className="grid gap-1.5">
          <span className="flex items-center justify-between text-[12px] font-medium text-muted-foreground">
            <span>{isChange(item) ? "What will change" : "Draft"}</span>
            {edited && <span className="font-normal">Edited · <button className="underline underline-offset-2" onClick={() => setBody(item.body ?? "")}>undo</button></span>}
          </span>
          <textarea value={scrub(body)} onChange={(e) => setBody(e.target.value)} readOnly={!open || isChange(item)} spellCheck
            rows={Math.min(18, Math.max(5, Math.ceil((body.length || 1) / 80) + (body.match(/\n/g)?.length ?? 0)))}
            className={cn("w-full resize-y rounded-[12px] bg-card px-3 py-2.5 text-[13.5px] leading-[1.6] ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)]", (!open || isChange(item)) && "bg-[var(--color-bg-secondary)] text-foreground/90")} />
        </label>

        {open && !isChange(item) && (
          <div data-testid="customise-ai" className="grid gap-2 rounded-[12px] p-3 ring-1 ring-[color-mix(in_oklab,var(--signal)_30%,var(--border))]">
            <span className="text-[12px] font-medium text-muted-foreground">Customise with AI</span>
            <div className="flex flex-wrap gap-2">
              <input value={instr} onChange={(e) => setInstr(e.target.value)} maxLength={800} aria-label="What to change in this draft" placeholder="e.g. shorter, warmer, end with one question"
                onKeyDown={(e) => { if (e.key === "Enter") void revise(); }}
                className="h-8 min-w-0 flex-1 basis-56 rounded-[10px] bg-card px-2.5 text-[13px] ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)]" />
              <Button size="sm" variant="default" disabled={revBusy} onClick={() => void revise()}>{revBusy ? "Rewriting…" : "Rewrite with AI"}</Button>
            </div>
          </div>
        )}
        {(item.meta.critique || item.meta.ai_slot) && (
          <div className="flex flex-wrap gap-2 text-[12px] text-muted-foreground">
            {item.meta.critique && <Badge tone={item.meta.critique.status === "pass" ? "ok" : "warn"}>Self-check {item.meta.critique.score}/100</Badge>}
            {item.meta.critique?.failing?.map((f) => <Badge key={f} tone="warn">{scrub(f)}</Badge>)}
            {item.meta.ai_slot && item.meta.ai_slot.token_budget === 0 && <span title={scrub(item.meta.ai_slot.would_add)}>AI rewrite off (no budget)</span>}
          </div>
        )}

        {showSources && item.meta.citations?.length ? (
          <details className="border-y border-rule group">
            <summary className="flex cursor-pointer list-none items-center justify-between px-3.5 py-2.5 text-[13px] font-medium">
              <span>Based on {item.meta.citations.length} passage{item.meta.citations.length === 1 ? "" : "s"} from your material</span>
              <span className="text-muted-foreground transition-transform group-open:rotate-90" aria-hidden>›</span>
            </summary>
            <ol className="grid gap-2.5 border-t border-border px-3.5 py-3">
              {item.meta.citations.map((c, k) => (
                <li key={k} className="text-[12.5px]">
                  <p className="font-medium">{scrub(c.title) || "Source"}{c.line ? <span className="font-normal text-muted-foreground"> · line {c.line}</span> : null}</p>
                  {c.quote && <p className="mt-0.5 border-l-2 border-border pl-2.5 text-muted-foreground">{scrub(c.quote)}</p>}
                </li>
              ))}
            </ol>
          </details>
        ) : null}

        {item.note ? <p className="text-[12.5px] text-muted-foreground">Note: {item.note}</p> : null}
        {err !== undefined && <ErrorBox error={err} />}
        {result && <p role="status" className={cn("rounded-[12px] px-3 py-2 text-[13px] ring-1", result.tone === "ok" ? "text-ok ring-[color-mix(in_oklab,var(--ok)_30%,var(--border))]" : result.tone === "bad" ? "text-bad ring-[color-mix(in_oklab,var(--bad)_30%,var(--border))]" : "text-muted-foreground ring-border")}>{result.text}</p>}
      </div>

      {open && !ownerOnly && (
        <footer className="flex flex-wrap items-center gap-2 border-t border-border bg-[var(--color-bg-secondary)] px-5 py-3 rounded-b-[14px]">
          <input value={note} onChange={(e) => setNote(e.target.value)} placeholder="Note (optional)" aria-label="Decision note"
            className="h-8 min-w-0 flex-1 basis-48 rounded-[10px] bg-card px-2.5 text-[13px] ring-1 ring-border outline-none focus:ring-2 focus:ring-[var(--color-focus)]" />
          <Button size="sm" variant="ghost" disabled={busy} onClick={() => decide("rejected")}>Reject</Button>
          {item.needs_recipient && <span data-testid="needs-recipient" className="rounded-[10px] px-2 py-1 text-[12.5px] text-bad ring-1 ring-[color-mix(in_oklab,var(--bad)_30%,var(--border))]">Needs a recipient</span>}
          <Button size="sm" variant="primary" disabled={busy || (blocked && !edited) || !!item.approve_disabled}
            title={item.approve_disabled ? "This draft needs a recipient before it can be approved" : blocked && !edited ? "Edit the flagged wording first" : undefined} onClick={() => decide("approved")}>
            {isChange(item) ? "Approve change" : edited ? "Approve with edits" : "Approve"}
          </Button>
        </footer>
      )}
    </Card>
  );
}

function Field({ k, v, wide }: { k: string; v: React.ReactNode; wide?: boolean }) {
  return <div className={cn("flex min-w-0 gap-2", wide && "sm:col-span-2")}><dt className="w-24 shrink-0 text-muted-foreground">{k}</dt><dd className="min-w-0 break-words">{v}</dd></div>;
}

/** Shows the flagged phrase with a few words either side, so the reviewer can find it in the draft. */
function Context({ body, match }: { body: string; match: string }) {
  const at = body.toLowerCase().indexOf(match.toLowerCase());
  if (at < 0) return <q className="text-muted-foreground">{match}</q>;
  const start = Math.max(0, at - 48), end = at + match.length + 48;
  const pre = body.slice(start, at).replace(start && /\S/.test(body[start-1]) ? /^\S*\s*/ : /^$/, "");
  const post = body.slice(at + match.length, end).replace(end < body.length && /\S/.test(body[end]) ? /\s*\S*$/ : /$/, "");
  return <span className="text-muted-foreground">{at > 48 && "…"}{scrub(pre)}<mark className="rounded-[3px] bg-[color-mix(in_oklab,var(--bad)_14%,transparent)] px-0.5 text-foreground">{body.slice(at, at + match.length)}</mark>{scrub(post)}{post.length === 48 && "…"}</span>;
}
