"""Integration tests for FastAPI endpoints, HTTP Range video, quizzes, and ZIP export."""

from __future__ import annotations

import io
import zipfile
from pathlib import Path

from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Database
from app.main import create_app
from app.pipeline.image_gen import ImageService
from app.pipeline.llm import LLMClient
from app.pipeline.runner import PipelineManager
from app.pipeline.tts import TTSService
from app.schemas import FrameInfo, KeyConcept, QuizItem, TranscriptSegment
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
    return app, db, settings


def test_health_and_course_export_and_range_video(tmp_path: Path) -> None:
    app, db, settings = _setup_test_app(tmp_path)
    client = TestClient(app)

    # Health check returns expected shape
    res = client.get("/api/health")
    assert res.status_code == 200
    health = res.json()
    assert "ffmpeg" in health
    assert "codex" in health
    assert "agy" in health
    assert health["llm_provider"] == "local_codex"

    # Seed a completed course with a frame and a synthetic raw.mp4 file
    cid = "testvid1234-abc123"
    course_dir = settings.course_dir(cid)
    frames_dir = course_dir / "frames"
    frames_dir.mkdir(parents=True, exist_ok=True)
    (frames_dir / "frame_0001_00m10s.jpg").write_bytes(b"\xff\xd8\xff\xe0FAKEJPEG")
    (course_dir / "raw.mp4").write_bytes(b"0123456789ABCDEF" * 10)

    db.create_course(
        course_id=cid,
        youtube_url="https://www.youtube.com/watch?v=testvid1234",
        youtube_id="testvid1234",
        title="注意力机制精讲",
    )
    db.update_course(
        cid,
        status="completed",
        overview_markdown="这是全局导读。",
        glossary=[
            {
                "term": "自注意力",
                "english_term": "Self-Attention",
                "definition": "序列内部两两计算关联权重的机制。",
                "module_ids": [0],
            }
        ],
        raw_video_exists=True,
        raw_video_size_bytes=160,
    )
    db.replace_frames(
        cid,
        [
            FrameInfo(
                filename="frame_0001_00m10s.jpg",
                timestamp=10.0,
                phash="0000000000000000",
                scene_score=0.5,
                width=640,
                height=360,
            )
        ],
    )
    mods = db.upsert_modules(
        cid,
        [
            {
                "module_index": 0,
                "chapter_title": "基础",
                "title": "Scaled Dot-Product 详解",
                "start_sec": 0.0,
                "end_sec": 300.0,
                "segments": [TranscriptSegment(start=0.0, end=5.0, text="Hello attention.").model_dump()],
                "frame_filenames": ["frame_0001_00m10s.jpg"],
            }
        ],
    )
    mid = mods[0]["id"]
    db.update_module(
        mid,
        status="completed",
        audit_status="passed",
        pass1_markdown="## 核心推导 [00:10]\n\n![示意图](frame_0001_00m10s.jpg)",
        lecture_markdown="## 核心推导 [00:10]\n\n![示意图](frame_0001_00m10s.jpg)",
        key_concepts=[
            KeyConcept(
                term="自注意力",
                english_term="Self-Attention",
                definition="QKV 点积加权。",
                timestamp="00:10",
            )
        ],
        quizzes=[
            QuizItem(
                type="mcq",
                question="为什么要除以 sqrt(d_k)？",
                options=["A. 加速 IO", "B. 防止点积方差过大导致 softmax 梯度消失"],
                answer="B",
                explanation="高维点积方差按 d_k 增长。",
            )
        ],
    )

    # Progress toggle
    p_res = client.patch(f"/api/courses/{cid}/modules/{mid}/progress", json={"is_completed": True})
    assert p_res.status_code == 200
    assert p_res.json()["is_completed"] is True

    # MCQ quiz submission
    q_res = client.post(
        f"/api/courses/{cid}/modules/{mid}/quizzes/0/submit",
        json={"user_answer": "B. 防止点积方差过大导致 softmax 梯度消失"},
    )
    assert q_res.status_code == 200
    assert q_res.json()["is_correct"] is True
    assert q_res.json()["score"] == 100

    # HTTP Range video streaming
    v_res = client.get(f"/api/courses/{cid}/video", headers={"Range": "bytes=0-15"})
    assert v_res.status_code == 206
    assert v_res.headers["content-range"] == "bytes 0-15/160"
    assert v_res.content == b"0123456789ABCDEF"

    # Frame path traversal blocked
    bad_frame = client.get(f"/api/courses/{cid}/frames/..%2F..%2Fsecret.jpg")
    assert bad_frame.status_code in (400, 404)

    # ZIP export contains overview, numbered module, FULL_COURSE.md, and images/
    z_res = client.get(f"/api/courses/{cid}/export")
    assert z_res.status_code == 200
    assert z_res.headers["content-type"] == "application/zip"
    with zipfile.ZipFile(io.BytesIO(z_res.content), "r") as zf:
        names = zf.namelist()
        assert "00-课程导读与术语表.md" in names
        assert "FULL_COURSE.md" in names
        assert "images/frame_0001_00m10s.jpg" in names
        assert any(n.startswith("01-") and n.endswith(".md") for n in names)
        full_md = zf.read("FULL_COURSE.md").decode("utf-8")
        assert "(images/frame_0001_00m10s.jpg)" in full_md

    # Raw video cleanup
    d_res = client.delete(f"/api/courses/{cid}/raw-video")
    assert d_res.status_code == 200
    assert d_res.json()["freed_bytes"] == 160
    assert not (course_dir / "raw.mp4").exists()

    # Invalid URL rejected
    bad_url = client.post("/api/courses", json={"youtube_url": "https://example.com/nope"})
    assert bad_url.status_code == 400
