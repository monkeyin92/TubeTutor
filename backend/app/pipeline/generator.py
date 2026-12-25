"""Feynman-style interactive textbook generator, deterministic cleaner, audit & knowledge-map builder."""

from __future__ import annotations

import json
import logging
import re
from pathlib import Path
from typing import Any

from app.pipeline.exporter import format_timestamp
from app.pipeline.llm import LLMClient, LLMJsonError, parse_llm_json
from app.pipeline.practice import normalize_practice_labs
from app.schemas import AuditOmission, GlossaryEntry, KeyConcept, QuizItem

logger = logging.getLogger(__name__)

_HEADING_RE = re.compile(r"^(#{1,6})\s+(.+?)\s*$")
_RAW_FRAME_IMG_RE = re.compile(r"!\[[^\]]*\]\([^)]*frame_[^)]+\)\s*", re.I)
_INLINE_TS_RE = re.compile(
    r"\s*(?:\[\s*\d{1,2}:\d{2}(?::\d{2})?(?:\s*[–—\-~至]\s*\d{1,2}:\d{2}(?::\d{2})?)?\s*\]"
    r"|\(\s*\d{1,2}:\d{2}(?::\d{2})?\s*[–—\-~至]\s*\d{1,2}:\d{2}(?::\d{2})?\s*\)"
    r"|（\s*\d{1,2}:\d{2}(?::\d{2})?\s*[–—\-~至]\s*\d{1,2}:\d{2}(?::\d{2})?\s*）)"
)
_TT_FIGURE_BLOCK_RE = re.compile(r"```tt-figure\s*\n([\s\S]*?)```", re.I)
_ALLOWED_FIGURE_TYPES = {"stepper", "compare", "flow", "formula-walk", "matrix"}


def format_transcript_for_prompt(segments: list[dict[str, Any]]) -> str:
    lines: list[str] = []
    for seg in segments:
        text = str(seg.get("text", "")).strip()
        if text:
            lines.append(text)
    return "\n".join(lines)


def format_transcript_with_timestamps(segments: list[dict[str, Any]]) -> str:
    """Keep timestamps strictly for AI Tutor / Subtitle reference."""
    lines: list[str] = []
    for seg in segments:
        ts = format_timestamp(float(seg.get("start", 0.0)))
        text = str(seg.get("text", "")).strip()
        if text:
            lines.append(f"[{ts}] {text}")
    return "\n".join(lines)


def _normalize_heading(text: str) -> str:
    s = re.sub(r"\[?\d{1,2}:\d{2}(?::\d{2})?\]?", "", text or "")
    s = re.sub(r"[`*_~#()（）:：,，.。!！?？\s-]+", "", s).lower()
    return s


def _validate_and_normalize_tt_figures(markdown: str) -> str:
    """Validate every ```tt-figure JSON block and normalize or cleanly drop broken ones."""

    def _replace(match: re.Match[str]) -> str:
        raw_body = match.group(1).strip()
        try:
            obj = parse_llm_json(raw_body)
            fig_type = str(obj.get("type") or "").strip().lower()
            if fig_type not in _ALLOWED_FIGURE_TYPES:
                return ""
            return f"```tt-figure\n{json.dumps(obj, ensure_ascii=False, indent=2)}\n```"
        except LLMJsonError:
            logger.warning("Dropping malformed tt-figure block: %s", raw_body[:160])
            return ""

    return _TT_FIGURE_BLOCK_RE.sub(_replace, markdown or "")


