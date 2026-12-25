"""3-mode active coding practice engine: isolated test runner, AI reviewer, and lab generator."""

from __future__ import annotations

import asyncio
import logging
import os
import shutil
import sys
import tempfile
from pathlib import Path
from typing import Any

from app.pipeline.llm import LLMClient
from app.schemas import HiddenBug, PracticeLab

logger = logging.getLogger(__name__)

_MAX_OUTPUT_CHARS = 8000


def _truncate(text: str, limit: int = _MAX_OUTPUT_CHARS) -> str:
    if len(text) <= limit:
        return text
    return text[:limit] + f"\n...（输出已截断，共 {len(text)} 字符）"


async def run_code_tests(
    *,
    language: str,
    user_code: str,
    test_code: str,
    timeout_sec: int = 8,
) -> dict[str, Any]:
    """Execute Python or JS practice tests inside an isolated temporary directory with strict timeout."""
    lang = (language or "python").strip().lower()
    if lang not in ("python", "py", "javascript", "js"):
        return {
            "executed": False,
            "passed": False,
            "exit_code": 0,
            "stdout": "",
            "stderr": "",
            "message": f"当前语言（{lang}）暂不支持本地直接运行，提交后将由 AI 资深工程师进行静态审查与盲区点评。",
        }

    with tempfile.TemporaryDirectory(prefix="tt_practice_") as tmp:
        tmp_dir = Path(tmp)
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin:/opt/homebrew/bin"),
            "LANG": "C.UTF-8",
            "PYTHONDONTWRITEBYTECODE": "1",
        }
        if lang in ("python", "py"):
            run_file = tmp_dir / "runner.py"
            combined = f"{user_code.rstrip()}\n\n# === UNIT TESTS ===\n{test_code.strip()}\n"
            run_file.write_text(combined, encoding="utf-8")
            cmd = [sys.executable, "-I", str(run_file)]
        else:
            node_bin = shutil.which("node")
            if not node_bin:
                return {
                    "executed": False,
                    "passed": False,
                    "exit_code": 0,
                    "stdout": "",
                    "stderr": "",
                    "message": "本机未找到 node，提交后将由 AI 导师静态评审代码。",
                }
            run_file = tmp_dir / "runner.mjs"
            combined = f"{user_code.rstrip()}\n\n// === UNIT TESTS ===\n{test_code.strip()}\n"
            run_file.write_text(combined, encoding="utf-8")
            cmd = [node_bin, str(run_file)]

        try:
            proc = await asyncio.create_subprocess_exec(
                *cmd,
                stdin=asyncio.subprocess.DEVNULL,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(tmp_dir),
                env=env,
            )
            stdout_b, stderr_b = await asyncio.wait_for(proc.communicate(), timeout=timeout_sec)
            rc = proc.returncode or 0
            stdout = _truncate(stdout_b.decode("utf-8", errors="replace").strip())
            stderr = _truncate(stderr_b.decode("utf-8", errors="replace").strip())
            return {
                "executed": True,
                "passed": rc == 0,
                "exit_code": rc,
                "stdout": stdout,
                "stderr": stderr,
                "message": "全部测试通过！" if rc == 0 else "测试未通过，请结合报错排查核心逻辑。",
            }
        except asyncio.TimeoutError:
            try:
                proc.kill()
                await proc.wait()
            except Exception:
                pass
            return {
                "executed": True,
                "passed": False,
                "exit_code": -1,
                "stdout": "",
                "stderr": f"执行超时（超过 {timeout_sec} 秒），请检查是否存在死循环或阻塞等待。",
                "message": "执行超时",
            }
        except Exception as exc:
            return {
                "executed": False,
                "passed": False,
                "exit_code": -1,
                "stdout": "",
                "stderr": str(exc),
                "message": f"运行环境异常：{exc}",
            }


