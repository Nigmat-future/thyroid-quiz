"""Replace the teaching site's bank with the v2 bank (470 malignant + 530 benign, 10 × 100).

Reads output/teach_bank_v2/manifest_v2.csv (scripts/build_teach_bank_v2.py), the calibrated
Web-2000 AI suggestions, and optionally the consistency corrections for AI text
(output/teach_bank_v2/ai_text_audit/corrections_by_sha256.json). Corrected items keep the
calibrated label and probabilities; only `features`/`rationale` are replaced and their
prompt_version gets a "+textfix" suffix so the change stays traceable. Items re-audited on the
image by Gemini 4 Hydrogen (output/teach_bank_v2/hydrogen_reaudit/hydrogen_corrections_by_sha256.json,
re-audited by the Orca antigravity agent on gemini-4-hydrogen with parallel subagents; see
hydrogen_reaudit/TASK_SPEC.md) take precedence and get an extra "+gemini_reaudit" suffix.

`--update-text-in-place` rewrites only the AI explanation text of the existing bank (no wipe);
items whose suggestion has already been revealed to a learner are left untouched.

This wipes every task, question, attempt and answer on the teaching database (users kept).

Usage:
    $env:SITE_PROFILE = "teaching"
    $env:DATABASE_URL = "sqlite:///./data/teach.db"
    $env:STORAGE_DIR = "F:/甲状腺Web/storage"
    uv run python -m scripts.seed_teach_bank_v2 --replace-all
"""

from __future__ import annotations

import argparse
import csv
import hashlib
import json
import shutil
import sys
from datetime import datetime
from pathlib import Path

from sqlalchemy import delete, select

from app.config import settings
from app.db import SessionLocal
from app.models import AiSuggestion, Answer, Attempt, AttemptSubmitEvent, Question, Task
from app.services.fna import FNA_ANSWER_OPTIONS
from scripts.seed_teach_site import MAIN_REPO, _guard_teaching_environment, ensure_local_admin

ROOT = Path(__file__).resolve().parents[1]
BANK_DIR = ROOT / "output" / "teach_bank_v2"
DEFAULT_MANIFEST = BANK_DIR / "manifest_v2.csv"
DEFAULT_CORRECTIONS = BANK_DIR / "ai_text_audit" / "corrections_by_sha256.json"
DEFAULT_GEMINI = BANK_DIR / "hydrogen_reaudit" / "hydrogen_corrections_by_sha256.json"
DEFAULT_AI_JSON = (
    MAIN_REPO
    / ".claude"
    / "worktrees"
    / "ai-teaching-assessment-site-8f16d6"
    / "output"
    / "gemini4_16dim"
    / "ai_suggestions_w2000_calibrated_by_sha256.json"
)
W2000_IMAGE_DIR = MAIN_REPO / "output" / "W2000-figure"
TASK_CODE = "fna_teach_v2"
TASK_NAME = "甲状腺 FNA 读片教学"
TEXTFIX_SUFFIX = "+textfix20261128"
GEMINI_SUFFIX = "+gemini_reaudit20261128"


def load_manifest(path: Path) -> list[dict[str, str]]:
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = list(csv.DictReader(f))
    if len(rows) != 1000 or len({r["sha256"] for r in rows}) != 1000:
        raise RuntimeError(f"{path} 应为 1,000 张不重复图片，实际 {len(rows)}")
    return rows


def load_ai(path: Path) -> tuple[dict, dict[str, dict]]:
    payload = json.loads(path.read_text(encoding="utf-8"))
    items = {item["image_sha256"]: item for item in payload["items"] if item.get("image_sha256")}
    meta = {k: payload[k] for k in ("model_name", "source_kind", "prompt_version")}
    return meta, items


def load_corrections(path: Path | None) -> dict[str, dict]:
    if path is None or not path.exists():
        return {}
    data = json.loads(path.read_text(encoding="utf-8"))
    out: dict[str, dict] = {}
    for sha, rec in data.items():
        features = [str(x).strip() for x in rec.get("features", []) if str(x).strip()]
        rationale = str(rec.get("rationale", "")).strip()
        if len(features) != 3 or not rationale:
            raise RuntimeError(f"修正条目格式不对：{sha}")
        out[sha] = {
            "features": features,
            "rationale": rationale,
            "label": rec.get("label"),
            "needs_review": bool(rec.get("needs_review")),
        }
    return out