def clean_lecture_markdown(markdown: str) -> str:
    """Deterministically enforce V2 invariants: zero raw frame embeds, zero inline timestamps, valid tt-figure."""
    if not markdown:
        return ""
    # Validate tt-figure blocks first
    md = _validate_and_normalize_tt_figures(markdown)

    # Walk line-by-line preserving fenced code blocks intact
    out_lines: list[str] = []
    in_code_fence = False
    for line in md.splitlines():
        if line.lstrip().startswith("```"):
            in_code_fence = not in_code_fence
            out_lines.append(line)
            continue
        if in_code_fence:
            out_lines.append(line)
            continue
        cleaned = _RAW_FRAME_IMG_RE.sub("", line)
        cleaned = _INLINE_TS_RE.sub("", cleaned)
        # Clean stray space right before punctuation caused by stripped timestamp
        cleaned = re.sub(r"\s+([。，；：！？、])", r"\1", cleaned)
        out_lines.append(cleaned)

    result = "\n".join(out_lines)
    # Collapse excessive blank lines
    result = re.sub(r"\n{3,}", "\n\n", result).strip()
    return result


def insert_generated_illustrations(
    markdown: str,
    illustrations: list[dict[str, Any]],
) -> str:
    """Insert locally saved AI-generated conceptual illustrations right under matching headings."""
    if not illustrations:
        return markdown
    lines = (markdown or "").splitlines()
    for illus in illustrations:
        url = str(illus.get("url") or "").strip()
        if not url.startswith("/api/"):
            continue
        caption = str(illus.get("caption") or illus.get("title") or "概念示意图").strip()
        target_norm = _normalize_heading(str(illus.get("insert_after_heading") or ""))
        img_md = f"\n![{caption}]({url})\n"
        inserted = False
        if target_norm:
            in_code = False
            for idx, line in enumerate(lines):
                if line.lstrip().startswith("```"):
                    in_code = not in_code
                    continue
                if in_code:
                    continue
                m = _HEADING_RE.match(line)
                if m:
                    h_norm = _normalize_heading(m.group(2))
                    if target_norm in h_norm or h_norm in target_norm:
                        lines.insert(idx + 1, img_md)
                        inserted = True
                        break
        if not inserted:
            lines.append(img_md)
    return "\n".join(lines).strip()


def _build_audit_callout(omission: AuditOmission) -> str:
    cat = (omission.category or "深度补充").strip()
    header = f"> [!AUDIT] 深度补充 · {cat}"
    body_text = _INLINE_TS_RE.sub("", (omission.supplement_markdown or omission.description or "").strip())
    body_lines = body_text.splitlines()
    if not body_lines:
        return ""
    quoted = [header]
    for line in body_lines:
        quoted.append(f"> {line}" if line.strip() else ">")
    return "\n".join(quoted)


def merge_audit_supplements(pass1_markdown: str, omissions: list[AuditOmission]) -> str:
    """Deterministically insert Pass 2 supplements under matched headings without rewriting Pass 1."""
    if not omissions:
        return clean_lecture_markdown(pass1_markdown)

    lines = (pass1_markdown or "").rstrip().splitlines()
    heading_positions: list[tuple[int, int, str]] = []
    in_code_fence = False
    for idx, line in enumerate(lines):
        if line.lstrip().startswith("```"):
            in_code_fence = not in_code_fence
            continue
        if in_code_fence:
            continue
        m = _HEADING_RE.match(line)
        if m:
            heading_positions.append((idx, len(m.group(1)), _normalize_heading(m.group(2))))

    insert_after_section: dict[int, list[str]] = {}
    unmatched_blocks: list[str] = []

    for om in omissions:
        callout = _build_audit_callout(om)
        if not callout:
            continue
        target_norm = _normalize_heading(om.target_heading)
        matched_pos: int | None = None
        if target_norm:
            for pos_i, (line_idx, level, norm_title) in enumerate(heading_positions):
                if target_norm == norm_title or target_norm in norm_title or norm_title in target_norm:
                    end_idx = len(lines) - 1
                    for next_line_idx, next_level, _ in heading_positions[pos_i + 1 :]:
                        if next_level <= level:
                            end_idx = next_line_idx - 1
                            break
                    matched_pos = end_idx
                    break
        if matched_pos is not None:
            insert_after_section.setdefault(matched_pos, []).append(callout)
        else:
            unmatched_blocks.append(callout)

    out_lines: list[str] = []
    for idx, line in enumerate(lines):
        out_lines.append(line)
        if idx in insert_after_section:
            for block in insert_after_section[idx]:
                out_lines.append("")
                out_lines.append(block)
            out_lines.append("")

    if unmatched_blocks:
        out_lines.extend(["", "## 补充要点与进阶细节", ""])
        for block in unmatched_blocks:
            out_lines.append(block)
            out_lines.append("")

    return clean_lecture_markdown("\n".join(out_lines))


