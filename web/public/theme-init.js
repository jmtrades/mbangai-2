// Applies the colour theme before first paint (no flash). External file so the CSP needs no inline script.
// v5 (3 Dec 2026): dark is the default. "mb-theme" holds an explicit choice ("light", "dark" or "system"); nothing saved = dark.
try{var t=localStorage.getItem("mb-theme")||"dark";if(t==="dark"||(t==="system"&&matchMedia("(prefers-color-scheme: dark)").matches))document.documentElement.classList.add("dark");else document.documentElement.classList.remove("dark")}catch(e){document.documentElement.classList.add("dark")}
