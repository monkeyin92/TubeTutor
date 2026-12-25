"""Optional module audio narration via hot-reloaded SettingsManager (local Qwen3-TTS / OpenAI HTTP / custom CLI)."""

from __future__ import annotations

import asyncio
import json
import logging
import re
import shlex
import subprocess
import tempfile
import wave
from pathlib import Path
from typing import Any

import httpx

from app.config import MLX_TTS_FALLBACKS, Settings, resolve_cli_binary
from app.db import utc_now_iso
from app.schemas import SlotBinding
from app.settings_store import SettingsManager, is_local_loopback_url

logger = logging.getLogger(__name__)


class TTSError(RuntimeError):
    """Raised when TTS synthesis fails."""


_TT_FIGURE_RE = re.compile(r"```tt-figure\s*([\s\S]*?)```", re.I)
_CODE_BLOCK_RE = re.compile(r"```[\s\S]*?```")
_BLOCK_MATH_RE = re.compile(r"\$\$[\s\S]*?\$\$")
_INLINE_MATH_RE = re.compile(r"\$([^$\n]+)\$")
_IMAGE_MD_RE = re.compile(r"!\[[^\]]*\]\([^)]+\)")
_LINK_MD_RE = re.compile(r"\[([^\]]+)\]\([^)]+\)")
_TS_BRACKET_RE = re.compile(r"\[\d{1,2}:\d{2}(?:[–—-]\d{1,2}:\d{2})?\]|\[\d{1,2}:\d{2}:\d{2}\]")
_CALLOUT_TAG_RE = re.compile(r"\[!(?:INTUITION|DEFINITION|EXAMPLE|PITFALL|AUDIT|NOTE|TIP|IMPORTANT|WARNING)\]\s*", re.I)
_HEADING_MD_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")


def _replace_tt_figure_for_speech(match: re.Match[str]) -> str:
    try:
        obj = json.loads(match.group(1).strip())
        title = str(obj.get("title") or "").strip()
        if title:
            return f"（请结合屏幕上的互动图解：{title}。）"
    except Exception:
        pass
    return "（此处有互动图解，请结合讲义查看。）"


def _clean_text_for_speech(text: str) -> str:
    s = _TT_FIGURE_RE.sub(_replace_tt_figure_for_speech, text or "")
    s = _CODE_BLOCK_RE.sub("（此处为代码片段，请结合屏幕讲义阅读。）", s)
    s = _BLOCK_MATH_RE.sub("（此处为数学公式，请结合讲义查看。）", s)
    s = _IMAGE_MD_RE.sub("", s)
    s = _LINK_MD_RE.sub(r"\1", s)
    s = _TS_BRACKET_RE.sub("", s)
    s = _CALLOUT_TAG_RE.sub("", s)
    s = _INLINE_MATH_RE.sub(lambda m: m.group(1), s)
    s = re.sub(r"^[>\s*-]+(?=\S)", "", s, flags=re.MULTILINE)
    s = re.sub(r"[*_`~|]+", "", s)
    s = re.sub(r"\s+", " ", s).strip()
    return s


