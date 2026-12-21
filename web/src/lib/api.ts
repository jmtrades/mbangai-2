export class ApiError extends Error { constructor(public status: number, message: string, public body?: Record<string, unknown>) { super(message); } }

/** Credits signal (W6). The backend sets `X-Credits: low|out` on /api responses and answers a paid action with 402
 *  `{code:"out_of_credits"}`. Every api()/send() call feeds this, so the header chip and the banner react without polling. */
export type CreditState = "" | "low" | "out";
let creditState: CreditState = "";
const creditSubs = new Set<(s: CreditState) => void>();
export const creditSignal = {
  get: () => creditState,
  set(s: CreditState) { if (s !== creditState) { creditState = s; creditSubs.forEach((f) => f(s)); } },
  sub(f: (s: CreditState) => void) { creditSubs.add(f); return () => { creditSubs.delete(f); }; },
};
function noteCredits(r: Response, body?: Record<string, unknown>) {
  const h = r.headers.get("X-Credits");
  if (r.status === 402 && body?.code === "membership_required" && typeof location !== "undefined" && location.pathname !== "/membership") { location.assign("/membership"); return; }   // t909u paywall
  if (r.status === 402 && body?.code === "out_of_credits") creditSignal.set("out");
  else if (h === "low" || h === "out") creditSignal.set(h);
  else if (r.ok && new URL(r.url, location.href).pathname.startsWith("/api/")) creditSignal.set("");
}
/** Retest 29b01706 item 6: the header credits pill refetches after EVERY action that can charge credits, from this one place instead
 *  of per-page calls. Two triggers: (1) any successful write (POST/PUT/PATCH/DELETE) to /api/, and (2) a polled job or run (GET) whose
 *  `status` moves from working to finished, because a background run (a review, a build) is charged when it ends, after its POST
 *  answered. Calls are coalesced, and a GET only triggers on a status change (GET /api/credits has no top-level status), so the refetch
 *  can't loop. A top-up or plan change (a write to /api/credits/...) refetches too. lib/credits.ts listens. */
const QUIET = /^\/api\/(me$|auth\/|session|login|logout|telemetry|events|client-errors?|browser\/sessions\/[^/]+\/(input|heartbeat))/;
const WORKING = new Set(["running", "queued", "pending", "working", "in_progress", "generating", "checking", "resuming", "starting", "building"]);
const lastStatus = new Map<string, string>();
let creditTimer: ReturnType<typeof setTimeout> | undefined;
export function pokeCredits(delay = 400) {
  if (typeof window === "undefined") return;
  if (creditTimer) clearTimeout(creditTimer);
  creditTimer = setTimeout(() => { creditTimer = undefined; window.dispatchEvent(new Event("credits-changed")); }, delay);
}
function pathOf(url: string): string { try { return new URL(url, location.href).pathname; } catch { return url.split("?")[0]; } }
/** Does this finished response mean the balance may have changed? */
export function chargesCredits(method: string, url: string, body?: unknown): boolean {
  const p = pathOf(url);
  if (!p.startsWith("/api/") || QUIET.test(p)) return false;
  if (method !== "GET") return true;
  const st = body && typeof body === "object" ? (body as { status?: unknown }).status : undefined;
  if (typeof st !== "string") return false;
  const prev = lastStatus.get(p); lastStatus.set(p, st);
  if (lastStatus.size > 500) lastStatus.clear();
  return !!prev && WORKING.has(prev) && !WORKING.has(st);
}

/** Retest 29b01706 infra (docs/DEPLOY_DOWNTIME.md): a Render deploy (push or settings change) stops the one instance before the new
 *  one boots, so for about a minute the API answers 502/503/504 or the connection drops. Reads retry quietly for up to ~2 minutes;
 *  writes never auto-repeat (nothing can be charged or sent twice). Either way one "updating" banner shows until a request succeeds. */
