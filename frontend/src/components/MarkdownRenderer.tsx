import React, { useEffect, useId, useMemo, useState } from 'react';
import DOMPurify from 'dompurify';
import ReactMarkdown from 'react-markdown';
import remarkGfm from 'remark-gfm';
import remarkMath from 'remark-math';
import rehypeHighlight from 'rehype-highlight';
import rehypeKatex from 'rehype-katex';
import mermaid from 'mermaid';
import {
  AlertTriangle,
  BookMarked,
  Check,
  Copy,
  FlaskConical,
  Lightbulb,
  Maximize2,
  Play,
  ShieldCheck,
  X,
  ZoomIn,
  ZoomOut,
} from 'lucide-react';
import { parseTimestampToSeconds } from '../utils/format';
import { InteractiveFigure } from './InteractiveFigure';

interface MarkdownRendererProps {
  content: string;
  courseId: string;
  dark?: boolean;
  compact?: boolean;
  enableTimestamps?: boolean;
  onJumpToTime: (seconds: number) => void;
  onPreviewImage: (src: string, caption: string) => void;
}

const TS_TOKEN_RE = /\[(\d{1,2}:\d{2}(?::\d{2})?)\]/g;
const LEGACY_TS_STRIP_RE =
  /\s*(?:\[\s*\d{1,2}:\d{2}(?::\d{2})?(?:\s*[–—\-~至]\s*\d{1,2}:\d{2}(?::\d{2})?)?\s*\]|\(\s*\d{1,2}:\d{2}(?::\d{2})?\s*[–—\-~至]\s*\d{1,2}:\d{2}(?::\d{2})?\s*\)|（\s*\d{1,2}:\d{2}(?::\d{2})?\s*[–—\-~至]\s*\d{1,2}:\d{2}(?::\d{2})?\s*）)/g;
const CALLOUT_HEADER_RE = /^\s*\[!(INTUITION|DEFINITION|EXAMPLE|PITFALL|AUDIT|NOTE|TIP|WARNING|IMPORTANT)\]\s*/i;

function extractPlainText(node: React.ReactNode): string {
  if (typeof node === 'string' || typeof node === 'number') return String(node);
  if (Array.isArray(node)) return node.map(extractPlainText).join('');
  if (React.isValidElement(node)) {
    const props = node.props as { children?: React.ReactNode };
    return extractPlainText(props.children);
  }
  return '';
}

function renderWithTimestamps(
  node: React.ReactNode,
  enableTimestamps: boolean,
  onJumpToTime: (seconds: number) => void,
  keyPrefix = 'ts'
): React.ReactNode {
  if (!enableTimestamps) {
    if (typeof node === 'string') {
      return node.replace(LEGACY_TS_STRIP_RE, '').replace(/\s+([。，；：！？、])/g, '$1');
    }
    if (Array.isArray(node)) {
      return node.map((child, idx) =>
        renderWithTimestamps(child, false, onJumpToTime, `${keyPrefix}-${idx}`)
      );
    }
    return node;
  }
  if (typeof node === 'string') {
    const matches = Array.from(node.matchAll(TS_TOKEN_RE));
    if (matches.length === 0) return node;
    const parts: React.ReactNode[] = [];
    let lastIndex = 0;
    matches.forEach((m, i) => {
      const idx = m.index ?? 0;
      if (idx > lastIndex) parts.push(node.slice(lastIndex, idx));
      const label = m[1];
      const sec = parseTimestampToSeconds(label);
      if (sec !== null) {
        parts.push(
          <button
            key={`${keyPrefix}-${i}-${idx}`}
            type="button"
            onClick={(e) => {
              e.stopPropagation();
              onJumpToTime(sec);
            }}
            className="timestamp-pill"
            title={`跳转播放原片 ${label}`}
          >
            <Play className="h-2.5 w-2.5 fill-current" />
            {label}
          </button>
        );
      } else {
        parts.push(m[0]);
      }
      lastIndex = idx + m[0].length;
    });
    if (lastIndex < node.length) parts.push(node.slice(lastIndex));
    return parts;
  }
  if (Array.isArray(node)) {
    return node.map((child, idx) =>
      renderWithTimestamps(child, enableTimestamps, onJumpToTime, `${keyPrefix}-${idx}`)
    );
  }
  return node;
}

