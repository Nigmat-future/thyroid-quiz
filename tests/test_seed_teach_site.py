"""Tests for scripts/seed_teach_site.py local teaching site seeding and AI import."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest
from PIL import Image

from app.config import settings
from app.db import SessionLocal
from app.models import Answer, Attempt, Question, Task
from scripts import seed_teach_site as mod


def _make_jpeg(path: Path, color: tuple[int, int, int]) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (32, 32), color).save(buf, format="JPEG", quality=85)
    raw = buf.getvalue()
    sha = hashlib.sha256(raw).hexdigest()
    target = path / sha[:2] / f"{sha}.jpg"
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(raw)
    return sha


def test_seed_refuses_research_profile(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "site_profile", "research")
    with pytest.raises(RuntimeError, match="SITE_PROFILE"):
        mod._guard_teaching_environment()

    monkeypatch.setattr(settings, "site_profile", "teaching")
    monkeypatch.setattr(settings, "database_url", "sqlite:///./data/thyroid_quiz.db")
    with pytest.raises(RuntimeError, match="thyroid_quiz.db"):
        mod._guard_teaching_environment()


def test_seed_teaching_site_separates_ready_and_pending_batches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    client,
) -> None:
    src_storage = tmp_path / "src_storage"
    sha1 = _make_jpeg(src_storage, (200, 10, 10))
    sha2 = _make_jpeg(src_storage, (10, 200, 10))
    sha3 = _make_jpeg(src_storage, (10, 10, 200))

    w_csv = tmp_path / "w2000.csv"
    w_csv.write_text(
        "\n".join(
            [
                "seq,question_id,batch,position_in_batch,label,ground_truth,center,file,source_file_path,sha256",
                f"1,11,1,1,benign,确定不是癌,重庆,a.jpg,重庆test/benign/a.jpg,{sha1}",
            ]
        ),
        encoding="utf-8",
    )
    e_csv = tmp_path / "extra50.csv"
    e_csv.write_text(
        "\n".join(
            [
                "center,case_id,n_images_in_case,label,file,source_file_path,sha256",
                f"福建,C1,1,malignant,b.jpg,福建test/malignant/b.jpg,{sha2}",
                f"重庆,C2,1,malignant,c.jpg,重庆test/malignant/c.jpg,{sha3}",
            ]
        ),
        encoding="utf-8",
    )
    ai_json = tmp_path / "ai.json"
    ai_json.write_text(
        json.dumps(
            {
                "model_name": "google/gemini-4-hydrogen",
                "source_kind": "llm",
                "prompt_version": "gemini4_16dim_v1",
                "items": [
                    {
                        "image_sha256": sha1,
                        "suggested_label": "确定不是癌",
                        "confidence_level": "high",
                        "features": ["胶质丰富"],
                        "rationale": "良性改变。",
                    },
                    {
                        "image_sha256": sha2,
                        "suggested_label": "倾向是癌",
                        "confidence_level": "medium",
                        "features": ["核增大拥挤"],
                        "rationale": "倾向恶性。",
                    },
                ],
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(settings, "site_profile", "teaching")
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "teach_storage")
    monkeypatch.setattr(mod, "DEFAULT_BATCH_SIZE", 1)

    summary = mod.seed_teaching_site(
        w2000_manifest=w_csv,
        extra50_manifest=e_csv,
        ai_json_path=ai_json,
        storage_source_dir=src_storage,
        fna_root=tmp_path / "missing_fna",
        replace=False,
    )

    by_code = {t["code"]: t for t in summary["tasks"]}
    assert by_code[mod.TASK_W2000_CODE]["n_questions"] == 1
    assert by_code[mod.TASK_W2000_CODE]["ai_ready_batches"] == 1
    assert by_code[mod.TASK_EXTRA50_CODE]["n_questions"] == 2
    assert by_code[mod.TASK_EXTRA50_CODE]["n_with_ai"] == 1
    assert by_code[mod.TASK_EXTRA50_CODE]["n_batches"] == 2
    assert by_code[mod.TASK_EXTRA50_CODE]["ai_ready_batches"] == 1

    # Verify locked suggestion cannot be overwritten by --import-ai-only
    with SessionLocal() as db:
        q1 = db.query(Question).filter(Question.image_sha256 == sha1).one()
        t1 = db.query(Task).filter(Task.code == mod.TASK_W2000_CODE).one()
        admin = mod.ensure_local_admin(db)
        att = Attempt(user_id=admin.id, task_id=t1.id, batch_index=0, mode="ai_assist")
        db.add(att)
        db.flush()
        from datetime import datetime

        db.add(
            Answer(
                attempt_id=att.id,
                question_id=q1.id,
                answer_text="确定不是癌",
                ai_revealed_at=datetime.utcnow(),
            )
        )
        db.commit()

    res2 = mod.seed_teaching_site(
        w2000_manifest=w_csv,
        extra50_manifest=e_csv,
        ai_json_path=ai_json,
        storage_source_dir=src_storage,
        import_ai_only=True,
    )
    assert res2["ai_import"]["locked"] == 1
    assert res2["ai_import"]["updated"] == 1
