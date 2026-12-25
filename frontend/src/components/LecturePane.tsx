import { useEffect, useMemo, useRef, useState } from 'react';
import {
  AlertTriangle,
  ArrowLeft,
  ArrowRight,
  CheckCircle2,
  ChevronDown,
  ChevronUp,
  Circle,
  Clock,
  Info,
  Loader2,
  MessageSquarePlus,
  Play,
  RefreshCw,
  Search,
  ShieldCheck,
  Sparkles,
  Target,
} from 'lucide-react';
import type { CourseDetail, ModuleDetail } from '../types/course';
import { formatTime } from '../utils/format';
import { CourseKnowledgeMap } from './CourseKnowledgeMap';
import type { ActiveView } from './CourseSidebar';
import { MarkdownRenderer } from './MarkdownRenderer';
import { ModuleAudioPlayer } from './ModuleAudioPlayer';
import { SubtitleDrawer } from './SubtitleDrawer';

interface LecturePaneProps {
  course: CourseDetail;
  activeView: ActiveView;
  activeModule: ModuleDetail | null;
  dark: boolean;
  regeneratingModuleId: number | null;
  onSelectModule: (moduleId: number) => void;
  onToggleComplete: (mod: ModuleDetail) => void;
  onRegenerateModule: (moduleId: number) => void;
  onTranslateSubtitles: (moduleId: number) => Promise<void>;
  onRelectureAll: () => void;
  onJumpToTime: (seconds: number) => void;
  onPreviewImage: (src: string, caption: string) => void;
  onAskSelection: (text: string) => void;
  restoreScroll?: { key: string; top: number } | null;
  onScrollPositionChange?: (scrollTop: number, scrollPct: number) => void;
}

