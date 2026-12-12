import "./lib/csrf";   // P0-09: first, so every write carries the token
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "./index.css";
import App from "./App";
import { AppErrorBoundary } from "@/components/Resilience";
createRoot(document.getElementById("root")!).render(<StrictMode><AppErrorBoundary><App /></AppErrorBoundary></StrictMode>);
// Installable app (PWA): register the app-shell service worker in production builds served under /preview/.
if (import.meta.env.PROD && "serviceWorker" in navigator && location.pathname.startsWith("/preview/")) {
  window.addEventListener("load", () => { navigator.serviceWorker.register("/preview/sw.js", { scope: "/preview/" }).catch(() => undefined); });
}
