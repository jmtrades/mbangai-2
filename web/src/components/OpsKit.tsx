/* Ops kit: the shared pieces behind the ops screens (views/Ops*.tsx) that drive the /api/ops/... routes (operator_ai/api_ops.py,
   contract: docs/API_OPS_CONTRACT.md). A screen is a list of panels declared as data: a list read, single-object views and actions,
   each naming the exact route. Everything shown comes from the API response: no sample numbers, no invented values.
   Honest states: an empty list says so; anything that lands in the approval queue reads "Waiting for approval" with a link to the
   queue; BLOCKED / refused reasons are shown word for word; 400/403/404/409 become plain messages. No product name is spelled here. */
import * as React from "react";
import { api, send, ApiError, when, type Me } from "@/lib/api";
import { useRead } from "@/lib/useRead";
import { Badge, Button, Empty, Skeleton, ErrorBox } from "@/components/ui";
import { Input, Select, TextArea, Tabs } from "@/components/form";
import { cn } from "@/lib/utils";

export type Role = "ops_owner" | "ops_lead" | "ops_member";
export type FieldT = "text" | "long" | "number" | "int" | "list" | "bool" | "json" | "select";
export interface OpsField {
  k: string;                 // body key; dots nest ("member.offer"); {k} in the path fills that path segment
  label: string;
  t?: FieldT;
  req?: boolean;
  clientPicker?: boolean;
  opts?: string[];           // select options
  hint?: string;
  dflt?: string | boolean;
  q?: boolean;               // query-string parameter instead of body
  fixed?: unknown;           // sent as-is, never shown (e.g. a refund scope)
}
export interface OpsAction {
  id: string;
  label: string;
  method: "GET" | "POST" | "PUT";
  path: string;              // "/api/ops/..." with {param} segments; a {param} with no field takes the selected item's id
  fields?: OpsField[];
  role?: Role;               // hidden for roles that can't use it (the server still enforces it)
  outgoing?: boolean;        // creates an approval-queue draft: says so before the tap
  needsPick?: boolean;       // only makes sense with an item selected from the list
  note?: string;
}
export interface OpsList {
  path: string;              // GET route returning a list
  pick?: string;             // where the array lives in the response (default "items")
  title?: (x: Rec) => string;
  sub?: (x: Rec) => string;
  empty: string;             // what an empty list means, in plain words
  emptyHint?: string;
  query?: OpsField[];        // fields that shape the list read (query-string)
}
export interface OpsView { path: string; label: string; empty404?: string; emptyNull?: string; role?: Role; needsPick?: boolean; fields?: OpsField[] }
export interface OpsPanel { key: string; label: string; role: Role; intro: string; list?: OpsList; views?: OpsView[]; actions: OpsAction[] }
export type Rec = Record<string, unknown>;

export const QUEUE_HREF = "#/queue";
const has = (me: Me, r?: Role) => !r || me.features.includes(r);

