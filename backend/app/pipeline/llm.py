"""Multi-provider multimodal LLM client (OpenAI API + local Codex/AGY/Claude/custom CLI)."""

from __future__ import annotations

import asyncio
import base64
import io
import json
import logging
import os
import re
import shlex
import shutil
import signal
import tempfile
import time
from collections.abc import AsyncIterator, Callable
from pathlib import Path
from typing import Any, Literal

import httpx
from openai import APIConnectionError, APIStatusError, APITimeoutError, AsyncOpenAI
from PIL import Image

from app.config import Settings, resolve_cli_binary
from app.schemas import SlotBinding
from app.settings_store import SettingsManager, is_local_loopback_url

logger = logging.getLogger(__name__)

LLMStage = Literal["lecture", "audit", "tutor"]
LLMPriority = Literal["batch", "interactive"]
_EFFORT_SUFFIX_RE = re.compile(r"-(low|medium|high|xhigh|max)$", re.I)


class LLMError(RuntimeError):
    """Raised when an LLM call fails permanently."""


class LLMJsonError(LLMError):
    """Raised when an LLM response cannot be parsed into valid JSON."""

    def __init__(self, message: str, raw_text: str = "") -> None:
        super().__init__(message)
        self.raw_text = raw_text


_THINK_RE = re.compile(r"<think>.*?</think>", re.DOTALL | re.IGNORECASE)
_FENCE_RE = re.compile(r"```(?:json|JSON)?\s*([\s\S]*?)```")
_VALID_ESCAPES = set('"\\/bfnrt')
_HEX_CHARS = set("0123456789abcdefABCDEF")


def _strip_think_and_extract_json(raw_text: str) -> str:
    cleaned = _THINK_RE.sub("", raw_text or "").strip()
    if cleaned.startswith("\ufeff"):
        cleaned = cleaned[1:].strip()

    # Try fenced JSON blocks first (prefer longest block containing '{')
    candidates: list[str] = []
    for m in _FENCE_RE.finditer(cleaned):
        body = m.group(1).strip()
        if body.startswith("{") or body.startswith("["):
            candidates.append(body)
    if candidates:
        candidates.sort(key=len, reverse=True)
        return candidates[0]

    # Otherwise extract outermost object (or array if object absent)
    first_obj = cleaned.find("{")
    last_obj = cleaned.rfind("}")
    if first_obj != -1 and last_obj > first_obj:
        return cleaned[first_obj : last_obj + 1]

    first_arr = cleaned.find("[")
    last_arr = cleaned.rfind("]")
    if first_arr != -1 and last_arr > first_arr:
        return cleaned[first_arr : last_arr + 1]

    return cleaned


def _repair_json_string_escapes(text: str) -> str:
    """Repair unescaped LaTeX backslashes and raw control chars inside JSON string literals.

    Preserves valid escapes (\\", \\\\, \\/, \\b, \\f, \\n, \\r, \\t, \\uXXXX) while
    doubling lone backslashes like \\frac, \\alpha, \\sum, \\mathbb, \\text, etc.
    Wait: Note that in Python/JSON, if the LLM writes `"\\frac{a}{b}"` (literal single backslash + f),
    `\\f` IS a valid JSON escape (form feed) — handle common LaTeX commands starting with
    b/f/n/r/t (e.g. \\frac, \\beta, \\nabla, \\neq, \\theta, \\text, \\times, \\right, \\rho)
    when followed by ASCII letters!
    """
    latex_ambiguous_cmds = {
        "beta", "binom", "boldsymbol", "boxed", "bar", "begin", "big", "Big", "bigg", "Bigg",
        "frac", "forall", "fbox",
        "nabla", "neq", "ne", "not", "nu", "norm", "natural", "newline", "nolimits",
        "right", "rho", "rightarrow", "Rightarrow", "rceil", "rfloor", "rangle", "real", "rm",
        "text", "textbf", "textit", "texttt", "times", "theta", "Theta", "tau", "tilde",
        "to", "top", "triangle", "tan", "tanh", "therefore", "tfrac", "tag",
    }

    out: list[str] = []
    i = 0
    n = len(text)
    in_string = False

    while i < n:
        ch = text[i]
        if not in_string:
            out.append(ch)
            if ch == '"':
                in_string = True
            i += 1
            continue

        # Inside a JSON string literal
        if ch == '"':
            out.append(ch)
            in_string = False
            i += 1
            continue

        if ch == "\\":
            if i + 1 >= n:
                out.append("\\\\")
                i += 1
                continue
            nxt = text[i + 1]
            if nxt == "u":
                hex_part = text[i + 2 : i + 6]
                if len(hex_part) == 4 and all(c in _HEX_CHARS for c in hex_part):
                    out.append(text[i : i + 6])
                    i += 6
                else:
                    out.append("\\\\u")
                    i += 2
                continue

            if nxt in ('"', "\\", "/"):
                out.append("\\" + nxt)
                i += 2
                continue

            if nxt in ("b", "f", "n", "r", "t"):
                # Peek trailing ASCII letters to distinguish LaTeX commands (\frac, \text)
                j = i + 1
                while j < n and text[j].isalpha():
                    j += 1
                word = text[i + 1 : j]
                if word in latex_ambiguous_cmds:
                    out.append("\\\\" + nxt)
                    i += 2
                    continue
                out.append("\\" + nxt)
                i += 2
                continue

            if nxt in _VALID_ESCAPES:
                out.append("\\" + nxt)
                i += 2
                continue

            # Invalid JSON escape (e.g. \alpha, \sum, \left, \_, \{, \})
            out.append("\\\\")
            i += 1
            continue

        if ch == "\n":
            out.append("\\n")
        elif ch == "\r":
            out.append("\\r")
        elif ch == "\t":
            out.append("\\t")
        elif ord(ch) < 0x20:
            out.append(f"\\u{ord(ch):04x}")
        else:
            out.append(ch)
        i += 1

    return "".join(out)


