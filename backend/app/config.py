import os
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


BACKEND_ROOT = Path(__file__).resolve().parent.parent


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=str(BACKEND_ROOT / ".env"),
        env_file_encoding="utf-8",
        extra="ignore",
    )

    gemini_api_key: str = ""
    gemini_vlm_model: str = "gemini-3.5-flash-lite"
    gemini_rpm: int = 15
    gemini_daily_calls: int = 0  # 0 = no daily limit
    burst_size: int = 6
    motion_threshold: float = 0.045
    min_keyframe_gap_sec: int = 2
    heartbeat_sec: int = 8
    loiter_dwell_sec: int = 30
    person_gap_sec: int = 90
    night_start_hour: int = 22
    night_end_hour: int = 5
    cors_origins: str = "http://localhost:3005,http://127.0.0.1:3005"
    db_path: str = "data/security_analyst.db"
    missions_dir: str = "data/missions"
    frontend_export_dir: str = "../frontend/out"
    max_upload_mb: int = 100
    max_video_seconds: int = 600
    max_stored_uploads: int = 0  # 0 = keep all; otherwise the oldest uploads are deleted
    reentry_absence_sec: int = 30

    @property
    def resolved_db_path(self) -> Path:
        if os.environ.get("VERCEL") and self.db_path == "data/security_analyst.db":
            return Path("/tmp/flytbase_data/security_analyst.db")
        p = Path(self.db_path)
        return p if p.is_absolute() else BACKEND_ROOT / p

    @property
    def resolved_missions_dir(self) -> Path:
        if os.environ.get("VERCEL") and self.missions_dir == "data/missions":
            return Path("/tmp/flytbase_data/missions")
        p = Path(self.missions_dir)
        return p if p.is_absolute() else BACKEND_ROOT / p

    @property
    def resolved_frontend_dir(self) -> Path:
        p = Path(self.frontend_export_dir)
        return p if p.is_absolute() else (BACKEND_ROOT / p).resolve()

    @property
    def cors_origin_list(self) -> list[str]:
        return [o.strip() for o in self.cors_origins.split(",") if o.strip()]


settings = Settings()
