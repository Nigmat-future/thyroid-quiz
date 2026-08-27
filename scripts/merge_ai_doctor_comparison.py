# /// script
# requires-python = ">=3.11"
# dependencies = ["openpyxl"]
# ///
"""Merge bal_gbm45 AI@0.922 metrics with production physician Excels into one comparison workbook."""
from __future__ import annotations

import csv
import json
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

from app.services.attempt_metrics import AnswerMetricRow, summarize_attempt_metrics
from app.services.fna import (
    ANSWER_CERTAIN_BENIGN,
    ANSWER_CERTAIN_MALIGNANT,
    MALIGNANCY_SCORE_BY_ANSWER,
)

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "output"
METRICS_DIR = OUT / "physician_metrics"
AI_BOOSTED = ROOT / ".tmp" / "ai_2000_metrics_h2o_boosted.json"
DOC_FULL = METRICS_DIR / "答题情况_全量_Ngt50.xlsx"
DOC_NOFB = METRICS_DIR / "答题情况_排除反馈图_Ngt50.xlsx"
DOC_BIN = METRICS_DIR / "答题情况_二分类_Ngt50.xlsx"
EXPERT_STACK_SCORES = OUT / "integrated" / "expert_stack_oof_scores.csv"
OUT_XLSX = METRICS_DIR / "三种情况指标对比.xlsx"
OUT_AI_JSON = ROOT / ".tmp" / "ai_2000_metrics_bal_gbm45.json"
OUT_AI_XLSX = METRICS_DIR / "AI_2000_metrics.xlsx"

HEADERS = ["姓名", "职称", "工作年限", "单位", "N", "准确率", "AUC", "敏感度", "特异度", "PPV", "NPV", "不确定题数"]
EXPERT_PANEL = ("赵华", "霍媛媛", "袁莉", "范萍")
_SCORE_TO_ANSWER = {score: answer for answer, score in MALIGNANCY_SCORE_BY_ANSWER.items()}


def thin_border():
    return Border(
        left=Side(style="thin", color="D0D0D0"),
        right=Side(style="thin", color="D0D0D0"),
        top=Side(style="thin", color="D0D0D0"),
        bottom=Side(style="thin", color="D0D0D0"),
    )


def style_header(ws, ncols: int) -> None:
    fill = PatternFill("solid", fgColor="F2F4F7")
    font = Font(bold=True, name="Arial")
    for col in range(1, ncols + 1):
        cell = ws.cell(1, col)
        cell.font = font
        cell.fill = fill
        cell.alignment = Alignment(horizontal="center")
        cell.border = thin_border()


def autosize(ws) -> None:
    for col_cells in ws.columns:
        letter = get_column_letter(col_cells[0].column)
        width = 10
        for cell in col_cells[: min(len(col_cells), 50)]:
            width = max(width, min(len(str(cell.value or "")) + 2, 32))
        ws.column_dimensions[letter].width = width


def load_expert_team_row() -> dict:
    """Majority-consensus metrics for the four-reader Expert team on Web-2000."""
    if not EXPERT_STACK_SCORES.exists():
        raise SystemExit(f"缺少 {EXPERT_STACK_SCORES}（先跑 expert stack）")
    metric_rows: list[AnswerMetricRow] = []
    with EXPERT_STACK_SCORES.open(encoding="utf-8-sig", newline="") as handle:
        for row in csv.DictReader(handle):
            score = float(row["expert_stack_oof"])
            nearest = min(_SCORE_TO_ANSWER, key=lambda value: abs(value - score))
            truth = int(row["truth"])
            metric_rows.append(
                AnswerMetricRow(
                    answer_text=_SCORE_TO_ANSWER[nearest],
                    ground_truth=(
                        ANSWER_CERTAIN_MALIGNANT if truth == 1 else ANSWER_CERTAIN_BENIGN
                    ),
                )
            )
    metrics = summarize_attempt_metrics(metric_rows)
    return {
        "类型": "Expert team",
        "姓名": "Expert team",
        "职称": "多数一致（四名专家）",
        "工作年限": "—",
        "单位": " / ".join(EXPERT_PANEL),
        "N": metrics.total,
        "准确率": metrics.accuracy,
        "AUC": metrics.auc,
        "敏感度": metrics.sensitivity,
        "特异度": metrics.specificity,
        "PPV": metrics.ppv,
        "NPV": metrics.npv,
        "不确定题数": metrics.uncertain,
    }


