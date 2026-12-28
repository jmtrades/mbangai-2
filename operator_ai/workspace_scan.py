"""Keep cross-database owner dashboards responsive during slow tenant reads."""
from concurrent.futures import ThreadPoolExecutor, wait

_POOL = ThreadPoolExecutor(max_workers=8, thread_name_prefix="workspace-overview")


def bounded(rows, read, timeout=1.35, cap=256):
    futures = [_POOL.submit(read, item) for item in rows[:cap]]
    done, pending = wait(futures, timeout=timeout)
    for future in pending:
        future.cancel()
    data = [f.result() for f in futures if f in done and not f.exception()]
    partial = len(data) != len(rows) or any(isinstance(row, dict) and row.get("error") for row in data)
    return data, {"partial": partial, "truncated_note": "Some workspaces are still loading. Refresh for an updated count." if partial else ""}