def markdown_to_speech_segments(
    lecture_markdown: str,
    *,
    max_chars: int = 260,
) -> list[dict[str, str]]:
    """Split lecture Markdown into clean spoken narration segments grouped by heading."""
    lines = (lecture_markdown or "").splitlines()
    raw_sections: list[tuple[str, list[str]]] = []
    cur_heading = "本节精讲"
    cur_buf: list[str] = []
    in_code = False
    code_lang = ""

    for line in lines:
        stripped = line.lstrip()
        if stripped.startswith("```"):
            if not in_code:
                in_code = True
                code_lang = stripped[3:].strip().lower()
                cur_buf.append(line)
            else:
                in_code = False
                cur_buf.append(line)
                code_lang = ""
            continue
        if in_code:
            cur_buf.append(line)
            continue
        m = _HEADING_MD_RE.match(line)
        if m:
            if cur_buf:
                raw_sections.append((cur_heading, cur_buf))
                cur_buf = []
            cur_heading = _clean_text_for_speech(m.group(2)) or "小节"
            continue
        cur_buf.append(line)

    if cur_buf:
        raw_sections.append((cur_heading, cur_buf))

    segments: list[dict[str, str]] = []
    for heading, body_lines in raw_sections:
        cleaned = _clean_text_for_speech("\n".join(body_lines))
        if not cleaned or len(cleaned) < 4:
            continue
        pieces = re.split(r"(?<=[。！？；.!?;])", cleaned)
        chunk = ""
        first_in_section = True
        for piece in pieces:
            p = piece.strip()
            if not p:
                continue
            prefix = f"{heading}。" if first_in_section and heading != "本节精讲" else ""
            candidate = (chunk + p) if chunk else (prefix + p)
            if len(candidate) <= max_chars:
                chunk = candidate
                first_in_section = False
            else:
                if chunk:
                    segments.append({"heading": heading, "text": chunk})
                if len(p) > max_chars:
                    for k in range(0, len(p), max_chars):
                        segments.append({"heading": heading, "text": p[k : k + max_chars]})
                    chunk = ""
                else:
                    chunk = prefix + p if first_in_section else p
                first_in_section = False
        if chunk:
            segments.append({"heading": heading, "text": chunk})

    return segments


def _probe_audio_duration(audio_path: Path) -> float:
    if audio_path.suffix.lower() == ".wav":
        try:
            with wave.open(str(audio_path), "rb") as wf:
                frames = wf.getnframes()
                rate = wf.getframerate()
                if rate > 0:
                    return round(frames / float(rate), 2)
        except Exception:
            pass
    try:
        proc = subprocess.run(
            [
                "ffprobe", "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                str(audio_path),
            ],
            capture_output=True, text=True, timeout=15, check=False,
        )
        return round(float((proc.stdout or "0").strip()), 2)
    except Exception:
        return 0.0


def _convert_to_mp3(src_path: Path, dst_mp3: Path) -> None:
    proc = subprocess.run(
        ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-i", str(src_path), "-ac", "1", "-b:a", "64k", str(dst_mp3)],
        capture_output=True, text=True, timeout=120, check=False,
    )
    if proc.returncode != 0 or not dst_mp3.is_file():
        raise TTSError(f"音频转码 MP3 失败：{proc.stderr[:300]}")


def _concat_mp3_files(mp3_files: list[Path], output_mp3: Path) -> None:
    with tempfile.NamedTemporaryFile("w", suffix=".txt", delete=False, encoding="utf-8") as tf:
        for p in mp3_files:
            escaped = str(p.resolve()).replace("'", "'\\''")
            tf.write(f"file '{escaped}'\n")
        list_path = Path(tf.name)
    try:
        proc = subprocess.run(
            ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(list_path), "-c", "copy", str(output_mp3)],
            capture_output=True, text=True, timeout=180, check=False,
        )
        if proc.returncode != 0 or not output_mp3.is_file():
            proc2 = subprocess.run(
                ["ffmpeg", "-hide_banner", "-loglevel", "error", "-y", "-f", "concat", "-safe", "0", "-i", str(list_path), "-ac", "1", "-b:a", "64k", str(output_mp3)],
                capture_output=True, text=True, timeout=180, check=False,
            )
            if proc2.returncode != 0 or not output_mp3.is_file():
                raise TTSError(f"合并音频失败：{proc2.stderr[:300]}")
    finally:
        list_path.unlink(missing_ok=True)


