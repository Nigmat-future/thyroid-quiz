# /// script
# requires-python = ">=3.11"
# dependencies = ["openpyxl"]
# ///
"""Rebuild physician_metrics_combined_en.xlsx with de-identified English metrics tables.

Romanized names/hospitals are used only as an intermediate step; the saved workbook
exposes Physician_XX / Center_XX identifiers only.
"""
from __future__ import annotations

from copy import copy
from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.worksheet import Worksheet

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "output" / "答题情况_四表合并.xlsx"
OUT = ROOT / "output" / "physician_metrics_combined_en.xlsx"
NAME_KEY = ROOT / ".tmp" / "physician_metrics_en_name_key.csv"
HOSP_KEY = ROOT / ".tmp" / "physician_metrics_en_hospital_key.csv"

_KEEP_NAMES = frozenset(
    {
        "ThyroPADA",
        "Expert team",
        "Name",
        "Physician",
        "AI",
        "Type",
        "Rank",
        "Mode",
        "Metric",
        "Value",
        "Note",
        "—",
        "-",
        "NA",
        "N/A",
    }
)
_NAME_SHEET_COLS = {
    "Full_5class": ("Name", "Hospital"),
    "Exclude_feedback": ("Name", "Hospital"),
    "Strict_binary": ("Name", "Hospital"),
    "Doctor_AI_ranking": ("Name", "Hospital"),
    "Doctor_detail": ("Name", None),
    "Tiered_ThyroPADA_Expert": ("Name", "Hospital"),
}

# --- Name romanization (Surname Given-name, medical paper style) ---
NAME_EN = {
    "赵华": "Zhao Hua",
    "林静": "Lin Jing",
    "霍媛媛": "Huo Yuanyuan",
    "陈灵凤": "Chen Lingfeng",
    "袁莉": "Yuan Li",
    "范萍": "Fan Ping",
    "刘梦瑶": "Liu Mengyao",
    "包蕾": "Bao Lei",
    "王婷": "Wang Ting",
    "郑月娥": "Zheng Yuee",
    "jinxin7": "Jin Xin",
    "杨帆": "Yang Fan",
    "夏丽娜": "Xia Lina",
    "涂医生": "Tu (physician)",
    "秦亚萍": "Qin Yaping",
    "邢风娟": "Xing Fengjuan",
    "伍": "Wu",
    "黄燕萍": "Huang Yanping",
    "陈灵凤": "Chen Lingfeng",
    "何雪": "He Xue",
    "朱春蕾": "Zhu Chunlei",
    "李泽芬": "Li Zefen",
    "沈春晓 / 李泽芬 / 郭焱佳": "Shen / Li / Guo (same reader)",
    "张翼臻": "Zhang Yizhen",
    "范大铬": "Fan Dage",
    "蔡江义": "Cai Jiangyi",
    "邓雅丹": "Deng Yadan",
    "沈春晓": "Shen Chunxiao",
    "王晓萌": "Wang Xiaomeng",
    "郭焱佳": "Guo Yanjia",
    "陆文恺": "Lu Wenkai",
    "ThyroPADA": "ThyroPADA",
}

HOSPITAL_EN = {
    "兵器工业总医院": "China Ordnance Industry General Hospital",
    "桂林医科大学第一附属医院": "The First Affiliated Hospital of Guilin Medical University",
    "延安市人民医院": "Yan'an People's Hospital",
    "西安北环医院": "Xi'an Beihuan Hospital",
    "桂林医科大学第二附属医院": "The Second Affiliated Hospital of Guilin Medical University",
    "桂林医学院第二附属医院": "The Second Affiliated Hospital of Guilin Medical University",
    "南昌大学第二附属医院": "The Second Affiliated Hospital of Nanchang University",
    "江西省妇幼保健院": "Jiangxi Provincial Maternal and Child Health Hospital",
    "西北大学第一医院": "The First Hospital of Northwest University",
    "烟台毓璜顶医院": "Yantai Yuhuangding Hospital",
    "福建医科大学附属第二医院": "The Second Affiliated Hospital of Fujian Medical University",
    "九江学院附属医院": "Affiliated Hospital of Jiujiang University",
    "井冈山大学附属医院": "Affiliated Hospital of Jinggangshan University",
    "北京天坛医院": "Beijing Tiantan Hospital",
    "核工业四一七医院": "Nuclear Industry 417 Hospital",
    "赣医一附院": "The First Affiliated Hospital of Gannan Medical University",
    "南昌": "Nanchang (unspecified hospital)",
}

