# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""拉取生产环境「图片不清晰 / 图片有误」反馈并下载对应图片。"""

from __future__ import annotations

import csv
import io
import json
import os
import subprocess
import sys
from collections import Counter
from pathlib import Path
from urllib.parse import quote

PROJECT_ROOT = Path(__file__).resolve().parents[1]
COOKIE_FILE = PROJECT_ROOT / ".tmp" / "prod_fetch_cookies.txt"
DEFAULT_BASE = "https://thyroid-quiz-production.up.railway.app"
OUT_DIR = PROJECT_ROOT / "data" / "prod_image_feedback_errors"
REPORT_PATH = OUT_DIR / "report.json"
MANIFEST_PATH = OUT_DIR / "manifest.csv"

IMAGE_FEEDBACK_LABELS = {
    "unclear": "图片不清晰",
    "incorrect": "图片有误",
}


def _curl_base_args() -> list[str]:
    COOKIE_FILE.parent.mkdir(parents=True, exist_ok=True)
    return ["curl.exe", "-sS", "-c", str(COOKIE_FILE), "-b", str(COOKIE_FILE)]


def curl_json(method: str, url: str, body: dict | None = None) -> tuple[int, object]:
    cmd = _curl_base_args() + ["-w", "\n%{http_code}", "-X", method, url, "-H", "Accept: application/json"]
    if body is not None:
        cmd += ["-H", "Content-Type: application/json", "-d", json.dumps(body, ensure_ascii=False)]
    proc = subprocess.run(cmd, capture_output=True, timeout=120, cwd=PROJECT_ROOT)
    if proc.returncode != 0:
        err = (proc.stderr or proc.stdout or b"").decode("utf-8", errors="replace")
        raise SystemExit(f"curl 失败: {err}")
    out = (proc.stdout or b"").decode("utf-8", errors="replace")
    lines = out.splitlines()
    if not lines:
        return 0, None
    code_line = lines[-1].strip()
    try:
        status = int(code_line)
    except ValueError:
        raise SystemExit(f"curl 无法解析状态码: {proc.stdout[-200:]}") from None
    payload_text = "\n".join(lines[:-1]).strip()
    if not payload_text:
        return status, None
    try:
        return status, json.loads(payload_text)
    except json.JSONDecodeError:
        return status, payload_text


def curl_bytes(url: str) -> tuple[int, bytes]:
    out = PROJECT_ROOT / ".tmp" / "curl_dl.bin"
    cmd = _curl_base_args() + ["-w", "%{http_code}", "-o", str(out), url]
    proc = subprocess.run(cmd, capture_output=True, timeout=300, cwd=PROJECT_ROOT)
    if proc.returncode != 0:
        return 0, b""
    try:
        status = int((proc.stdout or b"").decode("ascii", errors="ignore").strip())
    except ValueError:
        status = 0
    data = out.read_bytes() if out.exists() else b""
    return status, data


def curl_text(url: str) -> tuple[int, str]:
    status, data = curl_bytes(url)
    return status, data.decode("utf-8-sig", errors="replace")


def railway_admin_creds() -> tuple[str, str]:
    try:
        raw = subprocess.check_output(
            ["railway", "variables", "--json"],
            cwd=PROJECT_ROOT,
            text=True,
            stderr=subprocess.DEVNULL,
            timeout=60,
        )
        data = json.loads(raw)
        user = data.get("INIT_ADMIN_USERNAME") or os.environ.get("INIT_ADMIN_USERNAME")
        password = data.get("INIT_ADMIN_PASSWORD") or os.environ.get("INIT_ADMIN_PASSWORD")
        if user and password:
            return user, password
    except (subprocess.CalledProcessError, FileNotFoundError, json.JSONDecodeError, subprocess.TimeoutExpired):
        pass
    cache = PROJECT_ROOT / ".tmp" / "railway_vars.json"
    if cache.exists():
        try:
            data = json.loads(cache.read_text(encoding="utf-8"))
            user = data.get("INIT_ADMIN_USERNAME") or os.environ.get("INIT_ADMIN_USERNAME")
            password = data.get("INIT_ADMIN_PASSWORD") or os.environ.get("INIT_ADMIN_PASSWORD")
            if user and password:
                return user, password
        except json.JSONDecodeError:
            pass
    user = os.environ.get("INIT_ADMIN_USERNAME", "")
    password = os.environ.get("INIT_ADMIN_PASSWORD", "")
    if not user or not password:
        raise SystemExit(
            "缺少管理员账号：请配置 railway CLI 或设置 INIT_ADMIN_USERNAME / INIT_ADMIN_PASSWORD"
        )
    return user, password