PASS1_SYSTEM_PROMPT = """你是一位享誉全球的中文互动教材总编（融合 Brilliant.org 的直观交互、Distill.pub 的通透图解与费曼学习法的精髓）。
你的任务是：**先彻底吃透原始字幕与参考幻灯片画面中的全部硬核知识，再用你自己的语言，像教一位聪明好奇的初中生一样，通俗、生动、由浅入深地重新讲授一遍——同时保留 100% 的技术深度、公式、代码、数字、案例与边界条件！**

### 绝对铁律
1. **彻底消除翻译腔！** 严禁出现「讲者说」「主讲人提到」「视频中」「幻灯片显示」「接下来他介绍」「如图可见」等转述措辞。请直接以**资深老师面对面授课**的第一视角展开讲解。
2. **严禁插入原视频截图！** 所有附带的图片仅是你“备课看黑板”的输入材料；主持人站台等无关画面直接忽略。严禁在输出中写 `![...](frame_xxx.jpg)`。
3. **严禁出现任何时间标记！** 不要在标题或正文中写 `[06:32–06:42]`、`[01:38]` 或 `(03:20)`。
4. **通俗 ≠ 肤浅！** 每个核心概念按「生活直觉 / 打比方 → 正式严谨定义 → 拆解底层机制与数学/代码 → 真实案例与数字对比 → 常见误区与踩坑」节奏讲透，所有专业术语首次出现保留 `中文（English）`。
5. **善用 4 类语义教学卡片**（使用如下精确语法）：
   - `> [!INTUITION] 生活直觉`（用日常比喻一秒讲懂）
   - `> [!DEFINITION] 核心定义`（准确、严谨、可复习的技术定义）
   - `> [!EXAMPLE] 实例推演`（带具体数值、场景或输入输出的走查）
   - `> [!PITFALL] 易错避坑`（反例、前提条件、边界风险与工程踩坑）
6. **必须设计 2～4 个高清中文交互式图解 / 分步动画（` ```tt-figure ` 代码块，内容为严格合法 JSON）**：
   至少包含 **1 个 `stepper`（分步动画演示）**！可用类型如下（字段名务必严格一致）：
   - **分步动画 `stepper`**：
     ```tt-figure
     {"type":"stepper","title":"中文图题","subtitle":"一句话说明演示什么","steps":[{"label":"短名","title":"本步发生了什么","detail":"通俗解释+关键数据变化","highlight":"核心状态变化"}]}
     ```
   - **双栏/多栏对比 `compare`**：
     ```tt-figure
     {"type":"compare","title":"中文图题","columns":[{"name":"方案A","badge":"核心标签","accent":"blue","points":["特点1","特点2"],"example":"生活例子"},{"name":"方案B","badge":"核心标签","accent":"green","points":["特点1","特点2"],"example":"生活例子"}]}
     ```
     （`accent` 可选 `blue` / `green` / `amber` / `purple`）
   - **高清竖向流程图 `flow`**：
     ```tt-figure
     {"type":"flow","title":"中文图题","subtitle":"说明","nodes":[{"id":"n1","title":"节点中文名","detail":"一句话解释","tag":"阶段1"}],"edges":[{"from":"n1","to":"n2","label":"流向说明"}]}
     ```
   - **公式逐符号直觉拆解 `formula-walk`**：
     ```tt-figure
     {"type":"formula-walk","title":"公式拆解标题","latex":"\\\\text{Attention}(Q,K,V)=\\\\text{softmax}\\\\left(\\\\frac{QK^T}{\\\\sqrt{d_k}}\\\\right)V","intuition":"用一句话白话解释这个公式到底在算什么","parts":[{"symbol":"Q","name":"查询向量","meaning":"你现在最想找什么信息"}]}
     ```
   - **多维对比表 `matrix`**：
     ```tt-figure
     {"type":"matrix","title":"中文图题","headers":["维度","方案A","方案B"],"rows":[["适用场景","...","..."]]}
     ```
   - **Mermaid 规则**：优先使用上面的 `tt-figure`！若确实用 Mermaid，只允许 ≤5 个节点的竖向 `flowchart TD`，禁止横向 `LR`。
7. **公式与代码**：独立公式用 `$$...$$`，行内公式用 `$...$`；关键代码/伪代码还原为带语言标记的 Markdown 代码块并解释核心逻辑。
8. **仅输出合法 JSON 对象**，不要包含 JSON 外的任何文字；JSON 字符串中的 LaTeX 反斜杠务必双写（例如 `\\\\frac`、`\\\\alpha`）。

JSON Schema:
{
  "title": "吸引人且准确的中文课程小节标题",
  "tldr_hook": "1～2 句引发好奇心的开场白（好老师开课抛出的核心问题）",
  "learning_objectives": ["学完本节能讲清楚什么 1", "能区分/推导什么 2", "能解决什么实际问题 3"],
  "estimated_minutes": 6,
  "lecture_markdown": "纯净、通俗、硬核、图解丰富的中文教学正文（绝无原视频截图、绝无时间标记、绝无翻译腔）",
  "illustrations": [
    {
      "title": "必需的概念配图中文标题",
      "caption": "中文图注",
      "prompt": "clean editorial textbook diagram illustration without any text depicting ...",
      "insert_after_heading": "匹配的正文二级标题"
    }
  ],
  "practice_labs": [
    {
      "mode": "fill_core",
      "title": "围绕本节核心 20-50 行逻辑的填空实战",
      "language": "python",
      "scenario": "真实工程模拟背景",
      "why_hand_code": "为何必须亲手写这 20-50 行（暴露空值/边界/状态转移/锁粒度盲区）",
      "scaffold_code": "完整舞台与模拟数据，仅把核心 1-2 个函数体留空 # TODO",
      "test_code": "纯标准库 assert 单元测试，结尾 print('ALL_TESTS_PASSED')",
      "solution_code": "参考实现",
      "hints": ["提示1", "提示2"],
      "hidden_bugs": [],
      "design_prompt": "",
      "critique_questions": [],
      "twist_challenge": ""
    },
    {
      "mode": "bug_hunt",
      "title": "隐蔽生产 Bug 狩猎与破坏性改造",
      "language": "python",
      "scenario": "看似能跑通但暗埋 2 个真实生产 Bug 的示例（代码注释中严禁提示 Bug 位置！）",
      "why_hand_code": "亲手 Debug 一次建立的心理模型远超抄代码五遍",
      "scaffold_code": "...",
      "test_code": "能触发这两个 Bug 失败的 assert 测试",
      "solution_code": "...",
      "hints": [],
      "hidden_bugs": [
        {"symptom": "外在症状", "root_cause": "根本原因", "fix_explanation": "修复方式"}
      ],
      "design_prompt": "",
      "critique_questions": [],
      "twist_challenge": "再加一个小需求或换一个边界条件做破坏性改造"
    },
    {
      "mode": "arch_critique",
      "title": "反推设计与挑刺（先合上代码构思）",
      "language": "python",
      "scenario": "工程模拟模块",
      "why_hand_code": "把被动读大段代码变为架构权衡训练",
      "scaffold_code": "较完整的参考实现（60-120行）",
      "test_code": "",
      "solution_code": "",
      "hints": [],
      "hidden_bugs": [],
      "design_prompt": "展开代码前先思考：数据怎么流转、模块边界怎么划、异常怎么回滚？",
      "critique_questions": ["为什么这里选 A 而不选 B？", "并发量翻十倍时哪一行会先崩？", "上游返回脏数据时哪里最脆弱？"],
      "twist_challenge": ""
    }
  ],
  "key_concepts": [
    {"term": "中文术语", "english_term": "English Term", "definition": "清晰可复习的简洁定义"}
  ],
  "quizzes": [
    {
      "type": "mcq",
      "question": "考察真正理解而非死记的选择题",
      "options": ["A. ...", "B. ...", "C. ...", "D. ..."],
      "answer": "B",
      "explanation": "通俗透彻的解析"
    },
    {
      "type": "short_answer",
      "question": "要求用自己话说透原理或进行权衡分析的简答题",
      "options": [],
      "answer": "完整参考答案与核心要点",
      "explanation": "采分点说明"
    }
  ]
}"""


