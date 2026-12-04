"""Seed the isolated local AI teaching site database and storage from W2000 + Extra-50 manifests.

Usage:
    uv run alembic upgrade head
    uv run python -m scripts.seed_teach_site --replace
    uv run python -m scripts.seed_teach_site --import-ai-only
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, func, select
from sqlalchemy.orm import Session

from app.config import settings
from app.db import SessionLocal
from app.models import (
    ROLE_ADMIN,
    AiSuggestion,
    Answer,
    Attempt,
    Question,
    Task,
    User,
)
from app.schemas_teach import AiSuggestionImport
from app.security import hash_password
from app.services.fna import FNA_ANSWER_OPTIONS, build_source_note

ROOT = Path(__file__).resolve().parents[1]
MAIN_REPO = Path(r"F:\甲状腺Web")
DEFAULT_W2000_MANIFEST = MAIN_REPO / "output" / "W2000-figure" / "manifest.csv"
DEFAULT_EXTRA50_MANIFEST = MAIN_REPO / "output" / "malignant-extra-50-per-center" / "manifest.csv"
DEFAULT_STORAGE_SOURCE = MAIN_REPO / "storage" / "images"
DEFAULT_FNA_ROOT = Path(r"D:\Desktop\项目\FNA")
DEFAULT_AI_JSON = (
    ROOT / "output" / "gemini4_16dim" / "ai_suggestions_all_2859_calibrated_by_sha256.json"
)

TASK_W2000_CODE = "fna_w2000_teach"
TASK_W2000_NAME = "甲状腺 FNA 读片教学（Web-2000）"
TASK_EXTRA50_CODE = "fna_extra50_malignant"
TASK_EXTRA50_NAME = "甲状腺 FNA 补充恶性病例（各中心约 50 例）"
DEFAULT_BATCH_SIZE = 100


@dataclass(frozen=True)
class TeachQuestionRow:
    center: str
    source_file_path: str
    ground_truth: str
    sha256: str
    order_index: int
    batch_index: int
    batch_position: int


def _guard_teaching_environment() -> None:
    if not settings.is_teaching_site:
        raise RuntimeError(
            "当前 SITE_PROFILE 不是 'teaching'，拒绝写入。请先设置 SITE_PROFILE=teaching。"
        )
    if "thyroid_quiz.db" in settings.database_url.lower():
        raise RuntimeError(
            f"检测到研究站数据库 {settings.database_url!r}，拒绝写入！请改用独立的 teach.db。"
        )


def _find_source_image(
    sha256: str,
    source_file_path: str,
    storage_source_dir: Path,
    fna_root: Path,
) -> Path:
    bucket = storage_source_dir / sha256[:2]
    if bucket.exists():
        for cand in sorted(bucket.glob(f"{sha256}.*")):
            if cand.is_file():
                return cand
    if source_file_path:
        fallback = fna_root / source_file_path
        if fallback.exists() and fallback.is_file():
            return fallback
    raise FileNotFoundError(
        f"找不到图片源文件: sha256={sha256}, source_file_path={source_file_path!r}"
    )


def copy_image_preserving_sha(
    sha256: str,
    source_file_path: str,
    *,
    storage_source_dir: Path = DEFAULT_STORAGE_SOURCE,
    fna_root: Path = DEFAULT_FNA_ROOT,
) -> str:
    """Copy image into settings.storage_images_dir keeping exact sha256 bytes."""
    src = _find_source_image(sha256, source_file_path, storage_source_dir, fna_root)
    ext = src.suffix.lower() or ".jpg"
    dest_dir = settings.storage_images_dir / sha256[:2]
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{sha256}{ext}"

    if not dest.exists() or dest.stat().st_size != src.stat().st_size:
        shutil.copy2(src, dest)
        actual_sha = hashlib.sha256(dest.read_bytes()).hexdigest()
        if actual_sha != sha256:
            raise ValueError(
                f"复制后 sha256 不一致 ({src}): expected={sha256}, actual={actual_sha}"
            )
    return dest.relative_to(settings.storage_dir).as_posix()


def load_w2000_rows(manifest_path: Path) -> list[TeachQuestionRow]:
    """Load Web-2000 rows keeping the original 20 batches of 100."""
    rows: list[TeachQuestionRow] = []
    with manifest_path.open("r", encoding="utf-8-sig", newline="") as f:
        for raw in csv.DictReader(f):
            rows.append(
                TeachQuestionRow(
                    center=raw["center"].strip(),
                    source_file_path=raw["source_file_path"].strip().replace("\\", "/"),
                    ground_truth=raw["ground_truth"].strip(),
                    sha256=raw["sha256"].strip(),
                    order_index=int(raw["seq"]) - 1,
                    batch_index=int(raw["batch"]) - 1,
                    batch_position=int(raw["position_in_batch"]) - 1,
                )
            )
    return rows


def _round_robin_by_center(items: list[dict[str, str]]) -> list[dict[str, str]]:
    grouped: dict[str, list[dict[str, str]]] = {}
    for item in items:
        grouped.setdefault(item["center"], []).append(item)
    centers = sorted(grouped)
    offsets = {c: 0 for c in centers}
    out: list[dict[str, str]] = []
    while len(out) < len(items):
        progressed = False
        for c in centers:
            idx = offsets[c]
            bucket = grouped[c]
            if idx < len(bucket):
                out.append(bucket[idx])
                offsets[c] = idx + 1
                progressed = True
        if not progressed:
            break
    return out


def load_extra50_rows(
    manifest_path: Path,
    available_ai_shas: set[str],
    batch_size: int = DEFAULT_BATCH_SIZE,
) -> list[TeachQuestionRow]:
    """Load Extra-50 rows, placing AI-ready rows in batches 0..N and pending rows in a final batch."""
    with manifest_path.open("r", encoding="utf-8-sig", newline="") as f:
        raw_rows = [{k: v.strip() for k, v in r.items()} for r in csv.DictReader(f)]

    ready_rows = _round_robin_by_center([r for r in raw_rows if r["sha256"] in available_ai_shas])
    pending_rows = _round_robin_by_center(
        [r for r in raw_rows if r["sha256"] not in available_ai_shas]
    )

    out: list[TeachQuestionRow] = []
    for idx, r in enumerate(ready_rows):
        out.append(
            TeachQuestionRow(
                center=r["center"],
                source_file_path=r["source_file_path"].replace("\\", "/"),
                ground_truth="确定是癌",
                sha256=r["sha256"],
                order_index=idx,
                batch_index=idx // batch_size,
                batch_position=idx % batch_size,
            )
        )

    pending_batch_idx = ((len(ready_rows) - 1) // batch_size + 1) if ready_rows else 0
    for j, r in enumerate(pending_rows):
        out.append(
            TeachQuestionRow(
                center=r["center"],
                source_file_path=r["source_file_path"].replace("\\", "/"),
                ground_truth="确定是癌",
                sha256=r["sha256"],
                order_index=len(ready_rows) + j,
                batch_index=pending_batch_idx + (j // batch_size),
                batch_position=j % batch_size,
            )
        )
    return out


def ensure_local_admin(db: Session) -> User:
    """Ensure local admin exists with a complete profile so teaching/admin routes work right away."""
    username = settings.init_admin_username.strip() or "admin"
    user = db.scalar(select(User).where(User.username == username))
    if user is None:
        user = User(
            username=username,
            password_hash=hash_password(settings.init_admin_password),
            display_name=settings.init_admin_display_name or "超级管理员",
            role=ROLE_ADMIN,
            is_active=1,
        )
        db.add(user)

    user.role = ROLE_ADMIN
    user.is_active = 1
    if not user.display_name:
        user.display_name = settings.init_admin_display_name or "超级管理员"
    if not user.work_hospital:
        user.work_hospital = "本地测试中心"
    if not user.career_stage:
        user.career_stage = "practitioner"
    if user.license_years is None:
        user.license_years = 10
    if not user.physician_title:
        user.physician_title = "主任医师"
    db.flush()
    return user


def _seed_one_task(
    db: Session,
    *,
    code: str,
    name: str,
    description: str,
    rows: list[TeachQuestionRow],
    admin_id: int,
    replace: bool,
    storage_source_dir: Path,
    fna_root: Path,
) -> Task:
    task = db.scalar(select(Task).where(Task.code == code))
    if task is not None and not replace:
        n_q = db.scalar(
            select(func.count(Question.id)).where(
                Question.task_id == task.id, Question.is_deleted == 0
            )
        )
        raise RuntimeError(f"任务 {code!r} 已存在（当前 {int(n_q or 0)} 题）；如需重建请加 --replace")

    if task is not None:
        q_ids = select(Question.id).where(Question.task_id == task.id)
        attempt_ids = select(Attempt.id).where(Attempt.task_id == task.id)
        db.execute(delete(AiSuggestion).where(AiSuggestion.question_id.in_(q_ids)))
        db.execute(delete(Answer).where(Answer.attempt_id.in_(attempt_ids)))
        db.execute(delete(Attempt).where(Attempt.task_id == task.id))
        db.execute(delete(Question).where(Question.task_id == task.id))
    else:
        task = Task(code=code, created_by=admin_id)
        db.add(task)

    task.name = name
    task.description = description
    task.answer_options = FNA_ANSWER_OPTIONS
    task.randomize_options = 0
    task.is_published = 1
    db.flush()

    copied_cache: dict[str, str] = {}
    for row in rows:
        rel_path = copied_cache.get(row.sha256)
        if rel_path is None:
            rel_path = copy_image_preserving_sha(
                row.sha256,
                row.source_file_path,
                storage_source_dir=storage_source_dir,
                fna_root=fna_root,
            )
            copied_cache[row.sha256] = rel_path
        db.add(
            Question(
                task_id=task.id,
                image_path=rel_path,
                image_sha256=row.sha256,
                ground_truth=row.ground_truth,
                order_index=row.order_index,
                batch_index=row.batch_index,
                batch_position=row.batch_position,
                note=build_source_note(row.center, row.source_file_path),
                uploaded_by=admin_id,
                is_deleted=0,
            )
        )
    db.flush()
    return task


def import_ai_suggestions_for_db(db: Session, ai_payload: AiSuggestionImport) -> dict[str, int]:
    """Import/update AiSuggestion rows across all active questions by image_sha256."""
    by_sha: dict[str, list[Question]] = {}
    for q in db.scalars(select(Question).where(Question.is_deleted == 0)).all():
        by_sha.setdefault(q.image_sha256, []).append(q)

    item_by_sha = {item.image_sha256: item for item in ai_payload.items if item.image_sha256}
    revealed_qids = set(
        db.scalars(
            select(Answer.question_id).where(Answer.ai_revealed_at.is_not(None)).distinct()
        ).all()
    )
    existing = {row.question_id: row for row in db.scalars(select(AiSuggestion)).all()}

    counts = Counter(created=0, updated=0, locked=0, unmatched_questions=0)
    now = datetime.utcnow()
    for sha, questions in by_sha.items():
        item = item_by_sha.get(sha)
        if item is None:
            counts["unmatched_questions"] += len(questions)
            continue
        for q in questions:
            if q.id in revealed_qids:
                counts["locked"] += 1
                continue
            row = existing.get(q.id)
            if row is None:
                row = AiSuggestion(question_id=q.id)
                db.add(row)
                existing[q.id] = row
                counts["created"] += 1
            else:
                counts["updated"] += 1
            row.suggested_label = item.suggested_label
            row.confidence_level = item.confidence_level
            row.features_json = json.dumps(item.features, ensure_ascii=False)
            row.rationale = item.rationale.strip()
            row.probabilities_json = (
                json.dumps(item.probabilities, ensure_ascii=False) if item.probabilities else None
            )
            row.source_kind = ai_payload.source_kind
            row.model_name = ai_payload.model_name
            row.prompt_version = ai_payload.prompt_version
            row.updated_at = now
    db.flush()
    return dict(counts)


def seed_teaching_site(
    *,
    w2000_manifest: Path = DEFAULT_W2000_MANIFEST,
    extra50_manifest: Path = DEFAULT_EXTRA50_MANIFEST,
    ai_json_path: Path = DEFAULT_AI_JSON,
    storage_source_dir: Path = DEFAULT_STORAGE_SOURCE,
    fna_root: Path = DEFAULT_FNA_ROOT,
    replace: bool = False,
    import_ai_only: bool = False,
) -> dict[str, object]:
    """Populate teaching DB & storage with W2000 + Extra-50 questions and Gemini-4 AI suggestions."""
    _guard_teaching_environment()
    settings.storage_images_dir.mkdir(parents=True, exist_ok=True)

    ai_payload = AiSuggestionImport.model_validate(
        json.loads(ai_json_path.read_text(encoding="utf-8"))
    )
    available_ai_shas = {
        item.image_sha256 for item in ai_payload.items if item.image_sha256 is not None
    }

    with SessionLocal() as db:
        admin = ensure_local_admin(db)
        if not import_ai_only:
            w_rows = load_w2000_rows(w2000_manifest)
            e_rows = load_extra50_rows(extra50_manifest, available_ai_shas)
            _seed_one_task(
                db,
                code=TASK_W2000_CODE,
                name=TASK_W2000_NAME,
                description="Web-2000 多中心 ROI 测试集（20 批 × 100 题），含 ThyroMentor 16 维细胞学评分与五分类预测建议。",
                rows=w_rows,
                admin_id=admin.id,
                replace=replace,
                storage_source_dir=storage_source_dir,
                fna_root=fna_root,
            )
            ready_extra = sum(1 for r in e_rows if r.sha256 in available_ai_shas)
            pending_extra = len(e_rows) - ready_extra
            extra_desc = (
                f"各中心补充恶性病例（{len(e_rows)} 题，全部已完成 ThyroMentor 16 维评分与五分类预测建议）。"
                if pending_extra == 0
                else f"各中心补充恶性病例（{len(e_rows)} 题，已完成 {ready_extra} 题 AI 建议，待补 {pending_extra} 题）。"
            )
            _seed_one_task(
                db,
                code=TASK_EXTRA50_CODE,
                name=TASK_EXTRA50_NAME,
                description=extra_desc,
                rows=e_rows,
                admin_id=admin.id,
                replace=replace,
                storage_source_dir=storage_source_dir,
                fna_root=fna_root,
            )
        ai_counts = import_ai_suggestions_for_db(db, ai_payload)
        db.commit()

        # Summarize persisted state
        tasks_summary = []
        with_ai = set(db.scalars(select(AiSuggestion.question_id)).all())
        for t in db.scalars(select(Task).order_by(Task.id)).all():
            qs = db.execute(
                select(Question.id, Question.batch_index).where(
                    Question.task_id == t.id, Question.is_deleted == 0
                )
            ).all()
            batches: dict[int, list[int]] = {}
            for qid, bidx in qs:
                batches.setdefault(int(bidx), []).append(qid)
            ready_batches = [
                b for b, ids in sorted(batches.items()) if all(q in with_ai for q in ids)
            ]
            tasks_summary.append(
                {
                    "code": t.code,
                    "name": t.name,
                    "n_questions": len(qs),
                    "n_with_ai": sum(1 for qid, _ in qs if qid in with_ai),
                    "n_batches": len(batches),
                    "ai_ready_batches": len(ready_batches),
                }
            )

    summary = {"ai_import": ai_counts, "tasks": tasks_summary}
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replace", action="store_true", help="清空并重建教学任务与题目")
    parser.add_argument("--import-ai-only", action="store_true", help="仅导入/更新 AI 建议")
    parser.add_argument("--ai-json", type=Path, default=DEFAULT_AI_JSON)
    args = parser.parse_args(argv)
    try:
        seed_teaching_site(
            ai_json_path=args.ai_json,
            replace=args.replace,
            import_ai_only=args.import_ai_only,
        )
        return 0
    except Exception as exc:
        print(f"[seed_teach] 失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
