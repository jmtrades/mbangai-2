// One status check per distinct job. Never resubmit a render to resolve an uncertain read.
type Creative = { id?: string; status?: string; message?: string; url?: string };
type Reader = (id: string, signal: AbortSignal) => Promise<Creative>;
const history = new WeakMap<Creative, { failures: number; started: number }>();
const running = new Set(["queued", "generating", "checking"]);

export const activeCreative = (job: Creative) => Boolean(job.id && running.has(job.status ?? ""));

function unavailable<T extends Creative>(job: T, missing: boolean): T {
  return { ...job, status: "unconfirmed", message: missing
    ? "This render is no longer available here. Check Your ads before starting another one."
    : "We couldn’t confirm the render status. Refresh to check again before starting another one." };
}

async function check<T extends Creative>(job: T, read: Reader, signal: AbortSignal): Promise<T> {
  const previous = history.get(job) ?? { failures: 0, started: Date.now() };
  if (Date.now() - previous.started >= 60 * 60_000) return unavailable(job, false);
  const attempt = new AbortController();
  const abort = () => attempt.abort();
  const deadline = setTimeout(abort, 15_000);
  signal.addEventListener("abort", abort, { once: true });
  try {
    const response = await read(job.id!, attempt.signal);
    if (signal.aborted) return job;
    if (attempt.signal.aborted || response?.id !== job.id || !response.status ||
        (response.status === "done" && !response.url)) throw new Error("Incomplete render status");
    const updated = { ...job, ...response };
    history.set(updated, { failures: 0, started: previous.started });
    return updated;
  } catch (err) {
    if (signal.aborted) return job;
    const code = (err as {status?: number} | null)?.status;
    if (code === 404 || code === 410) return unavailable(job, true);
    if (code === 401 || code === 403 || previous.failures >= 2) return unavailable(job, false);
    const retry = { ...job };
    history.set(retry, { ...previous, failures: previous.failures + 1 });
    return retry;
  } finally {
    clearTimeout(deadline);
    signal.removeEventListener("abort", abort);
  }
}

// Key updates by the input object, so a late response cannot overwrite a replacement in that slot.
export async function checkCreatives<T extends Creative>(jobs: T[], read: Reader, signal: AbortSignal) {
  const pending = new Map<string, Promise<T>>();
  const updates = new Map<T, T>();
  if (signal.aborted) return updates;
  await Promise.all(jobs.filter(activeCreative).map(async job => {
    const id = job.id!;
    if (!pending.has(id)) pending.set(id, check(job, read, signal));
    const next = await pending.get(id)!;
    if (!signal.aborted) updates.set(job, next);
  }));
  return updates;
}

// A list response may lag the job endpoint. Preserve the individual response and
// its retry history until the list acknowledges delivery or removes the item.
export function mergeCreativeQueue<T extends Creative>(current: T[], queued: T[], done: T[]): T[] {
  const byId = new Map(current.map(job => [job.id, job]));
  const delivered = new Set(done.map(job => job.id));
  const visible = new Map<string, T>();
  for (const job of queued) {
    if (job.id && !delivered.has(job.id)) visible.set(job.id, byId.get(job.id) ?? job);
  }
  for (const job of current) {
    if (job.id && !delivered.has(job.id) && job.status !== "done") visible.set(job.id, job);
  }
  return Array.from(visible.values());
}
