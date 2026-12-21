// Applies the colour theme before first paint (no flash). External file so the CSP needs no inline script.
// v5 (3 Dec 2026): dark is the default. "mb-theme" holds an explicit choice ("light", "dark" or "system"); nothing saved = dark.
try{var t=localStorage.getItem("mb-theme")||"dark";if(t==="dark"||(t==="system"&&matchMedia("(prefers-color-scheme: dark)").matches))document.documentElement.classList.add("dark");else document.documentElement.classList.remove("dark")}catch(e){document.documentElement.classList.add("dark")}

// A missing entry chunk cannot show a React error boundary. Only offer a
// manual reload while the initial document is still waiting for React.
if (document.currentScript?.hasAttribute("data-workspace-entry")) {
  window.setTimeout(function recover() {
    var box = document.getElementById("workspace-start");
    if (!box) {
      if (!document.getElementById("root") && document.readyState === "loading") window.setTimeout(recover, 500);
      return;
    }
    box.setAttribute("aria-busy", "false");
    box.querySelector("p").textContent = "Your workspace is taking longer than usual to open. Check your connection or reload to try again.";
    var button = box.querySelector("button");
    button.hidden = false;
    button.addEventListener("click", function () {
      if (box.isConnected) window.location.reload();
    });
  }, 8000);
}

// On a cold Settings visit the browser can finish /api/me before the app
// bundle has even parsed. Use that window only for permitted, one-shot GETs.
// A new document, a new route or a new session must never inherit the results.
if (document.currentScript?.hasAttribute("data-settings-reads") &&
    /^#\/settings(?:[/?]|$)/.test(location.hash) && typeof AbortController !== "undefined") {
  (function () {
    const session = "/api/me";
    const route = location.hash;
    const pending = new Map();
    const expires = performance.now() + 8000;
    const timeout = setTimeout(clear, 8000);
    function clear() {
      clearTimeout(timeout);
      window.removeEventListener("pagehide", clear);
      window.removeEventListener("hashchange", clear);
      for (const { controller } of pending.values()) controller.abort();
      pending.clear();
      delete window.__initialSettings;
    }
    function read(path) {
      const controller = new AbortController();
      const response = fetch(path, { credentials: "same-origin", signal: controller.signal });
      // The normal API client handles status, retries, and session loss when
      // it claims this response. An abandoned promise must also be handled.
      response.catch(() => {});
      pending.set(path, { controller, response });
      return response;
    }
    window.addEventListener("pagehide", clear);
    window.addEventListener("hashchange", clear);
    window.__initialSettings = {
      clear,
      take(path, signal) {
        if (location.hash !== route || performance.now() >= expires) {
          clear();
          return;
        }
        const entry = pending.get(path);
        if (!entry) return;
        pending.delete(path);
        if (!pending.size) clear();
        if (signal.aborted) entry.controller.abort();
        else signal.addEventListener("abort", () => entry.controller.abort(), { once: true });
        return entry.response;
      },
    };
    read(session).then(async response => {
      if (!response.ok || response.redirected || !pending.has(session)) return;
      const me = await response.clone().json();
      if (!pending.has(session) || location.hash !== route || !me?.user || me.view_as ||
          !Array.isArray(me.features) || !me.features.includes("settings") ||
          (me.membership?.required && !me.membership.active)) return;
      if (me.user.role === "owner") {
        read("/api/assistant/autonomy");
        read("/api/office/rules?choices_only=1");
      }
      read("/api/settings");
    }).catch(() => {});
  })();
}
