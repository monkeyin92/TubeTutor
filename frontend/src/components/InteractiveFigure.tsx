import { useEffect, useState } from 'react';
import katex from 'katex';
import {
  ArrowDown,
  ArrowRight,
  ChevronLeft,
  ChevronRight,
  Maximize2,
  Pause,
  Play,
  Sparkles,
  X,
} from 'lucide-react';

interface StepItem {
  label?: string;
  title?: string;
  detail?: string;
  highlight?: string;
}

interface CompareCol {
  name?: string;
  badge?: string;
  accent?: string;
  points?: string[];
  example?: string;
}

interface FlowNode {
  id: string;
  title?: string;
  detail?: string;
  tag?: string;
}

interface FlowEdge {
  from: string;
  to: string;
  label?: string;
}

interface FormulaPart {
  symbol?: string;
  name?: string;
  meaning?: string;
}

interface FigureSpec {
  type: 'stepper' | 'compare' | 'flow' | 'formula-walk' | 'matrix';
  title?: string;
  subtitle?: string;
  steps?: StepItem[];
  columns?: CompareCol[];
  nodes?: FlowNode[];
  edges?: FlowEdge[];
  latex?: string;
  intuition?: string;
  parts?: FormulaPart[];
  headers?: string[];
  rows?: string[][];
}

const ACCENT_MAP: Record<string, { border: string; bg: string; badge: string }> = {
  blue: { border: 'var(--accent)', bg: 'var(--accent-soft)', badge: 'var(--accent)' },
  green: { border: 'var(--ok)', bg: 'var(--ok-soft)', badge: 'var(--ok)' },
  amber: { border: 'var(--audit)', bg: 'var(--audit-soft)', badge: 'var(--audit)' },
  purple: { border: 'var(--purple)', bg: 'var(--purple-soft)', badge: 'var(--purple)' },
};

function StepperView({ spec }: { spec: FigureSpec }) {
  const steps = spec.steps || [];
  const [active, setActive] = useState(0);
  const [playing, setPlaying] = useState(false);

  useEffect(() => {
    if (!playing || steps.length <= 1) return;
    const timer = window.setInterval(() => {
      setActive((prev) => (prev + 1) % steps.length);
    }, 3200);
    return () => window.clearInterval(timer);
  }, [playing, steps.length]);

  if (steps.length === 0) return null;
  const cur = steps[Math.min(active, steps.length - 1)];

  return (
    <div className="space-y-4">
      {/* Interactive step pills with flow connectors */}
      <div className="flex flex-wrap items-center gap-2">
        {steps.map((st, idx) => {
          const isCur = idx === active;
          const isPast = idx < active;
          return (
            <div key={idx} className="flex items-center gap-2">
              <button
                type="button"
                onClick={() => {
                  setActive(idx);
                  setPlaying(false);
                }}
                className="flex items-center gap-2 rounded-lg border px-3 py-2 text-sm font-medium transition-[border-color,background-color,color] duration-150"
                style={{
                  borderColor: isCur ? 'var(--accent)' : isPast ? 'var(--ok)' : 'var(--border-strong)',
                  backgroundColor: isCur ? 'var(--accent)' : isPast ? 'var(--ok-soft)' : 'var(--bg-canvas)',
                  color: isCur ? '#ffffff' : isPast ? 'var(--ok)' : 'var(--ink-secondary)',
                }}
              >
                <span className="font-mono text-xs opacity-85">{idx + 1}</span>
                <span>{st.label || st.title || `步骤 ${idx + 1}`}</span>
              </button>
              {idx < steps.length - 1 && (
                <ArrowRight className="h-4 w-4 shrink-0" style={{ color: 'var(--ink-muted)' }} />
              )}
            </div>
          );
        })}
      </div>

      {/* Animated Progress Bar */}
      <div className="h-1.5 w-full overflow-hidden rounded-full" style={{ backgroundColor: 'var(--border)' }}>
        <div
          className="h-full rounded-full transition-[width] duration-300"
          style={{
            width: `${((active + 1) / steps.length) * 100}%`,
            backgroundColor: 'var(--accent)',
          }}
        />
      </div>

      {/* Active Step Stage */}
      <div
        key={active}
        className="tt-step-anim rounded-xl border p-5"
        style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)' }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2.5">
            <span
              className="inline-flex h-7 w-7 items-center justify-center rounded-full font-mono text-xs font-bold text-white"
              style={{ backgroundColor: 'var(--accent)' }}
            >
              {active + 1}
            </span>
            <h4 className="font-serif text-lg font-bold" style={{ color: 'var(--ink)' }}>
              {cur.title || cur.label}
            </h4>
          </div>
          {cur.highlight && (
            <span
              className="inline-flex items-center gap-1 rounded-full px-3 py-1 text-xs font-semibold"
              style={{ backgroundColor: 'var(--audit-soft)', color: 'var(--audit)' }}
            >
              <Sparkles className="h-3 w-3" />
              {cur.highlight}
            </span>
          )}
        </div>
        <p className="mt-3 text-[16px] leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
          {cur.detail}
        </p>
      </div>

      {/* Playback Controls */}
      <div className="flex flex-wrap items-center justify-between gap-2 pt-1">
        <div className="flex items-center gap-2">
          <button
            type="button"
            onClick={() => setPlaying((p) => !p)}
            className="inline-flex h-9 items-center gap-1.5 rounded-lg px-3.5 text-sm font-medium text-white"
            style={{ backgroundColor: 'var(--accent)' }}
          >
            {playing ? <Pause className="h-4 w-4" /> : <Play className="h-4 w-4 fill-current" />}
            <span>{playing ? '暂停演示' : '自动分步演示'}</span>
          </button>
          <button
            type="button"
            onClick={() => {
              setPlaying(false);
              setActive((p) => (p - 1 + steps.length) % steps.length);
            }}
            className="inline-flex h-9 w-9 items-center justify-center rounded-lg border"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink)' }}
            title="上一步"
          >
            <ChevronLeft className="h-4 w-4" />
          </button>
          <button
            type="button"
            onClick={() => {
              setPlaying(false);
              setActive((p) => (p + 1) % steps.length);
            }}
            className="inline-flex h-9 w-9 items-center justify-center rounded-lg border"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink)' }}
            title="下一步"
          >
            <ChevronRight className="h-4 w-4" />
          </button>
        </div>
        <span className="font-mono text-xs" style={{ color: 'var(--ink-muted)' }}>
          步骤 {active + 1} / {steps.length}
        </span>
      </div>
    </div>
  );
}