async def generate_module_pass1(
    *,
    llm: LLMClient,
    course_title: str,
    module: dict[str, Any],
    frames_dir: Path,
) -> dict[str, Any]:
    bound_frames = module.get("bound_frames") or []
    image_items: list[tuple[str, Path]] = []
    for f in bound_frames:
        fn = str(f["filename"])
        p = frames_dir / fn
        if p.is_file():
            image_items.append((f"备课参考画面（严禁嵌入正文）: {fn}", p))

    transcript_text = format_transcript_for_prompt(module.get("segments") or [])
    user_text = (
        f"课程主题：{course_title}\n"
        f"当前小节：第 {int(module['module_index']) + 1} 节「{module['title']}」\n\n"
        f"### 备课素材：本节完整英文原稿（仅用于你学习消化，严禁逐句翻译或保留时间戳）\n"
        f"{transcript_text}\n\n"
        "请你结合上述原稿与附带的备课参考画面（忽略主持人镜头，重点吸收PPT/代码/图表/公式），"
        "按照费曼式直观教学法重新创作本节互动精讲 JSON 对象。"
        "务必包含至少 2 个中文 `tt-figure` 图解/分步动画（至少 1 个 `stepper`）、至少 1 条概念配图 `illustrations` 描述（必需，用于生图模型自动绘制插画）、以及 3 个遵循「AI 搭舞台、核心 20-50 行亲手练」原则的 `practice_labs`（fill_core / bug_hunt / arch_critique 各 1 个）。保持零原视频截图、零时间标记、零翻译腔。"
    )

    data = await llm.chat_json(
        system_prompt=PASS1_SYSTEM_PROMPT,
        user_text=user_text,
        image_items=image_items,
        stage="lecture",
        temperature=0.25,
    )

    title = _INLINE_TS_RE.sub("", str(data.get("title") or module["title"]).strip()).strip()
    tldr_hook = _INLINE_TS_RE.sub("", str(data.get("tldr_hook") or "").strip()).strip()
    learning_objectives = [
        _INLINE_TS_RE.sub("", str(x).strip()).strip()
        for x in (data.get("learning_objectives") or [])
        if str(x).strip()
    ][:4]
    try:
        estimated_minutes = max(2, min(45, int(data.get("estimated_minutes") or 6)))
    except (ValueError, TypeError):
        estimated_minutes = 6

    lecture_md = clean_lecture_markdown(str(data.get("lecture_markdown") or "").strip())
    if not lecture_md:
        raise ValueError("Pass 1 生成的 lecture_markdown 为空")

    key_concepts: list[KeyConcept] = []
    for raw_c in data.get("key_concepts") or []:
        if not isinstance(raw_c, dict) or not str(raw_c.get("term", "")).strip():
            continue
        key_concepts.append(
            KeyConcept(
                term=str(raw_c.get("term", "")).strip(),
                english_term=str(raw_c.get("english_term", "")).strip(),
                definition=str(raw_c.get("definition", "")).strip(),
                timestamp=None,
            )
        )

    quizzes: list[QuizItem] = []
    for raw_q in data.get("quizzes") or []:
        if not isinstance(raw_q, dict) or not str(raw_q.get("question", "")).strip():
            continue
        q_type = "short_answer" if str(raw_q.get("type", "")).lower() in ("short_answer", "short", "essay") else "mcq"
        options = [str(o).strip() for o in (raw_q.get("options") or []) if str(o).strip()]
        if q_type == "mcq" and len(options) < 2:
            q_type = "short_answer"
        quizzes.append(
            QuizItem(
                type=q_type,
                question=str(raw_q.get("question", "")).strip(),
                options=options if q_type == "mcq" else [],
                answer=str(raw_q.get("answer", "")).strip(),
                explanation=str(raw_q.get("explanation", "")).strip(),
            )
        )

    illustrations = [
        item for item in (data.get("illustrations") or [])
        if isinstance(item, dict) and str(item.get("prompt") or "").strip()
    ][:2]
    practice_labs = normalize_practice_labs(data.get("practice_labs"))

    return {
        "title": title,
        "tldr_hook": tldr_hook,
        "learning_objectives": learning_objectives,
        "estimated_minutes": estimated_minutes,
        "pass1_markdown": lecture_md,
        "illustrations": illustrations,
        "practice_labs": practice_labs,
        "key_concepts": key_concepts,
        "quizzes": quizzes,
    }


