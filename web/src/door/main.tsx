// Public front door bundle (ux1). Anonymous visitors only ever download THIS entry: landing, sign-in, sign-up, invite join,
// password reset, waitlist and the legal pages. It never imports the app (screens, feature lists, API route names), and the
// public proxy only serves the asset files listed in dist/door-assets.json to anyone without a valid session.
// Landing v2 (15 Nov 2026): door.html carries the prerendered landing (data-prerendered="home"). On the home route we hydrate it;
// on any other route (door.html's head script marks <html class="door-app">) we render that screen fresh.
import "../lib/csrf";   // P0-09: first, so every write carries the token
import { StrictMode } from "react";
import { createRoot, hydrateRoot } from "react-dom/client";
import "../index.css";
import { Door, isHomeRoute } from "./Door";
import { AppErrorBoundary } from "@/components/Resilience";
const el = document.getElementById("root")!;
const app = <StrictMode><AppErrorBoundary><Door /></AppErrorBoundary></StrictMode>;
// 15 Nov: the route is checked in JS too (isHomeRoute), so a sign-in/sign-up link never hydrates the landing markup (React #418/#423/#425).
if (el.dataset.prerendered === "home" && isHomeRoute() && !document.documentElement.classList.contains("door-app")) hydrateRoot(el, app);
else { el.textContent = ""; createRoot(el).render(app); requestAnimationFrame(() => document.documentElement.classList.remove("door-app")); }
// A late bundle must clear the manual recovery notice without navigating.
document.documentElement.dataset.doorReady = "1";
document.documentElement.classList.remove("door-retry");
