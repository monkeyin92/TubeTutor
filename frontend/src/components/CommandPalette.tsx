import { useEffect, useMemo, useState } from 'react';
import { BookOpen, Library, Search, Settings } from 'lucide-react';
import { useNavigate } from 'react-router-dom';
import type { CourseDetail } from '../types/course';

interface CommandPaletteProps {
  open: boolean;
  course: CourseDetail;
  onClose: () => void;
  onSelectOverview: () => void;
  onSelectGlossary: () => void;
  onSelectModule: (moduleId: number) => void;
}

export function CommandPalette({
  open,
  course,
  onClose,
  onSelectOverview,
  onSelectGlossary,
  onSelectModule,
}: CommandPaletteProps) {
  const [query, setQuery] = useState('');
  const navigate = useNavigate();

  useEffect(() => {
    if (open) setQuery('');
  }, [open]);

  useEffect(() => {
    if (!open) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [open, onClose]);

  const items = useMemo(() => {
    const all: Array<{ id: string; title: string; subtitle: string; icon: 'overview' | 'glossary' | 'module' | 'settings'; action: () => void }> = [
      {
        id: 'overview',
        title: '课程总览与知识地图',
        subtitle: course.title,
        icon: 'overview',
        action: () => {
          onSelectOverview();
          onClose();
        },
      },
      {
        id: 'glossary',
        title: '全局双语术语词典',
        subtitle: `${course.glossary.length} 条术语`,
        icon: 'glossary',
        action: () => {
          onSelectGlossary();
          onClose();
        },
      },
      {
        id: 'settings',
        title: '模型与设置中心',
        subtitle: '本地 CLI / Qwen3-TTS / 第三方 API',
        icon: 'settings',
        action: () => {
          navigate('/settings');
          onClose();
        },
      },
      ...course.modules.map((m) => ({
        id: `mod-${m.id}`,
        title: `${String(m.module_index + 1).padStart(2, '0')} · ${m.title}`,
        subtitle: m.chapter_title || '课程小节',
        icon: 'module' as const,
        action: () => {
          onSelectModule(m.id);
          onClose();
        },
      })),
    ];
    const q = query.trim().toLowerCase();
    if (!q) return all;
    return all.filter(
      (i) => i.title.toLowerCase().includes(q) || i.subtitle.toLowerCase().includes(q)
    );
  }, [course, query, onSelectOverview, onSelectGlossary, onSelectModule, onClose, navigate]);

  if (!open) return null;

  return (
    <div
      className="fixed inset-0 z-[100] flex items-start justify-center bg-black/50 p-4 pt-[12vh] backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="w-full max-w-xl overflow-hidden rounded-xl border shadow-2xl"
        style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)' }}
        onClick={(e) => e.stopPropagation()}
      >
        <div
          className="flex items-center gap-3 border-b px-4 py-3"
          style={{ borderColor: 'var(--border)' }}
        >
          <Search className="h-4 w-4" style={{ color: 'var(--ink-muted)' }} />
          <input
            autoFocus
            type="text"
            value={query}
            onChange={(e) => setQuery(e.target.value)}
            placeholder="快速跳转小节、术语词典或设置中心…"
            className="w-full bg-transparent text-sm outline-none"
            style={{ color: 'var(--ink)' }}
          />
          <kbd
            className="rounded border px-1.5 py-0.5 font-mono text-[10px]"
            style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-muted)' }}
          >
            ESC
          </kbd>
        </div>

        <div className="max-h-80 overflow-y-auto p-2">
          {items.map((item) => (
            <button
              key={item.id}
              type="button"
              onClick={item.action}
              className="flex w-full items-center gap-3 rounded-lg px-3 py-2.5 text-left transition-colors hover:opacity-85"
              style={{ color: 'var(--ink)' }}
              onMouseEnter={(e) => (e.currentTarget.style.backgroundColor = 'var(--bg-elevated)')}
              onMouseLeave={(e) => (e.currentTarget.style.backgroundColor = 'transparent')}
            >
              {item.icon === 'glossary' ? (
                <Library className="h-4 w-4 shrink-0" style={{ color: 'var(--accent)' }} />
              ) : item.icon === 'settings' ? (
                <Settings className="h-4 w-4 shrink-0" style={{ color: 'var(--accent)' }} />
              ) : (
                <BookOpen className="h-4 w-4 shrink-0" style={{ color: 'var(--accent)' }} />
              )}
              <div className="min-w-0 flex-1">
                <div className="truncate text-sm font-medium">{item.title}</div>
                <div className="truncate text-xs" style={{ color: 'var(--ink-muted)' }}>
                  {item.subtitle}
                </div>
              </div>
            </button>
          ))}
          {items.length === 0 && (
            <p className="py-8 text-center text-xs" style={{ color: 'var(--ink-muted)' }}>
              没有匹配结果
            </p>
          )}
        </div>
      </div>
    </div>
  );
}