/* ------------------------------------------------------------------ requests */
function fillPath(path: string, vals: Record<string, unknown>, picked?: string): string {
  return path.replace(/\{(\w+)\}/g, (_m, k: string) => {
    const v = vals[k] ?? picked;
    if (v === undefined || v === null || String(v).trim() === "") throw new ApiError(400, `Choose or enter ${k.replace(/_/g, " ")} first`);
    return encodeURIComponent(String(v).trim());
  });
}
function setDeep(o: Rec, key: string, v: unknown) {
  const parts = key.split("."); let cur = o;
  for (const p of parts.slice(0, -1)) { if (typeof cur[p] !== "object" || cur[p] === null) cur[p] = {}; cur = cur[p] as Rec; }
  cur[parts[parts.length - 1]] = v;
}
/** Form values -> { path values, query, body }. Empty optional fields are left out so the server's defaults apply. */
export function buildRequest(path: string, fields: OpsField[] = [], raw: Record<string, string | boolean>, picked?: string) {
  const pathVals: Record<string, unknown> = {}; const query = new URLSearchParams(); const body: Rec = {};
  for (const f of fields) {
    if (f.fixed !== undefined) { if (f.q) query.set(f.k, String(f.fixed)); else setDeep(body, f.k, f.fixed); continue; }
    const r = raw[f.k];
    const t = f.t ?? "text";
    if (t === "bool") { const b = typeof r === "boolean" ? r : f.dflt === true; if (f.q) query.set(f.k, String(b)); else setDeep(body, f.k, b); continue; }
    const s = typeof r === "string" ? r.trim() : "";
    if (!s) { if (f.req) throw new ApiError(400, `${f.label} is required`); continue; }
    let v: unknown = s;
    if (t === "number" || t === "int") {
      const n = Number(s);
      if (!Number.isFinite(n) || (t === "int" && !Number.isInteger(n))) throw new ApiError(400, `${f.label} must be ${t === "int" ? "a whole number" : "a number"}`);
      v = n;
    } else if (t === "list") v = s.split(/\n|,/).map((x) => x.trim()).filter(Boolean);
    else if (t === "json") { try { v = JSON.parse(s); } catch { throw new ApiError(400, `${f.label} must be valid JSON`); } }
    if (path.includes(`{${f.k}}`)) pathVals[f.k] = v;
    else if (f.q) query.set(f.k, String(v));
    else setDeep(body, f.k, v);
  }
  const url = fillPath(path, pathVals, picked);
  const qs = query.toString();
  return { url: qs ? `${url}?${qs}` : url, body };
}
export async function runAction<T = unknown>(a: Pick<OpsAction, "method" | "path" | "fields">, raw: Record<string, string | boolean>, picked?: string, signal?: AbortSignal): Promise<T> {
  const { url, body } = buildRequest(a.path, a.fields, raw, picked);
  if (a.method === "GET") return api<T>(url, undefined, undefined, signal);
  if (a.method === "PUT") return send<T>("PUT", url, body);
  return api<T>(url, body);
}

/* ------------------------------------------------------------------ errors */
/** The API's own reason, framed by what the status means. Never a stack trace, never "something went wrong". */
export function explain(e: unknown): { title: string; detail: string } {
  if (e instanceof ApiError) {
    const d = e.message;
    switch (e.status) {
      case 0: return { title: "Can't reach the server", detail: d };
      case 400: return { title: "Not accepted", detail: d };
      case 401: return { title: "Sign in first", detail: "Your session ended. Sign in again to continue." };
      case 403: return { title: "Not available for your role", detail: d };
      case 404: return { title: "Not found", detail: "Nothing with that id in your workspace (or it belongs to someone else)." };
      case 409: return { title: "Not allowed in its current state", detail: d };
      case 422: return { title: "Not accepted", detail: "A required value is missing or has the wrong type." };
      case 413: return { title: "Too large", detail: d };
      default: return { title: `Error ${e.status}`, detail: d };
    }
  }
  return { title: "Error", detail: e instanceof Error ? e.message : String(e) };
}
export function OpsError({ error }: { error: unknown }) {
  const x = explain(error);
  return (
    <div role="alert" className="border-l-2 border-bad bg-[color-mix(in_oklab,var(--bad)_6%,transparent)] px-4 py-3 text-[13.5px]">
      <p className="font-medium text-bad">{x.title}</p>
      <p className="mt-0.5 text-foreground [overflow-wrap:anywhere]">{x.detail}</p>
    </div>
  );
}

