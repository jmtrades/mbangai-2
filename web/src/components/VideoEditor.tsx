import * as React from "react";
import { ASK_API } from "@/lib/brand";
import { createPortal } from "react-dom";
import { useDialog } from "@/lib/a11y";
import { api, ApiError, newClientId } from "@/lib/api";
import { Button } from "@/components/ui";

interface Scene {
  n: number; style_directive?: string; source_type?: string; duration_s?: number;
  caption_text?: string; dialogue?: string; overlay_text?: string;
}
interface Project {
  id: string; hook?: string; cta?: string; captions?: boolean; music?: boolean; music_volume?: number;
  scenes: Scene[]; url?: string | null;
}

export function VideoEditor({ jobId, onClose }: { jobId: string; onClose: () => void }) {
  const [project, setProject] = React.useState<Project | null>(null);
  const [err, setErr] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const panel = React.useRef<HTMLDivElement>(null);
  useDialog(panel, onClose);
  const [attempt, retry] = React.useReducer((n: number) => n + 1, 0);
  const [quote, setQuote] = React.useState<{ index: number; credits: number } | null>(null);
  const accept = React.useCallback((result: Project & { status?: string }) => {
    if (!result?.id || !Array.isArray(result.scenes)) {
      if (result?.status === "needs_credits") {
        setErr("Check your MBang AI credits before regenerating this scene.");
        return;
      }
      throw new Error("Missing timeline");
    }
    setProject(result);
  }, []);
  React.useEffect(() => {
    const controller = new AbortController();
    let active = true;
    const timer = window.setTimeout(() => controller.abort(), 15000);
    setErr(""); setProject(null); setQuote(null);
    // Separate editor opens must see the latest version, even seconds apart.
    // The API retains this ID for retries of this open only. The database
    // serializes timeline creation independently of the UI request ID.
    api<Project>(`${ASK_API}/video-projects/by-job/${encodeURIComponent(jobId)}/open`, {}, newClientId(), controller.signal)
      .then((item) => { if (active) accept(item); })
      .catch((e) => {
        if (active) setErr(e instanceof ApiError && e.status === 404
          ? "This video isn't available to edit. Check the original in Your ads."
          : "The timeline couldn't load. Your original video is unchanged.");
      })
      .finally(() => window.clearTimeout(timer));
    return () => { active = false; window.clearTimeout(timer); controller.abort(); };
  }, [jobId, attempt, accept]);

  const estimate = async (index: number) => {
    if (!project || busy) return;
    setBusy(true); setErr(""); setQuote(null);
    try {
      const result = await api<{credits:number}>(`${ASK_API}/video-projects/${project.id}/edit`, {action:"estimate", index}, newClientId());
      if (!Number.isFinite(result?.credits) || result.credits < 0) throw new Error("No quote");
      setQuote({ index, credits: result.credits });
    } catch { setErr("Couldn't confirm the credit estimate. Nothing was ordered."); }
    finally { setBusy(false); }
  };

  const edit = async (body: Record<string, unknown>) => {
    if (!project || busy) return;
    setBusy(true); setErr(""); setQuote(null);
    try { accept(await api<Project>(`${ASK_API}/video-projects/${project.id}/edit`, body)); }
    catch { setErr(body.action === "regenerate"
      ? "We couldn't confirm this order. Check Your ads before trying again."
      : "That edit didn't save. Check the scene and try again."); }
    finally { setBusy(false); }
  };
  const saveScene = async (index: number, patch: Record<string, unknown>) => {
    if (!project || busy) return;
    setBusy(true); setErr(""); setQuote(null);
    try { accept(await api<Project>(`${ASK_API}/video-projects/${project.id}/scenes/${index}`, patch)); }
    catch { setErr("That scene didn't save."); }
    finally { setBusy(false); }
  };
  const attach = async (index: number, file: File, source: string) => {
    if (!project || busy) return;
    setBusy(true); setErr(""); setQuote(null);
    try {
      const res = await fetch(`${ASK_API}/video-projects/${project.id}/scenes/${index}/attach?name=${encodeURIComponent(file.name)}&source_type=${source}`, {
        method: "POST", body: file, credentials: "include", signal: AbortSignal.timeout(300000),
      });
      if (!res.ok) throw new Error("upload");
      accept(await res.json());
    } catch { setErr("Couldn’t confirm the attachment. Reopen the video to check before trying again."); }
    finally { setBusy(false); }
  };

  return createPortal(
    <div ref={panel} className="fixed inset-0 z-[80] flex justify-end bg-black/60" role="dialog" aria-modal="true" aria-label="Edit Video">
      <div className="flex h-full w-full max-w-xl flex-col gap-4 overflow-y-auto overscroll-contain bg-background px-4 pb-8 shadow-xl sm:px-6">
        <div className="sticky top-0 z-10 flex items-center justify-between border-b border-border bg-background py-3">
          <h2 className="font-display text-[22px]">Edit Video</h2>
          <Button variant="ghost" onClick={onClose}>Close</Button>
        </div>
        {err && <p role="alert" className="text-[13px] text-warn">{err}</p>}
        {err && !project && <Button onClick={retry}>Try again</Button>}
        {!project && !err && <p className="text-[13px] text-muted-foreground">Loading the timeline…</p>}
        {project && <>
          {project.url && <>
            <video src={project.url} controls playsInline aria-label="Current video" className="max-h-64 w-full shrink-0 rounded-xl bg-black" />
            <div className="flex flex-wrap items-center justify-between gap-2">
              <span className="text-sm text-muted-foreground">{project.scenes.length} {project.scenes.length === 1 ? "scene" : "scenes"}</span>
              <a className="text-sm underline underline-offset-4" href={project.url} download>Download current version</a>
            </div>
          </>}
          <div className="grid gap-3 rounded-xl border border-border bg-card p-4">
          <h3 className="text-sm font-semibold">Text and sound</h3>
          <label className="text-[13px]">Opening caption
            <input className="mt-1 block w-full rounded-lg border border-border bg-background p-2.5 text-base sm:text-sm" defaultValue={project.hook} onBlur={(e) => { if (e.target.value !== (project.hook ?? "")) edit({ action: "post", hook: e.target.value }); }} />
          </label>
          <label className="text-[13px]">Call to action
            <input className="mt-1 block w-full rounded-lg border border-border bg-background p-2.5 text-base sm:text-sm" defaultValue={project.cta} onBlur={(e) => { if (e.target.value !== (project.cta ?? "")) edit({ action: "post", cta: e.target.value }); }} />
          </label>
          <label className="flex items-center gap-2 text-[13px]">
            <input type="checkbox" checked={!!project.captions} onChange={(e) => edit({ action: "post", captions: e.target.checked })} /> Show captions
          </label>
          <label className="flex items-center gap-2 text-[13px]">
            <input type="checkbox" checked={!!project.music} onChange={(e) => edit({ action: "post", music: e.target.checked })} /> Background music
          </label>
          {project.music && <label className="grid gap-2 text-[13px]">Music volume
            <input className="w-full" type="range" min={0} max={1} step={0.02} defaultValue={project.music_volume ?? 0.18}
              onBlur={(e) => { if (e.target.valueAsNumber !== project.music_volume) edit({ action: "post", music_volume: e.target.valueAsNumber }); }} />
          </label>}
          </div>
          <div className="grid gap-3">
            {project.scenes.map((scene, index) => (
              <div key={JSON.stringify([scene.n, scene.source_type, scene.style_directive, scene.duration_s])} className="min-w-0 rounded-xl border border-border bg-card p-4 text-[13px]">
                <h3 className="text-sm font-semibold">Scene {scene.n}</h3>
                <label className="mt-3 block">Direction for the next generation
                <textarea aria-label={`Scene ${scene.n} style`} placeholder="Describe the shot, movement and lighting" className="mt-1 w-full rounded-lg border border-border bg-background p-2.5 text-base sm:text-sm" rows={2} defaultValue={scene.style_directive}
                  onBlur={(e) => { if (e.target.value !== (scene.style_directive ?? "")) saveScene(index, { style_directive: e.target.value }); }} />
                </label>
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <label>Seconds <input className="w-16 rounded border p-1" type="number" min={1} max={180} step="any" defaultValue={scene.duration_s}
                    onBlur={(e) => { if (e.target.valueAsNumber !== scene.duration_s && e.target.validity.valid && e.target.value) edit({ action: "trim", index, seconds: e.target.valueAsNumber }); }} /></label>
                  {quote?.index === index ? <>
                    <Button size="sm" disabled={busy} onClick={() => edit({ action: "regenerate", index })}>
                      Confirm scene {index + 1} · est. {quote.credits} credits
                    </Button>
                    <Button size="sm" variant="ghost" disabled={busy} onClick={() => setQuote(null)}>Cancel</Button>
                  </> : <Button size="sm" disabled={busy} onClick={() => estimate(index)}>Regenerate scene</Button>}
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => edit({ action: "duplicate", index })}>Duplicate</Button>
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => edit({ action: "delete", index })}>Delete</Button>
                  {index > 0 && <Button size="sm" variant="ghost" disabled={busy} onClick={() => {
                    const order = project.scenes.map((_, i) => i);
                    [order[index - 1], order[index]] = [order[index], order[index - 1]];
                    edit({ action: "reorder", order });
                  }}>Move up</Button>}
                </div>
                <label className="mt-3 block">Replace this scene with your own photo or clip
                  <input className="mt-1 block w-full min-w-0" type="file" disabled={busy} accept="image/jpeg,image/png,image/webp,video/mp4,video/quicktime,video/webm" onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) attach(index, file, file.type.startsWith("image/") ? "member_real_face" : "uploaded_clip");
                  }} />
                </label>
              </div>
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy} onClick={async () => {
              if (!project || busy) return;
              setBusy(true); setErr(""); setQuote(null);
              try {
                accept(await api<Project>(`${ASK_API}/video-projects/${project.id}/scenes`, {
                  append: true,
                  scene: { source_type: "member_real_face", style_directive: "Speaking directly to camera", duration_s: 4, caption_text: project.cta || "GET STARTED BELOW" },
                }));
              } catch { setErr("Couldn't add the scene."); }
              finally { setBusy(false); }
            }}>Add real-face ending</Button>
            <Button variant="primary" disabled={busy} onClick={() => edit({ action: "rerender" })}>Re-render · 0 credits</Button>
          </div>
          <p className="text-[12px] text-muted-foreground">Regenerating one scene charges only that scene. Caption, trim, and music re-renders use no generation credits.</p>
        </>}
      </div>
    </div>, document.body
  );
}
