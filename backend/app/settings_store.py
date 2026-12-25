"""Runtime Settings Store with .env seeding, secret masking, local provider auto-discovery & hot reload."""

from __future__ import annotations

import asyncio
import json
import logging
import os
import re
import shutil
import subprocess
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from app.config import MLX_STT_FALLBACKS, MLX_TTS_FALLBACKS, Settings, resolve_cli_binary
from app.db import Database, utc_now_iso
from app.schemas import (
    ApiConnectionIn,
    ApiConnectionOut,
    DiscoveredModel,
    LocalCliSettings,
    LocalDiscoveryResponse,
    LocalProviderStatus,
    ModelCategory,
    NetworkSettings,
    PedagogySettings,
    RuntimeSettingsIn,
    RuntimeSettingsOut,
    SlotBinding,
    ToolCheck,
)

logger = logging.getLogger(__name__)

_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[A-Za-z]|\r")
_SPINNER_LINE_RE = re.compile(r"^[\s⠋⠙⠹⠸⠼⠴⠦⠧⠇⠏]*(?:Fetching available models.*)?$")
_CODEX_EFFORT_RE = re.compile(r"model_reasoning_effort\s*=\s*['\"]?([a-zA-Z0-9_-]+)['\"]?")

_TTS_MODEL_RE = re.compile(r"(tts|speech|cosyvoice|fish-speech|kokoro|bark|eleven|f5-tts|voxcpm)", re.I)
_IMAGE_MODEL_RE = re.compile(
    r"(dall-e|gpt-image|imagen|flux|midjourney|sdxl|stable-diffusion|seedream|kolors|ideogram|nano-banana|recraft|wanx|z-image|gemini.*image)",
    re.I,
)
_STT_MODEL_RE = re.compile(r"(whisper|transcrib|asr|sensevoice|paraformer|stt)", re.I)

LOCAL_OLLAMA_URL = "http://127.0.0.1:11434/v1"
LOCAL_LMSTUDIO_URL = "http://127.0.0.1:1234/v1"
LOCAL_MLX_SERVER_URL = "http://127.0.0.1:8080/v1"


def classify_model_id(model_id: str) -> ModelCategory:
    mid = (model_id or "").strip()
    if _TTS_MODEL_RE.search(mid):
        return "tts"
    if _IMAGE_MODEL_RE.search(mid):
        return "image"
    if _STT_MODEL_RE.search(mid):
        return "stt"
    return "llm"


def mask_secret(secret: str) -> str:
    s = (secret or "").strip()
    if not s:
        return ""
    if len(s) <= 8:
        return "••••"
    return f"{s[:4]}••••{s[-4:]}"


def is_masked_value(value: str) -> bool:
    return "••••" in (value or "")


def is_local_loopback_url(url: str) -> bool:
    try:
        host = (urlparse(url).hostname or "").lower()
        return host in ("127.0.0.1", "localhost", "::1")
    except Exception:
        return False


def normalize_base_url(url: str) -> str:
    cleaned = (url or "").strip().rstrip("/")
    # Rewrite localhost -> 127.0.0.1 for local proxy safety on macOS
    if cleaned.startswith("http://localhost:") or cleaned == "http://localhost":
        cleaned = cleaned.replace("http://localhost", "http://127.0.0.1", 1)
    return cleaned


@dataclass
class InternalApiConnection:
    id: str
    name: str
    base_url: str
    api_key: str = ""
    enabled: bool = True
    models: list[dict[str, Any]] = field(default_factory=list)
    last_tested_at: str | None = None
    last_latency_ms: int | None = None

    def to_storage_dict(self) -> dict[str, Any]:
        return {
            "id": self.id,
            "name": self.name,
            "kind": "openai_compatible",
            "base_url": self.base_url,
            "api_key": self.api_key,
            "enabled": self.enabled,
            "models": self.models,
            "last_tested_at": self.last_tested_at,
            "last_latency_ms": self.last_latency_ms,
        }

    def to_public_out(self) -> ApiConnectionOut:
        return ApiConnectionOut(
            id=self.id,
            name=self.name,
            kind="openai_compatible",
            base_url=self.base_url,
            api_key_masked=mask_secret(self.api_key),
            has_api_key=bool(self.api_key.strip()),
            enabled=self.enabled,
            models=[DiscoveredModel(**m) for m in self.models],
            last_tested_at=self.last_tested_at,
            last_latency_ms=self.last_latency_ms,
        )


