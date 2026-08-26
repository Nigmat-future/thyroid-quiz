# /// script
# requires-python = ">=3.11"
# dependencies = []
# ///
"""从生产 answers.csv + 进行中 attempt 汇总 AUC/ROC 点。"""

from __future__ import annotations

import csv
import io
import json
import os
import subprocess
import sys
from collections import defaultdict
from pathlib import Path

from app.services.reader_identity import merge_alias_attempt_map

PROJECT_ROOT = Path(__file__).resolve().parents[1]
COOKIE_FILE = PROJECT_ROOT / ".tmp" / "prod_fetch_cookies.txt"
DEFAULT_BASE = "https://thyroid-quiz-production.up.railway.app"
OUT_PATH = PROJECT_ROOT / ".tmp" / "auc_curve_points.json"
OUT_PATH_NO_FB = PROJECT_ROOT / ".tmp" / "auc_curve_points_no_feedback.json"
FEEDBACK_QIDS_PATH = PROJECT_ROOT / ".tmp" / "feedback_question_ids.json"

# 生产已按 batch 去重；不再排除 attempt（旧规则曾误删 997 唯一的第 5 批 id=32）
EXCLUDED_ATTEMPT_IDS: set[int] = set()
FEEDBACK_TYPES = {"unclear", "incorrect"}


def _curl_base() -> list[str]:
    COOKIE_FILE.parent.mkdir(parents=True, exist_ok=True)
    return ["curl.exe", "-sS", "-c", str(COOKIE_FILE), "-b", str(COOKIE_FILE)]


def curl_bytes(url: str) -> tuple[int, bytes]:
    out = PROJECT_ROOT / ".tmp" / "answers_dl.csv"
    cmd = _curl_base() + ["-w", "%{http_code}", "-o", str(out), url]
    proc = subprocess.run(cmd, capture_output=True, timeout=600, cwd=PROJECT_ROOT)
    if proc.returncode != 0:
        raise SystemExit((proc.stderr or proc.stdout or b"").decode("utf-8", errors="replace"))
    try:
        status = int((proc.stdout or b"").decode("ascii", errors="ignore").strip())
    except ValueError:
        status = 0
    return status, out.read_bytes() if out.exists() else b""


def curl_json(method: str, url: str, body: dict | None = None) -> tuple[int, object]:
    cmd = _curl_base() + ["-w", "\n%{http_code}", "-X", method, url, "-H", "Accept: application/json"]
    if body is not None:
        cmd += [
            "-H",
            "Content-Type: application/json",
            "-d",
            json.dumps(body, ensure_ascii=False),
        ]
    proc = subprocess.run(cmd, capture_output=True, timeout=120, cwd=PROJECT_ROOT)
    out = (proc.stdout or b"").decode("utf-8", errors="replace")
    lines = out.splitlines()
    status = int(lines[-1].strip())
    text = "\n".join(lines[:-1]).strip()
    return status, json.loads(text) if text else None


def _point_dict(
    *,
    question_id: int,
    truth: int,
    score: float,
    image_feedback: str = "",
) -> dict:
    return {
        "question_id": question_id,
        "truth": truth,
        "score": score,
        "image_feedback": image_feedback,
    }


def _points_from_detail(detail: dict) -> list[dict]:
    points: list[dict] = []
    for row in detail.get("rows") or []:
        if not (row.get("answer_text") or "").strip():
            continue
        tb = row.get("truth_binary")
        score = row.get("doctor_malignancy_score")
        qid = row.get("question_id")
        if tb is None or score is None or qid is None:
            continue
        points.append(
            _point_dict(
                question_id=int(qid),
                truth=int(tb),
                score=float(score),
                image_feedback=(row.get("image_feedback") or "").strip(),
            )
        )
    return points


