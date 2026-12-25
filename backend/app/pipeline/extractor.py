"""yt-dlp media/subtitle extraction, optional STT fallback, FFmpeg keyframes & phash dedup."""

from __future__ import annotations

import asyncio
import html
import json
import logging
import re
import shlex
import shutil
import subprocess
import tempfile
import time
import urllib.parse
from collections import deque
from collections.abc import Callable
from pathlib import Path
from typing import Any

import imagehash
import numpy as np
from openai import AsyncOpenAI
from PIL import Image
from yt_dlp import YoutubeDL

from app.config import Settings
from app.schemas import ChapterInfo, FrameInfo, TranscriptSegment

logger = logging.getLogger(__name__)


class ExtractionError(RuntimeError):
    """Actionable extraction failure shown directly to the user."""


ProgressCallback = Callable[[str, str, float], None]

_YOUTUBE_ID_PATTERNS = (
    re.compile(r"(?:v=|/)([0-9A-Za-z_-]{11})(?:[&?/#]|$)"),
)
_VTT_TIME_RE = re.compile(
    r"(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})\s*-->\s*(?:(\d{1,2}):)?(\d{2}):(\d{2})[.,](\d{3})"
)
_TAG_RE = re.compile(r"<[^>]+>")
_SHOWINFO_PTS_RE = re.compile(r"pts_time:([0-9.]+)")
_SHOWINFO_SCENE_RE = re.compile(r"scene:([0-9.]+)")
_MULTI_SPACE_RE = re.compile(r"\s+")
_ANSI_RE = re.compile(r"\x1b\[[0-9;]*[a-zA-Z]")


def _clean_error_text(exc: Exception | str) -> str:
    return _ANSI_RE.sub("", str(exc or "")).strip()


def _detect_js_runtimes() -> dict[str, dict[str, str]]:
    runtimes: dict[str, dict[str, str]] = {}
    for name in ("deno", "node", "bun", "quickjs", "qjs"):
        found = shutil.which(name)
        if found:
            runtimes[name] = {"path": found}
    return runtimes


def _cleanup_partial_downloads(output_path: Path) -> None:
    parent = output_path.parent
    if not parent.is_dir():
        return
    stem = output_path.stem
    for pattern in ("*.part", "*.part-*", "*.ytdl", f"{stem}.f*", f"{stem}.temp.*"):
        for f in parent.glob(pattern):
            if f.is_file():
                f.unlink(missing_ok=True)
    if output_path.is_file() and output_path.stat().st_size == 0:
        output_path.unlink(missing_ok=True)


def parse_youtube_id(url: str) -> str | None:
    raw = (url or "").strip()
    if not raw:
        return None
    if re.fullmatch(r"[0-9A-Za-z_-]{11}", raw):
        return raw
    try:
        parsed = urllib.parse.urlparse(raw)
    except Exception:
        return None
    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host not in (
        "youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtube-nocookie.com",
        "youtu.be",
    ):
        return None
    if host == "youtu.be":
        vid = parsed.path.lstrip("/").split("/")[0]
        return vid if re.fullmatch(r"[0-9A-Za-z_-]{11}", vid) else None
    qs = urllib.parse.parse_qs(parsed.query)
    if "v" in qs and re.fullmatch(r"[0-9A-Za-z_-]{11}", qs["v"][0]):
        return qs["v"][0]
    for prefix in ("/shorts/", "/live/", "/embed/", "/v/"):
        if parsed.path.startswith(prefix):
            vid = parsed.path[len(prefix) :].split("/")[0]
            if re.fullmatch(r"[0-9A-Za-z_-]{11}", vid):
                return vid
    for pat in _YOUTUBE_ID_PATTERNS:
        m = pat.search(raw)
        if m:
            return m.group(1)
    return None


def parse_youtube_playlist_id(url: str) -> str | None:
    raw = (url or "").strip()
    if not raw:
        return None
    if re.fullmatch(r"(?:PL|UU|OLAK5uy_|LL|FL)[A-Za-z0-9_-]{8,}", raw):
        return raw
    try:
        parsed = urllib.parse.urlparse(raw)
    except Exception:
        return None
    host = (parsed.netloc or "").lower()
    if host.startswith("www."):
        host = host[4:]
    if host not in (
        "youtube.com",
        "m.youtube.com",
        "music.youtube.com",
        "youtube-nocookie.com",
        "youtu.be",
    ):
        return None
    qs = urllib.parse.parse_qs(parsed.query)
    if "list" in qs:
        list_id = qs["list"][0].strip()
        if re.fullmatch(r"[A-Za-z0-9_-]{8,}", list_id):
            return list_id
    return None


def _pick_thumbnail_url(item: dict[str, Any], fallback_video_id: str = "") -> str:
    thumb = str(item.get("thumbnail") or "").strip()
    if thumb.startswith("http"):
        return thumb
    thumbnails = item.get("thumbnails") or []
    if isinstance(thumbnails, list):
        best_url = ""
        best_score = -1
        for t in thumbnails:
            if not isinstance(t, dict):
                continue
            url = str(t.get("url") or "").strip()
            if not url.startswith("http"):
                continue
            w = int(t.get("width") or 0)
            h = int(t.get("height") or 0)
            score = w * h
            if score >= best_score:
                best_score = score
                best_url = url
        if best_url:
            return best_url
    if fallback_video_id:
        return f"https://i.ytimg.com/vi/{fallback_video_id}/hqdefault.jpg"
    return ""


