# /// script
# requires-python = ">=3.11"
# dependencies = ["matplotlib", "numpy", "openpyxl", "scipy"]
# ///
"""Publication stratified analysis: Table 1, main metrics with CI, inferential stats."""

from __future__ import annotations

import argparse
import csv
import json
from collections import defaultdict
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path

import numpy as np
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from app.services.answer_dedupe import dedupe_latest_per_question
from app.services.attempt_metrics import AnswerMetricRow, summarize_attempt_metrics
from app.services.fna import (
    ANSWER_CERTAIN_BENIGN,
    ANSWER_CERTAIN_MALIGNANT,
    is_uncertain_answer,
    predicted_binary_for,
    truth_binary_for,
)
from app.services.pub_strat_stats import (
    bootstrap_auc_ci,
    bootstrap_auc_vs_fixed,
    compare_multi_groups_scores,
    compare_two_groups_scores,
    pairwise_auc_comparisons,
    spearman_auc_trend,
    wilson_ci,
)
from app.services.reader_identity import merge_auc_curve_users
from app.services.stratification import (
    classify_hospital_tier,
    classify_region,
    classify_title_tier,
    classify_years_binary,
)

ROOT = Path(__file__).resolve().parents[1]
DATA_PATH = ROOT / ".tmp" / "auc_curve_points.json"
NO_FEEDBACK_PATH = ROOT / ".tmp" / "auc_curve_points_no_feedback.json"
USERS_PATH = ROOT / ".tmp" / "prod_users.json"
OUT_DIR = ROOT / "output" / "pub"
SUPP_DIR = OUT_DIR / "supplementary"
MIN_PHYSICIAN_N = 50

LIMITATIONS = [
    "主文地理分层为江西/广西/山东/陕西（北京、福建、江苏、上海各1人未并入地区面板）",
    "医院等级（三甲/其他）样本量悬殊，仅作描述；中心级森林图以医院为单位",
    "地区不等于医院等级（如陕西同时含三甲与非三甲）",
    "平台选题库，存在选择偏倚",
]

SCORE_TO_ANSWER = {
    0.0: "确定不是癌",
    0.3: "倾向不是癌",
    0.5: "不确定",
    0.7: "倾向是癌",
    1.0: "确定是癌",
}
ANSWER_ORDER = ["确定不是癌", "倾向不是癌", "不确定", "倾向是癌", "确定是癌"]
TRUTH_TO_GT = {0: ANSWER_CERTAIN_BENIGN, 1: ANSWER_CERTAIN_MALIGNANT}

YEARS_ORDER = ["初级(<10年)", "高级(≥10年)"]
TITLE_ORDER = ["初级", "中级", "高级"]
HOSPITAL_ORDER = ["三甲医院", "其他医院"]
HOSPITAL_MAIN_ORDER = ["三甲医院", "其他医院"]
# Regions with >=3 qualified physicians; single-physician provinces (北京/福建) are
# omitted from the regional panel to avoid <200-item, ultra-wide-CI bars.
REGION_ORDER = ["江西", "广西", "山东", "陕西"]
# Centers with this many physicians are named individually; smaller centers stay named
# but CI uses item bootstrap when only one physician is present.
CENTER_MIN_PHYSICIANS_FOR_CLUSTER_BOOT = 2

METRIC_LABELS = ["准确率", "AUC", "敏感度", "特异度", "PPV", "NPV"]

THYROPADA_NAME = "ThyroPADA"
THYROPADA_METRICS_PATH = ROOT / ".tmp" / "ai_2000_metrics_bal_gbm45.json"
THYROPADA_SCORES_PATH = ROOT / ".tmp" / "stack_four_ai_scores.csv"
AUC_BOOT_N = 2000
AUC_BOOT_SEED = 42


@dataclass
class PubRecord:
    username: str
    truth: int
    score: float
    answer: str
    years_bin: str
    title_tier: str
    hospital_tier: str
    region: str = "其他地区"
    hospital: str = ""
    question_id: int = 0
    attempt_id: int = 0


@dataclass
class StratumReport:
    name: str
    n_physicians: int = 0
    n_answers: int = 0
    auc: float | None = None
    auc_ci: tuple[float, float, float] = (float("nan"), float("nan"), float("nan"))
    accuracy: float | None = None
    accuracy_ci: tuple[float, float] = (float("nan"), float("nan"))
    sensitivity: float | None = None
    sensitivity_ci: tuple[float, float] = (float("nan"), float("nan"))
    specificity: float | None = None
    specificity_ci: tuple[float, float] = (float("nan"), float("nan"))
    uncertain_ci: tuple[float, float] = (float("nan"), float("nan"))
    ppv: float | None = None
    npv: float | None = None
    uncertain_rate: float = 0.0
    answer_dist: dict[str, float] = field(default_factory=dict)
    mean_score_benign: float | None = None
    mean_score_malignant: float | None = None
    overcall_benign: float | None = None
    undercall_malignant: float | None = None


def load_users(users_path: Path = USERS_PATH) -> dict[str, dict]:
    if not users_path.exists():
        return {}
    users = json.loads(users_path.read_text(encoding="utf-8"))
    return {u["username"]: u for u in users if u.get("username")}


def load_qualified_records(
    data_path: Path = DATA_PATH,
    users_path: Path = USERS_PATH,
    *,
    min_n: int = MIN_PHYSICIAN_N,
) -> list[PubRecord]:
    if not data_path.exists():
        raise SystemExit(f"缺少 {data_path}，先运行 python -m scripts.fetch_prod_auc_points")
    users = load_users(users_path)
    raw = merge_auc_curve_users(json.loads(data_path.read_text(encoding="utf-8")))
    records: list[PubRecord] = []
    for item in raw:
        username = item["username"]
        u = users.get(username, {})
        years = u.get("license_years")
        title = (u.get("physician_title") or "").strip()
        career = u.get("career_stage")
        hospital = (u.get("work_hospital") or "").strip()
        years_bin = classify_years_binary(years)
        title_tier = classify_title_tier(title, career, years)
        hospital_tier = classify_hospital_tier(hospital)
        region = classify_region(hospital)
        for att in item.get("attempts", []):
            attempt_id = int(att.get("attempt_id") or 0)
            for p in att.get("points") or []:
                score = float(p["score"])
                answer = SCORE_TO_ANSWER.get(score)
                if answer is None:
                    continue
                qid = p.get("question_id")
                if qid is None:
                    continue
                records.append(
                    PubRecord(
                        username=username,
                        truth=int(p["truth"]),
                        score=score,
                        answer=answer,
                        years_bin=years_bin,
                        title_tier=title_tier,
                        hospital_tier=hospital_tier,
                        region=region,
                        hospital=hospital,
                        question_id=int(qid),
                        attempt_id=attempt_id,
                    )
                )
    # 2100（重复批次）→ 按题去重，每人最多 2000 道唯一题
    before = len(records)
    records = dedupe_latest_per_question(
        records,
        username_of=lambda r: r.username,
        question_id_of=lambda r: r.question_id,
        attempt_id_of=lambda r: r.attempt_id,
    )
    if len(records) < before:
        print(f"[dedupe] pub records {before} -> {len(records)} (latest per user×question)")

    counts: dict[str, int] = defaultdict(int)
    for r in records:
        counts[r.username] += 1
    qualified = {u for u, n in counts.items() if n >= min_n}
    return [r for r in records if r.username in qualified]


