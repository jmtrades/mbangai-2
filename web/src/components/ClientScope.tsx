import * as React from "react";
import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";

export function useClientScope() {
  const fromHash = () => new URLSearchParams(location.hash.split("?")[1] || "").get("client") || "";
  const [client, setClient] = React.useState(fromHash);
  React.useEffect(() => {
    const sync = () => setClient(fromHash());
    window.addEventListener("hashchange", sync);
    return () => window.removeEventListener("hashchange", sync);
  }, []);
  const choose = (value: string) => {
    const [route, query] = location.hash.split("?");
    const params = new URLSearchParams(query);
    if (value) params.set("client", value); else params.delete("client");
    history.replaceState(null, "", route + (params.size ? "?" + params : ""));
    setClient(value);
  };
  return { client, choose };
}

export function ClientScope({ client, choose }: ReturnType<typeof useClientScope>) {
  const [items, setItems] = React.useState<{id:string; name:string}[]>([]);
  React.useEffect(() => {
    let active = true;
    api<{clients: typeof items}>(ASK_API + "/clients").then(r => {
      if (active) setItems(r.clients || []);
    }).catch(() => { /* keep the selected scope on a failed refresh */ });
    return () => { active = false; };
  }, []);
  return <label className="mb-3 flex items-center gap-2 text-sm">Workspace
    <select className="rounded border bg-card p-2" value={client} onChange={e => choose(e.target.value)}>
      <option value="">My business</option>
      {client && !items.some(c => c.id === client) && <option value={client}>Selected client</option>}
      {items.map(c => <option key={c.id} value={c.id}>{c.name}</option>)}
    </select>
  </label>;
}
