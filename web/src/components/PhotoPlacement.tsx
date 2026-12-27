import * as React from "react";
import { ImagePlus, Loader2 } from "lucide-react";
import { api, ApiError } from "@/lib/api";
import { ASK_API } from "@/lib/brand";
import { upload } from "./AgentExtras";

interface Props {
  target: string;
  slides?: number;
  initialPosition?: number;
  labels?: string[];
  disabled?: boolean;
  onSaved: (position: number) => void;
}

export function PhotoPlacement({ target, slides = 0, initialPosition = 0, labels, disabled, onSaved }: Props) {
  const deck = target.startsWith("deck:");
  const [position, choose] = React.useState(deck ? 1 : initialPosition);
  const [status, setStatus] = React.useState("");
  const [problem, setProblem] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [remove, confirm] = React.useState(false);
  const active = React.useRef<AbortController | null>(null);
  React.useEffect(() => () => { active.current?.abort(); active.current = null; }, [target]);
  const destination = position ? `slide ${position}` : "the opening page";
  const save = async (file?: File) => {
    if (active.current || disabled) return;
    const task = active.current = new AbortController();
    setBusy(true); setProblem(""); confirm(false);
    try {
      const photo = file && await upload(file, true, task.signal, p => setStatus(p < 100 ? `Uploading ${p}%` : "Preparing your photo…"));
      if (task.signal.aborted) return;
      if (file && photo?.kind !== "image") throw new Error("Choose a photo.");
      setStatus(`Checking ${destination}…`);
      const result = await api<{ saved: boolean; position: number }>(`${ASK_API}/agent/place-photo`, {
        target, position, upload: photo?.id, remove: !file,
      });
      if (!result.saved || result.position !== position) throw new Error("The edit couldn't be verified. Refresh the preview.");
      if (task.signal.aborted) return;
      setStatus(`Photo ${file ? "saved on" : "removed from"} ${destination}. ${deck ? "Downloads updated." : "Draft only."}`);
      onSaved(position);
    } catch (e) {
      if (task.signal.aborted) return;
      setStatus("");
      setProblem(e instanceof ApiError && e.status === 409 ? e.message :
        e instanceof ApiError ? "Reopen the draft and check your access before retrying." :
        e instanceof Error && !(e instanceof TypeError) ? e.message : "Check the preview before retrying. The connection was interrupted.");
    } finally {
      if (active.current === task) { active.current = null; setBusy(false); }
    }
  };
  return <div className="my-3 min-w-0 text-[13px]">
    <div className="flex min-w-0 flex-wrap items-center gap-2">
      {slides > 0 && <select aria-label="Photo position" value={position} disabled={busy || disabled}
        onChange={e => { choose(Number(e.target.value)); setProblem(""); setStatus(""); confirm(false); }}
        className="min-h-10 min-w-0 max-w-full flex-1 truncate rounded-lg border border-border bg-background px-2 text-foreground">
        {!deck && <option value={0}>Registration page</option>}
        {Array.from({ length: slides }, (_, i) => <option key={i + 1} value={i + 1}>Slide {i + 1}{labels?.[i] ? " · " + labels[i] : ""}</option>)}
      </select>}
      <label className="relative inline-flex min-h-10 items-center gap-2 rounded-full border border-border px-3 font-medium focus-within:ring-2 focus-within:ring-foreground">
        {busy ? <Loader2 size={15} className="animate-spin" /> : <ImagePlus size={15} />} Add photo
        <input type="file" aria-label={`Add photo to ${destination}`} accept="image/*,.heic,.heif,.avif"
          className="absolute inset-0 size-full cursor-pointer opacity-0" disabled={busy || disabled}
          onChange={e => { const file = e.currentTarget.files?.[0]; e.currentTarget.value = ""; if (file) void save(file); }} />
      </label>
      <button type="button" disabled={busy || disabled} className="min-h-10 underline underline-offset-2"
        onClick={() => remove ? void save() : confirm(true)}>{remove ? "Confirm removal" : "Remove photo"}</button>
      {remove && <button type="button" className="min-h-10" onClick={() => confirm(false)}>Cancel</button>}
    </div>
    {problem ? <p role="alert" className="mt-1 text-warn">{problem}</p> :
      <p role="status" className="mt-1 text-xs text-muted-foreground">{status || `Choose a photo to add or replace the picture on ${destination}.`}</p>}
  </div>;
}