function autoConvertCrowdedMermaid(code: string): string {
  const trimmed = code.trim();
  const isLR = /^(flowchart|graph)\s+LR\b/i.test(trimmed);
  if (!isLR) return trimmed;
  // Count arrows/links; if > 4 transitions, convert LR -> TD so text stays huge and crisp
  const arrows = (trimmed.match(/-->|==>|-.->|---/g) || []).length;
  if (arrows >= 4) {
    return trimmed.replace(/^(flowchart|graph)\s+LR\b/i, '$1 TD');
  }
  return trimmed;
}

function MermaidDiagram({ code, dark }: { code: string; dark: boolean }) {
  const reactId = useId().replace(/[^a-zA-Z0-9_-]/g, '');
  const [svg, setSvg] = useState<string>('');
  const [failed, setFailed] = useState<string | null>(null);
  const [zoom, setZoom] = useState(1.0);
  const [fullscreen, setFullscreen] = useState(false);

  const normalized = useMemo(() => autoConvertCrowdedMermaid(code), [code]);

  useEffect(() => {
    let cancelled = false;
    const render = async () => {
      try {
        mermaid.initialize({
          startOnLoad: false,
          theme: dark ? 'dark' : 'neutral',
          securityLevel: 'strict',
          htmlLabels: false,
          fontFamily: 'Inter, PingFang SC, Noto Sans SC, sans-serif',
          flowchart: {
            useMaxWidth: false,
            htmlLabels: false,
            nodeSpacing: 46,
            rankSpacing: 52,
          },
          themeVariables: {
            fontSize: '15px',
            fontFamily: 'Inter, PingFang SC, Noto Sans SC, sans-serif',
            textColor: dark ? '#e8e6df' : '#181a1f',
            primaryColor: dark ? '#242932' : '#f2f1ec',
            primaryTextColor: dark ? '#e8e6df' : '#181a1f',
            primaryBorderColor: dark ? '#4b5563' : '#b8b5aa',
            lineColor: dark ? '#8b95a5' : '#5c616b',
            edgeLabelBackground: dark ? '#1d2127' : '#ffffff',
          },
        });
        const uniqueId = `tt-mermaid-${reactId}-${Date.now().toString(36)}`;
        const { svg: renderedSvg } = await mermaid.render(uniqueId, normalized);
        const sanitized = DOMPurify.sanitize(renderedSvg, {
          USE_PROFILES: { svg: true, svgFilters: true },
        });
        if (!cancelled) {
          setSvg(sanitized);
          setFailed(null);
        }
      } catch (err) {
        if (!cancelled) {
          setFailed(err instanceof Error ? err.message : '图表渲染失败');
          setSvg('');
        }
      }
    };
    void render();
    return () => {
      cancelled = true;
    };
  }, [normalized, dark, reactId]);

  if (failed) {
    return (
      <div
        className="my-5 rounded-xl border p-4 text-xs"
        style={{ borderColor: 'var(--border)', backgroundColor: 'var(--code-bg)' }}
      >
        <div className="mb-1.5 font-medium" style={{ color: 'var(--ink-muted)' }}>
          示意图源码（解析降级）
        </div>
        <pre className="overflow-x-auto font-mono text-xs">{code}</pre>
      </div>
    );
  }

  const toolbar = (isModal: boolean) => (
    <div
      className="flex items-center justify-between border-b px-3.5 py-2 text-xs"
      style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)', color: 'var(--ink-muted)' }}
    >
      <span className="font-medium" style={{ color: 'var(--ink-secondary)' }}>
        结构流程图
      </span>
      <div className="flex items-center gap-1.5">
        <button
          type="button"
          onClick={() => setZoom((z) => Math.max(0.6, Number((z - 0.15).toFixed(2))))}
          className="inline-flex h-7 w-7 items-center justify-center rounded border"
          style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink)' }}
          title="缩小"
        >
          <ZoomOut className="h-3.5 w-3.5" />
        </button>
        <span className="w-11 text-center font-mono text-[11px]">{Math.round(zoom * 100)}%</span>
        <button
          type="button"
          onClick={() => setZoom((z) => Math.min(2.2, Number((z + 0.15).toFixed(2))))}
          className="inline-flex h-7 w-7 items-center justify-center rounded border"
          style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink)' }}
          title="放大"
        >
          <ZoomIn className="h-3.5 w-3.5" />
        </button>
        {isModal ? (
          <button
            type="button"
            onClick={() => setFullscreen(false)}
            className="ml-1 inline-flex h-7 w-7 items-center justify-center rounded border"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink)' }}
          >
            <X className="h-3.5 w-3.5" />
          </button>
        ) : (
          <button
            type="button"
            onClick={() => setFullscreen(true)}
            className="ml-1 inline-flex h-7 items-center gap-1 rounded border px-2"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink)' }}
          >
            <Maximize2 className="h-3 w-3" />
            全屏
          </button>
        )}
      </div>
    </div>
  );

  return (
    <>
      <div
        className="my-6 overflow-hidden rounded-xl border"
        style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)' }}
      >
        {toolbar(false)}
        <div className="overflow-auto p-5">
          <div
            style={{
              transform: `scale(${zoom})`,
              transformOrigin: 'top left',
              width: 'fit-content',
              minWidth: '100%',
              display: 'flex',
              justifyContent: 'center',
            }}
            dangerouslySetInnerHTML={{ __html: svg }}
          />
        </div>
      </div>

      {fullscreen && (
        <div
          className="fixed inset-0 z-[90] flex items-center justify-center bg-black/75 p-4 backdrop-blur-sm"
          onClick={() => setFullscreen(false)}
        >
          <div
            className="flex max-h-[90vh] w-full max-w-5xl flex-col overflow-hidden rounded-xl border shadow-2xl"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)' }}
            onClick={(e) => e.stopPropagation()}
          >
            {toolbar(true)}
            <div className="flex-1 overflow-auto p-6">
              <div
                style={{
                  transform: `scale(${Math.max(zoom, 1.15)})`,
                  transformOrigin: 'top left',
                  width: 'fit-content',
                }}
                dangerouslySetInnerHTML={{ __html: svg }}
              />
            </div>
          </div>
        </div>
      )}
    </>
  );
}

