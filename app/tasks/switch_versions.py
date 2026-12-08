"""Cron-style version switch task:

python -m app.tasks.switch_versions --now 2027-03-01T00:00:00Z
"""

from __future__ import annotations

import argparse
import json
import sys
from datetime import datetime, timezone

from ..clock import as_utc
from ..db import get_sessionmaker
from ..service import activate_due_versions


def parse_now(raw: str | None) -> datetime:
    if not raw:
        return datetime.now(timezone.utc)
    value = raw.strip().replace("Z", "+00:00")
    return as_utc(datetime.fromisoformat(value))


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.tasks.switch_versions",
        description="Activate scheduled reward-rule versions whose effective_from has passed.",
    )
    parser.add_argument(
        "--now",
        default=None,
        help="ISO-8601 instant to evaluate (default: current UTC time)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="report what would change without committing",
    )
    args = parser.parse_args(argv)

    now = parse_now(args.now)
    session = get_sessionmaker()()
    try:
        if args.dry_run:
            activated, retired = activate_due_versions(session, now, commit=False)
            session.rollback()
        else:
            activated, retired = activate_due_versions(session, now)
        result = {
            "switched_at": now.isoformat().replace("+00:00", "Z"),
            "dry_run": bool(args.dry_run),
            "activated": activated,
            "retired": retired,
        }
        print(json.dumps(result, ensure_ascii=False, indent=2))
        return 0
    finally:
        session.close()


if __name__ == "__main__":
    sys.exit(main())