PASS2_SYSTEM_PROMPT = """你是一位严谨的课程知识点防漏审计专家。请比对【原始英文素材】与【Pass 1 互动精讲稿】，找出实质性知识点遗漏。

重点检查：
1. 被漏掉的专有名词、论文/算法/工具名；
2. 被省略的推导关键步、前提条件、边界假设或数学细节；
3. 被忽略的数值指标、定量对比、反例或工程避坑经验。

### 严格约束
- **不要重写原讲义！** 只输出需要补齐的结构化遗漏项。
- **严禁翻译腔与时间戳！** 补充段落必须同样采用直接面向读者的通俗教学口吻，不写「讲者说」「主讲人提到」「视频中」，不写 `[MM:SS]`。
- 若关键知识已完整覆盖，返回 `"status": "passed"` 且 `"omissions": []`。

仅输出严格 JSON 对象（LaTeX 反斜杠双写）：
{
  "status": "passed" 或 "supplemented",
  "summary": "一句话审计结论",
  "omissions": [
    {
      "category": "核心术语 / 前提条件 / 数据对比 / 推导细节 / 避坑经验",
      "timestamp": "",
      "target_heading": "最匹配插入的现有小节标题",
      "description": "简要说明漏掉了什么关键点",
      "supplement_markdown": "直接可插入的通俗中文补充段落（保留双语术语与公式，无时间标记、无翻译腔）"
    }
  ]
}"""