function CodeBlock({
  className,
  children,
  dark,
}: {
  className?: string;
  children?: React.ReactNode;
  dark: boolean;
}) {
  const [copied, setCopied] = useState(false);
  const langMatch = /language-([\w-]+)/.exec(className || '');
  const lang = langMatch ? langMatch[1].toLowerCase() : 'text';
  const rawCode = useMemo(() => extractPlainText(children).replace(/\n$/, ''), [children]);

  if (lang === 'tt-figure') {
    return <InteractiveFigure jsonCode={rawCode} />;
  }

  if (lang === 'mermaid') {
    return <MermaidDiagram code={rawCode} dark={dark} />;
  }

  const copy = async () => {
    try {
      await navigator.clipboard.writeText(rawCode);
      setCopied(true);
      setTimeout(() => setCopied(false), 1600);
    } catch {
      // ignore
    }
  };

  return (
    <div
      className="my-5 overflow-hidden rounded-xl border"
      style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--code-bg)' }}
    >
      <div
        className="flex items-center justify-between border-b px-3.5 py-2 text-xs"
        style={{ borderColor: 'var(--border)', backgroundColor: 'var(--code-header)' }}
      >
        <span className="font-mono font-medium" style={{ color: 'var(--ink-muted)' }}>
          {lang}
        </span>
        <button
          type="button"
          onClick={copy}
          className="inline-flex items-center gap-1 rounded px-2 py-0.5 transition-colors hover:opacity-80"
          style={{ color: copied ? 'var(--ok)' : 'var(--ink-secondary)' }}
        >
          {copied ? <Check className="h-3.5 w-3.5" /> : <Copy className="h-3.5 w-3.5" />}
          <span>{copied ? '已复制' : '复制'}</span>
        </button>
      </div>
      <pre className="overflow-x-auto p-4 font-mono text-[13.5px] leading-relaxed">
        <code className={className}>{children}</code>
      </pre>
    </div>
  );
}

