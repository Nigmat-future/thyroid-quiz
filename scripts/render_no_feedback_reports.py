# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""拉取去反馈题数据并生成 AUC 图 + 三线表。"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
NO_FB_DATA = ROOT / ".tmp" / "auc_curve_points_no_feedback.json"
FOOTNOTE = (
    "Values are percentages except AUC. Binary metrics exclude uncertain responses. "
    "Questions flagged as unclear or incorrect by any physician are excluded. "
    "Includes submitted and completed in-progress answers."
)


def run(cmd: list[str]) -> None:
    print(f"[run] {' '.join(cmd)}")
    subprocess.run(cmd, cwd=ROOT, check=True)


def main() -> int:
    run([sys.executable, "-m", "scripts.fetch_prod_auc_points"])
    if not NO_FB_DATA.exists():
        raise SystemExit(f"缺少 {NO_FB_DATA}")

    run(
        [
            sys.executable,
            "-m",
            "scripts.plot_auc_nature",
            "--data",
            str(NO_FB_DATA),
            "--tag",
            "no_feedback",
        ]
    )
    run(
        [
            sys.executable,
            "-m",
            "scripts.plot_metrics_table_nature",
            "--data",
            str(NO_FB_DATA),
            "--stem",
            "physician_metrics_nature_no_feedback",
            "--footnote",
            FOOTNOTE,
            "--caption",
            "Diagnostic performance after excluding image-feedback questions (unclear or incorrect).",
            "--label",
            "tab:physician-metrics-no-feedback",
        ]
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
