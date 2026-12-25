"""Hybrid chapter-aware sentence-boundary chunker and diverse frame selector."""

from __future__ import annotations

import math
import re
from typing import Any

_SENTENCE_END_RE = re.compile(r"[.?!。？！;；]\s*$")


def _hamming_hex(h1: str, h2: str) -> int:
    try:
        return (int(h1, 16) ^ int(h2, 16)).bit_count()
    except (ValueError, TypeError):
        return 0


def select_diverse_frames(
    module_frames: list[dict[str, Any]],
    *,
    max_frames: int = 8,
) -> list[dict[str, Any]]:
    """Greedily pick up to max_frames maximally distinct keyframes in chronological order."""
    if len(module_frames) <= max_frames:
        return sorted(module_frames, key=lambda f: float(f["timestamp"]))

    ordered = sorted(module_frames, key=lambda f: float(f["timestamp"]))
    if max_frames <= 0:
        return []
    if max_frames == 1:
        return [ordered[0]]

    # Always anchor on the earliest frame so opening slide/title context is preserved
    selected_indices: list[int] = [0]
    remaining = set(range(1, len(ordered)))

    while len(selected_indices) < max_frames and remaining:
        best_idx = -1
        best_score = -1.0
        for idx in remaining:
            f = ordered[idx]
            min_dist = min(
                _hamming_hex(str(f.get("phash", "")), str(ordered[s].get("phash", "")))
                for s in selected_indices
            )
            # Mild tie-breaker favoring scene transitions and temporal coverage
            scene_bonus = min(float(f.get("scene_score", 0.0)), 1.0) * 1.2
            min_time_gap = min(
                abs(float(f["timestamp"]) - float(ordered[s]["timestamp"]))
                for s in selected_indices
            )
            time_bonus = min(min_time_gap / 60.0, 2.0) * 0.4
            score = float(min_dist) + scene_bonus + time_bonus
            if score > best_score:
                best_score = score
                best_idx = idx
        if best_idx < 0:
            break
        selected_indices.append(best_idx)
        remaining.remove(best_idx)

    selected_indices.sort()
    return [ordered[i] for i in selected_indices]