/* ------------------------------------------------------------------ honest result states */
const isObj = (v: unknown): v is Rec => !!v && typeof v === "object" && !Array.isArray(v);
/** Approval-queue gates anywhere at the top of a response (the Gate object itself, or under "queue"). */
export function gatesIn(r: unknown): Rec[] {
  if (!isObj(r)) return [];
  const out: Rec[] = [];
  if ("queue_id" in r && r.executed === false) out.push(r);
  if (isObj(r.queue) && "queue_id" in r.queue) out.push(r.queue);
  if (Array.isArray(r.queued) && r.queued.length && r.queued.every((x) => typeof x === "number")) out.push({ queue_id: r.queued.join(", "), status: "pending", note: typeof r.status === "string" ? r.status : "" });
  if (isObj(r.action) && (r.status === "awaiting" || r.action.status === "awaiting")) out.push({ queue_id: r.action.id ?? "", status: "awaiting", note: "Waiting for the owner's tap. Nothing is exported until then." });
  return out;
}
const asText = (v: unknown) => (typeof v === "string" ? v : JSON.stringify(v));
/** BLOCKED / refused / needs-a-person reasons, verbatim from the API. */
export function blockedIn(r: unknown): { label: string; reasons: string[] } | null {
  if (!isObj(r)) return null;
  const st = typeof r.status === "string" ? r.status : "";
  const flagged = st.toUpperCase() === "BLOCKED" || ["blocked", "refused", "needs_human", "returned_for_completion"].includes(st) || r.blocked === true
    || (Array.isArray(r.blocked) && r.blocked.length > 0) || r.suppressed === true || r.ok === false || r.accepted === false || r.queue === null && "blocked" in r;
  if (!flagged) return null;
  const reasons: string[] = [];
  for (const k of ["reason", "reasons", "why", "blocked", "missing", "problems", "violations", "note", "message"]) {
    const v = r[k];
    if (v === undefined || v === null || v === true || v === false || v === "") continue;
    if (Array.isArray(v)) v.forEach((x) => reasons.push(asText(x))); else reasons.push(asText(v));
  }
  return { label: st ? st.replace(/_/g, " ").toLowerCase() : r.suppressed ? "suppressed" : "not done", reasons };
}
export function ResultBanners({ r }: { r: unknown }) {
  const gates = gatesIn(r); const bl = blockedIn(r);
  const unknowns = isObj(r) && Array.isArray(r.unknowns) ? r.unknowns : [];
  return (
    <>
      {gates.map((g, i) => {
        const held = g.status === "blocked_guardrail";
        return (
          <div key={i} role="status" data-testid="ops-gate" className={cn("mb-3 border-l-2 px-4 py-3 text-[13.5px]", held ? "border-warn bg-[color-mix(in_oklab,var(--warn)_8%,transparent)]" : "border-signal bg-[color-mix(in_oklab,var(--signal)_7%,transparent)]")}>
            <p className="font-medium">{held ? "Held by the guardrail: edit it in the approval queue" : "Waiting for approval"}{g.queue_id !== "" && g.queue_id !== undefined ? ` · queue item ${String(g.queue_id)}` : ""}</p>
            <p className="mt-0.5 text-muted-foreground">{typeof g.note === "string" && g.note ? g.note : "Nothing is sent, charged, posted or published until a person approves it."}</p>
            <a href={QUEUE_HREF} className="mt-1.5 inline-block font-medium text-signal underline underline-offset-2">Open the approval queue</a>
          </div>);
      })}
      {bl && (
        <div role="alert" data-testid="ops-blocked" className="mb-3 border-l-2 border-warn bg-[color-mix(in_oklab,var(--warn)_8%,transparent)] px-4 py-3 text-[13.5px]">
          <p className="font-medium text-warn first-letter:uppercase">{bl.label}</p>
          {bl.reasons.length ? <ul className="mt-1 grid gap-0.5">{bl.reasons.map((x, i) => <li key={i} className="[overflow-wrap:anywhere]">{metricWords(x)}</li>)}</ul> : <p className="mt-0.5 text-muted-foreground">The server gave no further reason.</p>}
        </div>)}
      {unknowns.length > 0 && (
        <div role="note" className="mb-3 border-l-2 border-rule px-4 py-2 text-[13px]">
          <p className="font-medium">Not known yet</p>
          <ul className="mt-1 grid gap-0.5 text-muted-foreground">{unknowns.slice(0, 30).map((x, i) => <li key={i} className="[overflow-wrap:anywhere]">{metricWords(asText(x))}</li>)}</ul>
        </div>)}
    </>
  );
}

