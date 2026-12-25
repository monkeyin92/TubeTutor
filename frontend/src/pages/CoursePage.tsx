import { useCallback, useEffect, useRef, useState } from 'react';
import { Link, useParams } from 'react-router-dom';
import {
  ArrowLeft,
  BookmarkCheck,
  ChevronLeft,
  ChevronRight,
  Command,
  Download,
  HardDrive,
  Loader2,
  PanelLeft,
  PanelRight,
  RotateCcw,
  Settings,
  Sparkles,
} from 'lucide-react';
import { api, subscribeCourseEvents } from '../api/client';
import { CommandPalette } from '../components/CommandPalette';
import { CourseSidebar, type ActiveView } from '../components/CourseSidebar';
import { FloatingVideoPlayer } from '../components/FloatingVideoPlayer';
import { GitHubLink } from '../components/GitHubLink';
import { ImageLightbox } from '../components/ImageLightbox';
import { LecturePane } from '../components/LecturePane';
import { StudyAssistantPane, type AssistantTab } from '../components/StudyAssistantPane';
import { ThemeToggle } from '../components/ThemeToggle';
import type { CourseDetail, ModuleDetail } from '../types/course';
import { formatBytes, isCourseActive } from '../utils/format';
import {
  formatReadingPositionLabel,
  getReadingRecord,
  saveReadingRecord,
  type ReadingRecord,
} from '../utils/readingHistory';

interface CoursePageProps {
  dark: boolean;
  onToggleTheme: () => void;
}

const FONT_SIZES = [16, 17.5, 19, 21];

