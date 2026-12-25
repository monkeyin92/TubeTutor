"""Environment health inspection and LLM connectivity testing routes."""

from __future__ import annotations

import platform
import shutil
import subprocess
from typing import Any

from fastapi import APIRouter, Request

from app.schemas import DependencyCheck, HealthIssue, HealthStatus, LLMTestResult, ToolCheck

router = APIRouter(prefix="/api/health", tags=["health"])

_STATIC_SOURCE_LABELS = {
    "local_codex": "Codex CLI",
    "local_agy": "Antigravity CLI",
    "local_claude": "Claude CLI",
    "local_mlx_tts": "本地 MLX TTS",
    "local_mlx_stt": "本地 MLX STT",
    "local_ollama": "Ollama 本地",
    "local_lmstudio": "LM Studio",
    "custom_cli": "自定义 CLI",
    "openai": "OpenAI API",
    "openai_http": "HTTP API",
    "codex": "Codex CLI",
    "agy": "Antigravity CLI",
    "claude": "Claude CLI",
    "disabled": "未启用",
    "": "未启用",
}


def _source_display_label(source: str, rc: Any) -> str:
    clean = (source or "").strip()
    if clean in _STATIC_SOURCE_LABELS:
        return _STATIC_SOURCE_LABELS[clean]
    conn = rc.get_connection(clean) if hasattr(rc, "get_connection") else None
    if conn and conn.name:
        return str(conn.name)
    return clean or "未启用"


def _install_guide(dep_id: str, os_name: str) -> tuple[str, str, str]:
    """Return (purpose, install_cmd, install_note) tailored for the current OS."""
    is_mac = os_name == "Darwin"
    is_win = os_name == "Windows"

    if dep_id == "ffmpeg":
        cmd = (
            "brew install ffmpeg"
            if is_mac
            else ("winget install Gyan.FFmpeg" if is_win else "sudo apt install -y ffmpeg")
        )
        note = (
            "安装后点击下方「环境检测」确认 ffmpeg 与 ffprobe 均为可用"
            if is_mac
            else "安装后可能需要重启终端或应用以刷新 PATH"
        )
        return ("视频关键帧抽取、音频合并与 MP3 转换（必需）", cmd, note)

    if dep_id == "yt-dlp":
        cmd = (
            "brew install yt-dlp"
            if is_mac
            else ("winget install yt-dlp.yt-dlp" if is_win else "uv tool install yt-dlp")
        )
        note = "通常已随后端 Python 环境内置；若缺失请执行以上命令或运行 uv sync"
        return ("YouTube 视频、播放列表与字幕提取（必需）", cmd, note)

    if dep_id == "codex":
        return (
            "本地 Codex CLI 模型与原生生图后端（免 API Key）",
            "npm i -g @openai/codex && codex login",
            "安装并登录 OpenAI 账号后即可在「模型与设置」自动连接",
        )

    if dep_id == "agy":
        return (
            "本地 Antigravity CLI 模型与 Nano Banana 生图后端",
            "安装 Antigravity 桌面端并启用 agy CLI",
            "确保终端可执行 agy models 且已登录账号",
        )

    if dep_id == "claude":
        return (
            "本地 Claude Code CLI 文本模型后端",
            "npm i -g @anthropic-ai/claude-code",
            "安装并完成登录后即可在「模型与设置」自动连接",
        )

    if dep_id == "mlx_audio.tts":
        return (
            "Apple Silicon 本地 Qwen3-TTS 有声精讲朗读引擎",
            "uv pip install mlx-audio",
            "仅 macOS Apple Silicon 适用；其他平台可选第三方 OpenAI TTS 接口",
        )

    if dep_id == "mlx_audio.stt":
        return (
            "Apple Silicon 本地语音转字幕引擎（无字幕视频备用）",
            "uv pip install mlx-audio",
            "仅当视频无任何字幕时按需使用，也可改用云端 Whisper API",
        )

    return ("本地运行依赖", "", "")


