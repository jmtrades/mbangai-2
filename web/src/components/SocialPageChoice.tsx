import * as React from "react";
import { api } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { Button, ErrorBox, useAsync } from "@/components/ui";

type Choices = { revision: number | null; pages: { id: string; name: string; instagram: boolean }[] };
const url = `${ASK_API}/meta/social-pages`;

export function SocialPageChoice({ onDone }: { onDone: () => void }) {
  const choices = useAsync(signal => api<Choices>(url, undefined, undefined, signal), []);
  const [saving, setSaving] = React.useState("");
  const [error, setError] = React.useState<unknown>();
  const [connected, setConnected] = React.useState("");
  const lock = React.useRef(false);
  const select = async (page: Choices["pages"][number]) => {
    if (lock.current) return;
    lock.current = true;
    setSaving(page.id);
    setError(undefined);
    try {
      await api(url, { page_id: page.id, revision: choices.data?.revision });
      setConnected(page.name);
      onDone();
    } catch (e) {
      setError(e);
      choices.reload();
    } finally {
      setSaving("");
      lock.current = false;
    }
  };
  if (connected) return <p role="status" className="mb-4 break-words text-sm">{connected} verified. Check inbox access in Autopilot before monitoring messages.</p>;
  if (!choices.data?.pages.length && !error && !choices.error) return null;
  return <section className="mb-4 space-y-3 rounded-xl border border-border bg-muted/30 p-4" aria-label="Choose a Facebook Page">
    <div>
      <h3 className="text-sm font-semibold">Choose a Facebook Page</h3>
      <p className="text-[13px] text-muted-foreground">This replaces the Page for posts and inbox replies. Your ads connection stays as it is.</p>
    </div>
    {choices.data?.pages.map(page => <div key={page.id} className="flex flex-wrap items-center justify-between gap-2 border-t border-border pt-3">
      <div className="min-w-0 break-words text-sm"><strong>{page.name}</strong>
        <p className="text-[12px] text-muted-foreground">Page ending {page.id.slice(-4)} · {page.instagram ? "Instagram linked" : "Messenger only"}</p>
      </div>
      <Button size="sm" disabled={!!saving} aria-label={`Use ${page.name}, Page ending ${page.id.slice(-4)}`} onClick={() => select(page)}>
        {saving === page.id ? "Checking…" : "Use this Page"}
      </Button>
    </div>)}
    {!!(error || choices.error) && <ErrorBox error={error || choices.error} />}
    {choices.error && <Button size="sm" onClick={choices.reload}>Check again</Button>}
  </section>;
}