TITLE_EN = {
    "主任医师": "Chief physician",
    "副主任医师": "Associate chief physician",
    "主治医师": "Attending physician",
    "住院医师": "Resident physician",
    "医生": "Physician",
    "医师": "Physician",
    "主治": "Attending physician",
    "无": "",
    "Chief physician": "Chief physician",
    "Associate chief physician": "Associate chief physician",
    "Attending physician": "Attending physician",
    "Resident physician": "Resident physician",
    "Physician": "Physician",
    "—": "—",
}

SHEET_MAP = {
    "全量五档": "Full_5class",
    "排除反馈图": "Exclude_feedback",
    "严格二分类": "Strict_binary",
    "三种情况对比": "Mode_comparison",
    "医生与AI合并排名_全量": "Doctor_AI_ranking",
    "分层排名_ThyroPADA_Expert": "Tiered_ThyroPADA_Expert",
    "医生明细对照": "Doctor_detail",
    "AI_2000": "AI_2000",
}

HEADER_EN = {
    "姓名": "Name",
    "职称": "Title",
    "工作年限": "Years",
    "单位": "Hospital",
    "准确率": "Accuracy",
    "敏感度": "Sensitivity",
    "特异度": "Specificity",
    "不确定题数": "Uncertain_n",
    "排名": "Rank",
    "序号": "No.",
    "层级": "Tier",
    "类型": "Type",
    "医生": "Physician",
    "模式": "Mode",
    "人数/题数": "N",
    "平均AUC": "Mean AUC",
    "最高AUC": "Max AUC",
    "最低AUC": "Min AUC",
    "中位N": "Median N",
    "说明": "Note",
    "指标": "Metric",
    "值": "Value",
    "子集": "Subset",
    "全量_N": "Full_N",
    "全量_AUC": "Full_AUC",
    "排除反馈_N": "NoFeedback_N",
    "排除反馈_AUC": "NoFeedback_AUC",
    "二分类_N": "Binary_N",
    "二分类_AUC": "Binary_AUC",
}

MODE_EN = {
    "医生-全量五档": "Physician — Full 5-class",
    "医生-排除反馈图": "Physician — Exclude feedback",
    "医生-严格二分类": "Physician — Strict binary",
    "ThyroPADA-全量2000": "ThyroPADA — Full 2000",
}

TYPE_EN = {
    "医生": "Physician",
    "AI": "AI",
    "Physician": "Physician",
    "Expert team": "Expert team",
    "标杆": "Benchmark",
    "专家团": "Expert team",
    "其他医生": "Other physicians",
}

NOTE_EN = {
    "AUC 用五档风险分；敏感度等排除不确定；N>50": (
        "AUC uses 5-tier risk scores; Sens/Spec/PPV/NPV exclude uncertain; N>50"
    ),
    "去掉任一医生反馈不清晰/有误的题目；N>50": (
        "Exclude questions flagged unclear/incorrect by any physician; N>50"
    ),
    "去掉不确定；AUC 用 0/1；N>50": (
        "Exclude uncertain answers; AUC uses 0/1 scores; N>50"
    ),
    "ThyroPADA (bal_gbm45 去污染重训；阈值0.5；prefer-honest+缺口重评)": (
        "ThyroPADA (bal_gbm45 decontam retrain; threshold 0.5; prefer-honest + rescore fill)"
    ),
    "含已提交与进行中已答；AUC 为五档恶性风险分；敏感度/特异度/PPV/NPV 排除「不确定」。": (
        "Includes submitted + in-progress answered; AUC uses 5-tier malignancy risk; "
        "Sens/Spec/PPV/NPV exclude uncertain."
    ),
    "H2O GBM 去污染重训": "H2O GBM decontam retrain",
}

