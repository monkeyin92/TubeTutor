"""V2 upgrade tests: Feynman markdown cleaner, tt-figure validation, settings store masking & discovery."""

from __future__ import annotations

from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Database
from app.main import create_app
from app.pipeline.generator import clean_lecture_markdown, merge_audit_supplements
from app.pipeline.image_gen import ImageService
from app.pipeline.llm import LLMClient
from app.pipeline.runner import PipelineManager
from app.pipeline.tts import TTSService, markdown_to_speech_segments
from app.schemas import AuditOmission
from app.settings_store import SettingsManager, classify_model_id, mask_secret


def test_clean_lecture_markdown_strips_frames_and_timestamps_safely() -> None:
    raw = (
        "## 1. 主动式代理到底是什么 [02:15–03:40]\n\n"
        "它会在你开口之前先一步发现需求。[06:32–06:42] 这就像一位靠谱助理（01:38-01:46）。\n\n"
        "![讲者站台](frame_0005_01m12s.jpg)\n\n"
        "```python\n"
        "# Keep code brackets untouched!\n"
        "arr = [0, 1, 2]\n"
        "time_hint = '[01:23]'\n"
        "```\n\n"
        "```tt-figure\n"
        '{"type": "stepper", "title": "演示", "steps": [{"label": "S1", "title": "感知", "detail": "读取上下文"}]}\n'
        "```\n\n"
        "```tt-figure\n"
        "not valid json at all {{{\n"
        "```\n"
    )
    cleaned = clean_lecture_markdown(raw)
    assert "frame_0005" not in cleaned
    assert "06:32" not in cleaned
    assert "02:15" not in cleaned
    assert "01:38-01:46" not in cleaned
    # Code block content preserved verbatim
    assert "time_hint = '[01:23]'" in cleaned
    # Valid tt-figure preserved; malformed dropped
    assert '"type": "stepper"' in cleaned
    assert "not valid json" not in cleaned


def test_merge_audit_v2_uses_audit_callout_without_timestamp() -> None:
    md = "## 核心原理\n\n这是通俗解释。"
    merged = merge_audit_supplements(
        md,
        [
            AuditOmission(
                category="前提条件",
                timestamp="03:12",
                target_heading="核心原理",
                description="缺少前提",
                supplement_markdown="只有当数据满足独立同分布假设时该结论才成立 [03:12]。",
            )
        ],
    )
    assert "> [!AUDIT] 深度补充 · 前提条件" in merged
    assert "03:12" not in merged
    assert "独立同分布" in merged


def test_tts_segments_handle_tt_figure_and_callouts() -> None:
    md = (
        "> [!INTUITION] 生活直觉\n"
        "> 就像点外卖前的智能提醒。\n\n"
        "```tt-figure\n"
        '{"type": "compare", "title": "被动与主动对比", "columns": []}\n'
        "```\n"
    )
    segs = markdown_to_speech_segments(md)
    joined = " ".join(s["text"] for s in segs)
    assert "INTUITION" not in joined
    assert "被动与主动对比" in joined
    assert "columns" not in joined


def test_classify_and_mask_secret() -> None:
    assert classify_model_id("gpt-4o") == "llm"
    assert classify_model_id("claude-opus-5-5-high") == "llm"
    assert classify_model_id("Qwen3-TTS-12Hz-1.7B") == "tts"
    assert classify_model_id("gpt-image-1") == "image"
    assert classify_model_id("flux-pro") == "image"
    assert classify_model_id("whisper-large-v3") == "stt"
    assert mask_secret("") == ""
    assert mask_secret("sk-1234567890abcdef") == "sk-1••••cdef"


