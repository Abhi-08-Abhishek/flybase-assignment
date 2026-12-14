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
    gemini_embed_model: str = "gemini-embedding-001"
    motion_threshold: float = 0.045
    heartbeat_sec: int = 8
    loiter_consecutive_frames: int = 3
    cors_origins: str = "http://localhost:3005,http://127.0.0.1:3005"
    db_path: str = "data/security_analyst.db"
    missions_dir: str = "data/missions"
    frontend_export_dir: str = "../frontend/out"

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
