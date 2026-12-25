"""Tests for cross-provider JSON/LaTeX repair, deterministic audit merge, and TTS segmentation."""

from __future__ import annotations

from app.pipeline.generator import merge_audit_supplements
from app.pipeline.llm import parse_llm_json
from app.pipeline.tts import markdown_to_speech_segments
from app.pipeline.extractor import parse_json3_subtitles, parse_vtt_or_srt, parse_youtube_id
from app.schemas import AuditOmission


def test_parse_youtube_id_variants() -> None:
    assert parse_youtube_id("https://www.youtube.com/watch?v=dQw4w9WgXcQ&t=42s") == "dQw4w9WgXcQ"
    assert parse_youtube_id("https://youtu.be/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert parse_youtube_id("https://www.youtube.com/shorts/dQw4w9WgXcQ") == "dQw4w9WgXcQ"
    assert parse_youtube_id("https://www.youtube.com/live/dQw4w9WgXcQ?feature=share") == "dQw4w9WgXcQ"
    assert parse_youtube_id("https://example.com/not-youtube") is None


def test_parse_llm_json_strips_think_and_repairs_latex() -> None:
    raw = (
        "<think>Thinking about attention formula...</think>\n"
        "```json\n"
        '{"title": "注意力机制", "lecture_markdown": "公式为 $\\frac{QK^T}{\\sqrt{d_k}}$ 且 $\\alpha_i + \\beta_i = 1$。\\n第二行。",}\n'
        "```"
    )
    parsed = parse_llm_json(raw)
    assert parsed["title"] == "注意力机制"
    assert r"\frac{QK^T}{\sqrt{d_k}}" in parsed["lecture_markdown"]
    assert r"\alpha_i" in parsed["lecture_markdown"]
    assert r"\beta_i" in parsed["lecture_markdown"]
    assert "\n第二行。" in parsed["lecture_markdown"]


def test_merge_audit_supplements_preserves_pass1_and_inserts_precisely() -> None:
    pass1 = (
        "## 1. 缩放点积 [01:10]\n\n"
        "这里解释缩放点积为何需要除以根号 dk。\n\n"
        "## 2. 多头投影 [03:20]\n\n"
        "多头注意力把特征投影到多个子空间。"
    )
    omissions = [
        AuditOmission(
            category="前提条件",
            timestamp="01:45",
            target_heading="1. 缩放点积",
            description="漏掉了独立同分布零均值单位方差假设",
            supplement_markdown="主讲人强调前提是 $q, k$ 各分量满足均值 0、方差 1 的独立同分布假设。",
        ),
        AuditOmission(
            category="性能数据",
            timestamp="04:10",
            target_heading="不存在的标题",
            description="漏掉实验吞吐量",
            supplement_markdown="实测批量大小 64 时吞吐提升 2.3x。",
        ),
    ]
    merged = merge_audit_supplements(pass1, omissions)
    assert "这里解释缩放点积为何需要除以根号 dk。" in merged
    assert "多头注意力把特征投影到多个子空间。" in merged
    # V2 removes timestamps and inserts callout right before section 2
    assert "01:45" not in merged
    assert "01:10" not in merged
    assert merged.index("独立同分布假设") < merged.index("## 2. 多头投影")
    assert "## 补充要点与进阶细节" in merged
    assert merged.index("2.3x") > merged.index("## 补充要点与进阶细节")


def test_markdown_to_speech_segments_cleans_code_and_math() -> None:
    md = (
        "## 1. 核心公式 [00:30]\n\n"
        "注意 **缩放因子** 防止梯度消失。\n\n"
        "```python\nprint('hello')\n```\n\n"
        "$$\nL = x^2\n$$\n\n"
        "![图注](frame_0001_00m10s.jpg)\n"
    )
    segs = markdown_to_speech_segments(md, max_chars=200)
    assert segs
    combined = " ".join(s["text"] for s in segs)
    assert "缩放因子" in combined
    assert "print" not in combined
    assert "frame_0001" not in combined
    assert "[00:30]" not in combined


def test_subtitle_parsers_dedupe_rolling_vtt_and_json3() -> None:
    vtt = """WEBVTT

00:00:01.000 --> 00:00:03.000
Hello world

00:00:02.000 --> 00:00:05.000
Hello world this is a test

00:00:05.500 --> 00:00:08.000
<c>Second</c> sentence here.
"""
    vtt_segs = parse_vtt_or_srt(vtt)
    assert len(vtt_segs) == 2
    assert vtt_segs[0].text == "Hello world this is a test"
    assert vtt_segs[1].text == "Second sentence here."

    j3 = '{"events":[{"tStartMs":1000,"dDurationMs":2500,"segs":[{"utf8":"Intro line"}]}]}'
    j3_segs = parse_json3_subtitles(j3)
    assert len(j3_segs) == 1
    assert j3_segs[0].start == 1.0
    assert j3_segs[0].text == "Intro line"
