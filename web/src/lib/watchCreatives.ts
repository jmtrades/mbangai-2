import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { activeCreative, checkCreatives } from "./creativePoll";

export function watchCreatives<T extends {id?: string; status?: string}>(jobs: T[], apply: (updates: Map<T, T>) => void) {
  if (!jobs.some(activeCreative)) return;
  const controller = new AbortController();
  const timer = window.setTimeout(async () => {
    const updates = await checkCreatives(jobs, (id, signal) =>
      api<T>(`${ASK_API}/creatives/jobs/${encodeURIComponent(id)}`, undefined, undefined, signal), controller.signal);
    if (!controller.signal.aborted) apply(updates);
  }, 3000);
  return () => { window.clearTimeout(timer); controller.abort(); };
}
