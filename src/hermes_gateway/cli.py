"""`hermes` CLI dispatcher."""

from __future__ import annotations

import argparse
import os
from pathlib import Path
from typing import Sequence

from hermes_gateway import __version__, gateway, pidfile


def _build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="hermes", description="Hermes Gateway CLI")
    parser.add_argument("--version", action="version", version=f"hermes {__version__}")
    parser.add_argument("-v", "--verbose", action="store_true", help="verbose logging")

    sub = parser.add_subparsers(dest="command", required=True)

    g = sub.add_parser("gateway", help="run the messaging + cron gateway")
    g.add_argument(
        "--pidfile",
        type=Path,
        default=None,
        help="path to PID lockfile (default: $XDG_RUNTIME_DIR/hermes-gateway.pid)",
    )
    g.add_argument(
        "--force",
        action="store_true",
        help="if another instance holds the lock, terminate it and take over",
    )

    d = sub.add_parser("doctor", help="diagnose pidfile / lock state")
    d.add_argument("--pidfile", type=Path, default=None)
    d.add_argument(
        "--clear",
        action="store_true",
        help="if the lock is not held, truncate the pidfile contents",
    )
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    gateway.configure_logging(args.verbose)

    if args.command == "gateway":
        return gateway.run(pidfile_path=args.pidfile, force=args.force)

    if args.command == "doctor":
        return _doctor(args.pidfile or gateway.default_pidfile_path(), clear=args.clear)

    return 2


def _doctor(path: Path, *, clear: bool) -> int:
    print(f"pidfile: {path}")
    if not path.exists():
        print("  status: absent (no prior instance left a file here)")
        return 0

    holder = pidfile.read_holder(path)
    locked = pidfile.is_locked(path)
    alive = holder is not None and _pid_alive(holder)

    print(f"  recorded pid: {holder if holder is not None else '(empty)'}")
    print(f"  recorded pid alive: {alive}")
    print(f"  flock held: {locked}")

    if locked:
        print("  verdict: a live instance is running — do not start another.")
        print("           use `hermes gateway --force` to evict it.")
        return 1

    print("  verdict: stale file, no live holder. safe to start.")
    if clear:
        try:
            path.write_text("")
            print("  cleared file contents.")
        except OSError as e:
            print(f"  failed to clear: {e}")
            return 1
    return 0


def _pid_alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
        return True
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
