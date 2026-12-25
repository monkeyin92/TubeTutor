import { useMemo, useState } from 'react';
import { ChevronDown, ChevronUp, Languages, Loader2, Play, Search } from 'lucide-react';
import type { TranscriptSegment } from '../types/course';
import { formatTime } from '../utils/format';

interface SubtitleDrawerProps {
  segments: TranscriptSegment[];
  zhTranslated: boolean;
  onTranslate: () => Promise<void>;
  onJumpToTime: (seconds: number) => void;
}

export function SubtitleDrawer({
  segments,
  zhTranslated,
  onTranslate,
  onJumpToTime,
}: SubtitleDrawerProps) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState('');
  const [translating, setTranslating] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const hasAnyZh = zhTranslated || segments.some((s) => Boolean(s.zh));

  const filtered = useMemo(() => {
    const q = query.trim().toLowerCase();
    if (!q) return segments;
    return segments.filter(
      (s) =>
        s.text.toLowerCase().includes(q) || (s.zh && s.zh.toLowerCase().includes(q))
    );
  }, [segments, query]);

  const handleTranslate = async () => {
    setTranslating(true);
    setError(null);
    try {
      await onTranslate();
      setOpen(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : '翻译失败');
    } finally {
      setTranslating(false);
    }
  };

  return (
    <div
      className="mt-10 overflow-hidden rounded-lg border"
      style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)' }}
    >
      <div
        className="flex flex-wrap items-center justify-between gap-2 px-4 py-3"
        style={{ backgroundColor: 'var(--bg-elevated)' }}
      >
        <button
          type="button"
          onClick={() => setOpen((v) => !v)}
          className="flex items-center gap-2 text-sm font-medium"
          style={{ color: 'var(--ink)' }}
        >
          {open ? <ChevronUp className="h-4 w-4" /> : <ChevronDown className="h-4 w-4" />}
          <span>原始英文{hasAnyZh ? ' / 双语' : ''}字幕</span>
          <span className="font-mono text-xs" style={{ color: 'var(--ink-muted)' }}>
            ({segments.length} 句)
          </span>
        </button>

        {!hasAnyZh && segments.length > 0 && (
          <button
            type="button"
            disabled={translating}
            onClick={() => void handleTranslate()}
            className="inline-flex h-7 items-center gap-1.5 rounded-md border px-2.5 text-xs font-medium disabled:opacity-60"
            style={{
              borderColor: 'var(--border-strong)',
              backgroundColor: 'var(--bg-sheet)',
              color: 'var(--accent)',
            }}
          >
            {translating ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <Languages className="h-3.5 w-3.5" />
            )}
            <span>{translating ? '正在翻译…' : 'AI 翻译本节双语字幕'}</span>
          </button>
        )}
      </div>

      {error && (
        <div
          className="border-t px-4 py-2 text-xs"
          style={{ borderColor: 'var(--border)', color: 'var(--danger)' }}
        >
          {error}
        </div>
      )}

      {open && (
        <div className="border-t" style={{ borderColor: 'var(--border)' }}>
          <div className="flex items-center gap-2 border-b px-4 py-2" style={{ borderColor: 'var(--border)' }}>
            <Search className="h-3.5 w-3.5" style={{ color: 'var(--ink-muted)' }} />
            <input
              type="text"
              value={query}
              onChange={(e) => setQuery(e.target.value)}
              placeholder="搜索原话关键词…"
              className="w-full bg-transparent text-xs outline-none"
              style={{ color: 'var(--ink)' }}
            />
          </div>

          <div className="max-h-96 divide-y overflow-y-auto" style={{ borderColor: 'var(--border)' }}>
            {filtered.map((seg, idx) => (
              <div
                key={`${seg.start}-${idx}`}
                className="flex items-start gap-3 px-4 py-2.5 text-xs leading-relaxed"
                style={{ borderColor: 'var(--border)' }}
              >
                <button
                  type="button"
                  onClick={() => onJumpToTime(seg.start)}
                  className="timestamp-pill mt-0.5 shrink-0"
                >
                  <Play className="h-2.5 w-2.5 fill-current" />
                  {formatTime(seg.start)}
                </button>
                <div className="min-w-0 flex-1 space-y-1">
                  <p style={{ color: 'var(--ink)' }}>{seg.text}</p>
                  {seg.zh && <p style={{ color: 'var(--ink-muted)' }}>{seg.zh}</p>}
                </div>
              </div>
            ))}
            {filtered.length === 0 && (
              <div className="px-4 py-6 text-center text-xs" style={{ color: 'var(--ink-muted)' }}>
                未找到匹配的字幕句
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}