def login(base: str, username: str, password: str) -> None:
    if COOKIE_FILE.exists():
        COOKIE_FILE.unlink()
    status, payload = curl_json(
        "POST",
        f"{base}/api/auth/login",
        {"username": username, "password": password},
    )
    if status != 200:
        raise SystemExit(f"登录失败 HTTP {status}: {payload}")


def download_answers_csv(base: str) -> str:
    status, text = curl_text(f"{base}/api/admin/exports/answers.csv")
    if status != 200:
        raise SystemExit(f"导出 answers.csv 失败 HTTP {status}")
    return text


def parse_feedback_rows(csv_text: str) -> list[dict[str, str]]:
    reader = csv.DictReader(io.StringIO(csv_text))
    rows: list[dict[str, str]] = []
    for row in reader:
        fb = (row.get("image_feedback") or "").strip()
        if fb not in IMAGE_FEEDBACK_LABELS:
            continue
        rows.append(row)
    return rows


def fetch_question_image_urls(
    base: str, task_codes: set[str]
) -> dict[int, tuple[str, str]]:
    """question_id -> (task_code, storage_path relative e.g. images/ab/...)"""
    out: dict[int, tuple[str, str]] = {}
    for code in sorted(task_codes):
        status, payload = curl_json("GET", f"{base}/api/tasks/{quote(code)}/questions")
        if status != 200 or not isinstance(payload, list):
            print(f"[warn] 无法拉取题目列表 task={code} HTTP {status}", file=sys.stderr)
            continue
        for q in payload:
            qid = int(q["id"])
            url = q.get("image_url") or ""
            path = url.removeprefix("/storage/").lstrip("/")
            out[qid] = (code, path)
    return out


def safe_filename(path: str) -> str:
    return path.replace("/", "__")


