import { useEffect, useState } from 'react';
import {
  Bug,
  CheckCircle2,
  Code2,
  Compass,
  Eye,
  EyeOff,
  Lightbulb,
  Loader2,
  Maximize2,
  Play,
  RotateCcw,
  Send,
  Sparkles,
  Terminal,
  X,
  XCircle,
} from 'lucide-react';
import { api } from '../api/client';
import type {
  ModuleDetail,
  PracticeLab,
  PracticeRunResult,
  PracticeSubmission,
} from '../types/course';

interface PracticeLabTabProps {
  courseId: string;
  module: ModuleDetail;
  onModuleUpdated: (mod: ModuleDetail) => void;
}

const MODE_META: Record<
  PracticeLab['mode'],
  { short: string; label: string; badge: string; Icon: typeof Code2 }
> = {
  fill_core: { short: '① 填核心空', label: 'AI 搭舞台 · 手写核心 20–50 行', badge: 'var(--accent)', Icon: Code2 },
  bug_hunt: { short: '② Bug 狩猎', label: '暗埋 2 个生产 Bug · 破坏性改造', badge: 'var(--danger)', Icon: Bug },
  arch_critique: { short: '③ 反推挑刺', label: '先合上代码构思 · 架构权衡追问', badge: 'var(--purple)', Icon: Compass },
};