let updating = false;
const updSubs = new Set<(on: boolean) => void>();
export const updatingSignal = {
  get: () => updating,
  set(on: boolean) { if (on !== updating) { updating = on; updSubs.forEach((f) => f(on)); } },
  sub(f: (on: boolean) => void) { updSubs.add(f); return () => { updSubs.delete(f); }; },
};
export const isRestartStatus = (s: number) => s === 502 || s === 503 || s === 504;
/** One health check: clears the "updating" banner once the app answers again (called every 5 s while it shows). */
let probing = false;
export async function probeUpdating() {
  if (probing || !updating) return;
  probing = true;
  const controller = new AbortController();
  const timer = setTimeout(() => controller.abort(), 4500);
  try {
    const r = await fetch("/ready", { credentials: "same-origin", cache: "no-store", signal: controller.signal });
    if (r.ok && r.headers.get("Content-Type")?.includes("application/json")) updatingSignal.set(false);
  } catch { /* The next scheduled check can recover. */ }
  finally { clearTimeout(timer); probing = false; }
}
/** Backoff for a read during a restart: 2, 4, 8, 15, 15, ... seconds; gives up after ~2 minutes (attempt index from 0). */
export function restartDelay(attempt: number): number | null {
  const steps = [2000, 4000, 8000, 15000, 15000, 15000, 15000, 15000, 15000, 15000];
  return attempt < steps.length ? steps[attempt] : null;
}

/** Session ended mid-use (audit fix): any /api call answering 401 (other than sign-in itself and the initial /api/me probe)
 *  tells the app to drop back to the sign-in screen instead of leaving a dead UI that errors on every click. */
// This counter contains no credentials. A read retry, delayed charge
// confirmation or client-id retry belongs only to the session that began it.
declare global {
  interface Window {
    __initialSettings?: {
      take(path: string, signal: AbortSignal): Promise<Response> | undefined;
      clear(): void;
    };
  }
}

let workspaceGeneration = 0;
export function endWorkspaceRequests() {
  if (typeof window !== "undefined") window.__initialSettings?.clear();
  workspaceGeneration++;
  lastStatus.clear();
  clearTimeout(creditTimer);
  creditTimer = undefined;
  creditSignal.set("");
}
function requireWorkspace(started: number) {
  if (started !== workspaceGeneration) throw new ApiError(401, "Your session changed. Please check the current workspace.");
}

const sessionSubs = new Set<() => void>();
export const sessionSignal = {
  sub(f: () => void) { sessionSubs.add(f); return () => { sessionSubs.delete(f); }; },
  fire() {
    sessionSubs.forEach((f) => f());
    endWorkspaceRequests();
  },
};
export function isSessionLoss(status: number, url: string): boolean {
  if (status !== 401) return false;
  let p = url; try { p = new URL(url, location.href).pathname; } catch { /* keep raw */ }
  return p.startsWith("/api/") && p !== "/api/me" && !p.startsWith("/api/auth/") && !/login|signup|join|reset/i.test(p);
}
const unconfirmedWrite = "We couldn't confirm the change. Refresh to check its status before trying again.";
async function fail(r: Response, writing = false): Promise<never> {
  const started = workspaceGeneration;
  if (isSessionLoss(r.status, r.url)) sessionSignal.fire();
  let msg = r.statusText; let j: Record<string, unknown> | undefined;
  try { j = await r.json(); msg = typeof j?.detail === "string" ? j.detail : msg; } catch { /* not json */ }
  // F-099: a server error with no explanation of its own reads as plain words, never "Internal Server Error" / "Bad Gateway"
  if (r.status >= 500 && !(typeof j?.detail === "string" && j.detail.trim())) {
    msg = writing ? unconfirmedWrite : isRestartStatus(r.status)
      ? "The server is busy or restarting. Try again in a few seconds."
      : "Something went wrong on our side. Nothing was lost. Try again in a moment.";
  }
  requireWorkspace(started);
  noteCredits(r, j);
  throw new ApiError(r.status, r.status === 401 ? "Sign in first" : r.status === 429 ? (j && typeof j.detail === "string" ? j.detail : "Busy for a moment. Give it a few seconds and try again.") : r.status === 403 ? (msg && msg !== "Forbidden" ? msg : "Your role can't open this") : msg, j);
}

/** agentichard-v1: Idempotency-Key for a write. The same action (same url + body) tapped twice within a few seconds carries the same
 *  key, so the server runs it once and answers the repeat with the first result (or 409 "still doing it"). */