def _strip_trailing_commas(text: str) -> str:
    return re.sub(r",(\s*[}\]])", r"\1", text)


def parse_llm_json(raw_text: str) -> dict[str, Any]:
    """Robustly parse JSON returned by diverse cloud/local LLMs and agent CLIs."""
    extracted = _strip_think_and_extract_json(raw_text)
    if not extracted:
        raise LLMJsonError("模型返回内容为空，无法解析 JSON", raw_text=raw_text)

    attempts = [
        extracted,
        _repair_json_string_escapes(extracted),
        _strip_trailing_commas(_repair_json_string_escapes(extracted)),
    ]
    last_err: Exception | None = None
    for candidate in attempts:
        try:
            parsed = json.loads(candidate)
            if isinstance(parsed, dict):
                return parsed
            if isinstance(parsed, list):
                return {"items": parsed}
            raise LLMJsonError(
                f"期望返回 JSON 对象，实际得到 {type(parsed).__name__}",
                raw_text=raw_text,
            )
        except json.JSONDecodeError as exc:
            last_err = exc

    raise LLMJsonError(
        f"JSON 解析失败：{last_err}",
        raw_text=raw_text[:2000],
    )


def encode_image_data_url(
    image_path: Path,
    *,
    max_width: int = 1280,
    quality: int = 82,
) -> str:
    """Resize and JPEG-compress a frame into a base64 data URL for multimodal APIs."""
    with Image.open(image_path) as img:
        rgb = img.convert("RGB")
        if rgb.width > max_width:
            ratio = max_width / float(rgb.width)
            new_size = (max_width, max(1, int(rgb.height * ratio)))
            rgb = rgb.resize(new_size, Image.Resampling.LANCZOS)
        buf = io.BytesIO()
        rgb.save(buf, format="JPEG", quality=quality, optimize=True)
    b64 = base64.b64encode(buf.getvalue()).decode("ascii")
    return f"data:image/jpeg;base64,{b64}"


def _prepare_cli_images(image_paths: list[Path], tmp_dir: Path, max_width: int = 1280) -> list[Path]:
    """Copy/resize images into a clean temp dir so CLI agents can read them fast and safely."""
    prepared: list[Path] = []
    for idx, src in enumerate(image_paths, start=1):
        if not src.is_file():
            continue
        dst = tmp_dir / f"frame_{idx:02d}_{src.name}"
        try:
            with Image.open(src) as img:
                rgb = img.convert("RGB")
                if rgb.width > max_width:
                    ratio = max_width / float(rgb.width)
                    rgb = rgb.resize(
                        (max_width, max(1, int(rgb.height * ratio))),
                        Image.Resampling.LANCZOS,
                    )
                rgb.save(dst, format="JPEG", quality=85, optimize=True)
            prepared.append(dst)
        except Exception:
            shutil.copy2(src, dst)
            prepared.append(dst)
    return prepared


def _build_combined_prompt(
    system_prompt: str,
    user_text: str,
    image_labels: list[tuple[str, Path]],
    *,
    expect_json: bool = False,
) -> str:
    sections: list[str] = []
    if system_prompt.strip():
        sections.append(f"## System Instructions\n\n{system_prompt.strip()}")
    if image_labels:
        img_lines = ["## Attached Keyframe Images", ""]
        for label, path in image_labels:
            img_lines.append(f"- {label}: `{path}`")
        img_lines.append(
            "\n请仔细查看上述关键帧图片中的文字、代码、公式、图表与架构细节，不要遗漏。"
        )
        sections.append("\n".join(img_lines))
    sections.append(f"## Task\n\n{user_text.strip()}")
    if expect_json:
        sections.append(
            "## Output Constraint\n\n"
            "仅输出一个合法的 JSON 对象本身，不要包含任何多余解释、寒暄或工具调用说明；"
            "不要修改工作区中的任何文件。"
        )
    else:
        sections.append(
            "## Output Constraint\n\n直接输出最终回答正文，不要修改工作区中的任何文件。"
        )
    return "\n\n---\n\n".join(sections)