# Colors
NAVY = "1B3A5F"
TEAL = "0D7377"
HEADER_FILL = PatternFill("solid", fgColor=NAVY)
HEADER_FONT = Font(name="Calibri", bold=True, color="FFFFFF", size=11)
AI_FILL = PatternFill("solid", fgColor="E6F4F1")
AI_FONT = Font(name="Calibri", bold=True, color=TEAL, size=11)
ROW_ALT = PatternFill("solid", fgColor="F5F7FA")
ROW_WHITE = PatternFill("solid", fgColor="FFFFFF")
NOTE_FILL = PatternFill("solid", fgColor="FFF8E7")
THIN = Border(
    left=Side(style="thin", color="D0D5DD"),
    right=Side(style="thin", color="D0D5DD"),
    top=Side(style="thin", color="D0D5DD"),
    bottom=Side(style="thin", color="D0D5DD"),
)
BODY_FONT = Font(name="Calibri", size=10, color="1A1A1A")
NOTE_FONT = Font(name="Calibri", size=9, italic=True, color="667085")
PCT_FORMAT = "0.0%"
AUC_FORMAT = "0.000"
INT_FORMAT = "#,##0"


def tr_name(v) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    if s in NAME_EN:
        return NAME_EN[s]
    # skip note lines that got mis-captured
    if s.startswith("Generated") or s.startswith("Filter") or s.startswith("Includes"):
        return s
    return s


def tr_hospital(v) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    return HOSPITAL_EN.get(s, NOTE_EN.get(s, s))


def tr_title(v) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    return TITLE_EN.get(s, s)


def tr_header(v) -> str:
    if v is None:
        return ""
    s = str(v).strip()
    return HEADER_EN.get(s, s)


def tr_any(v, col_name: str | None = None):
    if v is None:
        return None
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        return v
    s = str(v).strip()
    if not s:
        return ""
    if col_name in ("Name", "姓名"):
        return tr_name(s)
    if col_name in ("Hospital", "单位"):
        return tr_hospital(s)
    if col_name in ("Title", "职称"):
        return tr_title(s)
    if col_name in ("Type", "类型"):
        return TYPE_EN.get(s, s)
    if col_name in ("Mode", "模式"):
        return MODE_EN.get(s, s)
    if s in HEADER_EN:
        return HEADER_EN[s]
    if s in MODE_EN:
        return MODE_EN[s]
    if s in NOTE_EN:
        return NOTE_EN[s]
    if s in NAME_EN:
        return NAME_EN[s]
    if s in HOSPITAL_EN:
        return HOSPITAL_EN[s]
    if s in TITLE_EN:
        return TITLE_EN[s]
    if s.startswith("生成时间"):
        return s.replace("生成时间:", "Generated:")
    if s.startswith("筛选:"):
        return "Filter: N>50; sort: AUC descending"
    if "AI 在医生全量排名中位次" in s or "ThyroPADA rank" in s:
        return s.replace("AI 在医生全量排名中位次:", "ThyroPADA rank among physicians+AI:").replace(
            "（按 AUC 降序）", "(by AUC desc)"
        )
    # Chinese note fragments
    for a, b in NOTE_EN.items():
        if a in s:
            s = s.replace(a, b)
    if "在全量基础上去掉任一医生反馈" in s:
        s = (
            "Full set minus questions flagged unclear/incorrect by any physician"
            + (s[s.find("（") :] if "（" in s else "")
        )
        s = s.replace("共 ", "").replace(" 题）。", " questions).").replace("题）", " questions)")
    if s.startswith("倾向是癌"):
        s = (
            "Likely/certain cancer→malignant; likely/certain benign→benign; "
            "exclude uncertain. AUC uses 0/1 (differs from 5-tier AUC)."
        )
    return s


def is_note_row(values: tuple) -> bool:
    if not values or values[0] is None:
        return True
    s = str(values[0])
    return (
        s.startswith("Generated")
        or s.startswith("Filter")
        or s.startswith("Includes")
        or s.startswith("Full set")
        or s.startswith("Likely")
        or s.startswith("含")
        or s.startswith("生成")
        or s.startswith("筛选")
        or s.startswith("在全量")
        or s.startswith("倾向")
        or s.startswith("ThyroPADA rank")
        or s.startswith("AI 在")
        or s.startswith("说明")
        or s.startswith("层级固定")
        or s.startswith("分层表")
    )


