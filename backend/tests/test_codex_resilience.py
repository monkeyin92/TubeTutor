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


@pytest.mark.asyncio
@pytest.mark.parametrize("initial_effort,expected_retry", [("medium", "low"), ("low", "low"), ("", "low")])
async def test_codex_cli_steps_down_medium_to_low_and_retries_low_on_timeout(
    initial_effort: str,
    expected_retry: str,
) -> None:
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
            reasoning_effort=initial_effort,
            extra_args="",
            timeout=60,
            system_prompt="sys",
            user_text="hello",
            image_items=[],
            expect_json=True,
        )

    assert res == '{"ok": true}'
    assert len(recorded_cmds) == 2
    if initial_effort:
        assert f"model_reasoning_effort={initial_effort}" in recorded_cmds[0]
    else:
        assert not any(arg.startswith("model_reasoning_effort=") for arg in recorded_cmds[0])
    assert f"model_reasoning_effort={expected_retry}" in recorded_cmds[1]


@pytest.mark.asyncio
async def test_pass3_uses_compact_prompt_and_low_reasoning_effort() -> None:
    from app.pipeline.generator import generate_course_pass3

    modules = [
        {
            "module_index": i,
            "title": f"第 {i + 1} 节：智能体系统设计与实践模块标题",
            "tldr_hook": "这是一段用于测试截断长度的开场导读钩子说明内容。" * 6,
            "key_concepts": [
                {
                    "term": f"核心概念{i}_{j}",
                    "english_term": f"Core Concept {i}-{j}",
                    "definition": "这是一段很长的详细概念定义文本用于模拟大型讲座中的冗长词条描述。" * 5,
                }
                for j in range(12)
            ],
        }
        for i in range(15)
    ]

    captured: dict[str, object] = {}

    async def fake_chat_json(**kwargs):
        captured.update(kwargs)
        return {
            "overview_markdown": "## 导读\n\n课程主线清晰。",
            "knowledge_map": {
                "title": "全课知识脉络",
                "groups": [
                    {
                        "name": "阶段 1",
                        "nodes": [{"title": "入口", "summary": "概要", "module_index": 0}],
                    }
                ],
            },
            "glossary": [
                {
                    "term": "智能体",
                    "english_term": "Agent",
                    "definition": "可感知并行动的系统",
                    "module_ids": [0, 1],
                }
            ],
        }

    settings = Settings(llm_provider="codex")
    llm = LLMClient(settings=settings)
    with patch.object(llm, "chat_json", side_effect=fake_chat_json):
        result = await generate_course_pass3(
            llm=llm,
            course={"title": "Stanford CS329Z Lecture 1"},
            modules=modules,
        )

    assert captured["stage"] == "audit"
    assert captured["reasoning_effort_override"] == "low"
    user_text = str(captured["user_text"])
    assert len(user_text) < 10000
    assert "核心概念0_4" in user_text
    assert "核心概念0_5" not in user_text
    assert "…" in user_text
    assert result["overview_markdown"]
    assert result["knowledge_map"]["groups"]
    assert len(result["glossary"]) == 1


@pytest.mark.asyncio
async def test_image_gen_codex_retries_at_low_on_timeout(tmp_path: Path) -> None:
    from app.pipeline.image_gen import ImageGenError
    from app.schemas import SlotBinding

    settings = Settings(data_dir=str(tmp_path / "data"), llm_provider="codex")
    settings.ensure_dirs()
    db = Database(settings.db_path)
    mgr = SettingsManager(db, settings)
    img_svc = ImageService(mgr)
    recorded_cmds: list[list[str]] = []

    async def fake_run_cli(cmd, *, stdin_text=None, cwd=None, timeout_sec=180):
        from PIL import Image

        recorded_cmds.append(list(cmd))
        if len(recorded_cmds) == 1:
            raise ImageGenError(f"本地生图 CLI 超时（超过 {timeout_sec} 秒）")
        target = Path(cwd) / "generated.png"
        Image.new("RGB", (64, 64), (20, 72, 168)).save(target, format="PNG")
        out_idx = cmd.index("-o") + 1
        Path(cmd[out_idx]).write_text(str(target), encoding="utf-8")
        return 0, str(target), ""

    slot = SlotBinding(source="local_codex", model="gpt-6.3-astra", reasoning_effort="medium", enabled=True)
    with (
        patch("app.pipeline.image_gen.resolve_cli_binary", return_value="/usr/local/bin/codex"),
        patch.object(img_svc, "_run_cli", side_effect=fake_run_cli),
    ):
        data, mime = await img_svc._generate_via_codex("a clean diagram", slot)

    assert len(recorded_cmds) == 2
    assert "model_reasoning_effort=medium" in recorded_cmds[0]
    assert "model_reasoning_effort=low" in recorded_cmds[1]
    assert data.startswith(b"\x89PNG\r\n\x1a\n")
    assert mime == "image/png"


