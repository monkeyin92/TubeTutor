"""SQLite (WAL mode) persistence layer for TubeTutor."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from pydantic import BaseModel

from app.schemas import (
    AuditOmission,
    ChapterInfo,
    FrameInfo,
    GlossaryEntry,
    KeyConcept,
    QuizItem,
    TranscriptSegment,
)


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Database:
    """Thread-safe short-transaction SQLite wrapper with WAL concurrency."""

    def __init__(self, db_path: Path) -> None:
        self.db_path = db_path
        self.db_path.parent.mkdir(parents=True, exist_ok=True)
        self.init_schema()

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(
            str(self.db_path),
            timeout=30.0,
            isolation_level=None,  # explicit transactions
            check_same_thread=False,
        )
        conn.row_factory = sqlite3.Row
        try:
            conn.execute("PRAGMA journal_mode=WAL;")
            conn.execute("PRAGMA foreign_keys=ON;")
            conn.execute("PRAGMA busy_timeout=15000;")
            yield conn
        finally:
            conn.close()

    @contextmanager
    def transaction(self) -> Iterator[sqlite3.Connection]:
        with self.connect() as conn:
            conn.execute("BEGIN IMMEDIATE;")
            try:
                yield conn
                if conn.in_transaction:
                    conn.execute("COMMIT;")
            except Exception:
                if conn.in_transaction:
                    conn.execute("ROLLBACK;")
                raise

    def init_schema(self) -> None:
        # executescript() manages its own implicit commit in sqlite3
        with self.connect() as conn:
            conn.executescript(
                """
                CREATE TABLE IF NOT EXISTS courses (
                    id TEXT PRIMARY KEY,
                    youtube_url TEXT NOT NULL,
                    youtube_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    channel TEXT NOT NULL DEFAULT '',
                    thumbnail_url TEXT NOT NULL DEFAULT '',
                    duration_sec REAL NOT NULL DEFAULT 0,
                    chapters_json TEXT NOT NULL DEFAULT '[]',
                    subtitle_source TEXT NOT NULL DEFAULT '',
                    has_zh_subtitles INTEGER NOT NULL DEFAULT 0,
                    status TEXT NOT NULL DEFAULT 'queued',
                    stage_message TEXT NOT NULL DEFAULT '等待排队处理',
                    progress_percent REAL NOT NULL DEFAULT 0,
                    total_modules INTEGER NOT NULL DEFAULT 0,
                    completed_modules INTEGER NOT NULL DEFAULT 0,
                    overview_markdown TEXT NOT NULL DEFAULT '',
                    glossary_json TEXT NOT NULL DEFAULT '[]',
                    auto_cleanup_video INTEGER NOT NULL DEFAULT 0,
                    raw_video_exists INTEGER NOT NULL DEFAULT 0,
                    raw_video_size_bytes INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS frames (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
                    filename TEXT NOT NULL,
                    timestamp REAL NOT NULL,
                    phash TEXT NOT NULL,
                    scene_score REAL NOT NULL DEFAULT 0,
                    width INTEGER NOT NULL DEFAULT 0,
                    height INTEGER NOT NULL DEFAULT 0,
                    UNIQUE(course_id, filename)
                );

                CREATE INDEX IF NOT EXISTS idx_frames_course_ts
                    ON frames(course_id, timestamp);

                CREATE TABLE IF NOT EXISTS modules (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
                    module_index INTEGER NOT NULL,
                    chapter_title TEXT NOT NULL DEFAULT '',
                    title TEXT NOT NULL,
                    start_sec REAL NOT NULL,
                    end_sec REAL NOT NULL,
                    segments_json TEXT NOT NULL DEFAULT '[]',
                    zh_translated INTEGER NOT NULL DEFAULT 0,
                    frame_filenames_json TEXT NOT NULL DEFAULT '[]',
                    pass1_markdown TEXT NOT NULL DEFAULT '',
                    lecture_markdown TEXT NOT NULL DEFAULT '',
                    audit_status TEXT NOT NULL DEFAULT 'pending',
                    audit_summary TEXT NOT NULL DEFAULT '',
                    audit_omissions_json TEXT NOT NULL DEFAULT '[]',
                    key_concepts_json TEXT NOT NULL DEFAULT '[]',
                    quizzes_json TEXT NOT NULL DEFAULT '[]',
                    status TEXT NOT NULL DEFAULT 'pending',
                    is_completed INTEGER NOT NULL DEFAULT 0,
                    error_message TEXT,
                    updated_at TEXT NOT NULL,
                    UNIQUE(course_id, module_index)
                );

                CREATE INDEX IF NOT EXISTS idx_modules_course_idx
                    ON modules(course_id, module_index);

                CREATE TABLE IF NOT EXISTS tutor_messages (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
                    module_id INTEGER NOT NULL REFERENCES modules(id) ON DELETE CASCADE,
                    role TEXT NOT NULL,
                    content TEXT NOT NULL,
                    quoted_text TEXT,
                    included_images INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL
                );

                CREATE INDEX IF NOT EXISTS idx_tutor_module
                    ON tutor_messages(module_id, id);

                CREATE TABLE IF NOT EXISTS quiz_attempts (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
                    module_id INTEGER NOT NULL REFERENCES modules(id) ON DELETE CASCADE,
                    quiz_index INTEGER NOT NULL,
                    user_answer TEXT NOT NULL,
                    is_correct INTEGER,
                    score INTEGER,
                    ai_feedback TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    UNIQUE(module_id, quiz_index)
                );

                CREATE TABLE IF NOT EXISTS app_settings (
                    id INTEGER PRIMARY KEY CHECK(id = 1),
                    revision INTEGER NOT NULL DEFAULT 1,
                    config_json TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS playlists (
                    id TEXT PRIMARY KEY,
                    youtube_url TEXT NOT NULL,
                    youtube_playlist_id TEXT NOT NULL,
                    title TEXT NOT NULL,
                    channel TEXT NOT NULL DEFAULT '',
                    thumbnail_url TEXT NOT NULL DEFAULT '',
                    description TEXT NOT NULL DEFAULT '',
                    auto_cleanup_video INTEGER NOT NULL DEFAULT 0,
                    created_at TEXT NOT NULL,
                    updated_at TEXT NOT NULL
                );

                CREATE TABLE IF NOT EXISTS practice_submissions (
                    id INTEGER PRIMARY KEY AUTOINCREMENT,
                    course_id TEXT NOT NULL REFERENCES courses(id) ON DELETE CASCADE,
                    module_id INTEGER NOT NULL REFERENCES modules(id) ON DELETE CASCADE,
                    lab_index INTEGER NOT NULL,
                    mode TEXT NOT NULL DEFAULT 'fill_core',
                    user_code TEXT NOT NULL DEFAULT '',
                    user_notes TEXT NOT NULL DEFAULT '',
                    passed INTEGER,
                    score INTEGER,
                    test_output TEXT NOT NULL DEFAULT '',
                    ai_feedback TEXT NOT NULL DEFAULT '',
                    updated_at TEXT NOT NULL,
                    UNIQUE(module_id, lab_index)
                );
                """
            )
            # Idempotent column migrations for existing TubeTutor databases
            self._ensure_column(conn, "courses", "knowledge_map_json", "TEXT NOT NULL DEFAULT '{}'")
            self._ensure_column(conn, "modules", "learning_objectives_json", "TEXT NOT NULL DEFAULT '[]'")
            self._ensure_column(conn, "modules", "estimated_minutes", "INTEGER NOT NULL DEFAULT 5")
            self._ensure_column(conn, "modules", "tldr_hook", "TEXT NOT NULL DEFAULT ''")
            self._ensure_column(conn, "modules", "illustrations_json", "TEXT NOT NULL DEFAULT '[]'")
            self._ensure_column(conn, "modules", "practice_labs_json", "TEXT NOT NULL DEFAULT '[]'")
            self._ensure_column(conn, "courses", "playlist_id", "TEXT REFERENCES playlists(id) ON DELETE CASCADE")
            self._ensure_column(conn, "courses", "playlist_index", "INTEGER NOT NULL DEFAULT 0")
            conn.execute("CREATE INDEX IF NOT EXISTS idx_courses_playlist ON courses(playlist_id, playlist_index);")

    @staticmethod
    def _ensure_column(conn: sqlite3.Connection, table: str, column: str, definition: str) -> None:
        cols = {row["name"] for row in conn.execute(f"PRAGMA table_info({table})").fetchall()}
        if column not in cols:
            conn.execute(f"ALTER TABLE {table} ADD COLUMN {column} {definition}")

    # ---------------- Runtime App Settings ----------------

    def get_app_settings(self) -> tuple[int, dict[str, Any]] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT revision, config_json FROM app_settings WHERE id = 1").fetchone()
        if not row:
            return None
        return int(row["revision"]), json.loads(row["config_json"] or "{}")

    def save_app_settings(self, config_dict: dict[str, Any]) -> int:
        now = utc_now_iso()
        serialized = json.dumps(config_dict, ensure_ascii=False)
        with self.transaction() as conn:
            row = conn.execute("SELECT revision FROM app_settings WHERE id = 1").fetchone()
            if row:
                new_rev = int(row["revision"]) + 1
                conn.execute(
                    "UPDATE app_settings SET revision = ?, config_json = ?, updated_at = ? WHERE id = 1",
                    (new_rev, serialized, now),
                )
            else:
                new_rev = 1
                conn.execute(
                    "INSERT INTO app_settings (id, revision, config_json, updated_at) VALUES (1, 1, ?, ?)",
                    (serialized, now),
                )
        return new_rev

    def mark_interrupted_courses_failed(self) -> int:
        """On startup, convert stale in-progress jobs into resumable failed states."""
        now = utc_now_iso()
        active_statuses = (
            "queued",
            "extracting",
            "downloading",
            "capturing_frames",
            "chunking",
            "generating",
            "summarizing",
        )
        placeholders = ",".join("?" for _ in active_statuses)
        with self.transaction() as conn:
            cur = conn.execute(
                f"""
                UPDATE courses
                SET status = 'failed',
                    stage_message = '服务重启中断，可点击「断点继续」恢复',
                    error_message = '服务在任务执行期间重启，已完成阶段与章节已安全保留。',
                    updated_at = ?
                WHERE status IN ({placeholders})
                """,
                (now, *active_statuses),
            )
            conn.execute(
                """
                UPDATE modules
                SET status = CASE
                    WHEN pass1_markdown != '' AND audit_status IN ('passed', 'supplemented', 'skipped')
                    THEN 'completed'
                    ELSE 'pending'
                END,
                updated_at = ?
                WHERE status IN ('generating', 'auditing')
                """,
                (now,),
            )
            return cur.rowcount

    # ---------------- Courses ----------------

    def create_course(
        self,
        *,
        course_id: str,
        youtube_url: str,
        youtube_id: str,
        title: str,
        auto_cleanup_video: bool = False,
        playlist_id: str | None = None,
        playlist_index: int = 0,
        channel: str = "",
        duration_sec: float = 0.0,
        thumbnail_url: str | None = None,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        resolved_thumb = thumbnail_url or f"https://i.ytimg.com/vi/{youtube_id}/hqdefault.jpg"
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO courses (
                    id, youtube_url, youtube_id, title, channel, thumbnail_url, duration_sec,
                    playlist_id, playlist_index,
                    status, stage_message, progress_percent,
                    auto_cleanup_video, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'queued', '已加入队列，准备提取视频信息', 2.0, ?, ?, ?)
                """,
                (
                    course_id,
                    youtube_url,
                    youtube_id,
                    title,
                    channel,
                    resolved_thumb,
                    float(duration_sec or 0.0),
                    playlist_id,
                    int(playlist_index or 0),
                    1 if auto_cleanup_video else 0,
                    now,
                    now,
                ),
            )
        row = self.get_course(course_id)
        assert row is not None
        return row

    def update_course(self, course_id: str, **fields: Any) -> None:
        if not fields:
            return
        fields["updated_at"] = utc_now_iso()
        assignments = []
        values: list[Any] = []
        for key, value in fields.items():
            if key in ("chapters",):
                assignments.append("chapters_json = ?")
                values.append(
                    json.dumps(
                        [c.model_dump() if isinstance(c, BaseModel) else c for c in value],
                        ensure_ascii=False,
                    )
                )
            elif key in ("glossary",):
                assignments.append("glossary_json = ?")
                values.append(
                    json.dumps(
                        [g.model_dump() if isinstance(g, BaseModel) else g for g in value],
                        ensure_ascii=False,
                    )
                )
            elif key in ("knowledge_map",):
                assignments.append("knowledge_map_json = ?")
                km_payload = value.model_dump() if isinstance(value, BaseModel) else (value if isinstance(value, dict) else {})
                values.append(json.dumps(km_payload, ensure_ascii=False))
            elif key in ("has_zh_subtitles", "auto_cleanup_video", "raw_video_exists"):
                assignments.append(f"{key} = ?")
                values.append(1 if value else 0)
            else:
                assignments.append(f"{key} = ?")
                values.append(value)
        values.append(course_id)
        with self.transaction() as conn:
            conn.execute(
                f"UPDATE courses SET {', '.join(assignments)} WHERE id = ?",
                values,
            )

    def get_course(self, course_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute(
                """
                SELECT c.*,
                       (SELECT COUNT(*) FROM modules m WHERE m.course_id = c.id AND m.is_completed = 1) AS learned_modules,
                       (SELECT COUNT(*) FROM frames f WHERE f.course_id = c.id) AS frames_count
                FROM courses c
                WHERE c.id = ?
                """,
                (course_id,),
            ).fetchone()
        return self._row_to_course(row) if row else None

    def list_courses(
        self,
        *,
        scope: str = "all",
        playlist_id: str | None = None,
    ) -> list[dict[str, Any]]:
        base_sql = """
                SELECT c.*,
                       (SELECT COUNT(*) FROM modules m WHERE m.course_id = c.id AND m.is_completed = 1) AS learned_modules,
                       (SELECT COUNT(*) FROM frames f WHERE f.course_id = c.id) AS frames_count
                FROM courses c
        """
        params: tuple[Any, ...] = ()
        if playlist_id is not None:
            sql = base_sql + " WHERE c.playlist_id = ? ORDER BY c.playlist_index ASC, c.created_at ASC"
            params = (playlist_id,)
        elif scope == "single":
            sql = base_sql + " WHERE c.playlist_id IS NULL ORDER BY c.created_at DESC"
        elif scope == "playlist":
            sql = base_sql + " WHERE c.playlist_id IS NOT NULL ORDER BY c.created_at DESC"
        else:
            sql = base_sql + " ORDER BY c.created_at DESC"
        with self.connect() as conn:
            rows = conn.execute(sql, params).fetchall()
        return [self._row_to_course(r) for r in rows]

    def get_existing_youtube_ids(self) -> set[str]:
        with self.connect() as conn:
            rows = conn.execute("SELECT DISTINCT youtube_id FROM courses").fetchall()
        return {str(r["youtube_id"]) for r in rows if r["youtube_id"]}

    def get_course_playlist_nav(self, course_id: str) -> dict[str, Any]:
        empty = {
            "playlist_title": None,
            "playlist_total": 0,
            "prev_course_id": None,
            "next_course_id": None,
        }
        with self.connect() as conn:
            cur_row = conn.execute(
                "SELECT playlist_id FROM courses WHERE id = ?",
                (course_id,),
            ).fetchone()
            if not cur_row or not cur_row["playlist_id"]:
                return empty
            pl_id = cur_row["playlist_id"]
            pl_row = conn.execute(
                "SELECT title FROM playlists WHERE id = ?",
                (pl_id,),
            ).fetchone()
            siblings = conn.execute(
                """
                SELECT id FROM courses
                WHERE playlist_id = ?
                ORDER BY playlist_index ASC, created_at ASC
                """,
                (pl_id,),
            ).fetchall()
        sibling_ids = [str(r["id"]) for r in siblings]
        try:
            idx = sibling_ids.index(course_id)
        except ValueError:
            return empty
        return {
            "playlist_title": str(pl_row["title"]) if pl_row else None,
            "playlist_total": len(sibling_ids),
            "prev_course_id": sibling_ids[idx - 1] if idx > 0 else None,
            "next_course_id": sibling_ids[idx + 1] if idx + 1 < len(sibling_ids) else None,
        }

    # ---------------- Playlists ----------------

    def create_playlist(
        self,
        *,
        playlist_id: str,
        youtube_url: str,
        youtube_playlist_id: str,
        title: str,
        channel: str = "",
        thumbnail_url: str = "",
        description: str = "",
        auto_cleanup_video: bool = False,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO playlists (
                    id, youtube_url, youtube_playlist_id, title, channel,
                    thumbnail_url, description, auto_cleanup_video, created_at, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    playlist_id,
                    youtube_url,
                    youtube_playlist_id,
                    title,
                    channel,
                    thumbnail_url,
                    description,
                    1 if auto_cleanup_video else 0,
                    now,
                    now,
                ),
            )
            row = conn.execute("SELECT * FROM playlists WHERE id = ?", (playlist_id,)).fetchone()
        assert row is not None
        return self._build_playlist_dict(row, [])

    @staticmethod
    def _build_playlist_dict(
        row: sqlite3.Row,
        child_courses: list[dict[str, Any]],
    ) -> dict[str, Any]:
        active_statuses = {
            "queued",
            "extracting",
            "downloading",
            "capturing_frames",
            "chunking",
            "generating",
            "summarizing",
        }
        total_videos = len(child_courses)
        completed_videos = sum(1 for c in child_courses if c["status"] == "completed")
        active_videos = sum(1 for c in child_courses if c["status"] in active_statuses)
        paused_videos = sum(1 for c in child_courses if c["status"] == "paused_image_config")
        failed_videos = sum(1 for c in child_courses if c["status"] == "failed")
        queued_videos = sum(1 for c in child_courses if c["status"] == "queued")
        total_modules = sum(int(c.get("total_modules") or 0) for c in child_courses)
        learned_modules = sum(int(c.get("learned_modules") or 0) for c in child_courses)
        total_duration_sec = sum(float(c.get("duration_sec") or 0.0) for c in child_courses)
        progress_percent = (
            round(sum(float(c.get("progress_percent") or 0.0) for c in child_courses) / total_videos, 1)
            if total_videos > 0
            else 0.0
        )

        if total_videos == 0:
            status = "completed"
        elif active_videos > 0:
            status = "generating"
        elif completed_videos == total_videos:
            status = "completed"
        elif paused_videos > 0:
            status = "paused_image_config"
        elif failed_videos > 0 and completed_videos > 0:
            status = "partial_failed"
        else:
            status = "failed"

        thumb = row["thumbnail_url"] or (child_courses[0]["thumbnail_url"] if child_courses else "")
        return {
            "id": row["id"],
            "youtube_url": row["youtube_url"],
            "youtube_playlist_id": row["youtube_playlist_id"],
            "title": row["title"],
            "channel": row["channel"] or "",
            "thumbnail_url": thumb,
            "description": row["description"] or "",
            "auto_cleanup_video": bool(row["auto_cleanup_video"]),
            "status": status,
            "total_videos": total_videos,
            "completed_videos": completed_videos,
            "active_videos": active_videos,
            "paused_videos": paused_videos,
            "failed_videos": failed_videos,
            "queued_videos": queued_videos,
            "total_modules": total_modules,
            "learned_modules": learned_modules,
            "total_duration_sec": total_duration_sec,
            "progress_percent": progress_percent,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    def list_playlists(self) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute("SELECT * FROM playlists ORDER BY created_at DESC").fetchall()
        results: list[dict[str, Any]] = []
        for row in rows:
            children = self.list_courses(playlist_id=row["id"])
            results.append(self._build_playlist_dict(row, children))
        return results

    def get_playlist(self, playlist_id: str) -> dict[str, Any] | None:
        with self.connect() as conn:
            row = conn.execute("SELECT * FROM playlists WHERE id = ?", (playlist_id,)).fetchone()
        if not row:
            return None
        children = self.list_courses(playlist_id=playlist_id)
        data = self._build_playlist_dict(row, children)
        data["courses"] = children
        return data

    def delete_playlist(self, playlist_id: str) -> list[str]:
        with self.transaction() as conn:
            rows = conn.execute(
                "SELECT id FROM courses WHERE playlist_id = ?",
                (playlist_id,),
            ).fetchall()
            child_ids = [str(r["id"]) for r in rows]
            conn.execute("DELETE FROM courses WHERE playlist_id = ?", (playlist_id,))
            conn.execute("DELETE FROM playlists WHERE id = ?", (playlist_id,))
        return child_ids

    def delete_course(self, course_id: str) -> bool:
        with self.transaction() as conn:
            cur = conn.execute("DELETE FROM courses WHERE id = ?", (course_id,))
            return cur.rowcount > 0

    def recount_completed_modules(self, course_id: str) -> tuple[int, int]:
        with self.transaction() as conn:
            row = conn.execute(
                """
                SELECT COUNT(*) AS total,
                       SUM(CASE WHEN status = 'completed' THEN 1 ELSE 0 END) AS completed
                FROM modules WHERE course_id = ?
                """,
                (course_id,),
            ).fetchone()
            total = int(row["total"] or 0)
            completed = int(row["completed"] or 0)
            conn.execute(
                "UPDATE courses SET total_modules = ?, completed_modules = ?, updated_at = ? WHERE id = ?",
                (total, completed, utc_now_iso(), course_id),
            )
            return completed, total

    @staticmethod
    def _row_to_course(row: sqlite3.Row) -> dict[str, Any]:
        return {
            "id": row["id"],
            "youtube_url": row["youtube_url"],
            "youtube_id": row["youtube_id"],
            "title": row["title"],
            "channel": row["channel"],
            "thumbnail_url": row["thumbnail_url"],
            "duration_sec": float(row["duration_sec"] or 0.0),
            "chapters": json.loads(row["chapters_json"] or "[]"),
            "subtitle_source": row["subtitle_source"],
            "has_zh_subtitles": bool(row["has_zh_subtitles"]),
            "status": row["status"],
            "stage_message": row["stage_message"],
            "progress_percent": float(row["progress_percent"] or 0.0),
            "total_modules": int(row["total_modules"] or 0),
            "completed_modules": int(row["completed_modules"] or 0),
            "learned_modules": int(row["learned_modules"] or 0),
            "frames_count": int(row["frames_count"] or 0),
            "overview_markdown": row["overview_markdown"] or "",
            "knowledge_map": json.loads(row["knowledge_map_json"] or "{}") if "knowledge_map_json" in row.keys() else {},
            "glossary": json.loads(row["glossary_json"] or "[]"),
            "auto_cleanup_video": bool(row["auto_cleanup_video"]),
            "raw_video_exists": bool(row["raw_video_exists"]),
            "raw_video_size_bytes": int(row["raw_video_size_bytes"] or 0),
            "error_message": row["error_message"],
            "playlist_id": row["playlist_id"] if "playlist_id" in row.keys() else None,
            "playlist_index": int(row["playlist_index"] or 0) if "playlist_index" in row.keys() else 0,
            "created_at": row["created_at"],
            "updated_at": row["updated_at"],
        }

    # ---------------- Frames ----------------

    def replace_frames(self, course_id: str, frames: list[FrameInfo]) -> list[dict[str, Any]]:
        with self.transaction() as conn:
            conn.execute("DELETE FROM frames WHERE course_id = ?", (course_id,))
            conn.executemany(
                """
                INSERT INTO frames (course_id, filename, timestamp, phash, scene_score, width, height)
                VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                [
                    (
                        course_id,
                        f.filename,
                        float(f.timestamp),
                        f.phash,
                        float(f.scene_score),
                        int(f.width),
                        int(f.height),
                    )
                    for f in frames
                ],
            )
        return self.list_frames(course_id)

    def list_frames(self, course_id: str) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM frames WHERE course_id = ? ORDER BY timestamp ASC, id ASC",
                (course_id,),
            ).fetchall()
        return [
            {
                "id": row["id"],
                "filename": row["filename"],
                "timestamp": float(row["timestamp"]),
                "phash": row["phash"],
                "scene_score": float(row["scene_score"]),
                "width": int(row["width"]),
                "height": int(row["height"]),
            }
            for row in rows
        ]

    # ---------------- Modules ----------------

    def upsert_modules(self, course_id: str, chunks: list[dict[str, Any]]) -> list[dict[str, Any]]:
        """Create module rows if they do not exist yet, preserving completed work on resume."""
        now = utc_now_iso()
        with self.transaction() as conn:
            existing_count = conn.execute(
                "SELECT COUNT(*) AS cnt FROM modules WHERE course_id = ?",
                (course_id,),
            ).fetchone()["cnt"]
            if existing_count > 0:
                return self.list_modules(course_id)
            for chunk in chunks:
                segments_payload = [
                    s.model_dump() if isinstance(s, TranscriptSegment) else s
                    for s in chunk.get("segments", [])
                ]
                has_zh = any(bool(s.get("zh")) for s in segments_payload)
                conn.execute(
                    """
                    INSERT INTO modules (
                        course_id, module_index, chapter_title, title,
                        start_sec, end_sec, segments_json, zh_translated,
                        frame_filenames_json, status, updated_at
                    ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, 'pending', ?)
                    """,
                    (
                        course_id,
                        int(chunk["module_index"]),
                        chunk.get("chapter_title", ""),
                        chunk["title"],
                        float(chunk["start_sec"]),
                        float(chunk["end_sec"]),
                        json.dumps(segments_payload, ensure_ascii=False),
                        1 if has_zh else 0,
                        json.dumps(chunk.get("frame_filenames", []), ensure_ascii=False),
                        now,
                    ),
                )
            conn.execute(
                "UPDATE courses SET total_modules = ?, completed_modules = 0, updated_at = ? WHERE id = ?",
                (len(chunks), now, course_id),
            )
        return self.list_modules(course_id)

    def update_module(self, module_id: int, **fields: Any) -> None:
        if not fields:
            return
        fields["updated_at"] = utc_now_iso()
        assignments = []
        values: list[Any] = []
        json_map = {
            "segments": "segments_json",
            "frame_filenames": "frame_filenames_json",
            "audit_omissions": "audit_omissions_json",
            "key_concepts": "key_concepts_json",
            "quizzes": "quizzes_json",
            "learning_objectives": "learning_objectives_json",
            "illustrations": "illustrations_json",
            "practice_labs": "practice_labs_json",
        }
        for key, value in fields.items():
            if key in json_map:
                assignments.append(f"{json_map[key]} = ?")
                normalized = [
                    item.model_dump() if isinstance(item, BaseModel) else item
                    for item in value
                ]
                values.append(json.dumps(normalized, ensure_ascii=False))
            elif key in ("zh_translated", "is_completed"):
                assignments.append(f"{key} = ?")
                values.append(1 if value else 0)
            else:
                assignments.append(f"{key} = ?")
                values.append(value)
        values.append(module_id)
        with self.transaction() as conn:
            conn.execute(
                f"UPDATE modules SET {', '.join(assignments)} WHERE id = ?",
                values,
            )

    def list_modules(self, course_id: str) -> list[dict[str, Any]]:
        frame_map = {f["filename"]: f for f in self.list_frames(course_id)}
        with self.connect() as conn:
            rows = conn.execute(
                "SELECT * FROM modules WHERE course_id = ? ORDER BY module_index ASC",
                (course_id,),
            ).fetchall()
        return [self._row_to_module(r, frame_map) for r in rows]

    def get_module(self, course_id: str, module_id: int) -> dict[str, Any] | None:
        frame_map = {f["filename"]: f for f in self.list_frames(course_id)}
        with self.connect() as conn:
            row = conn.execute(
                "SELECT * FROM modules WHERE course_id = ? AND id = ?",
                (course_id, module_id),
            ).fetchone()
        return self._row_to_module(row, frame_map) if row else None

    @staticmethod
    def _row_to_module(
        row: sqlite3.Row, frame_map: dict[str, dict[str, Any]]
    ) -> dict[str, Any]:
        filenames: list[str] = json.loads(row["frame_filenames_json"] or "[]")
        bound_frames = [frame_map[fn] for fn in filenames if fn in frame_map]
        omissions = json.loads(row["audit_omissions_json"] or "[]")
        return {
            "id": int(row["id"]),
            "course_id": row["course_id"],
            "module_index": int(row["module_index"]),
            "chapter_title": row["chapter_title"] or "",
            "title": row["title"],
            "start_sec": float(row["start_sec"]),
            "end_sec": float(row["end_sec"]),
            "segments": json.loads(row["segments_json"] or "[]"),
            "zh_translated": bool(row["zh_translated"]),
            "frame_filenames": filenames,
            "bound_frames": bound_frames,
            "frame_count": len(bound_frames),
            "pass1_markdown": row["pass1_markdown"] or "",
            "lecture_markdown": row["lecture_markdown"] or "",
            "audit_status": row["audit_status"],
            "audit_summary": row["audit_summary"] or "",
            "audit_omissions": omissions,
            "audit_omissions_count": len(omissions),
            "key_concepts": json.loads(row["key_concepts_json"] or "[]"),
            "quizzes": json.loads(row["quizzes_json"] or "[]"),
            "learning_objectives": json.loads(row["learning_objectives_json"] or "[]") if "learning_objectives_json" in row.keys() else [],
            "estimated_minutes": int(row["estimated_minutes"] or 5) if "estimated_minutes" in row.keys() else 5,
            "tldr_hook": (row["tldr_hook"] or "") if "tldr_hook" in row.keys() else "",
            "illustrations": json.loads(row["illustrations_json"] or "[]") if "illustrations_json" in row.keys() else [],
            "practice_labs": json.loads(row["practice_labs_json"] or "[]") if "practice_labs_json" in row.keys() else [],
            "status": row["status"],
            "is_completed": bool(row["is_completed"]),
            "error_message": row["error_message"],
            "updated_at": row["updated_at"],
        }

    # ---------------- Tutor Messages ----------------

    def list_tutor_messages(self, course_id: str, module_id: int) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM tutor_messages
                WHERE course_id = ? AND module_id = ?
                ORDER BY id ASC
                """,
                (course_id, module_id),
            ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "course_id": r["course_id"],
                "module_id": int(r["module_id"]),
                "role": r["role"],
                "content": r["content"],
                "quoted_text": r["quoted_text"],
                "included_images": bool(r["included_images"]),
                "created_at": r["created_at"],
            }
            for r in rows
        ]

    def add_tutor_message(
        self,
        *,
        course_id: str,
        module_id: int,
        role: str,
        content: str,
        quoted_text: str | None = None,
        included_images: bool = False,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        with self.transaction() as conn:
            cur = conn.execute(
                """
                INSERT INTO tutor_messages (
                    course_id, module_id, role, content, quoted_text, included_images, created_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?)
                """,
                (
                    course_id,
                    module_id,
                    role,
                    content,
                    quoted_text,
                    1 if included_images else 0,
                    now,
                ),
            )
            msg_id = int(cur.lastrowid or 0)
        return {
            "id": msg_id,
            "course_id": course_id,
            "module_id": module_id,
            "role": role,
            "content": content,
            "quoted_text": quoted_text,
            "included_images": included_images,
            "created_at": now,
        }

    def clear_tutor_messages(self, course_id: str, module_id: int) -> int:
        with self.transaction() as conn:
            cur = conn.execute(
                "DELETE FROM tutor_messages WHERE course_id = ? AND module_id = ?",
                (course_id, module_id),
            )
            return cur.rowcount

    # ---------------- Practice Submissions ----------------

    def list_practice_submissions(self, course_id: str, module_id: int) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM practice_submissions
                WHERE course_id = ? AND module_id = ?
                ORDER BY lab_index ASC
                """,
                (course_id, module_id),
            ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "course_id": r["course_id"],
                "module_id": int(r["module_id"]),
                "lab_index": int(r["lab_index"]),
                "mode": r["mode"],
                "user_code": r["user_code"] or "",
                "user_notes": r["user_notes"] or "",
                "passed": None if r["passed"] is None else bool(r["passed"]),
                "score": r["score"],
                "test_output": r["test_output"] or "",
                "ai_feedback": r["ai_feedback"] or "",
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    def upsert_practice_submission(
        self,
        *,
        course_id: str,
        module_id: int,
        lab_index: int,
        mode: str,
        user_code: str,
        user_notes: str,
        passed: bool | None,
        score: int | None,
        test_output: str,
        ai_feedback: str,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        passed_int = None if passed is None else (1 if passed else 0)
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO practice_submissions (
                    course_id, module_id, lab_index, mode, user_code, user_notes,
                    passed, score, test_output, ai_feedback, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(module_id, lab_index) DO UPDATE SET
                    mode = excluded.mode,
                    user_code = excluded.user_code,
                    user_notes = excluded.user_notes,
                    passed = excluded.passed,
                    score = excluded.score,
                    test_output = excluded.test_output,
                    ai_feedback = excluded.ai_feedback,
                    updated_at = excluded.updated_at
                """,
                (
                    course_id,
                    module_id,
                    lab_index,
                    mode,
                    user_code,
                    user_notes,
                    passed_int,
                    score,
                    test_output,
                    ai_feedback,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM practice_submissions WHERE module_id = ? AND lab_index = ?",
                (module_id, lab_index),
            ).fetchone()
        return {
            "id": int(row["id"]),
            "course_id": row["course_id"],
            "module_id": int(row["module_id"]),
            "lab_index": int(row["lab_index"]),
            "mode": row["mode"],
            "user_code": row["user_code"] or "",
            "user_notes": row["user_notes"] or "",
            "passed": None if row["passed"] is None else bool(row["passed"]),
            "score": row["score"],
            "test_output": row["test_output"] or "",
            "ai_feedback": row["ai_feedback"] or "",
            "updated_at": row["updated_at"],
        }

    # ---------------- Quiz Attempts ----------------

    def list_quiz_attempts(self, course_id: str, module_id: int) -> list[dict[str, Any]]:
        with self.connect() as conn:
            rows = conn.execute(
                """
                SELECT * FROM quiz_attempts
                WHERE course_id = ? AND module_id = ?
                ORDER BY quiz_index ASC
                """,
                (course_id, module_id),
            ).fetchall()
        return [
            {
                "id": int(r["id"]),
                "course_id": r["course_id"],
                "module_id": int(r["module_id"]),
                "quiz_index": int(r["quiz_index"]),
                "user_answer": r["user_answer"],
                "is_correct": None if r["is_correct"] is None else bool(r["is_correct"]),
                "score": r["score"],
                "ai_feedback": r["ai_feedback"] or "",
                "updated_at": r["updated_at"],
            }
            for r in rows
        ]

    def upsert_quiz_attempt(
        self,
        *,
        course_id: str,
        module_id: int,
        quiz_index: int,
        user_answer: str,
        is_correct: bool | None,
        score: int | None,
        ai_feedback: str,
    ) -> dict[str, Any]:
        now = utc_now_iso()
        is_correct_int = None if is_correct is None else (1 if is_correct else 0)
        with self.transaction() as conn:
            conn.execute(
                """
                INSERT INTO quiz_attempts (
                    course_id, module_id, quiz_index, user_answer,
                    is_correct, score, ai_feedback, updated_at
                ) VALUES (?, ?, ?, ?, ?, ?, ?, ?)
                ON CONFLICT(module_id, quiz_index) DO UPDATE SET
                    user_answer = excluded.user_answer,
                    is_correct = excluded.is_correct,
                    score = excluded.score,
                    ai_feedback = excluded.ai_feedback,
                    updated_at = excluded.updated_at
                """,
                (
                    course_id,
                    module_id,
                    quiz_index,
                    user_answer,
                    is_correct_int,
                    score,
                    ai_feedback,
                    now,
                ),
            )
            row = conn.execute(
                "SELECT * FROM quiz_attempts WHERE module_id = ? AND quiz_index = ?",
                (module_id, quiz_index),
            ).fetchone()
        return {
            "id": int(row["id"]),
            "course_id": row["course_id"],
            "module_id": int(row["module_id"]),
            "quiz_index": int(row["quiz_index"]),
            "user_answer": row["user_answer"],
            "is_correct": None if row["is_correct"] is None else bool(row["is_correct"]),
            "score": row["score"],
            "ai_feedback": row["ai_feedback"] or "",
            "updated_at": row["updated_at"],
        }
