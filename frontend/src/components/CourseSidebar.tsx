import { useMemo } from 'react';
import {
  AlertCircle,
  BookOpen,
  CheckCircle2,
  Circle,
  Library,
  Loader2,
  RefreshCw,
} from 'lucide-react';
import type { CourseDetail, ModuleDetail } from '../types/course';
import { formatTime } from '../utils/format';

export type ActiveView = 'overview' | 'glossary' | 'module';

interface CourseSidebarProps {
  course: CourseDetail;
  activeView: ActiveView;
  activeModuleId: number | null;
  regeneratingModuleId: number | null;
  onSelectOverview: () => void;
  onSelectGlossary: () => void;
  onSelectModule: (moduleId: number) => void;
  onToggleComplete: (mod: ModuleDetail) => void;
  onRegenerateModule: (moduleId: number) => void;
}

export function CourseSidebar({
  course,
  activeView,
  activeModuleId,
  regeneratingModuleId,
  onSelectOverview,
  onSelectGlossary,
  onSelectModule,
  onToggleComplete,
  onRegenerateModule,
}: CourseSidebarProps) {
  const learnedCount = course.modules.filter((m) => m.is_completed).length;
  const totalCount = course.modules.length;
  const learnedPct = totalCount > 0 ? Math.round((learnedCount / totalCount) * 100) : 0;

  const grouped = useMemo(() => {
    const groups: Array<{ chapterTitle: string; items: ModuleDetail[] }> = [];
    for (const mod of course.modules) {
      const ch = mod.chapter_title || '';
      const last = groups[groups.length - 1];
      if (last && last.chapterTitle === ch) {
        last.items.push(mod);
      } else {
        groups.push({ chapterTitle: ch, items: [mod] });
      }
    }
    return groups;
  }, [course.modules]);

  return (
    <aside
      className="flex h-full w-[280px] shrink-0 flex-col border-r"
      style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sidebar)' }}
    >
      <div className="border-b px-4 py-3.5" style={{ borderColor: 'var(--border)' }}>
        <div className="flex items-center justify-between text-xs" style={{ color: 'var(--ink-muted)' }}>
          <span>学习进度</span>
          <span className="font-mono font-medium" style={{ color: 'var(--ink-secondary)' }}>
            {learnedCount}/{totalCount} ({learnedPct}%)
          </span>
        </div>
        <div
          className="mt-2 h-1.5 overflow-hidden rounded-full"
          style={{ backgroundColor: 'var(--border)' }}
        >
          <div
            className="h-full transition-[width] duration-300"
            style={{ width: `${learnedPct}%`, backgroundColor: 'var(--ok)' }}
          />
        </div>
      </div>

      <div className="flex-1 overflow-y-auto p-2.5">
        <div className="space-y-1 pb-2.5">
          <button
            type="button"
            onClick={onSelectOverview}
            className="flex w-full items-center gap-2 rounded-md px-2.5 py-2 text-left text-sm font-medium transition-colors"
            style={{
              backgroundColor: activeView === 'overview' ? 'var(--accent-soft)' : 'transparent',
              color: activeView === 'overview' ? 'var(--accent)' : 'var(--ink-secondary)',
            }}
          >
            <BookOpen className="h-4 w-4 shrink-0" />
            <span>课程总览与导读</span>
          </button>

          <button
            type="button"
            onClick={onSelectGlossary}
            className="flex w-full items-center justify-between rounded-md px-2.5 py-2 text-left text-sm font-medium transition-colors"
            style={{
              backgroundColor: activeView === 'glossary' ? 'var(--accent-soft)' : 'transparent',
              color: activeView === 'glossary' ? 'var(--accent)' : 'var(--ink-secondary)',
            }}
          >
            <span className="flex items-center gap-2">
              <Library className="h-4 w-4 shrink-0" />
              <span>全局术语词典</span>
            </span>
            <span className="font-mono text-xs" style={{ color: 'var(--ink-muted)' }}>
              {course.glossary.length}
            </span>
          </button>
        </div>

        <div className="border-t pt-2.5" style={{ borderColor: 'var(--border)' }}>
          {grouped.map((grp, gIdx) => (
            <div key={`${grp.chapterTitle}-${gIdx}`} className="mb-3">
              {grp.chapterTitle && (
                <div
                  className="px-2.5 pb-1.5 pt-1 text-xs font-semibold"
                  style={{ color: 'var(--ink-muted)' }}
                >
                  {grp.chapterTitle}
                </div>
              )}
              <div className="space-y-0.5">
                {grp.items.map((mod) => {
                  const isSelected = activeView === 'module' && activeModuleId === mod.id;
                  const isBusy =
                    regeneratingModuleId === mod.id ||
                    mod.status === 'generating' ||
                    mod.status === 'auditing';
                  return (
                    <div
                      key={mod.id}
                      className="group flex items-start gap-2 rounded-md px-2 py-2 transition-colors"
                      style={{
                        backgroundColor: isSelected ? 'var(--bg-sheet)' : 'transparent',
                        boxShadow: isSelected ? 'inset 2px 0 0 var(--accent)' : 'none',
                      }}
                    >
                      <button
                        type="button"
                        onClick={() => onToggleComplete(mod)}
                        title={mod.is_completed ? '取消已完成标记' : '标记本节已学完'}
                        className="mt-0.5 shrink-0"
                      >
                        {mod.is_completed ? (
                          <CheckCircle2 className="h-4 w-4" style={{ color: 'var(--ok)' }} />
                        ) : (
                          <Circle className="h-4 w-4" style={{ color: 'var(--border-strong)' }} />
                        )}
                      </button>

                      <button
                        type="button"
                        onClick={() => onSelectModule(mod.id)}
                        className="min-w-0 flex-1 text-left"
                      >
                        <div
                          className="line-clamp-2 text-[13px] font-medium leading-snug"
                          style={{
                            color: isSelected ? 'var(--accent)' : 'var(--ink)',
                          }}
                        >
                          <span className="mr-1 font-mono text-[11px]" style={{ color: 'var(--ink-muted)' }}>
                            {String(mod.module_index + 1).padStart(2, '0')}
                          </span>
                          {mod.title}
                        </div>
                        <div
                          className="mt-1 flex items-center gap-2 text-[11.5px]"
                          style={{ color: 'var(--ink-muted)' }}
                        >
                          <span>约 {mod.estimated_minutes || 6} 分钟</span>
                          {isBusy && (
                            <span className="inline-flex items-center gap-1" style={{ color: 'var(--accent)' }}>
                              <Loader2 className="h-3 w-3 animate-spin" />
                              {mod.status === 'auditing' ? '审计' : '生成'}
                            </span>
                          )}
                          {!isBusy && mod.status === 'failed' && (
                            <span className="inline-flex items-center gap-0.5" style={{ color: 'var(--danger)' }}>
                              <AlertCircle className="h-3 w-3" />
                              失败
                            </span>
                          )}
                        </div>
                      </button>

                      <button
                        type="button"
                        disabled={isBusy}
                        onClick={(e) => {
                          e.stopPropagation();
                          onRegenerateModule(mod.id);
                        }}
                        title="重生成本节精讲"
                        className="mt-0.5 shrink-0 rounded p-1 opacity-0 transition-opacity hover:opacity-100 group-hover:opacity-70 disabled:opacity-40"
                        style={{ color: 'var(--ink-muted)' }}
                      >
                        <RefreshCw className={`h-3.5 w-3.5 ${isBusy ? 'animate-spin' : ''}`} />
                      </button>
                    </div>
                  );
                })}
              </div>
            </div>
          ))}
        </div>
      </div>
    </aside>
  );
}