def main() -> int:
    base = os.environ.get("PROD_BASE_URL", DEFAULT_BASE).rstrip("/")
    username, password = railway_admin_creds()
    print(f"[prod] base={base} admin={username}")

    login(base, username, password)
    csv_text = download_answers_csv(base)
    feedback_rows = parse_feedback_rows(csv_text)

    by_type = Counter((r.get("image_feedback") or "").strip() for r in feedback_rows)
    by_user = Counter((r.get("username") or "").strip() for r in feedback_rows)
    question_ids = {int(r["question_id"]) for r in feedback_rows if r.get("question_id")}
    task_codes = {(r.get("task_code") or "").strip() for r in feedback_rows if r.get("task_code")}

    print(
        f"[feedback] 答题记录中含反馈的行数: {len(feedback_rows)} "
        f"(不清晰={by_type.get('unclear', 0)}, 有误={by_type.get('incorrect', 0)})"
    )
    print(f"[feedback] 涉及题目数(去重): {len(question_ids)}")
    if by_user:
        top = by_user.most_common(8)
        print("[feedback] 反馈最多的账号:", ", ".join(f"{u}({n})" for u, n in top))

    q_map = fetch_question_image_urls(base, task_codes)
    missing_q = sorted(question_ids - set(q_map))
    if missing_q:
        print(f"[warn] 题库中未找到的题目 id 数量: {len(missing_q)}", file=sys.stderr)

    OUT_DIR.mkdir(parents=True, exist_ok=True)
    images_dir = OUT_DIR / "images"
    images_dir.mkdir(parents=True, exist_ok=True)

    # 每题只下载一次；记录所有反馈行到 manifest
    unique_paths: dict[int, str] = {}
    for qid in question_ids:
        if qid in q_map:
            unique_paths[qid] = q_map[qid][1]

    download_results: dict[str, dict] = {}
    for qid, rel_path in sorted(unique_paths.items(), key=lambda x: x[0]):
        url = f"{base}/storage/{rel_path}"
        status, body = curl_bytes(url)
        entry = {
            "question_id": qid,
            "image_path": rel_path,
            "url": url,
            "http_status": status,
            "bytes": len(body) if status == 200 else 0,
        }
        download_results[rel_path] = entry
        dest = images_dir / safe_filename(rel_path)
        if status == 200 and body:
            dest.write_bytes(body)
            entry["saved_as"] = str(dest.relative_to(PROJECT_ROOT))
        else:
            entry["error"] = body.decode("utf-8", errors="replace")[:500]
            print(f"[fail] qid={qid} HTTP {status} {rel_path}", file=sys.stderr)

    ok = sum(1 for e in download_results.values() if e.get("http_status") == 200)
    fail = len(download_results) - ok
    print(f"[download] 唯一图片 {len(download_results)}，成功 {ok}，失败 {fail}")

    # manifest：每行一条反馈（含医生、批次、题目）
    with MANIFEST_PATH.open("w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(
            [
                "image_feedback",
                "feedback_label",
                "username",
                "display_name",
                "task_code",
                "attempt_id",
                "question_id",
                "batch_index",
                "batch_position",
                "order_index",
                "image_path",
                "http_status",
                "saved_file",
            ]
        )
        for row in feedback_rows:
            qid = int(row["question_id"])
            rel = unique_paths.get(qid, "")
            dr = download_results.get(rel, {})
            w.writerow(
                [
                    row.get("image_feedback", ""),
                    IMAGE_FEEDBACK_LABELS.get(row.get("image_feedback", ""), ""),
                    row.get("username", ""),
                    row.get("display_name", ""),
                    row.get("task_code", ""),
                    row.get("attempt_id", ""),
                    qid,
                    row.get("batch_index", ""),
                    row.get("batch_position", ""),
                    row.get("order_index", ""),
                    rel,
                    dr.get("http_status", ""),
                    dr.get("saved_as", ""),
                ]
            )

    # attempt 维度汇总（admin attempts 里的 feedback_unclear/incorrect）
    status, attempts = curl_json("GET", f"{base}/api/admin/attempts?status=submitted")
    attempt_agg = {"feedback_unclear": 0, "feedback_incorrect": 0, "attempts_with_any": 0}
    if status == 200 and isinstance(attempts, list):
        for a in attempts:
            u = int(a.get("feedback_unclear") or 0)
            i = int(a.get("feedback_incorrect") or 0)
            attempt_agg["feedback_unclear"] += u
            attempt_agg["feedback_incorrect"] += i
            if u or i:
                attempt_agg["attempts_with_any"] += 1

    report = {
        "base_url": base,
        "answers_csv_feedback_rows": len(feedback_rows),
        "feedback_by_type": dict(by_type),
        "unique_questions_reported": len(question_ids),
        "unique_images_downloaded": len(download_results),
        "download_ok": ok,
        "download_failed": fail,
        "attempt_level_totals_submitted": attempt_agg,
        "top_reporters": by_user.most_common(20),
        "failed_downloads": [
            e for e in download_results.values() if e.get("http_status") != 200
        ],
    }
    REPORT_PATH.write_text(json.dumps(report, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"[done] 报告: {REPORT_PATH}")
    print(f"[done] 清单: {MANIFEST_PATH}")
    print(f"[done] 图片目录: {images_dir}")
    return 0 if fail == 0 else 2


if __name__ == "__main__":
    raise SystemExit(main())