@dataclass
class RuntimeConfig:
    revision: int
    api_connections: list[InternalApiConnection]
    slots: dict[str, SlotBinding]
    network: NetworkSettings
    local_cli: LocalCliSettings
    pedagogy: PedagogySettings

    def get_connection(self, conn_id: str) -> InternalApiConnection | None:
        for c in self.api_connections:
            if c.id == conn_id:
                return c
        return None

    def to_storage_dict(self) -> dict[str, Any]:
        return {
            "api_connections": [c.to_storage_dict() for c in self.api_connections],
            "slots": {k: v.model_dump() for k, v in self.slots.items()},
            "network": self.network.model_dump(),
            "local_cli": self.local_cli.model_dump(),
            "pedagogy": self.pedagogy.model_dump(),
        }

    def to_public_out(self) -> RuntimeSettingsOut:
        return RuntimeSettingsOut(
            revision=self.revision,
            api_connections=[c.to_public_out() for c in self.api_connections],
            slots=self.slots,
            network=self.network,
            local_cli=self.local_cli,
            pedagogy=self.pedagogy,
        )

    def resolve_openai_credentials(self, source: str) -> tuple[str, str]:
        """Return (base_url, api_key) for an API connection ID or local HTTP endpoint."""
        if source == "local_ollama":
            return LOCAL_OLLAMA_URL, "ollama"
        if source == "local_lmstudio":
            return LOCAL_LMSTUDIO_URL, "lm-studio"
        conn = self.get_connection(source)
        if conn:
            return normalize_base_url(conn.base_url), conn.api_key or "EMPTY"
        return "", ""


