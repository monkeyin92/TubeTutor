"""Optional conceptual illustration generation: native Codex CLI, Antigravity Nano Banana, or OpenAI HTTP."""

from __future__ import annotations

import asyncio
import base64
import logging
import os
import re
import signal
import tempfile
import uuid
from pathlib import Path
from typing import Any

import httpx
from PIL import Image

from app.config import resolve_cli_binary
from app.schemas import SlotBinding
from app.settings_store import SettingsManager, is_local_loopback_url

logger = logging.getLogger(__name__)

_EFFORT_SUFFIX_RE = re.compile(r"-(low|medium|high|xhigh|max)$", re.I)
_ABS_IMAGE_PATH_RE = re.compile(r"(/[^\s\"'`<>|]+?\.(?:png|jpe?g|webp))", re.I)


class ImageGenError(RuntimeError):
    """Raised when conceptual illustration generation fails."""


class ImageConfigPauseError(ImageGenError):
    """Raised when mandatory image generation is unconfigured or fails, pausing the pipeline."""


def _validate_and_read_image(path: Path) -> tuple[bytes, str] | None:
    if not path.is_file() or path.stat().st_size < 100:
        return None
    try:
        with Image.open(path) as im:
            fmt = (im.format or "").upper()
            im.verify()
        mime = (
            "image/jpeg" if fmt in ("JPEG", "JPG")
            else ("image/webp" if fmt == "WEBP" else "image/png")
        )
        return path.read_bytes(), mime
    except Exception:
        return None


def _find_generated_image(target_path: Path, tmp_dir: Path, text_blobs: list[str]) -> tuple[bytes, str] | None:
    # 1) Exact requested path
    hit = _validate_and_read_image(target_path)
    if hit:
        return hit

    # 2) Any image file written directly into tmp_dir (newest first)
    candidates = sorted(
        (p for p in tmp_dir.rglob("*") if p.is_file() and p.suffix.lower() in (".png", ".jpg", ".jpeg", ".webp")),
        key=lambda p: p.stat().st_mtime,
        reverse=True,
    )
    for cand in candidates:
        hit = _validate_and_read_image(cand)
        if hit:
            return hit

    # 3) Any valid absolute image path mentioned in CLI output
    for blob in text_blobs:
        for m in _ABS_IMAGE_PATH_RE.finditer(blob or ""):
            p = Path(m.group(1))
            hit = _validate_and_read_image(p)
            if hit:
                return hit
    return None


