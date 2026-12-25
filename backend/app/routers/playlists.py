"""YouTube playlist preview, batch import, listing, resume-all, and deletion."""

from __future__ import annotations

import re
import shutil
import uuid

from fastapi import APIRouter, HTTPException, Request

from app.pipeline.extractor import (
    ExtractionError,
    extract_playlist_preview,
    parse_youtube_id,
    parse_youtube_playlist_id,
)
from app.schemas import (
    PlaylistCreateRequest,
    PlaylistDetail,
    PlaylistPreviewRequest,
    PlaylistPreviewResponse,
    PlaylistSummary,
    PlaylistVideoItem,
)

router = APIRouter(prefix="/api/playlists", tags=["playlists"])

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _validate_playlist_id(playlist_id: str) -> None:
    if not _SAFE_ID_RE.match(playlist_id):
        raise HTTPException(status_code=400, detail="无效的课程列表 ID")


@router.post("/preview", response_model=PlaylistPreviewResponse)
async def preview_playlist(
    request: Request,
    body: PlaylistPreviewRequest,
) -> PlaylistPreviewResponse:
    db = request.app.state.db
    eff_settings = request.app.state.settings_manager.to_effective_settings()
    try:
        raw = await extract_playlist_preview(body.youtube_url, eff_settings)
    except ExtractionError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    existing_ids = db.get_existing_youtube_ids()
    videos = [
        PlaylistVideoItem(**v, already_imported=(v["youtube_id"] in existing_ids))
        for v in raw["videos"]
    ]
    return PlaylistPreviewResponse(
        youtube_playlist_id=raw["youtube_playlist_id"],
        youtube_url=raw["youtube_url"],
        title=raw["title"],
        channel=raw["channel"],
        thumbnail_url=raw["thumbnail_url"],
        description=raw["description"],
        total_count=len(videos),
        skipped_unavailable=raw["skipped_unavailable"],
        videos=videos,
    )


@router.get("", response_model=list[PlaylistSummary])
async def list_playlists(request: Request) -> list[PlaylistSummary]:
    db = request.app.state.db
    return [PlaylistSummary(**row) for row in db.list_playlists()]


@router.post("", response_model=PlaylistDetail, status_code=201)
async def create_playlist(
    request: Request,
    body: PlaylistCreateRequest,
) -> PlaylistDetail:
    yt_playlist_id = parse_youtube_playlist_id(body.youtube_url)
    if not yt_playlist_id:
        raise HTTPException(
            status_code=400,
            detail="请输入有效的 YouTube 播放列表链接（需包含 list= 参数）",
        )

    db = request.app.state.db
    pipeline = request.app.state.pipeline
    eff_settings = request.app.state.settings_manager.to_effective_settings()
    canonical_url = f"https://www.youtube.com/playlist?list={yt_playlist_id}"

    selected_videos: list[dict[str, object]] = []
    if body.videos:
        seen_ids: set[str] = set()
        for item in body.videos:
            yt_id = parse_youtube_id(item.youtube_id)
            if not yt_id or yt_id in seen_ids:
                continue
            seen_ids.add(yt_id)
            selected_videos.append(
                {
                    "youtube_id": yt_id,
                    "title": (item.title or "").strip() or f"正在解析：{yt_id}",
                    "channel": (item.channel or "").strip(),
                    "duration_sec": float(item.duration_sec or 0.0),
                    "thumbnail_url": (item.thumbnail_url or "").strip()
                    or f"https://i.ytimg.com/vi/{yt_id}/hqdefault.jpg",
                }
            )
        if not selected_videos:
            raise HTTPException(status_code=400, detail="请至少选择一个有效的视频")
        pl_title = (body.title or "").strip() or f"YouTube 课程列表 ({yt_playlist_id[:12]})"
        pl_channel = (body.channel or "").strip() or str(selected_videos[0]["channel"] or "")
        pl_thumb = (body.thumbnail_url or "").strip() or str(selected_videos[0]["thumbnail_url"] or "")
        pl_desc = (body.description or "").strip()[:600]
    else:
        try:
            preview = await extract_playlist_preview(canonical_url, eff_settings)
        except ExtractionError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc
        selected_videos = list(preview["videos"])
        pl_title = (body.title or "").strip() or preview["title"]
        pl_channel = (body.channel or "").strip() or preview["channel"]
        pl_thumb = (body.thumbnail_url or "").strip() or preview["thumbnail_url"]
        pl_desc = (body.description or "").strip()[:600] or preview["description"]

    playlist_id = f"pl-{yt_playlist_id[:10]}-{uuid.uuid4().hex[:6]}"
    db.create_playlist(
        playlist_id=playlist_id,
        youtube_url=canonical_url,
        youtube_playlist_id=yt_playlist_id,
        title=pl_title,
        channel=pl_channel,
        thumbnail_url=pl_thumb,
        description=pl_desc,
        auto_cleanup_video=body.auto_cleanup_video,
    )

    for idx, v in enumerate(selected_videos, start=1):
        yt_id = str(v["youtube_id"])
        course_id = f"{yt_id}-{uuid.uuid4().hex[:6]}"
        db.create_course(
            course_id=course_id,
            youtube_url=f"https://www.youtube.com/watch?v={yt_id}",
            youtube_id=yt_id,
            title=str(v["title"]),
            channel=str(v["channel"]),
            duration_sec=float(v["duration_sec"]),  # type: ignore[arg-type]
            thumbnail_url=str(v["thumbnail_url"]),
            auto_cleanup_video=body.auto_cleanup_video,
            playlist_id=playlist_id,
            playlist_index=idx,
        )
        pipeline.start_course(course_id)

    detail = db.get_playlist(playlist_id)
    assert detail is not None
    return PlaylistDetail(**detail)


