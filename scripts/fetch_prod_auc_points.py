"""Fetch production answers/users and compute offline AUC curve snapshots.

Environment:
    PROD_BASE_URL          Production app URL (default: thyroid-quiz Railway domain)
    INIT_ADMIN_USERNAME    Admin login username
    INIT_ADMIN_PASSWORD    Admin login password
    PROD_TMP_DIR           Output directory (default: .tmp)
"""

from __future__ import annotations

import csv
import io
import json
import os
import sys
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass
from http.cookiejar import MozillaCookieJar
from pathlib import Path

from app.services.attempt_metrics import AucPoint, calculate_auc

PROJECT_ROOT = Path(__file__).resolve().parents[1]
DEFAULT_BASE_URL = "https://thyroid-quiz-production.up.railway.app"
DEFAULT_TMP_DIR = PROJECT_ROOT / ".tmp"


@dataclass(frozen=True, slots=True)
class AnswerRow:
    question_id: int
    order_index: int
    batch_index: int
    batch_position: int
    truth_binary: int | None
    doctor_malignancy_score: float | None
    image_feedback: str
    submitted_at: str
    username: str


def _env(name: str, default: str = "") -> str:
    return os.environ.get(name, default).strip()


def _sort_key(row: AnswerRow) -> tuple:
    return (
        row.submitted_at,
        row.username,
        row.batch_index,
        row.batch_position,
        row.order_index,
        row.question_id,
    )


def _parse_int(value: str) -> int | None:
    value = (value or "").strip()
    if not value:
        return None
    return int(value)


def _parse_float(value: str) -> float | None:
    value = (value or "").strip()
    if not value:
        return None
    return float(value)


def _load_answer_rows(csv_path: Path) -> list[AnswerRow]:
    text = csv_path.read_text(encoding="utf-8-sig")
    reader = csv.DictReader(io.StringIO(text))
    rows: list[AnswerRow] = []
    for raw in reader:
        rows.append(
            AnswerRow(
                question_id=int(raw["question_id"]),
                order_index=int(raw.get("order_index") or 0),
                batch_index=int(raw.get("batch_index") or 0),
                batch_position=int(raw.get("batch_position") or 0),
                truth_binary=_parse_int(raw.get("truth_binary", "")),
                doctor_malignancy_score=_parse_float(raw.get("doctor_malignancy_score", "")),
                image_feedback=(raw.get("image_feedback") or "").strip(),
                submitted_at=(raw.get("submitted_at") or "").strip(),
                username=(raw.get("username") or "").strip(),
            )
        )
    rows.sort(key=_sort_key)
    return rows


def _build_auc_curve(rows: list[AnswerRow], *, exclude_feedback: bool) -> list[dict]:
    usable: list[tuple[int, float]] = []
    curve: list[dict] = []
    for index, row in enumerate(rows, start=1):
        if exclude_feedback and row.image_feedback:
            curve.append(
                {
                    "questionNumber": index,
                    "auc": calculate_auc_from_pairs(usable),
                    "positives": sum(1 for truth, _ in usable if truth == 1),
                    "negatives": sum(1 for truth, _ in usable if truth == 0),
                }
            )
            continue

        if row.truth_binary is not None and row.doctor_malignancy_score is not None:
            usable.append((row.truth_binary, row.doctor_malignancy_score))

        curve.append(
            {
                "questionNumber": index,
                "auc": calculate_auc_from_pairs(usable),
                "positives": sum(1 for truth, _ in usable if truth == 1),
                "negatives": sum(1 for truth, _ in usable if truth == 0),
            }
        )
    return curve


def calculate_auc_from_pairs(pairs: list[tuple[int, float]]) -> float | None:
    points = [
        AucPoint(truth_binary=truth, malignancy_score=score)
        for truth, score in pairs
    ]
    return calculate_auc(points)


def _feedback_question_ids(rows: list[AnswerRow]) -> dict[str, list[int]]:
    unclear: set[int] = set()
    incorrect: set[int] = set()
    for row in rows:
        if row.image_feedback == "unclear":
            unclear.add(row.question_id)
        elif row.image_feedback == "incorrect":
            incorrect.add(row.question_id)
    return {
        "unclear": sorted(unclear),
        "incorrect": sorted(incorrect),
    }


