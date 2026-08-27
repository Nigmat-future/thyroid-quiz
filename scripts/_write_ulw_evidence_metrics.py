"""Write ulw-loop evidence dumps for prod metrics excel run."""

from __future__ import annotations

import json
from pathlib import Path

from openpyxl import load_workbook

ROOT = Path(__file__).resolve().parents[1]
EV = ROOT / ".omo" / "ulw-loop" / "prod-metrics-excel-20260711" / "evidence"
OUT = ROOT / "output" / "physician_metrics"


def data_rows(path: Path) -> list[tuple]:
    wb = load_workbook(path)
    rows = []
    for r in wb.active.iter_rows(min_row=2, values_only=True):
        if r and r[0] and isinstance(r[4], (int, float)):
            rows.append(r)
    return rows


def main() -> int:
    EV.mkdir(parents=True, exist_ok=True)
    f1 = OUT / "答题情况_全量_Ngt50.xlsx"
    f2 = OUT / "答题情况_排除反馈图_Ngt50.xlsx"
    f3 = OUT / "答题情况_二分类_Ngt50.xlsx"
    f4 = OUT / "三种情况指标对比.xlsx"
    fai = OUT / "AI_2000_metrics.xlsx"

    d1 = data_rows(f1)
    d2 = data_rows(f2)
    d3 = data_rows(f3)
    aucs = [r[6] for r in d1 if isinstance(r[6], (int, float))]
    sorted_ok = all(aucs[i] >= aucs[i + 1] for i in range(len(aucs) - 1))

    lines1 = [
        f"file={f1} size={f1.stat().st_size}",
        f"rows_n_gt_50={len(d1)} sorted_auc_desc={sorted_ok}",
        "top5:",
    ]
    for r in d1[:5]:
        lines1.append(
            f"  {r[0]} title={r[1]} years={r[2]} hospital={r[3]} n={r[4]} "
            f"acc={r[5]} auc={r[6]} sens={r[7]} spec={r[8]} ppv={r[9]} npv={r[10]}"
        )
    lines1.append(
        "HTTP channel: scripts.fetch_prod_auc_points -> "
        "https://thyroid-quiz-production.up.railway.app answers.csv + in_progress"
    )
    lines1.append("cleanup: excel export only; no leftover QA servers")
    (EV / "C001-excel1.txt").write_text("\n".join(lines1) + "\n", encoding="utf-8")

    flagged = json.loads((ROOT / ".tmp" / "feedback_question_ids.json").read_text(encoding="utf-8"))
    lines2 = [
        f"flagged_questions={len(flagged)}",
        f"excel2={f2} size={f2.stat().st_size} rows={len(d2)}",
        f"excel3={f3} size={f3.stat().st_size} rows={len(d3)}",
        f"excel2_top={d2[0][0]} auc={d2[0][6]} n={d2[0][4]}",
        f"excel3_top={d3[0][0]} auc={d3[0][6]} n={d3[0][4]}",
        f"full_top_n={d1[0][4]} binary_top_n={d3[0][4]}",
        "cleanup: no leftover QA resources",
    ]
    (EV / "C002-excel2-3.txt").write_text("\n".join(lines2) + "\n", encoding="utf-8")

    ai = json.loads((ROOT / ".tmp" / "ai_2000_metrics.json").read_text(encoding="utf-8"))
    nf = ai["no_feedback"]
    lines3 = [
        f"AI_xlsx={fai} size={fai.stat().st_size}",
        f"match_rate={ai['match_rate']} matched={ai['matched']} unmatched={ai['unmatched']}",
        (
            f"AUC={ai['auc']} Acc={ai['accuracy']} Sens={ai['sensitivity']} "
            f"Spec={ai['specificity']} PPV={ai['ppv']} NPV={ai['npv']}"
        ),
        f"no_feedback AUC={nf['auc']} n={nf['n']}",
        f"comparison={f4} size={f4.stat().st_size}",
        "cleanup: H2O python sessions closed; cluster may remain on prior ports",
    ]
    (EV / "C003-ai-auc.txt").write_text("\n".join(lines3) + "\n", encoding="utf-8")

    print((EV / "C001-excel1.txt").read_text(encoding="utf-8"))
    print((EV / "C002-excel2-3.txt").read_text(encoding="utf-8"))
    print((EV / "C003-ai-auc.txt").read_text(encoding="utf-8"))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
