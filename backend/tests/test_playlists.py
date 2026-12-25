"""Unit and integration tests for YouTube playlist parsing, DB aggregation, and API endpoints."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient

from app.config import Settings
from app.db import Database
from app.main import create_app
from app.pipeline.extractor import parse_youtube_playlist_id
from app.pipeline.image_gen import ImageService
from app.pipeline.llm import LLMClient
from app.pipeline.runner import PipelineManager
from app.pipeline.tts import TTSService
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
    return app, db, settings, pipeline


def test_parse_youtube_playlist_id() -> None:
    assert (
        parse_youtube_playlist_id("https://www.youtube.com/playlist?list=PLZHQObOWTQDNU6R1_67000Dx_ZCJB-3pi")
        == "PLZHQObOWTQDNU6R1_67000Dx_ZCJB-3pi"
    )
    assert (
        parse_youtube_playlist_id("https://www.youtube.com/watch?v=aircAruvnKk&list=PLZHQObOWTQDNU6R1_67000Dx_ZCJB-3pi&index=1")
        == "PLZHQObOWTQDNU6R1_67000Dx_ZCJB-3pi"
    )
    assert (
        parse_youtube_playlist_id("https://youtu.be/aircAruvnKk?list=PL1234567890")
        == "PL1234567890"
    )
    assert parse_youtube_playlist_id("PL1234567890abcdef") == "PL1234567890abcdef"
    assert parse_youtube_playlist_id("https://www.youtube.com/watch?v=aircAruvnKk") is None
    assert parse_youtube_playlist_id("https://example.com/playlist?list=PL1234567890") is None
    assert parse_youtube_playlist_id("") is None


def test_playlist_db_and_scope_filtering(tmp_path: Path) -> None:
    db = Database(tmp_path / "db.sqlite3")

    # Standalone single-video course
    db.create_course(
        course_id="single01-aaa111",
        youtube_url="https://www.youtube.com/watch?v=singleVid01",
        youtube_id="singleVid01",
        title="独立单集精讲",
    )

    # Playlist with two child courses
    pl = db.create_playlist(
        playlist_id="pl-test-001",
        youtube_url="https://www.youtube.com/playlist?list=PL1234567890",
        youtube_playlist_id="PL1234567890",
        title="CS224N 系列",
        channel="Stanford Online",
    )
    assert pl["status"] == "completed"
    assert pl["total_videos"] == 0

    db.create_course(
        course_id="ep1-bbb111",
        youtube_url="https://www.youtube.com/watch?v=episodeVid1",
        youtube_id="episodeVid1",
        title="Lecture 1",
        channel="Stanford Online",
        duration_sec=1800,
        playlist_id="pl-test-001",
        playlist_index=1,
    )
    db.create_course(
        course_id="ep2-ccc222",
        youtube_url="https://www.youtube.com/watch?v=episodeVid2",
        youtube_id="episodeVid2",
        title="Lecture 2",
        channel="Stanford Online",
        duration_sec=2400,
        playlist_id="pl-test-001",
        playlist_index=2,
    )

    # Scope filtering
    singles = db.list_courses(scope="single")
    assert [c["id"] for c in singles] == ["single01-aaa111"]
    pl_courses = db.list_courses(scope="playlist")
    assert {c["id"] for c in pl_courses} == {"ep1-bbb111", "ep2-ccc222"}
    assert len(db.list_courses(scope="all")) == 3

    # Prev / next navigation pointers
    nav1 = db.get_course_playlist_nav("ep1-bbb111")
    assert nav1["playlist_title"] == "CS224N 系列"
    assert nav1["playlist_total"] == 2
    assert nav1["prev_course_id"] is None
    assert nav1["next_course_id"] == "ep2-ccc222"

    nav2 = db.get_course_playlist_nav("ep2-ccc222")
    assert nav2["prev_course_id"] == "ep1-bbb111"
    assert nav2["next_course_id"] is None

    # Aggregate status transitions
    db.update_course("ep1-bbb111", status="completed", progress_percent=100.0)
    db.update_course("ep2-ccc222", status="paused_image_config", progress_percent=50.0)
    detail = db.get_playlist("pl-test-001")
    assert detail is not None
    assert detail["status"] == "paused_image_config"
    assert detail["completed_videos"] == 1
    assert detail["paused_videos"] == 1
    assert detail["total_duration_sec"] == 4200
    assert detail["progress_percent"] == 75.0

    # Cascade delete removes child courses while keeping single course
    deleted_ids = db.delete_playlist("pl-test-001")
    assert set(deleted_ids) == {"ep1-bbb111", "ep2-ccc222"}
    assert db.get_playlist("pl-test-001") is None
    assert [c["id"] for c in db.list_courses(scope="all")] == ["single01-aaa111"]


def test_playlist_api_end_to_end(tmp_path: Path) -> None:
    app, db, settings, pipeline = _setup_test_app(tmp_path)
    client = TestClient(app)

    # Seed one standalone course matching the first playlist video to check already_imported flag
    db.create_course(
        course_id="existing-001",
        youtube_url="https://www.youtube.com/watch?v=vidAAAAAAAA",
        youtube_id="vidAAAAAAAA",
        title="已存在的单集课程",
    )

    mock_preview = {
        "youtube_playlist_id": "PL9999888877",
        "youtube_url": "https://www.youtube.com/playlist?list=PL9999888877",
        "title": "机器学习入门系列",
        "channel": "AI Lab",
        "thumbnail_url": "https://i.ytimg.com/vi/vidAAAAAAAA/hqdefault.jpg",
        "description": "测试描述",
        "total_count": 2,
        "skipped_unavailable": 1,
        "videos": [
            {
                "index": 1,
                "youtube_id": "vidAAAAAAAA",
                "youtube_url": "https://www.youtube.com/watch?v=vidAAAAAAAA",
                "title": "第 1 集",
                "channel": "AI Lab",
                "duration_sec": 600.0,
                "thumbnail_url": "https://i.ytimg.com/vi/vidAAAAAAAA/hqdefault.jpg",
            },
            {
                "index": 2,
                "youtube_id": "vidBBBBBBBB",
                "youtube_url": "https://www.youtube.com/watch?v=vidBBBBBBBB",
                "title": "第 2 集",
                "channel": "AI Lab",
                "duration_sec": 900.0,
                "thumbnail_url": "https://i.ytimg.com/vi/vidBBBBBBBB/hqdefault.jpg",
            },
        ],
    }

    # Posting a pure playlist URL to single-video endpoint gives clear guidance
    bad_single = client.post(
        "/api/courses",
        json={"youtube_url": "https://www.youtube.com/playlist?list=PL9999888877"},
    )
    assert bad_single.status_code == 400
    assert "课程列表" in bad_single.json()["detail"]

    with patch("app.routers.playlists.extract_playlist_preview", new=AsyncMock(return_value=mock_preview)):
        prev_res = client.post(
            "/api/playlists/preview",
            json={"youtube_url": "https://www.youtube.com/playlist?list=PL9999888877"},
        )
    assert prev_res.status_code == 200
    prev_data = prev_res.json()
    assert prev_data["total_count"] == 2
    assert prev_data["skipped_unavailable"] == 1
    assert prev_data["videos"][0]["already_imported"] is True
    assert prev_data["videos"][1]["already_imported"] is False

    started: list[str] = []
    with patch.object(pipeline, "start_course", side_effect=lambda cid: started.append(cid)):
        create_res = client.post(
            "/api/playlists",
            json={
                "youtube_url": "https://www.youtube.com/playlist?list=PL9999888877",
                "title": "自定义系列名",
                "channel": "AI Lab",
                "videos": [
                    {"youtube_id": "vidAAAAAAAA", "title": "第 1 集", "duration_sec": 600.0},
                    {"youtube_id": "vidBBBBBBBB", "title": "第 2 集", "duration_sec": 900.0},
                ],
            },
        )
    assert create_res.status_code == 201
    created = create_res.json()
    pl_id = created["id"]
    assert created["title"] == "自定义系列名"
    assert created["total_videos"] == 2
    assert len(started) == 2

    # scope=single strictly excludes playlist courses
    single_list = client.get("/api/courses?scope=single").json()
    assert [c["id"] for c in single_list] == ["existing-001"]

    # Course detail includes playlist navigation pointers
    c1_id = created["courses"][0]["id"]
    c2_id = created["courses"][1]["id"]
    c1_detail = client.get(f"/api/courses/{c1_id}").json()
    assert c1_detail["playlist_id"] == pl_id
    assert c1_detail["playlist_title"] == "自定义系列名"
    assert c1_detail["next_course_id"] == c2_id

    # Mark c1 paused & c2 failed, then verify resume-all restarts both
    db.update_course(c1_id, status="paused_image_config")
    db.update_course(c2_id, status="failed")
    resumed: list[str] = []
    with patch.object(pipeline, "start_course", side_effect=lambda cid: resumed.append(cid)):
        res_all = client.post(f"/api/playlists/{pl_id}/resume-all")
    assert res_all.status_code == 200
    assert set(resumed) == {c1_id, c2_id}

    # Verify list_playlists returns our series
    pl_list = client.get("/api/playlists").json()
    assert len(pl_list) == 1
    assert pl_list[0]["id"] == pl_id

    # Create a dummy directory for c1 to ensure disk cleanup on delete
    c1_dir = settings.course_dir(c1_id)
    c1_dir.mkdir(parents=True, exist_ok=True)
    del_res = client.delete(f"/api/playlists/{pl_id}")
    assert del_res.status_code == 200
    assert del_res.json() == {"deleted": True, "deleted_courses": 2}
    assert not c1_dir.exists()
    assert client.get(f"/api/playlists/{pl_id}").status_code == 404