export function LecturePane({
  course,
  activeView,
  activeModule,
  dark,
  regeneratingModuleId,
  onSelectModule,
  onToggleComplete,
  onRegenerateModule,
  onTranslateSubtitles,
  onRelectureAll,
  onJumpToTime,
  onPreviewImage,
  onAskSelection,
  restoreScroll = null,
  onScrollPositionChange,
}: LecturePaneProps) {
  const [glossaryQuery, setGlossaryQuery] = useState('');
  const [auditOpen, setAuditOpen] = useState(false);
  const [infoOpen, setInfoOpen] = useState(false);
  const [scrollPct, setScrollPct] = useState(0);
  const [selectionBtn, setSelectionBtn] = useState<{ text: string; x: number; y: number } | null>(null);
  const scrollRef = useRef<HTMLDivElement | null>(null);
  const appliedRestoreKeyRef = useRef<string | null>(null);
  const prevViewKeyRef = useRef<string | null>(null);
  const userScrolledRef = useRef(false);
  const programmaticScrollRef = useRef(false);

  useEffect(() => {
    const currentKey = `${course.id}:${activeView}:${activeModule?.id ?? 'none'}`;
    if (prevViewKeyRef.current !== currentKey) {
      setAuditOpen(false);
      setInfoOpen(false);
      setSelectionBtn(null);
    }

    const timers: number[] = [];
    let rafId: number | null = null;
    let releaseRafId: number | null = null;
    let cancelled = false;

    if (
      restoreScroll &&
      restoreScroll.key === currentKey &&
      restoreScroll.top > 0 &&
      appliedRestoreKeyRef.current !== currentKey
    ) {
      prevViewKeyRef.current = currentKey;
      userScrolledRef.current = false;

      const applyTop = (markDone: boolean) => {
        if (cancelled || userScrolledRef.current) return;
        const el = scrollRef.current;
        if (!el) return;
        programmaticScrollRef.current = true;
        el.scrollTop = restoreScroll.top;
        const maxScroll = el.scrollHeight - el.clientHeight;
        setScrollPct(maxScroll > 0 ? Math.min(100, Math.round((el.scrollTop / maxScroll) * 100)) : 0);
        if (markDone) {
          appliedRestoreKeyRef.current = currentKey;
        }
        if (releaseRafId !== null) window.cancelAnimationFrame(releaseRafId);
        releaseRafId = window.requestAnimationFrame(() => {
          programmaticScrollRef.current = false;
        });
      };

      rafId = window.requestAnimationFrame(() => applyTop(false));
      timers.push(window.setTimeout(() => applyTop(false), 180));
      timers.push(window.setTimeout(() => applyTop(true), 450));
    } else if (prevViewKeyRef.current !== currentKey) {
      prevViewKeyRef.current = currentKey;
      if (!restoreScroll) appliedRestoreKeyRef.current = null;
      setScrollPct(0);
      if (scrollRef.current) scrollRef.current.scrollTop = 0;
    } else if (!restoreScroll) {
      appliedRestoreKeyRef.current = null;
    }

    return () => {
      cancelled = true;
      if (rafId !== null) window.cancelAnimationFrame(rafId);
      if (releaseRafId !== null) window.cancelAnimationFrame(releaseRafId);
      timers.forEach((t) => window.clearTimeout(t));
    };
  }, [course.id, activeView, activeModule?.id, restoreScroll?.key, restoreScroll?.top]);

  const handleScroll = () => {
    const el = scrollRef.current;
    if (!el) return;
    const scrollTop = Math.round(el.scrollTop);
    const maxScroll = el.scrollHeight - el.clientHeight;
    const pct = maxScroll > 0 ? Math.min(100, Math.round((el.scrollTop / maxScroll) * 100)) : 0;
    setScrollPct(pct);
    if (!programmaticScrollRef.current) {
      userScrolledRef.current = true;
      appliedRestoreKeyRef.current = `${course.id}:${activeView}:${activeModule?.id ?? 'none'}`;
      onScrollPositionChange?.(scrollTop, pct);
    }
  };

  const filteredGlossary = useMemo(() => {
    const q = glossaryQuery.trim().toLowerCase();
    if (!q) return course.glossary;
    return course.glossary.filter(
      (g) =>
        g.term.toLowerCase().includes(q) ||
        g.english_term.toLowerCase().includes(q) ||
        g.definition.toLowerCase().includes(q)
    );
  }, [course.glossary, glossaryQuery]);

  const handleMouseUp = () => {
    const sel = window.getSelection();
    const text = sel?.toString().trim() || '';
    if (text.length < 4 || text.length > 1500) {
      setSelectionBtn(null);
      return;
    }
    const range = sel?.rangeCount ? sel.getRangeAt(0) : null;
    if (!range) return;
    const rect = range.getBoundingClientRect();
    setSelectionBtn({
      text,
      x: Math.min(window.innerWidth - 150, Math.max(16, rect.left + rect.width / 2 - 58)),
      y: Math.max(66, rect.top - 44),
    });
  };

  if (activeView === 'overview') {
    return (
      <main
        ref={scrollRef}
        onScroll={handleScroll}
        className="relative min-w-0 flex-1 overflow-y-auto px-5 py-8 md:px-10"
      >
        <div
          className="mx-auto max-w-[880px] rounded-2xl border p-7 md:p-10"
          style={{
            borderColor: 'var(--border)',
            backgroundColor: 'var(--bg-sheet)',
            boxShadow: 'var(--shadow-sheet)',
          }}
        >
          {/* Editorial Cover Header */}
          <div className="mb-7 border-b pb-6" style={{ borderColor: 'var(--border)' }}>
            <div className="flex flex-wrap items-start justify-between gap-3">
              <h1
                className="font-serif text-3xl font-bold leading-tight md:text-[36px]"
                style={{ color: 'var(--ink)' }}
              >
                {course.title}
              </h1>
              <div className="relative">
                <button
                  type="button"
                  onClick={() => setInfoOpen((v) => !v)}
                  className="inline-flex h-8 w-8 items-center justify-center rounded-full border transition-colors hover:opacity-80"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-elevated)',
                    color: 'var(--ink-muted)',
                  }}
                  title="查看课程技术元信息"
                >
                  <Info className="h-4 w-4" />
                </button>
                {infoOpen && (
                  <div
                    className="absolute right-0 top-10 z-30 w-64 space-y-1.5 rounded-lg border p-3 text-xs shadow-lg"
                    style={{
                      borderColor: 'var(--border-strong)',
                      backgroundColor: 'var(--bg-sheet)',
                      color: 'var(--ink-secondary)',
                    }}
                  >
                    {course.channel && <div>频道：{course.channel}</div>}
                    <div>原片时长：{formatTime(course.duration_sec)}</div>
                    <div>参考素材：{course.frames_count} 帧画面（仅用于 AI 备课）</div>
                    {course.subtitle_source && (
                      <div className="truncate font-mono text-[11px]" style={{ color: 'var(--ink-muted)' }}>
                        字幕源：{course.subtitle_source}
                      </div>
                    )}
                  </div>
                )}
              </div>
            </div>

            <div
              className="mt-3 flex flex-wrap items-center gap-3 text-sm"
              style={{ color: 'var(--ink-muted)' }}
            >
              {course.channel && <span>{course.channel}</span>}
              <span>·</span>
              <span>共 {course.modules.length} 节互动精讲</span>
              <span>·</span>
              <span>预计通读 {Math.max(10, course.modules.reduce((a, m) => a + (m.estimated_minutes || 6), 0))} 分钟</span>
            </div>
          </div>

          {/* Interactive Course Knowledge Map (replaces squished Mermaid LR) */}
          {course.status === 'completed' && !course.knowledge_map?.groups?.length && (
            <div
              className="mb-6 flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3.5 text-sm"
              style={{
                borderColor: 'var(--accent)',
                backgroundColor: 'var(--accent-soft)',
                color: 'var(--ink)',
              }}
            >
              <div className="min-w-0 flex-1">
                <strong style={{ color: 'var(--accent)' }}>当前显示为旧版课程内容：</strong>
                <span>尚未生成新版交互式知识地图与分步动画图解。</span>
              </div>
              <button
                type="button"
                onClick={onRelectureAll}
                className="inline-flex h-8 shrink-0 items-center gap-1.5 rounded-lg px-3.5 text-xs font-medium text-white"
                style={{ backgroundColor: 'var(--accent)' }}
              >
                <Sparkles className="h-3.5 w-3.5" />
                <span>一键新版重讲全课</span>
              </button>
            </div>
          )}

          <CourseKnowledgeMap
            knowledgeMap={course.knowledge_map}
            modules={course.modules}
            onSelectModule={onSelectModule}
          />

          {course.overview_markdown ? (
            <MarkdownRenderer
              content={course.overview_markdown}
              courseId={course.id}
              dark={dark}
              enableTimestamps={false}
              onJumpToTime={onJumpToTime}
              onPreviewImage={onPreviewImage}
            />
          ) : (
            <p className="text-base leading-relaxed" style={{ color: 'var(--ink-muted)' }}>
              {course.status === 'completed'
                ? '本课程暂无导读内容，请从左侧选择一个小节开始学习。'
                : '课程流水线仍在运行中，完成后将自动汇总导读与互动知识地图。'}
            </p>
          )}

          {course.modules.length > 0 && (
            <div className="mt-9 border-t pt-6" style={{ borderColor: 'var(--border)' }}>
              <button
                type="button"
                onClick={() => onSelectModule(course.modules[0].id)}
                className="inline-flex h-10 items-center gap-2 rounded-lg px-5 text-sm font-medium text-white"
                style={{ backgroundColor: 'var(--accent)' }}
              >
                <span>开始学习第一节</span>
                <ArrowRight className="h-4 w-4" />
              </button>
            </div>
          )}
        </div>
      </main>
    );
  }

  if (activeView === 'glossary') {
    return (
      <main
        ref={scrollRef}
        onScroll={handleScroll}
        className="min-w-0 flex-1 overflow-y-auto px-5 py-8 md:px-10"
      >
        <div
          className="mx-auto max-w-[880px] rounded-2xl border p-7 md:p-10"
          style={{
            borderColor: 'var(--border)',
            backgroundColor: 'var(--bg-sheet)',
            boxShadow: 'var(--shadow-sheet)',
          }}
        >
          <div className="mb-6 flex flex-wrap items-center justify-between gap-3 border-b pb-5" style={{ borderColor: 'var(--border)' }}>
            <div>
              <h1 className="font-serif text-3xl font-bold" style={{ color: 'var(--ink)' }}>
                全局双语术语词典
              </h1>
              <p className="mt-1 text-sm" style={{ color: 'var(--ink-muted)' }}>
                汇总全部小节核心概念，共 {course.glossary.length} 条术语
              </p>
            </div>
            <div
              className="flex h-9 w-72 items-center gap-2 rounded-lg border px-3"
              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)' }}
            >
              <Search className="h-4 w-4" style={{ color: 'var(--ink-muted)' }} />
              <input
                type="text"
                value={glossaryQuery}
                onChange={(e) => setGlossaryQuery(e.target.value)}
                placeholder="检索中文或英文术语…"
                className="w-full bg-transparent text-sm outline-none"
                style={{ color: 'var(--ink)' }}
              />
            </div>
          </div>

          <div className="divide-y" style={{ borderColor: 'var(--border)' }}>
            {filteredGlossary.map((entry, idx) => (
              <div key={`${entry.term}-${idx}`} className="py-4" style={{ borderColor: 'var(--border)' }}>
                <div className="flex flex-wrap items-baseline justify-between gap-2">
                  <div className="text-[16.5px] font-semibold" style={{ color: 'var(--ink)' }}>
                    {entry.term}
                    {entry.english_term && (
                      <span className="ml-2 font-mono text-sm font-normal" style={{ color: 'var(--accent)' }}>
                        {entry.english_term}
                      </span>
                    )}
                  </div>
                  <div className="flex flex-wrap gap-1.5">
                    {entry.module_ids.map((mIdx) => {
                      const targetMod = course.modules.find((m) => m.module_index === mIdx);
                      if (!targetMod) return null;
                      return (
                        <button
                          key={mIdx}
                          type="button"
                          onClick={() => onSelectModule(targetMod.id)}
                          className="rounded-md border px-2 py-0.5 text-xs hover:opacity-80"
                          style={{
                            borderColor: 'var(--border-strong)',
                            backgroundColor: 'var(--bg-elevated)',
                            color: 'var(--ink-secondary)',
                          }}
                        >
                          第 {mIdx + 1} 节
                        </button>
                      );
                    })}
                  </div>
                </div>
                <p className="mt-1.5 text-[15.5px] leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
                  {entry.definition}
                </p>
              </div>
            ))}
            {filteredGlossary.length === 0 && (
              <p className="py-12 text-center text-sm" style={{ color: 'var(--ink-muted)' }}>
                {course.glossary.length === 0 ? '术语词典尚未生成。' : '未匹配到相关术语。'}
              </p>
            )}
          </div>
        </div>
      </main>
    );
  }

  if (!activeModule) {
    return (
      <main className="flex flex-1 items-center justify-center p-10 text-sm" style={{ color: 'var(--ink-muted)' }}>
        请从左侧导航选择学习小节。
      </main>
    );
  }

  const curPos = course.modules.findIndex((m) => m.id === activeModule.id);
  const prevMod = curPos > 0 ? course.modules[curPos - 1] : null;
  const nextMod = curPos >= 0 && curPos < course.modules.length - 1 ? course.modules[curPos + 1] : null;
  const isBusy =
    regeneratingModuleId === activeModule.id ||
    activeModule.status === 'generating' ||
    activeModule.status === 'auditing';
  const objectives = activeModule.learning_objectives || [];

  return (
    <main
      ref={scrollRef}
      onScroll={handleScroll}
      onMouseUp={handleMouseUp}
      className="relative min-w-0 flex-1 overflow-y-auto"
    >
      {/* Subtle sticky scroll progress bar */}
      <div className="sticky top-0 z-20 h-0.5 w-full" style={{ backgroundColor: 'transparent' }}>
        <div
          className="h-full transition-[width] duration-150"
          style={{ width: `${scrollPct}%`, backgroundColor: 'var(--accent)' }}
        />
      </div>

      {selectionBtn && (
        <button
          type="button"
          onMouseDown={(e) => e.preventDefault()}
          onClick={() => {
            onAskSelection(selectionBtn.text);
            setSelectionBtn(null);
            window.getSelection()?.removeAllRanges();
          }}
          style={{
            left: selectionBtn.x,
            top: selectionBtn.y,
            backgroundColor: 'var(--accent)',
          }}
          className="fixed z-50 inline-flex items-center gap-1.5 rounded-full px-3.5 py-2 text-xs font-medium text-white shadow-lg"
        >
          <MessageSquarePlus className="h-3.5 w-3.5" />
          <span>问 AI 私教</span>
        </button>
      )}

      <div className="px-5 py-7 md:px-10">
        <article
          className="mx-auto max-w-[860px] rounded-2xl border p-6 md:p-10"
          style={{
            borderColor: 'var(--border)',
            backgroundColor: 'var(--bg-sheet)',
            boxShadow: 'var(--shadow-sheet)',
          }}
        >
          {/* Editorial Module Header */}
          <header className="mb-7 border-b pb-6" style={{ borderColor: 'var(--border)' }}>
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2 text-xs">
              <div className="flex flex-wrap items-center gap-2.5" style={{ color: 'var(--ink-muted)' }}>
                <span className="font-mono font-medium">
                  第 {activeModule.module_index + 1} / {course.modules.length} 节
                </span>
                <span className="inline-flex items-center gap-1">
                  <Clock className="h-3.5 w-3.5" />
                  预计精读 {activeModule.estimated_minutes || 6} 分钟
                </span>
              </div>

              <div className="flex flex-wrap items-center gap-2">
                <button
                  type="button"
                  onClick={() => onJumpToTime(activeModule.start_sec)}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium transition-colors hover:opacity-85"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-elevated)',
                    color: 'var(--ink-secondary)',
                  }}
                  title="打开右下角悬浮小窗回看原视频本节"
                >
                  <Play className="h-3 w-3 fill-current" style={{ color: 'var(--accent)' }} />
                  <span>原片</span>
                </button>

                <button
                  type="button"
                  onClick={() => onToggleComplete(activeModule)}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium"
                  style={{
                    borderColor: activeModule.is_completed ? 'var(--ok)' : 'var(--border-strong)',
                    backgroundColor: activeModule.is_completed ? 'var(--ok-soft)' : 'var(--bg-elevated)',
                    color: activeModule.is_completed ? 'var(--ok)' : 'var(--ink-secondary)',
                  }}
                >
                  {activeModule.is_completed ? (
                    <CheckCircle2 className="h-3.5 w-3.5" />
                  ) : (
                    <Circle className="h-3.5 w-3.5" />
                  )}
                  <span>{activeModule.is_completed ? '已学完' : '标记学完'}</span>
                </button>

                <button
                  type="button"
                  disabled={isBusy}
                  onClick={() => onRegenerateModule(activeModule.id)}
                  className="inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-xs font-medium disabled:opacity-50"
                  style={{
                    borderColor: 'var(--border-strong)',
                    backgroundColor: 'var(--bg-elevated)',
                    color: 'var(--ink-secondary)',
                  }}
                >
                  <RefreshCw className={`h-3.5 w-3.5 ${isBusy ? 'animate-spin' : ''}`} />
                  <span>{isBusy ? '生成中' : '重讲本节'}</span>
                </button>
              </div>
            </div>

            <h1
              className="font-serif text-3xl font-bold leading-snug md:text-[34px]"
              style={{ color: 'var(--ink)' }}
            >
              {activeModule.title}
            </h1>

            {activeModule.tldr_hook && (
              <p
                className="mt-3 text-[17px] leading-relaxed"
                style={{ color: 'var(--ink-secondary)' }}
              >
                {activeModule.tldr_hook}
              </p>
            )}

            {/* Learning Objectives Card (Brilliant-style) */}
            {objectives.length > 0 && (
              <div
                className="mt-5 rounded-xl border p-4"
                style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-elevated)' }}
              >
                <div className="mb-2 flex items-center gap-2 text-xs font-bold" style={{ color: 'var(--accent)' }}>
                  <Target className="h-4 w-4" />
                  <span>学完本节你将掌握</span>
                </div>
                <ul className="space-y-1.5 text-[15px] leading-relaxed" style={{ color: 'var(--ink)' }}>
                  {objectives.map((obj, idx) => (
                    <li key={idx} className="flex items-start gap-2.5">
                      <span
                        className="mt-0.5 inline-flex h-5 w-5 shrink-0 items-center justify-center rounded-full font-mono text-[11px] font-bold text-white"
                        style={{ backgroundColor: 'var(--accent)' }}
                      >
                        {idx + 1}
                      </span>
                      <span>{obj}</span>
                    </li>
                  ))}
                </ul>
              </div>
            )}

            {/* Audit Badge (clean, zero timestamp noise) */}
            {activeModule.audit_status !== 'pending' && (
              <div className="mt-4">
                <button
                  type="button"
                  onClick={() => setAuditOpen((v) => !v)}
                  className="inline-flex items-center gap-1.5 rounded-md border px-2.5 py-1 text-xs font-medium"
                  style={{
                    borderColor:
                      activeModule.audit_status === 'passed'
                        ? 'var(--ok)'
                        : activeModule.audit_status === 'supplemented'
                          ? 'var(--audit)'
                          : 'var(--danger)',
                    backgroundColor:
                      activeModule.audit_status === 'passed'
                        ? 'var(--ok-soft)'
                        : activeModule.audit_status === 'supplemented'
                          ? 'var(--audit-soft)'
                          : 'var(--danger-soft)',
                    color:
                      activeModule.audit_status === 'passed'
                        ? 'var(--ok)'
                        : activeModule.audit_status === 'supplemented'
                          ? 'var(--audit)'
                          : 'var(--danger)',
                  }}
                >
                  {activeModule.audit_status === 'passed' ? (
                    <ShieldCheck className="h-3.5 w-3.5" />
                  ) : activeModule.audit_status === 'supplemented' ? (
                    <Sparkles className="h-3.5 w-3.5" />
                  ) : (
                    <AlertTriangle className="h-3.5 w-3.5" />
                  )}
                  <span>
                    {activeModule.audit_status === 'passed'
                      ? '知识核对：核心要点完整无遗漏'
                      : activeModule.audit_status === 'supplemented'
                        ? `知识核对：已补齐 ${activeModule.audit_omissions.length} 处进阶细节`
                        : '知识核对：暂未完成'}
                  </span>
                  {activeModule.audit_omissions.length > 0 &&
                    (auditOpen ? <ChevronUp className="h-3.5 w-3.5" /> : <ChevronDown className="h-3.5 w-3.5" />)}
                </button>

                {auditOpen && (
                  <div
                    className="mt-2 space-y-2 rounded-lg border p-3.5 text-xs leading-relaxed"
                    style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)' }}
                  >
                    {activeModule.audit_summary && (
                      <p className="font-medium" style={{ color: 'var(--ink)' }}>
                        {activeModule.audit_summary}
                      </p>
                    )}
                    {activeModule.audit_omissions.map((om, idx) => (
                      <div
                        key={idx}
                        className="rounded-md border p-2.5"
                        style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)' }}
                      >
                        <div className="mb-1 font-semibold" style={{ color: 'var(--audit)' }}>
                          {om.category}
                          {om.target_heading ? ` → ${om.target_heading}` : ''}
                        </div>
                        <p style={{ color: 'var(--ink-secondary)' }}>{om.description}</p>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </header>

          {/* Local Qwen3-TTS / MLX Audio Narration Player */}
          {activeModule.status === 'completed' &&
            !isBusy &&
            !(activeModule.learning_objectives && activeModule.learning_objectives.length > 0) &&
            !activeModule.lecture_markdown.includes('```tt-figure') && (
              <div
                className="mb-5 flex flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3 text-xs"
                style={{
                  borderColor: 'var(--accent)',
                  backgroundColor: 'var(--accent-soft)',
                  color: 'var(--ink)',
                }}
              >
                <span>
                  <strong style={{ color: 'var(--accent)' }}>提示：</strong>
                  本节为旧版讲义（无互动图表/分步动画，可能含转述口吻）。点击右侧即可零下载升级为新版精讲。
                </span>
                <button
                  type="button"
                  onClick={onRelectureAll}
                  className="inline-flex h-7 shrink-0 items-center gap-1.5 rounded-md px-3 font-medium text-white"
                  style={{ backgroundColor: 'var(--accent)' }}
                >
                  <Sparkles className="h-3.5 w-3.5" />
                  <span>新版重讲全课</span>
                </button>
              </div>
            )}

          {activeModule.lecture_markdown && (
            <ModuleAudioPlayer
              courseId={course.id}
              moduleId={activeModule.id}
              disabled={isBusy}
            />
          )}

          {/* Main Feynman Interactive Textbook Body */}
          {isBusy && !activeModule.lecture_markdown ? (
            <div className="flex flex-col items-center gap-3 py-20 text-sm" style={{ color: 'var(--ink-muted)' }}>
              <Loader2 className="h-7 w-7 animate-spin" style={{ color: 'var(--accent)' }} />
              <p>
                {activeModule.status === 'auditing'
                  ? '正在逐点核对知识完整性并补充细节…'
                  : '正在消化内容并编写通俗互动精讲与分步动画…'}
              </p>
            </div>
          ) : activeModule.status === 'failed' && !activeModule.lecture_markdown ? (
            <div
              className="rounded-xl border p-5 text-sm"
              style={{
                borderColor: 'var(--danger)',
                backgroundColor: 'var(--danger-soft)',
                color: 'var(--danger)',
              }}
            >
              <p className="font-semibold">本节生成失败</p>
              <p className="mt-1 text-xs">{activeModule.error_message || '未知错误'}</p>
              <button
                type="button"
                onClick={() => onRegenerateModule(activeModule.id)}
                className="mt-3 inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-xs font-medium text-white"
                style={{ backgroundColor: 'var(--danger)' }}
              >
                <RefreshCw className="h-3.5 w-3.5" />
                重新生成本节
              </button>
            </div>
          ) : (
            <MarkdownRenderer
              content={activeModule.lecture_markdown}
              courseId={course.id}
              dark={dark}
              enableTimestamps={false}
              onJumpToTime={onJumpToTime}
              onPreviewImage={onPreviewImage}
            />
          )}

          {/* Key Concepts Card Strip */}
          {activeModule.key_concepts.length > 0 && (
            <section
              className="mt-10 rounded-xl border p-5"
              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-elevated)' }}
            >
              <h2 className="mb-3 font-serif text-lg font-bold" style={{ color: 'var(--ink)' }}>
                本节概念速查卡
              </h2>
              <div className="grid gap-3 sm:grid-cols-2">
                {activeModule.key_concepts.map((c, idx) => (
                  <div
                    key={idx}
                    className="rounded-lg border p-3.5 leading-relaxed"
                    style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)' }}
                  >
                    <div className="text-[15px] font-semibold" style={{ color: 'var(--ink)' }}>
                      {c.term}
                      {c.english_term && (
                        <span className="ml-1.5 text-xs font-normal" style={{ color: 'var(--accent)' }}>
                          （{c.english_term}）
                        </span>
                      )}
                    </div>
                    <p className="mt-1 text-sm" style={{ color: 'var(--ink-secondary)' }}>
                      {c.definition}
                    </p>
                  </div>
                ))}
              </div>
            </section>
          )}

          {/* Collapsible Bilingual Original Reference Drawer */}
          <SubtitleDrawer
            segments={activeModule.segments}
            zhTranslated={activeModule.zh_translated}
            onTranslate={() => onTranslateSubtitles(activeModule.id)}
            onJumpToTime={onJumpToTime}
          />

          {/* Prev / Next Navigation */}
          <nav
            className="mt-9 flex items-center justify-between gap-4 border-t pt-6"
            style={{ borderColor: 'var(--border)' }}
          >
            {prevMod ? (
              <button
                type="button"
                onClick={() => onSelectModule(prevMod.id)}
                className="inline-flex max-w-[46%] items-center gap-2 rounded-lg border px-4 py-2.5 text-left text-sm font-medium"
                style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-elevated)', color: 'var(--ink)' }}
              >
                <ArrowLeft className="h-4 w-4 shrink-0" />
                <span className="truncate">上一节：{prevMod.title}</span>
              </button>
            ) : (
              <span />
            )}

            {nextMod ? (
              <button
                type="button"
                onClick={() => onSelectModule(nextMod.id)}
                className="inline-flex max-w-[46%] items-center gap-2 rounded-lg px-4 py-2.5 text-right text-sm font-medium text-white"
                style={{ backgroundColor: 'var(--accent)' }}
              >
                <span className="truncate">下一节：{nextMod.title}</span>
                <ArrowRight className="h-4 w-4 shrink-0" />
              </button>
            ) : (
              <span />
            )}
          </nav>
        </article>
      </div>
    </main>
  );
}