def _normalize_users(payload: object) -> list[dict]:
    if isinstance(payload, dict):
        for key in ("users", "data", "items"):
            if key in payload and isinstance(payload[key], list):
                payload = payload[key]
                break
        else:
            raise ValueError("users API response is wrapped but no known list key was found")

    if not isinstance(payload, list):
        raise ValueError("users API response must be a JSON array")

    normalized: list[dict] = []
    for item in payload:
        if not isinstance(item, dict):
            continue
        user = dict(item)
        if "title" not in user and "physician_title" in user:
            user["title"] = user["physician_title"]
        normalized.append(user)
    return normalized


class ProdClient:
    def __init__(self, base_url: str, cookie_jar_path: Path) -> None:
        self.base_url = base_url.rstrip("/")
        self.cookie_jar = MozillaCookieJar(str(cookie_jar_path))
        if cookie_jar_path.exists():
            self.cookie_jar.load(ignore_discard=True, ignore_expires=True)

    def _open(self, url: str, *, method: str = "GET", data: bytes | None = None) -> bytes:
        request = urllib.request.Request(url, data=data, method=method)
        if data is not None:
            request.add_header("Content-Type", "application/json")
        opener = urllib.request.build_opener(urllib.request.HTTPCookieProcessor(self.cookie_jar))
        with opener.open(request, timeout=120) as response:
            return response.read()

    def login(self, username: str, password: str) -> None:
        payload = json.dumps({"username": username, "password": password}).encode("utf-8")
        url = f"{self.base_url}/api/auth/login"
        try:
            self._open(url, method="POST", data=payload)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"login failed ({exc.code}): {detail}") from exc
        self.cookie_jar.save(ignore_discard=True, ignore_expires=True)

    def download_bytes(self, path: str) -> bytes:
        url = f"{self.base_url}{path}"
        try:
            return self._open(url)
        except urllib.error.HTTPError as exc:
            detail = exc.read().decode("utf-8", errors="replace")
            raise RuntimeError(f"GET {path} failed ({exc.code}): {detail}") from exc

    def download_json(self, path: str) -> object:
        return json.loads(self.download_bytes(path).decode("utf-8"))


def main() -> int:
    base_url = _env("PROD_BASE_URL", DEFAULT_BASE_URL)
    username = _env("INIT_ADMIN_USERNAME")
    password = _env("INIT_ADMIN_PASSWORD")
    tmp_dir = Path(_env("PROD_TMP_DIR", str(DEFAULT_TMP_DIR)))
    tmp_dir.mkdir(parents=True, exist_ok=True)

    if not username or not password:
        print(
            "[fetch_prod_auc_points] INIT_ADMIN_USERNAME / INIT_ADMIN_PASSWORD are required.",
            file=sys.stderr,
        )
        return 1

    cookie_path = tmp_dir / "prod_fetch_cookies.txt"
    client = ProdClient(base_url, cookie_path)
    print(f"[fetch_prod_auc_points] logging into {base_url} as {username}")
    client.login(username, password)

    answers_csv_path = tmp_dir / "answers_dl.csv"
    answers_bytes = client.download_bytes("/api/admin/exports/answers.csv")
    answers_csv_path.write_bytes(answers_bytes)
    print(f"[fetch_prod_auc_points] wrote {answers_csv_path} ({len(answers_bytes)} bytes)")

    users_path = tmp_dir / "prod_users.json"
    users = _normalize_users(client.download_json("/api/admin/users"))
    users_path.write_text(
        json.dumps(users, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    print(f"[fetch_prod_auc_points] wrote {users_path} ({len(users)} users)")

    rows = _load_answer_rows(answers_csv_path)
    auc_curve = _build_auc_curve(rows, exclude_feedback=False)
    auc_curve_no_feedback = _build_auc_curve(rows, exclude_feedback=True)
    feedback_ids = _feedback_question_ids(rows)

    (tmp_dir / "auc_curve_points.json").write_text(
        json.dumps(auc_curve, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (tmp_dir / "auc_curve_points_no_feedback.json").write_text(
        json.dumps(auc_curve_no_feedback, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    (tmp_dir / "feedback_question_ids.json").write_text(
        json.dumps(feedback_ids, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )

    print(
        "[fetch_prod_auc_points] "
        f"answers={len(rows)} curve_points={len(auc_curve)} "
        f"feedback_unclear={len(feedback_ids['unclear'])} "
        f"feedback_incorrect={len(feedback_ids['incorrect'])}"
    )
    return 0


if __name__ == "__main__":
    sys.exit(main())
