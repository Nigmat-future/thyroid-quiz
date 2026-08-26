#!/usr/bin/env -S uv run --script
# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib", "numpy", "pymupdf", "pypdf"]
# ///
"""Compose Nature Figure 5 from the Expert Team schematic and vector evidence panels."""

from __future__ import annotations

import argparse
from pathlib import Path
from typing import Final

from scripts.nature_strength.data import build_expert_team_figure_data
from scripts.nature_strength.figure5 import render_figure5_composite

ROOT: Final = Path(__file__).resolve().parents[1]
OUT_DIR: Final = ROOT / "output" / "nature_strength"
TEAM_SCORES: Final = ROOT / "output" / "integrated" / "expert_stack_oof_scores.csv"
RAW_SCORES: Final = ROOT / ".tmp" / "stack_four_ai_scores.csv"
DEFAULT_SCHEMATIC: Final = Path(r"D:\Desktop\Figure 5.pdf")
DEFAULT_DESKTOP: Final = Path(r"D:\Desktop\Figure 5_合成矢量版.pdf")


def main() -> int:
    """Build the schematic-led Expert Team Figure 5 composite."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--out-dir", type=Path, default=OUT_DIR)
    parser.add_argument("--schematic", type=Path, default=DEFAULT_SCHEMATIC)
    parser.add_argument("--desktop-out", type=Path, default=DEFAULT_DESKTOP)
    parser.add_argument(
        "--no-desktop",
        action="store_true",
        help="Skip writing a copy to the Desktop.",
    )
    args = parser.parse_args()
    data = build_expert_team_figure_data(TEAM_SCORES, RAW_SCORES)
    paths = render_figure5_composite(
        data,
        args.schematic,
        args.out_dir,
        desktop_out=None if args.no_desktop else args.desktop_out,
    )
    for path in paths:
        print(f"[ok] {path}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
