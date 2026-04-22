"""Gateway runtime: banner, PID lock, scheduler, graceful shutdown."""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import sys
from pathlib import Path
from typing import Optional

from hermes_gateway.pidfile import PidFile, PidFileLockedError
from hermes_gateway.scheduler import Scheduler

log = logging.getLogger("hermes.gateway")

BANNER = (
    "┌─────────────────────────────────────────────────────────┐\n"
    "│           ⚕ Hermes Gateway Starting...                 │\n"
    "├─────────────────────────────────────────────────────────┤\n"
    "│  Messaging platforms + cron scheduler                    │\n"
    "│  Press Ctrl+C to stop                                   │\n"
    "└─────────────────────────────────────────────────────────┘"
)


def default_pidfile_path() -> Path:
    runtime_dir = os.environ.get("XDG_RUNTIME_DIR") or f"/tmp/hermes-{os.getuid()}"
    return Path(runtime_dir) / "hermes-gateway.pid"


def run(pidfile_path: Optional[Path] = None, *, force: bool = False) -> int:
    """Entry point for `hermes gateway`. Returns a process exit code."""
    print(BANNER, flush=True)

    path = pidfile_path or default_pidfile_path()
    try:
        with PidFile(path, force=force):
            return asyncio.run(_serve())
    except PidFileLockedError as e:
        log.error("another gateway instance is already running (%s)", e)
        log.error("run `hermes doctor` to inspect, or `hermes gateway --force` to evict.")
        return 1
    except KeyboardInterrupt:
        log.info("shutdown requested")
        return 0


async def _serve() -> int:
    scheduler = Scheduler()
    await scheduler.start()

    stop = asyncio.Event()
    loop = asyncio.get_running_loop()
    for sig in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(sig, stop.set)
        except NotImplementedError:
            # Windows fallback — SIGINT still bubbles up as KeyboardInterrupt.
            pass

    log.info("gateway ready (pid=%d)", os.getpid())
    try:
        await stop.wait()
    finally:
        await scheduler.stop()
        log.info("gateway stopped")
    return 0


def configure_logging(verbose: bool = False) -> None:
    level = logging.DEBUG if verbose else logging.INFO
    logging.basicConfig(
        level=level,
        format="%(levelname)s %(name)s: %(message)s",
        stream=sys.stderr,
    )
