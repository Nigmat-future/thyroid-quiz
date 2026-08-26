# /// script
# requires-python = ">=3.11"
# dependencies = ["openpyxl"]
# ///
"""Nature-style polish for output/答题情况_四表合并.xlsx (Chinese)."""
from __future__ import annotations

from datetime import datetime
from pathlib import Path

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from openpyxl.utils import get_column_letter

ROOT = Path(__file__).resolve().parents[1]
SRC = ROOT / "output" / "答题情况_四表合并.xlsx"
OUT = ROOT / "output" / "答题情况_四表合并.xlsx"

# Nature-like palette: restrained, print-first
INK = "111111"
MUTED = "555555"
RULE = "BDBDBD"
HEADER_BG = "F2F2F2"
ZEBRA = "FAFAFA"
WHITE = "FFFFFF"
NATURE_RED = "C8102E"  # sparingly
AI_BG = "F7F3EE"  # warm paper tint, not neon
AI_INK = "5C4033"

FONT_NAME = "Arial"
HEADER_FONT = Font(name=FONT_NAME, bold=True, size=9, color=INK)
BODY_FONT = Font(name=FONT_NAME, size=9, color=INK)
TITLE_FONT = Font(name=FONT_NAME, bold=True, size=12, color=INK)
SUBTITLE_FONT = Font(name=FONT_NAME, size=9, color=MUTED)
NOTE_FONT = Font(name=FONT_NAME, size=8, italic=True, color=MUTED)
AI_FONT = Font(name=FONT_NAME, bold=True, size=9, color=AI_INK)

HAIR = Border(
    left=Side(style="hair", color=RULE),
    right=Side(style="hair", color=RULE),
    top=Side(style="hair", color=RULE),
    bottom=Side(style="hair", color=RULE),
)
BOTTOM_RULE = Border(
    left=Side(style=None),
    right=Side(style=None),
    top=Side(style=None),
    bottom=Side(style="thin", color=INK),
)
TOP_ACCENT = Border(
    left=Side(style=None),
    right=Side(style=None),
    top=Side(style="medium", color=NATURE_RED),
    bottom=Side(style="thin", color=INK),
)

PCT_COLS = {"准确率", "敏感度", "特异度", "PPV", "NPV"}
AUC_COLS = {
    "AUC",
    "平均AUC",
    "最高AUC",
    "最低AUC",
    "全量_AUC",
    "排除反馈_AUC",
    "二分类_AUC",
}
INT_COLS = {
    "N",
    "工作年限",
    "排名",
    "序号",
    "不确定题数",
    "人数/题数",
    "中位N",
    "全量_N",
    "排除反馈_N",
    "二分类_N",
}
LEFT_COLS = {"姓名", "单位", "职称", "说明", "指标", "值", "模式", "子集", "类型", "层级"}

WIDTH = {
    "姓名": 14,
    "职称": 16,
    "工作年限": 8,
    "单位": 28,
    "N": 7,
    "准确率": 9,
    "AUC": 8,
    "敏感度": 9,
    "特异度": 9,
    "PPV": 8,
    "NPV": 8,
    "不确定题数": 10,
    "排名": 6,
    "序号": 6,
    "层级": 10,
    "类型": 12,
    "模式": 18,
    "人数/题数": 10,
    "平均AUC": 9,
    "最高AUC": 9,
    "最低AUC": 9,
    "中位N": 8,
    "说明": 42,
    "指标": 14,
    "值": 52,
    "全量_N": 9,
    "全量_AUC": 9,
    "排除反馈_N": 11,
    "排除反馈_AUC": 12,
    "二分类_N": 9,
    "二分类_AUC": 10,
    "子集": 18,
}

SHEET_TITLE = {
    "全量五档": "表 1  全量五档风险评分（N > 50）",
    "排除反馈图": "表 2  排除图片反馈后（N > 50）",
    "严格二分类": "表 3  严格二分类（排除不确定；N > 50）",
    "三种情况对比": "表 4  三种评价口径汇总",
    "医生与AI合并排名_全量": "表 5  医生与 ThyroPADA 合并排名（全量五档）",
    "分层排名_ThyroPADA_Expert": "表 5b  分层排名：ThyroPADA → Expert team → 其他医生",
    "医生明细对照": "表 6  医生分口径明细",
    "AI_2000": "表 7  ThyroPADA（AI）指标 · 2000 题",
}


def is_footer(row: tuple) -> bool:
    if not row or row[0] is None:
        return True
    s = str(row[0])
    return s.startswith(
        (
            "含已提交",
            "生成时间",
            "筛选",
            "在全量",
            "倾向是癌",
            "AI 在",
            "ThyroPADA rank",
            "Includes",
            "Generated",
            "Filter",
            "Full set",
            "Likely",
            "说明",
            "层级固定",
            "分层表",
        )
    )