def _extract_playlist_preview_sync(canonical_url: str, settings: Settings) -> dict[str, Any]:
    opts = _base_ytdlp_opts(settings)
    opts["noplaylist"] = False
    opts["extract_flat"] = "in_playlist"
    opts["skip_download"] = True
    opts["ignoreerrors"] = True
    opts["playlistend"] = 200
    try:
        with YoutubeDL(opts) as ydl:
            info = ydl.extract_info(canonical_url, download=False)
    except Exception as exc:
        raise ExtractionError(f"解析播放列表失败：{_clean_error_text(exc)}") from exc

    if not info or not isinstance(info, dict):
        raise ExtractionError("未获取到播放列表信息，请确认链接有效且为公开/不列出列表")

    raw_entries = info.get("entries") or []
    videos: list[dict[str, Any]] = []
    seen_ids: set[str] = set()
    skipped_unavailable = 0

    for entry in raw_entries:
        if not entry or not isinstance(entry, dict):
            skipped_unavailable += 1
            continue
        title = str(entry.get("title") or "").strip()
        if title in ("[Deleted video]", "[Private video]"):
            skipped_unavailable += 1
            continue
        raw_id = str(entry.get("id") or entry.get("url") or "").strip()
        yt_id = parse_youtube_id(raw_id) if len(raw_id) != 11 else (raw_id if re.fullmatch(r"[0-9A-Za-z_-]{11}", raw_id) else None)
        if not yt_id:
            skipped_unavailable += 1
            continue
        if yt_id in seen_ids:
            continue
        seen_ids.add(yt_id)
        duration = float(entry.get("duration") or 0.0)
        entry_channel = str(entry.get("channel") or entry.get("uploader") or "").strip()
        videos.append(
            {
                "index": len(videos) + 1,
                "youtube_id": yt_id,
                "youtube_url": f"https://www.youtube.com/watch?v={yt_id}",
                "title": title or f"视频 {yt_id}",
                "channel": entry_channel,
                "duration_sec": duration,
                "thumbnail_url": _pick_thumbnail_url(entry, fallback_video_id=yt_id),
            }
        )

    if not videos:
        raise ExtractionError("该播放列表中未找到可导入的公开视频（可能为私密列表、空列表或需要配置浏览器 Cookie）")

    pl_title = str(info.get("title") or "").strip() or f"YouTube 播放列表 ({info.get('id') or ''})"
    pl_channel = str(info.get("channel") or info.get("uploader") or videos[0]["channel"] or "").strip()
    pl_desc = str(info.get("description") or "").strip()[:600]
    pl_thumb = _pick_thumbnail_url(info, fallback_video_id=videos[0]["youtube_id"])

    return {
        "youtube_playlist_id": str(info.get("id") or ""),
        "youtube_url": canonical_url,
        "title": pl_title,
        "channel": pl_channel,
        "thumbnail_url": pl_thumb,
        "description": pl_desc,
        "total_count": len(videos),
        "skipped_unavailable": skipped_unavailable,
        "videos": videos,
    }


async def extract_playlist_preview(playlist_url: str, settings: Settings) -> dict[str, Any]:
    playlist_id = parse_youtube_playlist_id(playlist_url)
    if not playlist_id:
        raise ExtractionError("请输入有效的 YouTube 播放列表链接（需包含 list= 参数）")
    canonical_url = f"https://www.youtube.com/playlist?list={playlist_id}"
    data = await asyncio.to_thread(_extract_playlist_preview_sync, canonical_url, settings)
    data["youtube_playlist_id"] = playlist_id
    data["youtube_url"] = canonical_url
    return data


def _base_ytdlp_opts(settings: Settings) -> dict[str, Any]:
    opts: dict[str, Any] = {
        "quiet": True,
        "no_warnings": True,
        "no_color": True,
        "nocheckcertificate": False,
        "noplaylist": True,
        "retries": 10,
        "fragment_retries": 10,
        "file_access_retries": 5,
        "extractor_retries": 3,
    }
    runtimes = _detect_js_runtimes()
    if runtimes:
        opts["js_runtimes"] = runtimes
        opts["remote_components"] = ["ejs:github"]
    if settings.ytdlp_proxy.strip():
        opts["proxy"] = settings.ytdlp_proxy.strip()
    browser = settings.ytdlp_cookies_from_browser.strip()
    if browser:
        opts["cookiesfrombrowser"] = (browser,)
    return opts