def normalize_practice_labs(raw_list: Any) -> list[PracticeLab]:
    """Validate and normalize raw practice lab JSON dicts into typed PracticeLab models."""
    labs: list[PracticeLab] = []
    if not isinstance(raw_list, list):
        return labs
    allowed_modes = {"fill_core", "bug_hunt", "arch_critique"}
    for item in raw_list:
        if not isinstance(item, dict):
            continue
        mode = str(item.get("mode") or "").strip().lower()
        if mode not in allowed_modes:
            continue
        title = str(item.get("title") or "").strip()
        if not title:
            continue
        hidden_bugs: list[HiddenBug] = []
        for hb in item.get("hidden_bugs") or []:
            if isinstance(hb, dict):
                hidden_bugs.append(
                    HiddenBug(
                        symptom=str(hb.get("symptom") or "").strip(),
                        root_cause=str(hb.get("root_cause") or "").strip(),
                        fix_explanation=str(hb.get("fix_explanation") or "").strip(),
                    )
                )
        labs.append(
            PracticeLab(
                mode=mode,  # type: ignore[arg-type]
                title=title,
                language=str(item.get("language") or "python").strip().lower(),
                scenario=str(item.get("scenario") or "").strip(),
                why_hand_code=str(item.get("why_hand_code") or "").strip(),
                scaffold_code=str(item.get("scaffold_code") or "").strip(),
                test_code=str(item.get("test_code") or "").strip(),
                solution_code=str(item.get("solution_code") or "").strip(),
                hints=[str(h).strip() for h in (item.get("hints") or []) if str(h).strip()][:4],
                hidden_bugs=hidden_bugs[:3],
                design_prompt=str(item.get("design_prompt") or "").strip(),
                critique_questions=[
                    str(q).strip() for q in (item.get("critique_questions") or []) if str(q).strip()
                ][:5],
                twist_challenge=str(item.get("twist_challenge") or "").strip(),
            )
        )
    return labs[:3]


PRACTICE_GEN_SYSTEM_PROMPT = """你是一位极度重视“有效思考阻力”的资深工程导师。请严格遵循以下实战编码教学法则，为当前技术课程小节设计 **3 个递进的实战练手任务**（严格包含 `fill_core`、`bug_hunt`、`arch_critique` 各 1 个）：

### 核心原则
- **完全无需手写的**：项目脚手架、配置文件、常规 CRUD、UI 样式、胶水代码、临时第三方参数调用 → 这些全部由你（AI）写好！
- **必须让学习者亲手碰一碰的**：通常只需核心 **20～50 行**——核心算法与状态转移、并发/异步调度、状态机流转、流式数据处理、底层协议链路或最关键的设计模式。

### 3 种模式规范（全部优先使用纯 Python 标准库编写，确保无第三方依赖即可本地运行单元测试！）
1. **`fill_core`（AI 搭舞台，你只填最值钱的“空”）**：
   - `scaffold_code`：写好完整数据结构、模拟数据与辅助函数，但将最核心的 1～2 个函数体留空（写 `# TODO: 在此处实现核心逻辑` + `pass` 或 `raise NotImplementedError`）。
   - `test_code`：可独立运行的 Python `assert` 单元测试（含正常路径、空值/边界值、异常回滚/状态不变量验证），结尾 `print("ALL_TESTS_PASSED")`。
   - `solution_code`：完整正确的核心参考实现。
2. **`bug_hunt`（破坏性改造 + 秘密埋 2 个真实生产 Bug）**：
   - `scaffold_code`：一段完整可运行的模拟工程代码，但**偷偷埋入 2 个真实生产环境常见的隐蔽 Bug**（例如竞态条件、边界越界、浅拷贝污染、错误状态转移、未释放锁/超时、浮点/阈值比较错误）。**绝对不要在代码注释里标注或提示 Bug 位置！**
   - `test_code`：能精准触发这两个 Bug 失败的 `assert` 单元测试。
   - `solution_code`：修复后的完整代码。
   - `hidden_bugs`：描述这 2 个 Bug 的症状、根因与修复要点（前端默认隐藏，揭晓后显示）。
   - `twist_challenge`：一个额外的小需求“破坏性改造”挑战（例如换边界条件或新增熔断/去重）。
3. **`arch_critique`（把“被动读代码”变成“反推设计与挑刺”）**：
   - `design_prompt`：要求学习者在**展开代码前**，先自己在脑海或输入框过一遍数据流、模块边界与关键状态。
   - `scaffold_code`：一段结构精良、略具工程深度的核心模块参考实现（约 60–120 行）。
   - `critique_questions`：3 个犀利追问（例如“为什么这里选 A 而不是 B？”“如果并发量翻 10 倍，哪一行会先崩？”“如果上游超时返回脏数据，状态会卡死在哪里？”）。

仅输出合法 JSON 对象：
{
  "practice_labs": [
    {
      "mode": "fill_core",
      "title": "...",
      "language": "python",
      "scenario": "真实工程模拟背景",
      "why_hand_code": "为什么这 20-50 行最值得亲手敲（暴露哪类思维盲区）",
      "scaffold_code": "...",
      "test_code": "...",
      "solution_code": "...",
      "hints": ["提示1", "提示2"],
      "hidden_bugs": [],
      "design_prompt": "",
      "critique_questions": [],
      "twist_challenge": ""
    },
    {
      "mode": "bug_hunt",
      ...
    },
    {
      "mode": "arch_critique",
      ...
    }
  ]
}"""


