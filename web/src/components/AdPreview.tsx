import * as React from "react";

/** Reload only the delivered file. Never resubmit a paid job to fix a preview. */
export function AdPreview({ url, video, label }: { url: string; video?: boolean; label: string }) {
  const [failed, setFailed] = React.useState<string>();
  if (url === failed) return (
    <div className="flex flex-col items-start gap-2 rounded border p-3" role="status">
      <p>Couldn’t load this preview. Retrying uses no credits.</p>
      <button type="button" className="min-h-10 underline" onClick={() => setFailed(undefined)}>Retry preview</button>
      <a className="underline" href={url} target="_blank" rel="noreferrer">Open file</a>
    </div>
  );
  const props = { src: url, className: "w-full rounded", onError: () => setFailed(url) };
  return video ? <video {...props} aria-label={label} controls preload="metadata" /> : <img {...props} alt={label} />;
}
