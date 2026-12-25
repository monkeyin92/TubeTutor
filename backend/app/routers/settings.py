"""Settings Center API: runtime config, secret-safe CRUD, local auto-discovery & live slot tests."""

from __future__ import annotations

import base64
import time

from fastapi import APIRouter, HTTPException, Request

from app.pipeline.image_gen import ImageService
from app.pipeline.llm import LLMClient
from app.pipeline.tts import TTSService
from app.schemas import (
    ConnectionTestRequest,
    ConnectionTestResponse,
    LocalDiscoveryResponse,
    RuntimeSettingsIn,
    RuntimeSettingsOut,
    SlotTestRequest,
    SlotTestResponse,
)
from app.settings_store import (
    LOCAL_LMSTUDIO_URL,
    LOCAL_OLLAMA_URL,
    fetch_openai_models,
    is_masked_value,
)

router = APIRouter(prefix="/api/settings", tags=["settings"])


@router.get("", response_model=RuntimeSettingsOut)
async def get_settings_route(request: Request) -> RuntimeSettingsOut:
    mgr = request.app.state.settings_manager
    return mgr.get_runtime().to_public_out()


@router.put("", response_model=RuntimeSettingsOut)
async def update_settings_route(request: Request, body: RuntimeSettingsIn) -> RuntimeSettingsOut:
    mgr = request.app.state.settings_manager
    updated = mgr.update_runtime(body)
    # Keep app.state.settings synchronized for convenience
    request.app.state.settings = mgr.to_effective_settings(updated)
    return updated.to_public_out()


@router.get("/discover", response_model=LocalDiscoveryResponse)
async def discover_providers_route(request: Request) -> LocalDiscoveryResponse:
    mgr = request.app.state.settings_manager
    return await mgr.discover_all()


@router.post("/connections/test", response_model=ConnectionTestResponse)
async def test_connection_route(request: Request, body: ConnectionTestRequest) -> ConnectionTestResponse:
    mgr = request.app.state.settings_manager
    rc = mgr.get_runtime()

    # Local provider test
    if body.source in ("local_codex", "local_agy", "local_claude", "local_mlx_tts", "local_mlx_stt"):
        disc = await mgr.discover_all()
        hit = next((p for p in disc.providers if p.id == body.source), None)
        if not hit or not hit.available:
            return ConnectionTestResponse(
                ok=False,
                latency_ms=0,
                error=f"本机未检测到 {body.source}",
            )
        return ConnectionTestResponse(
            ok=True,
            latency_ms=1,
            models=hit.models,
            message=hit.detail,
        )

    if body.source == "local_ollama":
        ok, latency, models, err = await fetch_openai_models(LOCAL_OLLAMA_URL, "ollama")
        return ConnectionTestResponse(
            ok=ok, latency_ms=latency, models=models,
            message=f"已拉取 {len(models)} 个 Ollama 本地模型" if ok else "",
            error=err,
        )

    if body.source == "local_lmstudio":
        ok, latency, models, err = await fetch_openai_models(LOCAL_LMSTUDIO_URL, "lm-studio")
        return ConnectionTestResponse(
            ok=ok, latency_ms=latency, models=models,
            message=f"已拉取 {len(models)} 个 LM Studio 模型" if ok else "",
            error=err,
        )

    # Third-party OpenAI-compatible API
    base_url = body.base_url.strip()
    api_key = body.api_key.strip()
    if body.connection_id:
        existing = rc.get_connection(body.connection_id)
        if existing:
            if not base_url:
                base_url = existing.base_url
            if not api_key or is_masked_value(api_key):
                api_key = existing.api_key

    if not base_url:
        raise HTTPException(status_code=400, detail="请填写 Base URL")

    ok, latency, models, err = await fetch_openai_models(base_url, api_key)
    return ConnectionTestResponse(
        ok=ok,
        latency_ms=latency,
        models=models,
        message=f"连接成功，拉取到 {len(models)} 个模型" if ok else "",
        error=err,
    )


@router.post("/slots/test", response_model=SlotTestResponse)
async def test_slot_route(request: Request, body: SlotTestRequest) -> SlotTestResponse:
    mgr = request.app.state.settings_manager
    rc = mgr.get_runtime()
    start = time.monotonic()

    if body.slot in ("lecture_llm", "audit_llm", "tutor_llm"):
        stage_map = {"lecture_llm": "lecture", "audit_llm": "audit", "tutor_llm": "tutor"}
        llm: LLMClient = request.app.state.llm
        try:
            reply = await llm.chat_text(
                system_prompt="你是 TubeTutor 连通性测试助手。",
                user_text="请只回复 OK",
                stage=stage_map[body.slot],  # type: ignore[arg-type]
                temperature=0.0,
                binding_override=body.binding,
                reasoning_effort_override="low",
                priority="interactive",
                timeout_override=60,
            )
            return SlotTestResponse(
                ok=True,
                slot=body.slot,
                latency_ms=int((time.monotonic() - start) * 1000),
                reply=reply.strip()[:120],
            )
        except Exception as exc:
            return SlotTestResponse(
                ok=False,
                slot=body.slot,
                latency_ms=int((time.monotonic() - start) * 1000),
                error=str(exc),
            )

    if body.slot == "tts":
        tts: TTSService = request.app.state.tts
        try:
            audio_bytes, dur = await tts.synthesize_preview(binding_override=body.binding)
            b64 = base64.b64encode(audio_bytes).decode("ascii")
            return SlotTestResponse(
                ok=True,
                slot="tts",
                latency_ms=int((time.monotonic() - start) * 1000),
                reply=f"合成成功，时长 {dur:.1f}s",
                audio_base64=b64,
                audio_mime="audio/mpeg",
                duration_sec=dur,
            )
        except Exception as exc:
            return SlotTestResponse(
                ok=False,
                slot="tts",
                latency_ms=int((time.monotonic() - start) * 1000),
                error=str(exc),
            )

    if body.slot == "image":
        img_svc: ImageService = request.app.state.image_service
        try:
            img_bytes, mime = await img_svc.generate_bytes(
                prompt="clean minimalist textbook editorial illustration showing a friendly robot desk lamp and open book, flat vector style, soft warm beige background, no text",
                binding_override=body.binding,
            )
            b64 = base64.b64encode(img_bytes).decode("ascii")
            return SlotTestResponse(
                ok=True,
                slot="image",
                latency_ms=int((time.monotonic() - start) * 1000),
                reply="生图测试成功",
                image_base64=b64,
                image_mime=mime,
            )
        except Exception as exc:
            return SlotTestResponse(
                ok=False,
                slot="image",
                latency_ms=int((time.monotonic() - start) * 1000),
                error=str(exc),
            )

    # STT check
    return SlotTestResponse(
        ok=mgr.is_slot_ready("stt", rc),
        slot="stt",
        latency_ms=int((time.monotonic() - start) * 1000),
        reply="STT 槽位已就绪" if mgr.is_slot_ready("stt", rc) else "",
        error=None if mgr.is_slot_ready("stt", rc) else "STT 尚未配置有效模型",
    )