METRIC_COLS = {
    "Accuracy",
    "Sensitivity",
    "Specificity",
    "PPV",
    "NPV",
    "准确率",
    "敏感度",
    "特异度",
}
AUC_COLS = {
    "AUC",
    "Mean AUC",
    "Max AUC",
    "Min AUC",
    "Full_AUC",
    "NoFeedback_AUC",
    "Binary_AUC",
    "平均AUC",
    "最高AUC",
    "最低AUC",
    "全量_AUC",
    "排除反馈_AUC",
    "二分类_AUC",
}
INT_COLS = {"N", "Years", "Rank", "Uncertain_n", "Full_N", "NoFeedback_N", "Binary_N", "Median N", "人数/题数", "中位N", "工作年限", "排名", "不确定题数", "全量_N", "排除反馈_N", "二分类_N"}


def style_sheet(ws, headers: list[str], data_end_row: int) -> None:
    ws.freeze_panes = "A2"
    ws.auto_filter.ref = f"A1:{get_column_letter(len(headers))}{data_end_row}"

    for col, h in enumerate(headers, start=1):
        cell = ws.cell(1, col)
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
        cell.border = THIN

    ws.row_dimensions[1].height = 22

    for r in range(2, data_end_row + 1):
        alt = r % 2 == 0
        fill = ROW_ALT if alt else ROW_WHITE
        # AI highlight
        type_or_name = None
        if "Type" in headers:
            type_or_name = ws.cell(r, headers.index("Type") + 1).value
        name_val = ws.cell(r, headers.index("Name") + 1).value if "Name" in headers else None
        is_ai = type_or_name == "AI" or name_val == "ThyroPADA"
        for c, h in enumerate(headers, start=1):
            cell = ws.cell(r, c)
            cell.border = THIN
            cell.alignment = Alignment(
                horizontal="center" if h not in ("Name", "Hospital", "Note", "Metric", "Value", "Mode") else "left",
                vertical="center",
            )
            if is_ai:
                cell.fill = AI_FILL
                cell.font = AI_FONT if h in ("Name", "Type", "Rank") else Font(name="Calibri", size=10, color=TEAL)
            else:
                cell.fill = fill
                cell.font = BODY_FONT
            val = cell.value
            if isinstance(val, float):
                if h in METRIC_COLS or h in ("Accuracy", "Sensitivity", "Specificity", "PPV", "NPV"):
                    # values are 0-1 fractions
                    if 0 <= val <= 1:
                        cell.number_format = PCT_FORMAT
                elif h in AUC_COLS or "AUC" in str(h):
                    cell.number_format = AUC_FORMAT
            if isinstance(val, int) and h in INT_COLS:
                cell.number_format = INT_FORMAT

    # column widths
    width_map = {
        "Name": 16,
        "Title": 24,
        "Years": 8,
        "Hospital": 48,
        "N": 8,
        "Accuracy": 11,
        "AUC": 9,
        "Sensitivity": 12,
        "Specificity": 12,
        "PPV": 9,
        "NPV": 9,
        "Uncertain_n": 12,
        "Rank": 7,
        "Type": 11,
        "Mode": 28,
        "Mean AUC": 11,
        "Max AUC": 10,
        "Min AUC": 10,
        "Median N": 10,
        "Note": 55,
        "Metric": 18,
        "Value": 55,
        "Subset": 22,
        "Full_N": 10,
        "Full_AUC": 10,
        "NoFeedback_N": 13,
        "NoFeedback_AUC": 14,
        "Binary_N": 10,
        "Binary_AUC": 11,
    }
    for col, h in enumerate(headers, start=1):
        ws.column_dimensions[get_column_letter(col)].width = width_map.get(h, 12)


def append_notes(ws, notes: list[str], start_row: int) -> None:
    r = start_row
    for note in notes:
        ws.cell(r, 1, note)
        ws.cell(r, 1).font = NOTE_FONT
        ws.cell(r, 1).fill = NOTE_FILL
        ws.merge_cells(start_row=r, start_column=1, end_row=r, end_column=min(ws.max_column, 6))
        r += 1


def _header_map(ws: Worksheet, header_row: int = 1) -> dict[str, int]:
    headers: dict[str, int] = {}
    for col in range(1, ws.max_column + 1):
        val = ws.cell(header_row, col).value
        if val is not None:
            headers[str(val).strip()] = col
    return headers


