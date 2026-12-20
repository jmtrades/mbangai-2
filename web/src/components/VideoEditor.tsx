import * as React from "react";
import { ASK_API } from "@/lib/brand";
import { api } from "@/lib/api";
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
  const load = React.useCallback(() => {
    api<Project>(`${ASK_API}/video-projects/by-job/${jobId}`).then(setProject).catch(() => setErr("This video isn't ready to edit yet."));
  }, [jobId]);
  React.useEffect(() => { load(); }, [load]);

  const edit = async (body: Record<string, unknown>) => {
    if (!project) return;
    setBusy(true); setErr("");
    try { setProject(await api<Project>(`${ASK_API}/video-projects/${project.id}/edit`, body)); }
    catch { setErr("That edit didn't save. Try again."); }
    finally { setBusy(false); }
  };
  const saveScene = async (index: number, patch: Record<string, unknown>) => {
    if (!project) return;
    setBusy(true);
    try { setProject(await api<Project>(`${ASK_API}/video-projects/${project.id}/scenes/${index}`, patch)); }
    catch { setErr("That scene didn't save."); }
    finally { setBusy(false); }
  };
  const attach = async (index: number, file: File, source: string) => {
    if (!project) return;
    setBusy(true);
    try {
      const res = await fetch(`${ASK_API}/video-projects/${project.id}/scenes/${index}/attach?name=${encodeURIComponent(file.name)}&source_type=${source}`, {
        method: "POST", body: file, credentials: "include",
      });
      if (!res.ok) throw new Error("upload");
      setProject(await res.json());
    } catch { setErr("The upload didn't attach. Try a shorter clip or a photo."); }
    finally { setBusy(false); }
  };

  return (
    <div className="fixed inset-0 z-40 flex justify-end bg-black/40" role="dialog" aria-label="Edit Video">
      <div className="flex h-full w-full max-w-xl flex-col gap-3 overflow-y-auto bg-background p-4 shadow-xl">
        <div className="flex items-center justify-between">
          <h2 className="font-display text-[22px]">Edit Video</h2>
          <Button variant="ghost" onClick={onClose}>Close</Button>
        </div>
        {err && <p className="text-[13px] text-warn">{err}</p>}
        {!project && !err && <p className="text-[13px] text-muted-foreground">Loading the timeline…</p>}
        {project && <>
          {project.url && <video src={project.url} controls className="max-h-64 w-full rounded bg-black" />}
          <label className="text-[13px]">Hook caption
            <input className="mt-1 w-full rounded border p-2" defaultValue={project.hook} onBlur={(e) => edit({ action: "post", hook: e.target.value })} />
          </label>
          <label className="text-[13px]">Call to action
            <input className="mt-1 w-full rounded border p-2" defaultValue={project.cta} onBlur={(e) => edit({ action: "post", cta: e.target.value })} />
          </label>
          <label className="flex items-center gap-2 text-[13px]">
            <input type="checkbox" checked={!!project.captions} onChange={(e) => edit({ action: "post", captions: e.target.checked })} /> Burned-in captions
          </label>
          <label className="flex items-center gap-2 text-[13px]">
            <input type="checkbox" checked={!!project.music} onChange={(e) => edit({ action: "post", music: e.target.checked })} /> Music bed
          </label>
          <label className="text-[13px]">Music volume
            <input type="range" min={0} max={1} step={0.02} defaultValue={project.music_volume ?? 0.18}
              onMouseUp={(e) => edit({ action: "post", music_volume: Number((e.target as HTMLInputElement).value) })} />
          </label>
          <div className="grid gap-2">
            {project.scenes.map((scene, index) => (
              <div key={scene.n} className="rounded-lg border p-3 text-[13px]">
                <p className="font-medium">Scene {scene.n} · {scene.source_type || "generated"}</p>
                <textarea aria-label={`Scene ${scene.n} style`} className="mt-2 w-full rounded border p-2" rows={2} defaultValue={scene.style_directive}
                  onBlur={(e) => saveScene(index, { style_directive: e.target.value })} />
                <div className="mt-2 flex flex-wrap items-center gap-2">
                  <label>Seconds <input className="w-16 rounded border p-1" type="number" min={1} max={180} defaultValue={scene.duration_s}
                    onBlur={(e) => edit({ action: "trim", index, seconds: Number(e.target.value) })} /></label>
                  <Button size="sm" disabled={busy} onClick={() => edit({ action: "regenerate", index })}>Regenerate scene</Button>
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => edit({ action: "duplicate", index })}>Duplicate</Button>
                  <Button size="sm" variant="ghost" disabled={busy} onClick={() => edit({ action: "delete", index })}>Delete</Button>
                  {index > 0 && <Button size="sm" variant="ghost" disabled={busy} onClick={() => {
                    const order = project.scenes.map((_, i) => i);
                    [order[index - 1], order[index]] = [order[index], order[index - 1]];
                    edit({ action: "reorder", order });
                  }}>Move up</Button>}
                </div>
                <label className="mt-2 block">Add your face, a presenter clip, or b-roll
                  <input className="mt-1 block" type="file" accept="image/*,video/*" onChange={(e) => {
                    const file = e.target.files?.[0];
                    if (file) attach(index, file, file.type.startsWith("image/") ? "member_real_face" : "uploaded_clip");
                  }} />
                </label>
              </div>
            ))}
          </div>
          <div className="flex flex-wrap gap-2">
            <Button disabled={busy} onClick={async () => {
              if (!project) return;
              setBusy(true);
              try {
                setProject(await api<Project>(`${ASK_API}/video-projects/${project.id}/scenes`, {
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
    </div>
  );
}