def _flagged_question_ids(by_user_attempt: dict[str, dict[int, dict]]) -> set[int]:
    flagged: set[int] = set()
    for attempts in by_user_attempt.values():
        for att in attempts.values():
            for p in att.get("points") or []:
                fb = (p.get("image_feedback") or "").strip()
                if fb in FEEDBACK_TYPES:
                    flagged.add(int(p["question_id"]))
    return flagged


def _filter_by_questions(
    by_user_attempt: dict[str, dict[int, dict]],
    exclude_qids: set[int],
) -> dict[str, dict[int, dict]]:
    filtered: dict[str, dict[int, dict]] = defaultdict(dict)
    for uname, attempts in by_user_attempt.items():
        for aid, att in attempts.items():
            pts = [p for p in att.get("points") or [] if int(p["question_id"]) not in exclude_qids]
            if not pts:
                continue
            filtered[uname][aid] = {**att, "points": pts}
    return filtered


def _dedupe_latest_per_batch(
    by_user_attempt: dict[str, dict[int, dict]],
) -> tuple[dict[str, dict[int, dict]], int]:
    """Keep the latest attempt (max attempt_id) per user/batch when duplicates exist."""
    removed = 0
    cleaned: dict[str, dict[int, dict]] = defaultdict(dict)
    for uname, attempts in by_user_attempt.items():
        best_by_batch: dict[int, dict] = {}
        for att in attempts.values():
            batch = int(att.get("batch_index") or 0)
            prev = best_by_batch.get(batch)
            if prev is None or int(att["attempt_id"]) >= int(prev["attempt_id"]):
                if prev is not None:
                    removed += 1
                best_by_batch[batch] = att
            else:
                removed += 1
        cleaned[uname] = {int(a["attempt_id"]): a for a in best_by_batch.values()}
    return cleaned, removed


def _serialize_users(
    by_user_attempt: dict[str, dict[int, dict]],
    display_names: dict[str, str],
) -> list[dict]:
    out = []
    for uname in sorted(by_user_attempt.keys()):
        attempts = sorted(by_user_attempt[uname].values(), key=lambda x: x["attempt_id"])
        out.append(
            {
                "username": uname,
                "display_name": display_names.get(uname, uname),
                "attempts": attempts,
            }
        )
    return out


def _merge_attempt(
    by_user_attempt: dict[str, dict[int, dict]],
    display_names: dict[str, str],
    *,
    username: str,
    display_name: str | None,
    attempt_id: int,
    batch_index: int,
    status: str,
    points: list[dict],
) -> None:
    if attempt_id in EXCLUDED_ATTEMPT_IDS or not points:
        return
    display_names[username] = (display_name or username).strip() or username
    slot = by_user_attempt[username].setdefault(
        attempt_id,
        {
            "attempt_id": attempt_id,
            "batch_index": batch_index,
            "status": status,
            "points": [],
        },
    )
    slot["status"] = status
    slot["points"].extend(points)


def fetch_in_progress_points(
    base: str,
    by_user_attempt: dict[str, dict[int, dict]],
    display_names: dict[str, str],
) -> int:
    """拉取进行中 attempt 的已答题（含做完未点提交的批次）。"""
    st, attempts = curl_json("GET", f"{base}/api/admin/attempts?status=in_progress")
    if st != 200 or not isinstance(attempts, list):
        raise SystemExit(f"进行中 attempts HTTP {st}")

    added = 0
    for attempt in attempts:
        attempt_id = int(attempt["id"])
        if attempt_id in EXCLUDED_ATTEMPT_IDS:
            continue
        st, detail = curl_json("GET", f"{base}/api/admin/attempts/{attempt_id}")
        if st != 200 or not isinstance(detail, dict):
            continue
        points = _points_from_detail(detail)
        before = len(by_user_attempt.get(attempt["username"], {}).get(attempt_id, {}).get("points", []))
        _merge_attempt(
            by_user_attempt,
            display_names,
            username=attempt["username"],
            display_name=attempt.get("display_name"),
            attempt_id=attempt_id,
            batch_index=int(attempt.get("batch_index") or 0),
            status="in_progress",
            points=points,
        )
        after = len(by_user_attempt.get(attempt["username"], {}).get(attempt_id, {}).get("points", []))
        added += max(0, after - before)
    return added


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
    user = os.environ.get("INIT_ADMIN_USERNAME", "")
    password = os.environ.get("INIT_ADMIN_PASSWORD", "")
    if not user or not password:
        raise SystemExit("需要 INIT_ADMIN_USERNAME / INIT_ADMIN_PASSWORD 或 railway CLI")
    return user, password


