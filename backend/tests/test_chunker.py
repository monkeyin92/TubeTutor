"""Tests for hybrid chapter chunker and diverse keyframe selector."""

from __future__ import annotations

from app.pipeline.chunker import chunk_course, select_diverse_frames


def _make_segments(duration_sec: int, step_sec: int = 10) -> list[dict]:
    segs = []
    for t in range(0, duration_sec, step_sec):
        end = min(duration_sec, t + step_sec)
        punct = "." if (t // step_sec) % 3 == 2 else ""
        segs.append(
            {
                "start": float(t),
                "end": float(end),
                "text": f"Segment at {t} explaining transformer attention mechanics{punct}",
            }
        )
    return segs


def test_select_diverse_frames_prefers_distinct_hashes() -> None:
    frames = [
        {"filename": "f1.jpg", "timestamp": 0.0, "phash": "0000000000000000", "scene_score": 0.5},
        {"filename": "f2.jpg", "timestamp": 10.0, "phash": "0000000000000001", "scene_score": 0.1},
        {"filename": "f3.jpg", "timestamp": 20.0, "phash": "ffffffffffffffff", "scene_score": 0.8},
        {"filename": "f4.jpg", "timestamp": 30.0, "phash": "f0f0f0f0f0f0f0f0", "scene_score": 0.7},
        {"filename": "f5.jpg", "timestamp": 40.0, "phash": "0f0f0f0f0f0f0f0f", "scene_score": 0.6},
    ]
    picked = select_diverse_frames(frames, max_frames=3)
    names = [f["filename"] for f in picked]
    assert len(names) == 3
    assert "f1.jpg" in names
    assert "f3.jpg" in names
    assert "f2.jpg" not in names
    # Chronological order preserved
    assert [f["timestamp"] for f in picked] == sorted(f["timestamp"] for f in picked)


def test_chunk_course_without_chapters_splits_5_to_8_min() -> None:
    segments = _make_segments(1200)  # 20 min
    frames = [
        {"filename": f"frame_{i:02d}.jpg", "timestamp": float(i * 40), "phash": f"{i * 0x1111111111111111 % (1<<64):016x}", "scene_score": 0.4}
        for i in range(30)
    ]
    modules = chunk_course(duration_sec=1200.0, chapters=[], segments=segments, frames=frames)
    assert len(modules) == 3
    for mod in modules:
        dur = mod["end_sec"] - mod["start_sec"]
        assert 240.0 <= dur <= 500.0
        assert 1 <= len(mod["frame_filenames"]) <= 8
        assert mod["segments"]


def test_chunk_course_hybrid_chapters_merge_short_and_split_long() -> None:
    chapters = [
        {"title": "Intro", "start_time": 0.0, "end_time": 40.0},        # tiny (<90s) -> merges with Setup
        {"title": "Setup", "start_time": 40.0, "end_time": 300.0},     # merged = 300s
        {"title": "Deep Dive", "start_time": 300.0, "end_time": 1260.0},  # 16 min -> splits into (1/2), (2/2)
        {"title": "Wrap Up", "start_time": 1260.0, "end_time": 1500.0},   # 4 min -> kept intact
    ]
    segments = _make_segments(1500)
    modules = chunk_course(duration_sec=1500.0, chapters=chapters, segments=segments, frames=[])
    assert len(modules) == 4
    assert "Intro" in modules[0]["title"] and "Setup" in modules[0]["title"]
    assert modules[1]["title"] == "Deep Dive (1/2)"
    assert modules[2]["title"] == "Deep Dive (2/2)"
    assert modules[3]["title"] == "Wrap Up"