def test_settings_api_seeds_masks_and_preserves_secret(tmp_path: Path) -> None:
    env = Settings(
        data_dir=str(tmp_path / "data"),
        llm_provider="codex",
        llm_model="gpt-6.3-astra",
        codex_extra_args="-c model_reasoning_effort=max",
        tts_provider="mlx_cli",
        tts_model="mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit",
        tts_voice="Vivian",
        tts_lang_code="chinese",
    )
    env.ensure_dirs()
    app = create_app()
    db = Database(env.db_path)
    mgr = SettingsManager(db, env)
    llm = LLMClient(settings=env, settings_manager=mgr)
    tts = TTSService(env, settings_manager=mgr)
    img = ImageService(mgr)
    pipe = PipelineManager(db, env, llm, settings_manager=mgr, image_service=img)

    app.state.settings = env
    app.state.settings_manager = mgr
    app.state.db = db
    app.state.llm = llm
    app.state.tts = tts
    app.state.image_service = img
    app.state.pipeline = pipe

    client = TestClient(app)
    g = client.get("/api/settings")
    assert g.status_code == 200
    data = g.json()
    assert data["slots"]["lecture_llm"]["source"] == "local_codex"
    assert data["slots"]["lecture_llm"]["model"] == "gpt-6.3-astra"
    assert data["slots"]["lecture_llm"]["reasoning_effort"] == "max"
    assert data["slots"]["tts"]["voice"] == "Vivian"

    # Save a third-party connection with a real key -> GET returns masked key
    put_payload = {
        "api_connections": [
            {
                "id": "api_custom_1",
                "name": "测试中转",
                "base_url": "http://localhost:9999/v1",
                "api_key": "sk-secretkey9876",
                "enabled": True,
                "models": [{"id": "gpt-4o", "label": "gpt-4o", "category": "llm"}],
            }
        ],
        "slots": data["slots"],
        "network": data["network"],
        "local_cli": data["local_cli"],
        "pedagogy": {"generate_illustrations": True},
    }
    p1 = client.put("/api/settings", json=put_payload)
    assert p1.status_code == 200
    conn1 = p1.json()["api_connections"][0]
    assert conn1["has_api_key"] is True
    assert "secretkey" not in conn1["api_key_masked"]
    # localhost normalized to 127.0.0.1
    assert conn1["base_url"] == "http://127.0.0.1:9999/v1"

    # Re-saving with masked key preserves the real secret in storage
    put_payload["api_connections"][0]["api_key"] = conn1["api_key_masked"]
    p2 = client.put("/api/settings", json=put_payload)
    assert p2.status_code == 200
    assert mgr.get_runtime().get_connection("api_custom_1").api_key == "sk-secretkey9876"


def test_settings_store_image_routing_and_nano_banana(tmp_path: Path) -> None:
    import asyncio
    from unittest.mock import AsyncMock, patch
    from app.schemas import SlotBinding

    env = Settings(data_dir=str(tmp_path / "data"), llm_provider="codex", llm_model="gpt-6.3-astra")
    env.ensure_dirs()
    db = Database(env.db_path)
    mgr = SettingsManager(db, env)
    img_svc = ImageService(mgr)

    # Confirm ImageService routes local_codex and local_agy cleanly instead of throwing "未找到生图接口连接配置"
    with patch.object(img_svc, "_generate_via_codex", new=AsyncMock(return_value=(b"\x89PNGFAKE", "image/png"))) as m_codex:
        data, mime = asyncio.run(
            img_svc.generate_bytes(
                prompt="test diagram",
                binding_override=SlotBinding(source="local_codex", model="gpt-6.3-astra", enabled=True),
            )
        )
        assert data == b"\x89PNGFAKE" and mime == "image/png"
        m_codex.assert_awaited_once()

    with patch.object(img_svc, "_generate_via_agy", new=AsyncMock(return_value=(b"\x89PNGAGY", "image/png"))) as m_agy:
        data, mime = asyncio.run(
            img_svc.generate_bytes(
                prompt="test diagram",
                binding_override=SlotBinding(source="local_agy", model="nano-banana", enabled=True),
            )
        )
        assert data == b"\x89PNGAGY" and mime == "image/png"
        m_agy.assert_awaited_once()

    # Confirm local_agy exposes nano-banana as image model
    agy_status = mgr._discover_agy(mgr.get_runtime())
    if agy_status.available:
        assert any(m.id == "nano-banana" and m.category == "image" for m in agy_status.models)


def test_image_pause_when_unconfigured(tmp_path: Path) -> None:
    import asyncio
    from app.pipeline.image_gen import ImageConfigPauseError
    from app.schemas import SlotBinding

    env = Settings(data_dir=str(tmp_path / "data"), llm_provider="openai", llm_api_key="sk-test", llm_model="gpt-4o")
    env.ensure_dirs()
    db = Database(env.db_path)
    mgr = SettingsManager(db, env)
    img_svc = ImageService(mgr)

    # Default openai env has no image slot configured -> must raise ImageConfigPauseError
    try:
        img_svc.ensure_ready()
        assert False, "Expected ImageConfigPauseError"
    except ImageConfigPauseError as exc:
        assert "生图" in str(exc)

    # generate_for_module also raises ImageConfigPauseError instead of silently skipping
    try:
        asyncio.run(
            img_svc.generate_for_module(
                course_id="c1",
                course_dir=tmp_path / "data" / "courses" / "c1",
                illustrations=[{"title": "t", "prompt": "diagram"}],
            )
        )
        assert False, "Expected ImageConfigPauseError"
    except ImageConfigPauseError:
        pass


