import "./lib/csrf";   // P0-09: first, so every write carries the token
import { StrictMode, lazy, Suspense } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import App from "./App";
import { AppErrorBoundary } from "@/components/Resilience";
const CallRoom = lazy(() => import("@/components/MemberCall"));
const root = document.getElementById("root")!;
createRoot(root).render(<StrictMode><AppErrorBoundary>
  {root.dataset.callRoom === "local" ? (
    <main className="mx-auto max-w-3xl space-y-5 p-4 sm:p-8">
      <a href="/#/voice" className="inline-block py-2 text-sm underline">Back to the voice agent</a>
      <Suspense fallback={<p role="status">Opening your call…</p>}>
        <CallRoom modes={{ coach: "Coach" }} inRoom />
      </Suspense>
    </main>
  ) : <App />}
</AppErrorBoundary></StrictMode>);
// Installable app (PWA): register the app-shell service worker in production builds served under /preview/.
if (import.meta.env.PROD && "serviceWorker" in navigator && location.pathname.startsWith("/preview/")) {
  window.addEventListener("load", () => { navigator.serviceWorker.register("/preview/sw.js", { scope: "/preview/" }).catch(() => undefined); });
}