def _ranking_header_row(ws: Worksheet) -> int:
    first = ws.cell(1, 1).value
    if first and "ranking" in str(first).lower():
        return 2
    return 1


def _is_note_cell(value: object) -> bool:
    if value is None:
        return False
    text = str(value).strip()
    return text.startswith(
        (
            "Includes",
            "Generated",
            "Filter",
            "含",
            "生成",
            "筛选",
            "ThyroPADA rank",
            "Note",
            "Name format",
            "Physician names",
            "层级",
            "说明",
        )
    )


def anonymize_physician_workbook(wb: Workbook) -> tuple[dict[str, str], dict[str, str]]:
    """Replace physician names/hospitals with stable Physician_XX / Center_XX IDs."""
    names: set[str] = set()
    hospitals: set[str] = set()
    for sheet, (name_h, hosp_h) in _NAME_SHEET_COLS.items():
        if sheet not in wb.sheetnames:
            continue
        ws = wb[sheet]
        hdr_row = _ranking_header_row(ws) if sheet == "Doctor_AI_ranking" else 1
        headers = _header_map(ws, hdr_row)
        if name_h not in headers:
            continue
        name_col = headers[name_h]
        hosp_col = headers.get(hosp_h) if hosp_h else None
        type_col = headers.get("Type")
        for row in range(hdr_row + 1, ws.max_row + 1):
            raw = ws.cell(row, name_col).value
            if raw is None:
                continue
            name = str(raw).strip()
            if _is_note_cell(name):
                break
            typ = str(ws.cell(row, type_col).value).strip() if type_col else None
            if typ == "AI" or name in _KEEP_NAMES:
                continue
            names.add(name)
            if hosp_col:
                hospital = ws.cell(row, hosp_col).value
                if hospital is None:
                    continue
                hs = str(hospital).strip()
                if not hs or hs in {"—", "-", "NA", "N/A"}:
                    continue
                if hs.startswith("H2O") or "Peking University" in hs or " / " in hs:
                    continue
                hospitals.add(hs)

    name_map = {
        name: f"Physician_{idx:02d}"
        for idx, name in enumerate(sorted(names, key=lambda s: s.casefold()), start=1)
    }
    hosp_map = {
        hospital: f"Center_{idx:02d}"
        for idx, hospital in enumerate(sorted(hospitals, key=lambda s: s.casefold()), start=1)
    }

    for sheet, (name_h, hosp_h) in _NAME_SHEET_COLS.items():
        if sheet not in wb.sheetnames:
            continue
        ws = wb[sheet]
        hdr_row = _ranking_header_row(ws) if sheet == "Doctor_AI_ranking" else 1
        headers = _header_map(ws, hdr_row)
        if name_h not in headers:
            continue
        name_col = headers[name_h]
        hosp_col = headers.get(hosp_h) if hosp_h else None
        type_col = headers.get("Type")
        for row in range(hdr_row + 1, ws.max_row + 1):
            raw = ws.cell(row, name_col).value
            if raw is None:
                continue
            name = str(raw).strip()
            if _is_note_cell(name):
                break
            typ = str(ws.cell(row, type_col).value).strip() if type_col else None
            if name in name_map:
                ws.cell(row, name_col).value = name_map[name]
            if not hosp_col:
                continue
            hospital = ws.cell(row, hosp_col).value
            if hospital is None:
                continue
            hs = str(hospital).strip()
            if typ == "AI" or name == "ThyroPADA" or hs.startswith("H2O") or "Peking University" in hs:
                ws.cell(row, hosp_col).value = "—"
            elif name == "Expert team" or " / " in hs:
                ws.cell(row, hosp_col).value = "Multicenter expert panel (anonymized)"
            elif hs in hosp_map:
                ws.cell(row, hosp_col).value = hosp_map[hs]

    NAME_KEY.parent.mkdir(parents=True, exist_ok=True)
    with NAME_KEY.open("w", encoding="utf-8", newline="") as handle:
        handle.write("real_name,anon_id\n")
        for real, anon in sorted(name_map.items(), key=lambda item: item[1]):
            handle.write(f'"{real.replace(chr(34), chr(34)+chr(34))}",{anon}\n')
    with HOSP_KEY.open("w", encoding="utf-8", newline="") as handle:
        handle.write("real_hospital,anon_id\n")
        for real, anon in sorted(hosp_map.items(), key=lambda item: item[1]):
            handle.write(f'"{real.replace(chr(34), chr(34)+chr(34))}",{anon}\n')
    return name_map, hosp_map