function hash53(str: string): string {
  let h1 = 0xdeadbeef, h2 = 0x41c6ce57;
  for (let i = 0; i < str.length; i++) { const ch = str.charCodeAt(i); h1 = Math.imul(h1 ^ ch, 2654435761); h2 = Math.imul(h2 ^ ch, 1597334677); }
  h1 = Math.imul(h1 ^ (h1 >>> 16), 2246822507) ^ Math.imul(h2 ^ (h2 >>> 13), 3266489909);
  h2 = Math.imul(h2 ^ (h2 >>> 16), 2246822507) ^ Math.imul(h1 ^ (h1 >>> 13), 3266489909);
  return (4294967296 * (2097151 & h2) + (h1 >>> 0)).toString(36);
}
export function idemKeyFor(url: string, payload: string, windowMs = 5000): string {
  return `w-${hash53(url + "\n" + payload)}-${Math.floor(Date.now() / windowMs).toString(36)}`;
}
/** Phase 2: an action of 100+ credits answers 409 {code:"confirm_cost"} until the member confirms. The app registers one handler
 *  (CostConfirmHost shows the CostPreview dialog); api() resends the same request with X-Confirm-Credits only when it says yes. */
export interface CostQuote { code: "confirm_cost"; detail: string; action: string; credits: number; balance: number; balance_after: number; short: boolean; upto: boolean; what: string; covered?: boolean; paid_open?: boolean; short_text?: string }
let confirmHandler: ((q: CostQuote) => Promise<boolean>) | null = null;
export const costConfirm = {
  set(f: ((q: CostQuote) => Promise<boolean>) | null) { confirmHandler = f; },
  ask(q: CostQuote): Promise<boolean> { return confirmHandler ? confirmHandler(q) : Promise.resolve(false); },
};
export const isCostQuote = (b: unknown): b is CostQuote => !!b && typeof b === "object" && (b as { code?: unknown }).code === "confirm_cost";

// Leave no delayed retry behind when a page is closed or its read times out.
function waitForRetry(ms: number, signal?: AbortSignal) {
  return new Promise<void>((resolve, reject) => {
    const abort = () => {
      clearTimeout(timer);
      reject(new ApiError(0, "The request was cancelled."));
    };
    const timer = setTimeout(() => {
      signal?.removeEventListener("abort", abort);
      resolve();
    }, ms);
    if (signal?.aborted) abort();
    else signal?.addEventListener("abort", abort, { once: true });
  });
}

