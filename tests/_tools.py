"""Where the installed command-line tools are, for tests that need one.

The suite runs each file with a minimal PATH (system folders only), which leaves out tools that are installed on the machine but
live in their own folder (git on Windows). A test that needs such a tool looks it up here instead of failing on the PATH.
"""
import os
import shutil

_GIT_PLACES = (r"C:\Program Files\Git\cmd\git.exe", r"C:\Program Files\Git\bin\git.exe", "/usr/bin/git", "/usr/local/bin/git", "/opt/homebrew/bin/git")


def git_exe():
    """Full path of git (PATH first, then the standard install folders); the bare name "git" when it is not installed."""
    return shutil.which("git") or next((p for p in _GIT_PLACES if os.path.isfile(p)), "git")


def ffmpeg_dir():
    """The folder that holds ffmpeg and ffprobe (PATH first, then the winget install folder on Windows); None when not installed."""
    hit = shutil.which("ffmpeg")
    if hit and shutil.which("ffprobe"): return os.path.dirname(hit)
    import glob
    base = os.path.join(os.environ.get("LOCALAPPDATA") or os.path.join(os.environ.get("USERPROFILE", ""), "AppData", "Local"),
                        "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "*", "bin")
    # the suite's clean environment has no LOCALAPPDATA / USERPROFILE, so also look under every profile on the system drive
    anyone = os.path.join(os.environ.get("SYSTEMDRIVE", "C:") + os.sep, "Users", "*", "AppData", "Local", "Microsoft", "WinGet", "Packages", "Gyan.FFmpeg*", "*", "bin")
    for d in sorted(glob.glob(base), reverse=True) + sorted(glob.glob(anyone), reverse=True):
        if os.path.isfile(os.path.join(d, "ffmpeg.exe")) and os.path.isfile(os.path.join(d, "ffprobe.exe")): return d
    for d in (r"C:\ProgramData\chocolatey\bin", r"C:\ffmpeg\bin"):
        if os.path.isfile(os.path.join(d, "ffmpeg.exe")) and os.path.isfile(os.path.join(d, "ffprobe.exe")): return d
    return None


def path_with(exe):
    """A PATH value that also reaches `exe` (an absolute path), for code under test that runs the tool by name."""
    cur = os.environ.get("PATH", "")
    return os.path.dirname(exe) + os.pathsep + cur if os.path.isabs(exe) else cur