def merged_texts(
    corrections_path: Path | None,
    gemini_path: Path | None,
    ai_items: dict[str, dict],
    *,
    hide_review_text: bool = False,
) -> dict[str, dict]:
    """sha256 -> {features, rationale, suffix, needs_review}; Gemini re-audit wins over drafts."""
    out: dict[str, dict] = {}
    for sha, rec in load_corrections(corrections_path).items():
        out[sha] = {**rec, "suffix": TEXTFIX_SUFFIX}
    for sha, rec in load_corrections(gemini_path).items():
        out[sha] = {**rec, "suffix": TEXTFIX_SUFFIX + GEMINI_SUFFIX}
    for sha, rec in out.items():
        if sha in ai_items and rec["label"] and rec["label"] != ai_items[sha]["suggested_label"]:
            raise RuntimeError(f"修正条目的等级与校准等级不一致：{sha}")
        if hide_review_text and rec["needs_review"]:
            rec["features"], rec["rationale"] = [], ""
    return out


def suggestion_fields(meta: dict, item: dict, fix: dict | None) -> dict[str, object]:
    return {
        "suggested_label": item["suggested_label"],
        "confidence_level": item.get("confidence_level") or "",
        "probabilities_json": (
            json.dumps(item["probabilities"], ensure_ascii=False) if item.get("probabilities") else None
        ),
        "features_json": json.dumps(
            fix["features"] if fix else item.get("features", []), ensure_ascii=False
        ),
        "rationale": (fix["rationale"] if fix else item.get("rationale", "")).strip(),
        "source_kind": meta["source_kind"],
        "model_name": meta["model_name"],
        "prompt_version": meta["prompt_version"] + (fix["suffix"] if fix else ""),
    }


