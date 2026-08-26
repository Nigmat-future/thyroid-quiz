#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib", "numpy", "pypdf"]
# ///
"""Render Nature-strength figures comparing Expert Team with ThyroPADA."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Final

from scripts.nature_strength.data import build_expert_team_figure_data
from scripts.nature_strength.figure1 import render_figure1_performance
from scripts.nature_strength.render import render_all

ROOT: Final = Path(__file__).resolve().parents[1]
OUT_DIR: Final = ROOT / "output" / "nature_strength"
TEAM_SCORES: Final = ROOT / "output" / "integrated" / "expert_stack_oof_scores.csv"
RAW_SCORES: Final = ROOT / ".tmp" / "stack_four_ai_scores.csv"
STRATEGY_METRICS: Final = ROOT / "output" / "integrated" / "expert_stack_strategy_metrics.csv"

__all__ = [
    "build_expert_team_figure_data",
    "render_all",
    "render_figure1_performance",
]


def main() -> int:
    """Build the revised Expert Team Nature-strength figure set."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    args = parser.parse_args()
    data = build_expert_team_figure_data(TEAM_SCORES, RAW_SCORES)
    paths = render_all(data, args.out_dir, STRATEGY_METRICS)
    print(f"[ok] wrote {len(paths)} files -> {args.out_dir}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