class ImageService:
    """Generates clean, text-free conceptual diagrams saved into controlled local course assets."""

    def __init__(self, settings_manager: SettingsManager) -> None:
        self.settings_manager = settings_manager

    def _enhance_prompt(self, prompt: str) -> str:
        return (
            f"{prompt.strip()}. "
            "Style: clean editorial textbook diagram illustration, flat modern vector aesthetic, "
            "high clarity, balanced soft warm-neutral background, crisp shapes, "
            "NO text, NO letters, NO words, NO watermarks."
        )

    async def _run_cli(
        self,
        cmd: list[str],
        *,
        stdin_text: str | None = None,
        cwd: Path | None = None,
        timeout_sec: int = 180,
    ) -> tuple[int, str, str]:
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE if stdin_text is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(cwd) if cwd else None,
            env=os.environ.copy(),
            start_new_session=(os.name == "posix"),
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(input=stdin_text.encode("utf-8") if stdin_text is not None else None),
                timeout=timeout_sec,
            )
        except asyncio.TimeoutError as exc:
            self._terminate_process(proc)
            await proc.wait()
            raise ImageGenError(f"本地生图 CLI 超时（超过 {timeout_sec} 秒）") from exc
        except asyncio.CancelledError:
            self._terminate_process(proc)
            await proc.wait()
            raise
        return (
            proc.returncode or 0,
            stdout_b.decode("utf-8", errors="replace"),
            stderr_b.decode("utf-8", errors="replace"),
        )

    @staticmethod
    def _terminate_process(proc: asyncio.subprocess.Process) -> None:
        if proc.returncode is not None:
            return
        try:
            if os.name == "posix":
                os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            else:
                proc.kill()
        except (ProcessLookupError, PermissionError, OSError):
            try:
                proc.kill()
            except (ProcessLookupError, OSError):
                pass

    async def _generate_via_codex(self, prompt: str, slot: SlotBinding) -> tuple[bytes, str]:
        rc = self.settings_manager.get_runtime()
        bin_path = resolve_cli_binary(rc.local_cli.codex_bin, "codex")
        if not bin_path:
            raise ImageGenError("未找到 codex CLI，请确认已安装并在设置中心指定路径")

        with tempfile.TemporaryDirectory(prefix="tubetutor_codex_img_") as tmp:
            tmp_dir = Path(tmp)
            target_path = tmp_dir / "generated.png"
            out_txt = tmp_dir / "last_msg.txt"

            instruction = (
                "请立即使用你内置的图片生成能力（image_generation 工具）生成一张高清概念插画，描述如下：\n"
                f"{prompt}\n\n"
                f"生成完成后，请将生成的图片文件直接保存或复制到 `{target_path}`（PNG 或 JPG 均可），"
                "完成后只需回复该图片的绝对文件路径，不要解释，不要修改其他任何目录的文件。"
            )
            base_effort = slot.reasoning_effort.strip() or "medium"
            effort_attempts = [base_effort, "low"]
            model = slot.model.strip()

            code = 0
            stdout = ""
            stderr = ""
            for attempt_idx, effort in enumerate(effort_attempts):
                out_txt.unlink(missing_ok=True)
                target_path.unlink(missing_ok=True)
                cmd = [
                    bin_path,
                    "exec",
                    "--skip-git-repo-check",
                    "--sandbox",
                    "workspace-write",
                    "--ephemeral",
                    "--no-subagents",
                    "--ignore-user-config",
                    "--ignore-rules",
                    "--color",
                    "never",
                    "-c",
                    'approval_policy="never"',
                    "-C",
                    str(tmp_dir),
                    "-o",
                    str(out_txt),
                ]
                if model and model.lower() not in ("auto", "default"):
                    cmd.extend(["-m", model])
                cmd.extend(["-c", f"model_reasoning_effort={effort}"])
                cmd.append("-")

                try:
                    code, stdout, stderr = await self._run_cli(
                        cmd, stdin_text=instruction, cwd=tmp_dir, timeout_sec=180
                    )
                    break
                except ImageGenError as exc:
                    if "超时" in str(exc) and attempt_idx + 1 < len(effort_attempts):
                        logger.warning(
                            "Codex image generation timed out at reasoning_effort=%s; retrying with %s",
                            effort,
                            effort_attempts[attempt_idx + 1],
                        )
                        continue
                    raise

            last_msg = out_txt.read_text(encoding="utf-8", errors="replace") if out_txt.is_file() else ""
            found = _find_generated_image(target_path, tmp_dir, [last_msg, stdout, stderr])
            if found:
                return found
            raise ImageGenError(
                f"Codex 生图未返回可读图片文件 (exit {code})：{last_msg[:260] or stderr[:260] or stdout[:260]}"
            )

    async def _generate_via_agy(self, prompt: str, slot: SlotBinding) -> tuple[bytes, str]:
        rc = self.settings_manager.get_runtime()
        bin_path = resolve_cli_binary(rc.local_cli.agy_bin, "agy")
        if not bin_path:
            raise ImageGenError("未找到 agy CLI，请确认已安装并在设置中心指定路径")

        with tempfile.TemporaryDirectory(prefix="tubetutor_agy_img_") as tmp:
            tmp_dir = Path(tmp)
            target_path = tmp_dir / "generated.png"
            instruction = (
                "重要约束：严禁调用任何 MCP 工具。请调用内置 image-generator 子代理（Nano Banana 生图）生成一张图片。\n"
                f"画面需求：{prompt}\n"
                f"图片生成完毕后，请将其保存到 `{target_path}`（或直接在最终回复中给出该图片的绝对路径）。"
                "最终仅回复图片绝对路径。"
            )
            cmd = [
                bin_path,
                "-p",
                instruction,
                "--output-format",
                "text",
                "--disable-slash-commands",
                "--dangerously-skip-permissions",
                "--add-dir",
                str(tmp_dir),
            ]
            model = slot.model.strip()
            # Omit --model for nano-banana / auto so AGY uses its default orchestrator + built-in image-generator
            if model and model.lower() not in ("nano-banana", "auto", "default"):
                cmd.extend(["--model", model])
            effort = slot.reasoning_effort.strip()
            if effort and model and not _EFFORT_SUFFIX_RE.search(model):
                cmd.extend(["--effort", effort])

            code, stdout, stderr = await self._run_cli(cmd, cwd=tmp_dir, timeout_sec=180)
            found = _find_generated_image(target_path, tmp_dir, [stdout, stderr])
            if found:
                return found
            raise ImageGenError(
                f"Antigravity (Nano Banana) 生图未返回可读图片文件 (exit {code})：{stdout[:260] or stderr[:260]}"
            )

    async def _generate_via_openai_http(self, prompt: str, slot: SlotBinding) -> tuple[bytes, str]:
        rc = self.settings_manager.get_runtime()
        base_url, api_key = rc.resolve_openai_credentials(slot.source.strip())
        if not base_url:
            raise ImageGenError(f"未找到生图接口连接配置：{slot.source}")
        model = slot.model.strip()
        if not model:
            raise ImageGenError("请选择或填写生图模型 ID")
        size = slot.size.strip() or "1024x1024"
        url = f"{base_url.rstrip('/')}/images/generations"
        headers = {"Content-Type": "application/json"}
        if api_key and api_key != "EMPTY":
            headers["Authorization"] = f"Bearer {api_key}"

        payload: dict[str, Any] = {
            "model": model,
            "prompt": prompt,
            "n": 1,
            "size": size,
            "response_format": "b64_json",
        }
        trust_env = not is_local_loopback_url(url)

        async with httpx.AsyncClient(timeout=120.0, trust_env=trust_env) as client:
            resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code == 400 and "response_format" in resp.text.lower():
                payload.pop("response_format", None)
                resp = await client.post(url, headers=headers, json=payload)
            if resp.status_code >= 400:
                raise ImageGenError(f"生图接口错误 ({resp.status_code}): {resp.text[:300]}")
            data = resp.json()
            items = data.get("data") or []
            if not items:
                raise ImageGenError("生图接口未返回图片数据")
            first = items[0]
            if first.get("b64_json"):
                return base64.b64decode(first["b64_json"]), "image/png"
            if first.get("url"):
                img_resp = await client.get(str(first["url"]))
                if img_resp.status_code >= 400:
                    raise ImageGenError(f"下载生成图片失败 ({img_resp.status_code})")
                ctype = img_resp.headers.get("content-type", "image/png").split(";")[0].strip()
                return img_resp.content, ctype
            raise ImageGenError("生图接口返回格式不支持（既无 b64_json 也无 url）")

    async def generate_bytes(
        self,
        *,
        prompt: str,
        binding_override: SlotBinding | None = None,
    ) -> tuple[bytes, str]:
        rc = self.settings_manager.get_runtime()
        slot = binding_override or rc.slots.get("image") or SlotBinding(enabled=False)
        if not slot.enabled or not slot.source.strip():
            raise ImageGenError("尚未启用或未配置生图模型（请在设置中心配置 Image 槽位）")

        enhanced = self._enhance_prompt(prompt)
        src = slot.source.strip()
        if src == "local_codex":
            return await self._generate_via_codex(enhanced, slot)
        if src == "local_agy":
            return await self._generate_via_agy(enhanced, slot)
        return await self._generate_via_openai_http(enhanced, slot)

    def ensure_ready(self) -> None:
        """Verify an image generator is configured before starting module generation."""
        rc = self.settings_manager.get_runtime()
        slot = rc.slots.get("image")
        if not slot or not slot.enabled or not slot.source.strip():
            raise ImageConfigPauseError(
                "尚未配置可用的生图模型。生成新内容需要自动生成概念插画与交互图解，"
                "请前往「模型与设置中心」配置本地 Codex CLI / Antigravity (Nano Banana) 或第三方生图 API URL 后点击「已配好，断点继续」。"
            )
        src = slot.source.strip()
        if src == "local_codex":
            if not resolve_cli_binary(rc.local_cli.codex_bin, "codex"):
                raise ImageConfigPauseError(
                    "生图槽位设置为 Codex CLI，但本机未检测到 codex 命令。请前往「模型与设置中心」更换生图后端后继续。"
                )
        elif src == "local_agy":
            if not resolve_cli_binary(rc.local_cli.agy_bin, "agy"):
                raise ImageConfigPauseError(
                    "生图槽位设置为 Antigravity CLI，但本机未检测到 agy 命令。请前往「模型与设置中心」更换生图后端后继续。"
                )
        else:
            base_url, _ = rc.resolve_openai_credentials(src)
            if not base_url or not slot.model.strip():
                raise ImageConfigPauseError(
                    "第三方生图接口缺少 Base URL 或模型 ID。请前往「模型与设置中心」补全配置或切换本地生图 Agent 后继续。"
                )

    async def generate_for_module(
        self,
        *,
        course_id: str,
        course_dir: Path,
        illustrations: list[dict[str, Any]],
    ) -> list[dict[str, Any]]:
        self.ensure_ready()

        if not illustrations:
            raise ImageConfigPauseError("本节缺少概念插画描述，已暂停等待重试。")

        assets_dir = course_dir / "generated_images"
        assets_dir.mkdir(parents=True, exist_ok=True)
        valid_items = [
            item
            for item in illustrations[:2]
            if str(item.get("prompt") or "").strip()
        ]
        if not valid_items:
            raise ImageConfigPauseError("本节缺少有效的概念插画提示词，已暂停等待重试。")

        async def _gen_one(item: dict[str, Any]) -> dict[str, Any]:
            prompt = str(item.get("prompt") or "").strip()
            img_bytes, mime = await self.generate_bytes(prompt=prompt)
            ext = ".jpg" if "jpeg" in mime else (".webp" if "webp" in mime else ".png")
            safe_title = re.sub(r"[^a-zA-Z0-9_-]+", "", str(item.get("title") or "fig"))[:16] or "fig"
            fname = f"illus_{safe_title}_{uuid.uuid4().hex[:8]}{ext}"
            (assets_dir / fname).write_bytes(img_bytes)
            return {
                "filename": fname,
                "url": f"/api/courses/{course_id}/assets/{fname}",
                "title": str(item.get("title") or "概念示意图").strip(),
                "caption": str(item.get("caption") or "").strip(),
                "insert_after_heading": str(item.get("insert_after_heading") or "").strip(),
            }

        results = await asyncio.gather(
            *[_gen_one(item) for item in valid_items],
            return_exceptions=True,
        )
        saved: list[dict[str, Any]] = []
        last_err: Exception | None = None
        for res in results:
            if isinstance(res, Exception):
                last_err = res
                logger.warning("Mandatory illustration generation failed: %s", res)
            else:
                saved.append(res)

        if not saved:
            raise ImageConfigPauseError(
                f"生图失败：{last_err or '无有效生图提示'}。已暂停任务并保留已完成进度，请前往「模型与设置中心」检查或更换本地生图 Agent（Codex CLI / Antigravity Nano Banana）或第三方生图 API URL，然后点击「已配好，断点继续」。"
            ) from last_err
        return saved