export function PracticeLabTab({ courseId, module, onModuleUpdated }: PracticeLabTabProps) {
  const labs = module.practice_labs || [];
  const [activeIdx, setActiveIdx] = useState(0);
  const [codes, setCodes] = useState<Record<number, string>>({});
  const [notes, setNotes] = useState<Record<number, string>>({});
  const [submissions, setSubmissions] = useState<Record<number, PracticeSubmission>>({});
  const [runResults, setRunResults] = useState<Record<number, PracticeRunResult>>({});
  const [showHints, setShowHints] = useState<Record<number, boolean>>({});
  const [showSolution, setShowSolution] = useState<Record<number, boolean>>({});
  const [showTests, setShowTests] = useState<Record<number, boolean>>({});
  const [archRevealed, setArchRevealed] = useState<Record<number, boolean>>({});
  const [fullscreen, setFullscreen] = useState(false);

  const [generating, setGenerating] = useState(false);
  const [running, setRunning] = useState(false);
  const [submitting, setSubmitting] = useState(false);
  const [error, setError] = useState<string | null>(null);

  useEffect(() => {
    let active = true;
    setActiveIdx(0);
    setCodes({});
    setNotes({});
    setSubmissions({});
    setRunResults({});
    setShowHints({});
    setShowSolution({});
    setArchRevealed({});
    setError(null);
    api
      .listPracticeSubmissions(courseId, module.id)
      .then((rows) => {
        if (!active) return;
        const subMap: Record<number, PracticeSubmission> = {};
        const codeMap: Record<number, string> = {};
        const noteMap: Record<number, string> = {};
        for (const r of rows) {
          subMap[r.lab_index] = r;
          if (r.user_code) codeMap[r.lab_index] = r.user_code;
          if (r.user_notes) noteMap[r.lab_index] = r.user_notes;
          if (r.mode === 'arch_critique') {
            setArchRevealed((prev) => ({ ...prev, [r.lab_index]: true }));
          }
        }
        setSubmissions(subMap);
        setCodes(codeMap);
        setNotes(noteMap);
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [courseId, module.id]);

  const handleGenerateLabs = async () => {
    setGenerating(true);
    setError(null);
    try {
      const updated = await api.generatePracticeLabs(courseId, module.id);
      onModuleUpdated(updated);
    } catch (err) {
      setError(err instanceof Error ? err.message : '生成实战练手题失败');
    } finally {
      setGenerating(false);
    }
  };

  if (labs.length === 0) {
    return (
      <div className="flex h-full flex-col items-center justify-center p-6 text-center">
        <div
          className="mb-3 flex h-12 w-12 items-center justify-center rounded-xl"
          style={{ backgroundColor: 'var(--accent-soft)', color: 'var(--accent)' }}
        >
          <Code2 className="h-6 w-6" />
        </div>
        <h3 className="text-sm font-semibold" style={{ color: 'var(--ink)' }}>
          三种高密度「思考阻力」实战练手
        </h3>
        <p className="mt-2 max-w-xs text-xs leading-relaxed" style={{ color: 'var(--ink-muted)' }}>
          AI 包揽样板与测试集，把最值钱的核心 20–50 行留给你：① 填核心空 ② 隐蔽 Bug 狩猎 ③ 反推设计与挑刺。
        </p>
        {error && (
          <p className="mt-3 text-xs" style={{ color: 'var(--danger)' }}>
            {error}
          </p>
        )}
        <button
          type="button"
          disabled={generating}
          onClick={() => void handleGenerateLabs()}
          className="mt-4 inline-flex h-9 items-center gap-1.5 rounded-lg px-4 text-xs font-medium text-white disabled:opacity-60"
          style={{ backgroundColor: 'var(--accent)' }}
        >
          {generating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Sparkles className="h-3.5 w-3.5" />}
          <span>{generating ? '正在搭建练手舞台…' : '一键生成本节 3 种练手题'}</span>
        </button>
      </div>
    );
  }

  const lab = labs[Math.min(activeIdx, labs.length - 1)];
  const meta = MODE_META[lab.mode] || MODE_META.fill_core;
  const codeValue = codes[activeIdx] ?? lab.scaffold_code;
  const noteValue = notes[activeIdx] ?? '';
  const runRes = runResults[activeIdx];
  const sub = submissions[activeIdx];
  const isArchLocked = lab.mode === 'arch_critique' && !archRevealed[activeIdx];

  const handleKeyDownTab = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key !== 'Tab') return;
    e.preventDefault();
    const el = e.currentTarget;
    const start = el.selectionStart;
    const end = el.selectionEnd;
    const next = codeValue.substring(0, start) + '    ' + codeValue.substring(end);
    setCodes((prev) => ({ ...prev, [activeIdx]: next }));
    window.requestAnimationFrame(() => {
      el.selectionStart = el.selectionEnd = start + 4;
    });
  };

  const handleRun = async () => {
    setRunning(true);
    setError(null);
    try {
      const res = await api.runPracticeTests(courseId, module.id, activeIdx, codeValue);
      setRunResults((prev) => ({ ...prev, [activeIdx]: res }));
    } catch (err) {
      setError(err instanceof Error ? err.message : '运行测试失败');
    } finally {
      setRunning(false);
    }
  };

  const handleSubmit = async () => {
    setSubmitting(true);
    setError(null);
    try {
      const res = await api.submitPractice(courseId, module.id, activeIdx, {
        code: lab.mode === 'arch_critique' ? lab.scaffold_code : codeValue,
        notes: noteValue,
        mode: lab.mode,
      });
      setSubmissions((prev) => ({ ...prev, [activeIdx]: res }));
    } catch (err) {
      setError(err instanceof Error ? err.message : '提交评审失败');
    } finally {
      setSubmitting(false);
    }
  };

  const renderLabBody = (isWide: boolean) => (
    <div className={isWide ? 'grid h-full min-h-0 gap-4 lg:grid-cols-2' : 'space-y-3'}>
      {/* Left / Top: Scenario, Constraints & Code Editor */}
      <div className={`space-y-3 ${isWide ? 'flex min-h-0 flex-col overflow-y-auto pr-1' : ''}`}>
        <div
          className="rounded-lg border p-3 text-xs leading-relaxed"
          style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)' }}
        >
          <div className="mb-1 flex flex-wrap items-center justify-between gap-2">
            <span className="font-semibold" style={{ color: meta.badge }}>
              {meta.label}
            </span>
            <span className="font-mono text-[10px] uppercase" style={{ color: 'var(--ink-muted)' }}>
              {lab.language}
            </span>
          </div>
          <h4 className="text-[13.5px] font-bold" style={{ color: 'var(--ink)' }}>
            {lab.title}
          </h4>
          {lab.scenario && (
            <p className="mt-1.5" style={{ color: 'var(--ink-secondary)' }}>
              {lab.scenario}
            </p>
          )}
          {lab.why_hand_code && (
            <div
              className="mt-2 rounded border-l-2 px-2.5 py-1.5 text-[11.5px]"
              style={{
                borderColor: 'var(--audit)',
                backgroundColor: 'var(--audit-soft)',
                color: 'var(--ink)',
              }}
            >
              <strong>为何亲手碰它：</strong>
              {lab.why_hand_code}
            </div>
          )}
        </div>

        {/* Mode 3 Stage 1: Locked reflection before viewing code */}
        {isArchLocked ? (
          <div
            className="rounded-lg border-2 border-dashed p-4 text-xs leading-relaxed"
            style={{ borderColor: 'var(--purple)', backgroundColor: 'var(--purple-soft)' }}
          >
            <div className="mb-1.5 flex items-center gap-1.5 font-semibold" style={{ color: 'var(--purple)' }}>
              <EyeOff className="h-4 w-4" />
              <span>先合上实现，独立反推设计</span>
            </div>
            <p style={{ color: 'var(--ink)' }}>{lab.design_prompt || '请先梳理数据流、模块边界与异常回滚策略。'}</p>
            <textarea
              rows={5}
              value={noteValue}
              onChange={(e) => setNotes((prev) => ({ ...prev, [activeIdx]: e.target.value }))}
              placeholder="写下你的初步设计思路：数据如何流动？哪些边界容易崩？"
              className="mt-3 w-full resize-y rounded-md border p-2.5 text-xs outline-none"
              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink)' }}
            />
            <button
              type="button"
              onClick={() => setArchRevealed((prev) => ({ ...prev, [activeIdx]: true }))}
              className="mt-3 inline-flex h-8 items-center gap-1.5 rounded-md px-3.5 text-xs font-medium text-white"
              style={{ backgroundColor: 'var(--purple)' }}
            >
              <Eye className="h-3.5 w-3.5" />
              <span>我已构思完，展开实现代码并开始挑刺</span>
            </button>
          </div>
        ) : (
          <div className={`overflow-hidden rounded-lg border ${isWide ? 'flex flex-1 flex-col min-h-[300px]' : ''}`} style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--code-bg)' }}>
            <div
              className="flex items-center justify-between border-b px-3 py-1.5 text-[11px]"
              style={{ borderColor: 'var(--border)', backgroundColor: 'var(--code-header)' }}
            >
              <span className="font-mono font-medium" style={{ color: 'var(--ink-secondary)' }}>
                {lab.mode === 'bug_hunt'
                  ? '暗埋 2 个真实生产 Bug（已隐藏位置）'
                  : lab.mode === 'arch_critique'
                    ? '参考工程实现（只读挑刺）'
                    : '核心代码编辑区（Tab 缩进 4 格）'}
              </span>
              {lab.mode !== 'arch_critique' && (
                <button
                  type="button"
                  onClick={() => setCodes((prev) => ({ ...prev, [activeIdx]: lab.scaffold_code }))}
                  className="inline-flex items-center gap-1 hover:opacity-80"
                  style={{ color: 'var(--ink-muted)' }}
                >
                  <RotateCcw className="h-3 w-3" />
                  重置
                </button>
              )}
            </div>
            <textarea
              readOnly={lab.mode === 'arch_critique'}
              autoComplete="off"
              autoCorrect="off"
              autoCapitalize="off"
              spellCheck={false}
              value={codeValue}
              onChange={(e) => setCodes((prev) => ({ ...prev, [activeIdx]: e.target.value }))}
              onKeyDown={handleKeyDownTab}
              rows={isWide ? 18 : 15}
              wrap="off"
              className={`w-full resize-none overflow-x-auto whitespace-pre bg-transparent p-3 font-mono text-[12px] leading-[1.6] outline-none ${isWide ? 'flex-1' : ''}`}
              style={{ color: 'var(--ink)' }}
            />
          </div>
        )}

        {lab.test_code && (
          <div>
            <button
              type="button"
              onClick={() => setShowTests((prev) => ({ ...prev, [activeIdx]: !prev[activeIdx] }))}
              className="text-[11.5px] font-medium hover:underline"
              style={{ color: 'var(--accent)' }}
            >
              {showTests[activeIdx] ? '收起单元测试集' : '查看 AI 准备好的单元测试集'}
            </button>
            {showTests[activeIdx] && (
              <pre
                className="mt-1.5 max-h-48 overflow-auto rounded-lg border p-2.5 font-mono text-[11.5px]"
                style={{ borderColor: 'var(--border)', backgroundColor: 'var(--code-bg)', color: 'var(--ink-secondary)' }}
              >
                {lab.test_code}
              </pre>
            )}
          </div>
        )}
      </div>

      {/* Right / Bottom: Actions, Twist Challenge, Critique Questions, Console & AI Review */}
      <div className={`space-y-3 ${isWide ? 'overflow-y-auto pl-1' : ''}`}>
        {lab.mode === 'bug_hunt' && lab.twist_challenge && (
          <div
            className="rounded-lg border px-3 py-2.5 text-xs leading-relaxed"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-elevated)', color: 'var(--ink-secondary)' }}
          >
            <strong style={{ color: 'var(--ink)' }}>破坏性改造挑战：</strong>
            {lab.twist_challenge}
          </div>
        )}

        {lab.mode === 'arch_critique' && !isArchLocked && lab.critique_questions.length > 0 && (
          <div className="space-y-1.5">
            <div className="text-[11.5px] font-semibold" style={{ color: 'var(--ink-muted)' }}>
              点击尖锐问题直接填入挑刺框：
            </div>
            {lab.critique_questions.map((q, i) => (
              <button
                key={i}
                type="button"
                onClick={() =>
                  setNotes((prev) => ({
                    ...prev,
                    [activeIdx]: prev[activeIdx] ? `${prev[activeIdx]}\n- ${q}：` : `- ${q}：`,
                  }))
                }
                className="block w-full rounded-md border px-2.5 py-2 text-left text-xs transition-colors hover:opacity-85"
                style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink-secondary)' }}
              >
                {q}
              </button>
            ))}
          </div>
        )}

        {!isArchLocked && (
          <textarea
            rows={lab.mode === 'arch_critique' ? 5 : 2}
            value={noteValue}
            onChange={(e) => setNotes((prev) => ({ ...prev, [activeIdx]: e.target.value }))}
            placeholder={
              lab.mode === 'bug_hunt'
                ? '写下你定位到的 Bug 原因与修复思路（或改造方案）…'
                : lab.mode === 'arch_critique'
                  ? '写下你对数据流、设计权衡与并发瓶颈的挑刺或追问…'
                  : '可选：记录卡壳点，AI 导师将重点帮你拆解盲区…'
            }
            className="w-full resize-y rounded-lg border p-2.5 text-xs leading-relaxed outline-none"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink)' }}
          />
        )}

        {!isArchLocked && (
          <div className="flex flex-wrap items-center gap-2">
            {lab.mode !== 'arch_critique' && lab.test_code && (
              <button
                type="button"
                disabled={running}
                onClick={() => void handleRun()}
                className="inline-flex h-8 items-center gap-1.5 rounded-md border px-3 text-xs font-medium disabled:opacity-50"
                style={{
                  borderColor: 'var(--ok)',
                  backgroundColor: 'var(--ok-soft)',
                  color: 'var(--ok)',
                }}
              >
                {running ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Play className="h-3.5 w-3.5 fill-current" />}
                <span>{running ? '运行中…' : '运行测试'}</span>
              </button>
            )}
            <button
              type="button"
              disabled={submitting}
              onClick={() => void handleSubmit()}
              className="inline-flex h-8 items-center gap-1.5 rounded-md px-3 text-xs font-medium text-white disabled:opacity-50"
              style={{ backgroundColor: 'var(--accent)' }}
            >
              {submitting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Send className="h-3.5 w-3.5" />}
              <span>
                {submitting
                  ? '评审中…'
                  : lab.mode === 'arch_critique'
                    ? '提交挑刺与追问'
                    : '提交并由 AI 查盲区'}
              </span>
            </button>
          </div>
        )}

        {error && (
          <div className="rounded-md border p-2.5 text-xs" style={{ borderColor: 'var(--danger)', backgroundColor: 'var(--danger-soft)', color: 'var(--danger)' }}>
            {error}
          </div>
        )}

        {/* Test Console Output */}
        {runRes && (
          <div
            className="rounded-lg border p-3 font-mono text-[11.5px]"
            style={{
              borderColor: runRes.passed ? 'var(--ok)' : 'var(--danger)',
              backgroundColor: 'var(--code-bg)',
            }}
          >
            <div
              className="mb-1 flex items-center gap-1.5 font-sans text-xs font-semibold"
              style={{ color: runRes.passed ? 'var(--ok)' : 'var(--danger)' }}
            >
              <Terminal className="h-3.5 w-3.5" />
              <span>{runRes.message}</span>
            </div>
            {runRes.stdout && <pre className="whitespace-pre-wrap" style={{ color: 'var(--ink)' }}>{runRes.stdout}</pre>}
            {runRes.stderr && <pre className="mt-1 whitespace-pre-wrap" style={{ color: 'var(--danger)' }}>{runRes.stderr}</pre>}
          </div>
        )}

        {/* Persisted AI Mentor Review */}
        {sub && (
          <div
            className="rounded-lg border p-3 text-xs leading-relaxed"
            style={{
              borderColor: sub.passed ? 'var(--ok)' : 'var(--audit)',
              backgroundColor: sub.passed ? 'var(--ok-soft)' : 'var(--audit-soft)',
              color: 'var(--ink)',
            }}
          >
            <div className="mb-1.5 flex items-center justify-between font-semibold">
              <span className="flex items-center gap-1">
                {sub.passed ? (
                  <CheckCircle2 className="h-3.5 w-3.5" style={{ color: 'var(--ok)' }} />
                ) : (
                  <XCircle className="h-3.5 w-3.5" style={{ color: 'var(--audit)' }} />
                )}
                导师盲区点评
              </span>
              {sub.score !== null && sub.score !== undefined && (
                <span className="font-mono">{sub.score} 分</span>
              )}
            </div>
            <p className="whitespace-pre-wrap">{sub.ai_feedback}</p>
          </div>
        )}

        {/* Progressive Hints & Reveal Solution/Bugs */}
        <div className="flex flex-wrap gap-3 pt-1 text-[11.5px]">
          {lab.hints.length > 0 && (
            <button
              type="button"
              onClick={() => setShowHints((p) => ({ ...p, [activeIdx]: !p[activeIdx] }))}
              className="inline-flex items-center gap-1 font-medium hover:underline"
              style={{ color: 'var(--audit)' }}
            >
              <Lightbulb className="h-3.5 w-3.5" />
              <span>{showHints[activeIdx] ? '隐藏提示' : '查看提示'}</span>
            </button>
          )}
          {(lab.solution_code || lab.hidden_bugs.length > 0) && (
            <button
              type="button"
              onClick={() => setShowSolution((p) => ({ ...p, [activeIdx]: !p[activeIdx] }))}
              className="inline-flex items-center gap-1 font-medium hover:underline"
              style={{ color: 'var(--ink-muted)' }}
            >
              <Eye className="h-3.5 w-3.5" />
              <span>
                {showSolution[activeIdx]
                  ? '收起答案'
                  : lab.mode === 'bug_hunt'
                    ? '揭晓暗埋 Bug 与修复'
                    : '查看参考答案'}
              </span>
            </button>
          )}
        </div>

        {showHints[activeIdx] && lab.hints.length > 0 && (
          <ul className="space-y-1 rounded-lg border p-3 text-xs" style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)', color: 'var(--ink-secondary)' }}>
            {lab.hints.map((h, i) => (
              <li key={i}>• {h}</li>
            ))}
          </ul>
        )}

        {showSolution[activeIdx] && (
          <div className="space-y-2 rounded-lg border p-3 text-xs" style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)' }}>
            {lab.hidden_bugs.map((b, i) => (
              <div key={i} className="space-y-0.5 leading-relaxed" style={{ color: 'var(--ink)' }}>
                <div className="font-semibold" style={{ color: 'var(--danger)' }}>
                  Bug {i + 1}：{b.symptom}
                </div>
                <div style={{ color: 'var(--ink-secondary)' }}>根因：{b.root_cause}</div>
                <div style={{ color: 'var(--ok)' }}>修复：{b.fix_explanation}</div>
              </div>
            ))}
            {lab.solution_code && (
              <pre
                className="max-h-60 overflow-auto rounded-md border p-2.5 font-mono text-[11.5px]"
                style={{ borderColor: 'var(--border)', backgroundColor: 'var(--code-bg)', color: 'var(--ink)' }}
              >
                {lab.solution_code}
              </pre>
            )}
          </div>
        )}
      </div>
    </div>
  );

  return (
    <div className="flex h-full flex-col">
      {/* Mode Switcher Bar */}
      <div
        className="flex flex-wrap items-center justify-between gap-1.5 border-b px-3 py-2"
        style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)' }}
      >
        <div className="flex flex-wrap gap-1">
          {labs.map((item, idx) => {
            const m = MODE_META[item.mode] || MODE_META.fill_core;
            const selected = idx === activeIdx;
            return (
              <button
                key={idx}
                type="button"
                onClick={() => setActiveIdx(idx)}
                className="rounded-md border px-2 py-1 text-[11px] font-medium transition-colors"
                style={{
                  borderColor: selected ? 'var(--accent)' : 'var(--border)',
                  backgroundColor: selected ? 'var(--accent)' : 'var(--bg-sheet)',
                  color: selected ? '#fff' : 'var(--ink-secondary)',
                }}
              >
                {m.short}
              </button>
            );
          })}
        </div>
        <button
          type="button"
          onClick={() => setFullscreen(true)}
          className="inline-flex h-6 items-center gap-1 rounded border px-2 text-[11px]"
          style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink-secondary)' }}
          title="展开宽屏编码台"
        >
          <Maximize2 className="h-3 w-3" />
          宽屏
        </button>
      </div>

      <div className="min-h-0 flex-1 overflow-y-auto p-3.5">{renderLabBody(false)}</div>

      {/* Fullscreen Spacious Coding Modal */}
      {fullscreen && (
        <div
          className="fixed inset-0 z-[95] flex items-center justify-center bg-black/70 p-4 backdrop-blur-sm"
          onClick={() => setFullscreen(false)}
        >
          <div
            className="flex h-[88vh] w-full max-w-6xl flex-col overflow-hidden rounded-xl border shadow-2xl"
            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)' }}
            onClick={(e) => e.stopPropagation()}
          >
            <div
              className="flex items-center justify-between border-b px-5 py-3"
              style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)' }}
            >
              <div className="flex items-center gap-3">
                <span className="font-serif text-base font-bold" style={{ color: 'var(--ink)' }}>
                  实战练手工作台 · {lab.title}
                </span>
              </div>
              <button
                type="button"
                onClick={() => setFullscreen(false)}
                className="inline-flex h-8 w-8 items-center justify-center rounded-md border"
                style={{ borderColor: 'var(--border-strong)', color: 'var(--ink)' }}
              >
                <X className="h-4 w-4" />
              </button>
            </div>
            <div className="min-h-0 flex-1 p-5">{renderLabBody(true)}</div>
          </div>
        </div>
      )}
    </div>
  );
}
