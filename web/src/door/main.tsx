// Public front door bundle (ux1). Anonymous visitors only ever download THIS entry: landing, sign-in, sign-up, invite join,
// password reset, waitlist and the legal pages. It never imports the app (screens, feature lists, API route names), and the
// public proxy only serves the asset files listed in dist/door-assets.json to anyone without a valid session.
import { StrictMode } from "react";
import { createRoot } from "react-dom/client";
import "../index.css";
import { Door } from "./Door";
createRoot(document.getElementById("root")!).render(<StrictMode><Door /></StrictMode>);