def _word_count(segments: list[dict[str, Any]]) -> int:
    total = 0
    for seg in segments:
        text = str(seg.get("text", "")).strip()
        if not text:
            continue
        # Count English words + rough CJK char grouping
        words = re.findall(r"[A-Za-z0-9_'-]+", text)
        cjk = re.findall(r"[\u4e00-\u9fff]", text)
        total += len(words) + max(0, len(cjk) // 2)
    return total


def _normalize_chapters(
    chapters: list[dict[str, Any]],
    duration_sec: float,
    *,
    min_merge_sec: int = 90,
    max_sec: int = 480,
) -> list[dict[str, Any]]:
    cleaned: list[dict[str, Any]] = []
    for ch in chapters:
        start = max(0.0, float(ch.get("start_time", 0.0)))
        end = float(ch.get("end_time", duration_sec))
        if duration_sec > 0:
            end = min(end, duration_sec)
        if end <= start + 1.0:
            continue
        title = str(ch.get("title", "")).strip() or f"章节 {len(cleaned) + 1}"
        cleaned.append({"title": title, "start_time": start, "end_time": end})

    if not cleaned:
        return []

    cleaned.sort(key=lambda c: c["start_time"])
    # Close tiny gaps so no subtitle falls between chapters
    if cleaned[0]["start_time"] < 5.0:
        cleaned[0]["start_time"] = 0.0
    for i in range(len(cleaned) - 1):
        if cleaned[i]["end_time"] < cleaned[i + 1]["start_time"]:
            cleaned[i]["end_time"] = cleaned[i + 1]["start_time"]
    if duration_sec > cleaned[-1]["end_time"]:
        cleaned[-1]["end_time"] = duration_sec

    # Merge adjacent short (< min_merge_sec) chapters when combined duration <= max_sec
    merged: list[dict[str, Any]] = []
    for ch in cleaned:
        dur = ch["end_time"] - ch["start_time"]
        if merged:
            prev = merged[-1]
            prev_dur = prev["end_time"] - prev["start_time"]
            if (prev_dur < min_merge_sec or dur < min_merge_sec) and (prev_dur + dur) <= max_sec:
                prev["end_time"] = ch["end_time"]
                if ch["title"] not in prev["title"]:
                    prev["title"] = f"{prev['title']} & {ch['title']}"
                continue
        merged.append(dict(ch))
    return merged


def _split_range_by_sentences(
    segments: list[dict[str, Any]],
    start_sec: float,
    end_sec: float,
    *,
    min_sec: int = 300,
    max_sec: int = 480,
) -> list[tuple[float, float, list[dict[str, Any]]]]:
    """Split a time range into balanced 5-8 min sentence-boundary windows."""
    total_dur = max(0.0, end_sec - start_sec)
    if total_dur <= max_sec + 1.0 or not segments:
        return [(start_sec, end_sec, segments)]

    num_parts = max(2, math.ceil(total_dur / float(max_sec)))
    # Try to keep parts balanced within [min_sec, max_sec]
    target_dur = total_dur / float(num_parts)
    if target_dur < min_sec and num_parts > 2:
        num_parts = max(2, round(total_dur / float((min_sec + max_sec) / 2.0)))
        target_dur = total_dur / float(num_parts)

    ranges: list[tuple[float, float, list[dict[str, Any]]]] = []
    seg_idx = 0
    cur_start = start_sec

    for part_i in range(num_parts):
        if part_i == num_parts - 1:
            part_segs = segments[seg_idx:]
            ranges.append((cur_start, end_sec, part_segs))
            break

        ideal_end = start_sec + target_dur * (part_i + 1)
        window_low = max(cur_start + max(120.0, min_sec * 0.65), ideal_end - 60.0)
        window_high = min(cur_start + max_sec, end_sec - 60.0, ideal_end + 60.0)
        if window_high <= window_low:
            window_low = min(ideal_end, end_sec - 30.0)
            window_high = min(cur_start + max_sec, end_sec - 10.0)

        best_cut_idx = -1
        best_score = -1e9
        for k in range(seg_idx, len(segments)):
            s = segments[k]
            s_end = float(s.get("end", s.get("start", 0.0)))
            if s_end < window_low:
                continue
            if s_end > window_high:
                if best_cut_idx == -1:
                    best_cut_idx = k
                break
            is_sentence_end = bool(_SENTENCE_END_RE.search(str(s.get("text", "")).strip()))
            proximity = -abs(s_end - ideal_end) / 15.0
            score = proximity + (6.0 if is_sentence_end else 0.0)
            if score > best_score:
                best_score = score
                best_cut_idx = k

        if best_cut_idx == -1 or best_cut_idx < seg_idx:
            # Fallback: cut strictly by time
            cut_time = min(cur_start + target_dur, end_sec)
            part_segs = []
            while seg_idx < len(segments) and float(segments[seg_idx]["start"]) < cut_time:
                part_segs.append(segments[seg_idx])
                seg_idx += 1
            ranges.append((cur_start, cut_time, part_segs))
            cur_start = cut_time
            continue

        part_segs = segments[seg_idx : best_cut_idx + 1]
        cut_time = float(segments[best_cut_idx].get("end", ideal_end))
        if best_cut_idx + 1 < len(segments):
            next_start = float(segments[best_cut_idx + 1].get("start", cut_time))
            cut_time = max(cut_time, min(next_start, cut_time + 2.0))
        cut_time = min(max(cut_time, cur_start + 1.0), end_sec)
        ranges.append((cur_start, cut_time, part_segs))
        seg_idx = best_cut_idx + 1
        cur_start = cut_time

    return [(a, b, segs) for a, b, segs in ranges if (b - a) > 0.5 or segs]


def _segments_in_range(
    segments: list[dict[str, Any]],
    start_sec: float,
    end_sec: float,
    *,
    is_last: bool = False,
) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    for seg in segments:
        s_start = float(seg["start"])
        s_end = float(seg.get("end", s_start))
        midpoint = (s_start + s_end) / 2.0
        if is_last:
            if start_sec <= midpoint <= end_sec + 1.0 or s_start >= start_sec:
                matched.append(seg)
        else:
            if start_sec <= midpoint < end_sec:
                matched.append(seg)
    return matched


def _frames_in_range(
    frames: list[dict[str, Any]],
    start_sec: float,
    end_sec: float,
    *,
    is_last: bool = False,
) -> list[dict[str, Any]]:
    matched: list[dict[str, Any]] = []
    for f in frames:
        ts = float(f["timestamp"])
        if is_last:
            if start_sec - 0.5 <= ts <= end_sec + 1.5:
                matched.append(f)
        else:
            if start_sec - 0.5 <= ts < end_sec:
                matched.append(f)
    return matched


def chunk_course(
    *,
    duration_sec: float,
    chapters: list[dict[str, Any]],
    segments: list[dict[str, Any]],
    frames: list[dict[str, Any]],
    min_sec: int = 300,
    max_sec: int = 480,
    min_chapter_merge_sec: int = 90,
    max_frames_per_module: int = 8,
) -> list[dict[str, Any]]:
    """Hybrid chapter chunker producing 5-8 min Modules with bound diverse keyframes."""
    effective_dur = float(duration_sec or 0.0)
    if effective_dur <= 0.0 and segments:
        effective_dur = max(float(s.get("end", s.get("start", 0.0))) for s in segments)
    if effective_dur <= 0.0 and frames:
        effective_dur = max(float(f["timestamp"]) for f in frames) + 1.0

    normalized_chapters = _normalize_chapters(
        chapters,
        effective_dur,
        min_merge_sec=min_chapter_merge_sec,
        max_sec=max_sec,
    )

    raw_modules: list[dict[str, Any]] = []
    if normalized_chapters:
        for ch_idx, ch in enumerate(normalized_chapters):
            is_last_ch = ch_idx == len(normalized_chapters) - 1
            ch_start = ch["start_time"]
            ch_end = ch["end_time"]
            ch_segs = _segments_in_range(segments, ch_start, ch_end, is_last=is_last_ch)
            sub_ranges = _split_range_by_sentences(
                ch_segs,
                ch_start,
                ch_end,
                min_sec=min_sec,
                max_sec=max_sec,
            )
            total_parts = len(sub_ranges)
            for p_idx, (p_start, p_end, p_segs) in enumerate(sub_ranges):
                title = (
                    f"{ch['title']} ({p_idx + 1}/{total_parts})"
                    if total_parts > 1
                    else ch["title"]
                )
                raw_modules.append(
                    {
                        "chapter_title": ch["title"],
                        "title": title,
                        "start_sec": p_start,
                        "end_sec": p_end,
                        "segments": p_segs,
                        "is_last": is_last_ch and (p_idx == total_parts - 1),
                    }
                )
    else:
        sub_ranges = _split_range_by_sentences(
            segments,
            0.0,
            effective_dur,
            min_sec=min_sec,
            max_sec=max_sec,
        )
        for p_idx, (p_start, p_end, p_segs) in enumerate(sub_ranges):
            raw_modules.append(
                {
                    "chapter_title": "",
                    "title": f"第 {p_idx + 1} 节",
                    "start_sec": p_start,
                    "end_sec": p_end,
                    "segments": p_segs,
                    "is_last": p_idx == len(sub_ranges) - 1,
                }
            )

    result: list[dict[str, Any]] = []
    for idx, mod in enumerate(raw_modules):
        mod_frames = _frames_in_range(
            frames,
            mod["start_sec"],
            mod["end_sec"],
            is_last=mod["is_last"],
        )
        selected = select_diverse_frames(mod_frames, max_frames=max_frames_per_module)
        result.append(
            {
                "module_index": idx,
                "chapter_title": mod["chapter_title"],
                "title": mod["title"],
                "start_sec": round(float(mod["start_sec"]), 2),
                "end_sec": round(float(mod["end_sec"]), 2),
                "word_count": _word_count(mod["segments"]),
                "segments": mod["segments"],
                "frame_filenames": [str(f["filename"]) for f in selected],
            }
        )
    return result