@pytest.mark.asyncio
async def test_interactive_calls_bypass_saturated_batch_cli_gate() -> None:
    settings = Settings(llm_provider="codex", max_concurrent_modules=1)
    client = LLMClient(settings=settings)

    batch_entered = asyncio.Event()
    release_batch = asyncio.Event()

    async def fake_run(cmd, *, stdin_text=None, cwd=None, timeout_sec=None):
        out_idx = cmd.index("-o") + 1
        if stdin_text and "BATCH_MARKER" in stdin_text:
            batch_entered.set()
            await release_batch.wait()
            Path(cmd[out_idx]).write_text("batch-done", encoding="utf-8")
            return 0, "", ""
        Path(cmd[out_idx]).write_text("interactive-ok", encoding="utf-8")
        return 0, "", ""

    with patch.object(client, "_run_subprocess", side_effect=fake_run):
        batch_task = asyncio.create_task(
            client.chat_text(
                system_prompt="sys",
                user_text="BATCH_MARKER",
                stage="lecture",
            )
        )
        await asyncio.wait_for(batch_entered.wait(), timeout=2.0)

        tutor_res = await asyncio.wait_for(
            client.chat_text(
                system_prompt="sys",
                user_text="tutor question",
                stage="tutor",
            ),
            timeout=2.0,
        )
        explicit_res = await asyncio.wait_for(
            client.chat_text(
                system_prompt="sys",
                user_text="slot test",
                stage="lecture",
                priority="interactive",
            ),
            timeout=2.0,
        )

        assert tutor_res == "interactive-ok"
        assert explicit_res == "interactive-ok"
        assert not batch_task.done()

        release_batch.set()
        assert await asyncio.wait_for(batch_task, timeout=2.0) == "batch-done"


@pytest.mark.asyncio
async def test_grade_short_answer_uses_interactive_low_effort_and_short_timeout() -> None:
    from app.pipeline.generator import grade_short_answer

    captured: dict[str, object] = {}

    async def fake_chat_json(**kwargs):
        captured.update(kwargs)
        return {"score": 85, "is_correct": True, "feedback": "回答准确"}

    settings = Settings(llm_provider="codex")
    llm = LLMClient(settings=settings)
    with patch.object(llm, "chat_json", side_effect=fake_chat_json):
        res = await grade_short_answer(
            llm=llm,
            question="解释边界条件",
            reference_answer="先独立思考再求助",
            explanation="需指出两个边界条件",
            user_answer="先试错再看提示",
            lecture_excerpt="字" * 4000,
        )

    assert captured["stage"] == "tutor"
    assert captured["priority"] == "interactive"
    assert captured["reasoning_effort_override"] == "low"
    assert captured["timeout_override"] == 90
    assert len(str(captured["user_text"])) < 2600
    assert res == {"score": 85, "is_correct": True, "feedback": "回答准确"}


def test_prompts_forbid_fabricated_formulas_and_prefer_visuals() -> None:
    from app.pipeline.generator import PASS1_SYSTEM_PROMPT, PASS2_SYSTEM_PROMPT

    assert "严禁无中生有编造数学公式" in PASS1_SYSTEM_PROMPT
    assert "严禁用 `$$...$$` 包裹中文文字流程图或箭头链" in PASS1_SYSTEM_PROMPT
    for visual in ("stepper", "flow", "compare", "matrix", "生活化"):
        assert visual in PASS1_SYSTEM_PROMPT
    assert "严禁为凑图解类型而自造公式" in PASS1_SYSTEM_PROMPT
    assert "严禁编造原片未出现的公式" in PASS2_SYSTEM_PROMPT
    assert "Markdown 表格" in PASS2_SYSTEM_PROMPT
