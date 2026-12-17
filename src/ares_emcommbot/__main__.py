"""Local exercise console. Run with PYTHONPATH=src python -m ares_emcommbot."""
import argparse
import pwd
import json
import os
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from . import __version__
from .dashboard import serve
from .inbox import database, import_fixtures, source_health, timeline, timestamp


def positive_int(raw):
    number = int(raw)
    if not 0 < number <= 2_147_483_647:
        raise argparse.ArgumentTypeError("expected a positive integer up to 2147483647")
    return number


def port_number(raw):
    port = int(raw)
    if not 0 <= port <= 65535:
        raise argparse.ArgumentTypeError("expected a port from 0 through 65535")
    return port


def aware_time(raw):
    try:
        result = datetime.fromisoformat(raw)
        if result.tzinfo is not None:
            return result
    except ValueError:
        pass
    raise argparse.ArgumentTypeError("expected an ISO 8601 timestamp with an offset")


def emit(value):
    print(json.dumps(value, sort_keys=True, allow_nan=False))


def main():
    os.umask(0o077)
    parser = argparse.ArgumentParser(description="Private ARES exercise inbox")
    parser.add_argument("--version", action="version", version=f"ARESemcommBot {__version__}")
    parser.add_argument("--db", type=Path, default=Path("data/exercise/events.sqlite3"))
    commands = parser.add_subparsers(dest="command", required=True)
    importer = commands.add_parser("import", help="Import exercise .json and .jsonl fixtures")
    importer.add_argument("fixtures", type=Path, nargs="+")
    view = commands.add_parser("timeline", help="Show recent exercise events as JSONL")
    view.add_argument("--area", help="Filter by the exact event area ID")
    view.add_argument("--timezone", default="America/Chicago", help="IANA display zone")
    view.add_argument("--limit", type=positive_int, default=50)
    health = commands.add_parser("health", help="Show exercise source freshness and reported state")
    health.add_argument("--area", help="Filter by the exact event area ID")
    health.add_argument("--stale-after", type=positive_int, default=180, metavar="SECONDS")
    health.add_argument("--as-of", type=aware_time, metavar="TIMESTAMP")
    browser = commands.add_parser("dashboard", help="Open a private exercise dashboard on loopback")
    browser.add_argument("--area", default="us-ky-warren", help="Exact exercise area ID")
    browser.add_argument("--timezone", default="America/Chicago", help="IANA display zone")
    browser.add_argument("--stale-after", type=positive_int, default=180, metavar="SECONDS")
    browser.add_argument("--port", type=port_number, default=8103, help="Use 0 for a free port")
    browser.add_argument("--operator", default=pwd.getpwuid(os.getuid()).pw_name,
                         help="Audit identity for this local session (default: OS account)")
    args = parser.parse_args()
    now = datetime.now(timezone.utc)

    try:
        if args.command == "import":
            result = import_fixtures(args.db, args.fixtures, timestamp(now))
            emit(result)
            return 2 if result["rejected"] else 0
        if args.command == "dashboard":
            serve(args, ZoneInfo(args.timezone))
            return 0
        with database(args.db) as db:
            if args.command == "timeline":
                zone = ZoneInfo(args.timezone)
                for event in timeline(db, args.area, args.limit, zone):
                    emit(event)
            else:
                emit(source_health(db, args.area, args.as_of or now, args.stale_after))
    except (OSError, sqlite3.Error, ValueError, ZoneInfoNotFoundError) as error:
        print(f"ARESemcommBot: {error}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main())
