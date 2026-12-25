import { useCallback, useEffect, useMemo, useRef, useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  AlertCircle,
  Bookmark,
  BookOpen,
  CheckCircle2,
  Clock,
  Download,
  HardDrive,
  Layers,
  Link2,
  ListVideo,
  Loader2,
  PlayCircle,
  RotateCcw,
  Search,
  Sparkles,
  Trash2,
  X,
} from 'lucide-react';
import { api, subscribeCourseEvents } from '../api/client';
import { AppTopNav } from '../components/AppTopNav';
import { EnvironmentBanner } from '../components/EnvironmentBanner';
import type {
  CourseSummary,
  HealthStatus,
  PlaylistPreviewResponse,
  PlaylistStatus,
  PlaylistSummary,
} from '../types/course';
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

interface HomePageProps {
  dark: boolean;
  onToggleTheme: () => void;
}

type InputKind = 'playlist' | 'video_in_playlist' | 'video';
type LibraryFilter = 'all' | 'single' | 'playlists';

const STAGE_STEPS = [
  { key: 'extracting', label: '提取字幕' },
  { key: 'downloading', label: '下载视频' },
  { key: 'capturing_frames', label: '关键帧去重' },
  { key: 'chunking', label: '章节切片' },
  { key: 'generating', label: '精讲与审计' },
  { key: 'summarizing', label: '课程汇总' },
];