export async function api<T = unknown>(url: string, body?: unknown, idemKey?: string, signal?: AbortSignal): Promise<T> {
  const started = workspaceGeneration;
  let r: Response;
  // Unlike component reads, the shared balance request outlives the
  // first display. Always let it settle so Retry can start a fresh read.
  if (!signal && body === undefined && url === "/api/credits" && typeof AbortSignal.timeout === "function") {
    signal = AbortSignal.timeout(8000);
  }
  const payload = body === undefined ? "" : JSON.stringify(body);
  const key = body === undefined ? "" : (idemKey || idemKeyFor(url, payload));
  let confirmed = "";
  let restarts = 0;
  for (let i = 0; ; i++) {
    requireWorkspace(started);
    try {
      const initial = body === undefined && signal && !started && !restarts && i === 0 && typeof window !== "undefined"
        ? window.__initialSettings?.take(url, signal) : undefined;
      r = await (initial ?? fetch(url, body === undefined ? { credentials: "same-origin", signal } :
        { method: "POST", credentials: "same-origin", signal, headers: { "Content-Type": "application/json", "Idempotency-Key": key, ...(confirmed ? { "X-Confirm-Credits": confirmed } : {}) }, body: payload }));
    } catch {
      requireWorkspace(started);
      if (signal?.aborted) throw new ApiError(0, body === undefined ? "The request timed out. Please try again." : unconfirmedWrite);
      if (body !== undefined) { updatingSignal.set(true); throw new ApiError(0, unconfirmedWrite); }
      const wait = body === undefined && typeof navigator !== "undefined" && navigator.onLine !== false ? restartDelay(restarts) : null;
      if (wait !== null) { updatingSignal.set(true); restarts++; i--; await waitForRetry(wait, signal); continue; }
      if (typeof navigator === "undefined" || navigator.onLine !== false) updatingSignal.set(true);
      throw new ApiError(0, "The app is updating. This usually takes about a minute; press the button again once this message clears.");
    }
    requireWorkspace(started);
    if (isRestartStatus(r.status) && pathOf(url).startsWith("/api/") && !(r.headers.get("Content-Type") || "").includes("json")) {   // the platform proxy's page, not an app answer
      updatingSignal.set(true);
      const wait = body === undefined ? restartDelay(restarts) : null;
      if (wait !== null) { restarts++; i--; await waitForRetry(wait, signal); continue; }
    } else if (r.ok && pathOf(url).startsWith("/api/") && pathOf(url) !== "/api/health") updatingSignal.set(false);
    if (r.status === 409 && body !== undefined && !confirmed) {   // the cost dialog: nothing ran yet, so asking and resending is safe
      let q: unknown; try { q = await r.clone().json(); } catch { q = undefined; }
      requireWorkspace(started);
      if (isCostQuote(q)) {
        if (!(await costConfirm.ask(q))) throw new ApiError(409, "Cancelled. Nothing was used.", { ...q, cancelled: true });
        confirmed = String(q.credits); continue;
      }
    }
    // Busy (rate limit): reads retry quietly with backoff instead of showing an error; writes never auto-repeat.
    // A23: the session/auth reads the shell waits on after sign-in get ONE quick retry (0.5 s), never the 10.5 s backoff ladder.
    const quick = /^\/api\/(me|auth\/|session|login)/.test(url);
    if (r.status !== 429 || body !== undefined || i >= (quick ? 1 : 3)) break;
    await waitForRetry(quick ? 500 : 1500 * 2 ** i, signal);
  }
  if (!r.ok) { if (r.status === 402) pokeCredits(); return fail(r, body !== undefined); }
  noteCredits(r);
  const out = await (r.json() as Promise<T>);
  requireWorkspace(started);
  if (chargesCredits(body === undefined ? "GET" : "POST", url, out)) {
    pokeCredits();
    if (body !== undefined) setTimeout(() => { if (started === workspaceGeneration) pokeCredits(0); }, 5000);   // a short run can finish (and be charged) before its first poll
  }
  return out;
}

/** 15 Dec sweep (Clients page stuck on loading): a read that has not answered after `ms` ends in a plain error the page shows with
 *  a Retry button. The page stops waiting; nothing is cancelled on the server and nothing is sent twice. */
export function timeLimit<T>(p: Promise<T>, ms: number, message: string): Promise<T> {
  return new Promise<T>((yes, no) => {
    const t = setTimeout(() => no(new ApiError(0, message)), ms);
    p.then((v) => { clearTimeout(t); yes(v); }, (e) => { clearTimeout(t); no(e); });
  });
}

/** hardening3: a fresh id for one chat send (the server dedupes on it). */
export function newClientId(): string {
  const c = (globalThis as { crypto?: Crypto }).crypto;
  if (c?.randomUUID) return c.randomUUID().replace(/-/g, "");
  return Array.from({ length: 24 }, () => Math.floor(Math.random() * 36).toString(36)).join("");
}
/** hardening3: POST a send that carries a client_id. The server returns the first send for a repeated id, so when the app was
 *  restarting (network drop, 502/503, or the proxy's {retry:true}) it is safe to send it again: up to 3 more tries, 1.5s/3s/6s apart. */
export async function sendOnce<T = unknown>(url: string, body: { client_id: string } & Record<string, unknown>, onRetry?: (n: number) => void): Promise<T> {
  const started = workspaceGeneration;
  for (let i = 0; ; i++) {
    requireWorkspace(started);
    try { return await api<T>(url, body, `c-${body.client_id}`.slice(0, 128)); }   // one key per logical send, reused on every retry
    catch (e) {
      // A declined cost check is a definitive answer. Only the member can
      // request a new quote, even if they previously confirmed an estimate.
      if (isUnavailablePrice(e)) throw e;
      const st = e instanceof ApiError ? e.status : 0;
      if (i >= 3 || !(st === 0 || st === 502 || st === 503 || st === 504)) throw e;
      onRetry?.(i + 1);
      await new Promise((z) => setTimeout(z, 1500 * 2 ** i));
    }
  }
}