def update_text_in_place(
    *,
    ai_json_path: Path = DEFAULT_AI_JSON,
    corrections_path: Path | None = DEFAULT_CORRECTIONS,
    gemini_path: Path | None = DEFAULT_GEMINI,
    hide_review_text: bool = False,
) -> dict[str, object]:
    """Rewrite AI explanation text of the existing v2 bank without wiping attempts."""
    _guard_teaching_environment()
    meta, ai_items = load_ai(ai_json_path)
    texts = merged_texts(corrections_path, gemini_path, ai_items, hide_review_text=hide_review_text)
    changed = locked = 0
    with SessionLocal() as db:
        task = db.scalar(select(Task).where(Task.code == TASK_CODE))
        if task is None:
            raise RuntimeError(f"教学库里没有任务 {TASK_CODE}")
        revealed = set(
            db.scalars(
                select(Answer.question_id).where(Answer.ai_revealed_at.is_not(None)).distinct()
            ).all()
        )
        rows = db.execute(
            select(Question, AiSuggestion)
            .join(AiSuggestion, AiSuggestion.question_id == Question.id)
            .where(Question.task_id == task.id, Question.is_deleted == 0)
        ).all()
        now = datetime.utcnow()
        for question, sug in rows:
            want = suggestion_fields(meta, ai_items[question.image_sha256], texts.get(question.image_sha256))
            if all(getattr(sug, k) == v for k, v in want.items()):
                continue
            if question.id in revealed:
                locked += 1
                continue
            for k, v in want.items():
                setattr(sug, k, v)
            sug.updated_at = now
            changed += 1
        db.commit()
    summary = {
        "updated": changed,
        "skipped_already_revealed": locked,
        "gemini_texts": sum(1 for t in texts.values() if t["suffix"].endswith(GEMINI_SUFFIX)),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def stored_image_path(sha256: str, source_rel: str) -> str:
    """Return storage-relative path of the image, copying it from W2000-figure if needed."""
    dest_dir = settings.storage_images_dir / sha256[:2]
    existing = sorted(dest_dir.glob(f"{sha256}.*")) if dest_dir.exists() else []
    if existing:
        return existing[0].relative_to(settings.storage_dir).as_posix()
    src = W2000_IMAGE_DIR / source_rel
    if not src.exists():
        raise FileNotFoundError(f"找不到图片：{sha256}（{src}）")
    if hashlib.sha256(src.read_bytes()).hexdigest() != sha256:
        raise ValueError(f"SHA256 不一致：{src}")
    dest_dir.mkdir(parents=True, exist_ok=True)
    dest = dest_dir / f"{sha256}{src.suffix.lower() or '.jpg'}"
    shutil.copy2(src, dest)
    return dest.relative_to(settings.storage_dir).as_posix()


def seed(
    *,
    manifest_path: Path = DEFAULT_MANIFEST,
    ai_json_path: Path = DEFAULT_AI_JSON,
    corrections_path: Path | None = DEFAULT_CORRECTIONS,
    gemini_path: Path | None = DEFAULT_GEMINI,
    replace_all: bool = False,
    hide_review_text: bool = False,
) -> dict[str, object]:
    """hide_review_text: 对标记 needs_review 的修正条目只给等级与五档概率，不给文字依据。"""
    _guard_teaching_environment()
    rows = load_manifest(manifest_path)
    meta, ai_items = load_ai(ai_json_path)
    missing = [r["sha256"] for r in rows if r["sha256"] not in ai_items]
    if missing:
        raise RuntimeError(f"{len(missing)} 张图片缺少 AI 建议，例如 {missing[:3]}")
    corrections = merged_texts(
        corrections_path, gemini_path, ai_items, hide_review_text=hide_review_text
    )

    with SessionLocal() as db:
        admin = ensure_local_admin(db)
        existing = db.scalar(select(Task.id).limit(1))
        if existing is not None and not replace_all:
            raise RuntimeError("教学库里已有任务；确认要整库替换请加 --replace-all")
        if replace_all:
            db.execute(delete(AiSuggestion))
            db.execute(delete(AttemptSubmitEvent))
            db.execute(delete(Answer))
            db.execute(delete(Attempt))
            db.execute(delete(Question))
            db.execute(delete(Task))
            db.flush()

        task = Task(
            code=TASK_CODE,
            name=TASK_NAME,
            description=None,
            answer_options=FNA_ANSWER_OPTIONS,
            randomize_options=0,
            is_published=1,
            created_by=admin.id,
        )
        db.add(task)
        db.flush()

        now = datetime.utcnow()
        n_fixed = 0
        n_hidden = 0
        rows_sorted = sorted(rows, key=lambda r: (int(r["batch_index"]), int(r["batch_position"])))
        for order_index, r in enumerate(rows_sorted):
            note = json.dumps(
                {
                    "source_center": r["center"],
                    "source_file_path": r["source_file_path"].replace("\\", "/"),
                    "w2000_question_ids": r["w2000_question_ids"],
                    "difficulty": r["difficulty"],
                    "physician_acc": float(r["physician_acc"]),
                    "phase": r["phase"],
                },
                ensure_ascii=False,
                separators=(",", ":"),
            )
            q = Question(
                task_id=task.id,
                image_path=stored_image_path(r["sha256"], r["file"]),
                image_sha256=r["sha256"],
                ground_truth=r["ground_truth"],
                order_index=order_index,
                batch_index=int(r["batch_index"]),
                batch_position=int(r["batch_position"]),
                note=note,
                uploaded_by=admin.id,
                is_deleted=0,
            )
            db.add(q)
            db.flush()
            item = ai_items[r["sha256"]]
            fix = corrections.get(r["sha256"])
            if fix:
                n_fixed += 1
                n_hidden += int(not fix["rationale"])
            db.add(
                AiSuggestion(question_id=q.id, updated_at=now, **suggestion_fields(meta, item, fix))
            )
        db.commit()

    summary = {
        "task_code": TASK_CODE,
        "n_questions": len(rows),
        "n_malignant": sum(r["ground_truth"] == "确定是癌" for r in rows),
        "n_benign": sum(r["ground_truth"] == "确定不是癌" for r in rows),
        "n_batches": len({r["batch_index"] for r in rows}),
        "n_ai_text_corrected": n_fixed,
        "n_ai_text_hidden_for_review": n_hidden,
        "n_gemini_reaudit_texts": sum(
            1 for r in rows if corrections.get(r["sha256"], {}).get("suffix", "").endswith(GEMINI_SUFFIX)
        ),
    }
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    return summary


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--manifest", type=Path, default=DEFAULT_MANIFEST)
    parser.add_argument("--ai-json", type=Path, default=DEFAULT_AI_JSON)
    parser.add_argument("--corrections", type=Path, default=DEFAULT_CORRECTIONS)
    parser.add_argument("--no-corrections", action="store_true")
    parser.add_argument("--gemini", type=Path, default=DEFAULT_GEMINI)
    parser.add_argument("--no-gemini", action="store_true")
    parser.add_argument(
        "--update-text-in-place",
        action="store_true",
        help="只更新现有题库的 AI 文字，不清空作答；已被学员查看过的题不改",
    )
    parser.add_argument("--replace-all", action="store_true")
    parser.add_argument(
        "--hide-review-text",
        action="store_true",
        help="needs_review 的修正条目只显示等级与五档概率，不显示文字依据",
    )
    args = parser.parse_args(argv)
    corrections = None if args.no_corrections else args.corrections
    gemini = None if args.no_gemini else args.gemini
    try:
        if args.update_text_in_place:
            update_text_in_place(
                ai_json_path=args.ai_json,
                corrections_path=corrections,
                gemini_path=gemini,
                hide_review_text=args.hide_review_text,
            )
            return 0
        seed(
            manifest_path=args.manifest,
            ai_json_path=args.ai_json,
            corrections_path=corrections,
            gemini_path=gemini,
            replace_all=args.replace_all,
            hide_review_text=args.hide_review_text,
        )
        return 0
    except Exception as exc:  # noqa: BLE001
        print(f"[seed_teach_bank_v2] 失败：{exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