def read_doctor_sheet(path: Path) -> list[dict]:
    wb = load_workbook(path, data_only=True)
    ws = wb.active
    rows = list(ws.iter_rows(values_only=True))
    header = [str(h) for h in rows[0]]
    out = []
    for row in rows[1:]:
        if not row or row[0] in (None, "") or str(row[0]).startswith("含") or str(row[0]).startswith("生成") or str(row[0]).startswith("筛选") or str(row[0]).startswith("在全量"):
            # stop at trailing notes
            if row and row[0] and isinstance(row[0], str) and any(
                row[0].startswith(p) for p in ("含", "生成", "筛选", "在全量", "倾向")
            ):
                break
            if not row or row[0] in (None, ""):
                break
        d = dict(zip(header, row, strict=False))
        if d.get("姓名") and d.get("N"):
            out.append(d)
    return out


def load_ai_pooled() -> dict:
    raw = json.loads(AI_BOOSTED.read_text(encoding="utf-8"))
    pooled = raw["round2"]["bal_gbm45"]["pooled"]
    payload = {
        "model": "bal_gbm45_decontam_45dim_balance_classes",
        "protocol": "train_12k_minus_val_score_ids; val=web2000 prefer-honest+rescored_fill",
        "threshold": 0.5,
        "n": pooled["n"],
        "benign": pooled["benign"],
        "malignant": pooled["malignant"],
        "auc": pooled["auc"],
        "accuracy": pooled["accuracy"],
        "sensitivity": pooled["sensitivity"],
        "specificity": pooled["specificity"],
        "ppv": pooled["ppv"],
        "npv": pooled["npv"],
        "subsets": {
            k: raw["round2"]["bal_gbm45"][k]
            for k in ("honest_only", "chongqing", "nanchang_chongqing", "no_fujian", "by_source")
            if k in raw["round2"]["bal_gbm45"]
        },
    }
    return payload


def write_ai_xlsx(ai: dict) -> None:
    wb = Workbook()
    ws = wb.active
    ws.title = "AI汇总"
    ws.append(["指标", "值"])
    style_header(ws, 2)
    for k in (
        "model",
        "protocol",
        "threshold",
        "n",
        "benign",
        "malignant",
        "auc",
        "accuracy",
        "sensitivity",
        "specificity",
        "ppv",
        "npv",
    ):
        ws.append([k, ai[k]])
    ws2 = wb.create_sheet("子集")
    ws2.append(["子集", "n", "benign", "malignant", "auc", "accuracy", "sensitivity", "specificity", "ppv", "npv"])
    style_header(ws2, 10)
    for name, block in (ai.get("subsets") or {}).items():
        if name == "by_source":
            for src, b in block.items():
                ws2.append(
                    [
                        f"source:{src}",
                        b.get("n"),
                        b.get("benign"),
                        b.get("malignant"),
                        b.get("auc"),
                        b.get("accuracy"),
                        b.get("sensitivity"),
                        b.get("specificity"),
                        b.get("ppv"),
                        b.get("npv"),
                    ]
                )
        elif isinstance(block, dict) and "auc" in block:
            ws2.append(
                [
                    name,
                    block.get("n"),
                    block.get("benign"),
                    block.get("malignant"),
                    block.get("auc"),
                    block.get("accuracy"),
                    block.get("sensitivity"),
                    block.get("specificity"),
                    block.get("ppv"),
                    block.get("npv"),
                ]
            )
    autosize(ws)
    autosize(ws2)
    OUT_AI_XLSX.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT_AI_XLSX)


