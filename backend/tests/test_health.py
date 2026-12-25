"""Tests for enhanced /api/health endpoint: image slot, friendly labels, missing deps & warnings."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Database
from app.main import create_app
from app.pipeline.image_gen import ImageService
from app.pipeline.llm import LLMClient
from app.pipeline.runner import PipelineManager
from app.pipeline.tts import TTSService
from app.schemas import RuntimeSettingsIn, SlotBinding, ToolCheck
from app.settings_store import SettingsManager


def _setup_test_app(tmp_path: Path):
    settings = Settings(
        data_dir=str(tmp_path / "data"),
        llm_provider="codex",
        tts_provider="disabled",
    )
    settings.ensure_dirs()
    app = create_app()
    db = Database(settings.db_path)
    settings_manager = SettingsManager(db, settings)
    llm = LLMClient(settings=settings, settings_manager=settings_manager)
    tts = TTSService(settings, settings_manager=settings_manager)
    image_service = ImageService(settings_manager)
    pipeline = PipelineManager(
        db,
        settings,
        llm,
        settings_manager=settings_manager,
        image_service=image_service,
    )

    app.state.settings = settings
    app.state.settings_manager = settings_manager
    app.state.db = db
    app.state.llm = llm
    app.state.tts = tts
    app.state.image_service = image_service
    app.state.pipeline = pipeline
    return app, settings_manager


def _mock_check_tool_factory(missing: set[str]):
    def _fake(name: str, bin_path: str | None, version_args: tuple[str, ...] = ("--version",)) -> ToolCheck:
        if name in missing:
            return ToolCheck(name=name, available=False, path=None, version=None)
        return ToolCheck(name=name, available=True, path=f"/usr/local/bin/{name}", version="1.0.0")

    return _fake


def test_health_includes_image_and_friendly_labels(tmp_path: Path) -> None:
    app, _ = _setup_test_app(tmp_path)
    client = TestClient(app)

    with (
        patch("app.routers.health._check_tool", side_effect=_mock_check_tool_factory(set())),
        patch("app.settings_store.resolve_cli_binary", return_value="/usr/local/bin/codex"),
    ):
        res = client.get("/api/health")

    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["health_level"] == "ok"
    assert data["llm_provider"] == "local_codex"
    assert data["llm_provider_label"] == "Codex CLI"
    assert data["llm_audit_provider_label"] == "Codex CLI"
    assert data["llm_tutor_provider_label"] == "Codex CLI"
    assert data["image_provider"] == "local_codex"
    assert data["image_provider_label"] == "Codex CLI"
    assert data["image_configured"] is True
    assert bool(data["image_model"]) is True

    deps = {d["id"]: d for d in data["dependencies"]}
    assert deps["ffmpeg"]["required"] is True
    assert deps["yt-dlp"]["required"] is True
    assert deps["codex"]["required"] is True
    assert deps["claude"]["required"] is False


def test_health_missing_ffmpeg_triggers_error_and_install_guide(tmp_path: Path) -> None:
    app, _ = _setup_test_app(tmp_path)
    client = TestClient(app)

    with (
        patch("app.routers.health._check_tool", side_effect=_mock_check_tool_factory({"ffmpeg", "ffprobe"})),
        patch("app.settings_store.resolve_cli_binary", return_value="/usr/local/bin/codex"),
    ):
        res = client.get("/api/health")

    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is False
    assert data["health_level"] == "error"
    issue_codes = {i["code"]: i for i in data["issues"]}
    assert "missing_ffmpeg" in issue_codes
    assert issue_codes["missing_ffmpeg"]["severity"] == "error"
    assert bool(issue_codes["missing_ffmpeg"]["install_cmd"]) is True


def test_health_image_disabled_triggers_warn(tmp_path: Path) -> None:
    app, mgr = _setup_test_app(tmp_path)
    rc = mgr.get_runtime()
    new_slots = dict(rc.slots)
    new_slots["image"] = SlotBinding(source="", model="", size="1024x1024", enabled=False)
    pedagogy = rc.pedagogy.model_copy(update={"generate_illustrations": True})
    mgr.update_runtime(
        RuntimeSettingsIn(
            api_connections=[],
            slots=new_slots,
            network=rc.network,
            local_cli=rc.local_cli,
            pedagogy=pedagogy,
        )
    )

    client = TestClient(app)
    with (
        patch("app.routers.health._check_tool", side_effect=_mock_check_tool_factory(set())),
        patch("app.settings_store.resolve_cli_binary", return_value="/usr/local/bin/codex"),
    ):
        res = client.get("/api/health")

    assert res.status_code == 200
    data = res.json()
    assert data["ok"] is True
    assert data["health_level"] == "warn"
    assert data["image_configured"] is False
    assert data["image_provider_label"] == "未配置"
    issue_codes = {i["code"]: i for i in data["issues"]}
    assert "missing_image_model" in issue_codes
    assert issue_codes["missing_image_model"]["severity"] == "warn"