def rebuild() -> None:
    if not SRC.exists():
        raise SystemExit(f"Missing source: {SRC}")

    src_wb = load_workbook(SRC)
    out_wb = Workbook()
    out_wb.remove(out_wb.active)

    for src_name in src_wb.sheetnames:
        if src_name in {"封面", "Cover"}:
            continue
        src_ws = src_wb[src_name]
        dst_name = SHEET_MAP.get(src_name, src_name)[:31]
        dst = out_wb.create_sheet(dst_name)

        rows = list(src_ws.iter_rows(values_only=True))
        if not rows:
            continue
        header_idx = 0
        first = str(rows[0][0] or "").strip()
        if first.startswith(("表 ", "Table ")) or (
            len(rows) > 1
            and str(rows[1][0] or "").strip()
            in HEADER_EN | {"Name", "Rank", "No.", "Mode", "Metric"}
        ):
            header_idx = 1
        headers_raw = [
            tr_header(h) if h is not None else f"col{i}"
            for i, h in enumerate(rows[header_idx])
        ]
        # normalize known English headers already present
        headers = []
        for h in headers_raw:
            headers.append(
                {
                    "Mean_AUC": "Mean AUC",
                    "Max_AUC": "Max AUC",
                    "Min_AUC": "Min AUC",
                    "Median_N": "Median N",
                    "N_doctors_or_items": "N",
                    "Uncertain_n": "Uncertain_n",
                }.get(str(h), str(h))
            )

        # write header
        for c, h in enumerate(headers, start=1):
            dst.cell(1, c, h)

        data_rows = []
        notes = []
        for row in rows[header_idx + 1 :]:
            if not row or all(v is None or str(v).strip() == "" for v in row):
                continue
            if is_note_row(row):
                notes.append(tr_any(row[0]))
                continue
            # stop if first cell looks like leftover Chinese note
            first = str(row[0]) if row[0] is not None else ""
            if first.startswith(("含已提交", "生成时间", "筛选", "在全量", "倾向是癌")):
                notes.append(tr_any(first))
                continue
            translated = []
            for i, v in enumerate(row):
                col = headers[i] if i < len(headers) else None
                translated.append(tr_any(v, col))
            # pad/truncate to header length
            while len(translated) < len(headers):
                translated.append(None)
            data_rows.append(translated[: len(headers)])

        for r_i, vals in enumerate(data_rows, start=2):
            for c, v in enumerate(vals, start=1):
                dst.cell(r_i, c, v)

        data_end = 1 + len(data_rows)
        if data_rows:
            style_sheet(dst, headers, data_end)
        else:
            # AI_2000 / key-value sheets
            for c, h in enumerate(headers, start=1):
                cell = dst.cell(1, c)
                cell.fill = HEADER_FILL
                cell.font = HEADER_FONT
                cell.border = THIN
            for r in range(2, dst.max_row + 1):
                for c in range(1, len(headers) + 1):
                    cell = dst.cell(r, c)
                    cell.font = BODY_FONT
                    cell.border = THIN
                    cell.fill = ROW_ALT if r % 2 == 0 else ROW_WHITE
            for c, h in enumerate(headers, start=1):
                dst.column_dimensions[get_column_letter(c)].width = 22 if c == 1 else 55

        # default notes if none captured from source footer
        if dst_name == "Full_5class" and not any("Includes submitted" in n for n in notes):
            notes.append(
                "Includes submitted + in-progress answered; AUC uses 5-tier malignancy risk; "
                "Sens/Spec/PPV/NPV exclude uncertain."
            )
        notes.append(f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")
        if dst_name in ("Full_5class", "Exclude_feedback", "Strict_binary", "Doctor_AI_ranking"):
            notes.append("Filter: N>50; sort: AUC descending. Duplicate batch attempts: keep latest submission.")

        append_notes(dst, notes, data_end + 2)

        # print title row for ranking sheet
        if dst_name == "Doctor_AI_ranking":
            dst.insert_rows(1)
            dst.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
            title = dst.cell(1, 1, "Physician vs ThyroPADA — Full 5-class ranking")
            title.font = Font(name="Calibri", bold=True, size=14, color=NAVY)
            title.alignment = Alignment(horizontal="left", vertical="center")
            dst.row_dimensions[1].height = 26
            dst.freeze_panes = "A3"
            # shift autofilter
            dst.auto_filter.ref = f"A2:{get_column_letter(len(headers))}{data_end + 1}"

        if dst_name == "Mode_comparison":
            dst.insert_rows(1)
            dst.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
            title = dst.cell(1, 1, "Summary across evaluation modes")
            title.font = Font(name="Calibri", bold=True, size=14, color=NAVY)
            dst.row_dimensions[1].height = 26
            dst.freeze_panes = "A3"

    # Cover sheet first
    cover = out_wb.create_sheet("Cover", 0)
    cover["A1"] = "Thyroid FNA Reader Study — Physician Metrics"
    cover["A1"].font = Font(name="Calibri", bold=True, size=18, color=NAVY)
    cover["A3"] = "De-identified English export (physician IDs and center IDs only)"
    cover["A3"].font = Font(name="Calibri", size=12, color="344054")
    cover["A5"] = "Sheets"
    cover["A5"].font = Font(name="Calibri", bold=True, size=12, color=TEAL)
    sheet_desc = [
        ("Full_5class", "Full 5-class risk-score AUC (N>50)"),
        ("Exclude_feedback", "After excluding unclear/incorrect image flags"),
        ("Strict_binary", "Binary endpoint excluding uncertain answers"),
        ("Mode_comparison", "Pooled summary across the three modes + ThyroPADA"),
        ("Doctor_AI_ranking", "Physicians ranked with ThyroPADA (highlighted)"),
        ("Doctor_detail", "Per-physician metrics across modes"),
        ("AI_2000", "ThyroPADA model metrics on 2000 cases"),
    ]
    cover["A6"] = "Sheet"
    cover["B6"] = "Description"
    for cell in (cover["A6"], cover["B6"]):
        cell.fill = HEADER_FILL
        cell.font = HEADER_FONT
        cell.border = THIN
    for i, (s, d) in enumerate(sheet_desc, start=7):
        cover.cell(i, 1, s).font = BODY_FONT
        cover.cell(i, 2, d).font = BODY_FONT
        cover.cell(i, 1).border = THIN
        cover.cell(i, 2).border = THIN
        fill = ROW_ALT if i % 2 == 0 else ROW_WHITE
        cover.cell(i, 1).fill = fill
        cover.cell(i, 2).fill = fill
    cover["A15"] = f"Generated: {datetime.now().strftime('%Y-%m-%d %H:%M:%S')}"
    cover["A15"].font = NOTE_FONT
    cover["A16"] = (
        "Physician names and workplaces are anonymized as Physician_01… and Center_01…. "
        "ThyroPADA retained as the model label."
    )
    cover["A16"].font = NOTE_FONT
    cover["A17"] = (
        "Duplicate batch attempts keep the latest submission. "
        "Mapping key is not included in this workbook."
    )
    cover["A17"].font = NOTE_FONT
    cover.column_dimensions["A"].width = 22
    cover.column_dimensions["B"].width = 62

    name_map, hosp_map = anonymize_physician_workbook(out_wb)

    OUT.parent.mkdir(parents=True, exist_ok=True)
    try:
        out_wb.save(OUT)
        saved = OUT
    except PermissionError:
        saved = OUT.with_name(OUT.stem + "_新" + OUT.suffix)
        out_wb.save(saved)
        print(f"[warn] locked {OUT} -> {saved}")
    print(f"[ok] {saved}")
    print(f"[ok] de-id keys -> {NAME_KEY.name}, {HOSP_KEY.name}")
    print(f"anonymized physicians={len(name_map)} centers={len(hosp_map)}")
    print("sheets:", out_wb.sheetnames)

    # sanity: list anonymized IDs on ranking
    ws = out_wb["Doctor_AI_ranking"]
    print("ranking sample:")
    for row in ws.iter_rows(min_row=2, max_row=8, values_only=True):
        print(" ", row[:6])


if __name__ == "__main__":
    rebuild()
