"""集中读取环境变量。所有运行时配置从这里取。"""

from __future__ import annotations

from pathlib import Path

from pydantic import StrictInt, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

PROJECT_ROOT = Path(__file__).resolve().parents[1]

# session 签名密钥的占位默认值；生产环境必须覆盖，否则 Cookie 可被伪造。
DEFAULT_SECRET_KEY = "change-me-please-use-a-long-random-string"


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    app_env: str = "development"
    app_host: str = "127.0.0.1"
    app_port: int = 8000
    # research = 原判读研究站；teaching = AI 教学评估站（独立数据库与 storage 部署）
    site_profile: str = "research"
    # 教学站随机对照：每组名额上限；前 N 个批次为训练阶段（之后为测试阶段，无 AI）
    trial_arm_capacity: int = 250
    trial_block_sizes: tuple[StrictInt, ...] = ()
    teach_training_batches: int = 5

    database_url: str = f"sqlite:///{PROJECT_ROOT / 'data' / 'thyroid_quiz.db'}"

    secret_key: str = DEFAULT_SECRET_KEY
    session_hours: int = 72

    storage_dir: Path = PROJECT_ROOT / "storage"
    max_upload_bytes: int = 20 * 1024 * 1024

    init_admin_username: str = "admin"
    init_admin_password: str = "admin123456"
    init_admin_display_name: str = "超级管理员"

    @model_validator(mode="after")
    def validate_allocation_config(self) -> Settings:
        """Keep real block lengths in private deployment configuration."""
        sizes = self.trial_block_sizes
        if sizes or self.is_teaching_site:
            if len(sizes) < 2 or len(set(sizes)) != len(sizes) or any(
                size <= 0 or size % 4 for size in sizes
            ):
                msg = "TRIAL_BLOCK_SIZES 须为至少两个不同的四臂等量区组长度（JSON 数组）"
                raise ValueError(msg)
        return self

    @property
    def is_production(self) -> bool:
        return self.app_env.lower() == "production"

    @property
    def is_teaching_site(self) -> bool:
        return self.site_profile.lower() == "teaching"

    @property
    def has_insecure_secret_key(self) -> bool:
        """生产环境仍在用占位密钥 → 会话可被伪造，应拒绝启动。"""
        return self.is_production and self.secret_key == DEFAULT_SECRET_KEY

    @property
    def storage_images_dir(self) -> Path:
        return self.storage_dir / "images"


settings = Settings()

# 启动时确保关键目录存在
(PROJECT_ROOT / "data").mkdir(parents=True, exist_ok=True)
settings.storage_images_dir.mkdir(parents=True, exist_ok=True)
