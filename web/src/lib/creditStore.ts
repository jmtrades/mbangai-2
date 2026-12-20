/* P1-7 (fix-all 81b79317, R14/A20): ONE balance for every credits display. The header pill, the chat-page pill, "Your balance" under a
 * cost line (Reviewer, Webinar ops ...) and the Credits page all read this store, so after a charge they all show the same number.
 * It refetches GET /api/credits (coalesced: one request in flight, at most one more queued) when something says the balance may have
 * moved: a chat `done` event that carries `credits`, a write, a finished run, the X-Credits signal or the tab coming back.
 * P2-8: nothing is fetched until the app says this login may read credits (me.features has "usage"); team roles never hit a 403.
 * No imports on purpose: web/scripts/credits-store.test.mjs runs it under plain Node. */

export interface CreditEvent { t?: string; credits?: unknown }
type Listener<T> = (v: T | null) => void;

export interface CreditStore<T> {
  get(): T | null;
  subscribe(f: Listener<T>): () => void;
  refresh(): Promise<void>;
  /** Refresh only when nothing was fetched yet or the last answer is older than `ms` (a page mounting next to the header pill). */
  ensure(ms?: number): Promise<void>;
  /** A chat/run stream event. `done` carrying `credits` (what the turn used) means the balance moved: refetch. -> true when it did. */
  noteEvent(e: CreditEvent | null | undefined): boolean;
  setAllowed(on: boolean): void;
  allowed(): boolean;
}

export function createCreditStore<T>(fetcher: () => Promise<T>): CreditStore<T> {
  let value: T | null = null, fetchedAt = 0, ok = false, again = false;
  let session = 0;
  let inflight: Promise<void> | null = null;
  const subs = new Set<Listener<T>>();
  const emit = () => subs.forEach((f) => f(value));
  const refresh = (): Promise<void> => {
    if (!ok || !subs.size) return Promise.resolve();
    if (inflight) { again = true; return inflight; }
    const started = session;
    const p: Promise<void> = fetcher().then((v) => v, () => null).then((result) => {
      // A slow previous account must not update this account's balance,
      // cancel its read, or schedule another refresh after sign-out.
      if (started !== session || !ok) return;
      value = result;
      fetchedAt = Date.now(); inflight = null;
      const followUp = again;
      again = false;
      emit();
      if (followUp && started === session) return refresh();
    });
    inflight = p;
    return p;
  };
  return {
    get: () => (ok ? value : null),
    subscribe(f) { subs.add(f); return () => { subs.delete(f); }; },
    refresh,
    ensure(ms = 10_000) {
      // A second display mounting needs the existing read. Only an
      // explicit change (purchase, completed job, etc.) queues another.
      if (inflight) return inflight;
      // A fast failure is a settled read too. A lazy page mounting after the
      // header must not immediately reissue it. A user retry passes zero.
      return !fetchedAt || Date.now() - fetchedAt >= ms ? refresh() : Promise.resolve();
    },
    noteEvent(e) {
      if (!e || e.t !== "done" || e.credits === undefined || e.credits === null) return false;
      void refresh(); return true;
    },
    setAllowed(on) {
      if (on === ok) return;
      ok = on;
      if (!on) {
        session++;
        inflight = null; again = false;
        value = null; fetchedAt = 0; emit();
      } else void refresh();
    },
    allowed: () => ok,
  };
}