async def audit_module_pass2(
    *,
    llm: LLMClient,
    module: dict[str, Any],
    pass1_markdown: str,
) -> dict[str, Any]:
    transcript_text = format_transcript_for_prompt(module.get("segments") or [])
    user_text = (
        f"### 原始英文素材\n{transcript_text}\n\n"
        f"### Pass 1 中文互动精讲稿\n{pass1_markdown}\n\n"
        "请逐条核对并输出 JSON 审计报告（supplement_markdown 中禁止出现时间戳与翻译腔）。"
    )
    data = await llm.chat_json(
        system_prompt=PASS2_SYSTEM_PROMPT,
        user_text=user_text,
        stage="audit",
        temperature=0.1,
    )
    omissions: list[AuditOmission] = []
    for raw_o in data.get("omissions") or []:
        if not isinstance(raw_o, dict):
            continue
        supp = _INLINE_TS_RE.sub("", str(raw_o.get("supplement_markdown", "")).strip()).strip()
        desc = _INLINE_TS_RE.sub("", str(raw_o.get("description", "")).strip()).strip()
        if not supp and not desc:
            continue
        omissions.append(
            AuditOmission(
                category=str(raw_o.get("category", "深度补充")).strip(),
                timestamp="",
                target_heading=str(raw_o.get("target_heading", "")).strip(),
                description=desc,
                supplement_markdown=supp or desc,
            )
        )
    status = "supplemented" if omissions else "passed"
    summary = str(data.get("summary") or "").strip() or (
        f"已补齐 {len(omissions)} 处关键知识点细节" if omissions else "已核对完毕，核心知识点完整无遗漏"
    )
    merged_md = merge_audit_supplements(pass1_markdown, omissions)
    return {
        "audit_status": status,
        "audit_summary": summary,
        "audit_omissions": omissions,
        "lecture_markdown": merged_md,
    }


