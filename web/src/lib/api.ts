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
  if (r.status === 402 && body?.code === "out_of_credits") creditSignal.set("out");
  else if (h === "low" || h === "out") creditSignal.set(h);
  else if (r.ok && new URL(r.url, location.href).pathname.startsWith("/api/")) creditSignal.set("");
}
/** Session ended mid-use (audit fix): any /api call answering 401 (other than sign-in itself and the initial /api/me probe)
 *  tells the app to drop back to the sign-in screen instead of leaving a dead UI that errors on every click. */
const sessionSubs = new Set<() => void>();
export const sessionSignal = {
  sub(f: () => void) { sessionSubs.add(f); return () => { sessionSubs.delete(f); }; },
  fire() { sessionSubs.forEach((f) => f()); },
};
export function isSessionLoss(status: number, url: string): boolean {
  if (status !== 401) return false;
  let p = url; try { p = new URL(url, location.href).pathname; } catch { /* keep raw */ }
  return p.startsWith("/api/") && p !== "/api/me" && !p.startsWith("/api/auth/") && !/login|signup|join|reset/i.test(p);
}
async function fail(r: Response): Promise<never> {
  if (isSessionLoss(r.status, r.url)) sessionSignal.fire();
  let msg = r.statusText; let j: Record<string, unknown> | undefined;
  try { j = await r.json(); msg = typeof j?.detail === "string" ? j.detail : msg; } catch { /* not json */ }
  // F-099: a server error with no explanation of its own reads as plain words, never "Internal Server Error" / "Bad Gateway"
  if (r.status >= 500 && !(typeof j?.detail === "string" && j.detail.trim())) msg = r.status === 503 || r.status === 502 || r.status === 504
    ? "The server is busy or restarting. Nothing was lost; try again in a few seconds."
    : "Something went wrong on our side. Nothing was lost; try again in a moment.";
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
export interface CostQuote { code: "confirm_cost"; detail: string; action: string; credits: number; balance: number; balance_after: number; short: boolean; upto: boolean; what: string; covered?: boolean; paid_open?: boolean }
let confirmHandler: ((q: CostQuote) => Promise<boolean>) | null = null;
export const costConfirm = {
  set(f: ((q: CostQuote) => Promise<boolean>) | null) { confirmHandler = f; },
  ask(q: CostQuote): Promise<boolean> { return confirmHandler ? confirmHandler(q) : Promise.resolve(false); },
};
export const isCostQuote = (b: unknown): b is CostQuote => !!b && typeof b === "object" && (b as { code?: unknown }).code === "confirm_cost";

export async function api<T = unknown>(url: string, body?: unknown, idemKey?: string): Promise<T> {
  let r: Response;
  const payload = body === undefined ? "" : JSON.stringify(body);
  const key = body === undefined ? "" : (idemKey || idemKeyFor(url, payload));
  let confirmed = "";
  for (let i = 0; ; i++) {
    try {
      r = await fetch(url, body === undefined ? { credentials: "same-origin" } :
        { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json", "Idempotency-Key": key, ...(confirmed ? { "X-Confirm-Credits": confirmed } : {}) }, body: payload });
    } catch {
      throw new ApiError(0, "Can't reach the server. It may be restarting; try again in a few seconds.");
    }
    if (r.status === 409 && body !== undefined && !confirmed) {   // the cost dialog: nothing ran yet, so asking and resending is safe
      let q: unknown; try { q = await r.clone().json(); } catch { q = undefined; }
      if (isCostQuote(q)) {
        if (!(await costConfirm.ask(q))) throw new ApiError(409, "Cancelled. Nothing was used.", { ...q, cancelled: true });
        confirmed = String(q.credits); continue;
      }
    }
    // Busy (rate limit): reads retry quietly with backoff instead of showing an error; writes never auto-repeat.
    // A23: the session/auth reads the shell waits on after sign-in get ONE quick retry (0.5 s), never the 10.5 s backoff ladder.
    const quick = /^\/api\/(me|auth\/|session|login)/.test(url);
    if (r.status !== 429 || body !== undefined || i >= (quick ? 1 : 3)) break;
    await new Promise((z) => setTimeout(z, quick ? 500 : 1500 * 2 ** i));
  }
  if (!r.ok) return fail(r);
  noteCredits(r);
  return r.json() as Promise<T>;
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
  for (let i = 0; ; i++) {
    try { return await api<T>(url, body, `c-${body.client_id}`.slice(0, 128)); }   // one key per logical send, reused on every retry
    catch (e) {
      const st = e instanceof ApiError ? e.status : 0;
      if (i >= 3 || !(st === 0 || st === 502 || st === 503 || st === 504)) throw e;
      onRetry?.(i + 1);
      await new Promise((z) => setTimeout(z, 1500 * 2 ** i));
    }
  }
}

export interface Me { user: { username: string; role: string; display: string; demo: number }; features: string[]; tenant?: { id: string; name: string; sample: boolean; programme?: boolean } }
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
  let run_id = 0;
  for (let tries = 0; ; tries++) {   // Launch ONE A-14: a 429 (two runs already going) waits and retries by itself
    try { ({ run_id } = await api<{ run_id: number }>(url, body)); break; }
    catch (e) { if (!(e instanceof ApiError) || e.status !== 429 || tries >= 24 || signal?.aborted) throw e; await new Promise((z) => setTimeout(z, 5000)); }
  }
  for (;;) {
    if (signal?.aborted) throw new Error("Stopped");
    await new Promise((z) => setTimeout(z, 700));
    let r: RunDetail<O>;
    try { r = await api<RunDetail<O>>(`/api/runs/${run_id}`); } catch { continue; }
    onTick?.(r);
    if (r.status !== "running") return r;
  }
}

/** PUT / PATCH / DELETE with the same error handling as api(). */
export async function send<T = unknown>(method: "PUT" | "PATCH" | "DELETE", url: string, body?: unknown): Promise<T> {
  const r = await fetch(url, { method, credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  if (!r.ok) return fail(r);
  noteCredits(r);
  return r.json() as Promise<T>;
}
/** File -> base64 (no data: prefix) for the JSON upload routes. */
export const fileToB64 = (f: File) => new Promise<string>((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1] ?? ""); r.onerror = () => bad(r.error); r.readAsDataURL(f); });
export const when = (t?: number | null) => (t ? new Date(t * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "");