def _select_best_track(
    subtitles: dict[str, Any],
    auto_captions: dict[str, Any],
    *,
    preferred_langs: tuple[str, ...],
    fallback_any: bool = True,
) -> tuple[str, list[dict[str, Any]], str] | None:
    """Return (lang_key, format_list, source_label)."""

    def _find_in(mapping: dict[str, Any], langs: tuple[str, ...]) -> tuple[str, list[dict[str, Any]]] | None:
        if not mapping:
            return None
        for lang in langs:
            if lang in mapping and mapping[lang]:
                return lang, mapping[lang]
        for lang in langs:
            prefix = f"{lang}-"
            for key, fmts in mapping.items():
                if key.lower().startswith(prefix.lower()) and fmts:
                    return key, fmts
        return None

    hit = _find_in(subtitles, preferred_langs)
    if hit:
        return hit[0], hit[1], f"manual:{hit[0]}"
    hit = _find_in(auto_captions, preferred_langs)
    if hit:
        return hit[0], hit[1], f"auto:{hit[0]}"
    if not fallback_any:
        return None
    for key, fmts in (subtitles or {}).items():
        if fmts and not key.endswith("-orig"):
            return key, fmts, f"manual:{key}"
    for key, fmts in (subtitles or {}).items():
        if fmts:
            return key, fmts, f"manual:{key}"
    for key, fmts in (auto_captions or {}).items():
        if fmts and "-orig" in key:
            return key, fmts, f"auto:{key}"
    for key, fmts in (auto_captions or {}).items():
        if fmts:
            return key, fmts, f"auto:{key}"
    return None


def _pick_format_url(formats: list[dict[str, Any]]) -> tuple[str, str] | None:
    """Prefer json3 -> vtt -> srt."""
    for ext in ("json3", "vtt", "srt"):
        for item in formats:
            if item.get("ext") == ext and item.get("url"):
                return ext, str(item["url"])
    return None


def _clean_caption_text(raw: str) -> str:
    text = _TAG_RE.sub("", raw or "")
    text = html.unescape(text)
    text = text.replace("\u200b", "").replace("\ufeff", "")
    return _MULTI_SPACE_RE.sub(" ", text).strip()


def parse_json3_subtitles(raw_json: str) -> list[TranscriptSegment]:
    data = json.loads(raw_json)
    events = data.get("events") or []
    segments: list[TranscriptSegment] = []
    for ev in events:
        segs = ev.get("segs")
        if not segs:
            continue
        text = _clean_caption_text("".join(str(s.get("utf8", "")) for s in segs))
        if not text:
            continue
        start_ms = float(ev.get("tStartMs", 0.0))
        dur_ms = float(ev.get("dDurationMs", 0.0))
        start = start_ms / 1000.0
        end = (start_ms + dur_ms) / 1000.0 if dur_ms > 0 else start + 2.0
        if segments and text == segments[-1].text:
            segments[-1].end = max(segments[-1].end, end)
            continue
        segments.append(TranscriptSegment(start=round(start, 3), end=round(end, 3), text=text))
    return _dedupe_overlapping_segments(segments)


def _to_seconds(h: str | None, m: str, s: str, ms: str) -> float:
    return int(h or 0) * 3600 + int(m) * 60 + int(s) + int(ms) / 1000.0


def parse_vtt_or_srt(raw_text: str) -> list[TranscriptSegment]:
    segments: list[TranscriptSegment] = []
    lines = (raw_text or "").replace("\r\n", "\n").replace("\r", "\n").split("\n")
    i = 0
    n = len(lines)
    while i < n:
        line = lines[i].strip()
        m = _VTT_TIME_RE.search(line)
        if not m:
            i += 1
            continue
        start = _to_seconds(m.group(1), m.group(2), m.group(3), m.group(4))
        end = _to_seconds(m.group(5), m.group(6), m.group(7), m.group(8))
        i += 1
        body_lines: list[str] = []
        while i < n and lines[i].strip() != "":
            cleaned = _clean_caption_text(lines[i])
            if cleaned and cleaned not in body_lines:
                body_lines.append(cleaned)
            i += 1
        text = _MULTI_SPACE_RE.sub(" ", " ".join(body_lines)).strip()
        if not text:
            continue
        if end <= start:
            end = start + 1.5
        segments.append(TranscriptSegment(start=round(start, 3), end=round(end, 3), text=text))
    return _dedupe_overlapping_segments(segments)


def _dedupe_overlapping_segments(segments: list[TranscriptSegment]) -> list[TranscriptSegment]:
    """Remove rolling YouTube auto-caption duplicates while keeping exact phrasing."""
    if not segments:
        return []
    out: list[TranscriptSegment] = []
    for seg in segments:
        text = seg.text.strip()
        if not text:
            continue
        if not out:
            out.append(TranscriptSegment(start=seg.start, end=seg.end, text=text, zh=seg.zh))
            continue
        prev = out[-1]
        if text == prev.text:
            prev.end = max(prev.end, seg.end)
            continue
        if text.startswith(prev.text) and (seg.start - prev.start) < 6.0:
            # Rolling cue extended the previous line
            prev.text = text
            prev.end = max(prev.end, seg.end)
            continue
        if prev.text.endswith(text) and (seg.start - prev.start) < 4.0:
            prev.end = max(prev.end, seg.end)
            continue
        out.append(TranscriptSegment(start=seg.start, end=seg.end, text=text, zh=seg.zh))
    return out


