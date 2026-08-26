"""按任务编码删除研究任务及其题目、判读记录。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import delete, select  # noqa: E402

from app.db import SessionLocal  # noqa: E402
from app.models import Answer, Attempt, Task  # noqa: E402


def delete_task(code: str) -> bool:
    with SessionLocal() as db:
        task = db.scalar(select(Task).where(Task.code == code))
        if task is None:
            return False
        attempt_ids = select(Attempt.id).where(Attempt.task_id == task.id)
        db.execute(delete(Answer).where(Answer.attempt_id.in_(attempt_ids)))
        db.execute(delete(Attempt).where(Attempt.task_id == task.id))
        db.delete(task)
        db.commit()
        return True


def main() -> None:
    parser = argparse.ArgumentParser(description="Delete a research task by code.")
    parser.add_argument("code", help="Task code, e.g. sec_draft")
    args = parser.parse_args()
    if delete_task(args.code):
        print(f"Deleted task {args.code!r}.")
    else:
        print(f"Task {args.code!r} not found.", file=sys.stderr)
        raise SystemExit(1)


if __name__ == "__main__":
    main()
