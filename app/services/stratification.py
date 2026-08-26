"""Physician stratification by years, title, and hospital tier."""

from __future__ import annotations

from typing import Final

HOSPITAL_TIER_BY_NAME: Final[dict[str, str]] = {
    "北京天坛医院": "三甲医院",
    "福建医科大学附属第二医院": "三甲医院",
    "赣医一附院": "三甲医院",
    "桂林医科大学第一附属医院": "三甲医院",
    "桂林医科大学第二附属医院": "三甲医院",
    "桂林医学院第二附属医院": "三甲医院",
    "江西省妇幼保健院": "三甲医院",
    "井冈山大学附属医院": "三甲医院",
    "九江学院附属医院": "三甲医院",
    "南昌大学第二附属医院": "三甲医院",
    "延安市人民医院": "三甲医院",
    "烟台毓璜顶医院": "三甲医院",
    "南昌市人民医院": "三甲医院",
    "南昌": "三甲医院",
    "上海市同仁医院": "三甲医院",
    "兵器工业总医院": "其他医院",
    "西北大学第一医院": "其他医院",
    "核工业四一七医院": "其他医院",
    "西安北环医院": "其他医院",
    "金湖县人民医院": "其他医院",
}


def classify_years_binary(years: int | None) -> str:
    if years is None:
        return "未知"
    return "高级(≥10年)" if years >= 10 else "初级(<10年)"


def classify_title_tier(title: str, career_stage: str | None, years: int | None) -> str:
    title = (title or "").strip()
    # 「无」/空白按住院医师（初级）计；先于其他职称关键词判断
    if title in ("无", "无职称", "") or "住院" in title:
        return "初级"
    if any(k in title for k in ("副主任", "主任")):
        return "高级"
    if "主治" in title:
        return "中级"
    if career_stage == "graduate":
        return "初级"
    if years is not None and years < 5:
        return "初级"
    if title in ("医师", "医生"):
        return "初级"
    return "初级"


def classify_hospital_tier(name: str) -> str:
    normalized_name = (name or "").strip().rstrip("。")
    return HOSPITAL_TIER_BY_NAME.get(normalized_name, "其他医院")


REGION_BY_HOSPITAL: Final[dict[str, str]] = {
    "北京天坛医院": "北京",
    "上海市同仁医院": "上海",
    "福建医科大学附属第二医院": "福建",
    "金湖县人民医院": "江苏",
    "赣医一附院": "江西",
    "江西省妇幼保健院": "江西",
    "井冈山大学附属医院": "江西",
    "九江学院附属医院": "江西",
    "南昌大学第二附属医院": "江西",
    "南昌市人民医院": "江西",
    "南昌": "江西",
    "龙南市第一人民医院": "江西",
    "桂林医科大学第一附属医院": "广西",
    "桂林医科大学第二附属医院": "广西",
    "桂林医学院第二附属医院": "广西",
    "烟台毓璜顶医院": "山东",
    "延安市人民医院": "陕西",
    "兵器工业总医院": "陕西",
    "西北大学第一医院": "陕西",
    "核工业四一七医院": "陕西",
    "西安北环医院": "陕西",
}


def classify_region(name: str) -> str:
    """Map a hospital name to its province/region; unknown names fall to 其他地区."""
    normalized_name = (name or "").strip().rstrip("。")
    return REGION_BY_HOSPITAL.get(normalized_name, "其他地区")
