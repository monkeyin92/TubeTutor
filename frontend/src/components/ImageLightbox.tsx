import { useEffect } from 'react';
import { Download, X } from 'lucide-react';

interface ImageLightboxProps {
  src: string | null;
  caption?: string;
  onClose: () => void;
}

export function ImageLightbox({ src, caption, onClose }: ImageLightboxProps) {
  useEffect(() => {
    if (!src) return;
    const onKey = (e: KeyboardEvent) => {
      if (e.key === 'Escape') onClose();
    };
    window.addEventListener('keydown', onKey);
    return () => window.removeEventListener('keydown', onKey);
  }, [src, onClose]);

  if (!src) return null;

  return (
    <div
      role="dialog"
      aria-modal="true"
      className="fixed inset-0 z-[100] flex items-center justify-center bg-black/80 p-4 backdrop-blur-sm"
      onClick={onClose}
    >
      <div
        className="relative flex max-h-[92vh] max-w-[92vw] flex-col items-center gap-3"
        onClick={(e) => e.stopPropagation()}
      >
        <div className="flex w-full items-center justify-between gap-4 text-white/90">
          <p className="truncate text-sm font-medium">{caption || '关键帧放大预览'}</p>
          <div className="flex items-center gap-2">
            <a
              href={src}
              download
              className="inline-flex h-8 items-center gap-1 rounded-md border border-white/25 bg-white/10 px-2.5 text-xs hover:bg-white/20"
            >
              <Download className="h-3.5 w-3.5" />
              保存图片
            </a>
            <button
              type="button"
              onClick={onClose}
              className="inline-flex h-8 w-8 items-center justify-center rounded-md border border-white/25 bg-white/10 hover:bg-white/20"
              aria-label="关闭"
            >
              <X className="h-4 w-4" />
            </button>
          </div>
        </div>
        <img
          src={src}
          alt={caption || '关键帧'}
          className="max-h-[82vh] max-w-[90vw] rounded-lg border border-white/15 object-contain shadow-2xl"
        />
      </div>
    </div>
  );
}
