"""Where the headless-Chrome binary lives. Linux keeps the fixed path the deployment has always used (/usr/bin/google-chrome);
Windows (local development) has no /usr/bin, so the standard Chrome / Edge (Chromium) install locations are used instead.
OPERATOR_CHROME overrides both."""
import os, shutil

LINUX = "/usr/bin/google-chrome"

def path():
    if os.environ.get("OPERATOR_CHROME"): return os.environ["OPERATOR_CHROME"]
    if os.name != "nt": return LINUX
    cands = [shutil.which("chrome"), shutil.which("msedge")]
    for base in (os.environ.get("ProgramFiles"), os.environ.get("ProgramFiles(x86)"), os.environ.get("LOCALAPPDATA")):
        if base:
            cands += [os.path.join(base, "Google", "Chrome", "Application", "chrome.exe"), os.path.join(base, "Microsoft", "Edge", "Application", "msedge.exe")]
    return next((c for c in cands if c and os.path.isfile(c)), LINUX)
