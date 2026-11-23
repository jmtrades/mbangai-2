import * as React from "react";
import { api } from "@/lib/api";
import { Card, CardHeader, ErrorBox } from "@/components/ui";

type Consent = { given: boolean; text: string; at?: number | null; by?: string | null };

/** MASTER_ALL JI-07: the one-time "I own this video or have permission to use it" tick-box for reading Loom / Vimeo links.
 * Stored for the workspace with the time and the exact wording. */
export function VideoLinkConsent() {
  const [c, setC] = React.useState<Consent | null>(null);
  const [busy, setBusy] = React.useState(false);
  const [err, setErr] = React.useState<unknown>();
  React.useEffect(() => { api<Consent>("/api/video-links/consent").then(setC).catch(setErr); }, []);
  if (!c) return err !== undefined ? <Card><ErrorBox error={err} /></Card> : null;
  const agree = async () => {
    setBusy(true); setErr(undefined);
    try { setC(await api<Consent>("/api/video-links/consent", { agree: true })); } catch (e) { setErr(e); } finally { setBusy(false); }
  };
  return (
    <Card data-testid="video-link-consent">
      <CardHeader title="Video links" subtitle="Before I read a Loom or Vimeo link you paste, confirm once for this workspace. You can always upload the file or paste the transcript instead." />
      <label className="flex items-center gap-2 text-[13.5px]">
        <input type="checkbox" checked={c.given} disabled={c.given || busy} onChange={(e) => { if (e.target.checked) void agree(); }} />
        {c.text}
      </label>
      {c.given && c.at && <p className="mt-2 text-[12.5px] text-muted-foreground">Confirmed {new Date(c.at * 1000).toLocaleString()}.</p>}
      {err !== undefined && <ErrorBox error={err} />}
    </Card>
  );
}