async def generate_practice_labs_for_module(
    *,
    llm: LLMClient,
    course_title: str,
    module: dict[str, Any],
) -> list[PracticeLab]:
    lecture = str(module.get("lecture_markdown") or "")[:9000]
    concepts = "; ".join(
        f"{c.get('term', '')}({c.get('english_term', '')})"
        for c in (module.get("key_concepts") or [])[:10]
    )
    user_text = (
        f"课程：《{course_title}》\n"
        f"当前小节：{module['title']}\n"
        f"核心概念：{concepts or '见讲义'}\n\n"
        f"### 本节精讲内容\n{lecture}\n\n"
        "请基于本节知识点设计 3 个高质量实战练手任务（fill_core + bug_hunt + arch_critique），"
        "确保 fill_core 与 bug_hunt 的 Python 单元测试零外部依赖且可直接在标准库下运行验证。"
    )
    data = await llm.chat_json(
        system_prompt=PRACTICE_GEN_SYSTEM_PROMPT,
        user_text=user_text,
        stage="lecture",
        temperature=0.25,
        reasoning_effort_override="medium",
        priority="interactive",
    )
    labs = normalize_practice_labs(data.get("practice_labs"))
    if not labs:
        raise ValueError("未能生成有效的实战练手任务，请重试")
    return labs


async def evaluate_practice_submission(
    *,
    llm: LLMClient,
    lab: dict[str, Any],
    user_code: str,
    user_notes: str,
    test_result: dict[str, Any] | None,
) -> dict[str, Any]:
    mode = str(lab.get("mode") or "fill_core")
    if mode == "fill_core":
        focus = (
            "重点评审：① 单元测试是否全部通过；② 是否漏掉了空值/边界值/状态生命周期/异常回滚/锁粒度等“看懂了但一落笔就卡壳”的盲区；"
            "③ 时间/空间复杂度与可读性改进建议。"
        )
    elif mode == "bug_hunt":
        bugs_desc = "\n".join(
            f"- 症状：{b.get('symptom')} | 根因：{b.get('root_cause')} | 修复：{b.get('fix_explanation')}"
            for b in (lab.get("hidden_bugs") or [])
        )
        focus = (
            "重点评审：学习者是否成功定位并根治了全部暗埋的生产级 Bug，而不是打补丁掩盖症状；"
            "若学习者做了破坏性改造，也一并点评。\n"
            f"### 预设暗埋 Bug 清单\n{bugs_desc}"
        )
    else:
        qs = "\n".join(f"- {q}" for q in (lab.get("critique_questions") or []))
        focus = (
            "重点评审：学习者在展开代码前的反推数据流与模块边界是否准确，对架构权衡和 10 倍并发瓶颈的挑刺是否命中要害，"
            "并像资深 Staff Engineer 一样直接解答他提出的疑问。\n"
            f"### 参考挑刺题\n{qs}"
        )

    test_summary = (
        f"executed={test_result.get('executed')}, passed={test_result.get('passed')}\n"
        f"stdout: {test_result.get('stdout', '')[:2000]}\n"
        f"stderr: {test_result.get('stderr', '')[:2000]}"
        if test_result
        else "未执行单元测试"
    )
    user_text = (
        f"### 练手模式：{mode}\n题目：{lab.get('title')}\n场景：{lab.get('scenario')}\n\n"
        f"{focus}\n\n"
        f"### 运行测试结果\n{test_summary}\n\n"
        f"### 学习者提交的代码\n```python\n{user_code[:8000]}\n```\n\n"
        f"### 学习者的思考/诊断/挑刺笔记\n{user_notes[:4000] or '（未填写）'}\n\n"
        "仅输出严格 JSON 对象：\n"
        '{"score": 0到100整数, "passed": true或false, "feedback": "直击要害、温和专业的资深导师中文点评（含盲区提醒与下一步改进）"}'
    )
    data = await llm.chat_json(
        system_prompt="你是资深工程导师，专门通过“有价值的思考阻力”帮助学习者真正内化核心算法与系统设计。",
        user_text=user_text,
        stage="tutor",
        temperature=0.2,
        reasoning_effort_override="low",
        priority="interactive",
        timeout_override=90,
    )
    try:
        score = max(0, min(100, int(round(float(data.get("score", 0))))))
    except (ValueError, TypeError):
        score = 0
    passed = bool(data.get("passed", score >= 70))
    feedback = str(data.get("feedback") or "").strip() or "已完成评审，请结合单元测试结果与参考实现复盘关键盲区。"
    return {"score": score, "passed": passed, "feedback": feedback}
