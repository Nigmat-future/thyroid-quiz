# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""计算排除图片反馈（不清晰/有误）前后的 AUC。"""

from __future__ import annotations

import csv
import io
import json
import os
import subprocess
from collections import Counter, defaultdict
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
COOKIE_FILE = PROJECT_ROOT / ".tmp" / "prod_fetch_cookies.txt"
DEFAULT_BASE = "https://thyroid-quiz-production.up.railway.app"
# 生产已按 batch 去重；不再排除 attempt（旧规则曾误删 997 唯一的第 5 批 id=32）
EXCLUDED_ATTEMPT_IDS: set[int] = set()
FEEDBACK_TYPES = {"unclear", "incorrect"}


def _curl_base() -> list[str]:
    COOKIE_FILE.parent.mkdir(parents=True, exist_ok=True)
    return ["curl.exe", "-sS", "-c", str(COOKIE_FILE), "-b", str(COOKIE_FILE)]


def curl_json(method: str, url: str, body: dict | None = None) -> tuple[int, object]:
    cmd = _curl_base() + ["-w", "\n%{http_code}", "-X", method, url, "-H", "Accept: application/json"]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "-d", json.dumps(body, ensure_ascii=False)]
    proc = subprocess.run(cmd, capture_output=True, timeout=120, cwd=PROJECT_ROOT)
    out = (proc.stdout or b"").decode("utf-8", errors="replace")
    lines = out.splitlines()
    status = int(lines[-1].strip())
    text = "\n".join(lines[:-1]).strip()
    return status, json.loads(text) if text else None


def curl_bytes(url: str) -> tuple[int, bytes]:
    out = PROJECT_ROOT / ".tmp" / "answers_dl.csv"
    cmd = _curl_base() + ["-w", "%{http_code}", "-o", str(out), url]
    proc = subprocess.run(cmd, capture_output=True, timeout=600, cwd=PROJECT_ROOT)
    status = int((proc.stdout or b"").decode("ascii", errors="ignore").strip() or "0")
    return status, out.read_bytes() if out.exists() else b""


def railway_admin_creds() -> tuple[str, str]:
    raw = subprocess.check_output(
        ["railway", "variables", "--json"],
        cwd=PROJECT_ROOT,
        text=True,
        stderr=subprocess.DEVNULL,
        timeout=60,
    )
    data = json.loads(raw)
    return data["INIT_ADMIN_USERNAME"], data["INIT_ADMIN_PASSWORD"]


def calculate_auc(points: list[tuple[int, float]]) -> float | None:
    positives = [s for t, s in points if t == 1]
    negatives = [s for t, s in points if t == 0]
    if not positives or not negatives:
        return None
    wins = 0.0
    for p in positives:
        for n in negatives:
            if p > n:
                wins += 1.0
            elif p == n:
                wins += 0.5
    return wins / (len(positives) * len(negatives))


def point_from_row(row: dict) -> tuple[int, float] | None:
    tb = row.get("truth_binary")
    score = row.get("doctor_malignancy_score")
    if tb not in ("0", "1") or not score:
        return None
    return int(tb), float(score)


def load_submitted_rows() -> list[dict]:
    path = PROJECT_ROOT / ".tmp" / "answers_dl.csv"
    text = path.read_text(encoding="utf-8-sig", errors="replace")
    rows = []
    for row in csv.DictReader(io.StringIO(text)):
        if not (row.get("answer_text") or "").strip():
            continue
        if int(row.get("attempt_id") or 0) in EXCLUDED_ATTEMPT_IDS:
            continue
        rows.append(row)
    return rows


def load_in_progress_rows(base: str) -> list[dict]:
    st, attempts = curl_json("GET", f"{base}/api/admin/attempts?status=in_progress")
    if st != 200 or not isinstance(attempts, list):
        return []
    out: list[dict] = []
    for att in attempts:
        aid = int(att["id"])
        if aid in EXCLUDED_ATTEMPT_IDS:
            continue
        st, detail = curl_json("GET", f"{base}/api/admin/attempts/{aid}")
        if st != 200 or not isinstance(detail, dict):
            continue
        user = detail.get("user") or {}
        for r in detail.get("rows") or []:
            if not (r.get("answer_text") or "").strip():
                continue
            tb = r.get("truth_binary")
            score = r.get("doctor_malignancy_score")
            if tb is None or score is None:
                continue
            out.append(
                {
                    "attempt_id": str(aid),
                    "username": user.get("username") or att.get("username") or "",
                    "display_name": user.get("display_name") or att.get("display_name") or "",
                    "question_id": str(r.get("question_id") or ""),
                    "truth_binary": str(tb),
                    "doctor_malignancy_score": str(score),
                    "image_feedback": (r.get("image_feedback") or "").strip(),
                    "status": "in_progress",
                }
            )
    return out


def normalize_submitted(rows: list[dict]) -> list[dict]:
    for row in rows:
        row["status"] = "submitted"
        row["image_feedback"] = (row.get("image_feedback") or "").strip()
    return rows


