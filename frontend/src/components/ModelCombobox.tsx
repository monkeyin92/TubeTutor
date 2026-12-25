import { useEffect, useMemo, useRef, useState } from 'react';
import { Check, ChevronDown, Search } from 'lucide-react';

export interface ComboboxOption {
  id: string;
  label?: string;
  badge?: string;
  meta?: string;
}

interface ModelComboboxProps {
  value: string;
  options: ComboboxOption[];
  placeholder?: string;
  emptyText?: string;
  onChange: (value: string) => void;
}

export function ModelCombobox({
  value,
  options,
  placeholder = '选择或输入模型 ID',
  emptyText = '未找到匹配项，可直接回车使用输入的 ID',
  onChange,
}: ModelComboboxProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const rootRef = useRef<HTMLDivElement | null>(null);
  const searchRef = useRef<HTMLInputElement | null>(null);

  useEffect(() => {
    if (!open) return;
    setQuery('');
    const t = window.setTimeout(() => searchRef.current?.focus(), 0);
    const onDown = (e: MouseEvent) => {
      if (rootRef.current && !rootRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') setOpen(false);
    };
    window.addEventListener('mousedown', onDown);
    window.addEventListener('keydown', onKey);
    return () => {
      window.clearTimeout(t);
      window.removeEventListener('mousedown', onDown);
      window.removeEventListener('keydown', onKey);
    };
  }, [open]);

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return options;
    return options.filter(
      (o) =>
        o.id.toLowerCase().includes(q) ||
        (o.label && o.label.toLowerCase().includes(q)) ||
        (o.badge && o.badge.toLowerCase().includes(q))
    );
  }, [options, query]);

  const activeOpt = options.find((o) => o.id === value);

  const selectValue = (nextVal: string) => {
    onChange(nextVal);
    setOpen(false);
  };

  return (
    <div ref={rootRef} className="relative flex-1 min-w-0">
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="flex h-9 w-full items-center justify-between gap-2 rounded-lg border px-3 text-left text-xs transition-colors"
        style={{
          borderColor: open ? 'var(--accent)' : 'var(--border-strong)',
          backgroundColor: 'var(--bg-canvas)',
          color: value ? 'var(--ink)' : 'var(--ink-muted)',
        }}
      >
        <div className="flex min-w-0 flex-1 items-center gap-2">
          <span className="truncate font-mono">{value || placeholder}</span>
          {activeOpt?.badge && (
            <span
              className="shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase"
              style={{ backgroundColor: 'var(--accent-soft)', color: 'var(--accent)' }}
            >
              {activeOpt.badge}
            </span>
          )}
        </div>
        <ChevronDown
          className={`h-3.5 w-3.5 shrink-0 transition-transform ${open ? 'rotate-180' : ''}`}
          style={{ color: 'var(--ink-muted)' }}
        />
      </button>

      {open && (
        <div
          className="absolute left-0 right-0 top-10 z-50 overflow-hidden rounded-xl border shadow-xl"
          style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)' }}
        >
          <div
            className="flex items-center gap-2 border-b px-3 py-2"
            style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)' }}
          >
            <Search className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--ink-muted)' }} />
            <input
              ref={searchRef}
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && query.trim()) {
                  e.preventDefault();
                  selectValue(query.trim());
                }
              }}
              placeholder="搜索或输入自定义 ID 后回车…"
              className="w-full bg-transparent text-xs outline-none"
              style={{ color: 'var(--ink)' }}
            />
          </div>

          <div className="max-h-64 overflow-y-auto p-1.5">
            {filtered.map((opt) => {
              const selected = opt.id === value;
              return (
                <button
                  key={opt.id}
                  type="button"
                  onClick={() => selectValue(opt.id)}
                  className="flex w-full items-center justify-between gap-2 rounded-lg px-2.5 py-2 text-left text-xs transition-colors"
                  style={{
                    backgroundColor: selected ? 'var(--accent-soft)' : 'transparent',
                    color: 'var(--ink)',
                  }}
                  onMouseEnter={(e) => {
                    if (!selected) e.currentTarget.style.backgroundColor = 'var(--bg-elevated)';
                  }}
                  onMouseLeave={(e) => {
                    if (!selected) e.currentTarget.style.backgroundColor = 'transparent';
                  }}
                >
                  <div className="min-w-0 flex-1">
                    <div className="flex items-center gap-2">
                      <span className="truncate font-mono font-medium">{opt.id}</span>
                      {opt.badge && (
                        <span
                          className="shrink-0 rounded px-1.5 py-0.5 text-[10px] font-semibold uppercase"
                          style={{ backgroundColor: 'var(--bg-elevated)', color: 'var(--accent)' }}
                        >
                          {opt.badge}
                        </span>
                      )}
                    </div>
                    {opt.label && opt.label !== opt.id && (
                      <div className="mt-0.5 truncate text-[11px]" style={{ color: 'var(--ink-muted)' }}>
                        {opt.label}
                      </div>
                    )}
                  </div>
                  {selected && (
                    <Check className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--accent)' }} />
                  )}
                </button>
              );
            })}

            {query.trim() && !options.some((o) => o.id === query.trim()) && (
              <button
                type="button"
                onClick={() => selectValue(query.trim())}
                className="mt-1 flex w-full items-center gap-2 rounded-lg border border-dashed px-2.5 py-2 text-left text-xs"
                style={{
                  borderColor: 'var(--accent)',
                  backgroundColor: 'var(--accent-soft)',
                  color: 'var(--accent)',
                }}
              >
                <span>使用自定义 ID：</span>
                <span className="font-mono font-semibold">{query.trim()}</span>
              </button>
            )}

            {filtered.length === 0 && !query.trim() && (
              <div className="px-3 py-4 text-center text-xs" style={{ color: 'var(--ink-muted)' }}>
                {emptyText}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
