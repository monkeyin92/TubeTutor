"""Course CRUD, SSE progress streaming, frame serving, HTTP Range video, and ZIP export."""

from __future__ import annotations

import json
import re
import shutil
import urllib.parse
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Literal

from fastapi import APIRouter, HTTPException, Query, Request
from fastapi.responses import FileResponse, Response, StreamingResponse

from app.pipeline.exporter import build_course_zip_bytes
from app.pipeline.extractor import parse_youtube_id, parse_youtube_playlist_id
from app.schemas import CourseCreateRequest, CourseDetail, CourseSummary

router = APIRouter(prefix="/api/courses", tags=["courses"])

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")
_RANGE_RE = re.compile(r"bytes=(\d*)-(\d*)")


def _validate_course_id(course_id: str) -> None:
    if not _SAFE_ID_RE.match(course_id):
        raise HTTPException(status_code=400, detail="无效的课程 ID")


def stream_file_range(file_path: Path, range_header: str | None, media_type: str) -> Response:
    """Serve a local media file with full HTTP 206 Range seeking support."""
    if not file_path.is_file():
        raise HTTPException(status_code=404, detail="媒体文件不存在")
    file_size = file_path.stat().st_size
    if not range_header:
        return FileResponse(
            file_path,
            media_type=media_type,
            headers={"Accept-Ranges": "bytes"},
        )

    m = _RANGE_RE.match(range_header.strip())
    if not m:
        raise HTTPException(status_code=416, detail="Invalid Range header")

    start_str, end_str = m.group(1), m.group(2)
    if start_str == "" and end_str == "":
        raise HTTPException(status_code=416, detail="Invalid Range header")
    if start_str == "":
        # Suffix range
        suffix = int(end_str)
        start = max(0, file_size - suffix)
        end = file_size - 1
    else:
        start = int(start_str)
        end = int(end_str) if end_str else file_size - 1

    if start >= file_size or start > end:
        return Response(
            status_code=416,
            headers={"Content-Range": f"bytes */{file_size}"},
        )
    end = min(end, file_size - 1)
    content_length = end - start + 1

    def _iter_chunks(chunk_size: int = 1024 * 256) -> Iterator[bytes]:
        with file_path.open("rb") as f:
            f.seek(start)
            remaining = content_length
            while remaining > 0:
                data = f.read(min(chunk_size, remaining))
                if not data:
                    break
                remaining -= len(data)
                yield data

    return StreamingResponse(
        _iter_chunks(),
        status_code=206,
        media_type=media_type,
        headers={
            "Content-Range": f"bytes {start}-{end}/{file_size}",
            "Accept-Ranges": "bytes",
            "Content-Length": str(content_length),
            "Cache-Control": "no-cache",
        },
    )


@router.get("", response_model=list[CourseSummary])
async def list_courses(
    request: Request,
    scope: Literal["all", "single", "playlist"] = Query(default="all"),
) -> list[CourseSummary]:
    db = request.app.state.db
    rows = db.list_courses(scope=scope)
    return [CourseSummary(**r) for r in rows]


@router.post("", response_model=CourseSummary, status_code=201)
async def create_course(request: Request, body: CourseCreateRequest) -> CourseSummary:
    yt_id = parse_youtube_id(body.youtube_url)
    if not yt_id:
        if parse_youtube_playlist_id(body.youtube_url):
            raise HTTPException(
                status_code=400,
                detail="检测到这是 YouTube 播放列表链接，请前往「课程列表」页面批量导入",
            )
        raise HTTPException(status_code=400, detail="请输入有效的 YouTube 视频链接")

    canonical_url = f"https://www.youtube.com/watch?v={yt_id}"
    course_id = f"{yt_id}-{uuid.uuid4().hex[:6]}"
    db = request.app.state.db
    pipeline = request.app.state.pipeline

    row = db.create_course(
        course_id=course_id,
        youtube_url=canonical_url,
        youtube_id=yt_id,
        title=f"正在解析：{yt_id}",
        auto_cleanup_video=body.auto_cleanup_video,
    )
    pipeline.start_course(course_id)
    return CourseSummary(**row)


@router.get("/{course_id}", response_model=CourseDetail)
async def get_course(request: Request, course_id: str) -> CourseDetail:
    _validate_course_id(course_id)
    db = request.app.state.db
    settings = request.app.state.settings
    course = db.get_course(course_id)
    if not course:
        raise HTTPException(status_code=404, detail="课程不存在")

    # Sync live raw.mp4 disk status
    raw_path = settings.course_dir(course_id) / "raw.mp4"
    exists = raw_path.is_file()
    size = raw_path.stat().st_size if exists else 0
    if exists != course["raw_video_exists"] or size != course["raw_video_size_bytes"]:
        db.update_course(course_id, raw_video_exists=exists, raw_video_size_bytes=size)
        course["raw_video_exists"] = exists
        course["raw_video_size_bytes"] = size

    modules = db.list_modules(course_id)
    nav = db.get_course_playlist_nav(course_id)
    return CourseDetail(**course, **nav, modules=modules)


@router.delete("/{course_id}")
async def delete_course(request: Request, course_id: str) -> dict[str, bool]:
    _validate_course_id(course_id)
    db = request.app.state.db
    pipeline = request.app.state.pipeline
    settings = request.app.state.settings

    await pipeline.cancel_course(course_id)
    deleted = db.delete_course(course_id)
    if not deleted:
        raise HTTPException(status_code=404, detail="课程不存在")
    course_dir = settings.course_dir(course_id)
    if course_dir.is_dir():
        shutil.rmtree(course_dir, ignore_errors=True)
    return {"deleted": True}