def align_chinese_subtitles(
    base_segments: list[TranscriptSegment],
    zh_segments: list[TranscriptSegment],
) -> list[TranscriptSegment]:
    """Attach overlapping Chinese subtitle text to each base segment."""
    if not base_segments or not zh_segments:
        return base_segments
    j = 0
    zh_len = len(zh_segments)
    for seg in base_segments:
        while j < zh_len and zh_segments[j].end < seg.start - 0.5:
            j += 1
        matched_texts: list[str] = []
        k = j
        while k < zh_len and zh_segments[k].start <= seg.end + 0.5:
            z = zh_segments[k]
            overlap = min(seg.end, z.end) - max(seg.start, z.start)
            mid_inside = seg.start - 0.2 <= (z.start + z.end) / 2.0 <= seg.end + 0.2
            if overlap > 0.15 or mid_inside:
                if z.text and z.text not in matched_texts:
                    matched_texts.append(z.text)
            k += 1
        if matched_texts:
            seg.zh = " ".join(matched_texts)
    return base_segments


def _download_subtitle_text(url: str, settings: Settings) -> str:
    ydl_opts = _base_ytdlp_opts(settings)
    with YoutubeDL(ydl_opts) as ydl:
        resp = ydl.urlopen(url)
        raw = resp.read()
    return raw.decode("utf-8", errors="replace")


def _extract_metadata_sync(youtube_url: str, settings: Settings) -> dict[str, Any]:
    ydl_opts = _base_ytdlp_opts(settings)
    ydl_opts["skip_download"] = True
    try:
        with YoutubeDL(ydl_opts) as ydl:
            info = ydl.extract_info(youtube_url, download=False)
    except Exception as exc:
        raise ExtractionError(
            f"获取 YouTube 视频信息失败：{_clean_error_text(exc)}。如遇地区/登录风控，请在「模型与设置」或 .env 配置代理 / 浏览器 Cookie。"
        ) from exc
    if not info:
        raise ExtractionError("未获取到有效的视频元数据，请检查链接是否可公开访问。")
    return info


def _download_video_sync(
    youtube_url: str,
    output_path: Path,
    settings: Settings,
    on_progress: ProgressCallback | None = None,
) -> None:
    last_reported = [0.0]

    def _hook(d: dict[str, Any]) -> None:
        if not on_progress:
            return
        if d.get("status") == "downloading":
            total = d.get("total_bytes") or d.get("total_bytes_estimate") or 0
            downloaded = d.get("downloaded_bytes") or 0
            if total > 0:
                frac = min(1.0, downloaded / float(total))
                if frac - last_reported[0] >= 0.05 or frac >= 0.99:
                    last_reported[0] = frac
                    pct = 18.0 + frac * 22.0
                    on_progress("downloading", f"正在下载 720p 视频 ({int(frac * 100)}%)", pct)

    strategies: list[tuple[str, dict[str, Any]]] = [
        (
            "720p MP4 (avc1)",
            {
                "format": (
                    "bestvideo[height<=720][vcodec^=avc1][ext=mp4]+bestaudio[ext=m4a]/"
                    "bestvideo[height<=720][ext=mp4]+bestaudio[ext=m4a]/"
                    "best[height<=720][ext=mp4]/best[height<=720]/best"
                ),
            },
        ),
        (
            "720p 兼容流 (含 HLS)",
            {
                "format": "bestvideo[height<=720]+bestaudio/best[height<=720]/best",
                "hls_prefer_native": True,
                "concurrent_fragment_downloads": 1,
            },
        ),
        (
            "单文件直链回退",
            {
                "format": "best[height<=720][ext=mp4]/18/best[ext=mp4]/best",
            },
        ),
    ]

    last_err = ""
    for idx, (label, extra_opts) in enumerate(strategies):
        if idx > 0:
            _cleanup_partial_downloads(output_path)
            time.sleep(1.5 if idx == 1 else 2.0)
            if on_progress:
                on_progress("downloading", f"下载遇到波动，正在切换策略重试（{label}）…", 18.0)

        last_reported[0] = 0.0
        ydl_opts = _base_ytdlp_opts(settings)
        ydl_opts.update(
            {
                **extra_opts,
                "merge_output_format": "mp4",
                "outtmpl": str(output_path),
                "progress_hooks": [_hook],
            }
        )
        try:
            with YoutubeDL(ydl_opts) as ydl:
                ydl.download([youtube_url])
            if output_path.is_file() and output_path.stat().st_size > 0:
                return
            last_err = "视频下载完成后未生成有效的 raw.mp4 文件。"
        except Exception as exc:
            last_err = _clean_error_text(exc)
            logger.warning("Download strategy %d (%s) failed for %s: %s", idx + 1, label, youtube_url, last_err)

    hint = ""
    if "403" in last_err:
        hint = "。YouTube 返回 403 时，建议在「模型与设置 → 网络与抓取」配置浏览器 Cookie（如 chrome）或切换代理节点后点击继续。"
    raise ExtractionError(f"下载 720p 视频失败：{last_err}{hint}")


