"""Application settings loaded from project root .env."""

from __future__ import annotations

import shutil
from functools import lru_cache
from pathlib import Path
from typing import Literal

from pydantic_settings import BaseSettings, SettingsConfigDict

# backend/app/config.py -> backend -> TubeTutor root
PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent

LLMProvider = Literal["openai", "codex", "agy", "claude", "custom_cli"]
TTSProvider = Literal["disabled", "openai_http", "mlx_cli", "custom_cli"]
STTProvider = Literal["openai_http", "mlx_cli", "custom_cli"]


def resolve_cli_binary(
    configured: str,
    default_name: str,
    fallback_paths: tuple[Path, ...] = (),
) -> str | None:
    """Resolve an executable path from explicit setting, PATH, or known venv locations."""
    candidate = configured.strip() or default_name
    if Path(candidate).is_absolute():
        path = Path(candidate)
        return str(path) if path.is_file() else None
    found = shutil.which(candidate)
    if found:
        return found
    for fallback in fallback_paths:
        if fallback.is_file():
            return str(fallback)
    return None


MLX_TTS_FALLBACKS = (
    Path.home() / "projects" / "mlx-tts-lab" / ".venv" / "bin" / "mlx_audio.tts.generate",
)
MLX_STT_FALLBACKS = (
    Path.home() / "projects" / "mlx-tts-lab" / ".venv" / "bin" / "mlx_audio.stt.generate",
)


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=PROJECT_ROOT / ".env",
        env_file_encoding="utf-8",
        extra="ignore",
        case_sensitive=False,
    )

    # Primary LLM provider (API or local agent CLI)
    llm_provider: LLMProvider = "openai"
    llm_api_key: str = ""
    llm_base_url: str = "https://api.openai.com/v1"
    llm_model: str = "gpt-4o"

    # Optional per-stage overrides
    llm_audit_provider: str = ""
    llm_audit_model: str = ""
    llm_tutor_provider: str = ""
    llm_tutor_model: str = ""

    # Local agent CLI configuration
    codex_cli_bin: str = "codex"
    codex_extra_args: str = ""
    agy_cli_bin: str = "agy"
    agy_effort: str = "medium"
    agy_extra_args: str = ""
    claude_cli_bin: str = "claude"
    claude_extra_args: str = ""
    llm_custom_cli_cmd: str = ""

    # Optional local / HTTP TTS (e.g. Qwen3-TTS via mlx_audio or OpenAI speech API)
    tts_provider: TTSProvider = "disabled"
    tts_model: str = "mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit"
    tts_voice: str = ""
    tts_lang_code: str = "chinese"
    tts_instruct: str = ""
    tts_speed: float = 1.0
    tts_base_url: str = "http://127.0.0.1:8080/v1"
    tts_api_key: str = "local"
    tts_cli_bin: str = ""
    tts_custom_cli_cmd: str = ""

    # Optional STT fallback when a video has zero subtitles
    stt_provider: STTProvider = "openai_http"
    stt_model: str = ""
    stt_api_key: str = ""
    stt_base_url: str = ""
    stt_cli_bin: str = ""
    stt_language: str = ""
    stt_custom_cli_cmd: str = ""

    # Optional yt-dlp networking / anti-bot settings
    ytdlp_proxy: str = ""
    ytdlp_cookies_from_browser: str = ""

    # Runtime tuning (always bind 127.0.0.1 to avoid local proxy intercepting localhost)
    max_concurrent_modules: int = 3
    max_concurrent_courses: int = 2
    data_dir: str = "./data"
    backend_host: str = "127.0.0.1"
    backend_port: int = 8000

    # Pipeline defaults
    scene_threshold: float = 0.25
    fallback_interval_sec: int = 20
    phash_hamming_threshold: int = 6
    target_module_min_sec: int = 300
    target_module_max_sec: int = 480
    min_chapter_merge_sec: int = 90
    max_frames_per_module: int = 8
    llm_timeout_sec: int = 240
    tts_timeout_sec: int = 300

    @property
    def effective_audit_provider(self) -> str:
        val = self.llm_audit_provider.strip().lower()
        return val if val in ("openai", "codex", "agy", "claude", "custom_cli") else self.llm_provider

    @property
    def effective_tutor_provider(self) -> str:
        val = self.llm_tutor_provider.strip().lower()
        return val if val in ("openai", "codex", "agy", "claude", "custom_cli") else self.llm_provider

    @property
    def effective_audit_model(self) -> str:
        raw = self.llm_audit_model.strip()
        if raw:
            return raw
        # Only inherit llm_model automatically when using the same provider
        if self.effective_audit_provider == self.llm_provider:
            return self.llm_model.strip()
        return ""

    @property
    def effective_tutor_model(self) -> str:
        raw = self.llm_tutor_model.strip()
        if raw:
            return raw
        if self.effective_tutor_provider == self.llm_provider:
            return self.llm_model.strip()
        return ""

    @property
    def effective_stt_api_key(self) -> str:
        return self.stt_api_key.strip() or self.llm_api_key.strip()

    @property
    def effective_stt_base_url(self) -> str:
        return self.stt_base_url.strip() or self.llm_base_url.strip()

    @property
    def resolved_data_dir(self) -> Path:
        raw = Path(self.data_dir)
        return raw if raw.is_absolute() else (PROJECT_ROOT / raw).resolve()

    @property
    def courses_dir(self) -> Path:
        return self.resolved_data_dir / "courses"

    @property
    def db_path(self) -> Path:
        return self.resolved_data_dir / "tubetutor.db"

    @property
    def resolved_codex_bin(self) -> str | None:
        return resolve_cli_binary(self.codex_cli_bin, "codex")

    @property
    def resolved_agy_bin(self) -> str | None:
        return resolve_cli_binary(self.agy_cli_bin, "agy")

    @property
    def resolved_claude_bin(self) -> str | None:
        return resolve_cli_binary(self.claude_cli_bin, "claude")

    @property
    def resolved_mlx_tts_bin(self) -> str | None:
        return resolve_cli_binary(
            self.tts_cli_bin,
            "mlx_audio.tts.generate",
            MLX_TTS_FALLBACKS,
        )

    @property
    def resolved_mlx_stt_bin(self) -> str | None:
        return resolve_cli_binary(
            self.stt_cli_bin,
            "mlx_audio.stt.generate",
            MLX_STT_FALLBACKS,
        )

    def is_provider_configured(self, provider: str) -> bool:
        p = provider.strip().lower()
        if p == "openai":
            return bool(
                self.llm_api_key.strip()
                and self.llm_api_key.strip() != "your_api_key_here"
                and self.llm_base_url.strip()
                and self.llm_model.strip()
            )
        if p == "codex":
            return self.resolved_codex_bin is not None
        if p == "agy":
            return self.resolved_agy_bin is not None
        if p == "claude":
            return self.resolved_claude_bin is not None
        if p == "custom_cli":
            return bool(self.llm_custom_cli_cmd.strip())
        return False

    @property
    def llm_configured(self) -> bool:
        return self.is_provider_configured(self.llm_provider)

    @property
    def tts_configured(self) -> bool:
        if self.tts_provider == "disabled":
            return False
        if self.tts_provider == "openai_http":
            return bool(self.tts_base_url.strip() and self.tts_model.strip())
        if self.tts_provider == "mlx_cli":
            return bool(self.resolved_mlx_tts_bin and self.tts_model.strip())
        if self.tts_provider == "custom_cli":
            return bool(self.tts_custom_cli_cmd.strip())
        return False

    @property
    def stt_configured(self) -> bool:
        if not self.stt_model.strip() and self.stt_provider != "custom_cli":
            return False
        if self.stt_provider == "openai_http":
            return bool(
                self.stt_model.strip()
                and self.effective_stt_api_key
                and self.effective_stt_api_key != "your_api_key_here"
                and self.effective_stt_base_url
            )
        if self.stt_provider == "mlx_cli":
            return bool(self.resolved_mlx_stt_bin and self.stt_model.strip())
        if self.stt_provider == "custom_cli":
            return bool(self.stt_custom_cli_cmd.strip())
        return False

    def ensure_dirs(self) -> None:
        self.resolved_data_dir.mkdir(parents=True, exist_ok=True)
        self.courses_dir.mkdir(parents=True, exist_ok=True)

    def course_dir(self, course_id: str) -> Path:
        return self.courses_dir / course_id


@lru_cache(maxsize=1)
def get_settings() -> Settings:
    settings = Settings()
    settings.ensure_dirs()
    return settings