@router.post("/{course_id}/resume", response_model=CourseSummary)
async def resume_course(request: Request, course_id: str) -> CourseSummary:
    _validate_course_id(course_id)
    db = request.app.state.db
    pipeline = request.app.state.pipeline
    course = db.get_course(course_id)
    if not course:
        raise HTTPException(status_code=404, detail="课程不存在")
    if pipeline.is_running(course_id):
        return CourseSummary(**course)

    db.update_course(
        course_id,
        status="queued",
        stage_message="准备从断点继续执行…",
        error_message=None,
    )
    pipeline.start_course(course_id)
    updated = db.get_course(course_id)
    assert updated is not None
    pipeline.emit_course_snapshot(course_id)
    return CourseSummary(**updated)


@router.delete("/{course_id}/raw-video")
async def delete_raw_video(request: Request, course_id: str) -> dict[str, object]:
    _validate_course_id(course_id)
    db = request.app.state.db
    settings = request.app.state.settings
    pipeline = request.app.state.pipeline
    course = db.get_course(course_id)
    if not course:
        raise HTTPException(status_code=404, detail="课程不存在")
    if pipeline.is_running(course_id) and course["status"] in (
        "extracting",
        "downloading",
        "capturing_frames",
    ):
        raise HTTPException(status_code=409, detail="正在抽取关键帧，请稍后再清理原视频")

    raw_path = settings.course_dir(course_id) / "raw.mp4"
    freed = raw_path.stat().st_size if raw_path.is_file() else 0
    raw_path.unlink(missing_ok=True)
    db.update_course(course_id, raw_video_exists=False, raw_video_size_bytes=0)
    pipeline.emit_course_snapshot(course_id)
    return {"deleted": True, "freed_bytes": freed}


@router.get("/{course_id}/events")
async def course_events(request: Request, course_id: str) -> StreamingResponse:
    _validate_course_id(course_id)
    db = request.app.state.db
    pipeline = request.app.state.pipeline
    if not db.get_course(course_id):
        raise HTTPException(status_code=404, detail="课程不存在")

    async def _gen():
        async for ev in pipeline.event_stream(course_id):
            if await request.is_disconnected():
                break
            ev_type = ev.get("type", "message")
            payload = json.dumps(ev, ensure_ascii=False)
            yield f"event: {ev_type}\ndata: {payload}\n\n"

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


@router.get("/{course_id}/frames/{filename}")
async def get_frame_image(request: Request, course_id: str, filename: str) -> FileResponse:
    _validate_course_id(course_id)
    settings = request.app.state.settings
    # Strictly guard against path traversal
    safe_name = Path(filename).name
    if safe_name != filename or ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="非法的文件名")
    frames_dir = settings.course_dir(course_id) / "frames"
    target = (frames_dir / safe_name).resolve()
    if frames_dir.resolve() not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="关键帧图片不存在")
    return FileResponse(target, media_type="image/jpeg")


@router.get("/{course_id}/video")
async def stream_course_video(request: Request, course_id: str) -> Response:
    _validate_course_id(course_id)
    settings = request.app.state.settings
    video_path = settings.course_dir(course_id) / "raw.mp4"
    return stream_file_range(video_path, request.headers.get("range"), "video/mp4")


@router.post("/{course_id}/relecture", response_model=CourseSummary)
async def relecture_course(request: Request, course_id: str) -> CourseSummary:
    _validate_course_id(course_id)
    db = request.app.state.db
    pipeline = request.app.state.pipeline
    course = db.get_course(course_id)
    if not course:
        raise HTTPException(status_code=404, detail="课程不存在")
    if pipeline.is_running(course_id):
        return CourseSummary(**course)
    pipeline.start_relecture_course(course_id)
    updated = db.get_course(course_id)
    assert updated is not None
    return CourseSummary(**updated)


@router.get("/{course_id}/assets/{filename}")
async def get_generated_asset(request: Request, course_id: str, filename: str) -> FileResponse:
    _validate_course_id(course_id)
    settings = request.app.state.settings
    safe_name = Path(filename).name
    if safe_name != filename or ".." in filename or "/" in filename or "\\" in filename:
        raise HTTPException(status_code=400, detail="非法的文件名")
    assets_dir = settings.course_dir(course_id) / "generated_images"
    target = (assets_dir / safe_name).resolve()
    if assets_dir.resolve() not in target.parents or not target.is_file():
        raise HTTPException(status_code=404, detail="配图不存在")
    media_type = "image/jpeg" if safe_name.lower().endswith((".jpg", ".jpeg")) else (
        "image/webp" if safe_name.lower().endswith(".webp") else "image/png"
    )
    return FileResponse(target, media_type=media_type)


@router.get("/{course_id}/export")
async def export_course_zip(request: Request, course_id: str) -> Response:
    _validate_course_id(course_id)
    db = request.app.state.db
    settings = request.app.state.settings
    course = db.get_course(course_id)
    if not course:
        raise HTTPException(status_code=404, detail="课程不存在")
    modules = db.list_modules(course_id)
    zip_bytes, zip_name = build_course_zip_bytes(
        course, modules, settings.course_dir(course_id)
    )
    quoted_name = urllib.parse.quote(zip_name)
    return Response(
        content=zip_bytes,
        media_type="application/zip",
        headers={
            "Content-Disposition": f"attachment; filename=\"tubetutor-export.zip\"; filename*=UTF-8''{quoted_name}"
        },
    )