def _probe_video_duration(video_path: Path) -> float:
    try:
        proc = subprocess.run(
            [
                "ffprobe",
                "-v",
                "error",
                "-show_entries",
                "format=duration",
                "-of",
                "default=noprint_wrappers=1:nokey=1",
                str(video_path),
            ],
            capture_output=True,
            text=True,
            timeout=20,
            check=False,
        )
        return float((proc.stdout or "0").strip())
    except Exception:
        return 0.0


def _extract_keyframes_sync(
    video_path: Path,
    frames_dir: Path,
    settings: Settings,
) -> list[FrameInfo]:
    frames_dir.mkdir(parents=True, exist_ok=True)
    for old in frames_dir.glob("frame_*.jpg"):
        old.unlink(missing_ok=True)

    scene_thresh = settings.scene_threshold
    interval = settings.fallback_interval_sec
    hamming_thresh = settings.phash_hamming_threshold

    with tempfile.TemporaryDirectory(prefix="tubetutor_frames_") as tmp:
        tmp_dir = Path(tmp)
        pattern = str(tmp_dir / "raw_%05d.jpg")
        vf_expr = (
            f"select='eq(n,0)+gt(scene,{scene_thresh})+isnan(prev_selected_t)"
            f"+gte(t-prev_selected_t,{interval})',showinfo"
        )
        cmd = [
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "info",
            "-y",
            "-i",
            str(video_path),
            "-vf",
            vf_expr,
            "-fps_mode",
            "vfr",
            "-q:v",
            "2",
            pattern,
        ]
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=600, check=False)
        raw_files = sorted(tmp_dir.glob("raw_*.jpg"))

        # Fallback if local ffmpeg rejects expression or returns 0 frames
        if not raw_files:
            logger.warning(
                "Scene select produced 0 frames (rc=%s), falling back to fps=1/%s",
                proc.returncode,
                interval,
            )
            fb_cmd = [
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(video_path),
                "-vf",
                f"fps=1/{interval}",
                "-q:v",
                "2",
                pattern,
            ]
            subprocess.run(fb_cmd, capture_output=True, text=True, timeout=600, check=False)
            raw_files = sorted(tmp_dir.glob("raw_*.jpg"))
            pts_list = [i * float(interval) for i in range(len(raw_files))]
            scene_list = [0.0 for _ in raw_files]
        else:
            pts_list = []
            scene_list = []
            for line in (proc.stderr or "").splitlines():
                if "Parsed_showinfo" not in line and "pts_time:" not in line:
                    continue
                if "pts_time:" not in line:
                    continue
                m_pts = _SHOWINFO_PTS_RE.search(line)
                if not m_pts:
                    continue
                pts_list.append(float(m_pts.group(1)))
                m_sc = _SHOWINFO_SCENE_RE.search(line)
                scene_list.append(float(m_sc.group(1)) if m_sc else 0.0)

        if not raw_files:
            raise ExtractionError("FFmpeg 未能抽取到任何视频关键帧，请确认 FFmpeg 正常工作。")

        # Pair frames with timestamps cleanly
        duration = _probe_video_duration(video_path)
        candidates: list[tuple[Path, float, float]] = []
        for idx, img_path in enumerate(raw_files):
            if idx < len(pts_list):
                ts = pts_list[idx]
            elif duration > 0 and len(raw_files) > 1:
                ts = duration * idx / float(len(raw_files) - 1)
            else:
                ts = idx * float(interval)
            sc = scene_list[idx] if idx < len(scene_list) else 0.0
            candidates.append((img_path, ts, sc))

        # Blank filter + phash deduplication against recent 10 kept frames
        non_blank: list[tuple[Path, float, float, imagehash.ImageHash, int, int]] = []
        fallback_all: list[tuple[Path, float, float, imagehash.ImageHash, int, int]] = []
        for img_path, ts, sc in candidates:
            try:
                with Image.open(img_path) as im:
                    rgb = im.convert("RGB")
                    gray = rgb.convert("L")
                    std = float(np.asarray(gray, dtype=np.float32).std())
                    ph = imagehash.phash(rgb)
                    entry = (img_path, ts, sc, ph, rgb.width, rgb.height)
                    fallback_all.append(entry)
                    if std >= 8.0:
                        non_blank.append(entry)
            except Exception as exc:
                logger.warning("Skipping corrupt frame %s: %s", img_path, exc)

        usable = non_blank if non_blank else fallback_all
        kept: list[FrameInfo] = []
        recent_hashes: deque[imagehash.ImageHash] = deque(maxlen=10)

        for img_path, ts, sc, ph, width, height in usable:
            if recent_hashes and any((ph - rh) <= hamming_thresh for rh in recent_hashes):
                continue
            recent_hashes.append(ph)
            idx_num = len(kept) + 1
            mm = int(ts // 60)
            ss = int(ts % 60)
            final_name = f"frame_{idx_num:04d}_{mm:02d}m{ss:02d}s.jpg"
            shutil.copy2(img_path, frames_dir / final_name)
            kept.append(
                FrameInfo(
                    filename=final_name,
                    timestamp=round(float(ts), 2),
                    phash=str(ph),
                    scene_score=round(float(sc), 3),
                    width=width,
                    height=height,
                )
            )
        return kept


async def _transcribe_with_stt(
    video_path: Path,
    course_dir: Path,
    settings: Settings,
    on_progress: ProgressCallback | None = None,
) -> tuple[list[TranscriptSegment], str]:
    if not settings.stt_configured:
        raise ExtractionError(
            "该视频既无人工字幕也无自动字幕，且尚未配置 STT 语音转写。"
            "请在根目录 .env 配置 STT_PROVIDER=mlx_cli（本地 mlx_audio）或 STT_PROVIDER=openai_http + STT_MODEL。"
        )

    if on_progress:
        on_progress("extracting", "视频无字幕，正在抽取音轨准备本地/云端语音转写…", 16.0)

    with tempfile.TemporaryDirectory(prefix="tubetutor_stt_") as tmp:
        tmp_dir = Path(tmp)
        audio_mp3 = tmp_dir / "audio.mp3"
        proc = await asyncio.create_subprocess_exec(
            "ffmpeg",
            "-hide_banner",
            "-loglevel",
            "error",
            "-y",
            "-i",
            str(video_path),
            "-vn",
            "-ac",
            "1",
            "-ar",
            "16000",
            "-b:a",
            "48k",
            str(audio_mp3),
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
        )
        _, stderr_b = await proc.communicate()
        if proc.returncode != 0 or not audio_mp3.is_file():
            raise ExtractionError(f"抽取音轨失败：{stderr_b.decode('utf-8', errors='replace')[:400]}")

        provider = settings.stt_provider
        if provider == "mlx_cli":
            bin_path = settings.resolved_mlx_stt_bin
            if not bin_path:
                raise ExtractionError("未找到 mlx_audio.stt.generate，请检查 STT_CLI_BIN 配置")
            out_prefix = tmp_dir / "transcript"
            cmd = [
                bin_path,
                "--model",
                settings.stt_model.strip(),
                "--audio",
                str(audio_mp3),
                "--output-path",
                str(out_prefix),
                "--format",
                "vtt",
            ]
            if settings.stt_language.strip():
                cmd.extend(["--language", settings.stt_language.strip()])
            sp = await asyncio.create_subprocess_exec(
                *cmd,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            _, stt_err = await asyncio.wait_for(sp.communicate(), timeout=1800)
            vtt_path = out_prefix.with_suffix(".vtt")
            if not vtt_path.is_file():
                # Some versions save as output_path directly or inside dir
                candidates = list(tmp_dir.glob("transcript*.vtt")) + list(tmp_dir.glob("*.vtt"))
                vtt_path = candidates[0] if candidates else vtt_path
            if sp.returncode != 0 or not vtt_path.is_file():
                raise ExtractionError(
                    f"本地 mlx_audio STT 转写失败：{stt_err.decode('utf-8', errors='replace')[:500]}"
                )
            segs = parse_vtt_or_srt(vtt_path.read_text(encoding="utf-8", errors="replace"))
            return segs, f"stt:mlx:{settings.stt_model.strip()}"

        if provider == "custom_cli":
            template = settings.stt_custom_cli_cmd.strip()
            out_file = tmp_dir / "transcript.vtt"
            formatted = template.format(
                audio_file=shlex.quote(str(audio_mp3)),
                output_file=shlex.quote(str(out_file)),
                model=shlex.quote(settings.stt_model.strip()),
                language=shlex.quote(settings.stt_language.strip()),
            )
            sp = await asyncio.create_subprocess_exec(
                "/bin/sh",
                "-c",
                formatted,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
            )
            stdout_b, stt_err = await asyncio.wait_for(sp.communicate(), timeout=1800)
            if sp.returncode != 0:
                raise ExtractionError(f"自定义 STT 命令失败：{stt_err.decode('utf-8', errors='replace')[:500]}")
            raw_text = (
                out_file.read_text(encoding="utf-8", errors="replace")
                if out_file.is_file()
                else stdout_b.decode("utf-8", errors="replace")
            )
            if raw_text.lstrip().startswith("{"):
                data = json.loads(raw_text)
                segs = [
                    TranscriptSegment(
                        start=float(s["start"]),
                        end=float(s["end"]),
                        text=str(s["text"]).strip(),
                    )
                    for s in data.get("segments", [])
                    if str(s.get("text", "")).strip()
                ]
            else:
                segs = parse_vtt_or_srt(raw_text)
            return segs, "stt:custom_cli"

        # openai_http (split into 20-min chunks if > 24MB)
        chunk_paths: list[tuple[Path, float]] = []
        if audio_mp3.stat().st_size > 24 * 1024 * 1024:
            seg_pattern = str(tmp_dir / "part_%03d.mp3")
            sp = await asyncio.create_subprocess_exec(
                "ffmpeg",
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-i",
                str(audio_mp3),
                "-f",
                "segment",
                "-segment_time",
                "1200",
                "-c",
                "copy",
                seg_pattern,
            )
            await sp.communicate()
            parts = sorted(tmp_dir.glob("part_*.mp3"))
            offset = 0.0
            for part in parts:
                chunk_paths.append((part, offset))
                offset += _probe_video_duration(part)
        else:
            chunk_paths.append((audio_mp3, 0.0))

        client = AsyncOpenAI(
            api_key=settings.effective_stt_api_key,
            base_url=settings.effective_stt_base_url,
            timeout=600,
        )
        all_segs: list[TranscriptSegment] = []
        for idx, (cpath, offset) in enumerate(chunk_paths, start=1):
            if on_progress:
                on_progress("extracting", f"正在语音转写（{idx}/{len(chunk_paths)}）…", 16.0)
            with cpath.open("rb") as f:
                kwargs: dict[str, Any] = {
                    "model": settings.stt_model.strip(),
                    "file": f,
                    "response_format": "verbose_json",
                    "timestamp_granularities": ["segment"],
                }
                if settings.stt_language.strip():
                    kwargs["language"] = settings.stt_language.strip()
                resp = await client.audio.transcriptions.create(**kwargs)
            resp_dict = resp.model_dump() if hasattr(resp, "model_dump") else dict(resp)
            for s in resp_dict.get("segments") or []:
                text = str(s.get("text", "")).strip()
                if not text:
                    continue
                all_segs.append(
                    TranscriptSegment(
                        start=round(offset + float(s.get("start", 0.0)), 3),
                        end=round(offset + float(s.get("end", 0.0)), 3),
                        text=text,
                    )
                )
        return all_segs, f"stt:openai:{settings.stt_model.strip()}"


async def extract_course_media(
    *,
    course_dir: Path,
    youtube_url: str,
    settings: Settings,
    on_progress: ProgressCallback | None = None,
    download_semaphore: asyncio.Semaphore | None = None,
) -> dict[str, Any]:
    """Extract metadata, subtitles, raw.mp4, and deduplicated keyframes with disk checkpointing."""
    course_dir.mkdir(parents=True, exist_ok=True)
    meta_path = course_dir / "metadata.json"
    transcript_path = course_dir / "transcript.json"
    frames_manifest_path = course_dir / "frames_manifest.json"
    frames_dir = course_dir / "frames"
    raw_video_path = course_dir / "raw.mp4"

    # 1) Metadata
    metadata: dict[str, Any]
    subtitles_raw: dict[str, Any] = {}
    auto_captions_raw: dict[str, Any] = {}
    if meta_path.is_file():
        metadata = json.loads(meta_path.read_text(encoding="utf-8"))
        if on_progress:
            on_progress("extracting", "复用已缓存的视频元数据", 10.0)
    else:
        if on_progress:
            on_progress("extracting", "正在解析 YouTube 视频元数据与字幕轨道…", 6.0)
        info = await asyncio.to_thread(_extract_metadata_sync, youtube_url, settings)
        subtitles_raw = info.get("subtitles") or {}
        auto_captions_raw = info.get("automatic_captions") or {}
        chapters = [
            ChapterInfo(
                title=str(ch.get("title", "")).strip() or "Chapter",
                start_time=float(ch.get("start_time", 0.0)),
                end_time=float(ch.get("end_time", info.get("duration") or 0.0)),
            ).model_dump()
            for ch in (info.get("chapters") or [])
        ]
        metadata = {
            "youtube_id": str(info.get("id") or parse_youtube_id(youtube_url) or ""),
            "title": str(info.get("title") or "未命名课程").strip(),
            "channel": str(info.get("uploader") or info.get("channel") or "").strip(),
            "thumbnail_url": str(info.get("thumbnail") or "").strip(),
            "duration_sec": float(info.get("duration") or 0.0),
            "chapters": chapters,
        }
        meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    # 2) Transcript (subtitles first; STT after video download if needed)
    segments: list[TranscriptSegment] = []
    subtitle_source = ""
    has_zh_subtitles = False

    if transcript_path.is_file():
        t_data = json.loads(transcript_path.read_text(encoding="utf-8"))
        segments = [TranscriptSegment(**s) for s in t_data.get("segments", [])]
        subtitle_source = str(t_data.get("subtitle_source", ""))
        has_zh_subtitles = bool(t_data.get("has_zh_subtitles", False))
        if on_progress:
            on_progress("extracting", f"复用已缓存字幕（{len(segments)} 句）", 15.0)
    else:
        if not subtitles_raw and not auto_captions_raw:
            info = await asyncio.to_thread(_extract_metadata_sync, youtube_url, settings)
            subtitles_raw = info.get("subtitles") or {}
            auto_captions_raw = info.get("automatic_captions") or {}

        en_track = _select_best_track(
            subtitles_raw,
            auto_captions_raw,
            preferred_langs=("en", "en-US", "en-GB", "en-orig"),
            fallback_any=True,
        )
        if en_track:
            _, fmts, src_label = en_track
            picked = _pick_format_url(fmts)
            if picked:
                ext, sub_url = picked
                try:
                    raw_sub = await asyncio.to_thread(_download_subtitle_text, sub_url, settings)
                    segments = (
                        parse_json3_subtitles(raw_sub)
                        if ext == "json3"
                        else parse_vtt_or_srt(raw_sub)
                    )
                    subtitle_source = src_label
                except Exception as exc:
                    logger.warning("Failed to download subtitle track %s: %s", src_label, exc)

        if segments:
            # Also try fetching Chinese subtitles for instant bilingual alignment
            zh_track = _select_best_track(
                subtitles_raw,
                auto_captions_raw,
                preferred_langs=("zh-Hans", "zh-CN", "zh", "zh-Hant", "zh-TW"),
                fallback_any=False,
            )
            if zh_track and not subtitle_source.endswith(zh_track[0]):
                _, zh_fmts, _ = zh_track
                zh_picked = _pick_format_url(zh_fmts)
                if zh_picked:
                    zext, zurl = zh_picked
                    try:
                        raw_zh = await asyncio.to_thread(_download_subtitle_text, zurl, settings)
                        zh_segs = (
                            parse_json3_subtitles(raw_zh)
                            if zext == "json3"
                            else parse_vtt_or_srt(raw_zh)
                        )
                        if zh_segs:
                            align_chinese_subtitles(segments, zh_segs)
                            has_zh_subtitles = any(bool(s.zh) for s in segments)
                    except Exception as exc:
                        logger.warning("Optional Chinese subtitle alignment failed: %s", exc)

            transcript_path.write_text(
                json.dumps(
                    {
                        "subtitle_source": subtitle_source,
                        "has_zh_subtitles": has_zh_subtitles,
                        "segments": [s.model_dump() for s in segments],
                    },
                    ensure_ascii=False,
                ),
                encoding="utf-8",
            )

    # 3) Download 720p raw.mp4 (if not already cached and frames not yet cached)
    have_frames_cache = frames_manifest_path.is_file() and frames_dir.is_dir()
    need_video = (not raw_video_path.is_file() or raw_video_path.stat().st_size == 0) and (
        not have_frames_cache or not segments
    )
    if need_video:
        if download_semaphore is not None:
            if download_semaphore.locked() and on_progress:
                on_progress("downloading", "排队等待视频下载（单任务串行防限流）…", 17.5)
            async with download_semaphore:
                if on_progress:
                    on_progress("downloading", "正在下载 720p 原视频（用于关键帧抽取与本地回放）…", 18.0)
                await asyncio.to_thread(_download_video_sync, youtube_url, raw_video_path, settings, on_progress)
        else:
            if on_progress:
                on_progress("downloading", "正在下载 720p 原视频（用于关键帧抽取与本地回放）…", 18.0)
            await asyncio.to_thread(_download_video_sync, youtube_url, raw_video_path, settings, on_progress)

    # 4) If still no subtitles, try STT fallback using raw.mp4
    if not segments:
        if not raw_video_path.is_file():
            raise ExtractionError("未找到可用字幕且缺少原视频文件，无法执行语音转写。")
        segments, subtitle_source = await _transcribe_with_stt(
            raw_video_path, course_dir, settings, on_progress
        )
        if not segments:
            raise ExtractionError("语音转写未返回有效字幕内容，请检查 STT 模型配置。")
        transcript_path.write_text(
            json.dumps(
                {
                    "subtitle_source": subtitle_source,
                    "has_zh_subtitles": False,
                    "segments": [s.model_dump() for s in segments],
                },
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    # 5) Extract & deduplicate keyframes
    frames: list[FrameInfo]
    if have_frames_cache:
        f_raw = json.loads(frames_manifest_path.read_text(encoding="utf-8"))
        valid_frames = [
            FrameInfo(**item)
            for item in f_raw
            if (frames_dir / item["filename"]).is_file()
        ]
        if valid_frames:
            frames = valid_frames
            if on_progress:
                on_progress("capturing_frames", f"复用已缓存关键帧（{len(frames)} 张）", 48.0)
        else:
            have_frames_cache = False
            frames = []
    else:
        frames = []

    if not have_frames_cache:
        if on_progress:
            on_progress("capturing_frames", "正在执行 FFmpeg 场景变化抽帧与 phash 去重…", 42.0)
        frames = await asyncio.to_thread(_extract_keyframes_sync, raw_video_path, frames_dir, settings)
        frames_manifest_path.write_text(
            json.dumps([f.model_dump() for f in frames], ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    if metadata.get("duration_sec", 0.0) <= 0.0 and raw_video_path.is_file():
        metadata["duration_sec"] = _probe_video_duration(raw_video_path)
        meta_path.write_text(json.dumps(metadata, ensure_ascii=False, indent=2), encoding="utf-8")

    raw_exists = raw_video_path.is_file()
    raw_size = raw_video_path.stat().st_size if raw_exists else 0

    return {
        "metadata": metadata,
        "segments": segments,
        "subtitle_source": subtitle_source,
        "has_zh_subtitles": has_zh_subtitles,
        "frames": frames,
        "raw_video_exists": raw_exists,
        "raw_video_size_bytes": raw_size,
    }
