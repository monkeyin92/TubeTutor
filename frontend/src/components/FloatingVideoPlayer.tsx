import { useEffect, useRef, useState } from 'react';
import { GripHorizontal, HardDrive, Minimize2, Maximize2, X, Youtube } from 'lucide-react';
import { api } from '../api/client';
import { formatTime } from '../utils/format';

interface FloatingVideoPlayerProps {
  courseId: string;
  youtubeId: string;
  rawVideoExists: boolean;
  seekSeconds: number;
  seekNonce: number;
  visible: boolean;
  onClose: () => void;
}

export function FloatingVideoPlayer({
  courseId,
  youtubeId,
  rawVideoExists,
  seekSeconds,
  seekNonce,
  visible,
  onClose,
}: FloatingVideoPlayerProps) {
  const [source, setSource] = useState<'youtube' | 'local'>('youtube');
  const [minimized, setMinimized] = useState(false);
  const [pos, setPos] = useState<{ right: number; bottom: number }>({ right: 20, bottom: 20 });
  const dragRef = useRef<{ startX: number; startY: number; right: number; bottom: number } | null>(null);
  const localVideoRef = useRef<HTMLVideoElement | null>(null);

  useEffect(() => {
    if (!rawVideoExists && source === 'local') {
      setSource('youtube');
    }
  }, [rawVideoExists, source]);

  useEffect(() => {
    if (!visible) return;
    setMinimized(false);
    if (source === 'local' && localVideoRef.current) {
      const v = localVideoRef.current;
      const jump = () => {
        try {
          v.currentTime = seekSeconds;
          void v.play().catch(() => undefined);
        } catch {
          // ignore
        }
      };
      if (v.readyState >= 1) jump();
      else v.addEventListener('loadedmetadata', jump, { once: true });
    }
  }, [visible, seekSeconds, seekNonce, source]);

  useEffect(() => {
    const onMove = (e: MouseEvent) => {
      if (!dragRef.current) return;
      const dx = e.clientX - dragRef.current.startX;
      const dy = e.clientY - dragRef.current.startY;
      setPos({
        right: Math.max(8, Math.min(window.innerWidth - 220, dragRef.current.right - dx)),
        bottom: Math.max(8, Math.min(window.innerHeight - 60, dragRef.current.bottom - dy)),
      });
    };
    const onUp = () => {
      dragRef.current = null;
    };
    window.addEventListener('mousemove', onMove);
    window.addEventListener('mouseup', onUp);
    return () => {
      window.removeEventListener('mousemove', onMove);
      window.removeEventListener('mouseup', onUp);
    };
  }, []);

  if (!visible) return null;

  const embedUrl = `https://www.youtube.com/embed/${encodeURIComponent(youtubeId)}?start=${Math.max(0, Math.floor(seekSeconds))}&autoplay=1&rel=0&modestbranding=1`;

  return (
    <div
      className="fixed z-40 overflow-hidden rounded-lg border shadow-2xl"
      style={{
        right: pos.right,
        bottom: pos.bottom,
        width: minimized ? 260 : 400,
        maxWidth: 'calc(100vw - 24px)',
        borderColor: 'var(--border-strong)',
        backgroundColor: 'var(--bg-sheet)',
      }}
    >
      <div
        onMouseDown={(e) => {
          dragRef.current = {
            startX: e.clientX,
            startY: e.clientY,
            right: pos.right,
            bottom: pos.bottom,
          };
        }}
        className="flex cursor-move select-none items-center justify-between gap-2 border-b px-2.5 py-1.5 text-xs"
        style={{
          borderColor: 'var(--border)',
          backgroundColor: 'var(--bg-elevated)',
          color: 'var(--ink-secondary)',
        }}
      >
        <div className="flex min-w-0 items-center gap-1.5">
          <GripHorizontal className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--ink-muted)' }} />
          <span className="font-mono font-medium" style={{ color: 'var(--accent)' }}>
            {formatTime(seekSeconds)}
          </span>
          {rawVideoExists && (
            <button
              type="button"
              onMouseDown={(e) => e.stopPropagation()}
              onClick={() => setSource((s) => (s === 'youtube' ? 'local' : 'youtube'))}
              className="ml-1 inline-flex items-center gap-1 rounded border px-1.5 py-0.5 text-[11px] font-medium"
              style={{
                borderColor: 'var(--border-strong)',
                backgroundColor: 'var(--bg-sheet)',
                color: 'var(--ink)',
              }}
              title="在 YouTube 嵌入播放器与本地 raw.mp4 之间切换"
            >
              {source === 'youtube' ? (
                <>
                  <HardDrive className="h-3 w-3" />
                  切本地源
                </>
              ) : (
                <>
                  <Youtube className="h-3 w-3" />
                  切 YouTube
                </>
              )}
            </button>
          )}
        </div>
        <div className="flex items-center gap-1">
          <button
            type="button"
            onMouseDown={(e) => e.stopPropagation()}
            onClick={() => setMinimized((m) => !m)}
            className="rounded p-1 hover:opacity-75"
            title={minimized ? '展开小窗' : '最小化'}
          >
            {minimized ? <Maximize2 className="h-3.5 w-3.5" /> : <Minimize2 className="h-3.5 w-3.5" />}
          </button>
          <button
            type="button"
            onMouseDown={(e) => e.stopPropagation()}
            onClick={onClose}
            className="rounded p-1 hover:opacity-75"
            title="关闭播放器"
          >
            <X className="h-3.5 w-3.5" />
          </button>
        </div>
      </div>

      {!minimized && (
        <div className="aspect-video w-full bg-black">
          {source === 'youtube' ? (
            <iframe
              key={`${youtubeId}-${Math.floor(seekSeconds)}-${seekNonce}`}
              src={embedUrl}
              title="YouTube 精讲回看小窗"
              className="h-full w-full"
              allow="accelerometer; autoplay; clipboard-write; encrypted-media; gyroscope; picture-in-picture"
              allowFullScreen
            />
          ) : (
            <video
              ref={localVideoRef}
              key={courseId}
              src={api.videoUrl(courseId)}
              controls
              className="h-full w-full"
            />
          )}
        </div>
      )}
    </div>
  );
}
