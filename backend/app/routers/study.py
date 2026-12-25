"""Interactive study routes: progress, single-module regen, bilingual translation, TTS audio, AI Tutor, quizzes."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from fastapi import APIRouter, HTTPException, Request
from fastapi.responses import Response, StreamingResponse

from app.pipeline.exporter import format_timestamp
from app.pipeline.generator import (
    format_transcript_with_timestamps,
    grade_short_answer,
    translate_module_segments,
)
from app.pipeline.image_gen import ImageConfigPauseError
from app.pipeline.practice import (
    evaluate_practice_submission,
    generate_practice_labs_for_module,
    run_code_tests,
)
from app.routers.courses import stream_file_range
from app.schemas import (
    ModuleAudioManifest,
    ModuleDetail,
    PracticeRunRequest,
    PracticeRunResult,
    PracticeSubmissionOut,
    PracticeSubmitRequest,
    ProgressUpdateRequest,
    QuizAttemptOut,
    QuizSubmitRequest,
    TutorMessageOut,
    TutorRequest,
)

router = APIRouter(prefix="/api/courses/{course_id}/modules/{module_id}", tags=["study"])

_SAFE_ID_RE = re.compile(r"^[A-Za-z0-9_-]+$")


def _get_course_and_module(request: Request, course_id: str, module_id: int) -> tuple[dict[str, Any], dict[str, Any]]:
    if not _SAFE_ID_RE.match(course_id):
        raise HTTPException(status_code=400, detail="无效的课程 ID")
    db = request.app.state.db
    course = db.get_course(course_id)
    if not course:
        raise HTTPException(status_code=404, detail="课程不存在")
    mod = db.get_module(course_id, module_id)
    if not mod:
        raise HTTPException(status_code=404, detail="小节不存在")
    return course, mod


@router.patch("/progress", response_model=ModuleDetail)
async def update_module_progress(
    request: Request,
    course_id: str,
    module_id: int,
    body: ProgressUpdateRequest,
) -> ModuleDetail:
    _get_course_and_module(request, course_id, module_id)
    db = request.app.state.db
    db.update_module(module_id, is_completed=body.is_completed)
    updated = db.get_module(course_id, module_id)
    assert updated is not None
    return ModuleDetail(**updated)


@router.post("/regenerate", response_model=ModuleDetail)
async def regenerate_module(
    request: Request,
    course_id: str,
    module_id: int,
) -> ModuleDetail:
    _get_course_and_module(request, course_id, module_id)
    pipeline = request.app.state.pipeline
    try:
        updated = await pipeline.regenerate_module(course_id, module_id)
    except ImageConfigPauseError as exc:
        raise HTTPException(status_code=409, detail=str(exc)) from exc
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"重生成失败：{exc}") from exc
    return ModuleDetail(**updated)


@router.post("/translate-subtitles", response_model=ModuleDetail)
async def translate_subtitles(
    request: Request,
    course_id: str,
    module_id: int,
) -> ModuleDetail:
    _, mod = _get_course_and_module(request, course_id, module_id)
    db = request.app.state.db
    llm = request.app.state.llm
    mgr = request.app.state.settings_manager
    if not mgr.is_slot_ready("audit_llm"):
        raise HTTPException(status_code=400, detail="审计/翻译模型尚未就绪，请前往设置中心配置")

    segments = mod.get("segments") or []
    if not segments:
        raise HTTPException(status_code=400, detail="本节没有可翻译的字幕")

    if not mod.get("zh_translated") or not all(s.get("zh") for s in segments):
        try:
            translated = await translate_module_segments(llm=llm, segments=segments)
        except Exception as exc:
            raise HTTPException(status_code=500, detail=f"字幕翻译失败：{exc}") from exc
        db.update_module(module_id, segments=translated, zh_translated=True)

    updated = db.get_module(course_id, module_id)
    assert updated is not None
    return ModuleDetail(**updated)


# ---------------- Module Audio Narration (Qwen3-TTS / MLX / HTTP) ----------------

@router.get("/audio", response_model=ModuleAudioManifest)
async def get_module_audio(
    request: Request,
    course_id: str,
    module_id: int,
) -> ModuleAudioManifest:
    _get_course_and_module(request, course_id, module_id)
    tts = request.app.state.tts
    return ModuleAudioManifest(**tts.get_manifest(course_id, module_id))


@router.post("/audio/generate", response_model=ModuleAudioManifest)
async def generate_module_audio(
    request: Request,
    course_id: str,
    module_id: int,
    force: bool = False,
) -> ModuleAudioManifest:
    _, mod = _get_course_and_module(request, course_id, module_id)
    tts = request.app.state.tts
    lecture = (mod.get("lecture_markdown") or "").strip()
    if not lecture:
        raise HTTPException(status_code=400, detail="本节尚未生成讲义内容，暂无法合成语音")
    try:
        manifest = await tts.generate_module_audio(
            course_id=course_id,
            module_id=module_id,
            lecture_markdown=lecture,
            force=force,
        )
    except Exception as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    return ModuleAudioManifest(**manifest)


@router.get("/audio/{filename}")
async def stream_module_audio(
    request: Request,
    course_id: str,
    module_id: int,
    filename: str,
) -> Response:
    _get_course_and_module(request, course_id, module_id)
    safe_name = Path(filename).name
    if safe_name != filename or not safe_name.endswith(".mp3"):
        raise HTTPException(status_code=400, detail="非法的音频文件名")
    tts = request.app.state.tts
    audio_dir = tts.module_audio_dir(course_id, module_id)
    target = (audio_dir / safe_name).resolve()
    if audio_dir.resolve() not in target.parents:
        raise HTTPException(status_code=400, detail="非法的音频路径")
    return stream_file_range(target, request.headers.get("range"), "audio/mpeg")


# ---------------- AI Tutor (Multimodal + SSE Streaming) ----------------

@router.get("/tutor", response_model=list[TutorMessageOut])
async def list_tutor_messages(
    request: Request,
    course_id: str,
    module_id: int,
) -> list[TutorMessageOut]:
    _get_course_and_module(request, course_id, module_id)
    db = request.app.state.db
    rows = db.list_tutor_messages(course_id, module_id)
    return [TutorMessageOut(**r) for r in rows]


@router.delete("/tutor")
async def clear_tutor_messages(
    request: Request,
    course_id: str,
    module_id: int,
) -> dict[str, int]:
    _get_course_and_module(request, course_id, module_id)
    db = request.app.state.db
    deleted = db.clear_tutor_messages(course_id, module_id)
    return {"deleted": deleted}


@router.post("/tutor/stream")
async def stream_tutor_reply(
    request: Request,
    course_id: str,
    module_id: int,
    body: TutorRequest,
) -> StreamingResponse:
    course, mod = _get_course_and_module(request, course_id, module_id)
    db = request.app.state.db
    llm = request.app.state.llm
    settings = request.app.state.settings

    mgr = request.app.state.settings_manager
    if not mgr.is_slot_ready("tutor_llm"):
        raise HTTPException(
            status_code=400,
            detail="AI 私教模型尚未就绪，请前往「模型与设置」完成配置。",
        )

    existing_history = db.list_tutor_messages(course_id, module_id)
    user_msg = db.add_tutor_message(
        course_id=course_id,
        module_id=module_id,
        role="user",
        content=body.message.strip(),
        quoted_text=body.quoted_text.strip() if body.quoted_text else None,
        included_images=body.include_images,
    )

    frames_dir = settings.course_dir(course_id) / "frames"
    image_items: list[tuple[str, Path]] = []
    if body.include_images:
        for f in (mod.get("bound_frames") or [])[:6]:
            p = frames_dir / str(f["filename"])
            if p.is_file():
                ts = format_timestamp(float(f["timestamp"]))
                image_items.append((f"{f['filename']} [{ts}]", p))

    transcript_text = format_transcript_with_timestamps(mod.get("segments") or [])
    lecture_text = (mod.get("lecture_markdown") or "")[:14000]
    ts_range = f"{format_timestamp(float(mod['start_sec']))} – {format_timestamp(float(mod['end_sec']))}"

    system_prompt = (
        f"你是 TubeTutor 的专属 1 对 1 课程私教，正在辅导课程《{course['title']}》的"
        f"第 {int(mod['module_index']) + 1} 节「{mod['title']}」（时间范围 [{ts_range}]）。\n"
        "请严格依据下方【本节原始英文字幕】、【本节中文精讲稿】以及附带的关键帧图片精准答疑：\n"
        "- 回答应清晰、深入、循序渐进，尽量标注原片时间戳 `[MM:SS]` 方便学生回看；\n"
        "- 优先使用生活化比喻、Markdown 表格与分步白话拆解讲透原理，非必要不甩数学公式；只有学生主动问到公式或确实绕不开时才展示公式，并把每个符号翻译成人话；代码使用带语言标记的代码块；\n"
        "- 如果问题超出本节内容，先明确说明，再结合通用知识给出严谨补充。"
        f"\n\n### 本节中文精讲稿\n{lecture_text}\n\n"
        f"### 本节原始英文字幕\n{transcript_text[:14000]}"
    )

    user_prompt = body.message.strip()
    if body.quoted_text and body.quoted_text.strip():
        user_prompt = f"学生划词引用了讲义中的这段内容：\n> {body.quoted_text.strip()}\n\n学生的提问：\n{user_prompt}"

    history_payload = [
        {"role": m["role"], "content": m["content"]}
        for m in existing_history[-8:]
    ]

    async def _gen():
        yield f"event: user_message\ndata: {json.dumps(user_msg, ensure_ascii=False)}\n\n"
        chunks: list[str] = []
        try:
            async for delta in llm.stream_chat(
                system_prompt=system_prompt,
                history=history_payload,
                user_text=user_prompt,
                image_items=image_items,
                stage="tutor",
                temperature=0.35,
            ):
                if await request.is_disconnected():
                    break
                chunks.append(delta)
                yield f"event: token\ndata: {json.dumps({'delta': delta}, ensure_ascii=False)}\n\n"
            full_reply = "".join(chunks).strip() or "（未收到模型回复，请重试）"
            assistant_msg = db.add_tutor_message(
                course_id=course_id,
                module_id=module_id,
                role="assistant",
                content=full_reply,
                included_images=bool(image_items),
            )
            yield f"event: done\ndata: {json.dumps(assistant_msg, ensure_ascii=False)}\n\n"
        except Exception as exc:
            err_payload = json.dumps({"error": str(exc)}, ensure_ascii=False)
            yield f"event: error\ndata: {err_payload}\n\n"

    return StreamingResponse(
        _gen(),
        media_type="text/event-stream",
        headers={
            "Cache-Control": "no-cache",
            "Connection": "keep-alive",
            "X-Accel-Buffering": "no",
        },
    )


# ---------------- Quizzes ----------------

@router.get("/quizzes/attempts", response_model=list[QuizAttemptOut])
async def list_quiz_attempts(
    request: Request,
    course_id: str,
    module_id: int,
) -> list[QuizAttemptOut]:
    _get_course_and_module(request, course_id, module_id)
    db = request.app.state.db
    rows = db.list_quiz_attempts(course_id, module_id)
    return [QuizAttemptOut(**r) for r in rows]


@router.post("/quizzes/{quiz_index}/submit", response_model=QuizAttemptOut)
async def submit_quiz_answer(
    request: Request,
    course_id: str,
    module_id: int,
    quiz_index: int,
    body: QuizSubmitRequest,
) -> QuizAttemptOut:
    _, mod = _get_course_and_module(request, course_id, module_id)
    db = request.app.state.db
    llm = request.app.state.llm
    settings = request.app.state.settings

    quizzes = mod.get("quizzes") or []
    if quiz_index < 0 or quiz_index >= len(quizzes):
        raise HTTPException(status_code=404, detail="测验题不存在")

    quiz = quizzes[quiz_index]
    user_ans = body.user_answer.strip()
    ref_ans = str(quiz.get("answer", "")).strip()
    explanation = str(quiz.get("explanation", "")).strip()

    if quiz.get("type") == "mcq":
        # Extract leading option letter (A/B/C/D)
        u_letter = re.match(r"^\s*([A-Fa-f])", user_ans)
        r_letter = re.match(r"^\s*([A-Fa-f])", ref_ans)
        if u_letter and r_letter:
            is_correct = u_letter.group(1).upper() == r_letter.group(1).upper()
        else:
            is_correct = user_ans.lower() == ref_ans.lower()
        score = 100 if is_correct else 0
        feedback = explanation or (
            "回答正确！" if is_correct else f"正确答案是：{ref_ans}"
        )
    else:
        if request.app.state.settings_manager.is_slot_ready("tutor_llm"):
            try:
                graded = await grade_short_answer(
                    llm=llm,
                    question=str(quiz.get("question", "")),
                    reference_answer=ref_ans,
                    explanation=explanation,
                    user_answer=user_ans,
                    lecture_excerpt=str(mod.get("lecture_markdown", "")),
                )
                score = graded["score"]
                is_correct = graded["is_correct"]
                feedback = graded["feedback"]
            except Exception as exc:
                score = None
                is_correct = None
                feedback = f"AI 批改暂时不可用（{exc}）。请对照参考答案自查：{ref_ans}"
        else:
            score = None
            is_correct = None
            feedback = f"尚未配置 AI 私教后端，请对照参考答案自查：{ref_ans}"

    attempt = db.upsert_quiz_attempt(
        course_id=course_id,
        module_id=module_id,
        quiz_index=quiz_index,
        user_answer=user_ans,
        is_correct=is_correct,
        score=score,
        ai_feedback=feedback,
    )
    return QuizAttemptOut(**attempt)


# ---------------- 3-Mode Active Coding Practice Labs ----------------

@router.get("/practice/submissions", response_model=list[PracticeSubmissionOut])
async def list_practice_submissions(
    request: Request,
    course_id: str,
    module_id: int,
) -> list[PracticeSubmissionOut]:
    _get_course_and_module(request, course_id, module_id)
    rows = request.app.state.db.list_practice_submissions(course_id, module_id)
    return [PracticeSubmissionOut(**r) for r in rows]


@router.post("/practice/generate", response_model=ModuleDetail)
async def generate_module_practice_labs(
    request: Request,
    course_id: str,
    module_id: int,
) -> ModuleDetail:
    course, mod = _get_course_and_module(request, course_id, module_id)
    mgr = request.app.state.settings_manager
    if not mgr.is_slot_ready("lecture_llm"):
        raise HTTPException(status_code=400, detail="主 LLM 槽位尚未就绪，请前往设置中心配置")
    try:
        labs = await generate_practice_labs_for_module(
            llm=request.app.state.llm,
            course_title=course["title"],
            module=mod,
        )
    except Exception as exc:
        raise HTTPException(status_code=500, detail=f"生成实战练手题失败：{exc}") from exc
    db = request.app.state.db
    db.update_module(module_id, practice_labs=[l.model_dump() for l in labs])
    updated = db.get_module(course_id, module_id)
    assert updated is not None
    return ModuleDetail(**updated)


@router.post("/practice/{lab_index}/run", response_model=PracticeRunResult)
async def run_practice_lab(
    request: Request,
    course_id: str,
    module_id: int,
    lab_index: int,
    body: PracticeRunRequest,
) -> PracticeRunResult:
    _, mod = _get_course_and_module(request, course_id, module_id)
    labs = mod.get("practice_labs") or []
    if lab_index < 0 or lab_index >= len(labs):
        raise HTTPException(status_code=404, detail="练手题目不存在")
    lab = labs[lab_index]
    result = await run_code_tests(
        language=str(lab.get("language") or "python"),
        user_code=body.code,
        test_code=str(lab.get("test_code") or ""),
    )
    return PracticeRunResult(**result)


@router.post("/practice/{lab_index}/submit", response_model=PracticeSubmissionOut)
async def submit_practice_lab(
    request: Request,
    course_id: str,
    module_id: int,
    lab_index: int,
    body: PracticeSubmitRequest,
) -> PracticeSubmissionOut:
    _, mod = _get_course_and_module(request, course_id, module_id)
    labs = mod.get("practice_labs") or []
    if lab_index < 0 or lab_index >= len(labs):
        raise HTTPException(status_code=404, detail="练手题目不存在")
    lab = labs[lab_index]
    mode = str(lab.get("mode") or body.mode)

    test_res: dict[str, object] | None = None
    test_output_str = ""
    if mode in ("fill_core", "bug_hunt") and str(lab.get("test_code") or "").strip():
        test_res = await run_code_tests(
            language=str(lab.get("language") or "python"),
            user_code=body.code,
            test_code=str(lab.get("test_code") or ""),
        )
        parts = []
        if test_res.get("stdout"):
            parts.append(str(test_res["stdout"]))
        if test_res.get("stderr"):
            parts.append(str(test_res["stderr"]))
        if not parts and test_res.get("message"):
            parts.append(str(test_res["message"]))
        test_output_str = "\n".join(parts)

    mgr = request.app.state.settings_manager
    if mgr.is_slot_ready("tutor_llm"):
        try:
            eval_res = await evaluate_practice_submission(
                llm=request.app.state.llm,
                lab=lab,
                user_code=body.code,
                user_notes=body.notes,
                test_result=test_res,
            )
            score = eval_res["score"]
            passed = eval_res["passed"]
            feedback = eval_res["feedback"]
        except Exception as exc:
            passed = bool(test_res["passed"]) if test_res and test_res.get("executed") else None
            score = (100 if passed else 40) if passed is not None else None
            feedback = f"AI 评审暂不可用（{exc}）。单元测试结果：{'全部通过' if passed else '未通过或未执行'}。"
    else:
        passed = bool(test_res["passed"]) if test_res and test_res.get("executed") else None
        score = (100 if passed else 40) if passed is not None else None
        feedback = "AI 私教尚未配置，请对照单元测试与参考答案自查盲区。"

    saved = request.app.state.db.upsert_practice_submission(
        course_id=course_id,
        module_id=module_id,
        lab_index=lab_index,
        mode=mode,
        user_code=body.code,
        user_notes=body.notes,
        passed=passed,
        score=score,
        test_output=test_output_str,
        ai_feedback=feedback,
    )
    return PracticeSubmissionOut(**saved)