def group_by(records: list[PubRecord], key: str) -> dict[str, list[PubRecord]]:
    buckets: dict[str, list[PubRecord]] = defaultdict(list)
    for r in records:
        buckets[getattr(r, key)].append(r)
    return dict(buckets)


def records_to_metric_rows(records: list[PubRecord]) -> list[AnswerMetricRow]:
    rows: list[AnswerMetricRow] = []
    for r in records:
        gt = TRUTH_TO_GT.get(r.truth)
        if gt is None:
            continue
        rows.append(AnswerMetricRow(answer_text=r.answer, ground_truth=gt))
    return rows


def summarize_stratum_with_ci(records: list[PubRecord], name: str) -> StratumReport:
    if not records:
        return StratumReport(name=name)

    metrics = summarize_attempt_metrics(records_to_metric_rows(records))
    total = len(records)
    n_uncertain = sum(1 for r in records if r.answer == "不确定")
    dist: dict[str, int] = defaultdict(int)
    for r in records:
        dist[r.answer] += 1
    benign_scores = [r.score for r in records if r.truth == 0]
    mal_scores = [r.score for r in records if r.truth == 1]
    overcall = (
        sum(1 for r in records if r.truth == 0 and r.score >= 0.7) / len(benign_scores)
        if benign_scores
        else None
    )
    undercall = (
        sum(1 for r in records if r.truth == 1 and r.score <= 0.3) / len(mal_scores)
        if mal_scores
        else None
    )

    by_user: dict[str, list[tuple[int, float]]] = defaultdict(list)
    for r in records:
        by_user[r.username].append((r.truth, r.score))
    auc_ci = bootstrap_auc_ci(by_user)

    acc_ci = wilson_ci(metrics.correct, metrics.answered) if metrics.answered else (float("nan"), float("nan"))
    unc_ci = wilson_ci(n_uncertain, total) if total else (float("nan"), float("nan"))

    true_positive = true_negative = 0
    for r in records:
        gt = TRUTH_TO_GT.get(r.truth)
        if gt is None or is_uncertain_answer(r.answer):
            continue
        truth_bin = truth_binary_for(gt)
        pred_bin = predicted_binary_for(r.answer)
        if truth_bin is None or pred_bin is None:
            continue
        if truth_bin == 1 and pred_bin == 1:
            true_positive += 1
        elif truth_bin == 0 and pred_bin == 0:
            true_negative += 1
    positive_truths = sum(1 for r in records if r.truth == 1)
    negative_truths = sum(1 for r in records if r.truth == 0)
    sens_ci = (
        wilson_ci(true_positive, positive_truths)
        if positive_truths
        else (float("nan"), float("nan"))
    )
    spec_ci = (
        wilson_ci(true_negative, negative_truths)
        if negative_truths
        else (float("nan"), float("nan"))
    )

    return StratumReport(
        name=name,
        n_answers=total,
        n_physicians=len({r.username for r in records}),
        accuracy=metrics.accuracy,
        accuracy_ci=acc_ci,
        auc=metrics.auc,
        auc_ci=auc_ci,
        sensitivity=metrics.sensitivity,
        sensitivity_ci=sens_ci,
        specificity=metrics.specificity,
        specificity_ci=spec_ci,
        ppv=metrics.ppv,
        npv=metrics.npv,
        uncertain_rate=n_uncertain / total,
        uncertain_ci=unc_ci,
        answer_dist={k: dist.get(k, 0) / total for k in ANSWER_ORDER},
        mean_score_benign=float(np.mean(benign_scores)) if benign_scores else None,
        mean_score_malignant=float(np.mean(mal_scores)) if mal_scores else None,
        overcall_benign=overcall,
        undercall_malignant=undercall,
    )


def _years_stats_for_group(usernames: set[str], users: dict[str, dict]) -> tuple[float | None, float | None]:
    years_vals = [
        u["license_years"]
        for username in usernames
        if (u := users.get(username, {})).get("license_years") is not None
    ]
    if not years_vals:
        return None, None
    return float(np.mean(years_vals)), float(np.std(years_vals, ddof=1)) if len(years_vals) > 1 else 0.0


