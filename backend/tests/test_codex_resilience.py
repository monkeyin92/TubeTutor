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


@pytest.mark.asyncio
async def test_dynamic_concurrency_gate_tracks_live_limit() -> None:
    from app.pipeline.llm import _DynamicConcurrencyGate

    limit_box = [1]
    gate = _DynamicConcurrencyGate(lambda: limit_box[0])
    active = 0
    max_seen = 0

    async def worker():
        nonlocal active, max_seen
        async with gate:
            active += 1
            max_seen = max(max_seen, active)
            await asyncio.sleep(0.05)
            active -= 1

    # With limit=1, tasks run strictly serially
    await asyncio.gather(worker(), worker())
    assert max_seen == 1

    # Bump limit live to 2 without recreating gate
    limit_box[0] = 2
    max_seen = 0
    await asyncio.gather(worker(), worker())
    assert max_seen == 2


@pytest.mark.asyncio
async def test_image_service_generates_illustrations_concurrently(tmp_path: Path) -> None:
    settings = Settings(data_dir=str(tmp_path / "data"), llm_provider="codex")
    settings.ensure_dirs()
    db = Database(settings.db_path)
    mgr = SettingsManager(db, settings)
    img_svc = ImageService(mgr)

    active = 0
    max_seen = 0

    async def fake_generate_bytes(*, prompt: str, binding_override=None):
        nonlocal active, max_seen
        active += 1
        max_seen = max(max_seen, active)
        await asyncio.sleep(0.06 if "first" in prompt else 0.03)
        active -= 1
        return (b"\x89PNG\r\n\x1a\n" + prompt.encode("utf-8"), "image/png")

    with (
        patch.object(img_svc, "ensure_ready", return_value=None),
        patch.object(img_svc, "generate_bytes", side_effect=fake_generate_bytes),
    ):
        saved = await img_svc.generate_for_module(
            course_id="c1",
            course_dir=tmp_path / "c1",
            illustrations=[
                {"title": "figA", "caption": "图 A", "prompt": "first prompt"},
                {"title": "figB", "caption": "图 B", "prompt": "second prompt"},
            ],
        )

    assert max_seen == 2
    assert [s["title"] for s in saved] == ["figA", "figB"]
    assert all((tmp_path / "c1" / "generated_images" / s["filename"]).is_file() for s in saved)


@pytest.mark.asyncio
async def test_run_single_module_parallelizes_illustrations_and_audit(tmp_path: Path) -> None:
    settings = Settings(data_dir=str(tmp_path / "data"), llm_provider="codex")
    settings.ensure_dirs()
    db = Database(settings.db_path)
    mgr = SettingsManager(db, settings)
    llm = LLMClient(settings=settings, settings_manager=mgr)
    img = ImageService(mgr)
    pipe = PipelineManager(db, settings, llm, settings_manager=mgr, image_service=img)

    cid = "par-mod-001"
    db.create_course(
        course_id=cid,
        youtube_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        youtube_id="dQw4w9WgXcQ",
        title="并行测试",
    )
    mods = db.upsert_modules(
        cid,
        [{"module_index": 0, "title": "核心概念", "start_sec": 0.0, "end_sec": 60.0, "segments": [], "frame_filenames": []}],
    )
    mid = mods[0]["id"]

    active = 0
    max_seen = 0

    async def fake_pass1(**kwargs):
        return {
            "title": "核心概念",
            "tldr_hook": "开场",
            "learning_objectives": ["目标1"],
            "estimated_minutes": 5,
            "pass1_markdown": "## 原理\n\n正文内容。",
            "illustrations": [{"title": "图1", "caption": "示意图", "prompt": "diagram", "insert_after_heading": "原理"}],
            "key_concepts": [],
            "quizzes": [],
            "practice_labs": [],
        }

    async def fake_illus(**kwargs):
        nonlocal active, max_seen
        active += 1
        max_seen = max(max_seen, active)
        await asyncio.sleep(0.06)
        active -= 1
        return [
            {
                "filename": "illus_demo.png",
                "url": f"/api/courses/{cid}/assets/illus_demo.png",
                "title": "图1",
                "caption": "示意图",
                "insert_after_heading": "原理",
            }
        ]

    async def fake_audit(**kwargs):
        nonlocal active, max_seen
        active += 1
        max_seen = max(max_seen, active)
        await asyncio.sleep(0.06)
        active -= 1
        return {
            "lecture_markdown": "## 原理\n\n正文内容。\n\n> 审计补充：边界条件说明。",
            "audit_status": "supplemented",
            "audit_summary": "补充 1 处",
            "audit_omissions": [],
        }

    with (
        patch("app.pipeline.runner.generate_module_pass1", side_effect=fake_pass1),
        patch.object(img, "generate_for_module", side_effect=fake_illus),
        patch("app.pipeline.runner.audit_module_pass2", side_effect=fake_audit),
    ):
        final_mod = await pipe._run_single_module(
            course_id=cid,
            course_title="并行测试",
            module_id=mid,
            frames_dir=tmp_path / "data" / "courses" / cid / "frames",
        )

    assert max_seen == 2
    assert final_mod["status"] == "completed"
    assert final_mod["audit_status"] == "supplemented"
    assert "审计补充" in final_mod["lecture_markdown"]
    assert "illus_demo.png" in final_mod["lecture_markdown"]
    assert "illus_demo.png" in final_mod["pass1_markdown"]