def _split_extra_args(raw: str) -> list[str]:
    text = (raw or "").strip()
    if not text:
        return []
    try:
        return shlex.split(text)
    except ValueError:
        return text.split()


def _clean_model_name(model: str) -> str:
    cleaned = (model or "").strip()
    if cleaned.lower() in ("", "auto", "default"):
        return ""
    return cleaned


class _DynamicConcurrencyGate:
    """Async concurrency gate whose limit is re-read live on every acquire/release."""

    def __init__(self, limit_fn: Callable[[], int]) -> None:
        self._limit_fn = limit_fn
        self._active = 0
        self._cond = asyncio.Condition()

    def current_limit(self) -> int:
        try:
            return max(1, int(self._limit_fn()))
        except Exception:
            return 1

    async def __aenter__(self) -> _DynamicConcurrencyGate:
        async with self._cond:
            while self._active >= self.current_limit():
                await self._cond.wait()
            self._active += 1
        return self

    async def __aexit__(self, exc_type: Any, exc: Any, tb: Any) -> None:
        async with self._cond:
            self._active = max(0, self._active - 1)
            self._cond.notify_all()


class LLMClient:
    """Unified multimodal client supporting hot-reloaded SettingsManager and local/cloud providers."""

    def __init__(
        self,
        settings: Settings | None = None,
        settings_manager: SettingsManager | None = None,
    ) -> None:
        self.settings = settings
        self.settings_manager = settings_manager
        self._openai_clients: dict[tuple[str, str, int], AsyncOpenAI] = {}
        self._json_mode_supported: dict[str, bool] = {}
        self._cli_gate = _DynamicConcurrencyGate(self._current_cli_limit)
        self._interactive_cli_gate = asyncio.Semaphore(2)

    def _gate_for(self, priority: LLMPriority = "batch") -> Any:
        return self._interactive_cli_gate if priority == "interactive" else self._cli_gate

    def _current_cli_limit(self) -> int:
        if self.settings_manager is not None:
            return max(1, min(6, self.settings_manager.get_runtime().network.max_concurrent_modules))
        return max(1, min(6, self.settings.max_concurrent_modules if self.settings else 3))

    def _resolve_binding(
        self,
        stage: LLMStage = "lecture",
        binding_override: SlotBinding | None = None,
    ) -> dict[str, Any]:
        stage_to_slot = {"lecture": "lecture_llm", "audit": "audit_llm", "tutor": "tutor_llm"}
        if self.settings_manager is not None:
            rc = self.settings_manager.get_runtime()
            slot = binding_override or rc.slots.get(stage_to_slot[stage]) or rc.slots.get("lecture_llm") or SlotBinding()
            src = (slot.source or "").strip()
            timeout = max(30, rc.network.llm_timeout_sec)
            if src == "local_codex":
                return {
                    "kind": "codex",
                    "model": slot.model.strip(),
                    "reasoning_effort": slot.reasoning_effort.strip(),
                    "bin": resolve_cli_binary(rc.local_cli.codex_bin, "codex"),
                    "extra_args": rc.local_cli.codex_extra_args,
                    "timeout": timeout,
                }
            if src == "local_agy":
                return {
                    "kind": "agy",
                    "model": slot.model.strip(),
                    "reasoning_effort": slot.reasoning_effort.strip(),
                    "bin": resolve_cli_binary(rc.local_cli.agy_bin, "agy"),
                    "extra_args": rc.local_cli.agy_extra_args,
                    "timeout": timeout,
                }
            if src == "local_claude":
                return {
                    "kind": "claude",
                    "model": slot.model.strip(),
                    "bin": resolve_cli_binary(rc.local_cli.claude_bin, "claude"),
                    "extra_args": rc.local_cli.claude_extra_args,
                    "timeout": timeout,
                }
            if src == "custom_cli":
                return {
                    "kind": "custom_cli",
                    "model": slot.model.strip(),
                    "cmd": self.settings.llm_custom_cli_cmd if self.settings else "",
                    "timeout": timeout,
                }
            base_url, api_key = rc.resolve_openai_credentials(src)
            return {
                "kind": "openai",
                "model": slot.model.strip(),
                "base_url": base_url,
                "api_key": api_key,
                "timeout": timeout,
            }

        # Legacy Settings-only fallback (used in unit tests)
        assert self.settings is not None
        if stage == "audit":
            prov, model = self.settings.effective_audit_provider, self.settings.effective_audit_model
        elif stage == "tutor":
            prov, model = self.settings.effective_tutor_provider, self.settings.effective_tutor_model
        else:
            prov, model = self.settings.llm_provider, self.settings.llm_model.strip()

        if prov == "codex":
            return {
                "kind": "codex",
                "model": model,
                "reasoning_effort": "",
                "bin": self.settings.resolved_codex_bin,
                "extra_args": self.settings.codex_extra_args,
                "timeout": self.settings.llm_timeout_sec,
            }
        if prov == "agy":
            return {
                "kind": "agy",
                "model": model,
                "reasoning_effort": self.settings.agy_effort,
                "bin": self.settings.resolved_agy_bin,
                "extra_args": self.settings.agy_extra_args,
                "timeout": self.settings.llm_timeout_sec,
            }
        if prov == "claude":
            return {
                "kind": "claude",
                "model": model,
                "bin": self.settings.resolved_claude_bin,
                "extra_args": self.settings.claude_extra_args,
                "timeout": self.settings.llm_timeout_sec,
            }
        if prov == "custom_cli":
            return {
                "kind": "custom_cli",
                "model": model,
                "cmd": self.settings.llm_custom_cli_cmd,
                "timeout": self.settings.llm_timeout_sec,
            }
        return {
            "kind": "openai",
            "model": model,
            "base_url": self.settings.llm_base_url.strip(),
            "api_key": self.settings.llm_api_key.strip(),
            "timeout": self.settings.llm_timeout_sec,
        }

    def resolve_stage(self, stage: LLMStage = "lecture") -> tuple[str, str]:
        info = self._resolve_binding(stage)
        return str(info["kind"]), str(info.get("model") or "")

    def _get_openai_client(self, base_url: str, api_key: str, timeout: int) -> AsyncOpenAI:
        cache_key = (base_url.rstrip("/"), api_key, timeout)
        if cache_key not in self._openai_clients:
            http_client = (
                httpx.AsyncClient(timeout=timeout, trust_env=False)
                if is_local_loopback_url(base_url)
                else None
            )
            self._openai_clients[cache_key] = AsyncOpenAI(
                api_key=api_key or "EMPTY",
                base_url=base_url,
                timeout=timeout,
                http_client=http_client,
            )
        return self._openai_clients[cache_key]

    @staticmethod
    async def _terminate_process(proc: asyncio.subprocess.Process) -> None:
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
        try:
            await proc.wait()
        except Exception:
            pass

    async def _run_subprocess(
        self,
        cmd: list[str],
        *,
        stdin_text: str | None = None,
        cwd: Path | None = None,
        timeout_sec: int | None = None,
    ) -> tuple[int, str, str]:
        timeout = timeout_sec or (self.settings.llm_timeout_sec if self.settings else 240)
        env = os.environ.copy()
        proc = await asyncio.create_subprocess_exec(
            *cmd,
            stdin=asyncio.subprocess.PIPE if stdin_text is not None else asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=str(cwd) if cwd else None,
            env=env,
            start_new_session=(os.name == "posix"),
        )
        try:
            stdout_b, stderr_b = await asyncio.wait_for(
                proc.communicate(input=stdin_text.encode("utf-8") if stdin_text is not None else None),
                timeout=timeout,
            )
        except asyncio.TimeoutError as exc:
            await self._terminate_process(proc)
            raise LLMError(f"本地 CLI 调用超时（超过 {timeout} 秒）：{cmd[0]}") from exc
        except asyncio.CancelledError:
            await self._terminate_process(proc)
            raise
        return (
            proc.returncode or 0,
            stdout_b.decode("utf-8", errors="replace"),
            stderr_b.decode("utf-8", errors="replace"),
        )

    async def _call_openai(
        self,
        *,
        base_url: str,
        api_key: str,
        model: str,
        timeout: int,
        messages: list[dict[str, Any]],
        temperature: float = 0.2,
        json_mode: bool = False,
        max_tokens: int | None = None,
    ) -> str:
        if not base_url or not model or (api_key == "your_api_key_here"):
            raise LLMError("未配置有效的 OpenAI 兼容 API（Base URL / API Key / Model），请前往设置中心配置")

        client = self._get_openai_client(base_url, api_key, timeout)
        use_json_mode = json_mode and self._json_mode_supported.get(model, True)
        last_exc: Exception | None = None

        for attempt in range(3):
            kwargs: dict[str, Any] = {
                "model": model,
                "messages": messages,
                "temperature": temperature,
            }
            if max_tokens:
                kwargs["max_tokens"] = max_tokens
            if use_json_mode:
                kwargs["response_format"] = {"type": "json_object"}
            try:
                resp = await client.chat.completions.create(**kwargs)
                content = resp.choices[0].message.content or ""
                if isinstance(content, list):
                    content = "".join(
                        part.get("text", "") if isinstance(part, dict) else str(part)
                        for part in content
                    )
                return content
            except APIStatusError as exc:
                err_text = str(exc).lower()
                if use_json_mode and exc.status_code == 400 and (
                    "response_format" in err_text or "json_object" in err_text
                ):
                    logger.warning("Model %s rejected response_format=json_object, disabling", model)
                    self._json_mode_supported[model] = False
                    use_json_mode = False
                    continue
                last_exc = exc
                if exc.status_code in (429, 500, 502, 503, 504) and attempt < 2:
                    await asyncio.sleep(2 ** (attempt + 1))
                    continue
                raise LLMError(f"LLM API 错误 ({exc.status_code}): {exc.message}") from exc
            except (APIConnectionError, APITimeoutError) as exc:
                last_exc = exc
                if attempt < 2:
                    await asyncio.sleep(2 ** (attempt + 1))
                    continue
                raise LLMError(f"LLM API 网络/超时错误：{exc}") from exc

        raise LLMError(f"LLM 调用失败：{last_exc}")

    async def _call_codex_cli(
        self,
        *,
        bin_path: str | None,
        model: str,
        reasoning_effort: str,
        extra_args: str,
        timeout: int,
        system_prompt: str,
        user_text: str,
        image_items: list[tuple[str, Path]],
        expect_json: bool,
        priority: LLMPriority = "batch",
    ) -> str:
        if not bin_path:
            raise LLMError("未找到 codex CLI，请安装或在设置中心指定路径")

        with tempfile.TemporaryDirectory(prefix="tubetutor_codex_") as tmp:
            tmp_dir = Path(tmp)
            out_file = tmp_dir / "last_message.txt"
            prepared_imgs = _prepare_cli_images([p for _, p in image_items], tmp_dir)
            labels = [(image_items[idx][0], img_path) for idx, img_path in enumerate(prepared_imgs)]
            combined = _build_combined_prompt(system_prompt, user_text, labels, expect_json=expect_json)

            cleaned_model = _clean_model_name(model)
            cleaned_extra = _split_extra_args(extra_args)

            effort_attempts: list[str] = [reasoning_effort]
            eff_low = (reasoning_effort or "").strip().lower()
            if eff_low in ("max", "ultra", "persistent"):
                effort_attempts.append("high")
            elif eff_low in ("xhigh", "high"):
                effort_attempts.append("medium")
            elif eff_low == "medium":
                effort_attempts.append("low")
            elif eff_low == "low":
                effort_attempts.append("low")
            elif not eff_low:
                effort_attempts.append("low")

            last_exc: LLMError | None = None
            for attempt_idx, cur_effort in enumerate(effort_attempts):
                if out_file.is_file():
                    out_file.unlink(missing_ok=True)
                cmd = [
                    bin_path,
                    "exec",
                    "--skip-git-repo-check",
                    "--sandbox",
                    "read-only",
                    "--ephemeral",
                    "--no-subagents",
                    "--ignore-user-config",
                    "--ignore-rules",
                    "--color",
                    "never",
                    "-c",
                    'approval_policy="never"',
                    "-o",
                    str(out_file),
                ]
                if cleaned_model:
                    cmd.extend(["-m", cleaned_model])
                if cur_effort and "model_reasoning_effort" not in extra_args:
                    cmd.extend(["-c", f"model_reasoning_effort={cur_effort}"])
                for img_path in prepared_imgs:
                    cmd.extend(["-i", str(img_path)])
                cmd.extend(cleaned_extra)
                cmd.append("-")

                try:
                    async with self._gate_for(priority):
                        rc, stdout, stderr = await self._run_subprocess(
                            cmd, stdin_text=combined, cwd=tmp_dir, timeout_sec=timeout
                        )
                    result = out_file.read_text(encoding="utf-8", errors="replace").strip() if out_file.is_file() else ""
                    if not result:
                        result = stdout.strip()
                    if rc != 0 and not result:
                        raise LLMError(f"codex CLI 执行失败 (code {rc}): {stderr.strip()[:600] or stdout.strip()[:600]}")
                    return result
                except LLMError as exc:
                    last_exc = exc
                    if "超时" in str(exc) and attempt_idx + 1 < len(effort_attempts):
                        next_effort = effort_attempts[attempt_idx + 1]
                        logger.warning(
                            "codex CLI timed out at reasoning_effort=%s; retrying automatically with %s",
                            cur_effort,
                            next_effort,
                        )
                        continue
                    raise

            raise last_exc or LLMError("codex CLI 调用失败")

    async def _call_agy_cli(
        self,
        *,
        bin_path: str | None,
        model: str,
        reasoning_effort: str,
        extra_args: str,
        timeout: int,
        system_prompt: str,
        user_text: str,
        image_items: list[tuple[str, Path]],
        expect_json: bool,
        priority: LLMPriority = "batch",
    ) -> str:
        if not bin_path:
            raise LLMError("未找到 agy CLI，请安装或在设置中心指定路径")

        with tempfile.TemporaryDirectory(prefix="tubetutor_agy_") as tmp:
            tmp_dir = Path(tmp)
            prepared_imgs = _prepare_cli_images([p for _, p in image_items], tmp_dir)
            labels = [(image_items[idx][0], img_path) for idx, img_path in enumerate(prepared_imgs)]
            combined = _build_combined_prompt(system_prompt, user_text, labels, expect_json=expect_json)
            prompt_file = tmp_dir / "prompt.md"
            prompt_file.write_text(combined, encoding="utf-8")

            img_instruction = (
                f"并且逐一调用内置 read_file 查看 `{tmp_dir}` 目录下的所有 JPEG 关键帧图片（"
                + ", ".join(p.name for p in prepared_imgs)
                + "）"
                if prepared_imgs
                else ""
            )
            short_prompt = (
                "重要约束：严禁调用任何 MCP 工具或任何写文件/编辑/终端命令工具，仅允许使用内置 read_file。"
                f"\n请调用 read_file 阅读 `{prompt_file}` {img_instruction}，"
                "严格按照其中指令直接输出最终结果。"
                + ("仅输出合法 JSON 对象。" if expect_json else "")
            )

            cmd = [
                bin_path,
                "-p",
                short_prompt,
                "--output-format",
                "text",
                "--disable-slash-commands",
                "--add-dir",
                str(tmp_dir),
            ]
            cleaned_model = _clean_model_name(model)
            if cleaned_model:
                cmd.extend(["--model", cleaned_model])
            # Only pass --effort when model ID itself doesn't already encode the effort suffix
            if reasoning_effort and not (cleaned_model and _EFFORT_SUFFIX_RE.search(cleaned_model)):
                cmd.extend(["--effort", reasoning_effort])
            cmd.extend(_split_extra_args(extra_args))

            async with self._gate_for(priority):
                rc, stdout, stderr = await self._run_subprocess(cmd, cwd=tmp_dir, timeout_sec=timeout)
            result = stdout.strip()
            if rc != 0 and not result:
                raise LLMError(f"agy CLI 执行失败 (code {rc}): {stderr.strip()[:600]}")
            if not result and stderr.strip():
                raise LLMError(f"agy CLI 未返回内容：{stderr.strip()[:600]}")
            return result

    async def _call_claude_cli(
        self,
        *,
        bin_path: str | None,
        model: str,
        extra_args: str,
        timeout: int,
        system_prompt: str,
        user_text: str,
        image_items: list[tuple[str, Path]],
        expect_json: bool,
        priority: LLMPriority = "batch",
    ) -> str:
        if not bin_path:
            raise LLMError("未找到 claude CLI，请安装或在设置中心指定路径")

        with tempfile.TemporaryDirectory(prefix="tubetutor_claude_") as tmp:
            tmp_dir = Path(tmp)
            prepared_imgs = _prepare_cli_images([p for _, p in image_items], tmp_dir)
            labels = [(image_items[idx][0], img_path) for idx, img_path in enumerate(prepared_imgs)]
            combined = _build_combined_prompt(system_prompt, user_text, labels, expect_json=expect_json)

            cmd = [
                bin_path,
                "-p",
                "--output-format",
                "text",
                "--permission-mode",
                "plan",
                "--add-dir",
                str(tmp_dir),
            ]
            cleaned_model = _clean_model_name(model)
            if cleaned_model:
                cmd.extend(["--model", cleaned_model])
            cmd.extend(_split_extra_args(extra_args))

            async with self._gate_for(priority):
                rc, stdout, stderr = await self._run_subprocess(
                    cmd, stdin_text=combined, cwd=tmp_dir, timeout_sec=timeout
                )
            result = stdout.strip()
            if rc != 0 and not result:
                raise LLMError(f"claude CLI 执行失败 (code {rc}): {stderr.strip()[:600]}")
            return result

    async def _call_custom_cli(
        self,
        *,
        template: str,
        model: str,
        timeout: int,
        system_prompt: str,
        user_text: str,
        image_items: list[tuple[str, Path]],
        expect_json: bool,
    ) -> str:
        if not (template or "").strip():
            raise LLMError("未配置 LLM_CUSTOM_CLI_CMD")

        with tempfile.TemporaryDirectory(prefix="tubetutor_cli_") as tmp:
            tmp_dir = Path(tmp)
            prepared_imgs = _prepare_cli_images([p for _, p in image_items], tmp_dir)
            labels = [(image_items[idx][0], img_path) for idx, img_path in enumerate(prepared_imgs)]
            prompt_file = tmp_dir / "prompt.md"
            images_json = tmp_dir / "images.json"
            output_file = tmp_dir / "output.txt"
            prompt_file.write_text(
                _build_combined_prompt(system_prompt, user_text, labels, expect_json=expect_json),
                encoding="utf-8",
            )
            images_json.write_text(
                json.dumps([str(p) for p in prepared_imgs], ensure_ascii=False),
                encoding="utf-8",
            )
            formatted = template.format(
                prompt_file=shlex.quote(str(prompt_file)),
                images_json=shlex.quote(str(images_json)),
                output_file=shlex.quote(str(output_file)),
                model=shlex.quote(_clean_model_name(model)),
            )
            rc, stdout, stderr = await self._run_subprocess(
                ["/bin/sh", "-c", formatted], cwd=tmp_dir, timeout_sec=timeout
            )
            result = (
                output_file.read_text(encoding="utf-8", errors="replace").strip()
                if output_file.is_file()
                else ""
            )
            if not result:
                result = stdout.strip()
            if rc != 0 and not result:
                raise LLMError(f"自定义 CLI 执行失败 (code {rc}): {stderr.strip()[:600]}")
            return result

    async def chat_text(
        self,
        *,
        system_prompt: str,
        user_text: str,
        image_items: list[tuple[str, Path]] | None = None,
        stage: LLMStage = "lecture",
        temperature: float = 0.2,
        json_mode: bool = False,
        history: list[dict[str, str]] | None = None,
        binding_override: SlotBinding | None = None,
        reasoning_effort_override: str | None = None,
        priority: LLMPriority | None = None,
        timeout_override: int | None = None,
    ) -> str:
        info = self._resolve_binding(stage, binding_override)
        kind = info["kind"]
        model = str(info.get("model") or "")
        imgs = image_items or []
        effective_effort = (
            reasoning_effort_override.strip()
            if reasoning_effort_override is not None
            else str(info.get("reasoning_effort") or "")
        )
        effective_priority: LLMPriority = priority or ("interactive" if stage == "tutor" else "batch")
        effective_timeout = (
            max(15, int(timeout_override))
            if timeout_override is not None
            else int(info.get("timeout") or 240)
        )

        if kind == "openai":
            messages: list[dict[str, Any]] = []
            if system_prompt.strip():
                messages.append({"role": "system", "content": system_prompt})
            for turn in history or []:
                messages.append({"role": turn["role"], "content": turn["content"]})

            if imgs:
                content_parts: list[dict[str, Any]] = [{"type": "text", "text": user_text}]
                for label, path in imgs:
                    if not path.is_file():
                        continue
                    content_parts.append({"type": "text", "text": f"[参考画面] {label}"})
                    content_parts.append(
                        {"type": "image_url", "image_url": {"url": encode_image_data_url(path)}}
                    )
                messages.append({"role": "user", "content": content_parts})
            else:
                messages.append({"role": "user", "content": user_text})

            return await self._call_openai(
                base_url=str(info.get("base_url") or ""),
                api_key=str(info.get("api_key") or ""),
                model=model,
                timeout=effective_timeout,
                messages=messages,
                temperature=temperature,
                json_mode=json_mode,
            )

        merged_user = user_text
        if history:
            hist_lines = ["### 近期对话记录"]
            for turn in history[-8:]:
                role_zh = "学生" if turn["role"] == "user" else "AI 私教"
                hist_lines.append(f"**{role_zh}**：{turn['content']}")
            hist_lines.append("\n### 当前提问\n" + user_text)
            merged_user = "\n\n".join(hist_lines)

        if kind == "codex":
            return await self._call_codex_cli(
                bin_path=info.get("bin"),
                model=model,
                reasoning_effort=effective_effort,
                extra_args=str(info.get("extra_args") or ""),
                timeout=effective_timeout,
                system_prompt=system_prompt,
                user_text=merged_user,
                image_items=imgs,
                expect_json=json_mode,
                priority=effective_priority,
            )
        if kind == "agy":
            return await self._call_agy_cli(
                bin_path=info.get("bin"),
                model=model,
                reasoning_effort=effective_effort,
                extra_args=str(info.get("extra_args") or ""),
                timeout=effective_timeout,
                system_prompt=system_prompt,
                user_text=merged_user,
                image_items=imgs,
                expect_json=json_mode,
                priority=effective_priority,
            )
        if kind == "claude":
            return await self._call_claude_cli(
                bin_path=info.get("bin"),
                model=model,
                extra_args=str(info.get("extra_args") or ""),
                timeout=effective_timeout,
                system_prompt=system_prompt,
                user_text=merged_user,
                image_items=imgs,
                expect_json=json_mode,
                priority=effective_priority,
            )
        if kind == "custom_cli":
            return await self._call_custom_cli(
                template=str(info.get("cmd") or ""),
                model=model,
                timeout=effective_timeout,
                system_prompt=system_prompt,
                user_text=merged_user,
                image_items=imgs,
                expect_json=json_mode,
            )
        raise LLMError(f"不支持的 LLM 后端：{kind}")

    async def chat_json(
        self,
        *,
        system_prompt: str,
        user_text: str,
        image_items: list[tuple[str, Path]] | None = None,
        stage: LLMStage = "lecture",
        temperature: float = 0.2,
        reasoning_effort_override: str | None = None,
        priority: LLMPriority | None = None,
        timeout_override: int | None = None,
    ) -> dict[str, Any]:
        effective_priority: LLMPriority = priority or ("interactive" if stage == "tutor" else "batch")
        raw = await self.chat_text(
            system_prompt=system_prompt,
            user_text=user_text,
            image_items=image_items,
            stage=stage,
            temperature=temperature,
            json_mode=True,
            reasoning_effort_override=reasoning_effort_override,
            priority=effective_priority,
            timeout_override=timeout_override,
        )
        try:
            return parse_llm_json(raw)
        except LLMJsonError as first_err:
            logger.warning("Initial JSON parse failed (%s); attempting repair pass", first_err)
            repair_prompt = (
                "以下文本本应是一个合法 JSON 对象，但格式存在语法错误或未转义字符。\n"
                "请在不删减任何内容、不改动语义的前提下，将其修复为一个严格合法的 JSON 对象；"
                "字符串中的所有 LaTeX 反斜杠必须双写（例如 \\\\frac、\\\\alpha）。"
                "仅输出修复后的 JSON 对象本身。\n\n"
                f"错误提示：{first_err}\n\n待修复文本：\n{raw[:24000]}"
            )
            repaired_raw = await self.chat_text(
                system_prompt="你是严谨的 JSON 修复器，只输出合法 JSON 对象。",
                user_text=repair_prompt,
                stage="audit",
                temperature=0.0,
                json_mode=True,
                reasoning_effort_override="low",
                priority=effective_priority,
                timeout_override=timeout_override,
            )
            return parse_llm_json(repaired_raw)

    async def stream_chat(
        self,
        *,
        system_prompt: str,
        history: list[dict[str, str]],
        user_text: str,
        image_items: list[tuple[str, Path]] | None = None,
        stage: LLMStage = "tutor",
        temperature: float = 0.35,
    ) -> AsyncIterator[str]:
        info = self._resolve_binding(stage)
        imgs = image_items or []

        if info["kind"] == "openai":
            base_url = str(info.get("base_url") or "")
            api_key = str(info.get("api_key") or "")
            model = str(info.get("model") or "")
            if not base_url or not model:
                raise LLMError("AI 私教 API 未配置完整，请前往设置中心检查")
            client = self._get_openai_client(base_url, api_key, int(info.get("timeout") or 240))
            messages: list[dict[str, Any]] = [{"role": "system", "content": system_prompt}]
            for turn in history[-10:]:
                messages.append({"role": turn["role"], "content": turn["content"]})

            if imgs:
                content_parts: list[dict[str, Any]] = [{"type": "text", "text": user_text}]
                for label, path in imgs:
                    if not path.is_file():
                        continue
                    content_parts.append({"type": "text", "text": f"[参考画面] {label}"})
                    content_parts.append(
                        {"type": "image_url", "image_url": {"url": encode_image_data_url(path, max_width=1024)}}
                    )
                messages.append({"role": "user", "content": content_parts})
            else:
                messages.append({"role": "user", "content": user_text})

            stream = await client.chat.completions.create(
                model=model,
                messages=messages,
                temperature=temperature,
                stream=True,
            )
            async for chunk in stream:
                if not chunk.choices:
                    continue
                delta = chunk.choices[0].delta.content or ""
                if delta:
                    yield delta
            return

        full_text = await self.chat_text(
            system_prompt=system_prompt,
            user_text=user_text,
            image_items=imgs,
            stage=stage,
            temperature=temperature,
            json_mode=False,
            history=history,
            priority="interactive",
        )
        chunk_size = 24
        for idx in range(0, len(full_text), chunk_size):
            yield full_text[idx : idx + chunk_size]
            await asyncio.sleep(0.01)

    async def test_connection(self) -> dict[str, Any]:
        provider, model = self.resolve_stage("lecture")
        start = time.monotonic()
        try:
            reply = await self.chat_text(
                system_prompt="你是一个连通性测试助手。",
                user_text="请只回复 OK",
                stage="lecture",
                temperature=0.0,
                json_mode=False,
                reasoning_effort_override="low",
                priority="interactive",
                timeout_override=60,
            )
            return {
                "ok": True,
                "provider": provider,
                "model": model or "default",
                "latency_ms": int((time.monotonic() - start) * 1000),
                "reply": reply.strip()[:120],
                "error": None,
            }
        except Exception as exc:
            return {
                "ok": False,
                "provider": provider,
                "model": model or "default",
                "latency_ms": int((time.monotonic() - start) * 1000),
                "reply": "",
                "error": str(exc),
            }