function detectInputKind(raw: string): InputKind {
  const trimmed = raw.trim();
  if (!trimmed) return 'video';
  if (/^(?:PL|UU|OLAK5uy_|LL|FL)[A-Za-z0-9_-]{8,}$/.test(trimmed)) {
    return 'playlist';
  }
  try {
    const parsed = new URL(trimmed);
    const host = parsed.hostname.replace(/^www\./, '').toLowerCase();
    const isYouTube = [
      'youtube.com',
      'm.youtube.com',
      'music.youtube.com',
      'youtube-nocookie.com',
      'youtu.be',
    ].includes(host);
    if (!isYouTube) return 'video';
    const listId = parsed.searchParams.get('list') || '';
    const hasList = listId.length >= 8 && !listId.startsWith('RD');
    if (parsed.pathname === '/playlist' && listId) return 'playlist';
    const hasVideoId =
      (host === 'youtu.be' && parsed.pathname.replace(/^\//, '').length >= 11) ||
      Boolean(parsed.searchParams.get('v'));
    if (hasList && hasVideoId) return 'video_in_playlist';
    if (hasList) return 'playlist';
  } catch {
    return 'video';
  }
  return 'video';
}

function playlistStatusMeta(status: PlaylistStatus) {
  switch (status) {
    case 'completed':
      return { label: '全部完成', color: 'var(--ok)', spinning: false };
    case 'generating':
      return { label: '批量生成中', color: 'var(--accent)', spinning: true };
    case 'paused_image_config':
      return { label: '待配生图', color: 'var(--audit)', spinning: false };
    case 'partial_failed':
      return { label: '部分待恢复', color: 'var(--audit)', spinning: false };
    default:
      return { label: '待恢复', color: 'var(--danger)', spinning: false };
  }
}

export function HomePage({ dark, onToggleTheme }: HomePageProps) {
  const navigate = useNavigate();

  const [courses, setCourses] = useState<CourseSummary[]>([]);
  const [playlists, setPlaylists] = useState<PlaylistSummary[]>([]);
  const [health, setHealth] = useState<HealthStatus | null>(null);
  const [url, setUrl] = useState('');
  const [mixedMode, setMixedMode] = useState<'playlist' | 'single'>('playlist');
  const [autoCleanup, setAutoCleanup] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [searchQuery, setSearchQuery] = useState('');
  const [libraryFilter, setLibraryFilter] = useState<LibraryFilter>('all');
  const [readingMap, setReadingMap] = useState<Record<string, ReadingRecord>>(() =>
    getAllReadingRecords()
  );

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

  const [isMobile, setIsMobile] = useState(
    () => typeof window !== 'undefined' && window.matchMedia('(max-width: 639px)').matches
  );
  useEffect(() => {
    const mq = window.matchMedia('(max-width: 639px)');
    const onChange = (e: MediaQueryListEvent) => setIsMobile(e.matches);
    mq.addEventListener('change', onChange);
    return () => mq.removeEventListener('change', onChange);
  }, []);

  const [preview, setPreview] = useState<PlaylistPreviewResponse | null>(null);
  const [seriesTitle, setSeriesTitle] = useState('');
  const [selectedIds, setSelectedIds] = useState<Set<string>>(new Set());
  const [previewFilter, setPreviewFilter] = useState('');
  const [importingPlaylist, setImportingPlaylist] = useState(false);

  const sseMapRef = useRef<Record<string, () => void>>({});

  const loadHealth = useCallback(async (next?: HealthStatus) => {
    if (next) {
      setHealth(next);
      return;
    }
    try {
      const fresh = await api.getHealth();
      setHealth(fresh);
    } catch {
      // ignore transient error
    }
  }, []);

  const loadCourses = useCallback(() => {
    api
      .listCourses('single')
      .then(setCourses)
      .catch((err) => setError(err instanceof Error ? err.message : '加载课程列表失败'));
  }, []);

  const loadPlaylists = useCallback(() => {
    api
      .listPlaylists()
      .then(setPlaylists)
      .catch((err) => setError(err instanceof Error ? err.message : '加载系列列表失败'));
  }, []);

  useEffect(() => {
    void loadHealth();
    loadCourses();
    loadPlaylists();
    return () => {
      Object.values(sseMapRef.current).forEach((fn) => fn());
      sseMapRef.current = {};
    };
  }, [loadHealth, loadCourses, loadPlaylists]);

  useEffect(() => {
    const activeIds = new Set(courses.filter((c) => isCourseActive(c.status)).map((c) => c.id));
    for (const id of activeIds) {
      if (!sseMapRef.current[id]) {
        sseMapRef.current[id] = subscribeCourseEvents(id, (snap) => {
          setCourses((prev) =>
            prev.map((c) => (c.id === snap.course.id ? { ...c, ...snap.course } : c))
          );
          if (!isCourseActive(snap.course.status)) {
            sseMapRef.current[id]?.();
            delete sseMapRef.current[id];
          }
        });
      }
    }
    for (const id of Object.keys(sseMapRef.current)) {
      if (!activeIds.has(id)) {
        sseMapRef.current[id]?.();
        delete sseMapRef.current[id];
      }
    }
  }, [courses]);

  useEffect(() => {
    const hasActive = playlists.some((p) => p.active_videos > 0);
    if (!hasActive) return;
    const timer = window.setInterval(loadPlaylists, 4000);
    return () => window.clearInterval(timer);
  }, [playlists, loadPlaylists]);

  const inputKind = useMemo(() => detectInputKind(url), [url]);
  const isPlaylistMode =
    inputKind === 'playlist' || (inputKind === 'video_in_playlist' && mixedMode === 'playlist');

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault();
    const clean = url.trim();
    if (!clean || submitting) return;
    setSubmitting(true);
    setError(null);
    try {
      if (isPlaylistMode) {
        const data = await api.previewPlaylist(clean);
        setPreview(data);
        setSeriesTitle(data.title);
        setSelectedIds(new Set(data.videos.map((v) => v.youtube_id)));
        setPreviewFilter('');
      } else {
        const created = await api.createCourse(clean, autoCleanup);
        setCourses((prev) => [created, ...prev]);
        setUrl('');
        setPreview(null);
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : isPlaylistMode ? '解析播放列表失败' : '创建任务失败');
    } finally {
      setSubmitting(false);
    }
  };

  const toggleVideo = (ytId: string) => {
    setSelectedIds((prev) => {
      const next = new Set(prev);
      if (next.has(ytId)) next.delete(ytId);
      else next.add(ytId);
      return next;
    });
  };

  const handleImportPlaylist = async () => {
    if (!preview || importingPlaylist || selectedIds.size === 0) return;
    setImportingPlaylist(true);
    setError(null);
    try {
      const chosenVideos = preview.videos
        .filter((v) => selectedIds.has(v.youtube_id))
        .map((v) => ({
          youtube_id: v.youtube_id,
          title: v.title,
          channel: v.channel,
          duration_sec: v.duration_sec,
          thumbnail_url: v.thumbnail_url,
        }));
      const created = await api.createPlaylist({
        youtube_url: preview.youtube_url,
        auto_cleanup_video: autoCleanup,
        title: seriesTitle.trim() || preview.title,
        channel: preview.channel,
        thumbnail_url: preview.thumbnail_url,
        description: preview.description,
        videos: chosenVideos,
      });
      setPreview(null);
      setUrl('');
      navigate(`/playlists/${created.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : '批量导入失败');
    } finally {
      setImportingPlaylist(false);
    }
  };

  const handleResumeCourse = async (courseId: string) => {
    try {
      const updated = await api.resumeCourse(courseId);
      setCourses((prev) => prev.map((c) => (c.id === courseId ? updated : c)));
    } catch (err) {
      setError(err instanceof Error ? err.message : '断点继续失败');
    }
  };

  const handleRelecture = async (courseId: string) => {
    try {
      const updated = await api.relectureCourse(courseId);
      setCourses((prev) => prev.map((c) => (c.id === courseId ? updated : c)));
    } catch (err) {
      setError(err instanceof Error ? err.message : '重新精讲失败');
    }
  };

  const handleCleanRaw = async (courseId: string) => {
    try {
      await api.deleteRawVideo(courseId);
      setCourses((prev) =>
        prev.map((c) =>
          c.id === courseId ? { ...c, raw_video_exists: false, raw_video_size_bytes: 0 } : c
        )
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : '清理原视频失败');
    }
  };

  const handleDeleteCourse = async (course: CourseSummary) => {
    if (!window.confirm(`确定要彻底删除课程《${course.title}》及其全部截图与笔记吗？`)) return;
    try {
      await api.deleteCourse(course.id);
      removeReadingRecord(course.id);
      setReadingMap(getAllReadingRecords());
      setCourses((prev) => prev.filter((c) => c.id !== course.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除失败');
    }
  };

  const handleResumePlaylistAll = async (playlistId: string) => {
    try {
      const updated = await api.resumePlaylistAll(playlistId);
      setPlaylists((prev) => prev.map((p) => (p.id === playlistId ? updated : p)));
    } catch (err) {
      setError(err instanceof Error ? err.message : '批量续传失败');
    }
  };

  const handleDeletePlaylist = async (pl: PlaylistSummary) => {
    if (
      !window.confirm(
        `确定要彻底删除课程列表《${pl.title}》及其中的 ${pl.total_videos} 集课程和本地截图吗？`
      )
    ) {
      return;
    }
    try {
      await api.deletePlaylist(pl.id);
      removePlaylistReadingRecords(pl.id);
      setReadingMap(getAllReadingRecords());
      setPlaylists((prev) => prev.filter((p) => p.id !== pl.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : '删除课程列表失败');
    }
  };

  const filteredPreviewVideos = useMemo(() => {
    if (!preview) return [];
    const q = previewFilter.trim().toLowerCase();
    if (!q) return preview.videos;
    return preview.videos.filter(
      (v) =>
        v.title.toLowerCase().includes(q) ||
        v.channel.toLowerCase().includes(q) ||
        v.youtube_id.toLowerCase().includes(q)
    );
  }, [preview, previewFilter]);

  const selectedDuration = useMemo(() => {
    if (!preview) return 0;
    return preview.videos
      .filter((v) => selectedIds.has(v.youtube_id))
      .reduce((sum, v) => sum + (v.duration_sec || 0), 0);
  }, [preview, selectedIds]);

  const filteredCourses = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return courses;
    return courses.filter(
      (c) =>
        c.title.toLowerCase().includes(q) ||
        c.channel.toLowerCase().includes(q) ||
        c.youtube_id.toLowerCase().includes(q)
    );
  }, [courses, searchQuery]);

  const filteredPlaylists = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    if (!q) return playlists;
    return playlists.filter(
      (p) =>
        p.title.toLowerCase().includes(q) ||
        p.channel.toLowerCase().includes(q) ||
        p.youtube_playlist_id.toLowerCase().includes(q)
    );
  }, [playlists, searchQuery]);

  const activeCourses = courses.filter((c) => isCourseActive(c.status));
  const totalCount = courses.length + playlists.length;
  const showPlaylists = libraryFilter === 'all' || libraryFilter === 'playlists';
  const showCourses = libraryFilter === 'all' || libraryFilter === 'single';
  const nothingMatched =
    (libraryFilter === 'all' && filteredCourses.length === 0 && filteredPlaylists.length === 0) ||
    (libraryFilter === 'single' && filteredCourses.length === 0) ||
    (libraryFilter === 'playlists' && filteredPlaylists.length === 0);

  return (
    <div className="min-h-screen" style={{ backgroundColor: 'var(--bg-canvas)' }}>
      {/* Opening Atmospheric Surface bleeding cleanly to y = 0 */}
      <div className="tt-hero-surface relative overflow-x-clip">
        <div className="tt-hero-grid pointer-events-none absolute inset-0" aria-hidden="true" />
        <div className="relative z-10">
          <AppTopNav
            health={health}
            onRefreshHealth={loadHealth}
            dark={dark}
            onToggleTheme={onToggleTheme}
            transparentTop
          />

          <div className="mx-auto max-w-6xl px-5 pb-9 pt-8 sm:px-6 sm:pt-11">
            <EnvironmentBanner health={health} onRecheck={() => loadHealth()} />

            {/* Centered Monumental Headline + Elevated Command Bar */}
            <section className="mx-auto max-w-4xl text-center">
              <h1
                className="tt-hero-rise font-serif font-bold leading-[1.18] tracking-[-0.025em]"
                style={{
                  color: 'var(--ink)',
                  fontSize: 'clamp(2.05rem, 4.2vw, 3.15rem)',
                }}
              >
                把视频转化为可精读的中文交互式课本
              </h1>
              <p
                className="tt-hero-rise mx-auto mt-4 max-w-[780px] text-[15px] leading-[1.7] sm:text-[16px]"
                style={{ color: 'var(--ink-secondary)', animationDelay: '60ms' }}
              >
                自动提取字幕与关键帧，按 5–8 分钟章节边界切片，
                <br className="hidden sm:inline" />
                执行 1:1 无损中文精讲与防漏审计；支持本地 Agent、模型与第三方提供商模型。
              </p>

              <form
                onSubmit={(e) => void handleSubmit(e)}
                className="tt-hero-rise tt-command-bar mx-auto mt-7 max-w-3xl rounded-2xl border p-2.5 text-left sm:p-3"
                style={{
                  borderColor: 'var(--border-strong)',
                  backgroundColor: 'var(--bg-sheet)',
                  animationDelay: '120ms',
                }}
              >
                <div className="flex flex-col gap-2.5 sm:flex-row sm:items-center">
                  <div className="relative flex flex-1 items-center">
                    <Link2
                      className="pointer-events-none absolute left-3.5 h-4 w-4"
                      style={{ color: 'var(--ink-muted)' }}
                    />
                    <input
                      type="text"
                      required
                      value={url}
                      onChange={(e) => {
                        setUrl(e.target.value);
                        if (preview) setPreview(null);
                      }}
                      placeholder={
                        isMobile
                          ? '粘贴视频或播放列表链接…'
                          : '粘贴视频或播放列表链接，自动识别单个视频与整套列表'
                      }
                      className="h-12 w-full rounded-xl bg-transparent pl-10 pr-3 text-[15px] outline-none placeholder:truncate"
                      style={{ color: 'var(--ink)' }}
                    />
                  </div>
                  <button
                    type="submit"
                    disabled={submitting || !url.trim()}
                    className="inline-flex h-12 shrink-0 items-center justify-center gap-2 rounded-xl px-6 text-[14px] font-semibold text-white transition-[background-color,opacity,transform] duration-150 hover:opacity-95 active:scale-[0.99] disabled:opacity-65"
                    style={{ backgroundColor: 'var(--accent)' }}
                  >
                    {submitting ? (
                      <Loader2 className="h-4 w-4 animate-spin" />
                    ) : isPlaylistMode ? (
                      <ListVideo className="h-4 w-4" />
                    ) : (
                      <Sparkles className="h-4 w-4" />
                    )}
                    <span>
                      {submitting
                        ? isPlaylistMode
                          ? '解析中…'
                          : '提交中…'
                        : isPlaylistMode
                          ? '解析播放列表'
                          : '开始生成精讲'}
                    </span>
                  </button>
                </div>

                <div
                  className="mt-2.5 flex flex-wrap items-center justify-between gap-2 border-t px-2 pt-2.5 text-[13px]"
                  style={{ borderColor: 'var(--border)' }}
                >
                  <label
                    className="flex cursor-pointer items-center gap-2"
                    style={{ color: 'var(--ink-secondary)' }}
                  >
                    <input
                      type="checkbox"
                      checked={autoCleanup}
                      onChange={(e) => setAutoCleanup(e.target.checked)}
                      className="h-3.5 w-3.5 rounded accent-[#1448a8]"
                    />
                    <span>完成后自动清理 raw.mp4</span>
                  </label>
                  <div className="flex items-center gap-3">
                    {inputKind === 'playlist' && (
                      <span
                        className="inline-flex items-center gap-1.5 font-medium"
                        style={{ color: 'var(--accent)' }}
                      >
                        <ListVideo className="h-3.5 w-3.5" />
                        已识别为播放列表
                      </span>
                    )}
                    <span style={{ color: 'var(--ink-muted)' }}>
                      支持断点续传
                    </span>
                  </div>
                </div>

                {inputKind === 'video_in_playlist' && (
                  <div
                    className="mt-2.5 flex flex-wrap items-center justify-between gap-2 rounded-xl px-3.5 py-2.5 text-[13px]"
                    style={{
                      backgroundColor: 'var(--accent-soft)',
                      color: 'var(--ink)',
                    }}
                  >
                    <span className="inline-flex items-center gap-2">
                      <ListVideo className="h-4 w-4 shrink-0" style={{ color: 'var(--accent)' }} />
                      <span>检测到包含播放列表的链接：</span>
                    </span>
                    <div
                      className="inline-flex items-center rounded-lg border p-0.5"
                      style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)' }}
                    >
                      <button
                        type="button"
                        onClick={() => setMixedMode('playlist')}
                        className="rounded-md px-3 py-1 text-[13px] font-medium transition-[background-color,color] duration-150"
                        style={{
                          backgroundColor: mixedMode === 'playlist' ? 'var(--accent)' : 'transparent',
                          color: mixedMode === 'playlist' ? '#fff' : 'var(--ink-secondary)',
                        }}
                      >
                        导入整套列表
                      </button>
                      <button
                        type="button"
                        onClick={() => setMixedMode('single')}
                        className="rounded-md px-3 py-1 text-[13px] font-medium transition-[background-color,color] duration-150"
                        style={{
                          backgroundColor: mixedMode === 'single' ? 'var(--accent)' : 'transparent',
                          color: mixedMode === 'single' ? '#fff' : 'var(--ink-secondary)',
                        }}
                      >
                        仅当前单视频
                      </button>
                    </div>
                  </div>
                )}
              </form>

              {error && (
                <div
                  className="mx-auto mt-4 flex max-w-3xl items-center gap-2 rounded-xl border px-4 py-3 text-left text-[13px]"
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
            </section>
          </div>
        </div>
      </div>

      <main className="mx-auto max-w-6xl px-5 pb-20 pt-2 sm:px-6">
        {/* Inline Playlist Preview & Selection Panel */}
        {preview && (
          <section
            className="mx-auto mb-12 max-w-4xl overflow-hidden rounded-2xl border"
            style={{
              borderColor: 'var(--border-strong)',
              backgroundColor: 'var(--bg-sheet)',
              boxShadow: 'var(--shadow-sheet)',
            }}
          >
            <div
              className="flex flex-wrap items-start justify-between gap-4 border-b p-5 sm:p-6"
              style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)' }}
            >
              <div className="flex min-w-0 flex-1 gap-4">
                {preview.thumbnail_url && (
                  <img
                    src={preview.thumbnail_url}
                    alt={preview.title}
                    className="hidden h-20 w-36 shrink-0 rounded-lg object-cover sm:block"
                  />
                )}
                <div className="min-w-0 flex-1">
                  <label className="block text-[13px] font-medium" style={{ color: 'var(--ink-muted)' }}>
                    课程列表名称（可修改）
                  </label>
                  <input
                    type="text"
                    value={seriesTitle}
                    onChange={(e) => setSeriesTitle(e.target.value)}
                    className="mt-1.5 h-10 w-full rounded-lg border px-3 font-serif text-[17px] font-semibold outline-none focus:border-[#1448a8]"
                    style={{
                      borderColor: 'var(--border-strong)',
                      backgroundColor: 'var(--bg-sheet)',
                      color: 'var(--ink)',
                    }}
                  />
                  <div
                    className="mt-2 flex flex-wrap items-center gap-3 text-[13px] tabular-nums"
                    style={{ color: 'var(--ink-muted)' }}
                  >
                    {preview.channel && <span>{preview.channel}</span>}
                    <span className="inline-flex items-center gap-1">
                      <Layers className="h-3.5 w-3.5" />
                      共解析 {preview.total_count} 集
                    </span>
                    {preview.skipped_unavailable > 0 && (
                      <span style={{ color: 'var(--audit)' }}>
                        已跳过 {preview.skipped_unavailable} 个不可用视频
                      </span>
                    )}
                  </div>
                </div>
              </div>

              <button
                type="button"
                onClick={() => setPreview(null)}
                className="inline-flex h-8 w-8 items-center justify-center rounded-lg border transition-opacity hover:opacity-75"
                style={{ borderColor: 'var(--border)', color: 'var(--ink-muted)' }}
                title="关闭预览"
              >
                <X className="h-4 w-4" />
              </button>
            </div>

            <div
              className="flex flex-wrap items-center justify-between gap-3 border-b px-5 py-3 text-[13px] sm:px-6"
              style={{ borderColor: 'var(--border)' }}
            >
              <div className="flex flex-wrap items-center gap-3">
                <button
                  type="button"
                  onClick={() => setSelectedIds(new Set(preview.videos.map((v) => v.youtube_id)))}
                  className="font-medium hover:underline"
                  style={{ color: 'var(--accent)' }}
                >
                  全选
                </button>
                <button
                  type="button"
                  onClick={() => setSelectedIds(new Set())}
                  className="hover:underline"
                  style={{ color: 'var(--ink-muted)' }}
                >
                  取消全选
                </button>
                <button
                  type="button"
                  onClick={() =>
                    setSelectedIds(new Set(preview.videos.slice(0, 5).map((v) => v.youtube_id)))
                  }
                  className="hover:underline"
                  style={{ color: 'var(--ink-secondary)' }}
                >
                  仅选前 5 集
                </button>
                <button
                  type="button"
                  onClick={() =>
                    setSelectedIds(
                      new Set(preview.videos.filter((v) => !v.already_imported).map((v) => v.youtube_id))
                    )
                  }
                  className="hover:underline"
                  style={{ color: 'var(--ink-secondary)' }}
                >
                  过滤已导入
                </button>
              </div>

              <div
                className="flex h-9 w-56 items-center gap-2 rounded-lg border px-3"
                style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-canvas)' }}
              >
                <Search className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--ink-muted)' }} />
                <input
                  type="text"
                  value={previewFilter}
                  onChange={(e) => setPreviewFilter(e.target.value)}
                  placeholder="筛选列表视频…"
                  className="w-full bg-transparent text-[13px] outline-none"
                  style={{ color: 'var(--ink)' }}
                />
              </div>
            </div>

            <div className="max-h-96 divide-y overflow-y-auto" style={{ borderColor: 'var(--border)' }}>
              {filteredPreviewVideos.map((v) => {
                const checked = selectedIds.has(v.youtube_id);
                return (
                  <label
                    key={v.youtube_id}
                    className="flex cursor-pointer items-center gap-3.5 px-5 py-3.5 transition-[background-color] duration-150 sm:px-6"
                    style={{
                      borderColor: 'var(--border)',
                      backgroundColor: checked ? 'var(--accent-soft)' : 'transparent',
                    }}
                  >
                    <input
                      type="checkbox"
                      checked={checked}
                      onChange={() => toggleVideo(v.youtube_id)}
                      className="h-4 w-4 shrink-0 rounded accent-[#1448a8]"
                    />
                    <span
                      className="w-7 shrink-0 text-right text-[13px] tabular-nums"
                      style={{ color: 'var(--ink-muted)' }}
                    >
                      {String(v.index).padStart(2, '0')}
                    </span>
                    <div className="relative h-12 w-20 shrink-0 overflow-hidden rounded-md bg-black/5">
                      {v.thumbnail_url ? (
                        <img
                          src={v.thumbnail_url}
                          alt={v.title}
                          loading="lazy"
                          className="h-full w-full object-cover"
                        />
                      ) : (
                        <div className="flex h-full items-center justify-center">
                          <PlayCircle className="h-5 w-5 text-white/60" />
                        </div>
                      )}
                    </div>
                    <div className="min-w-0 flex-1">
                      <div className="line-clamp-1 text-[15px] font-medium" style={{ color: 'var(--ink)' }}>
                        {v.title}
                      </div>
                      <div
                        className="mt-0.5 flex flex-wrap items-center gap-3 text-[13px] tabular-nums"
                        style={{ color: 'var(--ink-muted)' }}
                      >
                        {v.channel && <span>{v.channel}</span>}
                        {v.duration_sec > 0 && <span>{formatTime(v.duration_sec)}</span>}
                        {v.already_imported && (
                          <span className="font-medium" style={{ color: 'var(--ok)' }}>
                            库中已有
                          </span>
                        )}
                      </div>
                    </div>
                  </label>
                );
              })}
              {filteredPreviewVideos.length === 0 && (
                <div className="py-10 text-center text-[13px]" style={{ color: 'var(--ink-muted)' }}>
                  没有匹配筛选条件的视频
                </div>
              )}
            </div>

            <div
              className="flex flex-wrap items-center justify-between gap-3 border-t px-5 py-4 sm:px-6"
              style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)' }}
            >
              <label
                className="flex cursor-pointer items-center gap-2 text-[13px]"
                style={{ color: 'var(--ink-secondary)' }}
              >
                <input
                  type="checkbox"
                  checked={autoCleanup}
                  onChange={(e) => setAutoCleanup(e.target.checked)}
                  className="rounded accent-[#1448a8]"
                />
                <span>每集完成后自动清理 raw.mp4</span>
              </label>

              <div className="flex items-center gap-4">
                <span className="text-[13px] tabular-nums" style={{ color: 'var(--ink-muted)' }}>
                  已选 <strong style={{ color: 'var(--ink)' }}>{selectedIds.size}</strong> 集
                  {selectedDuration > 0 && ` · 约 ${formatTime(selectedDuration)}`}
                </span>
                <button
                  type="button"
                  disabled={importingPlaylist || selectedIds.size === 0}
                  onClick={() => void handleImportPlaylist()}
                  className="inline-flex h-10 items-center gap-2 rounded-xl px-5 text-[14px] font-semibold text-white transition-[opacity,background-color] duration-150 disabled:opacity-45"
                  style={{ backgroundColor: 'var(--accent)' }}
                >
                  {importingPlaylist ? (
                    <Loader2 className="h-4 w-4 animate-spin" />
                  ) : (
                    <Sparkles className="h-4 w-4" />
                  )}
                  <span>
                    {importingPlaylist
                      ? '正在创建队列…'
                      : `批量导入并开始生成（${selectedIds.size} 集）`}
                  </span>
                </button>
              </div>
            </div>
          </section>
        )}

        {/* Active Single-Course Pipeline Progress */}
        {activeCourses.length > 0 && (
          <section className="mb-12 space-y-3">
            <h2 className="font-serif text-[22px] font-bold tracking-[-0.015em]" style={{ color: 'var(--ink)' }}>
              正在生成的课程
            </h2>
            {activeCourses.map((c) => {
              const curIdx = STAGE_STEPS.findIndex((s) => s.key === c.status);
              return (
                <div
                  key={c.id}
                  className="rounded-2xl border p-5"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-sheet)',
                    boxShadow: 'var(--shadow-card)',
                  }}
                >
                  <div className="flex flex-wrap items-center justify-between gap-2">
                    <div className="flex min-w-0 items-center gap-2.5">
                      <Loader2 className="h-4 w-4 shrink-0 animate-spin" style={{ color: 'var(--accent)' }} />
                      <Link
                        to={`/course/${c.id}`}
                        className="truncate text-[15px] font-semibold hover:underline"
                        style={{ color: 'var(--ink)' }}
                      >
                        {c.title}
                      </Link>
                    </div>
                    <span
                      className="text-[14px] font-semibold tabular-nums"
                      style={{ color: 'var(--accent)' }}
                    >
                      {Math.round(c.progress_percent)}%
                    </span>
                  </div>

                  <div
                    className="mt-3 h-1.5 overflow-hidden rounded-full"
                    style={{ backgroundColor: 'var(--bg-elevated)' }}
                  >
                    <div
                      className="h-full rounded-full transition-[width] duration-300"
                      style={{
                        width: `${Math.max(3, Math.min(100, c.progress_percent))}%`,
                        backgroundColor: 'var(--accent)',
                      }}
                    />
                  </div>

                  <div className="mt-3 flex flex-wrap items-center justify-between gap-2 text-[13px]">
                    <span style={{ color: 'var(--ink-secondary)' }}>{c.stage_message}</span>
                    <div className="flex flex-wrap gap-3">
                      {STAGE_STEPS.map((st, idx) => {
                        const done = curIdx > idx;
                        const isCur = curIdx === idx;
                        return (
                          <span
                            key={st.key}
                            className="font-medium"
                            style={{
                              color: isCur
                                ? 'var(--accent)'
                                : done
                                  ? 'var(--ok)'
                                  : 'var(--ink-muted)',
                            }}
                          >
                            {st.label}
                          </span>
                        );
                      })}
                    </div>
                  </div>
                </div>
              );
            })}
          </section>
        )}

        {/* Unified Course Library */}
        <section className="pt-4">
          {totalCount === 0 ? (
            <div
              className="mx-auto mt-4 max-w-4xl border-t pt-12"
              style={{ borderColor: 'var(--border)' }}
            >
              <div className="grid gap-10 md:grid-cols-3 md:gap-0 md:divide-x" style={{ borderColor: 'var(--border)' }}>
                <div className="md:pr-8">
                  <Link2 className="h-5 w-5" style={{ color: 'var(--accent)' }} />
                  <h2
                    className="mt-4 font-serif text-[20px] font-semibold leading-snug"
                    style={{ color: 'var(--ink)' }}
                  >
                    粘贴链接，自动识别
                  </h2>
                  <p className="mt-2 text-[14px] leading-[1.65]" style={{ color: 'var(--ink-muted)' }}>
                    单个视频或整套播放列表共用一个入口，无需手动切换，也支持中文与英文视频。
                  </p>
                </div>

                <div className="md:px-8" style={{ borderColor: 'var(--border)' }}>
                  <Sparkles className="h-5 w-5" style={{ color: 'var(--accent)' }} />
                  <h2
                    className="mt-4 font-serif text-[20px] font-semibold leading-snug"
                    style={{ color: 'var(--ink)' }}
                  >
                    精讲、图解与防漏审计
                  </h2>
                  <p className="mt-2 text-[14px] leading-[1.65]" style={{ color: 'var(--ink-muted)' }}>
                    按章节边界切片并生成通俗中文精讲、数学公式、可交互动画图解与概念配图。
                  </p>
                </div>

                <div className="md:pl-8" style={{ borderColor: 'var(--border)' }}>
                  <PlayCircle className="h-5 w-5" style={{ color: 'var(--accent)' }} />
                  <h2
                    className="mt-4 font-serif text-[20px] font-semibold leading-snug"
                    style={{ color: 'var(--ink)' }}
                  >
                    私教答疑与实战练手
                  </h2>
                  <p className="mt-2 text-[14px] leading-[1.65]" style={{ color: 'var(--ink-muted)' }}>
                    划词即问 AI 私教，配套随堂测验、有声朗读与可运行单测的编码练手台。
                  </p>
                </div>
              </div>
            </div>
          ) : (
            <>
              <div
                className="mb-7 flex flex-wrap items-end justify-between gap-4 border-b"
                style={{ borderColor: 'var(--border)' }}
              >
                <div className="flex items-center gap-6">
                  {(
                    [
                      { id: 'all', label: '全部课程', count: totalCount },
                      { id: 'playlists', label: '系列列表', count: playlists.length },
                      { id: 'single', label: '单个视频', count: courses.length },
                    ] as const
                  ).map((tab) => {
                    const selected = libraryFilter === tab.id;
                    return (
                      <button
                        key={tab.id}
                        type="button"
                        onClick={() => setLibraryFilter(tab.id)}
                        className="relative flex items-baseline gap-1.5 pb-3 text-[15px] font-semibold transition-[color] duration-150"
                        style={{
                          color: selected ? 'var(--ink)' : 'var(--ink-muted)',
                        }}
                      >
                        <span>{tab.label}</span>
                        <span
                          className="text-[13px] font-medium tabular-nums"
                          style={{ color: selected ? 'var(--accent)' : 'var(--ink-muted)' }}
                        >
                          {tab.count}
                        </span>
                        {selected && (
                          <span
                            className="absolute bottom-[-1px] left-0 right-0 h-[2px] rounded-full"
                            style={{ backgroundColor: 'var(--accent)' }}
                          />
                        )}
                      </button>
                    );
                  })}
                </div>

                <div
                  className="mb-2 flex h-9 w-full items-center gap-2 rounded-lg border px-3 sm:w-64"
                  style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)' }}
                >
                  <Search className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--ink-muted)' }} />
                  <input
                    type="text"
                    value={searchQuery}
                    onChange={(e) => setSearchQuery(e.target.value)}
                    placeholder="搜索标题或频道…"
                    className="w-full bg-transparent text-[13px] outline-none"
                    style={{ color: 'var(--ink)' }}
                  />
                </div>
              </div>

              {nothingMatched ? (
                <div className="py-16 text-center text-[15px]" style={{ color: 'var(--ink-muted)' }}>
                  没有符合当前筛选或搜索条件的课程。
                </div>
              ) : (
                <div className="space-y-12">
                  {/* Playlists Grid */}
                  {showPlaylists && filteredPlaylists.length > 0 && (
                    <div>
                      {libraryFilter === 'all' && filteredCourses.length > 0 && (
                        <h2
                          className="mb-5 font-serif text-[22px] font-bold tracking-[-0.015em]"
                          style={{ color: 'var(--ink)' }}
                        >
                          系列课程列表
                        </h2>
                      )}
                      <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
                        {filteredPlaylists.map((pl) => {
                          const st = playlistStatusMeta(pl.status);
                          const genPct =
                            pl.total_videos > 0
                              ? Math.round((pl.completed_videos / pl.total_videos) * 100)
                              : 0;
                          const canResume = pl.failed_videos > 0 || pl.paused_videos > 0;
                          const lastRec = getLatestPlaylistReadingRecord(pl.id, readingMap);
                          return (
                            <article
                              key={pl.id}
                              className="tt-card group flex flex-col overflow-hidden rounded-2xl border"
                              style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)' }}
                            >
                              <Link
                                to={`/playlists/${pl.id}`}
                                className="relative block aspect-video overflow-hidden bg-slate-900/5"
                              >
                                {pl.thumbnail_url ? (
                                  <img
                                    src={pl.thumbnail_url}
                                    alt={pl.title}
                                    loading="lazy"
                                    className="h-full w-full object-cover transition-transform duration-300 ease-out group-hover:scale-[1.03]"
                                  />
                                ) : (
                                  <div className="flex h-full items-center justify-center">
                                    <ListVideo className="h-10 w-10" style={{ color: 'var(--ink-muted)' }} />
                                  </div>
                                )}
                                <div className="absolute bottom-2.5 right-2.5 flex items-center gap-1 rounded-md bg-slate-950/75 px-2 py-0.5 text-[12px] font-medium tabular-nums text-white backdrop-blur-sm">
                                  <Layers className="h-3 w-3" />
                                  <span>{pl.total_videos} 集</span>
                                </div>
                              </Link>

                              <div className="flex flex-1 flex-col p-5">
                                <Link
                                  to={`/playlists/${pl.id}`}
                                  className="line-clamp-2 font-serif text-[18px] font-semibold leading-[1.35] hover:underline"
                                  style={{ color: 'var(--ink)' }}
                                >
                                  {pl.title}
                                </Link>

                                <div
                                  className="mt-2 flex items-center justify-between gap-2 text-[13px]"
                                  style={{ color: 'var(--ink-muted)' }}
                                >
                                  <span className="truncate">{pl.channel || pl.youtube_playlist_id}</span>
                                  <span
                                    className="inline-flex shrink-0 items-center gap-1 font-medium"
                                    style={{ color: st.color }}
                                  >
                                    {st.spinning ? (
                                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                    ) : pl.status === 'completed' ? (
                                      <CheckCircle2 className="h-3.5 w-3.5" />
                                    ) : (
                                      <AlertCircle className="h-3.5 w-3.5" />
                                    )}
                                    <span>{st.label}</span>
                                  </span>
                                </div>

                                <div className="mt-4 space-y-1.5">
                                  <div
                                    className="flex justify-between text-[13px] tabular-nums"
                                    style={{ color: 'var(--ink-muted)' }}
                                  >
                                    <span>
                                      已生成 {pl.completed_videos}/{pl.total_videos} ({genPct}%)
                                    </span>
                                    {pl.total_duration_sec > 0 ? (
                                      <span className="inline-flex items-center gap-1">
                                        <Clock className="h-3.5 w-3.5" />
                                        {formatTime(pl.total_duration_sec)}
                                      </span>
                                    ) : (
                                      <span>
                                        已学 {pl.learned_modules}/{pl.total_modules}
                                      </span>
                                    )}
                                  </div>
                                  <div
                                    className="h-1.5 overflow-hidden rounded-full"
                                    style={{ backgroundColor: 'var(--bg-elevated)' }}
                                  >
                                    <div
                                      className="h-full rounded-full transition-[width] duration-300"
                                      style={{
                                        width: `${Math.max(pl.active_videos > 0 ? 4 : 0, pl.progress_percent)}%`,
                                        backgroundColor:
                                          pl.status === 'completed' ? 'var(--ok)' : 'var(--accent)',
                                      }}
                                    />
                                  </div>
                                </div>

                                {lastRec && (
                                  <div
                                    className="mt-3 flex items-center gap-1.5 truncate text-[12px] font-medium tabular-nums"
                                    style={{ color: 'var(--accent)' }}
                                  >
                                    <Bookmark className="h-3.5 w-3.5 shrink-0" />
                                    <span className="truncate">
                                      上次读到：{formatPlaylistReadingLabel(lastRec)}
                                    </span>
                                  </div>
                                )}

                                <div
                                  className="mt-5 flex items-center justify-between gap-2 border-t pt-3.5 text-[13px]"
                                  style={{ borderColor: 'var(--border)' }}
                                >
                                  <div className="flex flex-wrap items-center gap-3">
                                    {lastRec && (
                                      <Link
                                        to={`/course/${lastRec.courseId}`}
                                        className="inline-flex items-center gap-1 font-semibold hover:underline"
                                        style={{ color: 'var(--accent)' }}
                                      >
                                        <BookOpen className="h-3.5 w-3.5" />
                                        继续阅读
                                      </Link>
                                    )}
                                    <Link
                                      to={`/playlists/${pl.id}`}
                                      className={lastRec ? 'font-medium hover:underline' : 'font-semibold hover:underline'}
                                      style={{ color: lastRec ? 'var(--ink-secondary)' : 'var(--accent)' }}
                                    >
                                      进入列表
                                    </Link>
                                    {canResume && (
                                      <button
                                        type="button"
                                        onClick={() => void handleResumePlaylistAll(pl.id)}
                                        className="inline-flex items-center gap-1 font-medium hover:underline"
                                        style={{ color: 'var(--ink-secondary)' }}
                                      >
                                        <RotateCcw className="h-3.5 w-3.5" />
                                        断点继续
                                      </button>
                                    )}
                                  </div>
                                  <button
                                    type="button"
                                    onClick={() => void handleDeletePlaylist(pl)}
                                    className="inline-flex h-7 w-7 items-center justify-center rounded-md transition-opacity hover:opacity-75"
                                    style={{ color: 'var(--ink-muted)' }}
                                    title="删除整个课程列表"
                                  >
                                    <Trash2 className="h-4 w-4" />
                                  </button>
                                </div>
                              </div>
                            </article>
                          );
                        })}
                      </div>
                    </div>
                  )}

                  {/* Single Videos Grid */}
                  {showCourses && filteredCourses.length > 0 && (
                    <div>
                      {libraryFilter === 'all' && filteredPlaylists.length > 0 && (
                        <h2
                          className="mb-5 font-serif text-[22px] font-bold tracking-[-0.015em]"
                          style={{ color: 'var(--ink)' }}
                        >
                          单个视频课程
                        </h2>
                      )}
                      <div className="grid gap-6 sm:grid-cols-2 lg:grid-cols-3">
                        {filteredCourses.map((c) => {
                          const learnPct =
                            c.total_modules > 0
                              ? Math.round((c.learned_modules / c.total_modules) * 100)
                              : 0;
                          const active = isCourseActive(c.status);
                          const pausedImg = c.status === 'paused_image_config';
                          const failed = c.status === 'failed';
                          const completed = c.status === 'completed';
                          const rec = completed ? readingMap[c.id] || null : null;
                          const canOpenCourse =
                            completed || (!failed && !pausedImg && c.status !== 'queued') || c.completed_modules > 0;
                          const thumbContent = (
                            <>
                              {c.thumbnail_url ? (
                                <img
                                  src={c.thumbnail_url}
                                  alt={c.title}
                                  loading="lazy"
                                  className="h-full w-full object-cover transition-transform duration-300 ease-out group-hover:scale-[1.03]"
                                />
                              ) : (
                                <div className="flex h-full items-center justify-center">
                                  <PlayCircle className="h-10 w-10" style={{ color: 'var(--ink-muted)' }} />
                                </div>
                              )}
                              {c.duration_sec > 0 && (
                                <span className="absolute bottom-2.5 right-2.5 rounded-md bg-slate-950/75 px-2 py-0.5 text-[12px] font-medium tabular-nums text-white backdrop-blur-sm">
                                  {formatTime(c.duration_sec)}
                                </span>
                              )}
                            </>
                          );

                          return (
                            <article
                              key={c.id}
                              className="tt-card group flex flex-col overflow-hidden rounded-2xl border"
                              style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)' }}
                            >
                              {canOpenCourse ? (
                                <Link
                                  to={`/course/${c.id}`}
                                  className="relative block aspect-video overflow-hidden bg-slate-900/5"
                                >
                                  {thumbContent}
                                </Link>
                              ) : (
                                <div className="relative block aspect-video overflow-hidden bg-slate-900/5">
                                  {thumbContent}
                                </div>
                              )}

                              <div className="flex flex-1 flex-col p-5">
                                {canOpenCourse ? (
                                  <Link
                                    to={`/course/${c.id}`}
                                    className="line-clamp-2 font-serif text-[18px] font-semibold leading-[1.35] hover:underline"
                                    style={{ color: 'var(--ink)' }}
                                  >
                                    {c.title}
                                  </Link>
                                ) : (
                                  <h3
                                    className="line-clamp-2 font-serif text-[18px] font-semibold leading-[1.35]"
                                    style={{ color: 'var(--ink)' }}
                                  >
                                    {c.title}
                                  </h3>
                                )}
                                <div
                                  className="mt-2 flex items-center justify-between gap-2 text-[13px]"
                                  style={{ color: 'var(--ink-muted)' }}
                                >
                                  <span className="truncate">{c.channel || c.youtube_id}</span>
                                  {c.status === 'completed' ? (
                                    <span className="inline-flex shrink-0 items-center gap-1 font-medium" style={{ color: 'var(--ok)' }}>
                                      <CheckCircle2 className="h-3.5 w-3.5" />
                                      已完成
                                    </span>
                                  ) : pausedImg ? (
                                    <span className="inline-flex shrink-0 items-center gap-1 font-medium" style={{ color: 'var(--audit)' }}>
                                      <AlertCircle className="h-3.5 w-3.5" />
                                      待配生图
                                    </span>
                                  ) : failed ? (
                                    <span className="inline-flex shrink-0 items-center gap-1 font-medium" style={{ color: 'var(--danger)' }}>
                                      <AlertCircle className="h-3.5 w-3.5" />
                                      待恢复
                                    </span>
                                  ) : (
                                    <span className="inline-flex shrink-0 items-center gap-1 font-medium tabular-nums" style={{ color: 'var(--accent)' }}>
                                      <Loader2 className="h-3.5 w-3.5 animate-spin" />
                                      {Math.round(c.progress_percent)}%
                                    </span>
                                  )}
                                </div>

                                {pausedImg && (
                                  <div
                                    className="mt-3 space-y-2 rounded-xl p-3 text-[13px]"
                                    style={{ backgroundColor: 'var(--audit-soft)', color: 'var(--ink)' }}
                                  >
                                    <p className="line-clamp-2">{c.error_message || '生图未就绪，已暂停任务。'}</p>
                                    <div className="flex flex-wrap gap-3">
                                      <Link
                                        to="/settings?tab=slots#slot-image"
                                        className="font-semibold underline"
                                        style={{ color: 'var(--audit)' }}
                                      >
                                        配置生图模型
                                      </Link>
                                      <button
                                        type="button"
                                        onClick={() => void handleResumeCourse(c.id)}
                                        className="font-medium hover:underline"
                                        style={{ color: 'var(--ink-secondary)' }}
                                      >
                                        继续生成
                                      </button>
                                    </div>
                                  </div>
                                )}

                                {failed && c.error_message && (
                                  <p
                                    className="mt-3 line-clamp-2 rounded-xl p-3 text-[13px]"
                                    style={{ backgroundColor: 'var(--danger-soft)', color: 'var(--danger)' }}
                                  >
                                    {c.error_message}
                                  </p>
                                )}

                                {c.total_modules > 0 && (
                                  <div className="mt-4 space-y-1.5">
                                    <div
                                      className="flex justify-between text-[13px] tabular-nums"
                                      style={{ color: 'var(--ink-muted)' }}
                                    >
                                      <span>
                                        已生成 {c.completed_modules}/{c.total_modules} 节
                                      </span>
                                      <span>已学 {learnPct}%</span>
                                    </div>
                                    <div
                                      className="h-1.5 overflow-hidden rounded-full"
                                      style={{ backgroundColor: 'var(--bg-elevated)' }}
                                    >
                                      <div
                                        className="h-full rounded-full transition-[width] duration-300"
                                        style={{
                                          width: `${learnPct}%`,
                                          backgroundColor: 'var(--ok)',
                                        }}
                                      />
                                    </div>
                                  </div>
                                )}

                                {rec && (
                                  <div
                                    className="mt-3 flex items-center gap-1.5 truncate text-[12px] font-medium tabular-nums"
                                    style={{ color: 'var(--accent)' }}
                                  >
                                    <Bookmark className="h-3.5 w-3.5 shrink-0" />
                                    <span className="truncate">
                                      上次读到：{formatReadingPositionLabel(rec)}
                                    </span>
                                  </div>
                                )}

                                <div
                                  className="mt-5 flex flex-wrap items-center justify-between gap-2 border-t pt-3.5 text-[13px]"
                                  style={{ borderColor: 'var(--border)' }}
                                >
                                  <div className="flex flex-wrap items-center gap-3">
                                    {failed && (
                                      <button
                                        type="button"
                                        onClick={() => void handleResumeCourse(c.id)}
                                        className="inline-flex items-center gap-1 font-semibold hover:underline"
                                        style={{ color: 'var(--accent)' }}
                                      >
                                        <RotateCcw className="h-3.5 w-3.5" />
                                        断点继续
                                      </button>
                                    )}
                                    {c.status === 'completed' && (
                                      <>
                                        <Link
                                          to={`/course/${c.id}`}
                                          className="inline-flex items-center gap-1 font-semibold hover:underline"
                                          style={{ color: 'var(--accent)' }}
                                        >
                                          {rec && <BookOpen className="h-3.5 w-3.5" />}
                                          {rec ? '继续阅读' : '开始精读'}
                                        </Link>
                                        <button
                                          type="button"
                                          onClick={() => void handleRelecture(c.id)}
                                          className="hover:underline"
                                          style={{ color: 'var(--ink-secondary)' }}
                                          title="复用本地素材，用新版引擎重新精讲"
                                        >
                                          重讲
                                        </button>
                                        <a
                                          href={api.exportUrl(c.id)}
                                          className="inline-flex items-center gap-1 hover:underline"
                                          style={{ color: 'var(--ink-secondary)' }}
                                          title="导出带图 Markdown ZIP"
                                        >
                                          <Download className="h-3.5 w-3.5" />
                                          导出
                                        </a>
                                      </>
                                    )}
                                    {c.raw_video_exists && !active && (
                                      <button
                                        type="button"
                                        onClick={() => void handleCleanRaw(c.id)}
                                        className="inline-flex items-center gap-1 hover:underline"
                                        style={{ color: 'var(--ink-muted)' }}
                                        title="删除 raw.mp4 释放磁盘空间"
                                      >
                                        <HardDrive className="h-3.5 w-3.5" />
                                        {formatBytes(c.raw_video_size_bytes)}
                                      </button>
                                    )}
                                  </div>

                                  <button
                                    type="button"
                                    onClick={() => void handleDeleteCourse(c)}
                                    className="inline-flex h-7 w-7 items-center justify-center rounded-md transition-opacity hover:opacity-75"
                                    style={{ color: 'var(--ink-muted)' }}
                                    title="删除课程"
                                  >
                                    <Trash2 className="h-4 w-4" />
                                  </button>
                                </div>
                              </div>
                            </article>
                          );
                        })}
                      </div>
                    </div>
                  )}
                </div>
              )}
            </>
          )}
        </section>
      </main>
    </div>
  );
}
