"""Process start-time token: (pid, start) names one process; a reused pid gets a different start, so a stored "pid:start" claim
can be checked for liveness on the same box. Linux reads /proc/<pid>/stat field 22 (clock ticks since boot), exactly as before.
Windows has no /proc: the creation FILETIME from GetProcessTimes plays the same role (None once the process has exited)."""
import os

def pstart(pid):
    """-> start token string for a live process, or None (gone / unknown)."""
    if os.name == "nt": return _pstart_nt(pid)
    try: return open(f"/proc/{int(pid)}/stat").read().rsplit(")", 1)[1].split()[19]
    except Exception: return None

def _pstart_nt(pid):
    try:
        import ctypes
        from ctypes import wintypes
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        k32.OpenProcess.restype = wintypes.HANDLE
        k32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        k32.GetProcessTimes.argtypes = (wintypes.HANDLE,) + (ctypes.POINTER(wintypes.FILETIME),) * 4
        k32.GetExitCodeProcess.argtypes = (wintypes.HANDLE, ctypes.POINTER(wintypes.DWORD))
        k32.CloseHandle.argtypes = (wintypes.HANDLE,)
        h = k32.OpenProcess(0x1000, False, int(pid))   # PROCESS_QUERY_LIMITED_INFORMATION
        if not h: return None
        try:
            code = wintypes.DWORD()
            if not k32.GetExitCodeProcess(h, ctypes.byref(code)) or code.value != 259: return None   # 259 = STILL_ACTIVE
            ft = [wintypes.FILETIME() for _ in range(4)]
            if not k32.GetProcessTimes(h, *(ctypes.byref(f) for f in ft)): return None
            return str((ft[0].dwHighDateTime << 32) | ft[0].dwLowDateTime)
        finally: k32.CloseHandle(h)
    except Exception: return None
