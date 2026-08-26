# /// script
# requires-python = ">=3.11"
# dependencies = ["openpyxl"]
# ///
"""从生产 AUC 点数据生成三份医生指标 Excel + 对比表。

模式：
1. 全量五档（AUC 用 0/0.3/0.5/0.7/1.0）
2. 排除任一医生反馈「不清晰/有误」的题目
3. 严格二分类（排除不确定；AUC 用 0/1）
"""

from __future__ import annotations

import argparse
import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.services.attempt_metrics import (
    AnswerMetricRow,
    AucPoint,
    AttemptMetrics,
    calculate_auc,
    summarize_attempt_metrics,
)
from app.services.fna import (
    ANSWER_CERTAIN_BENIGN,
    ANSWER_CERTAIN_MALIGNANT,
    ANSWER_LIKELY_BENIGN,
    ANSWER_LIKELY_MALIGNANT,
    ANSWER_UNCERTAIN,
    is_uncertain_answer,
    predicted_binary_for,
    truth_binary_for,
)
from app.services.reader_identity import merge_auc_curve_users

ROOT = Path(__file__).resolve().parents[1]
DATA_FULL = ROOT / ".tmp" / "auc_curve_points.json"
DATA_NO_FB = ROOT / ".tmp" / "auc_curve_points_no_feedback.json"
USERS_PATH = ROOT / ".tmp" / "prod_users.json"
FEEDBACK_QIDS = ROOT / ".tmp" / "feedback_question_ids.json"
OUT_DIR = ROOT / "output"
MIN_N = 50
# 生产已按 batch 去重；不再排除 attempt（旧规则曾误删 997 唯一的第 5 批 id=32）
EXCLUDED_ATTEMPTS: set[tuple[str, int]] = set()

SCORE_TO_ANSWER = {
    0.0: "确定不是癌",
    0.3: "倾向不是癌",
    0.5: "不确定",
    0.7: "倾向是癌",
    1.0: "确定是癌",
}
TRUTH_TO_GT = {0: ANSWER_CERTAIN_BENIGN, 1: ANSWER_CERTAIN_MALIGNANT}

HEADERS = [
    "姓名",
    "职称",
    "工作年限",
    "单位",
    "N",
    "准确率",
    "AUC",
    "敏感度",
    "特异度",
    "PPV",
    "NPV",
    "不确定题数",
]


@dataclass(frozen=True, slots=True)
class RowOut:
    name: str
    title: str
    years: str | int
    hospital: str
    n: int
    accuracy: float | None
    auc: float | None
    sensitivity: float | None
    specificity: float | None
    ppv: float | None
    npv: float | None
    uncertain: int


def load_users() -> dict[str, dict]:
    if not USERS_PATH.exists():
        return {}
    users = json.loads(USERS_PATH.read_text(encoding="utf-8"))
    return {u["username"]: u for u in users if u.get("username")}


def collect_answer_rows(item: dict) -> list[AnswerMetricRow]:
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
            ground_truth = TRUTH_TO_GT.get(truth)
            if answer is None or ground_truth is None:
                continue
            rows.append(AnswerMetricRow(answer_text=answer, ground_truth=ground_truth))
    return rows


def summarize_binary_strict(rows: list[AnswerMetricRow]) -> AttemptMetrics:
    """二分类：去掉不确定；AUC 用 0/1 预测分。"""
    kept = [r for r in rows if r.answer_text and not is_uncertain_answer(r.answer_text)]
    base = summarize_attempt_metrics(kept)
    auc_points: list[AucPoint] = []
    for row in kept:
        tb = truth_binary_for(row.ground_truth)
        pb = predicted_binary_for(row.answer_text)
        if tb is None or pb is None:
            continue
        auc_points.append(AucPoint(truth_binary=tb, malignancy_score=float(pb)))
    return AttemptMetrics(
        total=base.total,
        answered=base.answered,
        correct=base.correct,
        accuracy=base.accuracy,
        auc=calculate_auc(auc_points),
        auc_positive=sum(1 for p in auc_points if p.truth_binary == 1),
        auc_negative=sum(1 for p in auc_points if p.truth_binary == 0),
        uncertain=0,
        ppv=base.ppv,
        npv=base.npv,
        sensitivity=base.sensitivity,
        specificity=base.specificity,
    )


