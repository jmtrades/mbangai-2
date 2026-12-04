import { defineConfig } from "vite";
import react from "@vitejs/plugin-react";
import tailwindcss from "@tailwindcss/vite";
import { fileURLToPath, URL } from "node:url";

// Served by the FastAPI app at / and /preview/ (same origin, same session cookie); assets under /preview/assets. Classic UI: /classic/.
// Two entries (ux1): index.html is the signed-in app; door.html is the public front door (landing + sign-in/up). The public proxy
// serves door.html to anyone without a session and only the asset files in dist/door-assets.json (scripts/door-assets.mjs).
export default defineConfig({
  base: "/preview/",
  plugins: [react(), tailwindcss()],
  resolve: { alias: { "@": fileURLToPath(new URL("./src", import.meta.url)) } },
  server: { port: 5173, proxy: { "/api": "http://127.0.0.1:8850" } },
  build: {
    // v6: fonts are never inlined as data: URLs (the app CSP is font-src 'self'); a few tiny font subsets were under the 4 KB limit
    assetsInlineLimit: (file: string) => (/\.(woff2?|ttf|otf)$/.test(file) ? false : undefined),
    outDir: "dist", emptyOutDir: true, sourcemap: false, chunkSizeWarningLimit: 900, manifest: true,
    // DOOR_ONLY=1: build just the public door (a low-memory check; never deploy that output)
    rollupOptions: { input: process.env.DOOR_ONLY === "1" ? { door: fileURLToPath(new URL("./door.html", import.meta.url)) }
      : { app: fileURLToPath(new URL("./index.html", import.meta.url)), door: fileURLToPath(new URL("./door.html", import.meta.url)) } },
  },
});
