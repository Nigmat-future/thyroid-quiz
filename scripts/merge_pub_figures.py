# /// script
# requires-python = ">=3.11"
# dependencies = ["pypdf"]
# ///
"""Merge publication figure PDFs into a single manuscript file."""

from __future__ import annotations

import argparse
from pathlib import Path

from pypdf import PdfReader, PdfWriter

ROOT = Path(__file__).resolve().parents[1]
PUB_DIR = ROOT / "output" / "pub"
SUPP_DIR = PUB_DIR / "supplementary"
EDA_EXT_DIR = PUB_DIR / "eda_ext"

MAIN_FIGURES = [
    PUB_DIR / "figure1_cohort_years.pdf",
    PUB_DIR / "figure1_cohort_title.pdf",
    PUB_DIR / "figure1_cohort_region.pdf",
    PUB_DIR / "figure2_performance_years.pdf",
    PUB_DIR / "figure2_performance_title.pdf",
    PUB_DIR / "figure2_performance_region.pdf",
    PUB_DIR / "figure2_center_forest.pdf",
    PUB_DIR / "figure3_strategy_years.pdf",
    PUB_DIR / "figure3_strategy_title.pdf",
    PUB_DIR / "figure3_strategy_region.pdf",
]

EDA_EXT_FIGURES = [
    EDA_EXT_DIR / "fig_difficulty_years.pdf",
    EDA_EXT_DIR / "fig_time_years.pdf",
    EDA_EXT_DIR / "fig_learning_curve.pdf",
]

SUPPLEMENTARY = [
    SUPP_DIR / "fig_s_cohort_overview.pdf",
    SUPP_DIR / "fig_s_performance_learning.pdf",
    SUPP_DIR / "fig_s_strategy.pdf",
    SUPP_DIR / "fig_s1_forest.pdf",
    SUPP_DIR / "fig_s2_roc.pdf",
]


def merge_pdfs(paths: list[Path], out_path: Path, *, require_all: bool = True) -> list[str]:
    writer = PdfWriter()
    included: list[str] = []
    for path in paths:
        if not path.exists():
            if require_all:
                raise FileNotFoundError(f"Missing PDF: {path}")
            print(f"[skip] missing {path}")
            continue
        reader = PdfReader(str(path))
        for page in reader.pages:
            writer.add_page(page)
        included.append(path.name)
    if not included:
        raise FileNotFoundError("No PDFs to merge")
    out_path.parent.mkdir(parents=True, exist_ok=True)
    with out_path.open("wb") as f:
        writer.write(f)
    return included


def collect_paths(*, with_eda_ext: bool, with_supplementary: bool) -> list[Path]:
    paths = list(MAIN_FIGURES)
    if with_eda_ext:
        paths.extend(EDA_EXT_FIGURES)
    if with_supplementary:
        paths.extend(SUPPLEMENTARY)
    return paths


def main() -> int:
    parser = argparse.ArgumentParser(description="Merge publication figure PDFs")
    parser.add_argument(
        "--with-supplementary",
        action="store_true",
        help="Append supplementary figures (S1, S2) after main/eda figures",
    )
    parser.add_argument(
        "--with-eda-ext",
        action=argparse.BooleanOptionalAction,
        default=True,
        help="Include extended EDA figures (difficulty / time / learning); default on",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=PUB_DIR / "figures_combined.pdf",
        help="Output merged PDF path",
    )
    args = parser.parse_args()

    paths = collect_paths(
        with_eda_ext=args.with_eda_ext,
        with_supplementary=args.with_supplementary,
    )
    # EDA ext optional if not generated yet; main/supp still required when selected
    required = set(str(p) for p in MAIN_FIGURES)
    if args.with_supplementary:
        required.update(str(p) for p in SUPPLEMENTARY)
    for path in paths:
        if str(path) in required and not path.exists():
            raise FileNotFoundError(f"Missing PDF: {path}")

    included = merge_pdfs(paths, args.output, require_all=False)
    print(f"[ok] merged {len(included)} PDFs -> {args.output}")
    for name in included:
        print(f"  - {name}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
