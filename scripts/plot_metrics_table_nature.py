"""Nature-style three-line table of per-physician diagnostic metrics."""

from __future__ import annotations

import argparse
import csv
import json
from dataclasses import dataclass
from pathlib import Path

import matplotlib as mpl
import matplotlib.font_manager as fm
import matplotlib.pyplot as plt

from app.services.attempt_metrics import AnswerMetricRow, summarize_attempt_metrics
from app.services.fna import ANSWER_CERTAIN_BENIGN, ANSWER_CERTAIN_MALIGNANT
from app.services.reader_identity import merge_auc_curve_users

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / ".tmp" / "auc_curve_points.json"
USERS_PATH = ROOT / ".tmp" / "prod_users.json"
OUT_DIR = ROOT / "output" / "physician_metrics"
MIN_ANSWERED = 50
# 生产已按 batch 去重；不再排除 attempt（旧规则曾误删 997 唯一的第 5 批 id=32）
EXCLUDED_ATTEMPTS: set[tuple[str, int]] = set()

SCORE_TO_ANSWER = {
    0.0: "确定不是癌",
    0.3: "倾向不是癌",
    0.5: "不确定",
    0.7: "倾向是癌",
    1.0: "确定是癌",
}
TRUTH_TO_GROUND_TRUTH = {0: ANSWER_CERTAIN_BENIGN, 1: ANSWER_CERTAIN_MALIGNANT}

HEADERS = [
    "Physician",
    "n",
    "Accuracy (%)",
    "AUC",
    "Sensitivity (%)",
    "Specificity (%)",
    "PPV (%)",
    "NPV (%)",
]


@dataclass(frozen=True, slots=True)
class PhysicianMetrics:
    name: str
    hospital: str
    n: int
    accuracy: float | None
    auc: float | None
    sensitivity: float | None
    specificity: float | None
    ppv: float | None
    npv: float | None
    uncertain: int


def setup_nature_style() -> None:
    cjk = "Microsoft YaHei"
    for candidate in ("Microsoft YaHei", "SimHei", "Arial Unicode MS", "Noto Sans CJK SC"):
        if any(candidate.lower() in f.name.lower() for f in fm.fontManager.ttflist):
            cjk = candidate
            break
    mpl.rcParams.update(
        {
            "font.family": "sans-serif",
            "font.sans-serif": [cjk, "Arial", "Helvetica", "DejaVu Sans"],
            "svg.fonttype": "none",
            "pdf.fonttype": 42,
            "font.size": 6.5,
            "axes.unicode_minus": False,
            "figure.dpi": 150,
            "savefig.dpi": 600,
        }
    )


def load_hospitals() -> dict[str, str]:
    if not USERS_PATH.exists():
        return {}
    users = json.loads(USERS_PATH.read_text(encoding="utf-8"))
    return {
        u["username"]: (u.get("work_hospital") or "").strip()
        for u in users
        if u.get("role") == "doctor"
    }


def collect_rows(item: dict) -> list[AnswerMetricRow]:
    username = item["username"]
    rows: list[AnswerMetricRow] = []
    for att in item.get("attempts", []):
        aid = int(att["attempt_id"])
        if (username, aid) in EXCLUDED_ATTEMPTS:
            continue
        for p in att.get("points") or []:
            truth = int(p["truth"])
            score = float(p["score"])
            answer = SCORE_TO_ANSWER.get(score)
            ground_truth = TRUTH_TO_GROUND_TRUTH.get(truth)
            if answer is None or ground_truth is None:
                continue
            rows.append(AnswerMetricRow(answer_text=answer, ground_truth=ground_truth))
    return rows


def fmt_pct(value: float | None) -> str:
    return "—" if value is None else f"{value * 100:.1f}"


def fmt_auc(value: float | None) -> str:
    return "—" if value is None else f"{value:.3f}"


