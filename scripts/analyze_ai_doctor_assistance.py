#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["numpy>=1.24"]
# ///

# ─── How to run ───
# 1. Install uv (if not installed):
#      curl -LsSf https://astral.sh/uv/install.sh | sh
# 2. Run directly (no venv, no pip install needed):
#      uv run --script scripts/analyze_ai_doctor_assistance.py
# 3. Or make executable and run:
#      chmod +x scripts/analyze_ai_doctor_assistance.py && ./scripts/analyze_ai_doctor_assistance.py
# ──────────────────

"""生成 AI+医生辅助策略的病例级分析产物。"""

# ruff: noqa: E402  # The project root is inserted before public helper imports.

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.integrated.ai_doctor_assistance_core import (
    apply_policy,
    expert_matrix,
    load_cases,
    loo_difficulty,
    quadrant_counts,
    reader_arrays,
    rescue_harm,
    run_analysis,
)

__all__ = (
    "apply_policy",
    "expert_matrix",
    "load_cases",
    "loo_difficulty",
    "quadrant_counts",
    "reader_arrays",
    "rescue_harm",
    "run_analysis",
)


def main() -> int:
    """以默认生产路径或显式参数运行分析。"""
    parser = argparse.ArgumentParser(description="AI+医生辅助策略病例级分析")
    parser.add_argument("--scores", type=Path, default=ROOT / ".tmp" / "stack_four_ai_scores.csv")
    parser.add_argument(
        "--centers", type=Path, default=ROOT / ".tmp" / "ai_2000_matched_scores.csv"
    )
    parser.add_argument(
        "--feedback", type=Path, default=ROOT / ".tmp" / "feedback_question_ids.json"
    )
    parser.add_argument("--output-dir", type=Path, default=ROOT / "output" / "integrated")
    args = parser.parse_args()
    payload = run_analysis(args.scores, args.centers, args.feedback, args.output_dir)
    print(f"[ok] n={payload['n']} {args.output_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