def _default_slots_from_env(env: Settings) -> tuple[list[InternalApiConnection], dict[str, SlotBinding]]:
    conns: list[InternalApiConnection] = []
    api_conn_id = "api_env_default"

    if env.llm_api_key.strip() and env.llm_api_key.strip() != "your_api_key_here":
        conns.append(
            InternalApiConnection(
                id=api_conn_id,
                name="默认 OpenAI 兼容 API",
                base_url=normalize_base_url(env.llm_base_url),
                api_key=env.llm_api_key.strip(),
                enabled=True,
                models=[{"id": env.llm_model.strip(), "label": env.llm_model.strip(), "category": "llm"}]
                if env.llm_model.strip()
                else [],
            )
        )

    def _map_llm_provider(p: str) -> str:
        mapping = {
            "codex": "local_codex",
            "agy": "local_agy",
            "claude": "local_claude",
            "openai": api_conn_id,
            "custom_cli": "custom_cli",
        }
        return mapping.get(p, "local_codex")

    codex_effort = ""
    m_eff = _CODEX_EFFORT_RE.search(env.codex_extra_args or "")
    if m_eff:
        codex_effort = m_eff.group(1)

    primary_src = _map_llm_provider(env.llm_provider)
    audit_src = _map_llm_provider(env.effective_audit_provider)
    tutor_src = _map_llm_provider(env.effective_tutor_provider)

    if env.tts_provider == "mlx_cli":
        tts_slot = SlotBinding(
            source="local_mlx_tts",
            model=env.tts_model.strip(),
            voice=env.tts_voice.strip() or "Vivian",
            lang_code=env.tts_lang_code.strip() or "chinese",
            speed=env.tts_speed,
            instruct=env.tts_instruct.strip(),
            enabled=True,
        )
    elif env.tts_provider == "openai_http":
        tts_conn_id = "api_tts_env"
        conns.append(
            InternalApiConnection(
                id=tts_conn_id,
                name="本地/自定义 TTS HTTP",
                base_url=normalize_base_url(env.tts_base_url),
                api_key=env.tts_api_key.strip() or "local",
                enabled=True,
                models=[{"id": env.tts_model.strip(), "label": env.tts_model.strip(), "category": "tts"}]
                if env.tts_model.strip()
                else [],
            )
        )
        tts_slot = SlotBinding(
            source=tts_conn_id,
            model=env.tts_model.strip(),
            voice=env.tts_voice.strip(),
            lang_code=env.tts_lang_code.strip() or "chinese",
            speed=env.tts_speed,
            instruct=env.tts_instruct.strip(),
            enabled=True,
        )
    else:
        tts_slot = SlotBinding(
            source="local_mlx_tts",
            model=env.tts_model.strip(),
            voice="Vivian",
            lang_code="chinese",
            speed=1.0,
            enabled=False,
        )

    stt_slot = SlotBinding(
        source="local_mlx_stt" if env.stt_provider == "mlx_cli" else api_conn_id,
        model=env.stt_model.strip(),
        language=env.stt_language.strip(),
        enabled=bool(env.stt_model.strip()),
    )

    slots = {
        "lecture_llm": SlotBinding(
            source=primary_src,
            model=env.llm_model.strip(),
            reasoning_effort=(codex_effort or "high") if primary_src == "local_codex" else "",
            enabled=True,
        ),
        "audit_llm": SlotBinding(
            source=audit_src,
            model=env.effective_audit_model,
            reasoning_effort="medium" if audit_src == "local_codex" else "",
            enabled=True,
        ),
        "tutor_llm": SlotBinding(
            source=tutor_src,
            model=env.effective_tutor_model,
            reasoning_effort="medium" if tutor_src == "local_codex" else "",
            enabled=True,
        ),
        "tts": tts_slot,
        "image": (
            SlotBinding(source="local_codex", model=env.llm_model.strip() or "gpt-6.3-astra", reasoning_effort="medium", size="1024x1024", enabled=True)
            if env.llm_provider == "codex"
            else (
                SlotBinding(source="local_agy", model="nano-banana", size="1024x1024", enabled=True)
                if env.llm_provider == "agy"
                else SlotBinding(source="", model="", size="1024x1024", enabled=False)
            )
        ),
        "stt": stt_slot,
    }
    return conns, slots


def _config_from_storage(revision: int, raw: dict[str, Any], env: Settings) -> RuntimeConfig:
    conns: list[InternalApiConnection] = []
    for item in raw.get("api_connections") or []:
        if not isinstance(item, dict) or not item.get("id"):
            continue
        conns.append(
            InternalApiConnection(
                id=str(item["id"]),
                name=str(item.get("name") or item["id"]),
                base_url=normalize_base_url(str(item.get("base_url") or "")),
                api_key=str(item.get("api_key") or ""),
                enabled=bool(item.get("enabled", True)),
                models=list(item.get("models") or []),
                last_tested_at=item.get("last_tested_at"),
                last_latency_ms=item.get("last_latency_ms"),
            )
        )
    _, default_slots = _default_slots_from_env(env)
    raw_slots = raw.get("slots") or {}
    slots: dict[str, SlotBinding] = {}
    for key, fallback in default_slots.items():
        if key in raw_slots and isinstance(raw_slots[key], dict):
            slots[key] = SlotBinding(**raw_slots[key])
        else:
            slots[key] = fallback

    network = NetworkSettings(**(raw.get("network") or {}))
    local_cli = LocalCliSettings(**(raw.get("local_cli") or {}))
    pedagogy = PedagogySettings(**(raw.get("pedagogy") or {}))
    return RuntimeConfig(
        revision=revision,
        api_connections=conns,
        slots=slots,
        network=network,
        local_cli=local_cli,
        pedagogy=pedagogy,
    )


