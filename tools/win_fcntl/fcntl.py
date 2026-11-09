"""Windows stand-in for the POSIX ``fcntl`` module (local development only).

Operator AI uses ``fcntl.flock`` for the leader lock (operator_ai/leader.py), the KB pack build lock
(operator_ai/kbstore.py), the knowledge-store write lock and a few schedule/spend locks. CPython has no
``fcntl`` on Windows, so this module lives in the venv's site-packages (NOT in the repository) and maps
``flock`` onto ``msvcrt.locking`` byte-range locks on the first byte of the file:

* LOCK_EX / LOCK_SH -> exclusive lock on byte 0 (Windows has no advisory shared locks; both are exclusive here).
* LOCK_NB           -> non-blocking; contention raises BlockingIOError (an OSError, which callers catch).
* LOCK_UN           -> unlock.
* Re-locking an fd this process already holds is a no-op, like flock(2).
* The OS releases the lock when the descriptor is closed or the process dies, like flock(2).

``ioctl`` and ``fcntl`` are not available on Windows: ``ioctl`` raises OSError(ENOTTY) (callers treat it as
"flag not supported"), ``fcntl`` accepts the FD_CLOEXEC/F_GETFL style calls as no-ops.
"""
import errno
import msvcrt
import os
import threading
import time

LOCK_SH = 1
LOCK_EX = 2
LOCK_NB = 4
LOCK_UN = 8

F_DUPFD = 0
F_GETFD = 1
F_SETFD = 2
F_GETFL = 3
F_SETFL = 4
FD_CLOEXEC = 1

_held = set()
_guard = threading.Lock()


def _fd(f):
    return f if isinstance(f, int) else f.fileno()


def _at_zero(fd, fn):
    pos = os.lseek(fd, 0, os.SEEK_CUR)
    os.lseek(fd, 0, os.SEEK_SET)
    try:
        return fn()
    finally:
        try:
            os.lseek(fd, pos, os.SEEK_SET)
        except OSError:
            pass


_held_ids = {}


def flock(f, operation):
    fd = _fd(f)
    if operation & LOCK_UN:
        with _guard:
            if fd in _held:
                try:
                    _at_zero(fd, lambda: msvcrt.locking(fd, msvcrt.LK_UNLCK, 1))
                except OSError:
                    pass
                _held.discard(fd)
        return
    if not operation & (LOCK_EX | LOCK_SH):
        raise OSError(errno.EINVAL, "invalid flock operation")
    ident = (os.fstat(fd).st_dev, os.fstat(fd).st_ino)    # a closed descriptor's number can come back on another file
    with _guard:
        if fd in _held and _held_ids.get(fd) == ident:
            return
        _held.discard(fd); _held_ids.pop(fd, None)
    nonblocking = bool(operation & LOCK_NB)
    while True:
        try:
            _at_zero(fd, lambda: msvcrt.locking(fd, msvcrt.LK_NBLCK, 1))
            with _guard:
                _held.add(fd); _held_ids[fd] = ident
            return
        except OSError as e:
            if nonblocking:
                raise BlockingIOError(errno.EWOULDBLOCK, "lock is held by another process") from e
            time.sleep(0.05)


def lockf(f, operation, length=0, start=0, whence=0):
    return flock(f, operation)


def fcntl(f, cmd, arg=0):
    if cmd in (F_GETFD, F_GETFL):
        return 0
    return 0


def ioctl(f, request, arg=0, mutate_flag=True):
    raise OSError(errno.ENOTTY, "ioctl is not supported on Windows")
