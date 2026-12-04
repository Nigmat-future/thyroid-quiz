"""Tests for scripts/seed_w1000_teach.py W1000 dataset seeding & AI matching."""

from __future__ import annotations

import hashlib
import io
import json
from pathlib import Path

import pytest
from PIL import Image
from sqlalchemy import func, select

from app.config import settings
from app.db import SessionLocal
from app.models import AiSuggestion, Question, Task, User
from scripts import seed_w1000_teach as mod


def _write_jpeg(path: Path, color: tuple[int, int, int]) -> str:
    buf = io.BytesIO()
    Image.new("RGB", (24, 24), color).save(buf, format="JPEG", quality=85)
    raw = buf.getvalue()
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(raw)
    return hashlib.sha256(raw).hexdigest()


def test_seed_w1000_replaces_old_tasks_and_balances_batches(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    client,
) -> None:
    w1000_dir = tmp_path / "W1000"
    benign_dir = w1000_dir / "benign_良性-4张图"
    mal_dir = w1000_dir / "malignant_恶性-2张图"

    manifest_lines = [
        "seq,question_id,batch,position_in_batch,label,ground_truth,center,file,source_file_path,sha256"
    ]
    ai_items = []
    for i in range(6):
        is_mal = i in (1, 4)
        folder = mal_dir if is_mal else benign_dir
        fname = f"W{i + 1:04d}_苏州_sample_{i}.jpg"
        sha = _write_jpeg(folder / fname, (20 * (i + 1), 40, 60))
        gt = "确定是癌" if is_mal else "确定不是癌"
        lbl = "malignant" if is_mal else "benign"
        rel = f"{'malignant_恶性' if is_mal else 'benign_良性'}/{fname}"
        manifest_lines.append(
            f"{i + 1},{100 + i},1,{i + 1},{lbl},{gt},苏州,{rel},苏州test/{fname},{sha}"
        )
        ai_items.append(
            {
                "image_sha256": sha,
                "suggested_label": "确定是癌" if is_mal else "确定不是癌",
                "confidence_level": "high",
                "features": ["测试特征"],
                "rationale": f"AI 解析 {i}",
            }
        )

    (w1000_dir / "manifest.csv").write_text("\n".join(manifest_lines), encoding="utf-8")
    ai_json = tmp_path / "ai.json"
    ai_json.write_text(
        json.dumps(
            {
                "model_name": "demo-llm",
                "source_kind": "llm",
                "prompt_version": "v1",
                "items": ai_items,
            },
            ensure_ascii=False,
        ),
        encoding="utf-8",
    )

    monkeypatch.setattr(settings, "site_profile", "teaching")
    monkeypatch.setattr(settings, "storage_dir", tmp_path / "storage_teach")

    with SessionLocal() as db:
        old_admin = User(username="keeper_admin", password_hash="x", role="admin", is_active=1)
        db.add(old_admin)
        db.flush()
        db.add(
            Task(
                code="old_w2000",
                name="Old",
                answer_options=["良性", "恶性"],
                created_by=old_admin.id,
            )
        )
        db.commit()

    summary = mod.seed_w1000_teaching_site(
        w1000_dir=w1000_dir,
        ai_json_path=ai_json,
        batch_size=3,
        replace_all_tasks=True,
    )

    assert summary["n_questions"] == 6
    assert summary["n_with_ai"] == 6
    assert summary["n_batches"] == 2
    assert summary["benign_count"] == 4
    assert summary["malignant_count"] == 2
    assert summary["batch_malignant_counts"] == [1, 1]

    with SessionLocal() as db:
        assert db.scalar(select(func.count(Task.id))) == 1
        assert db.scalar(select(func.count(Question.id))) == 6
        assert db.scalar(select(func.count(AiSuggestion.id))) == 6
        assert db.scalar(select(User).where(User.username == "keeper_admin")) is not None