def build_rows(data_path: Path, *, mode: str, users: dict[str, dict]) -> list[RowOut]:
    raw = merge_auc_curve_users(json.loads(data_path.read_text(encoding="utf-8")))
    out: list[RowOut] = []
    for item in raw:
        username = item["username"]
        answer_rows = collect_answer_rows(item)
        if mode == "binary":
            metrics = summarize_binary_strict(answer_rows)
        else:
            metrics = summarize_attempt_metrics(answer_rows)
        if metrics.answered < MIN_N:
            continue
        u = users.get(username, {})
        years = u.get("license_years")
        if years is None:
            years = ""
        out.append(
            RowOut(
                name=(item.get("display_name") or username).strip() or username,
                title=(u.get("physician_title") or "").strip(),
                years=years,
                hospital=(u.get("work_hospital") or "").strip(),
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
    out.sort(key=lambda r: (-(r.auc if r.auc is not None else -1.0), -r.n, r.name))
    return out


def fmt_pct(v: float | None) -> str | float:
    if v is None:
        return ""
    return round(v, 6)


def fmt_auc(v: float | None) -> str | float:
    if v is None:
        return ""
    return round(v, 6)


def write_excel(path: Path, rows: list[RowOut], *, sheet_title: str, note: str) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = sheet_title[:31]
    header_font = Font(bold=True)
    thin = Border(
        left=Side(style="thin", color="D0D0D0"),
        right=Side(style="thin", color="D0D0D0"),
        top=Side(style="thin", color="D0D0D0"),
        bottom=Side(style="thin", color="D0D0D0"),
    )
    fill = PatternFill("solid", fgColor="F2F4F7")

    ws.append(HEADERS)
    for col, _ in enumerate(HEADERS, start=1):
        cell = ws.cell(1, col)
        cell.font = header_font
        cell.fill = fill
        cell.alignment = Alignment(horizontal="center")
        cell.border = thin

    for r in rows:
        ws.append(
            [
                r.name,
                r.title,
                r.years,
                r.hospital,
                r.n,
                fmt_pct(r.accuracy),
                fmt_auc(r.auc),
                fmt_pct(r.sensitivity),
                fmt_pct(r.specificity),
                fmt_pct(r.ppv),
                fmt_pct(r.npv),
                r.uncertain,
            ]
        )

    for row in ws.iter_rows(min_row=2, max_row=ws.max_row, max_col=len(HEADERS)):
        for cell in row:
            cell.border = thin
            if cell.column >= 5:
                cell.alignment = Alignment(horizontal="center")

    ws.append([])
    ws.append([note])
    ws.append([f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"])
    ws.append([f"筛选: N > {MIN_N}；排序: AUC 降序"])

    for col_cells in ws.columns:
        letter = get_column_letter(col_cells[0].column)
        width = 10
        for cell in col_cells[: max(2, min(len(col_cells), 40))]:
            width = max(width, min(len(str(cell.value or "")) + 2, 28))
        ws.column_dimensions[letter].width = width

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def pooled_summary(rows: list[RowOut]) -> dict:
    if not rows:
        return {"doctors": 0}
    aucs = [r.auc for r in rows if r.auc is not None]
    return {
        "doctors": len(rows),
        "median_n": sorted(r.n for r in rows)[len(rows) // 2],
        "mean_auc": sum(aucs) / len(aucs) if aucs else None,
        "max_auc": max(aucs) if aucs else None,
        "min_auc": min(aucs) if aucs else None,
        "top3": [(r.name, r.auc, r.n) for r in rows[:3]],
    }


def write_comparison(
    path: Path,
    *,
    full: list[RowOut],
    no_fb: list[RowOut],
    binary: list[RowOut],
    flagged_n: int,
    ai: dict | None,
) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "三种情况对比"
    ws.append(["模式", "医生数(N>50)", "平均AUC", "最高AUC", "最低AUC", "中位N", "说明"])
    notes = {
        "全量五档": "AUC 用五档风险分；敏感度等排除不确定",
        "排除反馈图": f"去掉任一医生反馈不清晰/有误的题目（{flagged_n} 题）",
        "严格二分类": "去掉不确定；AUC 用 0/1（倾向+确定合并）",
    }
    for label, rows in (("全量五档", full), ("排除反馈图", no_fb), ("严格二分类", binary)):
        s = pooled_summary(rows)
        ws.append(
            [
                label,
                s.get("doctors", 0),
                s.get("mean_auc"),
                s.get("max_auc"),
                s.get("min_auc"),
                s.get("median_n"),
                notes[label],
            ]
        )

    ws2 = wb.create_sheet("医生明细对照")
    ws2.append(
        [
            "姓名",
            "全量_N",
            "全量_AUC",
            "排除反馈_N",
            "排除反馈_AUC",
            "二分类_N",
            "二分类_AUC",
            "职称",
            "工作年限",
        ]
    )
    by_name: dict[str, dict[str, RowOut]] = {}
    for tag, rows in (("full", full), ("nofb", no_fb), ("bin", binary)):
        for r in rows:
            by_name.setdefault(r.name, {})[tag] = r
    for name in sorted(by_name.keys()):
        d = by_name[name]
        any_row = next(iter(d.values()))
        ws2.append(
            [
                name,
                d["full"].n if "full" in d else "",
                d["full"].auc if "full" in d else "",
                d["nofb"].n if "nofb" in d else "",
                d["nofb"].auc if "nofb" in d else "",
                d["bin"].n if "bin" in d else "",
                d["bin"].auc if "bin" in d else "",
                any_row.title,
                any_row.years,
            ]
        )

    if ai:
        ws3 = wb.create_sheet("AI_2000")
        ws3.append(["指标", "值"])
        for k, v in ai.items():
            if k == "by_center":
                continue
            ws3.append([k, json.dumps(v, ensure_ascii=False) if isinstance(v, (dict, list)) else v])
        if ai.get("by_center"):
            ws3.append([])
            ws3.append(["中心", "n", "benign", "malignant", "auc"])
            for row in ai["by_center"]:
                ws3.append([row.get("center"), row.get("n"), row.get("benign"), row.get("malignant"), row.get("auc")])

    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--ai-json", type=Path, default=ROOT / ".tmp" / "ai_2000_metrics.json")
    args = parser.parse_args()

    for required in (DATA_FULL, DATA_NO_FB):
        if not required.exists():
            raise SystemExit(f"缺少 {required}，先运行 python -m scripts.fetch_prod_auc_points")

    users = load_users()
    flagged_n = 0
    if FEEDBACK_QIDS.exists():
        flagged_n = len(json.loads(FEEDBACK_QIDS.read_text(encoding="utf-8")))

    full = build_rows(DATA_FULL, mode="full", users=users)
    no_fb = build_rows(DATA_NO_FB, mode="full", users=users)
    binary = build_rows(DATA_FULL, mode="binary", users=users)

    out1 = OUT_DIR / "答题情况_全量_Ngt50.xlsx"
    out2 = OUT_DIR / "答题情况_排除反馈图_Ngt50.xlsx"
    out3 = OUT_DIR / "答题情况_二分类_Ngt50.xlsx"
    out4 = OUT_DIR / "三种情况指标对比.xlsx"

    write_excel(
        out1,
        full,
        sheet_title="全量五档",
        note="含已提交与进行中已答；AUC 为五档恶性风险分；敏感度/特异度/PPV/NPV 排除「不确定」。",
    )
    write_excel(
        out2,
        no_fb,
        sheet_title="排除反馈图",
        note=f"在全量基础上去掉任一医生反馈「图片不清晰/图片有误」的题目（共 {flagged_n} 题）。",
    )
    write_excel(
        out3,
        binary,
        sheet_title="严格二分类",
        note=(
            "倾向是癌+确定是癌→癌；倾向不是癌+确定不是癌→良性；排除不确定。"
            "AUC 使用 0/1 二分类分值（与五档 AUC 不同）。"
        ),
    )

    ai = None
    if args.ai_json.exists():
        ai = json.loads(args.ai_json.read_text(encoding="utf-8"))
    write_comparison(out4, full=full, no_fb=no_fb, binary=binary, flagged_n=flagged_n, ai=ai)

    print(f"[ok] {out1} rows={len(full)}")
    print(f"[ok] {out2} rows={len(no_fb)} flagged_questions={flagged_n}")
    print(f"[ok] {out3} rows={len(binary)}")
    print(f"[ok] {out4}")
    for label, rows in (("full", full), ("no_fb", no_fb), ("binary", binary)):
        s = pooled_summary(rows)
        print(
            f"  {label}: doctors={s['doctors']} mean_auc={s.get('mean_auc')} "
            f"max={s.get('max_auc')} min={s.get('min_auc')}"
        )
        if rows:
            print(f"    top1={rows[0].name} auc={rows[0].auc} n={rows[0].n}")
            if len(rows) > 1:
                assert (rows[0].auc or -1) >= (rows[1].auc or -1)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