class SettingsManager:
    """Manages live runtime configuration with atomic hot-reload backed by SQLite."""

    def __init__(self, db: Database, env_settings: Settings) -> None:
        self.db = db
        self.env = env_settings
        self._agy_models_cache: tuple[float, list[DiscoveredModel]] | None = None
        self._config = self._load_or_seed()

    def _load_or_seed(self) -> RuntimeConfig:
        stored = self.db.get_app_settings()
        if stored:
            rev, raw = stored
            return _config_from_storage(rev, raw, self.env)
        conns, slots = _default_slots_from_env(self.env)
        codex_extra_clean = re.sub(
            r"-c\s+model_reasoning_effort\s*=\s*['\"]?[a-zA-Z0-9_-]+['\"]?",
            "",
            self.env.codex_extra_args or "",
        ).strip()
        cfg = RuntimeConfig(
            revision=1,
            api_connections=conns,
            slots=slots,
            network=NetworkSettings(
                ytdlp_proxy=self.env.ytdlp_proxy.strip(),
                ytdlp_cookies_from_browser=self.env.ytdlp_cookies_from_browser.strip(),
                max_concurrent_modules=self.env.max_concurrent_modules,
                llm_timeout_sec=self.env.llm_timeout_sec,
            ),
            local_cli=LocalCliSettings(
                codex_bin=self.env.codex_cli_bin,
                codex_extra_args=codex_extra_clean,
                agy_bin=self.env.agy_cli_bin,
                agy_extra_args=self.env.agy_extra_args,
                claude_bin=self.env.claude_cli_bin,
                claude_extra_args=self.env.claude_extra_args,
                mlx_tts_bin=self.env.tts_cli_bin,
                mlx_stt_bin=self.env.stt_cli_bin,
            ),
            pedagogy=PedagogySettings(generate_illustrations=True),
        )
        rev = self.db.save_app_settings(cfg.to_storage_dict())
        cfg.revision = rev
        return cfg

    def get_runtime(self) -> RuntimeConfig:
        return self._config

    def update_runtime(self, payload: RuntimeSettingsIn) -> RuntimeConfig:
        existing_map = {c.id: c for c in self._config.api_connections}
        new_conns: list[InternalApiConnection] = []
        for incoming in payload.api_connections:
            prev = existing_map.get(incoming.id)
            raw_key = (incoming.api_key or "").strip()
            if (not raw_key or is_masked_value(raw_key)) and prev:
                final_key = prev.api_key
            elif is_masked_value(raw_key):
                final_key = ""
            else:
                final_key = raw_key
            new_conns.append(
                InternalApiConnection(
                    id=incoming.id.strip(),
                    name=incoming.name.strip() or incoming.id.strip(),
                    base_url=normalize_base_url(incoming.base_url),
                    api_key=final_key,
                    enabled=incoming.enabled,
                    models=[m.model_dump() for m in incoming.models],
                    last_tested_at=incoming.last_tested_at or (prev.last_tested_at if prev else None),
                    last_latency_ms=incoming.last_latency_ms if incoming.last_latency_ms is not None else (prev.last_latency_ms if prev else None),
                )
            )

        # Ensure all 6 slot keys remain present
        slots = dict(self._config.slots)
        for key, binding in payload.slots.items():
            if key in ("lecture_llm", "audit_llm", "tutor_llm", "tts", "image", "stt"):
                slots[key] = binding

        new_cfg = RuntimeConfig(
            revision=self._config.revision + 1,
            api_connections=new_conns,
            slots=slots,
            network=payload.network,
            local_cli=payload.local_cli,
            pedagogy=payload.pedagogy,
        )
        new_rev = self.db.save_app_settings(new_cfg.to_storage_dict())
        new_cfg.revision = new_rev
        # Atomic swap
        self._config = new_cfg
        return new_cfg

    def is_slot_ready(self, slot_name: str, cfg: RuntimeConfig | None = None) -> bool:
        rc = cfg or self._config
        slot = rc.slots.get(slot_name)
        if not slot or not slot.enabled:
            return False
        src = slot.source.strip()
        if not src:
            return False
        if src == "local_codex":
            return resolve_cli_binary(rc.local_cli.codex_bin, "codex") is not None
        if src == "local_agy":
            return resolve_cli_binary(rc.local_cli.agy_bin, "agy") is not None
        if src == "local_claude":
            return resolve_cli_binary(rc.local_cli.claude_bin, "claude") is not None
        if src == "local_mlx_tts":
            return bool(resolve_cli_binary(rc.local_cli.mlx_tts_bin, "mlx_audio.tts.generate", MLX_TTS_FALLBACKS) and slot.model.strip())
        if src == "local_mlx_stt":
            return bool(resolve_cli_binary(rc.local_cli.mlx_stt_bin, "mlx_audio.stt.generate", MLX_STT_FALLBACKS) and slot.model.strip())
        if src in ("local_ollama", "local_lmstudio"):
            return bool(slot.model.strip())
        if src == "custom_cli":
            return bool(self.env.llm_custom_cli_cmd.strip())
        conn = rc.get_connection(src)
        return bool(conn and conn.enabled and conn.base_url.strip() and slot.model.strip())

    def to_effective_settings(self, cfg: RuntimeConfig | None = None) -> Settings:
        """Build a Settings view aligned with live runtime network/CLI options for extractor."""
        rc = cfg or self._config
        stt = rc.slots.get("stt") or SlotBinding()
        return self.env.model_copy(
            update={
                "ytdlp_proxy": rc.network.ytdlp_proxy,
                "ytdlp_cookies_from_browser": rc.network.ytdlp_cookies_from_browser,
                "max_concurrent_modules": max(1, min(8, rc.network.max_concurrent_modules)),
                "llm_timeout_sec": max(30, rc.network.llm_timeout_sec),
                "codex_cli_bin": rc.local_cli.codex_bin,
                "agy_cli_bin": rc.local_cli.agy_bin,
                "claude_cli_bin": rc.local_cli.claude_bin,
                "tts_cli_bin": rc.local_cli.mlx_tts_bin,
                "stt_cli_bin": rc.local_cli.mlx_stt_bin,
                "stt_provider": "mlx_cli" if stt.source == "local_mlx_stt" else "openai_http",
                "stt_model": stt.model if stt.enabled else "",
                "stt_language": stt.language,
            }
        )

    # ---------------- Local Provider Auto-Discovery ----------------

    def _tool_version(self, bin_path: str | None, args: tuple[str, ...] = ("--version",)) -> str | None:
        if not bin_path:
            return None
        try:
            proc = subprocess.run([bin_path, *args], capture_output=True, text=True, timeout=5, check=False)
            lines = (proc.stdout or proc.stderr or "").strip().splitlines()
            return lines[0][:80] if lines else None
        except Exception:
            return None

    def _discover_codex(self, rc: RuntimeConfig) -> LocalProviderStatus:
        bin_path = resolve_cli_binary(rc.local_cli.codex_bin, "codex")
        if not bin_path:
            return LocalProviderStatus(
                id="local_codex", name="Codex CLI", kind="cli",
                available=False, status="missing", detail="未在本机 PATH 中检测到 codex 命令",
            )
        ver = self._tool_version(bin_path)
        models: list[DiscoveredModel] = []
        cache_path = Path.home() / ".codex" / "models_cache.json"
        if cache_path.is_file():
            try:
                data = json.loads(cache_path.read_text(encoding="utf-8"))
                for m in data.get("models") or []:
                    slug = m.get("slug") or m.get("id")
                    if not slug:
                        continue
                    efforts = [
                        e.get("effort") if isinstance(e, dict) else str(e)
                        for e in (m.get("supported_reasoning_levels") or [])
                    ]
                    models.append(
                        DiscoveredModel(
                            id=str(slug),
                            label=str(m.get("display_name") or slug),
                            category="llm",
                            efforts=[e for e in efforts if e],
                            modalities=[str(x) for x in (m.get("input_modalities") or [])],
                        )
                    )
            except Exception as exc:
                logger.warning("Failed parsing codex models_cache.json: %s", exc)
        return LocalProviderStatus(
            id="local_codex",
            name="Codex CLI",
            kind="cli",
            available=True,
            status="ready",
            path=bin_path,
            version=ver,
            detail=f"检测到 {len(models)} 个可用模型（免 API Key，原生多模态传图）" if models else "已安装（可直接复用本机登录态）",
            models=models,
        )

    def _discover_agy(self, rc: RuntimeConfig) -> LocalProviderStatus:
        bin_path = resolve_cli_binary(rc.local_cli.agy_bin, "agy")
        if not bin_path:
            return LocalProviderStatus(
                id="local_agy", name="Antigravity CLI (agy)", kind="cli",
                available=False, status="missing", detail="未在本机 PATH 中检测到 agy 命令",
            )
        ver = self._tool_version(bin_path)
        now = time.monotonic()
        models: list[DiscoveredModel] = []
        if self._agy_models_cache and (now - self._agy_models_cache[0]) < 120:
            models = self._agy_models_cache[1]
        else:
            try:
                proc = subprocess.run([bin_path, "models"], capture_output=True, text=True, timeout=12, check=False)
                clean_out = _ANSI_RE.sub("", proc.stdout or "")
                for line in clean_out.splitlines():
                    line = line.strip()
                    if not line or _SPINNER_LINE_RE.match(line):
                        continue
                    parts = re.split(r"\t+|\s{2,}", line, maxsplit=1)
                    if parts and re.fullmatch(r"[a-zA-Z0-9._:-]+", parts[0]):
                        slug = parts[0]
                        label = parts[1].strip() if len(parts) > 1 else slug
                        models.append(DiscoveredModel(id=slug, label=label, category="llm", modalities=["text", "image"]))
                if models:
                    self._agy_models_cache = (now, models)
            except Exception as exc:
                logger.warning("Failed listing agy models: %s", exc)
        # Always expose Antigravity's built-in Nano Banana image generator for the Image slot
        agy_all_models = [
            DiscoveredModel(
                id="nano-banana",
                label="Nano Banana（Antigravity 内置生图）",
                category="image",
                modalities=["image"],
            ),
            *models,
        ]
        return LocalProviderStatus(
            id="local_agy",
            name="Antigravity CLI (agy)",
            kind="cli",
            available=True,
            status="ready",
            path=bin_path,
            version=ver,
            detail=f"检测到 {len(models)} 个对话/视觉模型 + Nano Banana 内置生图" if models else "已安装（含 Nano Banana 内置生图）",
            models=agy_all_models,
        )

    def _discover_claude(self, rc: RuntimeConfig) -> LocalProviderStatus:
        bin_path = resolve_cli_binary(rc.local_cli.claude_bin, "claude")
        if not bin_path:
            return LocalProviderStatus(
                id="local_claude", name="Claude Code CLI", kind="cli",
                available=False, status="missing", detail="未在本机检测到 claude 命令",
            )
        ver = self._tool_version(bin_path)
        return LocalProviderStatus(
            id="local_claude",
            name="Claude Code CLI",
            kind="cli",
            available=True,
            status="ready",
            path=bin_path,
            version=ver,
            detail="已安装（复用本机 Claude Code 登录态）",
            models=[DiscoveredModel(id="default", label="默认模型", category="llm", modalities=["text", "image"])],
        )

    def _scan_hf_tts_models(self) -> list[DiscoveredModel]:
        hub_dir = Path.home() / ".cache" / "huggingface" / "hub"
        if not hub_dir.is_dir():
            return []
        found: list[DiscoveredModel] = []
        for entry in sorted(hub_dir.iterdir()):
            name = entry.name
            if not name.startswith("models--"):
                continue
            repo_id = name[len("models--") :].replace("--", "/")
            if not re.search(r"tts|qwen3-tts|kokoro|cosyvoice|f5-tts", repo_id, re.I):
                continue
            voices: list[str] = []
            langs: list[str] = []
            for cfg_path in entry.glob("snapshots/*/config.json"):
                try:
                    data = json.loads(cfg_path.read_text(encoding="utf-8"))
                    tc = data.get("talker_config", data)
                    raw_spk = list((tc.get("spk_id") or {}).keys())
                    voices = [v.title().replace("_", "_") if "_" not in v else "_".join(p.title() for p in v.split("_")) for v in raw_spk]
                    langs = list((tc.get("codec_language_id") or {}).keys())
                    break
                except Exception:
                    continue
            found.append(
                DiscoveredModel(
                    id=repo_id,
                    label=f"{repo_id.split('/')[-1]}（本地已缓存）",
                    category="tts",
                    voices=voices,
                    languages=langs,
                )
            )
        return found

    def _scan_hf_stt_models(self) -> list[DiscoveredModel]:
        hub_dir = Path.home() / ".cache" / "huggingface" / "hub"
        if not hub_dir.is_dir():
            return []
        found: list[DiscoveredModel] = []
        for entry in sorted(hub_dir.iterdir()):
            if not entry.name.startswith("models--"):
                continue
            repo_id = entry.name[len("models--") :].replace("--", "/")
            if re.search(r"whisper|sensevoice|paraformer|asr", repo_id, re.I):
                found.append(DiscoveredModel(id=repo_id, label=repo_id.split("/")[-1], category="stt"))
        return found

    async def _probe_local_http(
        self,
        *,
        provider_id: str,
        name: str,
        base_url: str,
        default_cat: ModelCategory | None = None,
    ) -> LocalProviderStatus:
        try:
            async with httpx.AsyncClient(timeout=1.5, trust_env=False) as client:
                resp = await client.get(f"{base_url.rstrip('/')}/models")
                if resp.status_code == 200:
                    payload = resp.json()
                    models: list[DiscoveredModel] = []
                    for item in payload.get("data") or []:
                        mid = str(item.get("id") or "").strip()
                        if not mid:
                            continue
                        models.append(
                            DiscoveredModel(
                                id=mid,
                                label=mid,
                                category=default_cat or classify_model_id(mid),
                            )
                        )
                    return LocalProviderStatus(
                        id=provider_id,
                        name=name,
                        kind="local_http",
                        available=True,
                        status="ready",
                        base_url=base_url,
                        server_running=True,
                        detail=f"运行中，发现 {len(models)} 个模型",
                        models=models,
                    )
        except Exception:
            pass
        return LocalProviderStatus(
            id=provider_id,
            name=name,
            kind="local_http",
            available=False,
            status="offline",
            base_url=base_url,
            server_running=False,
            detail=f"未检测到 {base_url} 服务启动",
        )

    async def discover_all(self) -> LocalDiscoveryResponse:
        rc = self._config
        codex_t = asyncio.to_thread(self._discover_codex, rc)
        agy_t = asyncio.to_thread(self._discover_agy, rc)
        claude_t = asyncio.to_thread(self._discover_claude, rc)
        tts_models_t = asyncio.to_thread(self._scan_hf_tts_models)
        stt_models_t = asyncio.to_thread(self._scan_hf_stt_models)
        ollama_t = self._probe_local_http(provider_id="local_ollama", name="Ollama (本地)", base_url=LOCAL_OLLAMA_URL)
        lmstudio_t = self._probe_local_http(provider_id="local_lmstudio", name="LM Studio (本地)", base_url=LOCAL_LMSTUDIO_URL)
        mlx_http_t = self._probe_local_http(
            provider_id="local_mlx_http",
            name="mlx_audio.server",
            base_url=LOCAL_MLX_SERVER_URL,
            default_cat="tts",
        )

        codex, agy, claude, tts_models, stt_models, ollama, lmstudio, mlx_http = await asyncio.gather(
            codex_t, agy_t, claude_t, tts_models_t, stt_models_t, ollama_t, lmstudio_t, mlx_http_t
        )

        tts_bin = resolve_cli_binary(rc.local_cli.mlx_tts_bin, "mlx_audio.tts.generate", MLX_TTS_FALLBACKS)
        mlx_tts = LocalProviderStatus(
            id="local_mlx_tts",
            name="本地 Qwen3-TTS (mlx_audio)",
            kind="local_tts",
            available=bool(tts_bin),
            status="ready" if tts_bin and tts_models else ("offline" if tts_bin else "missing"),
            path=tts_bin,
            version="mlx-audio" if tts_bin else None,
            server_running=mlx_http.server_running,
            detail=(
                f"已检测到 {len(tts_models)} 个本地缓存语音模型"
                + ("（且 8080 HTTP 服务在线）" if mlx_http.server_running else "（CLI 直调模式）")
                if tts_bin
                else "未找到 mlx_audio.tts.generate"
            ),
            models=tts_models,
        )

        stt_bin = resolve_cli_binary(rc.local_cli.mlx_stt_bin, "mlx_audio.stt.generate", MLX_STT_FALLBACKS)
        mlx_stt = LocalProviderStatus(
            id="local_mlx_stt",
            name="本地 MLX 语音转写 (STT)",
            kind="local_stt",
            available=bool(stt_bin),
            status="ready" if stt_bin else "missing",
            path=stt_bin,
            version="mlx-audio" if stt_bin else None,
            detail=f"已检测到 {len(stt_models)} 个本地 ASR 模型" if stt_bin else "未找到 mlx_audio.stt.generate",
            models=stt_models,
        )

        tools = [
            ToolCheck(name="ffmpeg", available=shutil.which("ffmpeg") is not None, path=shutil.which("ffmpeg")),
            ToolCheck(name="ffprobe", available=shutil.which("ffprobe") is not None, path=shutil.which("ffprobe")),
        ]
        try:
            import yt_dlp.version

            tools.append(ToolCheck(name="yt-dlp", available=True, path="python:yt_dlp", version=yt_dlp.version.__version__))
        except Exception:
            tools.append(ToolCheck(name="yt-dlp", available=shutil.which("yt-dlp") is not None, path=shutil.which("yt-dlp")))

        return LocalDiscoveryResponse(
            providers=[codex, agy, claude, mlx_tts, mlx_stt, ollama, lmstudio],
            tools=tools,
        )


