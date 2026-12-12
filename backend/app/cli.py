"""Maintenance commands.

Usage (from backend/):
    .venv/bin/python -m app.cli refresh-directory   # download the SEC ticker directory now
"""

from __future__ import annotations

import argparse
import sys

from app.config import get_settings
from app.main import build_services
from app.providers.base import ProviderError


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="python -m app.cli")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser(
        "refresh-directory", help="Download the SEC company ticker directory into the local cache."
    )
    parser.parse_args(argv)

    service = build_services(get_settings()).directory
    try:
        count = service.refresh()
    except ProviderError as exc:
        print(f"Refresh failed: {exc}", file=sys.stderr)
        return 1
    finally:
        service.close()
    print(f"Cached {count:,} tickers from SEC EDGAR.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
