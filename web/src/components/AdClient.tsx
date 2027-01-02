import * as React from "react";
import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";

interface Client { id: string; name: string; profile?: Record<string, { user?: string }> }

import { ErrorBox, Skeleton, useAsync } from "./ui";

export function useClientRoute(page: "brand" | "ads") {
  const read = () => new URLSearchParams(location.hash.split("?")[1]).get("client") || "";
  const [id, setId] = React.useState(read);
  React.useEffect(() => {
    const sync = () => setId(read());
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  function select(next: string) {
    history.replaceState(null, "", `#/${page}${next ? "?client=" + encodeURIComponent(next) : ""}`);
    setId(next);
  }
  return [id, select] as const;
}

/** Only include confirmed fields in a brief that may be sent directly to a renderer. */
function briefFor(fields: Client["profile"]) {
  const labels = { offer: "Offer", audience: "Audience", pain: "Opening problem", mechanism: "Show this method", ads: "Scene",
    deliverables: "Deliverables", tone: "Voice", brand_style: "Visual direction", funnel: "Call to action" };
  return Object.entries(labels).flatMap(([key, label]) => {
    const raw = fields?.[key]?.user?.trim();
    const text = key === "offer" ? raw?.replace(/^(?:offer:\s*)+/i, "") : raw;
    return text ? [`${label}: ${text}`] : [];
  }).join("\n").slice(0, 900);
}

export function AdClient({ children, onClient }: { onClient?: (client: string) => void; children: (id: string, brief: string) => React.ReactNode }) {
  const [client, select] = useClientRoute("ads");
  React.useEffect(() => { onClient?.(client); }, [client, onClient]);
  const list = useAsync(() => api<{ clients: Client[] }>(`${ASK_API}/clients`), []);
  if (list.error) return <ErrorBox error={list.error} onRetry={list.reload} />;
  if (!list.data) return <Skeleton className="h-40" />;
  const clients = list.data.clients ?? [];
  const selected = clients.find((c) => c.id === client);
  return <>
    {clients.length > 0 && <label className="mb-4 flex flex-wrap items-center gap-2 text-[13px]">
      Create for
      <select aria-label="Create for" className="min-w-0 max-w-full flex-1 truncate rounded border px-2 py-2" value={client} onChange={(e) => select(e.target.value)}>
        {client && !selected && <option value={client} disabled>Client unavailable</option>}
        <option value="">Your business</option>
        {clients.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
      </select>
      {selected && <a className="underline" href={`#/brand?client=${encodeURIComponent(client)}`}>Brand kit</a>}
    </label>}
    {client && !selected ? <p role="alert">This client is unavailable. <a className="underline" href="#/my-clients">Open My clients</a></p>
      : <React.Fragment key={client}>{children(client, briefFor(selected?.profile))}</React.Fragment>}
  </>;
}
