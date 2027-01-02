import * as React from "react";
import { timeLimit } from "./api";

// For reads only. Superseded requests cannot overwrite newer data.
export function useRead<T>(read: (signal: AbortSignal) => Promise<T>, deps: React.DependencyList, enabled = true) {
  const pending = React.useRef<AbortController | null>(null);
  const [state, set] = React.useState<{data?: T; error?: unknown; loading: boolean}>({loading: enabled});
  const reload = React.useCallback(async () => {
    pending.current?.abort();
    const task = new AbortController();
    pending.current = task;
    set(old => ({data: old.data, loading: true}));
    try {
      const data = await timeLimit(read(task.signal), 20000, "This is taking longer than expected. Please try again.");
      if (data === undefined) throw new Error("The response was incomplete. Please retry.");
      if (!task.signal.aborted) set({data, loading: false});
    } catch (error) {
      if (!task.signal.aborted) set({error: error ?? new Error("Could not load this view."), loading: false});
    } finally {
      task.abort();
      if (pending.current === task) pending.current = null;
    }
  }, deps); // eslint-disable-line react-hooks/exhaustive-deps
  React.useEffect(() => {
    set({loading: enabled});
    if (enabled) void reload();
    return () => pending.current?.abort();
  }, [reload, enabled]);
  const update = (change: React.SetStateAction<T | null>) => set(old => ({
    ...old, data: (typeof change === "function" ? (change as (prev: T|null) => T|null)(old.data ?? null) : change) ?? undefined
  }));
  return {...state, reload, update};
}