class TTSService:
    """Synthesizes and caches module lecture audio using live SettingsManager TTS config."""

    def __init__(self, settings: Settings, settings_manager: SettingsManager | None = None) -> None:
        self.settings = settings
        self.settings_manager = settings_manager
        self._lock = asyncio.Semaphore(1)

    def _resolve(self, binding_override: SlotBinding | None = None) -> dict[str, Any]:
        if self.settings_manager is not None:
            rc = self.settings_manager.get_runtime()
            slot = binding_override or rc.slots.get("tts") or SlotBinding(enabled=False)
            if not slot.enabled or not slot.source.strip():
                return {"enabled": False, "provider": "disabled", "model": "", "voice": ""}
            src = slot.source.strip()
            if src == "local_mlx_tts":
                bin_path = resolve_cli_binary(rc.local_cli.mlx_tts_bin, "mlx_audio.tts.generate", MLX_TTS_FALLBACKS)
                return {
                    "enabled": bool(bin_path and slot.model.strip()),
                    "provider": "mlx_cli",
                    "bin": bin_path,
                    "model": slot.model.strip(),
                    "voice": slot.voice.strip(),
                    "lang_code": slot.lang_code.strip() or "chinese",
                    "speed": slot.speed or 1.0,
                    "instruct": slot.instruct.strip(),
                }
            if src == "custom_cli":
                return {
                    "enabled": bool(self.settings.tts_custom_cli_cmd.strip()),
                    "provider": "custom_cli",
                    "cmd": self.settings.tts_custom_cli_cmd.strip(),
                    "model": slot.model.strip(),
                    "voice": slot.voice.strip(),
                    "lang_code": slot.lang_code.strip() or "chinese",
                    "speed": slot.speed or 1.0,
                }
            base_url, api_key = rc.resolve_openai_credentials(src)
            return {
                "enabled": bool(base_url and slot.model.strip()),
                "provider": "openai_http",
                "base_url": base_url,
                "api_key": api_key,
                "model": slot.model.strip(),
                "voice": slot.voice.strip(),
                "lang_code": slot.lang_code.strip(),
                "speed": slot.speed or 1.0,
                "instruct": slot.instruct.strip(),
            }

        # Fallback to static Settings
        return {
            "enabled": self.settings.tts_configured,
            "provider": self.settings.tts_provider,
            "bin": self.settings.resolved_mlx_tts_bin,
            "base_url": self.settings.tts_base_url,
            "api_key": self.settings.tts_api_key,
            "cmd": self.settings.tts_custom_cli_cmd,
            "model": self.settings.tts_model.strip(),
            "voice": self.settings.tts_voice.strip(),
            "lang_code": self.settings.tts_lang_code.strip() or "chinese",
            "speed": self.settings.tts_speed,
            "instruct": self.settings.tts_instruct.strip(),
        }

    def module_audio_dir(self, course_id: str, module_id: int) -> Path:
        return self.settings.course_dir(course_id) / "audio" / f"module_{module_id}"

    def get_manifest(self, course_id: str, module_id: int) -> dict[str, Any]:
        cfg = self._resolve()
        audio_dir = self.module_audio_dir(course_id, module_id)
        manifest_path = audio_dir / "manifest.json"
        if manifest_path.is_file():
            try:
                data = json.loads(manifest_path.read_text(encoding="utf-8"))
                if (audio_dir / "full.mp3").is_file():
                    data["ready"] = True
                    data["tts_configured"] = bool(cfg["enabled"])
                    data["tts_provider"] = str(cfg["provider"])
                    return data
            except Exception as exc:
                logger.warning("Failed reading audio manifest %s: %s", manifest_path, exc)
        return {
            "module_id": module_id,
            "ready": False,
            "tts_configured": bool(cfg["enabled"]),
            "tts_provider": str(cfg["provider"]),
            "model": str(cfg.get("model") or ""),
            "voice": str(cfg.get("voice") or ""),
            "full_audio_url": None,
            "total_duration_sec": 0.0,
            "segments": [],
            "generated_at": None,
        }

    async def _synthesize_one(
        self,
        text: str,
        output_mp3: Path,
        cfg: dict[str, Any] | None = None,
    ) -> None:
        info = cfg or self._resolve()
        provider = info["provider"]
        if not info.get("enabled"):
            raise TTSError("TTS 尚未启用或未配置，请前往设置中心选择本地 Qwen3-TTS 或第三方 TTS 接口")

        if provider == "openai_http":
            url = f"{str(info['base_url']).rstrip('/')}/audio/speech"
            headers = {
                "Authorization": f"Bearer {info.get('api_key') or 'local'}",
                "Content-Type": "application/json",
            }
            payload: dict[str, Any] = {
                "model": info["model"],
                "input": text,
                "response_format": "mp3",
                "speed": info.get("speed", 1.0),
            }
            if info.get("voice"):
                payload["voice"] = info["voice"]
            if info.get("instruct"):
                payload["instructions"] = info["instruct"]
            async with httpx.AsyncClient(
                timeout=self.settings.tts_timeout_sec,
                trust_env=not is_local_loopback_url(url),
            ) as client:
                resp = await client.post(url, headers=headers, json=payload)
                if resp.status_code >= 400:
                    raise TTSError(f"TTS HTTP 接口错误 ({resp.status_code}): {resp.text[:400]}")
                with tempfile.NamedTemporaryFile(suffix=".audio", delete=False) as tf:
                    tf.write(resp.content)
                    tmp_path = Path(tf.name)
            try:
                ctype = resp.headers.get("content-type", "").lower()
                if "mpeg" in ctype or "mp3" in ctype:
                    tmp_path.replace(output_mp3)
                else:
                    await asyncio.to_thread(_convert_to_mp3, tmp_path, output_mp3)
            finally:
                tmp_path.unlink(missing_ok=True)
            return

        if provider == "mlx_cli":
            bin_path = info.get("bin")
            if not bin_path:
                raise TTSError("未找到 mlx_audio.tts.generate，请在设置中心指定路径")
            with tempfile.TemporaryDirectory(prefix="tubetutor_tts_") as tmp:
                tmp_dir = Path(tmp)
                cmd = [
                    bin_path,
                    "--model", info["model"],
                    "--text", text,
                    "--output_path", str(tmp_dir),
                    "--file_prefix", "seg",
                    "--audio_format", "wav",
                    "--join_audio",
                    "--speed", str(info.get("speed", 1.0)),
                ]
                if info.get("voice"):
                    cmd.extend(["--voice", info["voice"]])
                if info.get("lang_code"):
                    cmd.extend(["--lang_code", info["lang_code"]])
                if info.get("instruct"):
                    cmd.extend(["--instruct", info["instruct"]])
                proc = await asyncio.create_subprocess_exec(
                    *cmd, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE
                )
                try:
                    _, stderr_b = await asyncio.wait_for(
                        proc.communicate(), timeout=self.settings.tts_timeout_sec
                    )
                except asyncio.TimeoutError as exc:
                    proc.kill()
                    await proc.wait()
                    raise TTSError("本地 mlx_audio TTS 合成超时") from exc
                wavs = sorted(tmp_dir.glob("*.wav")) + sorted(tmp_dir.glob("*.mp3"))
                if proc.returncode != 0 or not wavs:
                    raise TTSError(f"本地 Qwen3-TTS 合成失败：{stderr_b.decode('utf-8', errors='replace')[:500]}")
                await asyncio.to_thread(_convert_to_mp3, wavs[-1], output_mp3)
            return

        if provider == "custom_cli":
            template = str(info.get("cmd") or "")
            with tempfile.TemporaryDirectory(prefix="tubetutor_ctts_") as tmp:
                tmp_dir = Path(tmp)
                text_file = tmp_dir / "text.txt"
                text_file.write_text(text, encoding="utf-8")
                out_file = tmp_dir / "out.wav"
                formatted = template.format(
                    text_file=shlex.quote(str(text_file)),
                    text=shlex.quote(text),
                    output_file=shlex.quote(str(out_file)),
                    model=shlex.quote(info.get("model", "")),
                    voice=shlex.quote(info.get("voice", "")),
                    lang_code=shlex.quote(info.get("lang_code", "")),
                    speed=shlex.quote(str(info.get("speed", 1.0))),
                )
                proc = await asyncio.create_subprocess_exec(
                    "/bin/sh", "-c", formatted,
                    stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.PIPE,
                )
                _, stderr_b = await asyncio.wait_for(
                    proc.communicate(), timeout=self.settings.tts_timeout_sec
                )
                if proc.returncode != 0 or not out_file.is_file():
                    raise TTSError(f"自定义 TTS 命令失败：{stderr_b.decode('utf-8', errors='replace')[:500]}")
                await asyncio.to_thread(_convert_to_mp3, out_file, output_mp3)
            return

        raise TTSError("不支持的 TTS Provider")

    async def synthesize_preview(
        self,
        *,
        text: str = "你好，这是 TubeTutor 有声精讲的声音试听，很高兴为你讲解知识。",
        binding_override: SlotBinding | None = None,
    ) -> tuple[bytes, float]:
        cfg = self._resolve(binding_override)
        async with self._lock:
            with tempfile.TemporaryDirectory(prefix="tt_tts_prev_") as tmp:
                out_mp3 = Path(tmp) / "preview.mp3"
                await self._synthesize_one(text, out_mp3, cfg)
                dur = await asyncio.to_thread(_probe_audio_duration, out_mp3)
                return out_mp3.read_bytes(), dur

    async def generate_module_audio(
        self,
        *,
        course_id: str,
        module_id: int,
        lecture_markdown: str,
        force: bool = False,
    ) -> dict[str, Any]:
        cfg = self._resolve()
        if not cfg.get("enabled"):
            raise TTSError("尚未启用 TTS，请前往「模型与设置」开启本地 Qwen3-TTS 或第三方 TTS 服务。")
        if not force:
            existing = self.get_manifest(course_id, module_id)
            if existing.get("ready"):
                return existing

        speech_segs = markdown_to_speech_segments(lecture_markdown)
        if not speech_segs:
            raise TTSError("本节讲义为空或没有可朗读正文。")

        async with self._lock:
            audio_dir = self.module_audio_dir(course_id, module_id)
            audio_dir.mkdir(parents=True, exist_ok=True)
            for old in audio_dir.glob("*.mp3"):
                old.unlink(missing_ok=True)

            seg_infos: list[dict[str, Any]] = []
            mp3_files: list[Path] = []
            total_dur = 0.0

            for idx, seg in enumerate(speech_segs):
                filename = f"seg_{idx:03d}.mp3"
                seg_path = audio_dir / filename
                await self._synthesize_one(seg["text"], seg_path, cfg)
                dur = await asyncio.to_thread(_probe_audio_duration, seg_path)
                total_dur += dur
                mp3_files.append(seg_path)
                seg_infos.append(
                    {
                        "index": idx,
                        "heading": seg["heading"],
                        "text": seg["text"],
                        "filename": filename,
                        "url": f"/api/courses/{course_id}/modules/{module_id}/audio/{filename}",
                        "duration_sec": dur,
                    }
                )

            full_mp3 = audio_dir / "full.mp3"
            await asyncio.to_thread(_concat_mp3_files, mp3_files, full_mp3)
            actual_total = await asyncio.to_thread(_probe_audio_duration, full_mp3)
            manifest = {
                "module_id": module_id,
                "ready": True,
                "tts_configured": True,
                "tts_provider": cfg["provider"],
                "model": cfg.get("model", ""),
                "voice": cfg.get("voice", ""),
                "full_audio_url": f"/api/courses/{course_id}/modules/{module_id}/audio/full.mp3",
                "total_duration_sec": round(actual_total or total_dur, 2),
                "segments": seg_infos,
                "generated_at": utc_now_iso(),
            }
            (audio_dir / "manifest.json").write_text(
                json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8"
            )
            return manifest
