/* K-1: the one Connections page (#/connections, #/connectors, #/integrations) for the owner and a client-workspace owner. */
import { Card, CardHeader, Demo, PageHeader, useIsDemo } from "@/components/ui";
import { Connections } from "@/components/connections";

export function ConnectionsView() {
  const demo = useIsDemo();
  return (
    <>
      <PageHeader title="Connections" subtitle="Connect each tool once, press Test connection, and pick Live or Practice for what chat does with it." />
      {demo ? <Card><CardHeader title="Connections" subtitle="This is the fictional demo workspace, so nothing can be connected here. Sign in to your real workspace to connect your tools." actions={<Demo />} /></Card>
            : <Connections page />}
    </>
  );
}