def test_practice_python_runner_pass_fail_and_timeout() -> None:
    import asyncio
    from app.pipeline.practice import run_code_tests

    # Pass case
    ok = asyncio.run(
        run_code_tests(
            language="python",
            user_code="def add_positive(a, b):\n    if a < 0 or b < 0: raise ValueError('neg')\n    return a + b\n",
            test_code="assert add_positive(2, 3) == 5\nprint('ALL_TESTS_PASSED')\n",
        )
    )
    assert ok["executed"] is True and ok["passed"] is True
    assert "ALL_TESTS_PASSED" in ok["stdout"]

    # Fail case
    bad = asyncio.run(
        run_code_tests(
            language="python",
            user_code="def add_positive(a, b):\n    return 0\n",
            test_code="assert add_positive(2, 3) == 5\n",
        )
    )
    assert bad["executed"] is True and bad["passed"] is False
    assert "AssertionError" in bad["stderr"]

    # Timeout case
    to = asyncio.run(
        run_code_tests(
            language="python",
            user_code="while True:\n    pass\n",
            test_code="assert True\n",
            timeout_sec=1,
        )
    )
    assert to["executed"] is True and to["passed"] is False
    assert "超时" in to["stderr"]


def test_practice_endpoints_and_persistence(tmp_path: Path) -> None:
    from app.schemas import PracticeLab

    env = Settings(data_dir=str(tmp_path / "data"), llm_provider="codex", llm_model="gpt-6.3-astra")
    env.ensure_dirs()
    app = create_app()
    db = Database(env.db_path)
    mgr = SettingsManager(db, env)
    llm = LLMClient(settings=env, settings_manager=mgr)
    tts = TTSService(env, settings_manager=mgr)
    img = ImageService(mgr)
    pipe = PipelineManager(db, env, llm, settings_manager=mgr, image_service=img)

    app.state.settings = env
    app.state.settings_manager = mgr
    app.state.db = db
    app.state.llm = llm
    app.state.tts = tts
    app.state.image_service = img
    app.state.pipeline = pipe

    cid = "pracvid-123456"
    db.create_course(course_id=cid, youtube_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ", youtube_id="dQw4w9WgXcQ", title="练手测试")
    mods = db.upsert_modules(cid, [{"module_index": 0, "title": "状态机", "start_sec": 0.0, "end_sec": 120.0, "segments": [], "frame_filenames": []}])
    mid = mods[0]["id"]
    db.update_module(
        mid,
        practice_labs=[
            PracticeLab(
                mode="fill_core",
                title="实现简单限流器",
                language="python",
                scaffold_code="def allow(tokens):\n    # TODO\n    return tokens > 0\n",
                test_code="assert allow(1) is True\nassert allow(0) is False\nprint('OK')\n",
            ).model_dump()
        ],
    )

    client = TestClient(app)
    r = client.post(
        f"/api/courses/{cid}/modules/{mid}/practice/0/run",
        json={"code": "def allow(tokens):\n    return tokens > 0\n"},
    )
    assert r.status_code == 200
    assert r.json()["passed"] is True

    # Save submission directly via DB & confirm GET endpoint returns it
    db.upsert_practice_submission(
        course_id=cid,
        module_id=mid,
        lab_index=0,
        mode="fill_core",
        user_code="def allow(tokens): return tokens > 0",
        user_notes="检查了 tokens==0 边界",
        passed=True,
        score=92,
        test_output="OK",
        ai_feedback="边界处理到位！",
    )
    lst = client.get(f"/api/courses/{cid}/modules/{mid}/practice/submissions")
    assert lst.status_code == 200
    assert len(lst.json()) == 1
    assert lst.json()[0]["score"] == 92


def test_update_module_serializes_raw_practice_lab_models(tmp_path: Path) -> None:
    from app.schemas import HiddenBug, PracticeLab

    db = Database(tmp_path / "test_ser.db")
    cid = "sertest-123456"
    db.create_course(
        course_id=cid,
        youtube_url="https://www.youtube.com/watch?v=dQw4w9WgXcQ",
        youtube_id="dQw4w9WgXcQ",
        title="序列化回归测试",
    )
    mods = db.upsert_modules(
        cid,
        [{"module_index": 0, "title": "测试小节", "start_sec": 0.0, "end_sec": 60.0, "segments": [], "frame_filenames": []}],
    )
    mid = mods[0]["id"]
    db.update_module(
        mid,
        practice_labs=[
            PracticeLab(
                mode="bug_hunt",
                title="排查边界缺陷",
                language="python",
                scaffold_code="def f(x):\n    return 1 / x\n",
                hidden_bugs=[
                    HiddenBug(
                        symptom="x=0 报错",
                        root_cause="未检查零值",
                        fix_explanation="添加 x == 0 分支保护",
                    )
                ],
            )
        ],
    )
    saved = db.get_module(cid, mid)
    assert saved is not None
    assert len(saved["practice_labs"]) == 1
    assert saved["practice_labs"][0]["mode"] == "bug_hunt"
    assert saved["practice_labs"][0]["hidden_bugs"][0]["symptom"] == "x=0 报错"