const CALLOUT_STYLES: Record<
  string,
  { border: string; bg: string; labelColor: string; defaultLabel: string; Icon: typeof Lightbulb }
> = {
  INTUITION: { border: 'var(--ok)', bg: 'var(--ok-soft)', labelColor: 'var(--ok)', defaultLabel: '生活直觉', Icon: Lightbulb },
  TIP: { border: 'var(--ok)', bg: 'var(--ok-soft)', labelColor: 'var(--ok)', defaultLabel: '小提示', Icon: Lightbulb },
  DEFINITION: { border: 'var(--accent)', bg: 'var(--accent-soft)', labelColor: 'var(--accent)', defaultLabel: '核心定义', Icon: BookMarked },
  NOTE: { border: 'var(--accent)', bg: 'var(--accent-soft)', labelColor: 'var(--accent)', defaultLabel: '说明', Icon: BookMarked },
  EXAMPLE: { border: 'var(--purple)', bg: 'var(--purple-soft)', labelColor: 'var(--purple)', defaultLabel: '实例推演', Icon: FlaskConical },
  PITFALL: { border: 'var(--danger)', bg: 'var(--danger-soft)', labelColor: 'var(--danger)', defaultLabel: '易错避坑', Icon: AlertTriangle },
  WARNING: { border: 'var(--danger)', bg: 'var(--danger-soft)', labelColor: 'var(--danger)', defaultLabel: '注意', Icon: AlertTriangle },
  AUDIT: { border: 'var(--audit)', bg: 'var(--audit-soft)', labelColor: 'var(--audit)', defaultLabel: '深度补充', Icon: ShieldCheck },
  IMPORTANT: { border: 'var(--audit)', bg: 'var(--audit-soft)', labelColor: 'var(--audit)', defaultLabel: '重要', Icon: ShieldCheck },
};

