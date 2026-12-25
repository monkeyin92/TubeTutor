"""Unit tests for yt-dlp JS runtime config, ANSI stripping, and download retry fallback."""

from __future__ import annotations

from pathlib import Path
from unittest.mock import patch

from app.config import Settings
from app.pipeline.extractor import (
    _base_ytdlp_opts,
    _clean_error_text,
    _download_video_sync,
)


def test_clean_error_text_strips_ansi_sequences() -> None:
    raw = "\x1b[0;31mERROR:\x1b[0m unable to download video data: HTTP Error 403: Forbidden"
    assert _clean_error_text(raw) == "ERROR: unable to download video data: HTTP Error 403: Forbidden"


def test_base_ytdlp_opts_configures_js_runtime_and_retries() -> None:
    settings = Settings(ytdlp_proxy="http://127.0.0.1:7890")
    with patch("app.pipeline.extractor.shutil.which", side_effect=lambda name: "/usr/local/bin/node" if name == "node" else None):
        opts = _base_ytdlp_opts(settings)

    assert opts["no_color"] is True
    assert opts["retries"] >= 5
    assert opts["fragment_retries"] >= 5
    assert opts["js_runtimes"] == {"node": {"path": "/usr/local/bin/node"}}
    assert opts["remote_components"] == ["ejs:github"]
    assert opts["proxy"] == "http://127.0.0.1:7890"


def test_download_video_sync_retries_and_cleans_partials(tmp_path: Path) -> None:
    out_mp4 = tmp_path / "raw.mp4"
    stale_part = tmp_path / "raw.mp4.part"
    stale_f = tmp_path / "raw.f398.mp4.part"
    keep_meta = tmp_path / "metadata.json"
    stale_part.write_bytes(b"partial")
    stale_f.write_bytes(b"partial2")
    keep_meta.write_text("{}", encoding="utf-8")

    attempts: list[str] = []

    class FakeYDL:
        def __init__(self, opts):
            self.opts = opts

        def __enter__(self):
            return self

        def __exit__(self, *args):
            return False

        def download(self, urls):
            attempts.append(self.opts["format"])
            if len(attempts) == 1:
                raise RuntimeError("\x1b[0;31mERROR:\x1b[0m HTTP Error 403: Forbidden")
            # On retry, stale partials must already have been removed
            assert not stale_part.exists()
            assert not stale_f.exists()
            assert keep_meta.exists()
            out_mp4.write_bytes(b"FAKE_MP4_DATA")

    settings = Settings()
    with (
        patch("app.pipeline.extractor.YoutubeDL", FakeYDL),
        patch("app.pipeline.extractor.time.sleep", return_value=None),
    ):
        _download_video_sync("https://www.youtube.com/watch?v=qGPH0rxoBwE", out_mp4, settings)

    assert len(attempts) == 2
    assert out_mp4.read_bytes() == b"FAKE_MP4_DATA"
    assert keep_meta.exists()