/* ------------------------------------------------------------------ readable result tree */
const HIDE = new Set(["tenant", "tenant_key", "client_id"]);
export const metricWords = (v: string) => /https?:\/\/|\/(?:s|api)\//.test(v) ? v : v.replace(/\bcl_[\w-]+/g, "Client").replace(/\bno (\w+) record in (\w+)/gi, (_, metric, period) => "No " + metric + " recorded " + (({day: "today", month_to_date: "for this month", rolling_90d: "in the last 90 days"} as Record<string,string>)[period] || "for " + period)).replace(/month_to_date\./g, "Month-to-date ").replace(/rolling_90d\./g, "90-day ").replace(/\btoday\./g, "Today ").replace(/\bweek_to_date\./g, "Week-to-date ").replace(/\bday\./g, "Daily ").replace(/^(?:numerator|denominator) (?:has no record|is zero).*$/i, "Not enough data recorded yet to calculate this rate.").replace(/_/g, " ");
const human = (k: string) => metricWords(k.replace(/^sop$/i, "process_steps").replace(/_ts$/, " date")).replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase());
const TIME_KEYS = /^(created|updated|at|ts|.*_ts|decided|finished|started)$/;
/** QA audit D9: a stored value that is an internal word ("quick_resource", "needs_human", "BLOCKED") is shown in plain words.
 *  Only a bare identifier is changed; a sentence, a link, an email or a name passes through untouched. */
export const plain = (s: string) => (/^[a-z][a-z0-9]*(?:_[a-z0-9]+)+$/.test(s) ? s.replace(/_/g, " ") : /^(?:BLOCKED|REFUSED|PENDING|READY|DONE|DRAFT|FAILED|QUEUED|APPROVED|REJECTED)$/.test(s) ? s.toLowerCase() : s);
/** A value the member chose or has to type back (a key, an id, a name, a link) is always shown exactly as stored. */
const AS_STORED = /^(?:client|id|key|magnet|slug|ref|code|token|workflow|wf|name|title|url|link|email|recipient|keyword|location)$|_(?:id|key|ref|code|url)$/;
const isReportValue = (v: unknown): v is string => typeof v === "string" && /(?:month_to_date|rolling_90d|day|today|week_to_date)\.|^(?:numerator|denominator) |\brecord in |\bcl_/i.test(v);
function Leaf({ k, v }: { k?: string; v: unknown }) {
  if (v === null || v === undefined) return <span className="text-muted-foreground">not recorded</span>;
  if (typeof v === "boolean") return <span>{v ? "yes" : "no"}</span>;
  if (typeof v === "number") return <span className="tabular-nums">{k && TIME_KEYS.test(k) && v > 1e9 ? when(v) : v.toLocaleString("en-GB")}</span>;
  if (typeof v === "string" && /^\d{4}-\d\d-\d\dT/.test(v) && Number.isFinite(Date.parse(v))) return <span>{new Date(v).toLocaleString("en-GB")}</span>;
  if (isReportValue(v)) return <span>{metricWords(v)}</span>;
  const s = k && AS_STORED.test(k) ? String(v) : plain(String(v));
  return <span className={cn("[overflow-wrap:anywhere]", s.length > 90 && "block whitespace-pre-wrap")}>{s}</span>;
}
export function Tree({ v, depth = 0 }: { v: unknown; depth?: number }) {
  if (!isObj(v) && !Array.isArray(v)) return <Leaf v={v} />;
  if (Array.isArray(v)) {
    if (!v.length) return <span className="text-muted-foreground">none</span>;
    if (v.every((x) => !isObj(x) && !Array.isArray(x))) return <span className="[overflow-wrap:anywhere]">{v.map((x) => (x === null ? "not recorded" : isReportValue(x) ? metricWords(x) : plain(String(x)))).join(", ")}</span>;
    if (depth > 4) return <span className="text-muted-foreground">{v.length} items</span>;
    return (
      <ol className="grid gap-2">
        {v.slice(0, 60).map((x, i) => <li key={i} className="rounded-[10px] bg-[color-mix(in_oklab,var(--foreground)_3%,transparent)] px-3 py-2"><Tree v={x} depth={depth + 1} /></li>)}
        {v.length > 60 && <li className="text-[12px] text-muted-foreground">and {v.length - 60} more</li>}
      </ol>);
  }
  const keys = Object.keys(v).filter((k) => !HIDE.has(k));
  if (!keys.length) return <span className="text-muted-foreground">empty</span>;
  if (depth > 4) return <span className="text-muted-foreground">{keys.length} fields</span>;
  return (
    <dl className="grid gap-x-4 gap-y-1.5 sm:grid-cols-[minmax(8rem,14rem)_minmax(0,1fr)]">
      {keys.map((k) => (
        <React.Fragment key={k}>
          <dt className="text-[12px] font-medium text-muted-foreground [overflow-wrap:anywhere]">{human(k)}</dt>
          <dd className="min-w-0 text-[13px]">{isObj(v[k]) || Array.isArray(v[k]) ? <Tree v={v[k]} depth={depth + 1} /> : <Leaf k={k} v={v[k]} />}</dd>
        </React.Fragment>))}
    </dl>);
}
export function Result({ r }: { r: unknown }) {
  if (r === null || r === undefined) return <Empty title="Nothing recorded yet" hint="The server returned no record for this." />;
  return <div data-testid="ops-result" className="min-w-0"><ResultBanners r={r} /><Tree v={r} /></div>;
}