def summarize(
    rows: list[dict],
    *,
    exclude_question_ids: set[str] | None = None,
    exclude_feedback_rows: bool = False,
) -> dict:
    points: list[tuple[int, float]] = []
    feedback_rows = 0
    excluded = 0
    by_feedback = Counter()
    for row in rows:
        fb = row.get("image_feedback") or ""
        if fb in FEEDBACK_TYPES:
            by_feedback[fb] += 1
            feedback_rows += 1
            if exclude_feedback_rows:
                excluded += 1
                continue
        qid = row.get("question_id") or ""
        if exclude_question_ids and qid in exclude_question_ids:
            excluded += 1
            continue
        pt = point_from_row(row)
        if pt is None:
            continue
        points.append(pt)
    auc = calculate_auc(points)
    pos = sum(1 for t, _ in points if t == 1)
    neg = sum(1 for t, _ in points if t == 0)
    return {
        "n": len(points),
        "pos": pos,
        "neg": neg,
        "auc": auc,
        "feedback_rows": feedback_rows,
        "excluded": excluded,
        "by_feedback": dict(by_feedback),
    }


def per_doctor_auc(rows: list[dict], exclude_question_ids: set[str]) -> list[tuple[str, float | None, int, int]]:
    by_user: dict[str, list[tuple[int, float]]] = defaultdict(list)
    names: dict[str, str] = {}
    for row in rows:
        qid = row.get("question_id") or ""
        if qid in exclude_question_ids:
            continue
        pt = point_from_row(row)
        if pt is None:
            continue
        uname = row.get("username") or ""
        by_user[uname].append(pt)
        names[uname] = (row.get("display_name") or uname).strip() or uname
    out = []
    for uname, pts in by_user.items():
        if len(pts) < 50:
            continue
        out.append((names.get(uname, uname), calculate_auc(pts), len(pts), sum(1 for t, _ in pts if t == 1)))
    out.sort(key=lambda x: (-(x[1] or -1), -x[2]))
    return out


def main() -> int:
    base = os.environ.get("PROD_BASE_URL", DEFAULT_BASE).rstrip("/")
    user, password = railway_admin_creds()
    if COOKIE_FILE.exists():
        COOKIE_FILE.unlink()
    st, _ = curl_json("POST", f"{base}/api/auth/login", {"username": user, "password": password})
    if st != 200:
        raise SystemExit(f"登录失败 HTTP {st}")

    st, _ = curl_bytes(f"{base}/api/admin/exports/answers.csv")
    if st != 200:
        raise SystemExit(f"answers.csv HTTP {st}")

    submitted = normalize_submitted(load_submitted_rows())
    in_progress = load_in_progress_rows(base)
    all_rows = submitted + in_progress

    flagged_question_ids = {
        row["question_id"]
        for row in all_rows
        if (row.get("image_feedback") or "") in FEEDBACK_TYPES and row.get("question_id")
    }
    feedback_answer_rows = [r for r in all_rows if (r.get("image_feedback") or "") in FEEDBACK_TYPES]

    baseline = summarize(all_rows)
    exclude_rows_only = summarize(all_rows, exclude_feedback_rows=True)
    exclude_questions = summarize(all_rows, exclude_question_ids=flagged_question_ids)

    print("=== 图片反馈概况 ===")
    print(f"总答题点: {baseline['n']} (已提交 {len(submitted)} + 进行中 {len(in_progress)})")
    print(
        f"含反馈的答题记录: {len(feedback_answer_rows)} "
        f"(不清晰 {baseline['by_feedback'].get('unclear', 0)}, "
        f"有误 {baseline['by_feedback'].get('incorrect', 0)})"
    )
    print(f"被反馈涉及的去重题目数: {len(flagged_question_ids)}")

    print("\n=== 全体 pooled AUC ===")
    print(f"原始（含反馈题）: AUC={baseline['auc']:.4f}  n={baseline['n']}  (恶性 {baseline['pos']}, 良性 {baseline['neg']})")
    print(
        f"仅去掉「该医生打了反馈」的答题行: AUC={exclude_rows_only['auc']:.4f}  "
        f"n={exclude_rows_only['n']}  (去掉 {exclude_rows_only['excluded']} 条)"
    )
    print(
        f"去掉「任一医生反馈过」的题目（推荐）: AUC={exclude_questions['auc']:.4f}  "
        f"n={exclude_questions['n']}  (去掉 {exclude_questions['excluded']} 条, "
        f"涉及 {len(flagged_question_ids)} 题)"
    )

    doctors = per_doctor_auc(all_rows, flagged_question_ids)
    print("\n=== 去反馈题后各医生 AUC（≥50题, top 5 / bottom 3）===")
    for name, auc, n, _ in doctors[:5]:
        print(f"  {name}: {auc:.3f} (n={n})")
    print("  ...")
    for name, auc, n, _ in doctors[-3:]:
        print(f"  {name}: {auc:.3f} (n={n})")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