export function isUnavailablePrice(error: unknown): boolean {
  return error instanceof ApiError && error.status === 503 && error.body?.code === "price_unavailable";
}

export interface Me { user: { username: string; role: string; display: string; demo: number }; features: string[]; currency?: string; tenant?: { id: string; name: string; sample: boolean; programme?: boolean }; view_as?: { tenant: string; name: string; expires: number; read_only: boolean } }
/** Launch v2 CP-05: greet with the person's first name, or the business name when the display name is a role word or a QA label ("TEST"). */
export function greetName(me: Me): string {
  const w = (me.user.display || "").replace(/\s*\(DEMO\)/, "").trim().split(/\s+/)[0] || "";
  const label = /^(owner|coach|student|admin|test|demo|qa|delete)$/i.test(w) || /@/.test(w) || (w.length > 1 && w === w.toUpperCase() && /[A-Z]/.test(w));
  if (w && !label) return w;
  return (me.tenant?.name || "").replace(/^(TEST|DEMO)\b[\s:—-]*/i, "").replace(/\s*[—-]\s*DELETE ME$/i, "").trim();
}

export interface RunDetail<O = unknown> { id: number; agent: string; title: string; status: string; output: O | null; started: number; finished: number | null; input?: unknown; subject?: string; llm?: string[] | null; trace?: { notes?: string[] } | null }
/** Start a background agent run and poll it to the end (same contract as the classic UI's runAgent). */
export async function runAgent<O>(url: string, body: unknown, onTick?: (r: RunDetail<O>) => void, signal?: AbortSignal): Promise<RunDetail<O>> {
  const started = workspaceGeneration;
  let run_id = 0;
  for (let tries = 0; ; tries++) {   // Launch ONE A-14: a 429 (two runs already going) waits and retries by itself
    requireWorkspace(started);
    try { ({ run_id } = await api<{ run_id: number }>(url, body)); break; }
    catch (e) { if (!(e instanceof ApiError) || e.status !== 429 || tries >= 24 || signal?.aborted) throw e; await new Promise((z) => setTimeout(z, 5000)); }
  }
  let misses = 0;   // t985u: a run we can no longer read ends in a plain message instead of polling for ever
  for (;;) {
    if (signal?.aborted) throw new Error("Stopped");
    await new Promise((z) => setTimeout(z, misses ? Math.min(5000, 700 * (misses + 1)) : 700));
    requireWorkspace(started);
    let r: RunDetail<O>;
    try { r = await api<RunDetail<O>>(`/api/runs/${run_id}`); misses = 0; }
    catch (e) {
      if (e instanceof ApiError && (e.status === 404 || e.status === 401 || e.status === 403)) throw e;
      if (++misses >= 20) throw new ApiError(0, "We lost the connection while this was running. It may still have finished: reload the page to check. If it didn't, run it again; a run that doesn't finish isn't charged.");
      continue;
    }
    onTick?.(r);
    if (r.status !== "running") return r;
  }
}

/** PUT / PATCH / DELETE with the same error handling as api(). */
export async function send<T = unknown>(method: "PUT" | "PATCH" | "DELETE", url: string, body?: unknown, signal?: AbortSignal): Promise<T> {
  const started = workspaceGeneration;
  let r: Response;
  try { r = await fetch(url, { method, credentials: "same-origin", signal, headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) }); }
  catch {   // sweep t981u: a dropped connection used to surface as the browser's own "Failed to fetch"
    if (signal?.aborted) throw new ApiError(0, unconfirmedWrite);
    throw new ApiError(0, typeof navigator !== "undefined" && navigator.onLine === false
      ? "You're offline. Reconnect and check whether your change was saved."
      : "We couldn't reach the server to confirm your change. Refresh to check whether it was saved.");
  }
  requireWorkspace(started);
  if (!r.ok) return fail(r, true);
  noteCredits(r);
  const out = await (r.json() as Promise<T>);
  requireWorkspace(started);
  if (chargesCredits(method, url, out)) pokeCredits();
  return out;
}
/** File -> base64 (no data: prefix) for the JSON upload routes. */
export const fileToB64 = (f: File) => new Promise<string>((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1] ?? ""); r.onerror = () => bad(r.error); r.readAsDataURL(f); });
export const when = (t?: number | null) => (t ? new Date(t * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "");