PASS3_SYSTEM_PROMPT = """你是一位课程总编。请基于一门课程各小节的标题与核心概念，输出：
1. **全局课程导读 Markdown**（不要放 Mermaid！我们会在页面顶部单独用交互式知识地图渲染！导读用通俗迷人的语言讲清核心问题、先修知识、学习路线与学完收获）；
2. **结构化交互知识地图 `knowledge_map`**（分成 2～4 个学习阶段，每个节点关联对应 `module_index`）；
3. **去重后的全局双语术语词典 `glossary`**。

仅输出严格 JSON 对象：
{
  "overview_markdown": "纯净清晰的课程导读 Markdown（严禁时间标记、严禁 Mermaid、严禁翻译腔）",
  "knowledge_map": {
    "title": "全课知识脉络",
    "groups": [
      {
        "name": "阶段 1：建立直觉",
        "nodes": [
          {"title": "节点短标题", "summary": "一句话通俗说清它解决什么问题", "module_index": 0}
        ]
      }
    ]
  },
  "glossary": [
    {
      "term": "中文术语",
      "english_term": "English Term",
      "definition": "通俗精准的定义",
      "module_ids": [0, 2]
    }
  ]
}"""


async def generate_course_pass3(
    *,
    llm: LLMClient,
    course: dict[str, Any],
    modules: list[dict[str, Any]],
) -> dict[str, Any]:
    outline_lines: list[str] = []
    for mod in modules:
        idx = int(mod["module_index"])
        concepts = mod.get("key_concepts") or []
        c_str = "; ".join(
            f"{c.get('term', '')}({c.get('english_term', '')}): {c.get('definition', '')}"
            for c in concepts[:12]
        )
        outline_lines.append(f"- [module_index={idx}] {mod['title']}\n  核心概念：{c_str or '无'}")

    user_text = (
        f"课程标题：{course['title']}\n"
        f"共 {len(modules)} 个学习小节\n\n"
        "### 各小节结构与概念汇总\n"
        + "\n".join(outline_lines)
        + "\n\n请生成全局课程导读、结构化交互知识地图与术语词典 JSON。"
    )
    data = await llm.chat_json(
        system_prompt=PASS3_SYSTEM_PROMPT,
        user_text=user_text,
        stage="audit",
        temperature=0.25,
    )
    overview_md = clean_lecture_markdown(str(data.get("overview_markdown") or "").strip())
    raw_kmap = data.get("knowledge_map") or {}
    valid_ids = {int(m["module_index"]) for m in modules}
    groups = []
    if isinstance(raw_kmap, dict):
        for g in raw_kmap.get("groups") or []:
            if not isinstance(g, dict):
                continue
            nodes = []
            for n in g.get("nodes") or []:
                if not isinstance(n, dict) or not str(n.get("title") or "").strip():
                    continue
                try:
                    mi = int(n.get("module_index", 0))
                except (ValueError, TypeError):
                    mi = 0
                if mi not in valid_ids and modules:
                    mi = int(modules[0]["module_index"])
                nodes.append(
                    {
                        "title": str(n["title"]).strip(),
                        "summary": str(n.get("summary") or "").strip(),
                        "module_index": mi,
                    }
                )
            if nodes:
                groups.append({"name": str(g.get("name") or "学习阶段").strip(), "nodes": nodes})
    knowledge_map = {"title": str(raw_kmap.get("title") or "全课知识脉络").strip(), "groups": groups} if groups else {}

    glossary: list[GlossaryEntry] = []
    seen_keys: set[str] = set()
    for raw_g in data.get("glossary") or []:
        if not isinstance(raw_g, dict):
            continue
        term = str(raw_g.get("term", "")).strip()
        if not term:
            continue
        key = term.lower()
        if key in seen_keys:
            continue
        seen_keys.add(key)
        mod_ids = [
            int(x)
            for x in (raw_g.get("module_ids") or [])
            if isinstance(x, (int, str)) and str(x).isdigit() and int(x) in valid_ids
        ]
        glossary.append(
            GlossaryEntry(
                term=term,
                english_term=str(raw_g.get("english_term", "")).strip(),
                definition=str(raw_g.get("definition", "")).strip(),
                module_ids=sorted(set(mod_ids)),
            )
        )
    return {
        "overview_markdown": overview_md,
        "knowledge_map": knowledge_map,
        "glossary": glossary,
    }


