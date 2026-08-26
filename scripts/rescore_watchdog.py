"""Watchdog: keep launching rescore batches until the target CSV set is done."""

from __future__ import annotations

import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
CHECKPOINT = ROOT / ".tmp" / "rescore_45dim" / "results.jsonl"
UNMATCHED = ROOT / ".tmp" / "unmatched_for_rescore.csv"
HONEST_NON_CQ = ROOT / ".tmp" / "honest_non_cq_for_rescore.csv"
LOG = ROOT / ".tmp" / "rescore_watchdog.log"


def unique_ok() -> set[int]:
    if not CHECKPOINT.exists():
        return set()
    done: set[int] = set()
    for line in CHECKPOINT.read_text(encoding="utf-8").splitlines():
        try:
            import json

            obj = json.loads(line)
        except Exception:
            continue
        if obj.get("ok") and obj.get("question_id") is not None:
            done.add(int(obj["question_id"]))
    return done


def pending_count(input_csv: Path) -> tuple[int, int, int]:
    """Return (total, done_in_set, pending)."""
    import pandas as pd

    ids = {int(x) for x in pd.read_csv(input_csv, dtype=str)["question_id"].tolist()}
    done = unique_ok() & ids
    return len(ids), len(done), len(ids) - len(done)


def log(msg: str) -> None:
    line = f"{time.strftime('%Y-%m-%d %H:%M:%S')} {msg}"
    print(line, flush=True)
    with LOG.open("a", encoding="utf-8") as f:
        f.write(line + "\n")


def main() -> int:
    # usage: python -m scripts.rescore_watchdog [concurrency] [limit] [--honest-non-cq]
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    flags = {a for a in sys.argv[1:] if a.startswith("--")}
    concurrency = int(args[0]) if len(args) > 0 else 20
    limit = int(args[1]) if len(args) > 1 else max(60, concurrency * 3)

    if "--honest-non-cq" in flags:
        input_csv = HONEST_NON_CQ
        extra = ["--honest-non-cq"]
    elif "--input" in flags:
        # --input path form not parsed here; use --honest-non-cq or default unmatched
        input_csv = UNMATCHED
        extra = []
    else:
        input_csv = UNMATCHED
        extra = []

    if not input_csv.exists():
        raise SystemExit(f"missing input csv: {input_csv}")

    log(f"watch input={input_csv.name} concurrency={concurrency} limit={limit}")

    while True:
        total, done_n, pending = pending_count(input_csv)
        log(f"status total={total} done={done_n} pending={pending}")
        if pending <= 0:
            log("all done")
            break

        cmd = [
            sys.executable,
            "-u",
            "-m",
            "scripts.rescore_unmatched_45dim",
            "--concurrency",
            str(concurrency),
            "--limit",
            str(min(limit, pending)),
            "--score-only",
            *extra,
        ]
        log(f"launch {' '.join(cmd)}")
        proc = subprocess.run(
            cmd,
            cwd=str(ROOT),
            env={**dict(**{k: v for k, v in __import__("os").environ.items()}), "PYTHONUNBUFFERED": "1"},
        )
        log(f"exit_code={proc.returncode}")
        time.sleep(2)

    # final predict
    log("running merge+GBM")
    proc = subprocess.run(
        [sys.executable, "-u", "-m", "scripts.rescore_unmatched_45dim", "--predict-only"],
        cwd=str(ROOT),
    )
    log(f"predict exit_code={proc.returncode}")
    return proc.returncode


if __name__ == "__main__":
    raise SystemExit(main())
