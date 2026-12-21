import * as React from "react";
import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { useAsync } from "@/components/ui";
import type { ThreadRowT } from "@/components/AgentPlus";

const agent = `${ASK_API}/agent`;
type Folder = { name: string; threads: number };

export async function historyRows<T>(path: string, signal: AbortSignal): Promise<T[]> {
  const result = await api<{ items: T[] }>(`${agent}/${path}`, undefined, undefined, signal);
  if (!Array.isArray(result?.items)) throw new Error("Couldn't read the list.");
  return result.items;
}

async function searchThreads(query: string, folder: string, signal: AbortSignal) {
  const params = new URLSearchParams();
  if (query) {
    await new Promise<void>((resolve, reject) => {
      const cancel = () => { clearTimeout(timer); reject(signal.reason); };
      const timer = setTimeout(() => {
        signal.removeEventListener("abort", cancel);
        resolve();
      }, 220);
      if (signal.aborted) cancel();
      else signal.addEventListener("abort", cancel, { once: true });
    });
    params.set("q", query);
  }
  if (folder) params.set("project", folder);
  return historyRows<ThreadRowT>(params.size ? `threads?${params}` : "threads", signal);
}

// Private keys are scoped to this mounted screen. A new filter cancels the
// previous search without touching the independent folder list or a live turn.
export function useChatHistory(search: string, folder: string) {
  const query = search.trim();
  const chats = useAsync(signal => searchThreads(query, folder, signal), [query, folder]);
  const projects = useAsync(signal => historyRows<Folder>("projects", signal));
  const refresh = React.useCallback(() => {
    chats.reload();
    projects.reload();
  }, [chats.reload, projects.reload]);
  const followup = React.useRef<number | undefined>(undefined);
  React.useEffect(() => () => window.clearTimeout(followup.current), []);
  const afterTurn = React.useCallback(() => {
    refresh();
    window.clearTimeout(followup.current);
    followup.current = window.setTimeout(refresh, 1500);
  }, [refresh]);
  return { chats, projects, refresh, afterTurn };
}

// A timeout cannot tell us whether a write committed. Never retry the action
// here. The caller must re-read the list and show an unconfirmed state.
export async function historyWrite<T>(write: (signal: AbortSignal) => Promise<T>) {
  const controller = new AbortController();
  const timer = window.setTimeout(() => controller.abort(), 12000);
  try { return await write(controller.signal); }
  finally { window.clearTimeout(timer); }
}
