"""Unit tests for lean MCP-free codex CLI invocation, timeout step-down retry, and resilient module gather."""

from __future__ import annotations

import asyncio
from pathlib import Path
from unittest.mock import AsyncMock, patch

import pytest

from app.config import Settings
from app.db import Database
from app.pipeline.image_gen import ImageService
from app.pipeline.llm import LLMClient, LLMError
from app.pipeline.runner import PipelineManager
from app.settings_store import SettingsManager


@pytest.mark.asyncio
async def test_codex_cli_uses_lean_flags_and_steps_down_on_timeout() -> None:
    settings = Settings(llm_provider="codex", max_concurrent_modules=2)
    client = LLMClient(settings=settings)
    recorded_cmds: list[list[str]] = []

    async def fake_run(cmd, *, stdin_text=None, cwd=None, timeout_sec=None):
        recorded_cmds.append(list(cmd))
        if len(recorded_cmds) == 1:
            raise LLMError(f"本地 CLI 调用超时（超过 {timeout_sec} 秒）：{cmd[0]}")
        out_idx = cmd.index("-o") + 1
        Path(cmd[out_idx]).write_text('{"ok": true}', encoding="utf-8")
        return 0, "", ""

    with patch.object(client, "_run_subprocess", side_effect=fake_run):
        res = await client._call_codex_cli(
            bin_path="/usr/local/bin/codex",
            model="gpt-6.3-astra",
            reasoning_effort="max",
            extra_args="",
            timeout=60,
            system_prompt="sys",
            user_text="hello",
            image_items=[],
            expect_json=True,
        )

    assert res == '{"ok": true}'
    assert len(recorded_cmds) == 2

    first_cmd, second_cmd = recorded_cmds
    for flag in ("--ephemeral", "--no-subagents", "--ignore-user-config", "--ignore-rules", "--color", "never"):
        assert flag in first_cmd
    assert 'approval_policy="never"' in first_cmd
    assert "model_reasoning_effort=max" in first_cmd
    assert "model_reasoning_effort=high" in second_cmd


@pytest.mark.asyncio
async def test_run_course_lets_sibling_modules_finish_on_single_failure(tmp_path: Path) -> None:
    settings = Settings(
        data_dir=str(tmp_path / "data"),
        llm_provider="codex",
        max_concurrent_modules=2,
    )
    settings.ensure_dirs()
    db = Database(settings.db_path)
    mgr = SettingsManager(db, settings)
    llm = LLMClient(settings=settings, settings_manager=mgr)
    img = ImageService(mgr)
    pipe = PipelineManager(db, settings, llm, settings_manager=mgr, image_service=img)

    cid = "resil-course-001"
    db.create_course(
        course_id=cid,
        youtube_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        youtube_id="dQw4w9WgXcQ",
        title="并发容错测试",
    )
    mods = db.upsert_modules(
        cid,
        [
            {"module_index": 0, "title": "第 1 节", "start_sec": 0.0, "end_sec": 60.0, "segments": [], "frame_filenames": []},
            {"module_index": 1, "title": "第 2 节", "start_sec": 60.0, "end_sec": 120.0, "segments": [], "frame_filenames": []},
        ],
    )
    m0_id, m1_id = mods[0]["id"], mods[1]["id"]

    async def fake_extract(**kwargs):
        return {
            "metadata": {
                "title": "并发容错测试",
                "channel": "Test",
                "thumbnail_url": "",
                "duration_sec": 120.0,
                "chapters": [],
            },
            "segments": [],
            "subtitle_source": "manual:en",
            "has_zh_subtitles": False,
            "frames": [],
            "raw_video_exists": False,
            "raw_video_size_bytes": 0,
        }

    async def fake_single_module(*, course_id, course_title, module_id, frames_dir, update_course_progress=False, force_regenerate=False):
        if module_id == m0_id:
            db.update_module(m0_id, status="failed", error_message="模拟单节超时")
            raise LLMError("模拟单节超时")
        await asyncio.sleep(0.05)
        db.update_module(m1_id, status="completed", lecture_markdown="## 第 2 节完成", audit_status="passed")
        return db.get_module(course_id, m1_id)

    with (
        patch("app.pipeline.runner.extract_course_media", side_effect=fake_extract),
        patch.object(pipe, "_llm_ready", return_value=True),
        patch.object(img, "ensure_ready", return_value=None),
        patch.object(pipe, "_run_single_module", side_effect=fake_single_module),
    ):
        with pytest.raises(RuntimeError, match="第 1 节"):
            await pipe._run_course(cid)

    refreshed = {m["id"]: m for m in db.list_modules(cid)}
    assert refreshed[m0_id]["status"] == "failed"
    assert refreshed[m1_id]["status"] == "completed"
    assert refreshed[m1_id]["lecture_markdown"] == "## 第 2 节完成"
