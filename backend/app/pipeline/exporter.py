"""Export a completed course into an Obsidian/Typora-friendly Markdown ZIP archive."""

from __future__ import annotations

import io
import re
import zipfile
from pathlib import Path
from typing import Any

import json

_SAFE_NAME_RE = re.compile(r'[\\/:*?"<>|\x00-\x1f]+')
_IMAGE_REF_RE = re.compile(r"!\[([^\]]*)\]\(([^)]+)\)")
_TT_FIG_RE = re.compile(r"```tt-figure\s*\n([\s\S]*?)```", re.I)


def _tt_figure_to_markdown(match: re.Match[str]) -> str:
    """Convert declarative tt-figure JSON blocks to clean readable Markdown for ZIP export."""
    try:
        fig = json.loads(match.group(1).strip())
    except Exception:
        return ""
    ftype = str(fig.get("type") or "").lower()
    title = str(fig.get("title") or "图解说明").strip()
    out = [f"\n### 图解：{title}"]
    if fig.get("subtitle"):
        out.append(f"*{fig['subtitle']}*")
    if ftype == "stepper":
        for i, st in enumerate(fig.get("steps") or [], start=1):
            hl = f"（关键变化：{st['highlight']}）" if st.get("highlight") else ""
            out.append(f"{i}. **{st.get('title') or st.get('label') or f'步骤 {i}'}**{hl}：{st.get('detail', '')}")
    elif ftype == "compare":
        for col in fig.get("columns") or []:
            badge = f" · {col['badge']}" if col.get("badge") else ""
            out.append(f"\n**{col.get('name', '')}{badge}**")
            for p in col.get("points") or []:
                out.append(f"- {p}")
            if col.get("example"):
                out.append(f"> 示例：{col['example']}")
    elif ftype == "flow":
        for i, node in enumerate(fig.get("nodes") or [], start=1):
            tag = f"[{node['tag']}] " if node.get("tag") else ""
            out.append(f"{i}. {tag}**{node.get('title', '')}**：{node.get('detail', '')}")
    elif ftype == "formula-walk":
        if fig.get("latex"):
            out.append(f"\n$$\n{fig['latex']}\n$$")
        if fig.get("intuition"):
            out.append(f"\n> 直觉：{fig['intuition']}")
        for part in fig.get("parts") or []:
            out.append(f"- `${part.get('symbol', '')}`（{part.get('name', '')}）：{part.get('meaning', '')}")
    elif ftype == "matrix":
        headers = fig.get("headers") or []
        if headers:
            out.append("\n| " + " | ".join(str(h) for h in headers) + " |")
            out.append("| " + " | ".join("---" for _ in headers) + " |")
            for row in fig.get("rows") or []:
                out.append("| " + " | ".join(str(c).replace("|", "\\|") for c in row) + " |")
    return "\n".join(out) + "\n"


def format_timestamp(seconds: float) -> str:
    total = max(0, int(round(seconds)))
    hours, rem = divmod(total, 3600)
    minutes, secs = divmod(rem, 60)
    if hours > 0:
        return f"{hours:02d}:{minutes:02d}:{secs:02d}"
    return f"{minutes:02d}:{secs:02d}"


def _safe_filename(text: str, max_len: int = 48) -> str:
    cleaned = _SAFE_NAME_RE.sub("_", (text or "").strip()).strip(". ")
    cleaned = re.sub(r"\s+", "-", cleaned)
    return (cleaned or "module")[:max_len]


def _rewrite_images_to_dir(markdown: str, valid_filenames: set[str], target_prefix: str = "images/") -> str:
    def _replace(match: re.Match[str]) -> str:
        alt = match.group(1)
        src = match.group(2).strip()
        if src.startswith(("http://", "https://", "data:", target_prefix)):
            return match.group(0)
        basename = Path(src).name
        if basename in valid_filenames:
            return f"![{alt}]({target_prefix}{basename})"
        return match.group(0)

    return _IMAGE_REF_RE.sub(_replace, markdown or "")


