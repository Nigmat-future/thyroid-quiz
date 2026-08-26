"""Remove duplicate submitted attempts, keeping the latest per user/task/batch."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from app.db import SessionLocal  # noqa: E402
from app.services.dedupe_attempts import dedupe_submitted_attempts  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Delete earlier duplicate submitted attempts, keeping the latest."
    )
    parser.add_argument(
        "--username",
        action="append",
        dest="usernames",
        help="Limit cleanup to specific usernames (repeatable).",
    )
    parser.add_argument(
        "--task-code",
        default="fna_binary_5class",
        help="Task code to scope cleanup (default: fna_binary_5class).",
    )
    parser.add_argument(
        "--apply",
        action="store_true",
        help="Actually delete duplicates. Without this flag, dry-run only.",
    )
    args = parser.parse_args()

    with SessionLocal() as db:
        actions, removed_count = dedupe_submitted_attempts(
            db,
            usernames=args.usernames,
            task_code=args.task_code,
            dry_run=not args.apply,
        )
        if not actions:
            print("No duplicate submitted attempts found.")
            return
        print(f"Found {len(actions)} duplicate batch slot(s).")
        for action in actions:
            print(
                f"- {action.display_name or action.username} ({action.username}) "
                f"{action.task_code} batch {action.batch_index + 1}: "
                f"keep #{action.kept_attempt_id}; remove {action.removed_attempt_ids}"
            )
        if args.apply:
            print(f"Deleted {removed_count} duplicate attempt(s).")
        else:
            print(f"Dry run only. Would delete {removed_count} attempt(s).")


if __name__ == "__main__":
    main()