async def translate_module_segments(
    *,
    llm: LLMClient,
    segments: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    if not segments:
        return []
    updated = [dict(s) for s in segments]
    batch_size = 40
    for start_i in range(0, len(updated), batch_size):
        batch = updated[start_i : start_i + batch_size]
        payload = [
            {"id": start_i + offset, "text": str(seg.get("text", "")).strip()}
            for offset, seg in enumerate(batch)
        ]
        user_text = (
            "请将以下带 id 的英文字幕逐条翻译为自然、准确的简体中文。\n"
            '仅输出 JSON 对象：{"translations": [{"id": 0, "zh": "..."}, ...]}。\n\n'
            + "\n".join(f"[{item['id']}] {item['text']}" for item in payload)
        )
        data = await llm.chat_json(
            system_prompt="你是资深科技与学术字幕翻译专家，逐句忠实翻译，不合并、不跳过任何 id。",
            user_text=user_text,
            stage="audit",
            temperature=0.1,
        )
        trans_map: dict[int, str] = {}
        for row in data.get("translations") or []:
            if isinstance(row, dict) and "id" in row:
                try:
                    trans_map[int(row["id"])] = str(row.get("zh", "")).strip()
                except (ValueError, TypeError):
                    continue
        for offset in range(len(batch)):
            gid = start_i + offset
            if gid in trans_map and trans_map[gid]:
                updated[gid]["zh"] = trans_map[gid]
    return updated


async def grade_short_answer(
    *,
    llm: LLMClient,
    question: str,
    reference_answer: str,
    explanation: str,
    user_answer: str,
    lecture_excerpt: str,
) -> dict[str, Any]:
    user_text = (
        f"### 题目\n{question}\n\n"
        f"### 参考答案\n{reference_answer}\n\n"
        f"### 采分点解析\n{explanation}\n\n"
        f"### 讲义相关摘录\n{lecture_excerpt[:3000]}\n\n"
        f"### 学生作答\n{user_answer}\n\n"
        "请给出客观温和的批改，仅输出 JSON 对象：\n"
        "{\n"
        '  "score": 0到100的整数,\n'
        '  "is_correct": true或false（>=70分视为通过）,\n'
        '  "feedback": "具体的优点、漏掉的关键点及通俗改进建议"\n'
        "}"
    )
    data = await llm.chat_json(
        system_prompt="你是耐心且严谨的课程助教，根据采分点客观批改简答题。",
        user_text=user_text,
        stage="tutor",
        temperature=0.15,
    )
    raw_score = data.get("score", 0)
    try:
        score = max(0, min(100, int(round(float(raw_score)))))
    except (ValueError, TypeError):
        score = 0
    is_correct = bool(data.get("is_correct", score >= 70))
    feedback = str(data.get("feedback", "")).strip() or "已完成批改，请对照参考答案复盘关键要点。"
    return {"score": score, "is_correct": is_correct, "feedback": feedback}
