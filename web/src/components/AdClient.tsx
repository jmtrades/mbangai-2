import * as React from "react";
import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";

interface Client { id: string; name: string; profile?: Record<string, { user?: string }> }

/** Only include confirmed fields in a brief that may be sent directly to a renderer. */
export function AdClient({ value, onChange }: { value: string; onChange: (id: string, brief: string) => void }) {
  const [clients, setClients] = React.useState<Client[]>([]);
  React.useEffect(() => {
    api<{clients: Client[]}>(`${ASK_API}/clients`).then((r) => setClients(r.clients || []), () => undefined);
  }, []);
  if (!clients.length) return null;
  return <label className="mb-2 flex flex-wrap items-center gap-2 text-[13px]">
    Create for
    <select className="min-w-0 max-w-full flex-1 truncate rounded border px-2 py-1" value={value} onChange={(e) => {
      const id = e.target.value;
      const fields = clients.find((c) => c.id === id)?.profile;
      const labels = { offer: "Offer", audience: "Audience", pain: "Opening problem", mechanism: "Show this method", ads: "Scene",
        tone: "Voice", brand_style: "Visual direction", funnel: "Call to action" };
      const lines = Object.entries(labels).flatMap(([key, label]) => {
        const text = fields?.[key]?.user?.trim();
        return text ? [`${label}: ${text.slice(0, 120)}`] : [];
      });
      onChange(id, lines.join("\n").slice(0, 900));
    }}>
      <option value="">Your business</option>
      {clients.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
    </select>
  </label>;
}
