/* Buyer workspace: the workspace's own knowledge (its docs only; never the platform owner's material). */
import * as React from "react";
import { api, type Me } from "@/lib/api";
import { Card, Demo, CardHeader, ErrorBox, PageHeader, Skeleton, useAsync } from "@/components/ui";
import { DocList, KnowledgeAdd, type KbList } from "@/components/buyer";

export default function Knowledge({ me }: { me: Me; go: (k: string) => void }) {
  const k = useAsync(() => api<KbList>("/api/tenant/kb"), []);
  const [local, setLocal] = React.useState<KbList | null>(null);
  const kb = local ?? k.data; const ro = !!me.tenant?.sample;
  return (
    <div className="grid gap-6">
      <PageHeader eyebrow="Workspace" title="Your knowledge" subtitle={kb ? `${kb.docs.length} of ${kb.limit} documents. ${kb.note}` : "The material your coach answers and reviews draw on."} actions={<Demo title="Sample workspace: example data" />} />
      <Card><CardHeader title="Add material" subtitle="Your offer, FAQs, SOPs, scripts, module notes or call transcripts." /><KnowledgeAdd readOnly={ro} onDone={() => { setLocal(null); k.reload(); }} /></Card>
      <Card><CardHeader title="Documents" />{k.error ? <ErrorBox error={k.error} /> : kb ? <DocList kb={kb} canDelete={me.user.role === "owner" && !ro} onChange={setLocal} /> : <Skeleton className="h-40" />}</Card>
    </div>
  );
}