/* ------------------------------------------------------------------ forms */
function ClientPicker({id, value, change}: {id: string; value: string; change: (v: string) => void}) {
  const {data, error, reload} = useRead(signal => api<{clients: {id: string; name: string}[]}>("/api/assistant/clients", undefined, undefined, signal), []);
  if (error !== undefined) return <ErrorBox error={error} onRetry={reload} />;
  return <Select id={id} required value={value} onChange={e => change(e.target.value)} disabled={!data}>
    <option value="">{!data ? "Loading clients…" : data.clients.length ? "Choose a client" : "Add a client first"}</option>
    {data?.clients.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
  </Select>;
}

function FieldInput({ f, value, onChange, idp }: { f: OpsField; value: string | boolean | undefined; onChange: (v: string | boolean) => void; idp: string }) {
  const id = `${idp}-${f.k.replace(/\W/g, "_")}`; const t = f.t ?? "text";
  const hintId = f.hint ? `${id}-hint` : undefined;
  if (t === "bool") return (
    <label htmlFor={id} className="flex min-h-10 items-center gap-2 text-[13px]">
      <input id={id} type="checkbox" className="h-4 w-4" checked={typeof value === "boolean" ? value : f.dflt === true} onChange={(e) => onChange(e.target.checked)} />
      {f.label}{f.hint && <span className="text-[12px] text-muted-foreground">· {f.hint}</span>}
    </label>);
  return (
    <div className={cn("grid min-w-0 gap-1.5 text-[12px] font-medium text-muted-foreground", (t === "long" || t === "json" || t === "list") && "sm:col-span-2")}>
      <label htmlFor={id}>{f.label}{f.req && <span aria-hidden> *</span>}</label>
      {f.clientPicker ? <ClientPicker id={id} value={String(value ?? "")} change={onChange} /> : t === "select" ? (
        <Select id={id} aria-describedby={hintId} value={typeof value === "string" ? value : (f.dflt as string) ?? ""} onChange={(e) => onChange(e.target.value)}>
          {!f.req && <option value="">(not set)</option>}
          {(f.opts ?? []).map((o) => <option key={o} value={o}>{o.replace(/_/g, " ")}</option>)}
        </Select>
      ) : t === "long" || t === "json" || t === "list" ? (
        <TextArea id={id} aria-describedby={hintId} rows={t === "json" ? 5 : 3} required={f.req} value={typeof value === "string" ? value : ""} onChange={(e) => onChange(e.target.value)}
          className={t === "json" ? "font-mono text-[12.5px]" : undefined} spellCheck={t !== "json"} />
      ) : (
        <Input id={id} aria-describedby={hintId} required={f.req} inputMode={t === "number" || t === "int" ? "decimal" : undefined} value={typeof value === "string" ? value : ""} onChange={(e) => onChange(e.target.value)} />
      )}
      {f.hint && <span id={hintId} className="font-normal">{f.hint}</span>}
    </div>);
}

function ActionBox({ a, picked, onDone }: { a: OpsAction; picked?: string; onDone: () => void }) {
  const [vals, setVals] = React.useState<Record<string, string | boolean>>(() => Object.fromEntries((a.fields ?? []).filter((f) => typeof f.dflt === "string").map((f) => [f.k, f.dflt as string])));
  const [busy, setBusy] = React.useState(false); const [res, setRes] = React.useState<unknown>(); const [err, setErr] = React.useState<unknown>();
  const idp = React.useId();
  const shown = (a.fields ?? []).filter((f) => f.fixed === undefined);
  const blockedByPick = a.needsPick && !picked;
  const go = async (e: React.FormEvent) => {
    e.preventDefault(); setBusy(true); setErr(undefined); setRes(undefined);
    try { setRes(await runAction(a, vals, picked)); onDone(); } catch (x) { setErr(x); } finally { setBusy(false); }
  };
  return (
    <details className="group rounded-[14px] ring-1 ring-border open:pb-4">
      <summary className="flex min-h-11 cursor-pointer list-none items-center justify-between gap-3 rounded-[14px] px-4 py-2.5 text-[14px] font-medium outline-none focus-visible:ring-2 focus-visible:ring-ring">
        <span className="min-w-0">{a.label}</span>
        <span className="flex shrink-0 items-center gap-1.5">{a.outgoing && <Badge tone="warn">approval</Badge>}{/* B8/D1: never the HTTP method */}</span>
      </summary>
      <form onSubmit={go} className="grid gap-3 px-4 pt-2" aria-label={a.label}>
        {a.note && <p className="text-[12.5px] text-muted-foreground">{a.note}</p>}
        {a.outgoing && <p className="text-[12.5px] text-muted-foreground">This creates a draft in the approval queue. Nothing is sent, charged, posted or published from here.</p>}
        {blockedByPick && <p className="text-[12.5px] text-warn">Pick an item from the list above first.</p>}
        {shown.length > 0 && <div className="grid gap-3 sm:grid-cols-2">{shown.map((f) => <FieldInput key={f.k} f={f} idp={idp} value={vals[f.k]} onChange={(v) => setVals((s) => ({ ...s, [f.k]: v }))} />)}</div>}
        <div><Button type="submit" variant="primary" size="sm" disabled={busy || blockedByPick}>{busy ? "Working…" : a.label}</Button></div>
        <div aria-live="polite">
          {err !== undefined && <OpsError error={err} />}
          {res !== undefined && <Result r={res} />}
        </div>
      </form>
    </details>);
}

/* ------------------------------------------------------------------ reads */
function ViewBox({ v, picked, tick }: { v: OpsView; picked?: string; tick: number }) {
  const [vals, setVals] = React.useState<Record<string, string | boolean>>({});
  const idp = React.useId();
  const needs = (v.fields ?? []).length > 0 || (v.needsPick && !picked);
  const state = useRead(signal => {
    const fields = (v.fields ?? []).map(f => v.path.includes("{" + f.k + "}") ? f : {...f, q: true});
    return runAction({method: "GET", path: v.path, fields}, vals, picked, signal);
  }, [v, vals, picked, tick], !needs);
  const load = state.reload;
  // C9: an empty state is a 200 {"exists": false} (no console 404); an older server's 404 still reads as empty
  const none = !!state.data && typeof state.data === "object" && (state.data as { exists?: unknown }).exists === false;
  const nf = ((state.error instanceof ApiError && state.error.status === 404) || none) && v.empty404;
  return (
    <section className="grid gap-3 rounded-[14px] px-4 py-3 ring-1 ring-border" aria-label={v.label}>
      <div className="flex flex-wrap items-center justify-between gap-2">
        <h3 className="text-[14px] font-medium">{v.label}</h3>
        {!needs || (v.fields ?? []).length ? null : <span className="text-[12px] text-muted-foreground">Pick an item from the list first.</span>}
      </div>
      {(v.fields ?? []).length > 0 && (
        <form className="grid gap-3 sm:grid-cols-2" onSubmit={(e) => { e.preventDefault(); load(); }} aria-label={v.label}>
          {(v.fields ?? []).filter((f) => f.fixed === undefined).map((f) => <FieldInput key={f.k} f={f} idp={idp} value={vals[f.k]} onChange={(x) => setVals((s) => ({ ...s, [f.k]: x }))} />)}
          <div className="sm:col-span-2"><Button type="submit" size="sm">Show</Button></div>
        </form>)}
      <div aria-live="polite" aria-busy={state.loading}>
        {state.loading ? <Skeleton className="h-16" /> : nf ? <Empty title={v.empty404 as string} /> : state.error !== undefined ? <ErrorBox error={state.error} onRetry={load} />
          : state.data !== undefined ? (state.data === null && v.emptyNull ? <Empty title={v.emptyNull} /> : <Result r={state.data} />) : null}
      </div>
    </section>);
}

function ListBox({ l, picked, setPicked, tick, reload }: { l: OpsList; picked?: string; setPicked: (id?: string) => void; tick: number; reload: () => void }) {
  const [vals, setVals] = React.useState<Record<string, string | boolean>>(() => Object.fromEntries((l.query ?? []).filter((f) => f.dflt !== undefined).map((f) => [f.k, f.dflt as string | boolean])));
  const [state, set] = React.useState<{ loading: boolean; items?: Rec[]; error?: unknown }>({ loading: true });
  const [open, setOpen] = React.useState<string>();
  const idp = React.useId();
  React.useEffect(() => {
    let live = true; set((s) => ({ ...s, loading: true, error: undefined }));
    runAction<Rec>({ method: "GET", path: l.path, fields: (l.query ?? []).map((f) => ({ ...f, q: true })) }, vals).then((r) => {   // a list read sends its filters as query parameters
      const arr = (l.pick ? l.pick.split(".").reduce<unknown>((o, k) => (isObj(o) ? o[k] : undefined), r) : (r as Rec)?.items);
      if (live) set({ loading: false, items: Array.isArray(arr) ? (arr as Rec[]) : [] });
    }, (e) => live && set({ loading: false, error: e }));
    return () => { live = false; };
  }, [tick, vals, l]);
  const title = (x: Rec) => (l.title ? l.title(x) : String(x.ref ?? x.name ?? x.title ?? x.id ?? "item"));
  const sub = (x: Rec) => (l.sub ? l.sub(x) : [typeof x.status === "string" ? plain(x.status) : x.status, x.updated ? `updated ${when(x.updated as number)}` : ""].filter(Boolean).join(" · "));
  return (
    <section aria-label="Items" className="grid gap-3">
      {(l.query ?? []).length > 0 && (
        <form className="grid gap-3 sm:grid-cols-3" onSubmit={(e) => { e.preventDefault(); const fd = new FormData(e.currentTarget); setVals(Object.fromEntries((l.query ?? []).map((f) => [f.k, (f.t ?? "text") === "bool" ? fd.get(f.k) === "on" : String(fd.get(f.k) ?? "")]))); }}>
          {(l.query ?? []).map((f) => (f.t ?? "text") === "bool"
            ? <label key={f.k} className="flex min-h-10 items-center gap-2 text-[13px]"><input name={f.k} type="checkbox" aria-label={f.label} defaultChecked={f.dflt === true} className="h-4 w-4" />{f.label}</label>
            : f.t === "select"
              ? <label key={f.k} className="grid gap-1.5 text-[12px] font-medium text-muted-foreground">{f.label}<Select name={f.k} aria-label={f.label} defaultValue={(f.dflt as string) ?? ""}>{(f.opts ?? []).map((o) => <option key={o} value={o}>{o.replace(/_/g, " ")}</option>)}</Select></label>
              : <label key={f.k} className="grid gap-1.5 text-[12px] font-medium text-muted-foreground">{f.label}<Input name={f.k} aria-label={f.label} id={`${idp}-${f.k}`} defaultValue={(f.dflt as string) ?? ""} /></label>)}
          <div className="flex items-end"><Button type="submit" size="sm">Apply</Button></div>
        </form>)}
      <div className="flex items-center justify-between gap-2">
        <p className="text-[12.5px] text-muted-foreground">{state.items ? `${state.items.length} ${state.items.length === 1 ? "item" : "items"}` : ""}{picked ? ` · selected ${picked}` : ""}</p>
        <span className="flex gap-2">{picked && <Button size="sm" variant="ghost" onClick={() => setPicked(undefined)}>Clear selection</Button>}<Button size="sm" onClick={reload}>Refresh</Button></span>
      </div>
      {state.loading ? <Skeleton className="h-20" /> : state.error !== undefined ? <OpsError error={state.error} /> : !state.items?.length ? (
        <div data-testid="ops-empty" className="rounded-[14px] ring-1 ring-border"><Empty title={l.empty} hint={l.emptyHint} /></div>
      ) : (
        <ul className="grid gap-2">
          {state.items.slice(0, 100).map((x, i) => {
            const id = x.id !== undefined ? String(x.id) : String(i); const sel = picked === id; const isOpen = open === id;
            return (
              <li key={id} className={cn("rounded-[14px] ring-1 ring-border", sel && "ring-2 ring-[var(--signal)]")}>
                <div className="flex flex-wrap items-center justify-between gap-2 px-4 py-2.5">
                  <div className="min-w-0 flex-1">
                    <p className="text-[14px] font-medium [overflow-wrap:anywhere]">{title(x)}</p>
                    <p className="text-[12px] text-muted-foreground [overflow-wrap:anywhere]">{sub(x)}{x.id !== undefined ? ` · ${String(x.id)}` : ""}</p>
                  </div>
                  <span className="flex shrink-0 gap-1.5">
                    <Button size="sm" variant="ghost" aria-expanded={isOpen} onClick={() => setOpen(isOpen ? undefined : id)}>{isOpen ? "Hide" : "Details"}</Button>
                    {x.id !== undefined && <Button size="sm" variant={sel ? "primary" : "default"} aria-pressed={sel} onClick={() => setPicked(sel ? undefined : id)}>{sel ? "Selected" : "Select"}</Button>}
                  </span>
                </div>
                {isOpen && <div className="border-t border-rule px-4 py-3"><Result r={x} /></div>}
              </li>);
          })}
        </ul>)}
    </section>);
}

/* ------------------------------------------------------------------ a panel and a screen */
export function Panel({ p, me }: { p: OpsPanel; me: Me }) {
  const [picked, setPicked] = React.useState<string>();
  const [tick, setTick] = React.useState(0);
  const reload = () => setTick((t) => t + 1);
  const acts = p.actions.filter((a) => has(me, a.role ?? p.role));
  const views = (p.views ?? []).filter((v) => has(me, v.role ?? p.role));
  return (
    <div className="grid gap-6" data-testid={`ops-panel-${p.key}`}>
      <p className="max-w-[64ch] text-[14px] leading-[1.55] text-muted-foreground">{p.intro}</p>
      {p.list && <ListBox l={p.list} picked={picked} setPicked={setPicked} tick={tick} reload={reload} />}
      {views.length > 0 && <div className="grid gap-3">{views.map((v) => <ViewBox key={v.path + v.label} v={v} picked={picked} tick={tick} />)}</div>}
      {acts.length > 0 && <div className="grid gap-2"><h3 className="text-[13px] font-medium text-muted-foreground">Actions</h3>{acts.map((a) => <ActionBox key={a.id} a={a} picked={picked} onDone={reload} />)}</div>}
    </div>);
}

/** `demo` is the screen's own <Demo /> label (renders only in the pitch-demo workspace; scripts/check.mjs wants it in each view file). */
export function OpsScreen({ me, title, eyebrow, subtitle, panels, demo }: { me: Me; title: string; eyebrow: string; subtitle: string; panels: OpsPanel[]; demo?: React.ReactNode }) {
  const mine = panels.filter((p) => has(me, p.role));
  const [tab, setTab] = React.useState<string>(() => {
    const want = new URLSearchParams(location.hash.split("?")[1] ?? "").get("tab");
    return mine.find((p) => p.key === want)?.key ?? mine[0]?.key ?? "";
  });
  const cur = mine.find((p) => p.key === tab) ?? mine[0];
  return (
    <div className="min-w-0">
      <div className="mb-8 min-w-0">
        <p className="eyebrow mb-3 flex flex-wrap items-center gap-2"><span aria-hidden className="h-1.5 w-1.5 rounded-full bg-signal" />{eyebrow}{demo}</p>
        <h1 className="font-display text-[36px] leading-[1.05] text-balance sm:text-[48px]">{title}</h1>
        <p className="mt-3 max-w-[60ch] text-[15px] leading-[1.55] text-muted-foreground">{subtitle}</p>
      </div>
      {!mine.length ? <Empty title="Nothing here for your role" hint="These tools belong to another role in your workspace." /> : <>
        {mine.length > 1 && <Tabs className="mb-6 max-w-full" value={cur.key} onChange={setTab} items={mine.map((p) => [p.key, p.label] as [string, string])} />}
        <h2 className="mb-4 text-[18px] font-semibold tracking-[-0.015em]">{cur.label}</h2>
        <Panel key={cur.key} p={cur} me={me} />
      </>}
    </div>);
}
