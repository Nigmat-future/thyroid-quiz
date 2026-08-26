"""Reopen partially submitted attempts so doctors can finish missing answers."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import SessionLocal  # noqa: E402
from app.services.reopen_attempts import reopen_partial_attempts  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Reopen partially submitted attempts for补做缺题."
    )
    parser.add_argument(
        "--username",
        action="append",
        dest="usernames",
        help="Limit to specific usernames (repeatable).",
    )
    parser.add_argument(
        "--attempt-id",
        action="append",
        dest="attempt_ids",
        type=int,
        help="Limit to specific attempt IDs (repeatable).",
    )
    parser.add_argument(
        "--task-code",
        default="fna_binary_5class",
        help="Task code to scope reopen (default: fna_binary_5class).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually reopen attempts. Without this flag, dry-run only.",
    )
    args = parser.parse_args()

    with SessionLocal() as db:
        actions, reopened_count = reopen_partial_attempts(
            db,
            usernames=args.usernames,
            attempt_ids=args.attempt_ids,
            task_code=args.task_code,
            dry_run=not args.apply,
        )
        if not actions:
            print("No partially submitted attempts found.")
            return
        print(f"Found {len(actions)} partially submitted attempt(s).")
        for action in actions:
            print(
                f"- {action.display_name or action.username} ({action.username}) "
                f"{action.task_code} batch {action.batch_index + 1}: "
                f"attempt #{action.attempt_id} "
                f"{action.answered}/{action.total} (缺 {action.unanswered} 题)"
            )
        if args.apply:
            print(f"Reopened {reopened_count} attempt(s).")
        else:
            print(f"Dry run only. Would reopen {len(actions)} attempt(s).")


if __name__ == "__main__":
    main()
