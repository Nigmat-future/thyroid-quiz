"""Replace/seed the teaching site with the curated W1000 dataset (1,000 images + matched AI).

Usage:
    $env:SITE_PROFILE = "teaching"
    $env:DATABASE_URL = "sqlite:///./data/teach.db"
    $env:STORAGE_DIR = "F:/甲状腺Web/storage"
    uv run python -m scripts.seed_w1000_teach --replace-all
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.models import (
    AiSuggestion,
    Answer,
    Attempt,
    AttemptSubmitEvent,
    Question,
    Task,
)
from app.schemas_teach import AiSuggestionImport
from app.services.fna import (
    ANSWER_CERTAIN_BENIGN,
    ANSWER_CERTAIN_MALIGNANT,
    FNA_ANSWER_OPTIONS,
    build_source_note,
)
from scripts.seed_teach_site import (
    DEFAULT_AI_JSON,
    DEFAULT_BATCH_SIZE,
    MAIN_REPO,
    _guard_teaching_environment,
    ensure_local_admin,
)

DEFAULT_W1000_DIR = MAIN_REPO / "W1000-figure1.0"
TASK_W1000_CODE = "fna_w1000_teach"
TASK_W1000_NAME = "甲状腺 FNA 读片教学"
IMAGE_EXTENSIONS = frozenset({".jpg", ".jpeg", ".png", ".webp"})


@dataclass(frozen=True)
class W1000Row:
    src_path: Path
    center: str
    source_file_path: str
    ground_truth: str
    sha256: str
    seq: int
    order_index: int
    batch_index: int
    batch_position: int


def _interleave_stratified(
    benign: list[tuple[int, Path, dict[str, str], str]],
    malignant: list[tuple[int, Path, dict[str, str], str]],
) -> list[tuple[int, Path, dict[str, str], str]]:
    """Interleave benign & malignant items evenly so every batch shares ~35% malignancy."""
    total = len(benign) + len(malignant)
    if total == 0:
        return []
    n_mal = len(malignant)
    ben_idx = 0
    mal_idx = 0
    ordered: list[tuple[int, Path, dict[str, str], str]] = []
    for k in range(total):
        target_mal = round(((k + 1) * n_mal) / total)
        if mal_idx < target_mal and mal_idx < n_mal:
            ordered.append(malignant[mal_idx])
            mal_idx += 1
        elif ben_idx < len(benign):
            ordered.append(benign[ben_idx])
            ben_idx += 1
        else:
            ordered.append(malignant[mal_idx])
            mal_idx += 1
    return ordered


def _expected_truth_from_parent(path: Path) -> str | None:
    parent_name = path.parent.name.lower()
    if "benign" in parent_name or "良性" in parent_name:
        return ANSWER_CERTAIN_BENIGN
    if "malignant" in parent_name or "恶性" in parent_name:
        return ANSWER_CERTAIN_MALIGNANT
    return None


def load_w1000_rows(
    w1000_dir: Path,
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> list[W1000Row]:
    """Scan W1000 folder images, verify against manifest.csv, and shard into balanced batches."""
    manifest_path = w1000_dir / "manifest.csv"
    if not manifest_path.exists():
        raise FileNotFoundError(f"找不到 W1000 清单文件：{manifest_path}")

    with manifest_path.open("r", encoding="utf-8-sig", newline="") as f:
        manifest_by_name = {
            Path(raw["file"]).name: {k: v.strip() for k, v in raw.items()}
            for raw in csv.DictReader(f)
            if raw.get("file")
        }

    image_files = sorted(
        p
        for p in w1000_dir.rglob("*")
        if p.is_file() and p.suffix.lower() in IMAGE_EXTENSIONS
    )
    if not image_files:
        raise RuntimeError(f"W1000 目录中未找到图片文件：{w1000_dir}")

    benign: list[tuple[int, Path, dict[str, str], str]] = []
    malignant: list[tuple[int, Path, dict[str, str], str]] = []

    for img_path in image_files:
        row = manifest_by_name.get(img_path.name)
        if row is None:
            raise ValueError(f"图片未在 manifest.csv 中找到匹配记录：{img_path}")
        actual_sha = hashlib.sha256(img_path.read_bytes()).hexdigest()
        expected_sha = row.get("sha256", "")
        if expected_sha and actual_sha != expected_sha:
            raise ValueError(
                f"SHA256 不一致 ({img_path.name}): disk={actual_sha}, manifest={expected_sha}"
            )
        ground_truth = row["ground_truth"]
        folder_truth = _expected_truth_from_parent(img_path)
        if folder_truth is not None and folder_truth != ground_truth:
            raise ValueError(
                f"目录标签与 manifest 不一致 ({img_path}): folder={folder_truth}, gt={ground_truth}"
            )
        item = (int(row["seq"]), img_path, row, actual_sha)
        if ground_truth == ANSWER_CERTAIN_MALIGNANT:
            malignant.append(item)
        else:
            benign.append(item)

    benign.sort(key=lambda x: x[0])
    malignant.sort(key=lambda x: x[0])
    combined = _interleave_stratified(benign, malignant)

    out: list[W1000Row] = []
    for idx, (seq, img_path, row, sha256) in enumerate(combined):
        out.append(
            W1000Row(
                src_path=img_path,
                center=row["center"],
                source_file_path=row["source_file_path"].replace("\\", "/"),
                ground_truth=row["ground_truth"],
                sha256=sha256,
                seq=seq,
                order_index=idx,
                batch_index=idx // batch_size,
                batch_position=idx % batch_size,
            )
        )
    return out


def _ai_lookup_from_db(db: Session) -> dict[str, dict[str, Any]]:
    rows = db.execute(
        select(
            Question.image_sha256,
            AiSuggestion.suggested_label,
            AiSuggestion.confidence_level,
            AiSuggestion.probabilities_json,
            AiSuggestion.features_json,
            AiSuggestion.rationale,
            AiSuggestion.source_kind,
            AiSuggestion.model_name,
            AiSuggestion.prompt_version,
        )
        .join(Question, Question.id == AiSuggestion.question_id)
        .where(Question.is_deleted == 0)
    ).all()
    lookup: dict[str, dict[str, Any]] = {}
    for row in rows:
        sha = str(row.image_sha256)
        lookup.setdefault(
            sha,
            {
                "suggested_label": row.suggested_label,
                "confidence_level": row.confidence_level or "",
                "probabilities_json": row.probabilities_json,
                "features_json": row.features_json or "[]",
                "rationale": row.rationale or "",
                "source_kind": row.source_kind or "llm",
                "model_name": row.model_name or "",
                "prompt_version": row.prompt_version or "",
            },
        )
    return lookup


def _ai_lookup_from_json(ai_json_path: Path) -> dict[str, dict[str, Any]]:
    payload = AiSuggestionImport.model_validate(json.loads(ai_json_path.read_text(encoding="utf-8")))
    lookup: dict[str, dict[str, Any]] = {}
    for item in payload.items:
        if not item.image_sha256:
            continue
        lookup[item.image_sha256] = {
            "suggested_label": item.suggested_label,
            "confidence_level": item.confidence_level,
            "probabilities_json": (
                json.dumps(item.probabilities, ensure_ascii=False) if item.probabilities else None
            ),
            "features_json": json.dumps(item.features, ensure_ascii=False),
            "rationale": item.rationale.strip(),
            "source_kind": payload.source_kind,
            "model_name": payload.model_name,
            "prompt_version": payload.prompt_version,
        }
    return lookup


def ensure_w1000_image_stored(src_path: Path, sha256: str) -> str:
    """Ensure image file exists inside settings.storage_images_dir and return relative path."""
    ext = src_path.suffix.lower() or ".jpg"
    dest_dir = settings.storage_images_dir / sha256[:2]
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{sha256}{ext}"
    if not dest.exists() or dest.stat().st_size != src_path.stat().st_size:
        shutil.copy2(src_path, dest)
    return dest.relative_to(settings.storage_dir).as_posix()


def seed_w1000_teaching_site(
    *,
    w1000_dir: Path = DEFAULT_W1000_DIR,
    ai_json_path: Path | None = DEFAULT_AI_JSON,
    batch_size: int = DEFAULT_BATCH_SIZE,
    replace_all_tasks: bool = True,
) -> dict[str, object]:
    """Replace teaching site tasks with W1000 (1,000 questions + 1,000 matched AI suggestions)."""
    _guard_teaching_environment()
    settings.storage_images_dir.mkdir(parents=True, exist_ok=True)

    rows = load_w1000_rows(w1000_dir, batch_size=batch_size)
    with SessionLocal() as db:
        ai_lookup = _ai_lookup_from_db(db)
        if ai_json_path is not None and ai_json_path.exists():
            for sha, rec in _ai_lookup_from_json(ai_json_path).items():
                ai_lookup.setdefault(sha, rec)

        missing = [r.sha256 for r in rows if r.sha256 not in ai_lookup]
        if missing:
            raise RuntimeError(
                f"共有 {len(missing)} 张图片缺少对应的 AI 解析，示例：{missing[:5]}"
            )

        admin = ensure_local_admin(db)
        if replace_all_tasks:
            db.execute(delete(AiSuggestion))
            db.execute(delete(Answer))
            db.execute(delete(AttemptSubmitEvent))
            db.execute(delete(Attempt))
            db.execute(delete(Question))
            db.execute(delete(Task))
            db.flush()
        else:
            existing_task = db.scalar(select(Task).where(Task.code == TASK_W1000_CODE))
            if existing_task is not None:
                raise RuntimeError(f"任务 {TASK_W1000_CODE!r} 已存在；请使用 --replace-all")

        benign_count = sum(1 for r in rows if r.ground_truth == ANSWER_CERTAIN_BENIGN)
        malignant_count = sum(1 for r in rows if r.ground_truth == ANSWER_CERTAIN_MALIGNANT)
        n_batches = (len(rows) + batch_size - 1) // batch_size

        task = Task(
            code=TASK_W1000_CODE,
            name=TASK_W1000_NAME,
            description=None,
            answer_options=FNA_ANSWER_OPTIONS,
            randomize_options=0,
            is_published=1,
            created_by=admin.id,
        )
        db.add(task)
        db.flush()

        stored_cache: dict[str, str] = {}
        inserted: list[tuple[Question, dict[str, Any]]] = []
        for row in rows:
            rel_path = stored_cache.get(row.sha256)
            if rel_path is None:
                rel_path = ensure_w1000_image_stored(row.src_path, row.sha256)
                stored_cache[row.sha256] = rel_path
            q = Question(
                task_id=task.id,
                image_path=rel_path,
                image_sha256=row.sha256,
                ground_truth=row.ground_truth,
                order_index=row.order_index,
                batch_index=row.batch_index,
                batch_position=row.batch_position,
                note=build_source_note(row.center, row.source_file_path),
                uploaded_by=admin.id,
                is_deleted=0,
            )
            db.add(q)
            inserted.append((q, ai_lookup[row.sha256]))

        db.flush()
        now = datetime.utcnow()
        for q, rec in inserted:
            db.add(
                AiSuggestion(
                    question_id=q.id,
                    suggested_label=rec["suggested_label"],
                    confidence_level=rec["confidence_level"],
                    probabilities_json=rec["probabilities_json"],
                    features_json=rec["features_json"],
                    rationale=rec["rationale"],
                    source_kind=rec["source_kind"],
                    model_name=rec["model_name"],
                    prompt_version=rec["prompt_version"],
                    updated_at=now,
                )
            )
        db.commit()

    batch_mal_counts: dict[int, int] = {}
    for row in rows:
        batch_mal_counts[row.batch_index] = batch_mal_counts.get(row.batch_index, 0) + (
            1 if row.ground_truth == ANSWER_CERTAIN_MALIGNANT else 0
        )

    summary: dict[str, object] = {
        "task_code": TASK_W1000_CODE,
        "task_name": TASK_W1000_NAME,
        "n_questions": len(rows),
        "n_with_ai": len(rows),
        "n_batches": n_batches,
        "benign_count": benign_count,
        "malignant_count": malignant_count,
        "batch_malignant_counts": [batch_mal_counts[b] for b in sorted(batch_mal_counts)],
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--w1000-dir", type=Path, default=DEFAULT_W1000_DIR)
    parser.add_argument("--ai-json", type=Path, default=DEFAULT_AI_JSON)
    parser.add_argument("--batch-size", type=int, default=DEFAULT_BATCH_SIZE)
    parser.add_argument(
        "--replace-all",
        action="store_true",
        help="清空当前教学站旧任务/旧题目并仅保留 W1000 这 1000 道题",
    )
    args = parser.parse_args(argv)
    try:
        seed_w1000_teaching_site(
            w1000_dir=args.w1000_dir,
            ai_json_path=args.ai_json,
            batch_size=args.batch_size,
            replace_all_tasks=args.replace_all,
        )
        return 0
    except Exception as exc:
        print(f"[seed_w1000] 失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
