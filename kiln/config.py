from functools import lru_cache
from pathlib import Path
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    """Kiln configuration loaded from environment / .env."""

    model_config = SettingsConfigDict(env_file=".env", env_file_encoding="utf-8", extra="ignore")

    # Flagsmith
    flagsmith_api_url: str = "http://localhost:8000/api/v1/"
    flagsmith_sdk_url: str = "http://localhost:8000/api/v1/"
    flagsmith_project_id: str = ""
    flagsmith_launch_env_id: str = ""
    flagsmith_launch_sdk_key: str = ""
    flagsmith_read_token: str = ""
    flagsmith_write_token: str = ""

    # LLM Providers
    gemini_enabled: bool = False
    gemini_model: str = "gemini-2.5-flash-lite"
    gemini_api_key: str = ""
    ollama_host: str = "http://localhost:11434"
    ollama_model: str = "qwen3:4b"

    # Local atomic JSON state & evidence paths
    state_dir: Path = Path("state")
    evidence_dir: Path = Path("evidence")
    data_dir: Path = Path("data")


@lru_cache
def get_settings() -> Settings:
    return Settings()