def _check_tool(name: str, bin_path: str | None, version_args: tuple[str, ...] = ("--version",)) -> ToolCheck:
    resolved = bin_path or shutil.which(name)
    if not resolved:
        return ToolCheck(name=name, available=False, path=None, version=None)
    version_text: str | None = None
    try:
        proc = subprocess.run(
            [resolved, *version_args],
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
        out = (proc.stdout or proc.stderr or "").strip().splitlines()
        if out:
            version_text = out[0][:100]
    except Exception:
        pass
    return ToolCheck(name=name, available=True, path=resolved, version=version_text)


@router.get("", response_model=HealthStatus)
async def get_health(request: Request) -> HealthStatus:
    mgr = request.app.state.settings_manager
    rc = mgr.get_runtime()
    eff = mgr.to_effective_settings(rc)
    os_name = platform.system()

    ffmpeg = _check_tool("ffmpeg", None, ("-version",))
    ffprobe = _check_tool("ffprobe", None, ("-version",))
    try:
        import yt_dlp.version

        ytdlp = ToolCheck(
            name="yt-dlp",
            available=True,
            path="python:yt_dlp",
            version=yt_dlp.version.__version__,
        )
    except Exception:
        ytdlp = _check_tool("yt-dlp", None, ("--version",))

    codex = _check_tool("codex", eff.resolved_codex_bin, ("--version",))
    agy = _check_tool("agy", eff.resolved_agy_bin, ("--version",))
    claude = _check_tool("claude", eff.resolved_claude_bin, ("--version",))
    mlx_tts_bin = eff.resolved_mlx_tts_bin
    mlx_tts = ToolCheck(
        name="mlx_audio.tts",
        available=mlx_tts_bin is not None,
        path=mlx_tts_bin,
        version="mlx-audio" if mlx_tts_bin else None,
    )
    mlx_stt_bin = eff.resolved_mlx_stt_bin
    mlx_stt = ToolCheck(
        name="mlx_audio.stt",
        available=mlx_stt_bin is not None,
        path=mlx_stt_bin,
        version="mlx-audio" if mlx_stt_bin else None,
    )

    lec = rc.slots.get("lecture_llm")
    aud = rc.slots.get("audit_llm")
    tut = rc.slots.get("tutor_llm")
    img = rc.slots.get("image")
    tts = rc.slots.get("tts")
    stt = rc.slots.get("stt")

    llm_ok = mgr.is_slot_ready("lecture_llm", rc)
    audit_ok = mgr.is_slot_ready("audit_llm", rc)
    tutor_ok = mgr.is_slot_ready("tutor_llm", rc)
    img_enabled = bool(img and img.enabled)
    img_required = bool(rc.pedagogy.generate_illustrations)
    img_ok = mgr.is_slot_ready("image", rc)
    tts_ok = mgr.is_slot_ready("tts", rc)
    stt_ok = mgr.is_slot_ready("stt", rc)

    enabled_sources = {
        slot.source.strip()
        for slot in (lec, aud, tut, img, tts, stt)
        if slot and slot.enabled and slot.source.strip()
    }

    ffmpeg_both_ok = ffmpeg.available and ffprobe.available
    dep_specs = [
        ("ffmpeg", "ffmpeg / ffprobe", ffmpeg_both_ok, True, ffmpeg.path or ffprobe.path, ffmpeg.version),
        ("yt-dlp", "yt-dlp", ytdlp.available, True, ytdlp.path, ytdlp.version),
        ("codex", "codex", codex.available, "local_codex" in enabled_sources, codex.path, codex.version),
        ("agy", "agy", agy.available, "local_agy" in enabled_sources, agy.path, agy.version),
        ("claude", "claude", claude.available, "local_claude" in enabled_sources, claude.path, claude.version),
        ("mlx_audio.tts", "mlx_audio.tts", mlx_tts.available, "local_mlx_tts" in enabled_sources, mlx_tts.path, mlx_tts.version),
    ]
    dependencies: list[DependencyCheck] = []
    for dep_id, dep_name, avail, req, path, ver in dep_specs:
        purpose, install_cmd, install_note = _install_guide(dep_id, os_name)
        if dep_id == "ffmpeg" and not avail and (ffmpeg.available or ffprobe.available):
            missing_part = "ffprobe" if ffmpeg.available else "ffmpeg"
            install_note = f"当前仅检测到部分组件，缺少 {missing_part}，请重新完整安装 FFmpeg"
        dependencies.append(
            DependencyCheck(
                id=dep_id,
                name=dep_name,
                available=avail,
                required=req,
                path=path,
                version=ver,
                purpose=purpose,
                install_cmd=install_cmd,
                install_note=install_note,
            )
        )

    issues: list[HealthIssue] = []
    if not ffmpeg_both_ok:
        _, cmd, note = _install_guide("ffmpeg", os_name)
        missing_detail = (
            "未检测到 ffmpeg 或 ffprobe，无法截取视频关键帧、转换音频或合并音视频。"
            if not (ffmpeg.available or ffprobe.available)
            else f"缺少 {'ffprobe' if ffmpeg.available else 'ffmpeg'} 组件，请完整安装 FFmpeg。{note}"
        )
        issues.append(
            HealthIssue(
                severity="error",
                code="missing_ffmpeg",
                title="缺少必需依赖：FFmpeg",
                detail=missing_detail,
                install_cmd=cmd,
            )
        )
    if not ytdlp.available:
        _, cmd, _ = _install_guide("yt-dlp", os_name)
        issues.append(
            HealthIssue(
                severity="error",
                code="missing_ytdlp",
                title="缺少必需依赖：yt-dlp",
                detail="未检测到 yt-dlp，无法下载 YouTube 视频、播放列表与字幕。",
                install_cmd=cmd,
            )
        )
    if not llm_ok:
        lec_src = (lec.source if lec else "").strip()
        dep_hint = ""
        dep_cmd = ""
        if lec_src == "local_codex":
            _, dep_cmd, dep_hint = _install_guide("codex", os_name)
        elif lec_src == "local_agy":
            _, dep_cmd, dep_hint = _install_guide("agy", os_name)
        elif lec_src == "local_claude":
            _, dep_cmd, dep_hint = _install_guide("claude", os_name)
        issues.append(
            HealthIssue(
                severity="error",
                code="missing_lecture_llm",
                title="主精讲模型未就绪",
                detail=dep_hint or "请安装对应的本地 Agent CLI，或在「模型与设置」中配置第三方 API URL 与 Key。",
                install_cmd=dep_cmd,
                action_url="/settings?tab=slots",
                action_label="前往模型与设置",
            )
        )

    if img_required and not img_ok:
        issues.append(
            HealthIssue(
                severity="warn",
                code="missing_image_model",
                title="概念配图生图模型未就绪",
                detail="生成新课程会自动创建概念配图；未配置生图模型时任务会在配图阶段暂停。可绑定 Codex CLI、Antigravity Nano Banana 或第三方生图 API。",
                action_url="/settings?tab=slots#slot-image",
                action_label="配置生图模型",
            )
        )
    if not audit_ok:
        issues.append(
            HealthIssue(
                severity="warn",
                code="missing_audit_llm",
                title="防漏审计模型未就绪",
                detail="防漏审计槽位当前不可用，请检查对应模型来源是否已安装或连接。",
                action_url="/settings?tab=slots",
                action_label="前往设置",
            )
        )
    if not tutor_ok:
        issues.append(
            HealthIssue(
                severity="warn",
                code="missing_tutor_llm",
                title="AI 私教模型未就绪",
                detail="AI 私教槽位当前不可用，请检查对应模型来源是否已安装或连接。",
                action_url="/settings?tab=slots",
                action_label="前往设置",
            )
        )

    has_error = any(i.severity == "error" for i in issues)
    has_warn = any(i.severity == "warn" for i in issues)
    health_level = "error" if has_error else ("warn" if has_warn else "ok")

    lec_src = lec.source if lec else eff.llm_provider
    aud_src = aud.source if aud else eff.effective_audit_provider
    tut_src = tut.source if tut else eff.effective_tutor_provider
    img_src = img.source if img and img.enabled else "disabled"
    tts_src = tts.source if tts and tts.enabled else "disabled"
    stt_src = stt.source if stt and stt.enabled else "disabled"

    return HealthStatus(
        ok=not has_error,
        health_level=health_level,
        ffmpeg=ffmpeg,
        ffprobe=ffprobe,
        ytdlp=ytdlp,
        codex=codex,
        agy=agy,
        claude=claude,
        mlx_tts=mlx_tts,
        mlx_stt=mlx_stt,
        llm_provider=lec_src,
        llm_provider_label=_source_display_label(lec_src, rc),
        llm_configured=llm_ok,
        llm_base_url=lec_src,
        llm_model=(lec.model if lec and lec.model else "auto"),
        llm_audit_provider=aud_src,
        llm_audit_provider_label=_source_display_label(aud_src, rc),
        llm_audit_configured=audit_ok,
        llm_audit_model=(aud.model if aud and aud.model else "auto"),
        llm_tutor_provider=tut_src,
        llm_tutor_provider_label=_source_display_label(tut_src, rc),
        llm_tutor_configured=tutor_ok,
        llm_tutor_model=(tut.model if tut and tut.model else "auto"),
        image_provider=img_src,
        image_provider_label=_source_display_label(img_src, rc) if img_ok else ("未配置" if not img_enabled else _source_display_label(img_src, rc)),
        image_configured=img_ok,
        image_enabled=img_enabled,
        image_required=img_required,
        image_model=(img.model if img and img.model else ("auto" if img_enabled else "")),
        tts_provider=tts_src,
        tts_provider_label=_source_display_label(tts_src, rc),
        tts_configured=tts_ok,
        tts_model=(tts.model if tts else ""),
        stt_provider=stt_src,
        stt_provider_label=_source_display_label(stt_src, rc),
        stt_configured=stt_ok,
        stt_model=(stt.model if stt else ""),
        proxy_configured=bool(rc.network.ytdlp_proxy.strip()),
        cookies_browser=rc.network.ytdlp_cookies_from_browser.strip(),
        max_concurrent_modules=rc.network.max_concurrent_modules,
        data_dir=str(eff.resolved_data_dir),
        os_name=os_name,
        dependencies=dependencies,
        issues=issues,
    )


@router.post("/test-llm", response_model=LLMTestResult)
async def test_llm_connection(request: Request) -> LLMTestResult:
    llm = request.app.state.llm
    result = await llm.test_connection()
    return LLMTestResult(**result)
