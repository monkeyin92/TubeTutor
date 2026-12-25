import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import {
  AlertCircle,
  ArrowLeft,
  Bookmark,
  BookOpen,
  CheckCircle2,
  Clock,
  Download,
  ExternalLink,
  HardDrive,
  Layers,
  Loader2,
  PlayCircle,
  RotateCcw,
  Trash2,
} from 'lucide-react';
import { api, subscribeCourseEvents } from '../api/client';
import { AppTopNav } from '../components/AppTopNav';
import type { CourseSummary, HealthStatus, PlaylistDetail } from '../types/course';
import { formatBytes, formatTime, isCourseActive } from '../utils/format';
import {
  formatPlaylistReadingLabel,
  formatReadingPositionLabel,
  getAllReadingRecords,
  getLatestPlaylistReadingRecord,
  removePlaylistReadingRecords,
  removeReadingRecord,
  type ReadingRecord,
} from '../utils/readingHistory';

interface PlaylistDetailPageProps {
  dark: boolean;
  onToggleTheme: () => void;
}

export function PlaylistDetailPage({ dark, onToggleTheme }: PlaylistDetailPageProps) {
  const { playlistId } = useParams<{ playlistId: string }>();
  const navigate = useNavigate();

  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [playlist, setPlaylist] = useState<PlaylistDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [readingMap, setReadingMap] = useState<Record<string, ReadingRecord>>(() =>
    getAllReadingRecords()
  );
  const sseMapRef = useRef<Record<string, () => void>>({});

  useEffect(() => {
    const syncReading = () => setReadingMap(getAllReadingRecords());
    syncReading();
    window.addEventListener('focus', syncReading);
    window.addEventListener('storage', syncReading);
    return () => {
      window.removeEventListener('focus', syncReading);
      window.removeEventListener('storage', syncReading);
    };
  }, []);

  const loadHealth = useCallback((next?: HealthStatus) => {
    if (next) {
      setHealth(next);
      return;
    }
    api.getHealth().then(setHealth).catch(() => undefined);
  }, []);

  const loadPlaylist = useCallback(async () => {
    if (!playlistId) return;
    try {
      const data = await api.getPlaylist(playlistId);
      setPlaylist(data);
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载课程列表失败');
    } finally {
      setLoading(false);
    }
  }, [playlistId]);

  useEffect(() => {
    loadHealth();
    setLoading(true);
    void loadPlaylist();
    return () => {
      Object.values(sseMapRef.current).forEach((fn) => fn());
      sseMapRef.current = {};
    };
  }, [loadHealth, loadPlaylist]);

  // Poll while queued/active courses exist so aggregate counts stay accurate
  useEffect(() => {
    if (!playlist || playlist.active_videos === 0) return;
    const timer = window.setInterval(() => {
      void loadPlaylist();
    }, 3000);
    return () => window.clearInterval(timer);
  }, [playlist, loadPlaylist]);

  // Live SSE subscriptions for actively processing (non-queued) episodes
  useEffect(() => {
    if (!playlist) return;
    const liveIds = new Set(
      playlist.courses
        .filter((c) => isCourseActive(c.status) && c.status !== 'queued')
        .map((c) => c.id)
    );
    for (const id of liveIds) {
      if (!sseMapRef.current[id]) {
        sseMapRef.current[id] = subscribeCourseEvents(id, (snap) => {
          setPlaylist((prev) => {
            if (!prev) return prev;
            const nextCourses = prev.courses.map((c) =>
              c.id === snap.course.id ? { ...c, ...snap.course } : c
            );
            return { ...prev, courses: nextCourses };
          });
          if (!isCourseActive(snap.course.status)) {
            sseMapRef.current[id]?.();
            delete sseMapRef.current[id];
            void loadPlaylist();
          }
        });
      }
    }
    for (const id of Object.keys(sseMapRef.current)) {
      if (!liveIds.has(id)) {
        sseMapRef.current[id]?.();
        delete sseMapRef.current[id];
      }
    }
  }, [playlist, loadPlaylist]);

  const handleResumeAll = async () => {
    if (!playlistId) return;
    try {
      const updated = await api.resumePlaylistAll(playlistId);
      setPlaylist(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : '全部续传失败');
    }
  };

  const handleResumeOne = async (courseId: string) => {
    try {
      await api.resumeCourse(courseId);
      void loadPlaylist();
    } catch (err) {
      setError(err instanceof Error ? err.message : '断点继续失败');
    }
  };

  const handleCleanRaw = async (courseId: string) => {
    try {
      await api.deleteRawVideo(courseId);
      setPlaylist((prev) =>
        prev
          ? {
              ...prev,
              courses: prev.courses.map((c) =>
                c.id === courseId ? { ...c, raw_video_exists: false, raw_video_size_bytes: 0 } : c
              ),
            }
          : prev
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : '清理原视频失败');
    }
  };

  const handleDeleteOne = async (course: CourseSummary) => {
    if (!window.confirm(`确定要从列表中移除并删除《${course.title}》吗？`)) return;
    try {
      await api.deleteCourse(course.id);
      removeReadingRecord(course.id);
      setReadingMap(getAllReadingRecords());
      void loadPlaylist();
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除剧集失败');
    }
  };

  const handleDeletePlaylist = async () => {
    if (!playlist || !playlistId) return;
    if (
      !window.confirm(
        `确定要彻底删除课程列表《${playlist.title}》及其中的 ${playlist.total_videos} 集课程与本地截图吗？`
      )
    ) {
      return;
    }
    try {
      await api.deletePlaylist(playlistId);
      removePlaylistReadingRecords(playlistId);
      navigate('/');
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除列表失败');
    }
  };

  if (loading) {
    return (
      <div className="min-h-screen" style={{ backgroundColor: 'var(--bg-canvas)' }}>
        <AppTopNav
          health={health}
          onRefreshHealth={loadHealth}
          dark={dark}
          onToggleTheme={onToggleTheme}
        />
        <div
          className="flex items-center justify-center gap-2 py-24 text-sm"
          style={{ color: 'var(--ink-muted)' }}
        >
          <Loader2 className="h-5 w-5 animate-spin" />
          <span>正在加载课程列表…</span>
        </div>
      </div>
    );
  }

  if (!playlist) {
    return (
      <div className="min-h-screen" style={{ backgroundColor: 'var(--bg-canvas)' }}>
        <AppTopNav
          health={health}
          onRefreshHealth={loadHealth}
          dark={dark}
          onToggleTheme={onToggleTheme}
        />
        <div className="mx-auto max-w-xl py-24 text-center">
          <p className="text-sm" style={{ color: 'var(--ink)' }}>
            {error || '课程列表不存在'}
          </p>
          <Link
            to="/"
            className="mt-4 inline-flex h-9 items-center gap-1.5 rounded-lg px-4 text-sm font-medium text-white"
            style={{ backgroundColor: 'var(--accent)' }}
          >
            <ArrowLeft className="h-4 w-4" />
            返回课程库
          </Link>
        </div>
      </div>
    );
  }

  const genPct =
    playlist.total_videos > 0
      ? Math.round((playlist.completed_videos / playlist.total_videos) * 100)
      : 0;
  const learnPct =
    playlist.total_modules > 0
      ? Math.round((playlist.learned_modules / playlist.total_modules) * 100)
      : 0;
  const canResumeAll = playlist.failed_videos > 0 || playlist.paused_videos > 0;
  const rawLatestRec = getLatestPlaylistReadingRecord(playlist.id, readingMap);
  const latestRec =
    rawLatestRec &&
    playlist.courses.some((c) => c.id === rawLatestRec.courseId && c.status === 'completed')
      ? rawLatestRec
      : null;

  return (
    <div className="min-h-screen" style={{ backgroundColor: 'var(--bg-canvas)' }}>
      <AppTopNav
        health={health}
        onRefreshHealth={loadHealth}
        dark={dark}
        onToggleTheme={onToggleTheme}
      />

      <main className="mx-auto max-w-5xl px-5 py-8">
        <div className="mb-5 flex items-center justify-between gap-2">
          <Link
            to="/"
            className="inline-flex h-8 items-center gap-1.5 rounded-md border px-3 text-xs font-medium transition-colors"
            style={{
              borderColor: 'var(--border-strong)',
              backgroundColor: 'var(--bg-sheet)',
              color: 'var(--ink-secondary)',
            }}
          >
            <ArrowLeft className="h-3.5 w-3.5" />
            <span>返回课程库</span>
          </Link>

          <a
            href={playlist.youtube_url}
            target="_blank"
            rel="noreferrer"
            className="inline-flex h-8 items-center gap-1.5 rounded-md border px-2.5 text-xs"
            style={{ borderColor: 'var(--border)', color: 'var(--ink-muted)' }}
          >
            <ExternalLink className="h-3.5 w-3.5" />
            <span>原播放列表</span>
          </a>
        </div>

        {/* Series Summary Banner */}
        <section
          className="rounded-xl border p-5"
          style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)' }}
        >
          <div className="flex flex-col gap-5 sm:flex-row">
            {playlist.thumbnail_url && (
              <div className="relative aspect-video w-full shrink-0 overflow-hidden rounded-lg bg-black/5 sm:w-56">
                <img
                  src={playlist.thumbnail_url}
                  alt={playlist.title}
                  className="h-full w-full object-cover"
                />
                <span className="absolute bottom-2 right-2 inline-flex items-center gap-1 rounded bg-black/75 px-2 py-0.5 font-mono text-[11px] text-white tabular-nums">
                  <Layers className="h-3 w-3" />
                  {playlist.total_videos} 集
                </span>
              </div>
            )}

            <div className="flex min-w-0 flex-1 flex-col">
              <h1 className="font-serif text-2xl font-bold leading-snug" style={{ color: 'var(--ink)' }}>
                {playlist.title}
              </h1>
              <div
                className="mt-2 flex flex-wrap items-center gap-4 text-xs"
                style={{ color: 'var(--ink-muted)' }}
              >
                {playlist.channel && <span>{playlist.channel}</span>}
                <span className="inline-flex items-center gap-1 tabular-nums">
                  <Layers className="h-3.5 w-3.5" />
                  共 {playlist.total_videos} 集
                </span>
                {playlist.total_duration_sec > 0 && (
                  <span className="inline-flex items-center gap-1 font-mono tabular-nums">
                    <Clock className="h-3.5 w-3.5" />
                    总时长 {formatTime(playlist.total_duration_sec)}
                  </span>
                )}
              </div>

              <div className="mt-4 grid gap-3 sm:grid-cols-2">
                <div>
                  <div className="flex justify-between text-[11px] tabular-nums" style={{ color: 'var(--ink-muted)' }}>
                    <span>
                      生成进度：{playlist.completed_videos}/{playlist.total_videos} 集
                    </span>
                    <span>{genPct}%</span>
                  </div>
                  <div className="mt-1 h-2 overflow-hidden rounded-full" style={{ backgroundColor: 'var(--bg-elevated)' }}>
                    <div
                      className="h-full transition-[width] duration-300"
                      style={{
                        width: `${Math.max(playlist.active_videos > 0 ? 4 : 0, playlist.progress_percent)}%`,
                        backgroundColor: 'var(--accent)',
                      }}
                    />
                  </div>
                </div>
                <div>
                  <div className="flex justify-between text-[11px] tabular-nums" style={{ color: 'var(--ink-muted)' }}>
                    <span>
                      学习进度：{playlist.learned_modules}/{playlist.total_modules} 节
                    </span>
                    <span>{learnPct}%</span>
                  </div>
                  <div className="mt-1 h-2 overflow-hidden rounded-full" style={{ backgroundColor: 'var(--bg-elevated)' }}>
                    <div
                      className="h-full transition-[width] duration-300"
                      style={{ width: `${learnPct}%`, backgroundColor: 'var(--ok)' }}
                    />
                  </div>
                </div>
              </div>

              <div className="mt-4 flex flex-wrap items-center gap-2">
                {latestRec && (
                  <Link
                    to={`/course/${latestRec.courseId}`}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg px-3.5 text-xs font-medium text-white"
                    style={{ backgroundColor: 'var(--accent)' }}
                  >
                    <BookOpen className="h-3.5 w-3.5" />
                    <span>继续阅读 · {formatPlaylistReadingLabel(latestRec)}</span>
                  </Link>
                )}
                {canResumeAll && (
                  <button
                    type="button"
                    onClick={() => void handleResumeAll()}
                    className="inline-flex h-8 items-center gap-1.5 rounded-lg px-3.5 text-xs font-medium"
                    style={
                      latestRec
                        ? {
                            borderWidth: 1,
                            borderColor: 'var(--accent)',
                            backgroundColor: 'var(--accent-soft)',
                            color: 'var(--accent)',
                          }
                        : { backgroundColor: 'var(--accent)', color: '#fff' }
                    }
                  >
                    <RotateCcw className="h-3.5 w-3.5" />
                    <span>全部断点继续</span>
                  </button>
                )}
                <button
                  type="button"
                  onClick={() => void handleDeletePlaylist()}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border px-3 text-xs font-medium"
                  style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-muted)' }}
                >
                  <Trash2 className="h-3.5 w-3.5" />
                  <span>删除整个列表</span>
                </button>
              </div>
            </div>
          </div>
        </section>

        {/* Paused image-config warning banner */}
        {playlist.paused_videos > 0 && (
          <div
            className="mt-4 flex flex-wrap items-center justify-between gap-3 rounded-xl border p-4 text-xs"
            style={{
              borderColor: 'var(--audit)',
              backgroundColor: 'var(--audit-soft)',
              color: 'var(--ink)',
            }}
          >
            <div className="flex items-start gap-2.5">
              <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" style={{ color: 'var(--audit)' }} />
              <div>
                <div className="font-semibold">
                  有 {playlist.paused_videos} 集因生图模型未就绪或调用失败已暂停
                </div>
                <div className="mt-0.5" style={{ color: 'var(--ink-secondary)' }}>
                  请前往设置页检查生图模型（Codex / AGY Nano Banana / 第三方 API），配置完成后点击「全部断点继续」。
                </div>
              </div>
            </div>
            <div className="flex shrink-0 items-center gap-2">
              <Link
                to="/settings?tab=slots#slot-image"
                className="inline-flex h-8 items-center rounded-md px-3 font-medium text-white"
                style={{ backgroundColor: 'var(--audit)' }}
              >
                前往配置生图模型
              </Link>
              <button
                type="button"
                onClick={() => void handleResumeAll()}
                className="inline-flex h-8 items-center rounded-md border px-3 font-medium"
                style={{
                  borderColor: 'var(--audit)',
                  backgroundColor: 'var(--bg-sheet)',
                  color: 'var(--audit)',
                }}
              >
                全部断点继续
              </button>
            </div>
          </div>
        )}

        {error && (
          <div
            className="mt-4 flex items-center gap-2 rounded-lg border px-4 py-2.5 text-xs"
            style={{
              borderColor: 'var(--danger)',
              backgroundColor: 'var(--danger-soft)',
              color: 'var(--danger)',
            }}
          >
            <AlertCircle className="h-4 w-4 shrink-0" />
            <span>{error}</span>
          </div>
        )}

        {/* Ordered Episodes List */}
        <section className="mt-7">
          <div className="mb-3 flex items-center justify-between">
            <h2 className="font-serif text-lg font-semibold" style={{ color: 'var(--ink)' }}>
              剧集目录 ({playlist.courses.length})
            </h2>
            {playlist.active_videos > 0 && (
              <span
                className="inline-flex items-center gap-1.5 rounded-full px-2.5 py-1 text-xs"
                style={{ backgroundColor: 'var(--accent-soft)', color: 'var(--accent)' }}
              >
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                {playlist.active_videos} 集排队或生成中
              </span>
            )}
          </div>

          <div
            className="divide-y overflow-hidden rounded-xl border"
            style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)' }}
          >
            {playlist.courses.map((c, idx) => {
              const active = isCourseActive(c.status);
              const queued = c.status === 'queued';
              const pausedImg = c.status === 'paused_image_config';
              const failed = c.status === 'failed';
              const completed = c.status === 'completed';
              const epNo = c.playlist_index || idx + 1;
              const rec = completed ? readingMap[c.id] || null : null;
              const canOpenCourse = completed || (!failed && !pausedImg && !queued && c.completed_modules > 0) || c.completed_modules > 0;
              const thumbContent = (
                <>
                  {c.thumbnail_url ? (
                    <img
                      src={c.thumbnail_url}
                      alt={c.title}
                      loading="lazy"
                      className="h-full w-full object-cover"
                    />
                  ) : (
                    <div className="flex h-full items-center justify-center">
                      <PlayCircle className="h-6 w-6 text-white/60" />
                    </div>
                  )}
                  {c.duration_sec > 0 && (
                    <span className="absolute bottom-1 right-1 rounded bg-black/75 px-1 py-0.5 font-mono text-[10px] text-white tabular-nums">
                      {formatTime(c.duration_sec)}
                    </span>
                  )}
                </>
              );

              return (
                <div
                  key={c.id}
                  className="flex flex-col gap-3 p-4 sm:flex-row sm:items-center"
                  style={{ borderColor: 'var(--border)' }}
                >
                  <div className="flex min-w-0 flex-1 items-center gap-3.5">
                    <span
                      className="w-7 shrink-0 text-center font-mono text-sm font-semibold tabular-nums"
                      style={{ color: 'var(--ink-muted)' }}
                    >
                      {String(epNo).padStart(2, '0')}
                    </span>

                    {canOpenCourse ? (
                      <Link
                        to={`/course/${c.id}`}
                        className="relative h-16 w-28 shrink-0 overflow-hidden rounded-md bg-black/5"
                      >
                        {thumbContent}
                      </Link>
                    ) : (
                      <div className="relative h-16 w-28 shrink-0 overflow-hidden rounded-md bg-black/5">
                        {thumbContent}
                      </div>
                    )}

                    <div className="min-w-0 flex-1">
                      {canOpenCourse ? (
                        <Link
                          to={`/course/${c.id}`}
                          className="line-clamp-1 font-serif text-[16px] font-semibold hover:underline"
                          style={{ color: 'var(--ink)' }}
                        >
                          {c.title}
                        </Link>
                      ) : (
                        <span
                          className="line-clamp-1 font-serif text-[16px] font-semibold"
                          style={{ color: 'var(--ink)' }}
                        >
                          {c.title}
                        </span>
                      )}

                      <div className="mt-1 flex flex-wrap items-center gap-x-3 gap-y-1 text-xs">
                        {completed ? (
                          <span className="inline-flex items-center gap-1" style={{ color: 'var(--ok)' }}>
                            <CheckCircle2 className="h-3.5 w-3.5" />
                            已完成
                          </span>
                        ) : pausedImg ? (
                          <span className="inline-flex items-center gap-1" style={{ color: 'var(--audit)' }}>
                            <AlertCircle className="h-3.5 w-3.5" />
                            待配生图
                          </span>
                        ) : failed ? (
                          <span className="inline-flex items-center gap-1" style={{ color: 'var(--danger)' }}>
                            <AlertCircle className="h-3.5 w-3.5" />
                            失败待恢复
                          </span>
                        ) : queued ? (
                          <span className="inline-flex items-center gap-1" style={{ color: 'var(--ink-muted)' }}>
                            <Clock className="h-3.5 w-3.5" />
                            排队等待
                          </span>
                        ) : (
                          <span className="inline-flex items-center gap-1" style={{ color: 'var(--accent)' }}>
                            <Loader2 className="h-3.5 w-3.5 animate-spin" />
                            {Math.round(c.progress_percent)}% · {c.stage_message}
                          </span>
                        )}

                        {c.total_modules > 0 && (
                          <span className="tabular-nums" style={{ color: 'var(--ink-muted)' }}>
                            已学 {c.learned_modules}/{c.total_modules} 节
                          </span>
                        )}

                        {rec && (
                          <span
                            className="inline-flex items-center gap-1 font-medium tabular-nums"
                            style={{ color: 'var(--accent)' }}
                          >
                            <Bookmark className="h-3 w-3" />
                            上次读到：{formatReadingPositionLabel(rec)}
                          </span>
                        )}
                      </div>

                      {active && !queued && (
                        <div
                          className="mt-2 h-1.5 w-full max-w-sm overflow-hidden rounded-full"
                          style={{ backgroundColor: 'var(--bg-elevated)' }}
                        >
                          <div
                            className="h-full transition-[width] duration-300"
                            style={{
                              width: `${Math.max(4, Math.min(100, c.progress_percent))}%`,
                              backgroundColor: 'var(--accent)',
                            }}
                          />
                        </div>
                      )}

                      {(failed || pausedImg) && c.error_message && (
                        <p
                          className="mt-1.5 line-clamp-1 text-[11px]"
                          style={{ color: pausedImg ? 'var(--audit)' : 'var(--danger)' }}
                        >
                          {c.error_message}
                        </p>
                      )}
                    </div>
                  </div>

                  <div className="flex shrink-0 flex-wrap items-center gap-1.5 sm:justify-end">
                    {completed && (
                      <Link
                        to={`/course/${c.id}`}
                        className="inline-flex h-8 items-center gap-1 rounded-md border px-3 text-xs font-medium"
                        style={{
                          borderColor: 'var(--accent)',
                          backgroundColor: rec ? 'var(--accent)' : 'var(--accent-soft)',
                          color: rec ? '#fff' : 'var(--accent)',
                        }}
                      >
                        {rec && <BookOpen className="h-3.5 w-3.5" />}
                        <span>{rec ? '继续阅读' : '进入学习'}</span>
                      </Link>
                    )}

                    {(failed || pausedImg) && (
                      <button
                        type="button"
                        onClick={() => void handleResumeOne(c.id)}
                        className="inline-flex h-8 items-center gap-1 rounded-md border px-2.5 text-xs font-medium"
                        style={{
                          borderColor: 'var(--accent)',
                          backgroundColor: 'var(--accent-soft)',
                          color: 'var(--accent)',
                        }}
                      >
                        <RotateCcw className="h-3 w-3" />
                        断点继续
                      </button>
                    )}

                    {completed && (
                      <a
                        href={api.exportUrl(c.id)}
                        className="inline-flex h-8 items-center gap-1 rounded-md border px-2.5 text-xs"
                        style={{
                          borderColor: 'var(--border)',
                          color: 'var(--ink-secondary)',
                        }}
                        title="导出带图 Markdown ZIP"
                      >
                        <Download className="h-3.5 w-3.5" />
                      </a>
                    )}

                    {c.raw_video_exists && !active && (
                      <button
                        type="button"
                        onClick={() => void handleCleanRaw(c.id)}
                        className="inline-flex h-8 items-center gap-1 rounded-md border px-2 text-xs"
                        style={{ borderColor: 'var(--border)', color: 'var(--ink-muted)' }}
                        title={`清理原视频 (${formatBytes(c.raw_video_size_bytes)})`}
                      >
                        <HardDrive className="h-3.5 w-3.5" />
                      </button>
                    )}

                    <button
                      type="button"
                      onClick={() => void handleDeleteOne(c)}
                      className="inline-flex h-8 w-8 items-center justify-center rounded-md hover:opacity-80"
                      style={{ color: 'var(--ink-muted)' }}
                      title="移除此集"
                    >
                      <Trash2 className="h-3.5 w-3.5" />
                    </button>
                  </div>
                </div>
              );
            })}
            {playlist.courses.length === 0 && (
              <div className="py-12 text-center text-sm" style={{ color: 'var(--ink-muted)' }}>
                此课程列表暂无剧集。
              </div>
            )}
          </div>
        </section>
      </main>
    </div>
  );
}
