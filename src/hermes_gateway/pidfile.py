"""Advisory PID lockfile.

Uses `fcntl.flock(LOCK_EX | LOCK_NB)` for mutual exclusion. The OS releases
the lock automatically when the owning process exits (even on SIGKILL or
crash), so stale PID files never block a new instance — which is the root
cause of the classic "PID file race lost" error.
"""

from __future__ import annotations

import errno
import fcntl
import os
from pathlib import Path
from typing import Optional


class PidFileLockedError(RuntimeError):
    """Raised when another live instance already holds the lock."""

    def __init__(self, path: Path, holder_pid: Optional[int]) -> None:
        self.path = path
        self.holder_pid = holder_pid
        detail = f"pid={holder_pid}" if holder_pid else "pid=unknown"
        super().__init__(f"another gateway instance holds {path} ({detail})")


class PidFile:
    """Context manager that holds an exclusive advisory lock on a PID file."""

    def __init__(self, path: os.PathLike[str] | str) -> None:
        self.path = Path(path)
        self._fd: Optional[int] = None

    def __enter__(self) -> "PidFile":
        self.acquire()
        return self

    def __exit__(self, exc_type, exc, tb) -> None:
        self.release()

    def acquire(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        # O_CREAT | O_RDWR — do NOT truncate yet; truncating before locking
        # would race with a concurrent holder that is still reading its own pid.
        fd = os.open(self.path, os.O_RDWR | os.O_CREAT, 0o644)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            holder = _read_pid(fd)
            os.close(fd)
            if e.errno in (errno.EAGAIN, errno.EWOULDBLOCK, errno.EACCES):
                raise PidFileLockedError(self.path, holder) from None
            raise

        # We own the lock. Safe to overwrite the file contents now.
        os.ftruncate(fd, 0)
        os.write(fd, f"{os.getpid()}\n".encode("ascii"))
        os.fsync(fd)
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
            try:
                # Best-effort cleanup. If another process has already taken
                # over, their own acquire() re-creates the file, so unlink
                # here is harmless at worst.
                self.path.unlink()
            except FileNotFoundError:
                pass


def _read_pid(fd: int) -> Optional[int]:
    try:
        os.lseek(fd, 0, os.SEEK_SET)
        data = os.read(fd, 64).decode("ascii", errors="replace").strip()
        return int(data) if data else None
    except (OSError, ValueError):
        return None