@router.get("/{playlist_id}", response_model=PlaylistDetail)
async def get_playlist(request: Request, playlist_id: str) -> PlaylistDetail:
    _validate_playlist_id(playlist_id)
    db = request.app.state.db
    detail = db.get_playlist(playlist_id)
    if not detail:
        raise HTTPException(status_code=404, detail="课程列表不存在")
    return PlaylistDetail(**detail)


@router.post("/{playlist_id}/resume-all", response_model=PlaylistDetail)
async def resume_playlist_all(request: Request, playlist_id: str) -> PlaylistDetail:
    _validate_playlist_id(playlist_id)
    db = request.app.state.db
    pipeline = request.app.state.pipeline
    detail = db.get_playlist(playlist_id)
    if not detail:
        raise HTTPException(status_code=404, detail="课程列表不存在")

    for course in detail["courses"]:
        if course["status"] in ("failed", "paused_image_config") and not pipeline.is_running(
            course["id"]
        ):
            db.update_course(
                course["id"],
                status="queued",
                stage_message="准备从断点继续执行…",
                error_message=None,
            )
            pipeline.start_course(course["id"])
            pipeline.emit_course_snapshot(course["id"])

    updated = db.get_playlist(playlist_id)
    assert updated is not None
    return PlaylistDetail(**updated)


@router.post("/{playlist_id}/relecture-all", response_model=PlaylistDetail)
async def relecture_playlist_all(request: Request, playlist_id: str) -> PlaylistDetail:
    _validate_playlist_id(playlist_id)
    db = request.app.state.db
    pipeline = request.app.state.pipeline
    detail = db.get_playlist(playlist_id)
    if not detail:
        raise HTTPException(status_code=404, detail="课程列表不存在")

    for course in detail["courses"]:
        if course["status"] in ("completed", "failed", "paused_image_config") and not pipeline.is_running(
            course["id"]
        ):
            pipeline.start_relecture_course(course["id"])

    updated = db.get_playlist(playlist_id)
    assert updated is not None
    return PlaylistDetail(**updated)


@router.delete("/{playlist_id}")
async def delete_playlist(request: Request, playlist_id: str) -> dict[str, object]:
    _validate_playlist_id(playlist_id)
    db = request.app.state.db
    pipeline = request.app.state.pipeline
    settings = request.app.state.settings

    detail = db.get_playlist(playlist_id)
    if not detail:
        raise HTTPException(status_code=404, detail="课程列表不存在")

    for course in detail["courses"]:
        await pipeline.cancel_course(course["id"])

    child_ids = db.delete_playlist(playlist_id)
    for cid in child_ids:
        course_dir = settings.course_dir(cid)
        if course_dir.is_dir():
            shutil.rmtree(course_dir, ignore_errors=True)

    return {"deleted": True, "deleted_courses": len(child_ids)}
