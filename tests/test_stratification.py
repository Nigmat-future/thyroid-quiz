"""Physician stratification classification tests."""

from __future__ import annotations

from app.services.stratification import (
    classify_hospital_tier,
    classify_region,
    classify_title_tier,
    classify_years_binary,
)


def test_years_binary():
    assert classify_years_binary(9) == "初级(<10年)"
    assert classify_years_binary(10) == "高级(≥10年)"
    assert classify_years_binary(None) == "未知"


def test_title_tier_junior():
    assert classify_title_tier("住院医师", "practitioner", 8) == "初级"
    assert classify_title_tier("无", "graduate", 0) == "初级"
    assert classify_title_tier("无", "other", 1) == "初级"
    assert classify_title_tier("无职称", "practitioner", 2) == "初级"
    assert classify_title_tier("", "practitioner", 10) == "初级"
    assert classify_title_tier("医师", "practitioner", 3) == "初级"


def test_title_tier_mid_senior():
    assert classify_title_tier("主治医师", "practitioner", 12) == "中级"
    assert classify_title_tier("副主任医师", "practitioner", 14) == "高级"
    assert classify_title_tier("主任医师", "practitioner", 20) == "高级"


def test_hospital_tier_uses_user_provided_hospital_groups():
    # Given: hospitals named in the approved binary mapping.
    # When: each hospital is classified for the publication analysis.
    # Then: it is assigned to the requested group.
    assert classify_hospital_tier("桂林医科大学第一附属医院") == "三甲医院"
    assert classify_hospital_tier("兵器工业总医院") == "其他医院"
    assert classify_hospital_tier("西安北环医院") == "其他医院"
    assert classify_hospital_tier("南昌") == "三甲医院"
    assert classify_hospital_tier("") == "其他医院"


def test_hospital_tier_maps_every_hospital_in_the_user_list():
    tier_a_hospitals = (
        "北京天坛医院",
        "福建医科大学附属第二医院",
        "赣医一附院",
        "桂林医科大学第一附属医院",
        "桂林医科大学第二附属医院",
        "桂林医学院第二附属医院",
        "江西省妇幼保健院",
        "井冈山大学附属医院",
        "九江学院附属医院",
        "南昌大学第二附属医院",
        "延安市人民医院",
        "烟台毓璜顶医院",
        "南昌市人民医院",
        "南昌",
        "上海市同仁医院",
    )
    other_hospitals = (
        "兵器工业总医院",
        "西北大学第一医院",
        "核工业四一七医院",
        "西安北环医院",
        "金湖县人民医院",
    )

    assert all(classify_hospital_tier(name) == "三甲医院" for name in tier_a_hospitals)
    assert all(classify_hospital_tier(name) == "其他医院" for name in other_hospitals)


def test_classify_region_maps_main_provinces():
    assert classify_region("烟台毓璜顶医院") == "山东"
    assert classify_region("桂林医科大学第一附属医院") == "广西"
    assert classify_region("南昌大学第二附属医院") == "江西"
    assert classify_region("龙南市第一人民医院") == "江西"
    assert classify_region("延安市人民医院") == "陕西"
    assert classify_region("北京天坛医院") == "北京"
    assert classify_region("上海市同仁医院") == "上海"
    assert classify_region("福建医科大学附属第二医院") == "福建"
    assert classify_region("金湖县人民医院") == "江苏"
    assert classify_region("") == "其他地区"