export function CoursePage({ dark, onToggleTheme }: CoursePageProps) {
  const { id } = useParams<{ id: string }>();
  const [course, setCourse] = useState<CourseDetail | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const [leftOpen, setLeftOpen] = useState(true);
  const [rightOpen, setRightOpen] = useState(true);
  const [cmdOpen, setCmdOpen] = useState(false);
  const [activeView, setActiveView] = useState<ActiveView>('overview');
  const [activeModuleId, setActiveModuleId] = useState<number | null>(null);
  const [assistantTab, setAssistantTab] = useState<AssistantTab>('tutor');
  const [quotedText, setQuotedText] = useState<string | null>(null);
  const [regeneratingModuleId, setRegeneratingModuleId] = useState<number | null>(null);

  const [fontSize, setFontSize] = useState<number>(() => {
    try {
      const saved = Number(localStorage.getItem('tubetutor-font-size'));
      return FONT_SIZES.includes(saved) ? saved : 17.5;
    } catch {
      return 17.5;
    }
  });

  const [playerVisible, setPlayerVisible] = useState(false);
  const [seekSeconds, setSeekSeconds] = useState(0);
  const [seekNonce, setSeekNonce] = useState(0);
  const [lightbox, setLightbox] = useState<{ src: string; caption: string } | null>(null);
  const [pendingRestoreScroll, setPendingRestoreScroll] = useState<{ key: string; top: number } | null>(null);
  const [restoredNotice, setRestoredNotice] = useState<string | null>(null);

  const restoredCourseIdRef = useRef<string | null>(null);
  const latestRecordRef = useRef<ReadingRecord | null>(null);
  const saveTimerRef = useRef<number | null>(null);
  const noticeTimerRef = useRef<number | null>(null);

  const flushReadingRecord = useCallback(() => {
    if (saveTimerRef.current !== null) {
      window.clearTimeout(saveTimerRef.current);
      saveTimerRef.current = null;
    }
    const rec = latestRecordRef.current;
    if (rec) {
      saveReadingRecord({ ...rec, updatedAt: Date.now() });
    }
  }, []);

  const buildReadingRecord = useCallback(
    (
      targetCourse: CourseDetail,
      view: ActiveView,
      modId: number | null,
      scrollTop: number,
      scrollPct: number
    ): ReadingRecord | null => {
      if (targetCourse.status !== 'completed' && targetCourse.modules.length === 0) return null;
      if (view === 'overview' && scrollTop < 30) return null;
      const mod = view === 'module' ? targetCourse.modules.find((m) => m.id === modId) || null : null;
      return {
        courseId: targetCourse.id,
        playlistId: targetCourse.playlist_id ?? null,
        playlistIndex: targetCourse.playlist_index ?? 0,
        courseTitle: targetCourse.title,
        activeView: view,
        moduleId: mod ? mod.id : null,
        moduleIndex: mod ? mod.module_index : null,
        moduleTitle: mod ? mod.title : undefined,
        scrollTop: Math.max(0, Math.round(scrollTop)),
        scrollPct: Math.max(0, Math.min(100, Math.round(scrollPct))),
        updatedAt: Date.now(),
      };
    },
    []
  );

  useEffect(() => {
    document.documentElement.style.setProperty('--reading-font-size', `${fontSize}px`);
    try {
      localStorage.setItem('tubetutor-font-size', String(fontSize));
    } catch {
      // ignore
    }
  }, [fontSize]);

  useEffect(() => {
    const onVisibility = () => {
      if (document.visibilityState === 'hidden') flushReadingRecord();
    };
    window.addEventListener('beforeunload', flushReadingRecord);
    document.addEventListener('visibilitychange', onVisibility);
    return () => {
      window.removeEventListener('beforeunload', flushReadingRecord);
      document.removeEventListener('visibilitychange', onVisibility);
      flushReadingRecord();
      if (noticeTimerRef.current !== null) window.clearTimeout(noticeTimerRef.current);
    };
  }, [flushReadingRecord]);

  const fetchCourse = useCallback(async () => {
    if (!id) return;
    try {
      const data = await api.getCourse(id);
      setCourse(data);
      setError(null);

      if (restoredCourseIdRef.current !== data.id) {
        const saved = getReadingRecord(data.id);
        let nextView: ActiveView =
          data.modules.length > 0 && !data.overview_markdown ? 'module' : 'overview';
        let nextModId: number | null = data.modules.length > 0 ? data.modules[0].id : null;
        let restoredFromSaved = false;
        let restoredTop = 0;

        if (saved) {
          if (saved.activeView === 'module' && saved.moduleId !== null) {
            const matched = data.modules.find((m) => m.id === saved.moduleId);
            if (matched) {
              nextView = 'module';
              nextModId = matched.id;
              restoredTop = saved.scrollTop || 0;
              restoredFromSaved = true;
            }
          } else if (saved.activeView === 'glossary') {
            nextView = 'glossary';
            restoredTop = saved.scrollTop || 0;
            restoredFromSaved = true;
          } else if (saved.activeView === 'overview' && (data.overview_markdown || data.modules.length === 0)) {
            nextView = 'overview';
            restoredTop = saved.scrollTop || 0;
            restoredFromSaved = restoredTop >= 30;
          }
        }

        setActiveView(nextView);
        setActiveModuleId(nextModId);
        restoredCourseIdRef.current = data.id;

        if (restoredFromSaved) {
          if (restoredTop > 0) {
            setPendingRestoreScroll({
              key: `${data.id}:${nextView}:${nextView === 'module' ? nextModId ?? 'none' : 'none'}`,
              top: restoredTop,
            });
          } else {
            setPendingRestoreScroll(null);
          }
          const recForLabel = buildReadingRecord(data, nextView, nextModId, restoredTop, saved?.scrollPct || 0);
          if (recForLabel) latestRecordRef.current = recForLabel;
          setRestoredNotice(`已回到上次阅读位置：${formatReadingPositionLabel(saved!)}`);
          if (noticeTimerRef.current !== null) window.clearTimeout(noticeTimerRef.current);
          noticeTimerRef.current = window.setTimeout(() => setRestoredNotice(null), 3200);
        } else {
          setPendingRestoreScroll(null);
          latestRecordRef.current = null;
        }
      } else {
        setActiveModuleId((cur) => {
          if (cur && data.modules.some((m) => m.id === cur)) return cur;
          if (data.modules.length > 0) return data.modules[0].id;
          return null;
        });
      }
    } catch (err) {
      setError(err instanceof Error ? err.message : '加载课程失败');
    } finally {
      setLoading(false);
    }
  }, [id, buildReadingRecord]);

  useEffect(() => {
    flushReadingRecord();
    restoredCourseIdRef.current = null;
    latestRecordRef.current = null;
    setPendingRestoreScroll(null);
    setRestoredNotice(null);
    setActiveView('overview');
    setActiveModuleId(null);
    setLoading(true);
    void fetchCourse();
  }, [id, fetchCourse, flushReadingRecord]);

  const navigateView = useCallback(
    (nextView: ActiveView, nextModId?: number | null) => {
      setPendingRestoreScroll(null);
      setRestoredNotice(null);
      setActiveView(nextView);
      const resolvedModId = nextView === 'module' ? (nextModId ?? activeModuleId) : activeModuleId;
      if (nextView === 'module' && nextModId !== undefined) {
        setActiveModuleId(nextModId);
      }
      if (course && restoredCourseIdRef.current === course.id) {
        const rec = buildReadingRecord(course, nextView, resolvedModId, 0, 0);
        latestRecordRef.current = rec;
        if (rec) saveReadingRecord(rec);
      }
    },
    [course, activeModuleId, buildReadingRecord]
  );

  const handleScrollPositionChange = useCallback(
    (scrollTop: number, scrollPct: number) => {
      if (!course || restoredCourseIdRef.current !== course.id) return;
      const rec = buildReadingRecord(course, activeView, activeModuleId, scrollTop, scrollPct);
      if (!rec) return;
      latestRecordRef.current = rec;
      if (saveTimerRef.current !== null) return;
      saveTimerRef.current = window.setTimeout(() => {
        saveTimerRef.current = null;
        if (latestRecordRef.current) {
          saveReadingRecord(latestRecordRef.current);
        }
      }, 250);
    },
    [course, activeView, activeModuleId, buildReadingRecord]
  );

  // Keyboard shortcuts: Cmd/Ctrl+K command palette, j/k next/prev module
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if ((e.metaKey || e.ctrlKey) && e.key.toLowerCase() === 'k') {
        e.preventDefault();
        setCmdOpen((v) => !v);
        return;
      }
      const tag = (e.target as HTMLElement)?.tagName;
      if (tag === 'INPUT' || tag === 'TEXTAREA' || tag === 'SELECT') return;
      if (!course || !course.modules.length || activeView !== 'module') return;
      const curIdx = course.modules.findIndex((m) => m.id === activeModuleId);
      if (e.key === 'j' && curIdx >= 0 && curIdx < course.modules.length - 1) {
        navigateView('module', course.modules[curIdx + 1].id);
      } else if (e.key === 'k' && curIdx > 0) {
        navigateView('module', course.modules[curIdx - 1].id);
      }
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [course, activeView, activeModuleId, navigateView]);

  useEffect(() => {
    if (!id || !course) return;
    if (!isCourseActive(course.status)) return;
    const unsub = subscribeCourseEvents(id, (snap) => {
      void fetchCourse();
      if (!isCourseActive(snap.course.status)) {
        unsub();
      }
    });
    return unsub;
  }, [id, course?.status, fetchCourse]);

  const activeModule: ModuleDetail | null =
    course?.modules.find((m) => m.id === activeModuleId) || null;

  const handleJumpToTime = useCallback((seconds: number) => {
    setSeekSeconds(seconds);
    setSeekNonce((n) => n + 1);
    setPlayerVisible(true);
  }, []);

  const handleToggleComplete = async (mod: ModuleDetail) => {
    if (!id) return;
    const updated = await api.updateProgress(id, mod.id, !mod.is_completed);
    setCourse((prev) =>
      prev
        ? { ...prev, modules: prev.modules.map((m) => (m.id === updated.id ? updated : m)) }
        : prev
    );
  };

  const handleRegenerateModule = async (moduleId: number) => {
    if (!id) return;
    setRegeneratingModuleId(moduleId);
    try {
      const updated = await api.regenerateModule(id, moduleId);
      setCourse((prev) =>
        prev
          ? { ...prev, modules: prev.modules.map((m) => (m.id === updated.id ? updated : m)) }
          : prev
      );
    } catch (err) {
      window.alert(err instanceof Error ? err.message : '重生成失败');
    } finally {
      setRegeneratingModuleId(null);
    }
  };

  const handleRelectureAll = async () => {
    if (!id) return;
    if (!window.confirm('将复用已缓存字幕与参考画面，用新版「通俗费曼 + 互动图解动画 + 零原片截图/时间标记」引擎重新生成整门课，确定开始吗？')) {
      return;
    }
    await api.relectureCourse(id);
    void fetchCourse();
  };

  const handleTranslateSubtitles = async (moduleId: number) => {
    if (!id) return;
    const updated = await api.translateSubtitles(id, moduleId);
    setCourse((prev) =>
      prev
        ? { ...prev, modules: prev.modules.map((m) => (m.id === updated.id ? updated : m)) }
        : prev
    );
  };

  const handleCleanRawVideo = async () => {
    if (!id) return;
    await api.deleteRawVideo(id);
    setCourse((prev) =>
      prev ? { ...prev, raw_video_exists: false, raw_video_size_bytes: 0 } : prev
    );
  };

  const handleResume = async () => {
    if (!id) return;
    await api.resumeCourse(id);
    void fetchCourse();
  };

  const cycleFontSize = (delta: number) => {
    setFontSize((cur) => {
      const idx = FONT_SIZES.indexOf(cur);
      const nextIdx = Math.max(0, Math.min(FONT_SIZES.length - 1, (idx === -1 ? 1 : idx) + delta));
      return FONT_SIZES[nextIdx];
    });
  };

  if (loading) {
    return (
      <div
        className="flex h-screen items-center justify-center gap-2 text-sm"
        style={{ backgroundColor: 'var(--bg-canvas)', color: 'var(--ink-muted)' }}
      >
        <Loader2 className="h-5 w-5 animate-spin" />
        <span>正在加载课程…</span>
      </div>
    );
  }

  if (error || !course) {
    return (
      <div
        className="flex h-screen flex-col items-center justify-center gap-4 p-6 text-center"
        style={{ backgroundColor: 'var(--bg-canvas)', color: 'var(--ink)' }}
      >
        <p className="text-sm">{error || '课程不存在'}</p>
        <Link
          to="/"
          className="inline-flex h-9 items-center gap-1.5 rounded-lg px-4 text-sm font-medium text-white"
          style={{ backgroundColor: 'var(--accent)' }}
        >
          <ArrowLeft className="h-4 w-4" />
          返回课程库
        </Link>
      </div>
    );
  }

  const active = isCourseActive(course.status);

  return (
    <div className="flex h-screen flex-col overflow-hidden" style={{ backgroundColor: 'var(--bg-canvas)' }}>
      {/* Larger h-14 Workbench Top Bar */}
      <header
        className="flex h-14 shrink-0 items-center justify-between gap-2 border-b px-3.5"
        style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)' }}
      >
        <div className="flex min-w-0 items-center gap-2">
          <Link
            to={course.playlist_id ? `/playlists/${course.playlist_id}` : '/'}
            title={course.playlist_title ? `返回列表：${course.playlist_title}` : '返回课程库'}
            className="inline-flex h-9 shrink-0 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium"
            style={{ borderColor: 'var(--border)', color: 'var(--ink-secondary)' }}
          >
            <ArrowLeft className="h-4 w-4" />
            <span className="hidden sm:inline">{course.playlist_id ? '返回列表' : '课程库'}</span>
          </Link>

          {course.playlist_id && (course.prev_course_id || course.next_course_id) && (
            <div
              className="hidden h-9 shrink-0 items-center rounded-lg border px-0.5 md:inline-flex"
              style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)' }}
            >
              {course.prev_course_id ? (
                <Link
                  to={`/course/${course.prev_course_id}`}
                  className="inline-flex h-8 items-center gap-0.5 rounded px-2 text-xs hover:opacity-80"
                  style={{ color: 'var(--ink-secondary)' }}
                  title="上一集"
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                  <span>上一集</span>
                </Link>
              ) : (
                <span
                  className="inline-flex h-8 items-center gap-0.5 px-2 text-xs opacity-35"
                  style={{ color: 'var(--ink-muted)' }}
                >
                  <ChevronLeft className="h-3.5 w-3.5" />
                  <span>上一集</span>
                </span>
              )}
              {course.next_course_id ? (
                <Link
                  to={`/course/${course.next_course_id}`}
                  className="inline-flex h-8 items-center gap-0.5 rounded px-2 text-xs hover:opacity-80"
                  style={{ color: 'var(--ink-secondary)' }}
                  title="下一集"
                >
                  <span>下一集</span>
                  <ChevronRight className="h-3.5 w-3.5" />
                </Link>
              ) : (
                <span
                  className="inline-flex h-8 items-center gap-0.5 px-2 text-xs opacity-35"
                  style={{ color: 'var(--ink-muted)' }}
                >
                  <span>下一集</span>
                  <ChevronRight className="h-3.5 w-3.5" />
                </span>
              )}
            </div>
          )}

          <button
            type="button"
            onClick={() => setLeftOpen((v) => !v)}
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border"
            style={{
              borderColor: 'var(--border)',
              backgroundColor: leftOpen ? 'var(--accent-soft)' : 'transparent',
              color: leftOpen ? 'var(--accent)' : 'var(--ink-secondary)',
            }}
            title={leftOpen ? '收起章节导航' : '展开章节导航'}
          >
            <PanelLeft className="h-4 w-4" />
          </button>

          <h1 className="truncate font-serif text-[16px] font-semibold" style={{ color: 'var(--ink)' }}>
            {course.title}
          </h1>

          {active && (
            <span
              className="hidden shrink-0 items-center gap-1.5 rounded-full px-2.5 py-1 text-xs sm:inline-flex"
              style={{ backgroundColor: 'var(--accent-soft)', color: 'var(--accent)' }}
            >
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
              {course.stage_message}
            </span>
          )}
        </div>

        <div className="flex shrink-0 items-center gap-1.5">
          {/* Quick Cmd+K Trigger */}
          <button
            type="button"
            onClick={() => setCmdOpen(true)}
            className="hidden h-9 items-center gap-1.5 rounded-lg border px-2.5 text-xs md:inline-flex"
            style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)', color: 'var(--ink-muted)' }}
            title="快速跳转（⌘K）"
          >
            <Command className="h-3.5 w-3.5" />
            <span className="font-mono">K</span>
          </button>

          {/* Font Size Control */}
          <div
            className="hidden h-9 items-center rounded-lg border px-1 lg:inline-flex"
            style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)' }}
            title="调节正文字号"
          >
            <button
              type="button"
              onClick={() => cycleFontSize(-1)}
              className="h-7 rounded px-2 text-xs font-semibold hover:opacity-75"
              style={{ color: 'var(--ink-secondary)' }}
            >
              A-
            </button>
            <span className="font-mono text-[11px]" style={{ color: 'var(--ink-muted)' }}>
              {fontSize}
            </span>
            <button
              type="button"
              onClick={() => cycleFontSize(1)}
              className="h-7 rounded px-2 text-xs font-semibold hover:opacity-75"
              style={{ color: 'var(--ink-secondary)' }}
            >
              A+
            </button>
          </div>

          {course.status === 'failed' && (
            <button
              type="button"
              onClick={() => void handleResume()}
              className="inline-flex h-9 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium"
              style={{
                borderColor: 'var(--accent)',
                backgroundColor: 'var(--accent-soft)',
                color: 'var(--accent)',
              }}
            >
              <RotateCcw className="h-3.5 w-3.5" />
              断点继续
            </button>
          )}

          {!active && course.modules.length > 0 && (
            <button
              type="button"
              onClick={() => void handleRelectureAll()}
              className="inline-flex h-9 shrink-0 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium"
              style={{
                borderColor: 'var(--accent)',
                backgroundColor: 'var(--accent-soft)',
                color: 'var(--accent)',
              }}
              title="复用本地字幕与参考画面，用新版互动图解引擎重新生成整门课"
            >
              <Sparkles className="h-3.5 w-3.5" />
              <span className="hidden md:inline">新版重讲全课</span>
            </button>
          )}

          {course.raw_video_exists && !active && (
            <button
              type="button"
              onClick={() => void handleCleanRawVideo()}
              className="hidden h-9 items-center gap-1 rounded-lg border px-2.5 text-xs xl:inline-flex"
              style={{ borderColor: 'var(--border)', color: 'var(--ink-muted)' }}
              title="清理原视频 raw.mp4"
            >
              <HardDrive className="h-3.5 w-3.5" />
              {formatBytes(course.raw_video_size_bytes)}
            </button>
          )}

          <a
            href={api.exportUrl(course.id)}
            className="inline-flex h-9 items-center gap-1 rounded-lg border px-2.5 text-xs font-medium"
            style={{
              borderColor: 'var(--border-strong)',
              backgroundColor: 'var(--bg-elevated)',
              color: 'var(--ink-secondary)',
            }}
          >
            <Download className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">导出</span>
          </a>

          <GitHubLink variant="icon" className="hidden sm:inline-flex" />

          <Link
            to="/settings"
            className="inline-flex h-9 w-9 items-center justify-center rounded-lg border"
            style={{ borderColor: 'var(--border)', color: 'var(--ink-secondary)' }}
            title="模型与设置中心"
          >
            <Settings className="h-4 w-4" />
          </Link>

          <ThemeToggle dark={dark} onToggle={onToggleTheme} />

          <button
            type="button"
            onClick={() => setRightOpen((v) => !v)}
            className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-lg border"
            style={{
              borderColor: 'var(--border)',
              backgroundColor: rightOpen ? 'var(--accent-soft)' : 'transparent',
              color: rightOpen ? 'var(--accent)' : 'var(--ink-secondary)',
            }}
            title={rightOpen ? '收起 AI 私教与测验' : '展开 AI 私教与测验'}
          >
            <PanelRight className="h-4 w-4" />
          </button>
        </div>
      </header>

      {course.status === 'paused_image_config' && (
        <div
          className="flex flex-wrap items-center justify-between gap-2 border-b px-4 py-2 text-xs"
          style={{
            borderColor: 'var(--audit)',
            backgroundColor: 'var(--audit-soft)',
            color: 'var(--ink)',
          }}
        >
          <span className="min-w-0 flex-1">
            <strong style={{ color: 'var(--audit)' }}>已暂停（需要生图模型）：</strong>
            {course.error_message || '生图未就绪或调用失败，已完成进度已保留。'}
          </span>
          <div className="flex shrink-0 items-center gap-2">
            <Link
              to="/settings?tab=slots#slot-image"
              className="inline-flex h-7 items-center rounded-md px-2.5 font-medium text-white"
              style={{ backgroundColor: 'var(--audit)' }}
            >
              前往配置生图模型
            </Link>
            <button
              type="button"
              onClick={() => void handleResume()}
              className="inline-flex h-7 items-center gap-1 rounded-md border px-2.5 font-medium"
              style={{ borderColor: 'var(--audit)', backgroundColor: 'var(--bg-sheet)', color: 'var(--audit)' }}
            >
              <RotateCcw className="h-3 w-3" />
              已配好，断点继续
            </button>
          </div>
        </div>
      )}

      <div className="flex min-h-0 flex-1 overflow-hidden">
        {leftOpen && (
          <CourseSidebar
            course={course}
            activeView={activeView}
            activeModuleId={activeModuleId}
            regeneratingModuleId={regeneratingModuleId}
            onSelectOverview={() => navigateView('overview')}
            onSelectGlossary={() => navigateView('glossary')}
            onSelectModule={(mid) => navigateView('module', mid)}
            onToggleComplete={(mod) => void handleToggleComplete(mod)}
            onRegenerateModule={(mid) => void handleRegenerateModule(mid)}
          />
        )}

        <LecturePane
          course={course}
          activeView={activeView}
          activeModule={activeModule}
          dark={dark}
          regeneratingModuleId={regeneratingModuleId}
          onSelectModule={(mid) => navigateView('module', mid)}
          onToggleComplete={(mod) => void handleToggleComplete(mod)}
          onRegenerateModule={(mid) => void handleRegenerateModule(mid)}
          onTranslateSubtitles={handleTranslateSubtitles}
          onRelectureAll={() => void handleRelectureAll()}
          onJumpToTime={handleJumpToTime}
          onPreviewImage={(src, caption) => setLightbox({ src, caption })}
          onAskSelection={(text) => {
            setQuotedText(text);
            setAssistantTab('tutor');
            setRightOpen(true);
          }}
          restoreScroll={pendingRestoreScroll}
          onScrollPositionChange={handleScrollPositionChange}
        />

        {rightOpen && (
          <StudyAssistantPane
            courseId={course.id}
            activeModule={activeView === 'module' ? activeModule : null}
            activeTab={assistantTab}
            dark={dark}
            quotedText={quotedText}
            onTabChange={setAssistantTab}
            onClearQuote={() => setQuotedText(null)}
            onModuleUpdated={(updated) =>
              setCourse((prev) =>
                prev
                  ? {
                      ...prev,
                      modules: prev.modules.map((m) => (m.id === updated.id ? updated : m)),
                    }
                  : prev
              )
            }
            onJumpToTime={handleJumpToTime}
            onPreviewImage={(src, caption) => setLightbox({ src, caption })}
          />
        )}
      </div>

      <FloatingVideoPlayer
        courseId={course.id}
        youtubeId={course.youtube_id}
        rawVideoExists={course.raw_video_exists}
        seekSeconds={seekSeconds}
        seekNonce={seekNonce}
        visible={playerVisible}
        onClose={() => setPlayerVisible(false)}
      />

      <ImageLightbox
        src={lightbox?.src || null}
        caption={lightbox?.caption}
        onClose={() => setLightbox(null)}
      />

      <CommandPalette
        open={cmdOpen}
        course={course}
        onClose={() => setCmdOpen(false)}
        onSelectOverview={() => navigateView('overview')}
        onSelectGlossary={() => navigateView('glossary')}
        onSelectModule={(mid) => navigateView('module', mid)}
      />

      {restoredNotice && (
        <div
          className="fixed bottom-5 left-1/2 z-40 inline-flex -translate-x-1/2 items-center gap-2 rounded-full border px-4 py-2 text-xs font-medium shadow-lg backdrop-blur-sm"
          style={{
            borderColor: 'var(--accent)',
            backgroundColor: 'var(--bg-sheet)',
            color: 'var(--ink)',
          }}
        >
          <BookmarkCheck className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--accent)' }} />
          <span>{restoredNotice}</span>
        </div>
      )}
    </div>
  );
}
