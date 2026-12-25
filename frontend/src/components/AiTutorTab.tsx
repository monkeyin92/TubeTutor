import { useEffect, useRef, useState } from 'react';
import { Image as ImageIcon, Loader2, Quote, Send, Square, Trash2, X } from 'lucide-react';
import { api, streamTutorChat } from '../api/client';
import type { TutorMessage } from '../types/course';
import { MarkdownRenderer } from './MarkdownRenderer';

interface AiTutorTabProps {
  courseId: string;
  moduleId: number;
  frameCount: number;
  dark: boolean;
  quotedText: string | null;
  onClearQuote: () => void;
  onJumpToTime: (seconds: number) => void;
  onPreviewImage: (src: string, caption: string) => void;
}

export function AiTutorTab({
  courseId,
  moduleId,
  frameCount,
  dark,
  quotedText,
  onClearQuote,
  onJumpToTime,
  onPreviewImage,
}: AiTutorTabProps) {
  const [messages, setMessages] = useState<TutorMessage[]>([]);
  const [input, setInput] = useState('');
  const [includeImages, setIncludeImages] = useState(true);
  const [streaming, setStreaming] = useState(false);
  const [streamingText, setStreamingText] = useState('');
  const [error, setError] = useState<string | null>(null);
  const abortRef = useRef<AbortController | null>(null);
  const endRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    let active = true;
    abortRef.current?.abort();
    setStreaming(false);
    setStreamingText('');
    setError(null);
    api
      .listTutorMessages(courseId, moduleId)
      .then((rows) => {
        if (active) setMessages(rows);
      })
      .catch(() => undefined);
    return () => {
      active = false;
      abortRef.current?.abort();
    };
  }, [courseId, moduleId]);

  useEffect(() => {
    endRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages.length, streamingText]);

  const handleSend = async (customPrompt?: string) => {
    const text = (customPrompt ?? input).trim();
    if (!text || streaming) return;
    setError(null);
    setInput('');
    setStreaming(true);
    setStreamingText('');

    const ac = new AbortController();
    abortRef.current = ac;
    const currentQuote = quotedText;
    onClearQuote();

    await streamTutorChat(
      courseId,
      moduleId,
      {
        message: text,
        quoted_text: currentQuote,
        include_images: includeImages && frameCount > 0,
      },
      {
        onUserMessage: (msg) => setMessages((prev) => [...prev, msg]),
        onToken: (delta) => setStreamingText((prev) => prev + delta),
        onDone: (msg) => {
          setMessages((prev) => [...prev, msg]);
          setStreamingText('');
          setStreaming(false);
        },
        onError: (errMsg) => {
          setError(errMsg);
          setStreamingText('');
          setStreaming(false);
        },
      },
      ac.signal
    ).catch((err) => {
      if ((err as Error).name !== 'AbortError') {
        setError(err instanceof Error ? err.message : '发送失败');
      }
      setStreaming(false);
      setStreamingText('');
    });
  };

  const handleClear = async () => {
    if (streaming) return;
    await api.clearTutorMessages(courseId, moduleId);
    setMessages([]);
  };

  return (
    <div className="flex h-full flex-col">
      <div
        className="flex items-center justify-between gap-2 border-b px-3.5 py-2 text-xs"
        style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)' }}
      >
        <label className="flex cursor-pointer items-center gap-1.5" style={{ color: 'var(--ink-secondary)' }}>
          <input
            type="checkbox"
            checked={includeImages}
            disabled={frameCount === 0}
            onChange={(e) => setIncludeImages(e.target.checked)}
            className="rounded accent-[#1448a8]"
          />
          <ImageIcon className="h-3.5 w-3.5" />
          <span>携带本节截图 ({frameCount})</span>
        </label>

        {messages.length > 0 && (
          <button
            type="button"
            onClick={() => void handleClear()}
            className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 hover:opacity-80"
            style={{ color: 'var(--ink-muted)' }}
          >
            <Trash2 className="h-3 w-3" />
            清空
          </button>
        )}
      </div>

      <div className="flex-1 space-y-3 overflow-y-auto p-3.5">
        {messages.length === 0 && !streaming && (
          <div className="py-6 text-center">
            <p className="text-sm font-medium" style={{ color: 'var(--ink-secondary)' }}>
              本节专属 AI 私教已就绪
            </p>
            <p className="mt-1.5 text-xs leading-relaxed" style={{ color: 'var(--ink-muted)' }}>
              会自动结合本节原始英文字幕、中文精讲稿与关键帧截图回答问题。你也可以在中栏划选任意段落一键发问。
            </p>
            <div className="mt-4 space-y-1.5 text-left">
              {[
                '用通俗类比再解释一遍本节最核心的推导',
                '这一节里主讲人提到了哪些常见踩坑点？',
                '对比本节中出现的关键参数或方案差异',
              ].map((q) => (
                <button
                  key={q}
                  type="button"
                  onClick={() => void handleSend(q)}
                  className="w-full rounded-md border px-3 py-2 text-xs transition-colors hover:opacity-85"
                  style={{
                    borderColor: 'var(--border)',
                    backgroundColor: 'var(--bg-elevated)',
                    color: 'var(--ink-secondary)',
                  }}
                >
                  {q}
                </button>
              ))}
            </div>
          </div>
        )}

        {messages.map((msg) => (
          <div
            key={msg.id}
            className={`rounded-lg border p-3 ${msg.role === 'user' ? 'ml-4' : 'mr-2'}`}
            style={{
              borderColor: msg.role === 'user' ? 'var(--accent)' : 'var(--border)',
              backgroundColor: msg.role === 'user' ? 'var(--accent-soft)' : 'var(--bg-sheet)',
            }}
          >
            {msg.quoted_text && (
              <div
                className="mb-2 line-clamp-3 rounded border-l-2 px-2 py-1 text-[11px]"
                style={{
                  borderColor: 'var(--accent)',
                  backgroundColor: 'var(--bg-sheet)',
                  color: 'var(--ink-muted)',
                }}
              >
                {msg.quoted_text}
              </div>
            )}
            {msg.role === 'user' ? (
              <p className="whitespace-pre-wrap text-[13.5px] leading-relaxed" style={{ color: 'var(--ink)' }}>
                {msg.content}
              </p>
            ) : (
              <MarkdownRenderer
                content={msg.content}
                courseId={courseId}
                dark={dark}
                compact
                enableTimestamps
                onJumpToTime={onJumpToTime}
                onPreviewImage={onPreviewImage}
              />
            )}
          </div>
        ))}

        {streaming && (
          <div
            className="mr-2 rounded-lg border p-3"
            style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)' }}
          >
            {streamingText ? (
              <MarkdownRenderer
                content={streamingText}
                courseId={courseId}
                dark={dark}
                compact
                enableTimestamps
                onJumpToTime={onJumpToTime}
                onPreviewImage={onPreviewImage}
              />
            ) : (
              <div className="flex items-center gap-2 text-xs" style={{ color: 'var(--ink-muted)' }}>
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
                <span>正在结合字幕与画面思考…</span>
              </div>
            )}
          </div>
        )}

        {error && (
          <div
            className="rounded-md border p-2.5 text-xs"
            style={{
              borderColor: 'var(--danger)',
              backgroundColor: 'var(--danger-soft)',
              color: 'var(--danger)',
            }}
          >
            {error}
          </div>
        )}

        <div ref={endRef} />
      </div>

      <div className="border-t p-3" style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)' }}>
        {quotedText && (
          <div
            className="mb-2 flex items-start justify-between gap-2 rounded-md border px-2.5 py-1.5 text-xs"
            style={{
              borderColor: 'var(--accent)',
              backgroundColor: 'var(--accent-soft)',
              color: 'var(--ink-secondary)',
            }}
          >
            <div className="flex min-w-0 items-start gap-1.5">
              <Quote className="mt-0.5 h-3 w-3 shrink-0" style={{ color: 'var(--accent)' }} />
              <span className="line-clamp-2">{quotedText}</span>
            </div>
            <button type="button" onClick={onClearQuote} className="shrink-0 opacity-70 hover:opacity-100">
              <X className="h-3.5 w-3.5" />
            </button>
          </div>
        )}

        <div className="flex items-end gap-2">
          <textarea
            rows={2}
            value={input}
            onChange={(e) => setInput(e.target.value)}
            onKeyDown={(e) => {
              if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                void handleSend();
              }
            }}
            placeholder="提问本节细节…（Enter 发送，Shift+Enter 换行）"
            className="flex-1 resize-none rounded-md border px-3 py-2 text-xs leading-relaxed outline-none focus:border-[#1448a8]"
            style={{
              borderColor: 'var(--border-strong)',
              backgroundColor: 'var(--bg-canvas)',
              color: 'var(--ink)',
            }}
          />
          {streaming ? (
            <button
              type="button"
              onClick={() => abortRef.current?.abort()}
              className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md border"
              style={{
                borderColor: 'var(--danger)',
                backgroundColor: 'var(--danger-soft)',
                color: 'var(--danger)',
              }}
              title="停止生成"
            >
              <Square className="h-3.5 w-3.5 fill-current" />
            </button>
          ) : (
            <button
              type="button"
              disabled={!input.trim()}
              onClick={() => void handleSend()}
              className="inline-flex h-9 w-9 shrink-0 items-center justify-center rounded-md text-white disabled:opacity-40"
              style={{ backgroundColor: 'var(--accent)' }}
              title="发送"
            >
              <Send className="h-3.5 w-3.5" />
            </button>
          )}
        </div>
      </div>
    </div>
  );
}