export function MarkdownRenderer({
  content,
  courseId,
  dark = false,
  compact = false,
  enableTimestamps = false,
  onJumpToTime,
  onPreviewImage,
}: MarkdownRendererProps) {
  const components = useMemo(
    () => ({
      pre: ({ children }: { children?: React.ReactNode }) => {
        const child = React.Children.toArray(children)[0];
        if (React.isValidElement(child)) {
          const props = child.props as { className?: string; children?: React.ReactNode };
          return (
            <CodeBlock className={props.className} dark={dark}>
              {props.children}
            </CodeBlock>
          );
        }
        return <pre>{children}</pre>;
      },
      p: ({ children }: { children?: React.ReactNode }) => (
        <p>{renderWithTimestamps(children, enableTimestamps, onJumpToTime, 'p')}</p>
      ),
      li: ({ children }: { children?: React.ReactNode }) => (
        <li>{renderWithTimestamps(children, enableTimestamps, onJumpToTime, 'li')}</li>
      ),
      h1: ({ children }: { children?: React.ReactNode }) => (
        <h1>{renderWithTimestamps(children, enableTimestamps, onJumpToTime, 'h1')}</h1>
      ),
      h2: ({ children }: { children?: React.ReactNode }) => (
        <h2>{renderWithTimestamps(children, enableTimestamps, onJumpToTime, 'h2')}</h2>
      ),
      h3: ({ children }: { children?: React.ReactNode }) => (
        <h3>{renderWithTimestamps(children, enableTimestamps, onJumpToTime, 'h3')}</h3>
      ),
      strong: ({ children }: { children?: React.ReactNode }) => (
        <strong>{renderWithTimestamps(children, enableTimestamps, onJumpToTime, 'b')}</strong>
      ),
      td: ({ children }: { children?: React.ReactNode }) => (
        <td>{renderWithTimestamps(children, enableTimestamps, onJumpToTime, 'td')}</td>
      ),
      blockquote: ({ children }: { children?: React.ReactNode }) => {
        const plain = extractPlainText(children).trim();
        const match = CALLOUT_HEADER_RE.exec(plain);
        const isLegacyAudit = !match && plain.includes('防漏审计');
        if (match || isLegacyAudit) {
          const key = match ? match[1].toUpperCase() : 'AUDIT';
          const meta = CALLOUT_STYLES[key] || CALLOUT_STYLES.NOTE;
          const Icon = meta.Icon;
          // Extract custom title on first line if present
          const childArr = React.Children.toArray(children);
          let titleText = meta.defaultLabel;
          let restChildren = childArr;
          const firstNonEmptyIdx = childArr.findIndex((c) => React.isValidElement(c));
          if (firstNonEmptyIdx >= 0 && match) {
            const firstEl = childArr[firstNonEmptyIdx] as React.ReactElement<{ children?: React.ReactNode }>;
            const rawFirstLine = extractPlainText(firstEl.props.children);
            const stripped = rawFirstLine.replace(CALLOUT_HEADER_RE, '').trim();
            const firstParts = stripped.split('\n');
            if (firstParts[0].trim()) titleText = firstParts[0].trim();
            const remainder = firstParts.slice(1).join('\n').trim();
            restChildren = [
              ...(remainder ? [<p key="rem">{remainder}</p>] : []),
              ...childArr.slice(firstNonEmptyIdx + 1),
            ];
          }
          return (
            <div
              className="my-5 rounded-xl border-l-4 px-5 py-4"
              style={{
                borderLeftColor: meta.border,
                backgroundColor: meta.bg,
                color: 'var(--ink)',
              }}
            >
              <div
                className="mb-1.5 flex items-center gap-2 text-sm font-bold"
                style={{ color: meta.labelColor }}
              >
                <Icon className="h-4 w-4 shrink-0" />
                <span>{titleText}</span>
              </div>
              <div className="space-y-2 [&>p]:my-1.5 [&>p:last-child]:mb-0">{restChildren}</div>
            </div>
          );
        }
        return <blockquote>{children}</blockquote>;
      },
      img: ({ src, alt }: { src?: string; alt?: string }) => {
        const rawSrc = (src || '').trim();
        if (!rawSrc) return null;
        // Hide raw extracted video frames from rendered lecture prose (even on legacy V1 courses)
        if (/frame_\d+/i.test(rawSrc)) {
          return null;
        }
        // Only render controlled local backend assets (block untrusted external image URLs)
        if (!rawSrc.startsWith(`/api/courses/${courseId}/assets/`)) {
          return null;
        }
        const caption = alt || '概念示意图';
        return (
          <figure className="my-6">
            <div
              className="group relative overflow-hidden rounded-xl border"
              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-elevated)' }}
            >
              <img
                src={rawSrc}
                alt={caption}
                loading="lazy"
                onClick={() => onPreviewImage(rawSrc, caption)}
                className="mx-auto max-h-[500px] w-full cursor-zoom-in object-contain"
              />
              <button
                type="button"
                onClick={() => onPreviewImage(rawSrc, caption)}
                className="absolute right-3 top-3 inline-flex items-center gap-1 rounded-md bg-black/65 px-2.5 py-1 text-xs text-white opacity-0 transition-opacity group-hover:opacity-100"
              >
                <Maximize2 className="h-3.5 w-3.5" />
                放大
              </button>
            </div>
            <figcaption
              className="mt-2 text-center text-sm"
              style={{ color: 'var(--ink-muted)' }}
            >
              {caption}
            </figcaption>
          </figure>
        );
      },
    }),
    [courseId, dark, enableTimestamps, onJumpToTime, onPreviewImage]
  );

  return (
    <div className={`lecture-prose ${compact ? 'compact' : ''}`}>
      <ReactMarkdown
        remarkPlugins={[remarkGfm, remarkMath]}
        rehypePlugins={[[rehypeKatex, { throwOnError: false, strict: false }], rehypeHighlight]}
        components={components as never}
      >
        {content || ''}
      </ReactMarkdown>
    </div>
  );
}