def load_metrics(data_path: Path = DATA_PATH) -> list[PhysicianMetrics]:
    if not data_path.exists():
        raise SystemExit(f"缺少数据文件: {data_path}，先运行 python -m scripts.fetch_prod_auc_points")
    hospitals = load_hospitals()
    raw = merge_auc_curve_users(json.loads(data_path.read_text(encoding="utf-8")))
    out: list[PhysicianMetrics] = []
    for item in raw:
        rows = collect_rows(item)
        if len(rows) < MIN_ANSWERED:
            continue
        metrics = summarize_attempt_metrics(rows)
        out.append(
            PhysicianMetrics(
                name=(item.get("display_name") or item["username"]).strip(),
                hospital=hospitals.get(item["username"], ""),
                n=metrics.answered,
                accuracy=metrics.accuracy,
                auc=metrics.auc,
                sensitivity=metrics.sensitivity,
                specificity=metrics.specificity,
                ppv=metrics.ppv,
                npv=metrics.npv,
                uncertain=metrics.uncertain,
            )
        )
    out.sort(key=lambda x: (-(x.auc or -1), -x.n))
    return out


def to_table_rows(metrics: list[PhysicianMetrics]) -> list[list[str]]:
    rows: list[list[str]] = []
    for m in metrics:
        rows.append(
            [
                m.name,
                str(m.n),
                fmt_pct(m.accuracy),
                fmt_auc(m.auc),
                fmt_pct(m.sensitivity),
                fmt_pct(m.specificity),
                fmt_pct(m.ppv),
                fmt_pct(m.npv),
            ]
        )
    return rows