def polish() -> None:
    src = load_workbook(SRC)
    wb = Workbook()
    wb.remove(wb.active)

    # Cover
    cover = wb.create_sheet("封面", 0)
    cover["A1"] = "甲状腺 FNA 阅片研究 · 医师指标汇总"
    cover["A1"].font = Font(name=FONT_NAME, bold=True, size=16, color=INK)
    cover["A2"] = "Physician performance metrics  |  Nature-style data tables"
    cover["A2"].font = SUBTITLE_FONT
    # red rule under title
    for c in range(1, 6):
        cover.cell(3, c).border = Border(bottom=Side(style="medium", color=NATURE_RED))
    cover["A5"] = "工作表"
    cover["B5"] = "内容"
    for cell in (cover["A5"], cover["B5"]):
        cell.font = HEADER_FONT
        cell.fill = PatternFill("solid", fgColor=HEADER_BG)
        cell.border = HAIR
    desc = [
        ("全量五档", "五档恶性风险分 AUC；敏感度等排除「不确定」"),
        ("排除反馈图", "去掉任一医生反馈不清晰/有误的题目后重算"),
        ("严格二分类", "倾向/确定合并为二分类；排除不确定"),
        ("三种情况对比", "三种口径的医生汇总 + ThyroPADA"),
        ("医生与AI合并排名_全量", "按 AUC 降序；ThyroPADA 高亮显示"),
        ("分层排名_ThyroPADA_Expert", "ThyroPADA → Expert team（四人多数一致）→ 其他医生"),
        ("医生明细对照", "同一医生在三种口径下的 N / AUC"),
        ("AI_2000", "ThyroPADA 在 2000 题上的完整指标"),
    ]
    for i, (a, b) in enumerate(desc, start=6):
        cover.cell(i, 1, a).font = BODY_FONT
        cover.cell(i, 2, b).font = BODY_FONT
        cover.cell(i, 1).border = HAIR
        cover.cell(i, 2).border = HAIR
        if i % 2 == 0:
            cover.cell(i, 1).fill = PatternFill("solid", fgColor=ZEBRA)
            cover.cell(i, 2).fill = PatternFill("solid", fgColor=ZEBRA)
    cover["A14"] = (
        f"生成时间 {datetime.now().strftime('%Y-%m-%d %H:%M')}  ·  "
        "重复批次保留最后一次提交  ·  含已提交与进行中已答"
    )
    cover["A14"].font = NOTE_FONT
    cover.column_dimensions["A"].width = 26
    cover.column_dimensions["B"].width = 48
    cover.row_dimensions[1].height = 24

    for sheet_name in src.sheetnames:
        src_ws = src[sheet_name]
        dst = wb.create_sheet(sheet_name)
        rows = list(src_ws.iter_rows(values_only=True))
        if not rows:
            continue

        headers = [str(h) if h is not None else f"列{i}" for i, h in enumerate(rows[0])]
        data: list[tuple] = []
        footers: list[str] = []
        for row in rows[1:]:
            if not row or all(v is None or str(v).strip() == "" for v in row):
                continue
            if is_footer(row):
                footers.append(str(row[0]))
                continue
            data.append(tuple(row[: len(headers)]))

        # Title band
        dst.merge_cells(start_row=1, start_column=1, end_row=1, end_column=len(headers))
        title_cell = dst.cell(1, 1, SHEET_TITLE.get(sheet_name, sheet_name))
        title_cell.font = TITLE_FONT
        title_cell.alignment = Alignment(horizontal="left", vertical="center")
        dst.row_dimensions[1].height = 22
        for c in range(1, len(headers) + 1):
            dst.cell(1, c).border = TOP_ACCENT

        # Header row = 2
        for c, h in enumerate(headers, start=1):
            cell = dst.cell(2, c, h)
            cell.font = HEADER_FONT
            cell.fill = PatternFill("solid", fgColor=HEADER_BG)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
            cell.border = Border(
                left=Side(style="hair", color=RULE),
                right=Side(style="hair", color=RULE),
                top=Side(style="thin", color=INK),
                bottom=Side(style="thin", color=INK),
            )
        dst.row_dimensions[2].height = 18

        # Data
        for r_i, vals in enumerate(data, start=3):
            is_ai = False
            if "类型" in headers:
                t_idx = headers.index("类型")
                if t_idx < len(vals) and vals[t_idx] == "AI":
                    is_ai = True
            if "姓名" in headers:
                n_idx = headers.index("姓名")
                if n_idx < len(vals) and vals[n_idx] == "ThyroPADA":
                    is_ai = True
            if "模式" in headers:
                m_idx = headers.index("模式")
                if m_idx < len(vals) and vals[m_idx] and "ThyroPADA" in str(vals[m_idx]):
                    is_ai = True

            zebra = (r_i % 2 == 1)
            for c, h in enumerate(headers, start=1):
                v = vals[c - 1] if c - 1 < len(vals) else None
                cell = dst.cell(r_i, c, v)
                cell.border = HAIR
                cell.alignment = Alignment(
                    horizontal="left" if h in LEFT_COLS else "center",
                    vertical="center",
                )
                if is_ai:
                    cell.fill = PatternFill("solid", fgColor=AI_BG)
                    cell.font = AI_FONT if h in ("姓名", "类型", "排名", "模式") else Font(
                        name=FONT_NAME, size=9, color=AI_INK
                    )
                else:
                    cell.fill = PatternFill("solid", fgColor=ZEBRA if zebra else WHITE)
                    cell.font = BODY_FONT

                if isinstance(v, float):
                    if h in PCT_COLS and 0 <= v <= 1:
                        cell.number_format = "0.0%"
                    elif h in AUC_COLS or "AUC" in h:
                        cell.number_format = "0.000"
                    elif 0 <= v <= 1 and h in PCT_COLS:
                        cell.number_format = "0.0%"
                if isinstance(v, int) and h in INT_COLS:
                    cell.number_format = "0"

        data_end = 2 + len(data)
        dst.freeze_panes = "A3"
        if data:
            dst.auto_filter.ref = f"A2:{get_column_letter(len(headers))}{data_end}"

        for c, h in enumerate(headers, start=1):
            dst.column_dimensions[get_column_letter(c)].width = WIDTH.get(h, 11)

        # Footnotes
        notes = list(footers)
        if sheet_name in (
            "全量五档",
            "排除反馈图",
            "严格二分类",
            "医生与AI合并排名_全量",
            "分层排名_ThyroPADA_Expert",
        ):
            if not any("筛选" in n or "N > 50" in n or "N>50" in n for n in notes):
                notes.append("筛选：N > 50；排序：AUC 降序；同一批次重复提交仅保留最后一次。")
        if sheet_name == "分层排名_ThyroPADA_Expert" and not any("Expert team" in n for n in notes):
            notes.append(
                "层级固定：ThyroPADA（标杆）→ Expert team（赵华/霍媛媛/袁莉/范萍多数一致）→ 其他医生；"
                "四名专家个人行不出现在「其他医生」。"
            )
        # Highlight Expert team the same way as AI rows
        if sheet_name == "分层排名_ThyroPADA_Expert" and "类型" in headers:
            type_idx = headers.index("类型")
            for r_i, vals in enumerate(data, start=3):
                if type_idx < len(vals) and vals[type_idx] == "Expert team":
                    for c in range(1, len(headers) + 1):
                        cell = dst.cell(r_i, c)
                        cell.fill = PatternFill("solid", fgColor="FFF3E0")
                        if headers[c - 1] in ("姓名", "类型", "层级", "序号"):
                            cell.font = Font(name=FONT_NAME, bold=True, size=9, color="8A4B08")

        if sheet_name == "全量五档" and not any("已提交" in n for n in notes):
            notes.append("含已提交与进行中已答；AUC 为五档恶性风险分；敏感度/特异度/PPV/NPV 排除「不确定」。")
        notes.append(f"生成时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}")

        note_row = data_end + 2
        for note in notes:
            dst.merge_cells(
                start_row=note_row,
                start_column=1,
                end_row=note_row,
                end_column=min(len(headers), 6),
            )
            cell = dst.cell(note_row, 1, note)
            cell.font = NOTE_FONT
            cell.alignment = Alignment(wrap_text=True)
            note_row += 1

        # print area hint: thin bottom line under last data row
        if data:
            for c in range(1, len(headers) + 1):
                cell = dst.cell(data_end, c)
                cell.border = Border(
                    left=Side(style="hair", color=RULE),
                    right=Side(style="hair", color=RULE),
                    top=Side(style="hair", color=RULE),
                    bottom=Side(style="thin", color=INK),
                )

    # Move AI highlight note on ranking
    if "医生与AI合并排名_全量" in wb.sheetnames:
        ws = wb["医生与AI合并排名_全量"]
        # already handled via AI row styling

    wb.save(OUT)
    print(f"[ok] {OUT}")
    print("sheets:", wb.sheetnames)


if __name__ == "__main__":
    polish()