def main() -> int:
    for p in (AI_BOOSTED, DOC_FULL, DOC_NOFB, DOC_BIN):
        if not p.exists():
            raise SystemExit(f"缺少 {p}")

    ai = load_ai_pooled()
    OUT_AI_JSON.write_text(json.dumps(ai, ensure_ascii=False, indent=2), encoding="utf-8")
    write_ai_xlsx(ai)

    full = read_doctor_sheet(DOC_FULL)
    nofb = read_doctor_sheet(DOC_NOFB)
    binary = read_doctor_sheet(DOC_BIN)

    wb = Workbook()

    # ---- Sheet 1: summary of 3 doctor modes + AI ----
    ws = wb.active
    ws.title = "三种情况对比"
    ws.append(["模式", "人数/题数", "平均AUC", "最高AUC", "最低AUC", "中位N", "准确率", "敏感度", "特异度", "PPV", "NPV", "说明"])
    style_header(ws, 12)

    def doc_summary(rows: list[dict], label: str, note: str) -> None:
        aucs = [float(r["AUC"]) for r in rows if r.get("AUC") not in (None, "")]
        ns = sorted(int(r["N"]) for r in rows)
        ws.append(
            [
                label,
                len(rows),
                sum(aucs) / len(aucs) if aucs else None,
                max(aucs) if aucs else None,
                min(aucs) if aucs else None,
                ns[len(ns) // 2] if ns else None,
                "",
                "",
                "",
                "",
                "",
                note,
            ]
        )

    doc_summary(full, "医生-全量五档", "AUC 用五档风险分；敏感度等排除不确定；N>50")
    doc_summary(nofb, "医生-排除反馈图", "去掉任一医生反馈不清晰/有误的题目；N>50")
    doc_summary(binary, "医生-严格二分类", "去掉不确定；AUC 用 0/1；N>50")
    ws.append(
        [
            "ThyroPADA-全量2000",
            ai["n"],
            ai["auc"],
            ai["auc"],
            ai["auc"],
            ai["n"],
            ai["accuracy"],
            ai["sensitivity"],
            ai["specificity"],
            ai["ppv"],
            ai["npv"],
            "ThyroPADA (bal_gbm45 去污染重训；阈值0.5；prefer-honest+缺口重评)",
        ]
    )
    # highlight AI row
    ai_fill = PatternFill("solid", fgColor="E8F5E9")
    for col in range(1, 13):
        ws.cell(ws.max_row, col).fill = ai_fill
        ws.cell(ws.max_row, col).border = thin_border()

    # ---- Sheet 2: merged ranking (doctors full + AI) ----
    ws2 = wb.create_sheet("医生与AI合并排名_全量")
    ws2.append(["排名", "类型", *HEADERS])
    style_header(ws2, 2 + len(HEADERS))

    merged = []
    for r in full:
        merged.append(
            {
                "类型": "医生",
                "姓名": r["姓名"],
                "职称": r.get("职称") or "",
                "工作年限": r.get("工作年限") if r.get("工作年限") is not None else "",
                "单位": r.get("单位") or "",
                "N": int(r["N"]),
                "准确率": float(r["准确率"]) if r.get("准确率") not in (None, "") else None,
                "AUC": float(r["AUC"]) if r.get("AUC") not in (None, "") else None,
                "敏感度": float(r["敏感度"]) if r.get("敏感度") not in (None, "") else None,
                "特异度": float(r["特异度"]) if r.get("特异度") not in (None, "") else None,
                "PPV": float(r["PPV"]) if r.get("PPV") not in (None, "") else None,
                "NPV": float(r["NPV"]) if r.get("NPV") not in (None, "") else None,
                "不确定题数": r.get("不确定题数") if r.get("不确定题数") is not None else "",
            }
        )
    merged.append(
        {
            "类型": "AI",
            "姓名": "ThyroPADA",
            "职称": "—",
            "工作年限": "—",
            "单位": "H2O GBM 去污染重训",
            "N": ai["n"],
            "准确率": ai["accuracy"],
            "AUC": ai["auc"],
            "敏感度": ai["sensitivity"],
            "特异度": ai["specificity"],
            "PPV": ai["ppv"],
            "NPV": ai["npv"],
            "不确定题数": 0,
        }
    )
    merged.sort(key=lambda x: (-(x["AUC"] if x["AUC"] is not None else -1), -x["N"], x["姓名"]))

    for i, r in enumerate(merged, start=1):
        ws2.append(
            [
                i,
                r["类型"],
                r["姓名"],
                r["职称"],
                r["工作年限"],
                r["单位"],
                r["N"],
                r["准确率"],
                r["AUC"],
                r["敏感度"],
                r["特异度"],
                r["PPV"],
                r["NPV"],
                r["不确定题数"],
            ]
        )
        if r["类型"] == "AI":
            for col in range(1, 15):
                ws2.cell(ws2.max_row, col).fill = ai_fill

    ai_rank = next(i for i, r in enumerate(merged, start=1) if r["类型"] == "AI")

    # ---- Sheet 2b: hierarchical ThyroPADA / Expert team / other doctors ----
    ws_hier = wb.create_sheet("分层排名_ThyroPADA_Expert")
    ws_hier.append(["序号", "层级", "类型", *HEADERS])
    style_header(ws_hier, 3 + len(HEADERS))
    team_fill = PatternFill("solid", fgColor="FFF3E0")
    expert_team = load_expert_team_row()
    thyro = next(r for r in merged if r["类型"] == "AI")
    others = [
        r
        for r in merged
        if r["类型"] == "医生" and str(r["姓名"]) not in EXPERT_PANEL
    ]
    others.sort(key=lambda x: (-(x["AUC"] if x["AUC"] is not None else -1), -x["N"], x["姓名"]))
    hierarchy_rows = [
        ("标杆", thyro),
        ("专家团", expert_team),
        *(("其他医生", row) for row in others),
    ]
    for index, (layer, row) in enumerate(hierarchy_rows, start=1):
        ws_hier.append(
            [
                index,
                layer,
                row["类型"],
                row["姓名"],
                row["职称"],
                row["工作年限"],
                row["单位"],
                row["N"],
                row["准确率"],
                row["AUC"],
                row["敏感度"],
                row["特异度"],
                row["PPV"],
                row["NPV"],
                row["不确定题数"],
            ]
        )
        fill = ai_fill if layer == "标杆" else team_fill if layer == "专家团" else None
        if fill is not None:
            for col in range(1, 16):
                ws_hier.cell(ws_hier.max_row, col).fill = fill
    ws_hier.append([])
    ws_hier.append(
        [
            "说明: 第1行 ThyroPADA；第2行 Expert team = 赵华/霍媛媛/袁莉/范萍 多数一致"
            "（含良恶二分类平局规则）；其后为其余医生（已剔除上述四名专家个人行），按 AUC 降序。"
        ]
    )

    # ---- Sheet 3: doctor detail 3 modes ----
    ws3 = wb.create_sheet("医生明细对照")
    ws3.append(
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
    style_header(ws3, 9)
    by_name: dict[str, dict] = {}
    for tag, rows in (("full", full), ("nofb", nofb), ("bin", binary)):
        for r in rows:
            by_name.setdefault(str(r["姓名"]), {})[tag] = r
    for name in sorted(by_name):
        d = by_name[name]
        any_row = next(iter(d.values()))
        ws3.append(
            [
                name,
                d["full"]["N"] if "full" in d else "",
                d["full"]["AUC"] if "full" in d else "",
                d["nofb"]["N"] if "nofb" in d else "",
                d["nofb"]["AUC"] if "nofb" in d else "",
                d["bin"]["N"] if "bin" in d else "",
                d["bin"]["AUC"] if "bin" in d else "",
                any_row.get("职称") or "",
                any_row.get("工作年限") if any_row.get("工作年限") is not None else "",
            ]
        )

    # ---- Sheet 4: AI detail ----
    ws4 = wb.create_sheet("AI_2000")
    ws4.append(["指标", "值"])
    style_header(ws4, 2)
    for k in (
        "model",
        "protocol",
        "threshold",
        "n",
        "benign",
        "malignant",
        "auc",
        "accuracy",
        "sensitivity",
        "specificity",
        "ppv",
        "npv",
    ):
        ws4.append([k, ai[k]])
    ws4.append([])
    ws4.append(["子集", "n", "auc", "accuracy", "sensitivity", "specificity", "ppv", "npv"])
    for name, block in (ai.get("subsets") or {}).items():
        if name == "by_source":
            for src, b in block.items():
                ws4.append(
                    [
                        f"source:{src}",
                        b.get("n"),
                        b.get("auc"),
                        b.get("accuracy"),
                        b.get("sensitivity"),
                        b.get("specificity"),
                        b.get("ppv"),
                        b.get("npv"),
                    ]
                )
        elif isinstance(block, dict) and "auc" in block:
            ws4.append(
                [
                    name,
                    block.get("n"),
                    block.get("auc"),
                    block.get("accuracy"),
                    block.get("sensitivity"),
                    block.get("specificity"),
                    block.get("ppv"),
                    block.get("npv"),
                ]
            )

    ws.append([])
    ws.append([f"生成时间: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"])
    ws.append([f"AI 在医生全量排名中位次: {ai_rank} / {len(merged)}（按 AUC 降序）"])
    ws.append(
        [
            "分层表 Expert team AUC="
            f"{expert_team['AUC']:.4f}；其他医生 {len(others)} 人（已剔除专家团四人）"
        ]
    )

    for sheet in (ws, ws2, ws_hier, ws3, ws4):
        autosize(sheet)

    OUT_XLSX.parent.mkdir(parents=True, exist_ok=True)
    wb.save(OUT_XLSX)
    print(f"[ok] {OUT_XLSX}")
    print(f"[ok] {OUT_AI_XLSX}")
    print(f"[ok] {OUT_AI_JSON}")
    print(f"AI rank among doctors+AI (full mode): {ai_rank}/{len(merged)} AUC={ai['auc']:.4f}")
    print(
        f"Hierarchy sheet: ThyroPADA + Expert team ({expert_team['AUC']:.4f}) "
        f"+ {len(others)} other doctors"
    )
    print("Top5:")
    for i, r in enumerate(merged[:5], start=1):
        print(f"  {i}. [{r['类型']}] {r['姓名']} AUC={r['AUC']:.4f} n={r['N']}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