def main() -> int:
    base = os.environ.get("PROD_BASE_URL", DEFAULT_BASE).rstrip("/")
    user, password = railway_admin_creds()
    if COOKIE_FILE.exists():
        COOKIE_FILE.unlink()

    st, _ = curl_json("POST", f"{base}/api/auth/login", {"username": user, "password": password})
    if st != 200:
        raise SystemExit(f"登录失败 HTTP {st}")

    st, body = curl_bytes(f"{base}/api/admin/exports/answers.csv")
    if st != 200:
        raise SystemExit(f"answers.csv HTTP {st}")

    text = body.decode("utf-8-sig", errors="replace")
    reader = csv.DictReader(io.StringIO(text))

    by_user_attempt: dict[str, dict[int, dict]] = defaultdict(dict)
    display_names: dict[str, str] = {}

    for row in reader:
        if not (row.get("answer_text") or "").strip():
            continue
        tb = row.get("truth_binary")
        score = row.get("doctor_malignancy_score")
        if tb not in ("0", "1") or not score:
            continue
        uname = row["username"]
        aid = int(row["attempt_id"])
        if aid in EXCLUDED_ATTEMPT_IDS:
            continue
        qid = row.get("question_id")
        if not qid:
            continue
        _merge_attempt(
            by_user_attempt,
            display_names,
            username=uname,
            display_name=row.get("display_name"),
            attempt_id=aid,
            batch_index=int(row.get("batch_index") or 0),
            status="submitted",
            points=[
                _point_dict(
                    question_id=int(qid),
                    truth=int(tb),
                    score=float(score),
                    image_feedback=(row.get("image_feedback") or "").strip(),
                )
            ],
        )

    submitted_pts = sum(len(a["points"]) for u in by_user_attempt.values() for a in u.values())
    in_progress_added = fetch_in_progress_points(base, by_user_attempt, display_names)

    alias_merged = merge_alias_attempt_map(by_user_attempt, display_names)
    if alias_merged:
        print(f"[merge] folded {alias_merged} Jiujiang alias account(s) into one reader")

    by_user_attempt, deduped_attempts = _dedupe_latest_per_batch(by_user_attempt)
    if deduped_attempts:
        print(
            f"[dedupe] dropped {deduped_attempts} earlier duplicate attempt(s); "
            "kept latest per user/batch"
        )

    out = _serialize_users(by_user_attempt, display_names)
    OUT_PATH.write_text(json.dumps(out, ensure_ascii=False, indent=2), encoding="utf-8")
    total_pts = sum(len(a["points"]) for u in out for a in u["attempts"])

    flagged = _flagged_question_ids(by_user_attempt)
    FEEDBACK_QIDS_PATH.write_text(
        json.dumps(sorted(flagged), ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    filtered_attempts = _filter_by_questions(by_user_attempt, flagged)
    out_no_fb = _serialize_users(filtered_attempts, display_names)
    OUT_PATH_NO_FB.write_text(json.dumps(out_no_fb, ensure_ascii=False, indent=2), encoding="utf-8")
    no_fb_pts = sum(len(a["points"]) for u in out_no_fb for a in u["attempts"])

    print(
        f"[ok] users={len(out)} points={total_pts} "
        f"(submitted={submitted_pts}, in_progress_added={in_progress_added}) -> {OUT_PATH}"
    )
    print(
        f"[ok] exclude_feedback_questions={len(flagged)} "
        f"points={no_fb_pts} -> {OUT_PATH_NO_FB}"
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())