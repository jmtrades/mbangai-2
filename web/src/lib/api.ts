export class ApiError extends Error { constructor(public status: number, message: string) { super(message); } }

export async function api<T = unknown>(url: string, body?: unknown): Promise<T> {
  let r: Response;
  try {
    r = await fetch(url, body === undefined ? { credentials: "same-origin" } :
      { method: "POST", credentials: "same-origin", headers: { "Content-Type": "application/json" }, body: JSON.stringify(body) });
  } catch {
    throw new ApiError(0, "Can't reach the server. It may be restarting; try again in a few seconds.");
  }
  if (!r.ok) {
    let msg = r.statusText;
    try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : msg; } catch { /* not json */ }
    throw new ApiError(r.status, r.status === 401 ? "Sign in first" : r.status === 403 ? (msg && msg !== "Forbidden" ? msg : "Your role can't open this") : msg);
  }
  return r.json() as Promise<T>;
}

export interface Me { user: { username: string; role: string; display: string; demo: number }; features: string[]; tenant?: { id: string; name: string; sample: boolean } }

export interface RunDetail<O = unknown> { id: number; agent: string; title: string; status: string; output: O | null; started: number; finished: number | null; input?: unknown; subject?: string; llm?: string[] | null; trace?: { notes?: string[] } | null }
/** Start a background agent run and poll it to the end (same contract as the classic UI's runAgent). */
export async function runAgent<O>(url: string, body: unknown, onTick?: (r: RunDetail<O>) => void, signal?: AbortSignal): Promise<RunDetail<O>> {
  const { run_id } = await api<{ run_id: number }>(url, body);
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
  if (!r.ok) { let msg = r.statusText; try { const j = await r.json(); msg = typeof j.detail === "string" ? j.detail : msg; } catch { /* not json */ } throw new ApiError(r.status, msg); }
  return r.json() as Promise<T>;
}
/** File -> base64 (no data: prefix) for the JSON upload routes. */
export const fileToB64 = (f: File) => new Promise<string>((ok, bad) => { const r = new FileReader(); r.onload = () => ok(String(r.result).split(",")[1] ?? ""); r.onerror = () => bad(r.error); r.readAsDataURL(f); });
export const when = (t?: number | null) => (t ? new Date(t * 1000).toLocaleString("en-GB", { day: "numeric", month: "short", hour: "2-digit", minute: "2-digit" }) : "");
