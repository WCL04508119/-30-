"""Race-free PID lockfile.

Design notes
------------
We rely on ``fcntl.flock(LOCK_EX | LOCK_NB)``. flock is keyed by the open
file's *inode*, not by its path. That has two consequences the naive
implementations always get wrong:

1. **Never unlink the pidfile on release.** If holder A unlinks after B
   has already opened the same path and taken the lock, a future process
   C will ``open(path, O_CREAT)`` and get a *new* inode — C's flock will
   succeed even though B is still running. Two live holders, corruption.
   We therefore keep the file around and only truncate its contents.

2. **The file path is stable; the inode must also be stable.** If some
   external cleanup deletes the pidfile while we hold it, a fresh opener
   sees a new inode and can acquire a second lock. We re-validate the
   inode at acquire time (open → fstat → stat(path), retry if they
   diverge) so we never end up locking an already-unlinked file.

A stale pidfile left behind by a crashed prior process is *not* a
problem: the kernel released that flock when the process died, so
``LOCK_NB`` succeeds on the next start. That is the root fix for the
"PID file race lost" error.
"""

from __future__ import annotations

import errno
import fcntl
import os
import signal
from pathlib import Path
from typing import Optional


class PidFileLockedError(RuntimeError):
    """Raised when another *live* instance already holds the lock."""

    def __init__(self, path: Path, holder_pid: Optional[int]) -> None:
        self.path = path
        self.holder_pid = holder_pid
        detail = f"pid={holder_pid}" if holder_pid else "pid=unknown"
        super().__init__(f"another gateway instance holds {path} ({detail})")


class PidFile:
    """Context manager holding an exclusive advisory lock on a pidfile."""

    def __init__(self, path: os.PathLike[str] | str, *, force: bool = False) -> None:
        self.path = Path(path)
        self.force = force
        self._fd: Optional[int] = None

    def __enter__(self) -> "PidFile":
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()

    # ------------------------------------------------------------------
    # acquire / release
    # ------------------------------------------------------------------
    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)

        fd = self._open_stable()
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            if e.errno not in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EACCES):
                os.close(fd)
                raise

            holder = _read_pid(fd)
            if self.force and holder and holder != os.getpid():
                os.close(fd)
                _terminate(holder)
                # Retry once — the holder is (hopefully) gone now.
                fd = self._open_stable()
                try:
                    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    os.close(fd)
                    raise PidFileLockedError(self.path, holder) from None
            else:
                os.close(fd)
                raise PidFileLockedError(self.path, holder) from None

        # We own the inode. Safe to overwrite the contents now.
        try:
            os.ftruncate(fd, 0)
            os.write(fd, f"{os.getpid()}\n".encode("ascii"))
            os.fsync(fd)
        except OSError:
            os.close(fd)
            raise
        self._fd = fd

    def release(self) -> None:
        if self._fd is None:
            return
        fd, self._fd = self._fd, None
        try:
            os.ftruncate(fd, 0)
        except OSError:
            pass
        try:
            fcntl.flock(fd, fcntl.LOCK_UN)
        finally:
            os.close(fd)
        # Intentionally DO NOT unlink. See module docstring, note 1.

    # ------------------------------------------------------------------
    # helpers
    # ------------------------------------------------------------------
    def _open_stable(self) -> int:
        """Open the pidfile and ensure the fd points at the path's inode.

        A concurrent rm/replace between ``open`` and ``flock`` could
        otherwise hand us a dangling fd that we would then lock in
        isolation. Retry until the fd's inode matches the path's inode.
        """
        for _ in range(5):
            fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
            try:
                fd_stat = os.fstat(fd)
                path_stat = os.stat(self.path)
            except FileNotFoundError:
                os.close(fd)
                continue
            if (fd_stat.st_ino, fd_stat.st_dev) == (path_stat.st_ino, path_stat.st_dev):
                return fd
            os.close(fd)
        raise OSError(errno.EBUSY, f"pidfile churn on {self.path}")


def read_holder(path: os.PathLike[str] | str) -> Optional[int]:
    """Return the PID recorded in the file, or None if unreadable/empty."""
    try:
        with open(path, "r", encoding="ascii") as f:
            data = f.read(64).strip()
    except FileNotFoundError:
        return None
    try:
        return int(data) if data else None
    except ValueError:
        return None


def is_locked(path: os.PathLike[str] | str) -> bool:
    """True iff some live process currently holds the flock on ``path``."""
    p = Path(path)
    if not p.exists():
        return False
    fd = os.open(p, os.O_RDWR)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            if e.errno in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EACCES):
                return True
            raise
        fcntl.flock(fd, fcntl.LOCK_UN)
        return False
    finally:
        os.close(fd)


def _read_pid(fd: int) -> Optional[int]:
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        data = os.read(fd, 64).decode("ascii", errors="replace").strip()
        return int(data) if data else None
    except (OSError, ValueError):
        return None


def _terminate(pid: int, timeout: float = 3.0) -> None:
    """SIGTERM the holder; escalate to SIGKILL if it refuses to die."""
    import time

    try:
        os.kill(pid, signal.SIGTERM)
    except ProcessLookupError:
        return
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return
        time.sleep(0.1)
    try:
        os.kill(pid, signal.SIGKILL)
    except ProcessLookupError:
        pass