async def fetch_openai_models(base_url: str, api_key: str) -> tuple[bool, int, list[DiscoveredModel], str | None]:
    """Call GET {base_url}/models and classify returned models into llm/tts/image/stt."""
    url = normalize_base_url(base_url)
    if not url or not (url.startswith("http://") or url.startswith("https://")):
        return False, 0, [], "Base URL 必须以 http:// 或 https:// 开头"
    headers = {}
    if api_key and api_key.strip() and api_key.strip() != "EMPTY":
        headers["Authorization"] = f"Bearer {api_key.strip()}"

    start = time.monotonic()
    try:
        async with httpx.AsyncClient(timeout=15.0, trust_env=not is_local_loopback_url(url)) as client:
            resp = await client.get(f"{url}/models", headers=headers)
        latency_ms = int((time.monotonic() - start) * 1000)
        if resp.status_code >= 400:
            return False, latency_ms, [], f"HTTP {resp.status_code}: {resp.text[:240]}"
        payload = resp.json()
        raw_items = payload.get("data") if isinstance(payload, dict) else (payload if isinstance(payload, list) else [])
        models: list[DiscoveredModel] = []
        seen: set[str] = set()
        for item in raw_items or []:
            mid = str(item.get("id") if isinstance(item, dict) else item).strip()
            if not mid or mid in seen:
                continue
            seen.add(mid)
            models.append(DiscoveredModel(id=mid, label=mid, category=classify_model_id(mid)))
        models.sort(key=lambda m: (m.category, m.id))
        return True, latency_ms, models, None
    except Exception as exc:
        latency_ms = int((time.monotonic() - start) * 1000)
        return False, latency_ms, [], str(exc)