def build_table1_cohort(records: list[PubRecord], users: dict[str, dict]) -> tuple[Path, Path]:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    csv_path = OUT_DIR / "table1_cohort.csv"
    xlsx_path = OUT_DIR / "table1_cohort.xlsx"

    dimensions = [
        ("执业年限", "years_bin", YEARS_ORDER),
        ("职称", "title_tier", TITLE_ORDER),
        ("地区", "region", REGION_ORDER),
        ("医院", "hospital_tier", HOSPITAL_ORDER),
    ]

    rows: list[dict[str, object]] = []
    for dim_name, key, order in dimensions:
        buckets = group_by(records, key)
        for group_name in order:
            group_records = buckets.get(group_name, [])
            if not group_records:
                continue
            usernames = {r.username for r in group_records}
            mean_years, sd_years = _years_stats_for_group(usernames, users)
            malignant_pct = sum(1 for r in group_records if r.truth == 1) / len(group_records) * 100
            rows.append(
                {
                    "分层维度": dim_name,
                    "组名": group_name,
                    "医师数": len(usernames),
                    "答题数": len(group_records),
                    "年限均值": mean_years,
                    "年限SD": sd_years,
                    "恶性占比%": malignant_pct,
                }
            )

    fieldnames = ["分层维度", "组名", "医师数", "答题数", "年限均值", "年限SD", "恶性占比%"]
    with csv_path.open("w", encoding="utf-8-sig", newline="") as f:
        writer = csv.DictWriter(f, fieldnames=fieldnames)
        writer.writeheader()
        writer.writerows(rows)

    wb = Workbook()
    ws = wb.active
    ws.title = "Table1"
    thin = Side(style="thin", color="CCCCCC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_fill = PatternFill("solid", fgColor="0F4D92")
    header_font = Font(bold=True, color="FFFFFF", name="Arial", size=10)
    ws.append(fieldnames)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")
    for row in rows:
        ws.append([row[k] for k in fieldnames])
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.border = border
            cell.font = Font(name="Arial", size=10)
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 14
    wb.save(xlsx_path)
    return csv_path, xlsx_path


def _stratum_report_to_row(report: StratumReport) -> list[object]:
    auc_lo, auc_point, auc_hi = report.auc_ci
    return [
        report.name,
        report.n_physicians,
        report.n_answers,
        report.accuracy,
        report.accuracy_ci[0],
        report.accuracy_ci[1],
        auc_point if report.auc is None else report.auc,
        auc_lo,
        auc_hi,
        report.sensitivity,
        report.specificity,
        report.ppv,
        report.npv,
        report.uncertain_rate,
        report.overcall_benign,
        report.undercall_malignant,
        report.mean_score_benign,
        report.mean_score_malignant,
        *[report.answer_dist.get(a, 0) for a in ANSWER_ORDER],
    ]


def build_main_metrics(records: list[PubRecord], *, out_path: Path | None = None) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = out_path or OUT_DIR / "main_metrics.xlsx"

    headers = [
        "组名",
        "医师数",
        "答题数",
        "准确率",
        "准确率CI_lo",
        "准确率CI_hi",
        "AUC",
        "AUC_CI_lo",
        "AUC_CI_hi",
        "敏感度",
        "特异度",
        "PPV",
        "NPV",
        "不确定率",
        "良性过度呼叫",
        "恶性漏判",
        "良性均分",
        "恶性均分",
        *ANSWER_ORDER,
    ]

    sheets = [
        ("执业年限", "years_bin", YEARS_ORDER),
        ("职称", "title_tier", TITLE_ORDER),
        ("地区", "region", REGION_ORDER),
        ("医院", "hospital_tier", HOSPITAL_ORDER),
    ]

    wb = Workbook()
    thin = Side(style="thin", color="CCCCCC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_fill = PatternFill("solid", fgColor="0F4D92")
    header_font = Font(bold=True, color="FFFFFF", name="Arial", size=10)

    first = True
    for sheet_name, key, order in sheets:
        ws = wb.active if first else wb.create_sheet()
        first = False
        ws.title = sheet_name[:31]
        ws.append(headers)
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")
        buckets = group_by(records, key)
        for group_name in order:
            group_records = buckets.get(group_name, [])
            if not group_records:
                continue
            report = summarize_stratum_with_ci(group_records, group_name)
            ws.append(_stratum_report_to_row(report))
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.border = border
                cell.font = Font(name="Arial", size=10)
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 12

    wb.save(path)
    return path


def build_inferential_stats(records: list[PubRecord]) -> Path:
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / "inferential_stats.json"
    stats_out = build_inferential_stats_with_effects(records)
    path.write_text(json.dumps(stats_out, ensure_ascii=False, indent=2), encoding="utf-8")
    export_pairwise_pvalues(stats_out)
    return path


def _quick_years_summary(records: list[PubRecord]) -> dict[str, dict]:
    buckets = group_by(records, "years_bin")
    out: dict[str, dict] = {}
    for name in YEARS_ORDER:
        group_records = buckets.get(name, [])
        if not group_records:
            continue
        metrics = summarize_attempt_metrics(records_to_metric_rows(group_records))
        out[name] = {
            "n_physicians": len({r.username for r in group_records}),
            "auc": metrics.auc,
            "accuracy": metrics.accuracy,
        }
    return out


def load_thyropada_case_points(path: Path = THYROPADA_SCORES_PATH) -> list[tuple[int, float]]:
    """Load ThyroPADA (truth, score) pairs keyed by Web-2000 question rows."""
    if not path.exists():
        return []
    import csv

    points: list[tuple[int, float]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            try:
                truth = int(float(row["truth"]))
                score = float(row["ai_bal_p1"])
            except (KeyError, TypeError, ValueError):
                continue
            points.append((truth, score))
    return points


def _records_to_by_user(
    records: list[PubRecord],
) -> dict[str, list[tuple[int, float]]]:
    by_user: dict[str, list[tuple[int, float]]] = defaultdict(list)
    for r in records:
        by_user[r.username].append((r.truth, r.score))
    return dict(by_user)


def _bucket_by_user_maps(
    records: list[PubRecord],
    key: str,
    order: list[str],
) -> dict[str, dict[str, list[tuple[int, float]]]]:
    buckets = group_by(records, key)
    return {
        name: _records_to_by_user(buckets[name])
        for name in order
        if buckets.get(name)
    }


def load_thyropada_metrics(path: Path = THYROPADA_METRICS_PATH) -> dict | None:
    if not path.exists():
        return None
    return json.loads(path.read_text(encoding="utf-8"))


def stratum_report_from_thyropada_metrics(payload: dict) -> StratumReport:
    """Build a StratumReport for ThyroPADA from pooled Web-2000 AI metrics JSON."""
    n = int(payload.get("n") or 0)
    auc = payload.get("auc")
    return StratumReport(
        name=THYROPADA_NAME,
        n_physicians=0,
        n_answers=n,
        auc=float(auc) if auc is not None else None,
        accuracy=float(payload["accuracy"]) if payload.get("accuracy") is not None else None,
        sensitivity=float(payload["sensitivity"]) if payload.get("sensitivity") is not None else None,
        specificity=float(payload["specificity"]) if payload.get("specificity") is not None else None,
        ppv=float(payload["ppv"]) if payload.get("ppv") is not None else None,
        npv=float(payload["npv"]) if payload.get("npv") is not None else None,
    )


def load_thyropada_scored_cases(
    path: Path = THYROPADA_SCORES_PATH,
) -> list[tuple[int, int, float]]:
    """Load Web-2000 (question_id, truth, ai_bal_p1) rows for strategy/difficulty overlays."""
    if not path.exists():
        return []
    import csv

    rows: list[tuple[int, int, float]] = []
    with path.open("r", encoding="utf-8-sig", newline="") as handle:
        reader = csv.DictReader(handle)
        for row in reader:
            try:
                qid = int(float(row["question_id"]))
                truth = int(float(row["truth"]))
                score = float(row["ai_bal_p1"])
            except (KeyError, TypeError, ValueError):
                continue
            rows.append((qid, truth, score))
    return rows


def strategy_report_from_thyropada_scores(
    cases: list[tuple[int, int, float]] | None = None,
) -> StratumReport | None:
    """Strategy metrics for ThyroPADA using the same score thresholds as physicians.

    Overcall: benign with score >= 0.7; undercall: malignant with score <= 0.3.
    Uncertain rate and five-class mix are left empty — AI has no native five-class answer.
    """
    cases = cases if cases is not None else load_thyropada_scored_cases()
    if not cases:
        return None
    benign = [score for _, truth, score in cases if truth == 0]
    malignant = [score for _, truth, score in cases if truth == 1]
    overcall = (
        sum(1 for score in benign if score >= 0.7) / len(benign) if benign else None
    )
    undercall = (
        sum(1 for score in malignant if score <= 0.3) / len(malignant) if malignant else None
    )
    return StratumReport(
        name=THYROPADA_NAME,
        n_physicians=0,
        n_answers=len(cases),
        mean_score_benign=float(np.mean(benign)) if benign else None,
        mean_score_malignant=float(np.mean(malignant)) if malignant else None,
        overcall_benign=overcall,
        undercall_malignant=undercall,
    )


def build_stratum_reports_by_dim(records: list[PubRecord]) -> dict[str, list[StratumReport]]:
    dimensions = [
        ("执业年限", "years_bin", YEARS_ORDER),
        ("职称", "title_tier", TITLE_ORDER),
        ("医院", "hospital_tier", HOSPITAL_ORDER),
        ("地区", "region", REGION_ORDER),
    ]
    result: dict[str, list[StratumReport]] = {}
    for dim_name, key, order in dimensions:
        buckets = group_by(records, key)
        result[dim_name] = [
            summarize_stratum_with_ci(buckets[group_name], group_name)
            for group_name in order
            if buckets.get(group_name)
        ]
    return result


def build_center_reports(records: list[PubRecord]) -> list[StratumReport]:
    """Pool answers by work hospital for a center-level AUC forest."""
    buckets = group_by(records, "hospital")
    reports: list[StratumReport] = []
    for hospital_name, group_records in buckets.items():
        label = (hospital_name or "").strip() or "Unspecified center"
        n_physicians = len({r.username for r in group_records})
        if n_physicians >= CENTER_MIN_PHYSICIANS_FOR_CLUSTER_BOOT:
            report = summarize_stratum_with_ci(group_records, label)
        else:
            # Single-physician centers: physician-cluster bootstrap is degenerate.
            report = summarize_stratum_with_ci(group_records, label)
            points = [(r.truth, r.score) for r in group_records]
            report.auc_ci = _bootstrap_auc_ci_points(points, seed=42)
        reports.append(report)
    reports.sort(key=lambda r: (r.auc is None, -(r.auc or 0.0), r.name))
    return reports


def _bootstrap_auc_ci_points(
    points: list[tuple[int, float]],
    *,
    n_boot: int = 2000,
    seed: int | None = None,
) -> tuple[float, float, float]:
    """Within-physician bootstrap AUC CI from (truth, score) pairs."""
    from app.services.pub_strat_stats import _points_to_auc

    if not points:
        return (float("nan"), float("nan"), float("nan"))
    point = _points_to_auc(points)
    if point is None:
        return (float("nan"), float("nan"), float("nan"))
    rng = np.random.default_rng(seed)
    arr = np.asarray(points, dtype=float)
    boot_aucs: list[float] = []
    for _ in range(n_boot):
        idx = rng.choice(len(points), size=len(points), replace=True)
        boot_pts = [(int(arr[i, 0]), float(arr[i, 1])) for i in idx]
        boot_auc = _points_to_auc(boot_pts)
        if boot_auc is not None:
            boot_aucs.append(boot_auc)
    if not boot_aucs:
        return (float("nan"), point, float("nan"))
    lo, hi = np.percentile(boot_aucs, [2.5, 97.5])
    return (float(lo), point, float(hi))


def build_physician_rows(records: list[PubRecord], users: dict[str, dict]) -> list[dict]:
    by_user: dict[str, list[PubRecord]] = defaultdict(list)
    for r in records:
        by_user[r.username].append(r)
    rows: list[dict] = []
    for username, user_records in by_user.items():
        points = [(r.truth, r.score) for r in user_records]
        auc_ci = _bootstrap_auc_ci_points(points, seed=42)
        u = users.get(username, {})
        rows.append(
            {
                "username": username,
                "name": (u.get("display_name") or username).strip() or username,
                "title_tier": user_records[0].title_tier,
                "n": len(user_records),
                "auc": auc_ci[1],
                "auc_ci": auc_ci,
            }
        )
    rows.sort(key=lambda r: r["auc"] or 0, reverse=True)
    return rows


def _write_metrics_workbook(
    path: Path,
    records: list[PubRecord],
    *,
    metric_fn,
) -> Path:
    """Shared Excel writer for main metrics and sensitivity tables."""
    headers = [
        "组名",
        "医师数",
        "答题数",
        "准确率",
        "AUC",
        "敏感度",
        "特异度",
        "PPV",
        "NPV",
        "不确定数",
        *ANSWER_ORDER,
    ]
    sheets = [
        ("执业年限", "years_bin", YEARS_ORDER),
        ("职称", "title_tier", TITLE_ORDER),
        ("地区", "region", REGION_ORDER),
        ("医院", "hospital_tier", HOSPITAL_ORDER),
    ]
    wb = Workbook()
    thin = Side(style="thin", color="CCCCCC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_fill = PatternFill("solid", fgColor="0F4D92")
    header_font = Font(bold=True, color="FFFFFF", name="Arial", size=10)

    first = True
    for sheet_name, key, order in sheets:
        ws = wb.active if first else wb.create_sheet()
        first = False
        ws.title = sheet_name[:31]
        ws.append(headers)
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
            cell.alignment = Alignment(horizontal="center")
        buckets = group_by(records, key)
        for group_name in order:
            group_records = buckets.get(group_name, [])
            if not group_records:
                continue
            metrics = metric_fn(records_to_metric_rows(group_records))
            dist: dict[str, int] = defaultdict(int)
            for r in group_records:
                dist[r.answer] += 1
            total = len(group_records)
            ws.append(
                [
                    group_name,
                    len({r.username for r in group_records}),
                    total,
                    metrics.accuracy,
                    metrics.auc,
                    metrics.sensitivity,
                    metrics.specificity,
                    metrics.ppv,
                    metrics.npv,
                    metrics.uncertain,
                    *[dist.get(a, 0) / total for a in ANSWER_ORDER],
                ]
            )
        for row in ws.iter_rows(min_row=2):
            for cell in row:
                cell.border = border
                cell.font = Font(name="Arial", size=10)
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 12
    path.parent.mkdir(parents=True, exist_ok=True)
    wb.save(path)
    return path


def build_table_s1_no_feedback(
    data_path: Path = NO_FEEDBACK_PATH,
    users_path: Path = USERS_PATH,
) -> Path:
    """Table S1: main metrics excluding feedback-flagged questions."""
    SUPP_DIR.mkdir(parents=True, exist_ok=True)
    records = load_qualified_records(data_path, users_path)
    return build_main_metrics(records, out_path=SUPP_DIR / "table_s1_no_feedback.xlsx")


def build_table_s2_binary_strict(records: list[PubRecord]) -> Path:
    """Table S2: strict binary metrics (exclude uncertain, AUC 0/1) pooled by stratum."""
    from scripts.export_physician_comparison_excels import summarize_binary_strict

    path = SUPP_DIR / "table_s2_binary_strict.xlsx"
    return _write_metrics_workbook(path, records, metric_fn=summarize_binary_strict)


def _rank_biserial(u_stat: float, n1: int, n2: int) -> float | None:
    if n1 <= 0 or n2 <= 0:
        return None
    return 1.0 - (2.0 * u_stat) / (n1 * n2)


def _epsilon_squared(h_stat: float, n: int, k: int) -> float | None:
    if n <= k:
        return None
    return (h_stat - k + 1) / (n - k)


def _inferential_to_table_rows(stats: dict) -> list[dict]:
    rows: list[dict] = []

    mwu = stats.get("years_score_mwu", {})
    if mwu:
        n1, n2 = mwu.get("n1", 0), mwu.get("n2", 0)
        rows.append(
            {
                "比较维度": "执业年限",
                "终点": "答题分数",
                "检验": "Mann-Whitney U",
                "组A": "初级(<10年)",
                "组B": "高级(≥10年)",
                "AUC_A": "",
                "AUC_B": "",
                "Δ": "",
                "统计量": mwu.get("statistic"),
                "p值": mwu.get("p"),
                "p值_校正": "",
                "效应量": mwu.get("effect_size")
                or _rank_biserial(mwu.get("statistic", 0), n1, n2),
                "效应量类型": mwu.get("effect_size_type") or "rank-biserial r",
                "n1": n1,
                "n2": n2,
            }
        )

    kw_keys = [
        ("title_score_kw", "职称"),
        ("region_score_kw", "地区"),
        ("hospital_score_kw", "医院(三甲/其他)"),
        ("hospital_score_kw_all", "医院(含其他)"),
    ]
    for key, dim_label in kw_keys:
        kw = stats.get(key, {})
        if not kw:
            continue
        k = kw.get("k", 0)
        n_total = kw.get("n_total", 0)
        rows.append(
            {
                "比较维度": dim_label,
                "终点": "答题分数",
                "检验": "Kruskal-Wallis",
                "组A": f"{k} 组",
                "组B": "",
                "AUC_A": "",
                "AUC_B": "",
                "Δ": "",
                "统计量": kw.get("statistic"),
                "p值": kw.get("p"),
                "p值_校正": "",
                "效应量": kw.get("effect_size")
                or (_epsilon_squared(kw.get("statistic", 0), n_total, k) if n_total else None),
                "效应量类型": kw.get("effect_size_type") or "epsilon-squared ε²",
                "n1": n_total,
                "n2": "",
            }
        )
        for pair in kw.get("posthoc") or []:
            test_name = "Mann-Whitney U" if pair.get("test") == "mannwhitneyu" else "Dunn (Holm)"
            rows.append(
                {
                    "比较维度": dim_label,
                    "终点": "答题分数",
                    "检验": test_name,
                    "组A": pair.get("group_a"),
                    "组B": pair.get("group_b"),
                    "AUC_A": "",
                    "AUC_B": "",
                    "Δ": "",
                    "统计量": pair.get("z"),
                    "p值": pair.get("p"),
                    "p值_校正": pair.get("p_adj"),
                    "效应量": pair.get("z"),
                    "效应量类型": "z/U",
                    "n1": "",
                    "n2": "",
                }
            )

    auc_keys = [
        ("years_auc_pairs", "执业年限"),
        ("title_auc_pairs", "职称"),
        ("region_auc_pairs", "地区"),
        ("hospital_auc_pairs", "医院(三甲/其他)"),
    ]
    for key, dim_label in auc_keys:
        block = stats.get(key, {})
        for pair in block.get("pairs") or []:
            ci = pair.get("ci") or (float("nan"), float("nan"))
            rows.append(
                {
                    "比较维度": dim_label,
                    "终点": "AUC",
                    "检验": "Cluster bootstrap ΔAUC",
                    "组A": pair.get("group_a"),
                    "组B": pair.get("group_b"),
                    "AUC_A": pair.get("auc_a"),
                    "AUC_B": pair.get("auc_b"),
                    "Δ": pair.get("delta"),
                    "CI_lo": ci[0],
                    "CI_hi": ci[1],
                    "统计量": pair.get("delta"),
                    "p值": pair.get("p"),
                    "p值_校正": pair.get("p_adj"),
                    "效应量": pair.get("delta"),
                    "效应量类型": "ΔAUC",
                    "n1": pair.get("n_physicians_a"),
                    "n2": pair.get("n_physicians_b"),
                }
            )

    trend = stats.get("title_auc_trend") or {}
    if trend:
        rows.append(
            {
                "比较维度": "职称",
                "终点": "AUC",
                "检验": "Spearman P_trend (physician AUC vs rank)",
                "组A": " → ".join(trend.get("order") or TITLE_ORDER),
                "组B": "",
                "AUC_A": "",
                "AUC_B": "",
                "Δ": "",
                "统计量": trend.get("rho"),
                "p值": trend.get("p"),
                "p值_校正": "",
                "效应量": trend.get("rho"),
                "效应量类型": "Spearman ρ",
                "n1": trend.get("n_physicians"),
                "n2": "",
            }
        )

    for dim_label, key in (
        ("执业年限", "thyropada_vs_years"),
        ("职称", "thyropada_vs_title"),
        ("地区", "thyropada_vs_region"),
        ("医院(三甲/其他)", "thyropada_vs_hospital"),
    ):
        for pair in stats.get(key) or []:
            ci = pair.get("ci") or (float("nan"), float("nan"))
            rows.append(
                {
                    "比较维度": dim_label,
                    "终点": "AUC",
                    "检验": "ThyroPADA vs stratum (bootstrap ΔAUC)",
                    "组A": THYROPADA_NAME,
                    "组B": pair.get("group"),
                    "AUC_A": pair.get("auc_fixed"),
                    "AUC_B": pair.get("auc_group"),
                    "Δ": pair.get("delta"),
                    "CI_lo": ci[0],
                    "CI_hi": ci[1],
                    "统计量": pair.get("delta"),
                    "p值": pair.get("p"),
                    "p值_校正": pair.get("p_adj"),
                    "效应量": pair.get("delta"),
                    "效应量类型": "ΔAUC (ThyroPADA − group)",
                    "n1": pair.get("n_fixed"),
                    "n2": pair.get("n_physicians"),
                }
            )
    return rows


def build_inferential_stats_with_effects(records: list[PubRecord]) -> dict:
    """Build inferential stats JSON including effect sizes and sample sizes."""
    years_buckets = group_by(records, "years_bin")
    title_buckets = group_by(records, "title_tier")
    hospital_buckets = group_by(records, "hospital_tier")
    region_buckets = group_by(records, "region")

    junior_scores = [r.score for r in years_buckets.get("初级(<10年)", [])]
    senior_scores = [r.score for r in years_buckets.get("高级(≥10年)", [])]

    title_groups = {
        name: [r.score for r in title_buckets.get(name, [])]
        for name in TITLE_ORDER
        if title_buckets.get(name)
    }
    hospital_main = {
        name: [r.score for r in hospital_buckets.get(name, [])]
        for name in HOSPITAL_MAIN_ORDER
        if hospital_buckets.get(name)
    }
    hospital_all = {
        name: [r.score for r in hospital_buckets.get(name, [])]
        for name in HOSPITAL_ORDER
        if hospital_buckets.get(name)
    }
    region_groups = {
        name: [r.score for r in region_buckets.get(name, [])]
        for name in REGION_ORDER
        if region_buckets.get(name)
    }

    def _enrich_kw(result: dict, groups: dict[str, list[float]]) -> dict:
        n_total = sum(len(v) for v in groups.values())
        result = dict(result)
        result["n_total"] = n_total
        if result.get("statistic") is not None and result.get("k"):
            result["effect_size"] = _epsilon_squared(
                result["statistic"], n_total, result["k"]
            )
            result["effect_size_type"] = "epsilon-squared"
        return result

    mwu = compare_two_groups_scores(junior_scores, senior_scores)
    if mwu.get("statistic") is not None:
        mwu = dict(mwu)
        mwu["effect_size"] = _rank_biserial(mwu["statistic"], mwu["n1"], mwu["n2"])
        mwu["effect_size_type"] = "rank-biserial"

    years_by_user = _bucket_by_user_maps(records, "years_bin", YEARS_ORDER)
    title_by_user = _bucket_by_user_maps(records, "title_tier", TITLE_ORDER)
    region_by_user = _bucket_by_user_maps(records, "region", REGION_ORDER)
    hospital_by_user = _bucket_by_user_maps(records, "hospital_tier", HOSPITAL_ORDER)

    years_auc_pairs = pairwise_auc_comparisons(
        years_by_user, n_boot=AUC_BOOT_N, seed=AUC_BOOT_SEED
    )
    title_auc_pairs = pairwise_auc_comparisons(
        title_by_user, n_boot=AUC_BOOT_N, seed=AUC_BOOT_SEED + 11
    )
    region_auc_pairs = pairwise_auc_comparisons(
        region_by_user, n_boot=AUC_BOOT_N, seed=AUC_BOOT_SEED + 23
    )
    hospital_auc_pairs = pairwise_auc_comparisons(
        hospital_by_user, n_boot=AUC_BOOT_N, seed=AUC_BOOT_SEED + 37
    )

    thy_points = load_thyropada_case_points()

    # P_trend is physician-strata only; ThyroPADA remains an external reference bar,
    # not an ordinal top rank in the Spearman trend.
    years_auc_trend = spearman_auc_trend(years_by_user, YEARS_ORDER)
    title_auc_trend = spearman_auc_trend(title_by_user, TITLE_ORDER)
    region_auc_trend = spearman_auc_trend(region_by_user, REGION_ORDER)

    def _thyropada_vs(
        by_user_maps: dict[str, dict[str, list[tuple[int, float]]]],
        *,
        seed_base: int,
    ) -> list[dict]:
        pairs: list[dict] = []
        if not thy_points:
            return pairs
        for i, (name, by_user) in enumerate(by_user_maps.items()):
            result = bootstrap_auc_vs_fixed(
                by_user,
                thy_points,
                n_boot=AUC_BOOT_N,
                seed=seed_base + i,
            )
            pairs.append({"group": name, **result})
        raw = [p.get("p", float("nan")) for p in pairs]
        finite_idx = [i for i, p in enumerate(raw) if p == p]
        if finite_idx:
            from app.services.pub_strat_stats import _holm_adjust

            holm = _holm_adjust([float(raw[i]) for i in finite_idx])
            for idx, p_adj in zip(finite_idx, holm, strict=True):
                pairs[idx]["p_adj"] = p_adj
        for pair in pairs:
            pair.setdefault("p_adj", float("nan"))
        return pairs

    return {
        "years_score_mwu": mwu,
        "title_score_kw": _enrich_kw(compare_multi_groups_scores(title_groups), title_groups),
        "region_score_kw": _enrich_kw(compare_multi_groups_scores(region_groups), region_groups),
        "hospital_score_kw": _enrich_kw(compare_multi_groups_scores(hospital_main), hospital_main),
        "hospital_score_kw_all": _enrich_kw(compare_multi_groups_scores(hospital_all), hospital_all),
        "years_auc_pairs": years_auc_pairs,
        "title_auc_pairs": title_auc_pairs,
        "region_auc_pairs": region_auc_pairs,
        "hospital_auc_pairs": hospital_auc_pairs,
        "years_auc_trend": years_auc_trend,
        "title_auc_trend": title_auc_trend,
        "region_auc_trend": region_auc_trend,
        "thyropada_vs_years": _thyropada_vs(years_by_user, seed_base=100),
        "thyropada_vs_title": _thyropada_vs(title_by_user, seed_base=200),
        "thyropada_vs_region": _thyropada_vs(region_by_user, seed_base=300),
        "thyropada_vs_hospital": _thyropada_vs(hospital_by_user, seed_base=400),
    }


def build_table_s3_tests(stats: dict) -> Path:
    """Table S3: all inferential test p-values and effect sizes."""
    SUPP_DIR.mkdir(parents=True, exist_ok=True)
    path = SUPP_DIR / "table_s3_tests.xlsx"
    rows = _inferential_to_table_rows(stats)

    fieldnames = [
        "比较维度",
        "终点",
        "检验",
        "组A",
        "组B",
        "AUC_A",
        "AUC_B",
        "Δ",
        "CI_lo",
        "CI_hi",
        "统计量",
        "p值",
        "p值_校正",
        "效应量",
        "效应量类型",
        "n1",
        "n2",
    ]
    wb = Workbook()
    ws = wb.active
    ws.title = "TableS3"
    thin = Side(style="thin", color="CCCCCC")
    border = Border(left=thin, right=thin, top=thin, bottom=thin)
    header_fill = PatternFill("solid", fgColor="0F4D92")
    header_font = Font(bold=True, color="FFFFFF", name="Arial", size=10)
    ws.append(fieldnames)
    for cell in ws[1]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal="center")
    for row in rows:
        ws.append([row.get(k, "") for k in fieldnames])
    for row in ws.iter_rows(min_row=2):
        for cell in row:
            cell.border = border
            cell.font = Font(name="Arial", size=10)
    for col in ws.columns:
        ws.column_dimensions[col[0].column_letter].width = 16
    wb.save(path)
    return path


def export_pairwise_pvalues(stats: dict) -> Path:
    """Human-facing workbook: score tests, AUC pairs, ThyroPADA contrasts."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / "pairwise_pvalues.xlsx"
    rows = _inferential_to_table_rows(stats)
    fieldnames = [
        "比较维度",
        "终点",
        "检验",
        "组A",
        "组B",
        "AUC_A",
        "AUC_B",
        "Δ",
        "CI_lo",
        "CI_hi",
        "p值",
        "p值_校正",
        "n1",
        "n2",
    ]

    wb = Workbook()
    # Sheet 1: all rows
    ws_all = wb.active
    ws_all.title = "全部检验"
    ws_all.append(fieldnames)
    for row in rows:
        ws_all.append([row.get(k, "") for k in fieldnames])

    def _write_filtered(title: str, predicate) -> None:
        ws = wb.create_sheet(title[:31])
        ws.append(fieldnames)
        for row in rows:
            if predicate(row):
                ws.append([row.get(k, "") for k in fieldnames])

    _write_filtered("分数_组间", lambda r: r.get("终点") == "答题分数")
    _write_filtered(
        "AUC_医师组间",
        lambda r: r.get("终点") == "AUC" and "ThyroPADA" not in str(r.get("检验")),
    )
    _write_filtered(
        "AUC_ThyroPADA对比",
        lambda r: r.get("终点") == "AUC" and "ThyroPADA" in str(r.get("检验")),
    )

    header_fill = PatternFill("solid", fgColor="0F4D92")
    header_font = Font(bold=True, color="FFFFFF", name="Arial", size=10)
    for ws in wb.worksheets:
        for cell in ws[1]:
            cell.fill = header_fill
            cell.font = header_font
        for col in ws.columns:
            ws.column_dimensions[col[0].column_letter].width = 16
    wb.save(path)
    return path


def build_supplementary(
    records: list[PubRecord],
    users: dict[str, dict],
    *,
    stats: dict | None = None,
) -> dict[str, str]:
    from scripts.pub_plot_figures import (
        plot_fig_s1_forest,
        plot_fig_s2_roc,
        plot_supp_cohort_a4,
        plot_supp_performance_learning_a4,
        plot_supp_strategy_a4,
    )

    SUPP_DIR.mkdir(parents=True, exist_ok=True)
    outputs: dict[str, str] = {}

    physician_rows = build_physician_rows(records, users)
    s1_stem = plot_fig_s1_forest(physician_rows)
    s2_stem = plot_fig_s2_roc(records)
    s_cohort = plot_supp_cohort_a4(records)
    s_perf_learn = plot_supp_performance_learning_a4()
    s_strategy = plot_supp_strategy_a4()

    for name, stem in (
        ("fig_s1_forest", s1_stem),
        ("fig_s2_roc", s2_stem),
        ("fig_s_cohort_overview", s_cohort),
        ("fig_s_performance_learning", s_perf_learn),
        ("fig_s_strategy", s_strategy),
    ):
        for ext in (".svg", ".pdf", ".png", ".tiff"):
            outputs[f"{name}{ext}"] = str(stem.with_suffix(ext))

    t1 = build_table_s1_no_feedback()
    t2 = build_table_s2_binary_strict(records)
    if stats is None:
        stats = build_inferential_stats_with_effects(records)
    t3 = build_table_s3_tests(stats)
    pairwise_path = export_pairwise_pvalues(stats)
    outputs["table_s1_no_feedback"] = str(t1)
    outputs["table_s2_binary_strict"] = str(t2)
    outputs["table_s3_tests"] = str(t3)
    outputs["pairwise_pvalues"] = str(pairwise_path)
    return outputs


def build_manifest(
    outputs: dict[str, str],
    summary: dict,
    *,
    limitations: list[str] | None = None,
) -> Path:
    """Write manifest.json listing all outputs with timestamps and key metrics."""
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    path = OUT_DIR / "manifest.json"
    files: list[dict] = []
    for key, file_path in sorted(outputs.items()):
        p = Path(file_path)
        entry: dict = {"key": key, "path": str(p.relative_to(ROOT)) if p.is_relative_to(ROOT) else str(p)}
        if p.exists():
            stat = p.stat()
            entry["timestamp"] = datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat()
            entry["size_bytes"] = stat.st_size
        files.append(entry)

    manifest = {
        "generated_at": datetime.now(tz=timezone.utc).isoformat(),
        "limitations": limitations or LIMITATIONS,
        "summary": summary,
        "files": files,
    }
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    outputs["manifest"] = str(path)
    stat = path.stat()
    files.append(
        {
            "key": "manifest",
            "path": str(path.relative_to(ROOT)) if path.is_relative_to(ROOT) else str(path),
            "timestamp": datetime.fromtimestamp(stat.st_mtime, tz=timezone.utc).isoformat(),
            "size_bytes": stat.st_size,
        }
    )
    manifest["files"] = files
    path.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
    return path


def build_figures(records: list[PubRecord], users: dict[str, dict]) -> dict[str, str]:
    from scripts.pub_plot_figures import (
        plot_figure1_cohort_region,
        plot_figure1_cohort_title,
        plot_figure1_cohort_years,
        plot_figure2_center_forest,
        plot_figure2_performance_region,
        plot_figure2_performance_title,
        plot_figure2_performance_years,
        plot_figure3_strategy_region,
        plot_figure3_strategy_title,
        plot_figure3_strategy_years,
    )

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    stratum_reports = build_stratum_reports_by_dim(records)
    center_reports = build_center_reports(records)
    thyropada_payload = load_thyropada_metrics()
    thyropada_report = (
        stratum_report_from_thyropada_metrics(thyropada_payload) if thyropada_payload else None
    )
    thyropada_strategy = strategy_report_from_thyropada_scores()

    stats_path = OUT_DIR / "inferential_stats.json"
    stats: dict = {}
    if stats_path.exists():
        stats = json.loads(stats_path.read_text(encoding="utf-8"))

    stems = {
        "figure1_cohort_years": plot_figure1_cohort_years(records, users),
        "figure1_cohort_title": plot_figure1_cohort_title(records, users),
        "figure1_cohort_region": plot_figure1_cohort_region(records, users),
        "figure2_performance_years": plot_figure2_performance_years(
            stratum_reports,
            thyropada=thyropada_report,
            trend_p=(stats.get("years_auc_trend") or {}).get("p"),
        ),
        "figure2_performance_title": plot_figure2_performance_title(
            stratum_reports,
            thyropada=thyropada_report,
            trend_p=(stats.get("title_auc_trend") or {}).get("p"),
        ),
        "figure2_performance_region": plot_figure2_performance_region(
            stratum_reports,
            thyropada=thyropada_report,
            trend_p=(stats.get("region_auc_trend") or {}).get("p"),
        ),
        "figure2_center_forest": plot_figure2_center_forest(
            center_reports,
            thyropada=thyropada_report,
        ),
        "figure3_strategy_years": plot_figure3_strategy_years(
            stratum_reports,
            records,
            thyropada=thyropada_strategy,
        ),
        "figure3_strategy_title": plot_figure3_strategy_title(
            stratum_reports,
            records,
            thyropada=thyropada_strategy,
        ),
        "figure3_strategy_region": plot_figure3_strategy_region(
            stratum_reports,
            records,
            thyropada=thyropada_strategy,
        ),
    }
    outputs: dict[str, str] = {}
    for name, stem in stems.items():
        for ext in (".svg", ".pdf", ".png", ".tiff"):
            outputs[f"{name}{ext}"] = str(stem.with_suffix(ext))
    return outputs


def merge_figure_pdfs(*, include_supplementary: bool) -> Path:
    from scripts.merge_pub_figures import collect_paths, merge_pdfs

    paths = collect_paths(
        with_eda_ext=True,
        with_supplementary=include_supplementary,
    )
    out_path = OUT_DIR / "figures_combined.pdf"
    merge_pdfs(paths, out_path, require_all=False)
    return out_path


def _summary_dict(records: list[PubRecord], *, with_ci: bool = False) -> dict:
    if with_ci:
        years_reports = [
            summarize_stratum_with_ci(buckets.get(k, []), k)
            for k in YEARS_ORDER
            if (buckets := group_by(records, "years_bin")).get(k)
        ]
        years = {
            r.name: {
                "n_physicians": r.n_physicians,
                "auc": r.auc,
                "auc_ci": r.auc_ci,
                "accuracy": r.accuracy,
            }
            for r in years_reports
        }
    else:
        years = _quick_years_summary(records)
    return {
        "qualified_physicians": len({r.username for r in records}),
        "total_answers": len(records),
        "years": years,
    }


def main() -> int:
    parser = argparse.ArgumentParser(description="Publication stratified analysis")
    parser.add_argument("--table1-only", action="store_true", help="Only build Table 1")
    parser.add_argument("--metrics-only", action="store_true", help="Only build main metrics + inferential stats")
    parser.add_argument("--figures-only", action="store_true", help="Only build Figure 1–3")
    parser.add_argument(
        "--supplementary-only",
        action="store_true",
        help="Only build supplementary figures and tables (S1–S3)",
    )
    parser.add_argument(
        "--all",
        action="store_true",
        default=True,
        help="Build table1 + metrics + figures + supplementary (default)",
    )
    parser.add_argument("--data-path", type=Path, default=DATA_PATH)
    parser.add_argument("--users-path", type=Path, default=USERS_PATH)
    args = parser.parse_args()

    exclusive = (
        args.table1_only
        or args.metrics_only
        or args.figures_only
        or args.supplementary_only
    )
    run_table1 = args.table1_only or (not exclusive)
    run_metrics = args.metrics_only or (not exclusive)
    run_figures = args.figures_only or (not exclusive and not args.supplementary_only)
    run_supplementary = args.supplementary_only or (not exclusive)

    records = load_qualified_records(args.data_path, args.users_path)
    users = load_users(args.users_path)
    outputs: dict[str, str] = {}
    stats: dict | None = None

    if run_table1:
        csv_path, xlsx_path = build_table1_cohort(records, users)
        outputs["table1_csv"] = str(csv_path)
        outputs["table1_xlsx"] = str(xlsx_path)

    if run_metrics:
        metrics_path = build_main_metrics(records)
        stats_path = build_inferential_stats(records)
        stats = json.loads(stats_path.read_text(encoding="utf-8"))
        outputs["main_metrics"] = str(metrics_path)
        outputs["inferential_stats"] = str(stats_path)
        outputs["pairwise_pvalues"] = str(OUT_DIR / "pairwise_pvalues.xlsx")

    if run_figures:
        figure_outputs = build_figures(records, users)
        outputs.update(figure_outputs)

    if run_supplementary:
        if stats is None:
            stats = build_inferential_stats_with_effects(records)
        supp_outputs = build_supplementary(records, users, stats=stats)
        outputs.update(supp_outputs)

    if run_figures or run_supplementary:
        combined_path = merge_figure_pdfs(include_supplementary=run_supplementary)
        outputs["figures_combined.pdf"] = str(combined_path)

    summary = _summary_dict(records, with_ci=run_metrics or run_figures or run_supplementary)
    manifest_path = build_manifest(outputs, summary)
    summary["manifest"] = str(manifest_path)
    summary["outputs"] = outputs
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