function CompareView({ spec }: { spec: FigureSpec }) {
  const cols = spec.columns || [];
  if (cols.length === 0) return null;
  const gridCols = cols.length >= 3 ? 'md:grid-cols-3' : 'md:grid-cols-2';
  return (
    <div className={`grid gap-4 ${gridCols}`}>
      {cols.map((col, idx) => {
        const theme = ACCENT_MAP[col.accent || (idx === 0 ? 'blue' : idx === 1 ? 'green' : 'amber')] || ACCENT_MAP.blue;
        return (
          <div
            key={idx}
            className="flex flex-col rounded-xl border-2 p-4"
            style={{ borderColor: theme.border, backgroundColor: 'var(--bg-canvas)' }}
          >
            <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
              <h4 className="font-serif text-[17px] font-bold" style={{ color: 'var(--ink)' }}>
                {col.name}
              </h4>
              {col.badge && (
                <span
                  className="rounded-full px-2.5 py-0.5 text-xs font-semibold"
                  style={{ backgroundColor: theme.bg, color: theme.badge }}
                >
                  {col.badge}
                </span>
              )}
            </div>
            <ul className="flex-1 space-y-2 text-[15px] leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
              {(col.points || []).map((p, i) => (
                <li key={i} className="flex items-start gap-2">
                  <span
                    className="mt-2 h-1.5 w-1.5 shrink-0 rounded-full"
                    style={{ backgroundColor: theme.badge }}
                  />
                  <span>{p}</span>
                </li>
              ))}
            </ul>
            {col.example && (
              <div
                className="mt-4 rounded-lg border px-3 py-2.5 text-sm leading-relaxed"
                style={{ borderColor: 'var(--border)', backgroundColor: theme.bg, color: 'var(--ink)' }}
              >
                <strong className="mr-1">例子：</strong>
                {col.example}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function FlowView({ spec }: { spec: FigureSpec }) {
  const nodes = spec.nodes || [];
  const edges = spec.edges || [];
  if (nodes.length === 0) return null;

  return (
    <div className="space-y-2">
      {nodes.map((node, idx) => {
        const edge =
          idx < nodes.length - 1
            ? edges.find((e) => e.from === node.id && e.to === nodes[idx + 1].id)
            : null;
        return (
          <div key={node.id || idx} className="flex flex-col items-center">
            <div
              className="flex w-full max-w-[680px] items-start gap-3.5 rounded-xl border px-4 py-3.5"
              style={{
                borderColor: 'var(--border-strong)',
                backgroundColor: 'var(--bg-canvas)',
                borderLeftWidth: 4,
                borderLeftColor: 'var(--accent)',
              }}
            >
              <span
                className="mt-0.5 inline-flex h-7 w-7 shrink-0 items-center justify-center rounded-full font-mono text-xs font-bold text-white"
                style={{ backgroundColor: 'var(--accent)' }}
              >
                {idx + 1}
              </span>
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-serif text-[16.5px] font-bold" style={{ color: 'var(--ink)' }}>
                    {node.title}
                  </span>
                  {node.tag && (
                    <span
                      className="rounded px-2 py-0.5 text-xs font-medium"
                      style={{ backgroundColor: 'var(--accent-soft)', color: 'var(--accent)' }}
                    >
                      {node.tag}
                    </span>
                  )}
                </div>
                {node.detail && (
                  <p className="mt-1 text-[15px] leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
                    {node.detail}
                  </p>
                )}
              </div>
            </div>
            {idx < nodes.length - 1 && (
              <div className="flex flex-col items-center py-1">
                <ArrowDown className="h-5 w-5" style={{ color: 'var(--accent)' }} />
                {edge?.label && (
                  <span className="text-xs font-medium" style={{ color: 'var(--ink-muted)' }}>
                    {edge.label}
                  </span>
                )}
              </div>
            )}
          </div>
        );
      })}
    </div>
  );
}

function FormulaWalkView({ spec }: { spec: FigureSpec }) {
  const parts = spec.parts || [];
  const [selected, setSelected] = useState(0);
  let rendered = '';
  try {
    rendered = katex.renderToString(spec.latex || '', {
      displayMode: true,
      throwOnError: false,
      strict: false,
    });
  } catch {
    rendered = spec.latex || '';
  }

  return (
    <div className="space-y-4">
      <div
        className="overflow-x-auto rounded-xl border px-4 py-5 text-center"
        style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)' }}
        dangerouslySetInnerHTML={{ __html: rendered }}
      />
      {spec.intuition && (
        <div
          className="rounded-lg border-l-4 px-4 py-2.5 text-[15px] leading-relaxed"
          style={{
            borderColor: 'var(--ok)',
            backgroundColor: 'var(--ok-soft)',
            color: 'var(--ink)',
          }}
        >
          <strong>白话理解：</strong>
          {spec.intuition}
        </div>
      )}
      {parts.length > 0 && (
        <div className="space-y-3">
          <div className="flex flex-wrap gap-2">
            {parts.map((part, idx) => (
              <button
                key={idx}
                type="button"
                onClick={() => setSelected(idx)}
                className="rounded-lg border px-3 py-1.5 font-mono text-sm font-semibold transition-colors"
                style={{
                  borderColor: selected === idx ? 'var(--accent)' : 'var(--border-strong)',
                  backgroundColor: selected === idx ? 'var(--accent)' : 'var(--bg-canvas)',
                  color: selected === idx ? '#ffffff' : 'var(--ink)',
                }}
              >
                {part.symbol}
              </button>
            ))}
          </div>
          {parts[selected] && (
            <div
              key={selected}
              className="tt-step-anim rounded-xl border p-4"
              style={{ borderColor: 'var(--accent)', backgroundColor: 'var(--accent-soft)' }}
            >
              <div className="text-[16px] font-bold" style={{ color: 'var(--accent)' }}>
                {parts[selected].symbol} · {parts[selected].name}
              </div>
              <p className="mt-1.5 text-[15px] leading-relaxed" style={{ color: 'var(--ink)' }}>
                {parts[selected].meaning}
              </p>
            </div>
          )}
        </div>
      )}
    </div>
  );
}

function MatrixView({ spec }: { spec: FigureSpec }) {
  const headers = spec.headers || [];
  const rows = spec.rows || [];
  if (headers.length === 0) return null;
  return (
    <div className="overflow-x-auto rounded-xl border" style={{ borderColor: 'var(--border-strong)' }}>
      <table className="w-full border-collapse text-left text-[15px]" style={{ display: 'table', margin: 0 }}>
        <thead>
          <tr style={{ backgroundColor: 'var(--bg-elevated)' }}>
            {headers.map((h, i) => (
              <th
                key={i}
                className="border-b px-4 py-3 font-semibold"
                style={{ borderColor: 'var(--border)', color: 'var(--ink)' }}
              >
                {h}
              </th>
            ))}
          </tr>
        </thead>
        <tbody>
          {rows.map((row, rIdx) => (
            <tr
              key={rIdx}
              style={{ backgroundColor: rIdx % 2 === 0 ? 'var(--bg-sheet)' : 'var(--bg-canvas)' }}
            >
              {row.map((cell, cIdx) => (
                <td
                  key={cIdx}
                  className="border-b px-4 py-3 leading-relaxed"
                  style={{
                    borderColor: 'var(--border)',
                    color: cIdx === 0 ? 'var(--ink)' : 'var(--ink-secondary)',
                    fontWeight: cIdx === 0 ? 600 : 400,
                  }}
                >
                  {cell}
                </td>
              ))}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

export function InteractiveFigure({ jsonCode }: { jsonCode: string }) {
  const [expanded, setExpanded] = useState(false);

  let spec: FigureSpec | null = null;
  try {
    spec = JSON.parse(jsonCode) as FigureSpec;
  } catch {
    return null;
  }
  if (!spec || !spec.type) return null;

  const typeLabelMap: Record<string, string> = {
    stepper: '互动分步演示',
    compare: '核心对比图解',
    flow: '高清流程架构',
    'formula-walk': '公式直觉拆解',
    matrix: '多维对比矩阵',
  };

  const renderBody = () => {
    switch (spec!.type) {
      case 'stepper':
        return <StepperView spec={spec!} />;
      case 'compare':
        return <CompareView spec={spec!} />;
      case 'flow':
        return <FlowView spec={spec!} />;
      case 'formula-walk':
        return <FormulaWalkView spec={spec!} />;
      case 'matrix':
        return <MatrixView spec={spec!} />;
      default:
        return null;
    }
  };

  const body = renderBody();
  if (!body) return null;

  const card = (isModal: boolean) => (
    <div
      className={`overflow-hidden rounded-xl border ${isModal ? 'w-full max-w-4xl max-h-[88vh] overflow-y-auto shadow-2xl' : 'my-7'}`}
      style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)' }}
    >
      <div
        className="flex flex-wrap items-center justify-between gap-2 border-b px-5 py-3"
        style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)' }}
      >
        <div>
          <div className="flex items-center gap-2">
            <span
              className="rounded-md px-2 py-0.5 text-xs font-semibold"
              style={{ backgroundColor: 'var(--accent-soft)', color: 'var(--accent)' }}
            >
              {typeLabelMap[spec!.type] || '图解'}
            </span>
            <h3 className="font-serif text-[17px] font-bold" style={{ color: 'var(--ink)' }}>
              {spec!.title || '知识点可视化'}
            </h3>
          </div>
          {spec!.subtitle && (
            <p className="mt-0.5 text-xs" style={{ color: 'var(--ink-muted)' }}>
              {spec!.subtitle}
            </p>
          )}
        </div>
        {isModal ? (
          <button
            type="button"
            onClick={() => setExpanded(false)}
            className="inline-flex h-8 w-8 items-center justify-center rounded-md border"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink)' }}
            aria-label="关闭全屏"
          >
            <X className="h-4 w-4" />
          </button>
        ) : (
          <button
            type="button"
            onClick={() => setExpanded(true)}
            className="inline-flex h-8 items-center gap-1 rounded-md border px-2.5 text-xs font-medium hover:opacity-80"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink-secondary)' }}
          >
            <Maximize2 className="h-3.5 w-3.5" />
            全屏
          </button>
        )}
      </div>
      <div className="p-5">{body}</div>
    </div>
  );

  return (
    <>
      {card(false)}
      {expanded && (
        <div
          className="fixed inset-0 z-[90] flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
          onClick={() => setExpanded(false)}
        >
          <div onClick={(e) => e.stopPropagation()} className="flex w-full justify-center">
            {card(true)}
          </div>
        </div>
      )}
    </>
  );
}