def save_csv(metrics: list[PhysicianMetrics], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.writer(f)
        writer.writerow(
            [
                "physician",
                "hospital",
                "n",
                "accuracy",
                "auc",
                "sensitivity",
                "specificity",
                "ppv",
                "npv",
                "uncertain",
            ]
        )
        for m in metrics:
            writer.writerow(
                [
                    m.name,
                    m.hospital,
                    m.n,
                    m.accuracy,
                    m.auc,
                    m.sensitivity,
                    m.specificity,
                    m.ppv,
                    m.npv,
                    m.uncertain,
                ]
            )
    print(f"saved {path}")


def save_latex(metrics: list[PhysicianMetrics], path: Path, *, caption: str, label: str, footnote: str) -> None:
    lines = [
        r"\begin{table}[!ht]",
        r"\centering",
        rf"\caption{{{caption}}}",
        rf"\label{{{label}}}",
        r"\begin{tabular}{lrrrrrrr}",
        r"\toprule",
        " & ".join(HEADERS) + r" \\",
        r"\midrule",
    ]
    for m in metrics:
        lines.append(
            " & ".join(
                [
                    m.name.replace("_", r"\_"),
                    str(m.n),
                    fmt_pct(m.accuracy),
                    fmt_auc(m.auc),
                    fmt_pct(m.sensitivity),
                    fmt_pct(m.specificity),
                    fmt_pct(m.ppv),
                    fmt_pct(m.npv),
                ]
            )
            + r" \\"
        )
    lines.extend(
        [
            r"\bottomrule",
            r"\end{tabular}",
            r"\begin{flushleft}",
            r"\footnotesize",
            footnote,
            r"\end{flushleft}",
            r"\end{table}",
        ]
    )
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(f"saved {path}")


def draw_three_line_table(
    ax,
    headers: list[str],
    rows: list[list[str]],
    *,
    col_weights: list[float],
) -> None:
    ax.set_xlim(0, 1)
    ax.set_ylim(0, 1)
    ax.axis("off")

    n_rows = len(rows) + 1
    left = 0.02
    right = 0.98
    top = 0.98
    bottom = 0.04
    table_h = top - bottom
    row_h = table_h / n_rows

    total_w = sum(col_weights)
    col_x: list[float] = [left]
    for w in col_weights:
        col_x.append(col_x[-1] + (right - left) * (w / total_w))

    align_right_cols = {1, 2, 3, 4, 5, 6, 7}

    def cell_x(col: int, text: str, *, header: bool = False) -> float:
        pad = 0.012
        if col in align_right_cols:
            return col_x[col + 1] - pad
        return col_x[col] + pad

    def ha(col: int) -> str:
        return "right" if col in align_right_cols else "left"

    y_header = top - row_h * 0.62
    for col, header in enumerate(headers):
        ax.text(
            cell_x(col, header, header=True),
            y_header,
            header,
            ha=ha(col),
            va="center",
            fontsize=6.5,
            fontweight="bold",
        )

    for r_idx, row in enumerate(rows):
        y = top - row_h * (r_idx + 1.62)
        for col, value in enumerate(row):
            ax.text(
                cell_x(col, value),
                y,
                value,
                ha=ha(col),
                va="center",
                fontsize=6.2,
            )

    line_left = left
    line_right = right
    ax.plot([line_left, line_right], [top, top], color="black", linewidth=1.0, solid_capstyle="butt")
    header_line_y = top - row_h
    ax.plot([line_left, line_right], [header_line_y, header_line_y], color="black", linewidth=0.6)
    ax.plot([line_left, line_right], [bottom, bottom], color="black", linewidth=1.0)


def plot_table(metrics: list[PhysicianMetrics], stem: Path, *, footnote: str) -> None:
    setup_nature_style()
    headers = HEADERS
    rows = to_table_rows(metrics)
    col_weights = [1.9, 0.5, 0.95, 0.62, 1.05, 1.05, 0.72, 0.72]

    height = max(4.5, 0.17 * (len(rows) + 2))
    fig, ax = plt.subplots(figsize=(7.2, height))
    draw_three_line_table(ax, headers, rows, col_weights=col_weights)

    ax.text(0.02, 0.012, footnote, transform=ax.transAxes, ha="left", va="bottom", fontsize=5.2, color="#444444")

    fig.subplots_adjust(left=0.02, right=0.98, top=0.98, bottom=0.05)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    for ext in (".png", ".pdf", ".svg"):
        fig.savefig(stem.with_suffix(ext), bbox_inches="tight", facecolor="white")
        print(f"saved {stem.with_suffix(ext)}")
    plt.close(fig)


DEFAULT_FOOTNOTE = (
    "Values are percentages except AUC. Binary metrics exclude uncertain responses. "
    "Includes submitted and completed in-progress answers."
)
NO_FEEDBACK_FOOTNOTE = (
    "Values are percentages except AUC. Binary metrics exclude uncertain responses. "
    "Questions flagged as unclear or incorrect by any physician are excluded (n per physician may differ). "
    "Includes submitted and completed in-progress answers."
)


def main() -> int:
    parser = argparse.ArgumentParser(description="Nature-style per-physician metrics three-line table")
    parser.add_argument("--data", type=Path, default=DATA_PATH)
    parser.add_argument(
        "--stem",
        type=str,
        default="physician_metrics_nature",
        help="输出文件名前缀（不含扩展名）",
    )
    parser.add_argument("--footnote", type=str, default=DEFAULT_FOOTNOTE)
    parser.add_argument("--caption", type=str, default="Diagnostic performance of participating physicians on thyroid FNA binary classification.")
    parser.add_argument("--label", type=str, default="tab:physician-metrics")
    args = parser.parse_args()

    metrics = load_metrics(args.data)
    print(f"table rows (≥{MIN_ANSWERED} answered): {len(metrics)}")
    stem = OUT_DIR / args.stem
    plot_table(metrics, stem, footnote=args.footnote)
    save_csv(metrics, stem.with_suffix(".csv"))
    save_latex(
        metrics,
        stem.with_suffix(".tex"),
        caption=args.caption,
        label=args.label,
        footnote=args.footnote,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
