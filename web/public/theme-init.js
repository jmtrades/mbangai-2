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
