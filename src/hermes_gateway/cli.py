"""`hermes` CLI dispatcher."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Sequence

from hermes_gateway import __version__, gateway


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
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    args = _build_parser().parse_args(argv)
    gateway.configure_logging(args.verbose)

    if args.command == "gateway":
        return gateway.run(pidfile_path=args.pidfile)

    return 2