def _render_module_markdown(
    mod: dict[str, Any],
    *,
    valid_images: set[str],
    include_header_meta: bool = True,
) -> str:
    lines: list[str] = []
    idx_num = int(mod.get("module_index", 0)) + 1
    ts_range = f"{format_timestamp(float(mod['start_sec']))} – {format_timestamp(float(mod['end_sec']))}"
    lines.append(f"# {idx_num:02d}. {mod['title']}")
    if include_header_meta:
        meta_bits = [f"时间范围：`{ts_range}`"]
        if mod.get("chapter_title"):
            meta_bits.append(f"所属章节：{mod['chapter_title']}")
        audit_status = mod.get("audit_status", "")
        if audit_status == "passed":
            meta_bits.append("防漏审计：已校验无遗漏")
        elif audit_status == "supplemented":
            meta_bits.append(f"防漏审计：已补全 {len(mod.get('audit_omissions', []))} 处细节")
        lines.append("\n> " + " | ".join(meta_bits))
    lines.append("")

    lecture = _TT_FIG_RE.sub(_tt_figure_to_markdown, mod.get("lecture_markdown", ""))
    lecture = _rewrite_images_to_dir(lecture, valid_images)
    lines.append(lecture.strip() or "*（本节尚未生成讲义内容）*")
    lines.append("")

    concepts = mod.get("key_concepts") or []
    if concepts:
        lines.append("## 核心概念速查")
        lines.append("")
        for c in concepts:
            en = f"（{c['english_term']}）" if c.get("english_term") else ""
            ts = f" `[{c['timestamp']}]`" if c.get("timestamp") else ""
            lines.append(f"- **{c['term']}{en}**{ts}：{c['definition']}")
        lines.append("")

    quizzes = mod.get("quizzes") or []
    if quizzes:
        lines.append("## 随堂测验与解析")
        lines.append("")
        for q_idx, q in enumerate(quizzes, start=1):
            q_type = "选择题" if q.get("type") == "mcq" else "简答题"
            lines.append(f"### 第 {q_idx} 题（{q_type}）")
            lines.append("")
            lines.append(q.get("question", ""))
            lines.append("")
            for opt in q.get("options") or []:
                lines.append(f"- {opt}")
            if q.get("options"):
                lines.append("")
            lines.append(f"> **参考答案**：{q.get('answer', '')}")
            if q.get("explanation"):
                lines.append(f"> \n> **解析**：{q['explanation']}")
            lines.append("")

    return "\n".join(lines).rstrip() + "\n"


def build_course_zip_bytes(
    course: dict[str, Any],
    modules: list[dict[str, Any]],
    course_dir: Path,
) -> tuple[bytes, str]:
    """Return (zip_bytes, download_filename)."""
    frames_dir = course_dir / "frames"
    gen_assets_dir = course_dir / "generated_images"
    valid_images: dict[str, Path] = {}
    if gen_assets_dir.is_dir():
        for p in gen_assets_dir.iterdir():
            if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp"):
                valid_images[p.name] = p
    if frames_dir.is_dir():
        for p in frames_dir.iterdir():
            if p.is_file() and p.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp") and p.name not in valid_images:
                valid_images[p.name] = p

    course_slug = _safe_filename(course.get("title") or course.get("id", "course"), max_len=48)
    zip_filename = f"TubeTutor-{course_slug}.zip"

    # 00 - Course overview & glossary
    overview_lines = [
        f"# {course['title']}",
        "",
        f"- **原始链接**：{course['youtube_url']}",
        f"- **频道**：{course.get('channel') or '未知'}",
        f"- **总时长**：{format_timestamp(float(course.get('duration_sec', 0)))}",
        f"- **小节数**：{len(modules)}",
        "",
        "## 课程导读",
        "",
        (course.get("overview_markdown") or "暂无课程导读。").strip(),
        "",
    ]
    glossary = course.get("glossary") or []
    if glossary:
        overview_lines.extend(["## 全局术语词典", "", "| 术语 | 英文 | 定义 | 相关小节 |", "| --- | --- | --- | --- |"])
        for entry in glossary:
            mod_refs = ", ".join(f"第 {int(m) + 1} 节" for m in entry.get("module_ids", []))
            definition = str(entry.get("definition", "")).replace("|", "\\|").replace("\n", " ")
            overview_lines.append(
                f"| {entry.get('term', '')} | {entry.get('english_term', '')} | {definition} | {mod_refs} |"
            )
        overview_lines.append("")

    overview_lines.extend(["## 目录导航", ""])
    module_files: list[tuple[str, str]] = []
    for mod in modules:
        idx_num = int(mod.get("module_index", 0)) + 1
        fname = f"{idx_num:02d}-{_safe_filename(mod['title'], 36)}.md"
        ts_range = f"{format_timestamp(float(mod['start_sec']))}–{format_timestamp(float(mod['end_sec']))}"
        overview_lines.append(f"- [{idx_num:02d}. {mod['title']}](./{fname})（{ts_range}）")
        module_files.append((fname, _render_module_markdown(mod, valid_images=set(valid_images.keys()))))

    overview_md = "\n".join(overview_lines).rstrip() + "\n"

    full_course_parts = [overview_md, "---\n"]
    for _, mod_md in module_files:
        full_course_parts.append(mod_md)
        full_course_parts.append("---\n")
    full_course_md = "\n".join(full_course_parts)

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, mode="w", compression=zipfile.ZIP_DEFLATED) as zf:
        zf.writestr("00-课程导读与术语表.md", overview_md.encode("utf-8"))
        for fname, content in module_files:
            zf.writestr(fname, content.encode("utf-8"))
        zf.writestr("FULL_COURSE.md", full_course_md.encode("utf-8"))
        for img_name, img_path in sorted(valid_images.items()):
            if img_path.is_file():
                zf.write(img_path, arcname=f"images/{img_name}")

    return buf.getvalue(), zip_filename
