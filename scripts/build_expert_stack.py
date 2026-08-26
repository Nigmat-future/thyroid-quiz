"""Build one cross-fitted four-doctor consultation score per Web-2000 case."""

# ruff: noqa: E402  # The project root is inserted before package imports.

from __future__ import annotations

import argparse
import sys
from pathlib import Path
from typing import Final

ROOT: Final = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from scripts.integrated.expert_stack import build_expert_stack


def main() -> int:
    """Run the pre-specified five-fold out-of-fold expert stack."""
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--input", type=Path, default=ROOT / ".tmp" / "stack_four_ai_scores.csv")
    parser.add_argument(
        "--output",
        type=Path,
        default=ROOT / "output" / "integrated" / "expert_stack_oof_scores.csv",
    )
    parser.add_argument(
        "--manifest",
        type=Path,
        default=ROOT / "output" / "integrated" / "expert_stack_manifest.json",
    )
    parser.add_argument("--folds", type=int, default=5)
    parser.add_argument("--seed", type=int, default=20_260_716)
    args = parser.parse_args()
    result = build_expert_stack(
        args.input, args.output, args.manifest, n_splits=args.folds, seed=args.seed
    )
    print(f"[ok] n={result.n}, AUC={result.auc:.4f}, strict accuracy={result.strict_accuracy:.4f}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
