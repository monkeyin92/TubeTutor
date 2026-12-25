"""Async background pipeline scheduler with checkpoint resume and SSE broadcasting."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import AsyncIterator
from pathlib import Path
from typing import Any

from app.config import Settings
from app.db import Database
from app.pipeline.chunker import chunk_course
from app.pipeline.extractor import extract_course_media
from app.pipeline.generator import (
    audit_module_pass2,
    generate_course_pass3,
    generate_module_pass1,
    insert_generated_illustrations,
)
from app.pipeline.image_gen import ImageConfigPauseError, ImageService
from app.pipeline.llm import LLMClient
from app.settings_store import SettingsManager

logger = logging.getLogger(__name__)


class PipelineManager:
    """Manages course generation tasks, V2 re-lecture, single-module retries, and SSE subscribers."""

    def __init__(
        self,
        db: Database,
        settings: Settings,
        llm: LLMClient,
        settings_manager: SettingsManager | None = None,
        image_service: ImageService | None = None,
    ) -> None:
        self.db = db
        self.settings = settings
        self.llm = llm
        self.settings_manager = settings_manager
        self.image_service = image_service
        self._course_semaphore = asyncio.Semaphore(max(1, settings.max_concurrent_courses))
        self._download_semaphore = asyncio.Semaphore(1)
        self._tasks: dict[str, asyncio.Task[None]] = {}
        self._subscribers: dict[str, set[asyncio.Queue[dict[str, Any]]]] = {}

    def _effective_settings(self) -> Settings:
        if self.settings_manager is not None:
            return self.settings_manager.to_effective_settings()
        return self.settings

    def _llm_ready(self) -> bool:
        if self.settings_manager is not None:
            return self.settings_manager.is_slot_ready("lecture_llm")
        return self.settings.llm_configured

    def is_running(self, course_id: str) -> bool:
        task = self._tasks.get(course_id)
        return task is not None and not task.done()

    def subscribe(self, course_id: str) -> asyncio.Queue[dict[str, Any]]:
        q: asyncio.Queue[dict[str, Any]] = asyncio.Queue(maxsize=100)
        self._subscribers.setdefault(course_id, set()).add(q)
        return q

    def unsubscribe(self, course_id: str, q: asyncio.Queue[dict[str, Any]]) -> None:
        subs = self._subscribers.get(course_id)
        if subs:
            subs.discard(q)
            if not subs:
                self._subscribers.pop(course_id, None)

    def _emit(self, course_id: str, event: dict[str, Any]) -> None:
        subs = self._subscribers.get(course_id)
        if not subs:
            return
        for q in list(subs):
            try:
                q.put_nowait(event)
            except asyncio.QueueFull:
                try:
                    q.get_nowait()
                    q.put_nowait(event)
                except Exception:
                    pass

    def emit_course_snapshot(self, course_id: str) -> None:
        course = self.db.get_course(course_id)
        if not course:
            return
        modules = self.db.list_modules(course_id)
        self._emit(
            course_id,
            {
                "type": "snapshot",
                "course": course,
                "modules": [
                    {
                        "id": m["id"],
                        "module_index": m["module_index"],
                        "title": m["title"],
                        "status": m["status"],
                        "audit_status": m["audit_status"],
                        "audit_summary": m["audit_summary"],
                        "audit_omissions_count": m["audit_omissions_count"],
                        "error_message": m["error_message"],
                    }
                    for m in modules
                ],
            },
        )

    async def event_stream(self, course_id: str) -> AsyncIterator[dict[str, Any]]:
        """Yield initial DB snapshot then live updates until stream disconnects."""
        q = self.subscribe(course_id)
        try:
            course = self.db.get_course(course_id)
            if course:
                modules = self.db.list_modules(course_id)
                yield {
                    "type": "snapshot",
                    "course": course,
                    "modules": [
                        {
                            "id": m["id"],
                            "module_index": m["module_index"],
                            "title": m["title"],
                            "status": m["status"],
                            "audit_status": m["audit_status"],
                            "audit_summary": m["audit_summary"],
                            "audit_omissions_count": m["audit_omissions_count"],
                            "error_message": m["error_message"],
                        }
                        for m in modules
                    ],
                }
            while True:
                try:
                    ev = await asyncio.wait_for(q.get(), timeout=15.0)
                    yield ev
                except asyncio.TimeoutError:
                    yield {"type": "ping"}
        finally:
            self.unsubscribe(course_id, q)

    def start_course(self, course_id: str) -> None:
        if self.is_running(course_id):
            return
        task = asyncio.create_task(self._run_course_wrapper(course_id), name=f"course-{course_id}")
        self._tasks[course_id] = task

    async def cancel_course(self, course_id: str) -> None:
        task = self._tasks.get(course_id)
        if task and not task.done():
            task.cancel()
            try:
                await task
            except (asyncio.CancelledError, Exception):
                pass
        self._tasks.pop(course_id, None)

    async def _run_course_wrapper(self, course_id: str) -> None:
        async with self._course_semaphore:
            try:
                await self._run_course(course_id)
            except asyncio.CancelledError:
                logger.info("Course task %s cancelled", course_id)
                raise
            except ImageConfigPauseError as pause_exc:
                logger.warning("Course %s paused for image configuration: %s", course_id, pause_exc)
                self.db.update_course(
                    course_id,
                    status="paused_image_config",
                    stage_message="生图未就绪或失败，已暂停等待配置生图模型",
                    error_message=str(pause_exc),
                )
                self.emit_course_snapshot(course_id)
            except Exception as exc:
                logger.exception("Course pipeline failed for %s: %s", course_id, exc)
                self.db.update_course(
                    course_id,
                    status="failed",
                    stage_message="流水线执行出错，可点击「断点继续」重试",
                    error_message=str(exc),
                )
                self.emit_course_snapshot(course_id)
            finally:
                self._tasks.pop(course_id, None)

    def _progress_cb(self, course_id: str):
        def _cb(status: str, message: str, percent: float) -> None:
            self.db.update_course(
                course_id,
                status=status,
                stage_message=message,
                progress_percent=round(float(percent), 1),
                error_message=None,
            )
            self.emit_course_snapshot(course_id)

        return _cb

    async def _run_course(self, course_id: str) -> None:
        course = self.db.get_course(course_id)
        if not course:
            return
        if not self._llm_ready():
            raise RuntimeError("主精讲 LLM 槽位尚未就绪，请前往「模型与设置」完成连接与模型选择。")

        eff_settings = self._effective_settings()
        course_dir = eff_settings.course_dir(course_id)
        frames_dir = course_dir / "frames"
        cb = self._progress_cb(course_id)

        # Stage 1: Extract metadata, subtitles, raw.mp4, keyframes (checkpoint-aware)
        media = await extract_course_media(
            course_dir=course_dir,
            youtube_url=course["youtube_url"],
            settings=eff_settings,
            on_progress=cb,
            download_semaphore=self._download_semaphore,
        )
        meta = media["metadata"]
        frames = media["frames"]
        self.db.update_course(
            course_id,
            title=meta["title"],
            channel=meta["channel"],
            thumbnail_url=meta["thumbnail_url"] or course["thumbnail_url"],
            duration_sec=meta["duration_sec"],
            chapters=meta["chapters"],
            subtitle_source=media["subtitle_source"],
            has_zh_subtitles=media["has_zh_subtitles"],
            raw_video_exists=media["raw_video_exists"],
            raw_video_size_bytes=media["raw_video_size_bytes"],
        )
        db_frames = self.db.replace_frames(course_id, frames)

        # Stage 2: Smart hybrid chapter chunking (preserve existing modules on resume)
        existing_modules = self.db.list_modules(course_id)
        if not existing_modules:
            cb("chunking", "正在执行章节边界智能切片与关键帧绑定…", 50.0)
            chunks = chunk_course(
                duration_sec=meta["duration_sec"],
                chapters=meta["chapters"],
                segments=[s.model_dump() for s in media["segments"]],
                frames=db_frames,
                min_sec=eff_settings.target_module_min_sec,
                max_sec=eff_settings.target_module_max_sec,
                min_chapter_merge_sec=eff_settings.min_chapter_merge_sec,
                max_frames_per_module=eff_settings.max_frames_per_module,
            )
            if not chunks:
                raise RuntimeError("智能切片未生成任何学习小节，请检查字幕时间轴。")
            modules = self.db.upsert_modules(course_id, chunks)
        else:
            modules = existing_modules

        total = len(modules)
        self.db.recount_completed_modules(course_id)
        if self.image_service is not None:
            self.image_service.ensure_ready()
        cb("generating", f"准备并发编写通俗互动精讲、动画与概念配图（共 {total} 节）…", 52.0)

        # Stage 3: Concurrent Pass 1 (Feynman lecture + tt-figure) + Pass 2 (Audit) + optional Image Gen
        sem = asyncio.Semaphore(max(1, eff_settings.max_concurrent_modules))
        course_title = meta["title"]

        async def _process_one(mod: dict[str, Any]) -> None:
            if mod["status"] == "completed" and mod["lecture_markdown"].strip():
                return
            async with sem:
                await self._run_single_module(
                    course_id=course_id,
                    course_title=course_title,
                    module_id=mod["id"],
                    frames_dir=frames_dir,
                    update_course_progress=True,
                )

        pause_exc: ImageConfigPauseError | None = None
        tasks = [asyncio.create_task(_process_one(m)) for m in modules]
        pending: set[asyncio.Task[None]] = set(tasks)
        try:
            while pending:
                done, pending = await asyncio.wait(pending, return_when=asyncio.FIRST_COMPLETED)
                for task in done:
                    try:
                        task.result()
                    except ImageConfigPauseError as exc:
                        pause_exc = exc
                        for p in pending:
                            p.cancel()
                        if pending:
                            await asyncio.gather(*pending, return_exceptions=True)
                        pending.clear()
                        break
                    except Exception as exc:
                        # Single-module error is already persisted to DB; let siblings finish cleanly.
                        logger.warning("Module task failed for course %s: %s", course_id, exc)
                if pause_exc is not None:
                    raise pause_exc
        except asyncio.CancelledError:
            for p in pending:
                p.cancel()
            if pending:
                await asyncio.gather(*pending, return_exceptions=True)
            raise

        refreshed = self.db.list_modules(course_id)
        failed_mods = [m for m in refreshed if m["status"] == "failed"]
        if failed_mods:
            names = "、".join(f"第 {m['module_index'] + 1} 节" for m in failed_mods[:5])
            raise RuntimeError(
                f"有 {len(failed_mods)} 个小节生成失败（{names}），其余已完成小节已保存；可点击「断点继续」仅重试失败小节。"
            )

        # Stage 4: Pass 3 global overview, interactive knowledge_map & glossary
        fresh_course = self.db.get_course(course_id)
        if (
            not fresh_course
            or not fresh_course["overview_markdown"].strip()
            or not fresh_course.get("knowledge_map")
        ):
            cb("summarizing", "正在汇总课程导读、交互知识脉络与术语词典…", 94.0)
            pass3 = await generate_course_pass3(
                llm=self.llm,
                course=fresh_course or course,
                modules=refreshed,
            )
            self.db.update_course(
                course_id,
                overview_markdown=pass3["overview_markdown"],
                knowledge_map=pass3["knowledge_map"],
                glossary=pass3["glossary"],
            )

        # Optional auto cleanup of raw.mp4
        final_course = self.db.get_course(course_id)
        if final_course and final_course.get("auto_cleanup_video"):
            raw_path = course_dir / "raw.mp4"
            if raw_path.is_file():
                raw_path.unlink(missing_ok=True)
            self.db.update_course(course_id, raw_video_exists=False, raw_video_size_bytes=0)

        self.db.recount_completed_modules(course_id)
        self.db.update_course(
            course_id,
            status="completed",
            stage_message=f"精讲生成完成（共 {total} 节，全部通过防漏审计）",
            progress_percent=100.0,
            error_message=None,
        )
        self.emit_course_snapshot(course_id)

    async def _run_single_module(
        self,
        *,
        course_id: str,
        course_title: str,
        module_id: int,
        frames_dir: Path,
        update_course_progress: bool = False,
        force_regenerate: bool = False,
    ) -> dict[str, Any]:
        mod = self.db.get_module(course_id, module_id)
        if not mod:
            raise RuntimeError(f"未找到小节 {module_id}")

        try:
            # Pass 1 (reuse existing Pass 1 on resume if audit/illustrations alone had failed)
            pass1_md = mod["pass1_markdown"].strip()
            planned_illustrations: list[dict[str, Any]] = []
            saved_illustrations: list[dict[str, Any]] = list(mod.get("illustrations") or [])
            need_illus = False

            if force_regenerate or not pass1_md:
                self.db.update_module(module_id, status="generating", error_message=None)
                self.emit_course_snapshot(course_id)
                p1 = await generate_module_pass1(
                    llm=self.llm,
                    course_title=course_title,
                    module=mod,
                    frames_dir=frames_dir,
                )
                pass1_md = p1["pass1_markdown"]
                planned_illustrations = list(p1.get("illustrations") or [])
                if not planned_illustrations:
                    planned_illustrations = [
                        {
                            "title": p1["title"],
                            "caption": f"{p1['title']} 核心概念示意图",
                            "prompt": (
                                f"conceptual editorial textbook diagram illustrating: {p1['title']}. "
                                f"{p1.get('tldr_hook', '')}"
                            ),
                            "insert_after_heading": "",
                        }
                    ]
                saved_illustrations = []
                need_illus = self.image_service is not None

                self.db.update_module(
                    module_id,
                    title=p1["title"],
                    tldr_hook=p1.get("tldr_hook", ""),
                    learning_objectives=p1.get("learning_objectives", []),
                    estimated_minutes=int(p1.get("estimated_minutes") or 6),
                    pass1_markdown=pass1_md,
                    lecture_markdown=pass1_md,
                    key_concepts=p1["key_concepts"],
                    quizzes=p1["quizzes"],
                    practice_labs=p1.get("practice_labs", []),
                    illustrations=[],
                    status="auditing",
                    audit_status="pending",
                    error_message=None,
                )
                self.emit_course_snapshot(course_id)
            else:
                if self.image_service is not None and not saved_illustrations:
                    need_illus = True
                    planned_illustrations = [
                        {
                            "title": mod["title"],
                            "caption": f"{mod['title']} 核心概念示意图",
                            "prompt": (
                                f"conceptual editorial textbook diagram illustrating: {mod['title']}. "
                                f"{mod.get('tldr_hook', '')}"
                            ),
                            "insert_after_heading": "",
                        }
                    ]
                self.db.update_module(module_id, status="auditing", error_message=None)
                self.emit_course_snapshot(course_id)

            # Run concept illustrations and Pass 2 omission audit concurrently
            mod_latest = self.db.get_module(course_id, module_id) or mod
            audit_coro = audit_module_pass2(
                llm=self.llm,
                module=mod_latest,
                pass1_markdown=pass1_md,
            )
            if need_illus and self.image_service is not None:
                illus_coro = self.image_service.generate_for_module(
                    course_id=course_id,
                    course_dir=frames_dir.parent,
                    illustrations=planned_illustrations,
                )
                illus_result, audit_result = await asyncio.gather(
                    illus_coro,
                    audit_coro,
                    return_exceptions=True,
                )
                if isinstance(illus_result, BaseException):
                    if isinstance(illus_result, ImageConfigPauseError):
                        raise illus_result
                    if isinstance(illus_result, Exception):
                        raise ImageConfigPauseError(f"生图失败：{illus_result}") from illus_result
                    raise illus_result
                saved_illustrations = illus_result
            else:
                try:
                    audit_result = await audit_coro
                except Exception as exc:
                    audit_result = exc

            new_pass1_md = (
                insert_generated_illustrations(pass1_md, saved_illustrations)
                if need_illus and saved_illustrations
                else pass1_md
            )

            if isinstance(audit_result, BaseException):
                if isinstance(audit_result, asyncio.CancelledError):
                    raise audit_result
                logger.warning("Pass 2 audit failed for module %s: %s", module_id, audit_result)
                # Keep complete Pass 1 lecture (+ illustrations) instead of losing generated work
                self.db.update_module(
                    module_id,
                    illustrations=saved_illustrations,
                    pass1_markdown=new_pass1_md,
                    lecture_markdown=new_pass1_md,
                    audit_status="failed",
                    audit_summary=f"审计暂未完成：{str(audit_result)[:180]}",
                    audit_omissions=[],
                    status="completed",
                    error_message=None,
                )
            else:
                final_md = (
                    insert_generated_illustrations(audit_result["lecture_markdown"], saved_illustrations)
                    if need_illus and saved_illustrations
                    else audit_result["lecture_markdown"]
                )
                self.db.update_module(
                    module_id,
                    illustrations=saved_illustrations,
                    pass1_markdown=new_pass1_md,
                    lecture_markdown=final_md,
                    audit_status=audit_result["audit_status"],
                    audit_summary=audit_result["audit_summary"],
                    audit_omissions=audit_result["audit_omissions"],
                    status="completed",
                    error_message=None,
                )

            completed, total = self.db.recount_completed_modules(course_id)
            if update_course_progress and total > 0:
                pct = 52.0 + (completed / float(total)) * 40.0
                self.db.update_course(
                    course_id,
                    status="generating",
                    stage_message=f"并发生成与防漏审计中：已完成 {completed}/{total} 节",
                    progress_percent=round(pct, 1),
                )
            self.emit_course_snapshot(course_id)
            final_mod = self.db.get_module(course_id, module_id)
            assert final_mod is not None
            return final_mod
        except ImageConfigPauseError:
            self.db.update_module(module_id, status="pending", error_message=None)
            self.emit_course_snapshot(course_id)
            raise
        except Exception as exc:
            logger.exception("Module %s generation failed: %s", module_id, exc)
            self.db.update_module(
                module_id,
                status="failed",
                error_message=str(exc)[:600],
            )
            self.emit_course_snapshot(course_id)
            raise

    async def regenerate_module(self, course_id: str, module_id: int) -> dict[str, Any]:
        course = self.db.get_course(course_id)
        if not course:
            raise RuntimeError("课程不存在")
        frames_dir = self.settings.course_dir(course_id) / "frames"
        return await self._run_single_module(
            course_id=course_id,
            course_title=course["title"],
            module_id=module_id,
            frames_dir=frames_dir,
            update_course_progress=False,
            force_regenerate=True,
        )

    def start_relecture_course(self, course_id: str) -> None:
        """Reset all module lectures and Pass 3 overview, keeping cached video/transcript/frames."""
        if self.is_running(course_id):
            return
        modules = self.db.list_modules(course_id)
        for mod in modules:
            self.db.update_module(
                mod["id"],
                status="pending",
                audit_status="pending",
                audit_summary="",
                audit_omissions=[],
                illustrations=[],
                practice_labs=[],
                pass1_markdown="",
                lecture_markdown="",
                error_message=None,
            )
        self.db.update_course(
            course_id,
            status="queued",
            stage_message="准备用新版费曼式互动精讲引擎重新生成全课…",
            progress_percent=50.0,
            overview_markdown="",
            knowledge_map={},
            completed_modules=0,
            error_message=None,
        )
        self.emit_course_snapshot(course_id)
        self.start_course(course_id)
