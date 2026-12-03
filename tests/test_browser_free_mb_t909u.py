"""t909u: free memory for the browser gate is the cgroup limit minus the working set (usage - inactive file cache), so page cache from
reading the knowledge store no longer makes a healthy box refuse every web task as 'low memory'."""
import builtins, io

from operator_ai.agentpc import browser_session as BS

MB = 1 << 20


def _fake(files):
    real = builtins.open
    def op(path, *a, **k):
        if path in files: return io.StringIO(files[path])
        if str(path).startswith("/sys/fs/cgroup"): raise OSError("absent")
        return real(path, *a, **k)
    return op


def test_v2_subtracts_inactive_file(monkeypatch):
    monkeypatch.setattr(builtins, "open", _fake({"/sys/fs/cgroup/memory.max": str(2048 * MB), "/sys/fs/cgroup/memory.current": str(1900 * MB),
                                                 "/sys/fs/cgroup/memory.stat": f"anon {700 * MB}\nfile {1200 * MB}\ninactive_file {1000 * MB}\n"}))
    assert BS.free_mb() == 2048 - 900   # 1,148 MB really free, not 148


def test_v2_without_stat_stays_conservative(monkeypatch):
    monkeypatch.setattr(builtins, "open", _fake({"/sys/fs/cgroup/memory.max": str(2048 * MB), "/sys/fs/cgroup/memory.current": str(1900 * MB)}))
    assert BS.free_mb() == 148


def test_v1_total_inactive_file(monkeypatch):
    monkeypatch.setattr(builtins, "open", _fake({"/sys/fs/cgroup/memory/memory.limit_in_bytes": str(2048 * MB),
                                                 "/sys/fs/cgroup/memory/memory.usage_in_bytes": str(2000 * MB),
                                                 "/sys/fs/cgroup/memory/memory.stat": f"cache {1500 * MB}\ntotal_inactive_file {1200 * MB}\n"}))
    assert BS.free_mb() == 2048 - 800


def test_capacity_ok_with_cache_heavy_container(monkeypatch):
    monkeypatch.setattr(BS, "free_mb", lambda: 1100); monkeypatch.setattr(BS, "live_count", lambda m=None: 0)
    assert BS.capacity()["ok"] is True
