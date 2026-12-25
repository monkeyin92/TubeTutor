import { useEffect, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import {
  Activity,
  AlertCircle,
  Check,
  CheckCircle2,
  Copy,
  Loader2,
  RefreshCw,
  Settings,
  ShieldCheck,
  Terminal,
  Volume2,
  XCircle,
} from 'lucide-react';
import { api } from '../api/client';
import type { DependencyCheck, HealthStatus } from '../types/course';
import { providerLabel } from '../utils/format';

interface HealthBadgeProps {
  health: HealthStatus | null;
  onRefresh: (next?: HealthStatus) => void;
}

interface EnvCheckSummary {
  level: 'ok' | 'warn' | 'error';
  message: string;
  showImageLink?: boolean;
}

export function HealthBadge({ health, onRefresh }: HealthBadgeProps) {
  const [open, setOpen] = useState(false);
  const [checking, setChecking] = useState(false);
  const [copiedId, setCopiedId] = useState<string | null>(null);
  const [expandedOptId, setExpandedOptId] = useState<string | null>(null);
  const [checkSummary, setCheckSummary] = useState<EnvCheckSummary | null>(null);
  const containerRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!open) return;
    const onOutside = (e: MouseEvent) => {
      if (containerRef.current && !containerRef.current.contains(e.target as Node)) {
        setOpen(false);
      }
    };
    window.addEventListener('mousedown', onOutside);
    return () => window.removeEventListener('mousedown', onOutside);
  }, [open]);

  const handleCopy = async (id: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedId(id);
      window.setTimeout(() => setCopiedId((cur) => (cur === id ? null : cur)), 1800);
    } catch {
      // clipboard unavailable
    }
  };

  const handleQuickRefresh = async () => {
    try {
      const fresh = await api.getHealth();
      onRefresh(fresh);
    } catch {
      onRefresh();
    }
  };

  const runFullEnvCheck = async () => {
    setChecking(true);
    setCheckSummary(null);
    try {
      const fresh = await api.getHealth();
      onRefresh(fresh);

      const missingRequired = fresh.dependencies.filter((d) => d.required && !d.available);
      if (missingRequired.length > 0) {
        setCheckSummary({
          level: 'error',
          message: `仍有必需依赖缺失：${missingRequired.map((d) => d.name).join('、')}，请按上方命令安装后重试。`,
        });
        return;
      }

      if (!fresh.llm_configured) {
        setCheckSummary({
          level: 'error',
          message: '核心依赖正常，但主精讲模型尚未就绪，请先前往「模型与设置」完成配置。',
        });
        return;
      }

      const llmRes = await api.testLLM();
      if (!llmRes.ok) {
        setCheckSummary({
          level: 'error',
          message: `本地依赖正常，但主模型连通失败：${llmRes.error || '未知错误'}`,
        });
        return;
      }

      if (fresh.image_required && !fresh.image_configured) {
        setCheckSummary({
          level: 'warn',
          message: `核心环境与主模型正常（${llmRes.latency_ms}ms），但尚未配置概念配图生图模型。`,
          showImageLink: true,
        });
        return;
      }

      setCheckSummary({
        level: 'ok',
        message: `全部运行环境与模型连通正常（主模型耗时 ${llmRes.latency_ms}ms）`,
      });
    } catch (err) {
      setCheckSummary({
        level: 'error',
        message: `环境检测失败：${err instanceof Error ? err.message : String(err)}`,
      });
    } finally {
      setChecking(false);
    }
  };

  const level = !health ? 'loading' : health.health_level;
  const errorCount = health ? health.issues.filter((i) => i.severity === 'error').length : 0;

  const dotColor =
    level === 'loading'
      ? 'var(--ink-muted)'
      : level === 'error'
        ? 'var(--danger)'
        : level === 'warn'
          ? 'var(--audit)'
          : 'var(--ok)';

  const pillBorder =
    level === 'error' ? 'var(--danger)' : level === 'warn' ? 'var(--audit)' : 'var(--border)';
  const pillBg =
    level === 'error' ? 'var(--danger-soft)' : level === 'warn' ? 'var(--audit-soft)' : 'var(--bg-sheet)';
  const pillText =
    level === 'error' ? 'var(--danger)' : level === 'warn' ? 'var(--audit)' : 'var(--ink-secondary)';

  const buttonLabel =
    level === 'loading'
      ? '环境检测中'
      : level === 'error'
        ? errorCount > 0
          ? `运行环境异常 · 缺 ${errorCount} 项`
          : '运行环境异常'
        : level === 'warn'
          ? '运行环境 · 待配置'
          : '运行环境';

  const requiredDeps = health ? health.dependencies.filter((d) => d.required) : [];
  const optionalDeps = health ? health.dependencies.filter((d) => !d.required) : [];
  const expandedOptDep: DependencyCheck | undefined = optionalDeps.find(
    (d) => d.id === expandedOptId && !d.available
  );

  return (
    <div className="relative" ref={containerRef}>
      <button
        type="button"
        onClick={() => setOpen((v) => !v)}
        className="inline-flex h-8 items-center gap-2 rounded-md border px-2.5 text-xs font-medium transition-colors"
        style={{
          borderColor: pillBorder,
          backgroundColor: pillBg,
          color: pillText,
        }}
        title="查看运行环境、连接模型与本地依赖状态"
      >
        <span
          className={`h-2 w-2 rounded-full ${level === 'error' ? 'animate-pulse' : ''}`}
          style={{ backgroundColor: dotColor }}
        />
        <span>{buttonLabel}</span>
        {health?.tts_configured && level !== 'error' && (
          <Volume2 className="h-3.5 w-3.5" style={{ color: 'var(--ok)' }} />
        )}
      </button>

      {open && health && (
        <div
          className="absolute right-0 top-10 z-50 w-[372px] max-w-[92vw] rounded-xl border p-4 text-xs shadow-xl"
          style={{
            borderColor: 'var(--border-strong)',
            backgroundColor: 'var(--bg-sheet)',
            color: 'var(--ink)',
          }}
        >
          {/* Header */}
          <div
            className="mb-3 flex items-center justify-between border-b pb-2.5"
            style={{ borderColor: 'var(--border)' }}
          >
            <div className="flex items-center gap-1.5 font-semibold">
              <Activity className="h-3.5 w-3.5" style={{ color: 'var(--accent)' }} />
              <span>运行环境与连接模型</span>
            </div>
            <button
              type="button"
              onClick={() => void handleQuickRefresh()}
              className="inline-flex items-center gap-1 rounded px-1.5 py-0.5 hover:opacity-80"
              style={{ color: 'var(--ink-muted)' }}
              title="重新读取环境状态"
            >
              <RefreshCw className="h-3 w-3" />
              刷新
            </button>
          </div>

          {/* Connected Models */}
          <div className="space-y-1.5">
            <Row
              label="主精讲 LLM"
              value={`${health.llm_provider_label || providerLabel(health.llm_provider)} (${health.llm_model})`}
              ok={health.llm_configured}
            />
            <Row
              label="防漏审计 LLM"
              value={`${health.llm_audit_provider_label || providerLabel(health.llm_audit_provider)} (${health.llm_audit_model})`}
              ok={health.llm_audit_configured}
              warn={!health.llm_audit_configured}
            />
            <Row
              label="AI 私教 LLM"
              value={`${health.llm_tutor_provider_label || providerLabel(health.llm_tutor_provider)} (${health.llm_tutor_model})`}
              ok={health.llm_tutor_configured}
              warn={!health.llm_tutor_configured}
            />

            {/* Image Generation Slot */}
            <div className="flex items-center justify-between gap-2">
              <span className="shrink-0" style={{ color: 'var(--ink-muted)' }}>
                概念配图生图
              </span>
              {health.image_configured ? (
                <span className="flex min-w-0 items-center gap-1 truncate font-medium">
                  <span className="truncate">
                    {health.image_provider_label || providerLabel(health.image_provider)}
                    {health.image_model ? ` (${health.image_model})` : ''}
                  </span>
                  <CheckCircle2 className="h-3 w-3 shrink-0" style={{ color: 'var(--ok)' }} />
                </span>
              ) : (
                <span className="flex items-center gap-1.5 font-medium">
                  <span style={{ color: health.image_required ? 'var(--audit)' : 'var(--ink-muted)' }}>
                    {health.image_enabled
                      ? `${health.image_provider_label || '未就绪'}`
                      : '未配置'}
                  </span>
                  <Link
                    to="/settings?tab=slots#slot-image"
                    onClick={() => setOpen(false)}
                    className="rounded px-1.5 py-0.5 text-[10px] font-medium hover:underline"
                    style={{
                      backgroundColor: 'var(--audit-soft)',
                      color: 'var(--audit)',
                    }}
                  >
                    去配置
                  </Link>
                  <AlertCircle
                    className="h-3 w-3 shrink-0"
                    style={{ color: health.image_required ? 'var(--audit)' : 'var(--ink-muted)' }}
                  />
                </span>
              )}
            </div>

            <Row
              label="有声精讲 TTS"
              value={
                health.tts_configured
                  ? health.tts_provider_label || providerLabel(health.tts_provider)
                  : '未启用（可选）'
              }
              ok={health.tts_configured}
              optional
            />
            <Row
              label="无字幕 STT"
              value={
                health.stt_configured
                  ? health.stt_provider_label || providerLabel(health.stt_provider)
                  : '未启用（可选）'
              }
              ok={health.stt_configured}
              optional
            />
          </div>

          {/* Required Dependencies */}
          <div className="mt-3.5 border-t pt-3" style={{ borderColor: 'var(--border)' }}>
            <div className="mb-2 flex items-center justify-between">
              <span className="flex items-center gap-1 font-medium" style={{ color: 'var(--ink-muted)' }}>
                <Terminal className="h-3 w-3" />
                <span>核心必需依赖</span>
              </span>
              <span className="text-[10px]" style={{ color: 'var(--ink-muted)' }}>
                缺失时无法正常生成课程
              </span>
            </div>

            <div className="space-y-1.5">
              {requiredDeps.map((dep) =>
                dep.available ? (
                  <div
                    key={dep.id}
                    className="flex items-center justify-between gap-2 rounded-md border px-2.5 py-1.5"
                    style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)' }}
                  >
                    <div className="min-w-0">
                      <span className="font-mono text-[11px] font-medium">{dep.name}</span>
                      <span className="ml-1.5 text-[10px]" style={{ color: 'var(--ink-muted)' }}>
                        必需
                      </span>
                    </div>
                    <CheckCircle2 className="h-3.5 w-3.5 shrink-0" style={{ color: 'var(--ok)' }} />
                  </div>
                ) : (
                  <div
                    key={dep.id}
                    className="space-y-1.5 rounded-md border p-2.5"
                    style={{
                      borderColor: 'var(--danger)',
                      backgroundColor: 'var(--danger-soft)',
                    }}
                  >
                    <div className="flex items-center justify-between gap-2">
                      <div className="flex items-center gap-1.5 font-semibold" style={{ color: 'var(--danger)' }}>
                        <XCircle className="h-3.5 w-3.5 shrink-0" />
                        <span className="font-mono text-[11px]">{dep.name}</span>
                        <span className="rounded bg-black/10 px-1 py-0.5 text-[10px]">必需 · 缺失</span>
                      </div>
                    </div>
                    {dep.purpose && (
                      <p className="text-[11px]" style={{ color: 'var(--ink-secondary)' }}>
                        {dep.purpose}
                      </p>
                    )}
                    {dep.install_cmd && (
                      <div
                        className="flex items-center justify-between gap-2 rounded border px-2 py-1 font-mono text-[10px]"
                        style={{
                          borderColor: 'var(--border-strong)',
                          backgroundColor: 'var(--bg-sheet)',
                          color: 'var(--ink)',
                        }}
                      >
                        <code className="min-w-0 truncate">{dep.install_cmd}</code>
                        <button
                          type="button"
                          onClick={() => void handleCopy(dep.id, dep.install_cmd)}
                          className="inline-flex shrink-0 items-center gap-0.5 rounded px-1.5 py-0.5 hover:opacity-80"
                          style={{ color: 'var(--accent)' }}
                          title="复制安装命令"
                        >
                          {copiedId === dep.id ? (
                            <Check className="h-3 w-3" />
                          ) : (
                            <Copy className="h-3 w-3" />
                          )}
                          <span>{copiedId === dep.id ? '已复制' : '复制'}</span>
                        </button>
                      </div>
                    )}
                    {dep.install_note && (
                      <p className="text-[10px]" style={{ color: 'var(--ink-muted)' }}>
                        {dep.install_note}
                      </p>
                    )}
                  </div>
                )
              )}
            </div>
          </div>

          {/* Optional Local Tools */}
          {optionalDeps.length > 0 && (
            <div className="mt-3">
              <div className="mb-1.5 text-[11px] font-medium" style={{ color: 'var(--ink-muted)' }}>
                本地 Agent / 语音工具（可选）
              </div>
              <div className="grid grid-cols-2 gap-1.5">
                {optionalDeps.map((dep) => {
                  const isExpanded = expandedOptId === dep.id && !dep.available;
                  return (
                    <button
                      type="button"
                      key={dep.id}
                      onClick={() => {
                        if (!dep.available) {
                          setExpandedOptId((cur) => (cur === dep.id ? null : dep.id));
                        }
                      }}
                      className={`flex items-center justify-between rounded border px-2 py-1 text-left ${
                        dep.available ? 'cursor-default' : 'cursor-pointer hover:opacity-85'
                      }`}
                      style={{
                        borderColor: isExpanded ? 'var(--accent)' : 'var(--border)',
                        backgroundColor: 'var(--bg-elevated)',
                      }}
                      title={dep.available ? dep.version || '已安装' : '点击查看安装方式'}
                    >
                      <span className="truncate font-mono text-[11px]">{dep.name}</span>
                      {dep.available ? (
                        <CheckCircle2 className="h-3 w-3 shrink-0" style={{ color: 'var(--ok)' }} />
                      ) : (
                        <span className="shrink-0 text-[10px]" style={{ color: 'var(--ink-muted)' }}>
                          可选
                        </span>
                      )}
                    </button>
                  );
                })}
              </div>

              {expandedOptDep && (
                <div
                  className="mt-2 space-y-1 rounded-md border p-2 text-[11px]"
                  style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-elevated)' }}
                >
                  <div className="font-medium" style={{ color: 'var(--ink)' }}>
                    {expandedOptDep.name} 安装方式
                  </div>
                  <p className="text-[10px]" style={{ color: 'var(--ink-muted)' }}>
                    {expandedOptDep.purpose}
                  </p>
                  {expandedOptDep.install_cmd && (
                    <div
                      className="flex items-center justify-between gap-2 rounded border px-2 py-1 font-mono text-[10px]"
                      style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)' }}
                    >
                      <code className="min-w-0 truncate">{expandedOptDep.install_cmd}</code>
                      <button
                        type="button"
                        onClick={() => void handleCopy(expandedOptDep.id, expandedOptDep.install_cmd)}
                        className="inline-flex shrink-0 items-center gap-0.5"
                        style={{ color: 'var(--accent)' }}
                      >
                        {copiedId === expandedOptDep.id ? (
                          <Check className="h-3 w-3" />
                        ) : (
                          <Copy className="h-3 w-3" />
                        )}
                      </button>
                    </div>
                  )}
                </div>
              )}
            </div>
          )}

          {/* Footer: Full Environment Detection */}
          <div className="mt-3.5 space-y-2 border-t pt-3" style={{ borderColor: 'var(--border)' }}>
            <div className="flex items-center justify-between text-[11px]">
              <span style={{ color: 'var(--ink-muted)' }}>
                安装或修改后请重新检测
              </span>
              <Link
                to="/settings"
                onClick={() => setOpen(false)}
                className="inline-flex items-center gap-1 font-medium hover:underline"
                style={{ color: 'var(--accent)' }}
              >
                <Settings className="h-3 w-3" />
                模型与设置
              </Link>
            </div>

            <button
              type="button"
              disabled={checking}
              onClick={() => void runFullEnvCheck()}
              className="inline-flex h-9 w-full items-center justify-center gap-1.5 rounded-lg px-3 font-medium text-white transition-opacity disabled:opacity-60"
              style={{ backgroundColor: 'var(--accent)' }}
            >
              {checking ? (
                <Loader2 className="h-3.5 w-3.5 animate-spin" />
              ) : (
                <ShieldCheck className="h-3.5 w-3.5" />
              )}
              <span>{checking ? '正在检测全部环境与模型…' : '环境检测'}</span>
            </button>

            {checkSummary && (
              <div
                className="rounded-md border p-2 text-[11px]"
                style={{
                  borderColor:
                    checkSummary.level === 'ok'
                      ? 'var(--ok)'
                      : checkSummary.level === 'warn'
                        ? 'var(--audit)'
                        : 'var(--danger)',
                  backgroundColor:
                    checkSummary.level === 'ok'
                      ? 'var(--ok-soft)'
                      : checkSummary.level === 'warn'
                        ? 'var(--audit-soft)'
                        : 'var(--danger-soft)',
                  color:
                    checkSummary.level === 'ok'
                      ? 'var(--ok)'
                      : checkSummary.level === 'warn'
                        ? 'var(--audit)'
                        : 'var(--danger)',
                }}
              >
                <div>{checkSummary.message}</div>
                {checkSummary.showImageLink && (
                  <Link
                    to="/settings?tab=slots#slot-image"
                    onClick={() => setOpen(false)}
                    className="mt-1 inline-block font-medium underline"
                  >
                    前往配置概念配图生图模型 →
                  </Link>
                )}
              </div>
            )}
          </div>
        </div>
      )}
    </div>
  );
}

function Row({
  label,
  value,
  ok,
  optional = false,
  warn = false,
}: {
  label: string;
  value: string;
  ok: boolean;
  optional?: boolean;
  warn?: boolean;
}) {
  return (
    <div className="flex items-center justify-between gap-2">
      <span className="shrink-0" style={{ color: 'var(--ink-muted)' }}>
        {label}
      </span>
      <span className="flex min-w-0 items-center gap-1 truncate font-medium">
        <span className="truncate">{value}</span>
        {ok ? (
          <CheckCircle2 className="h-3 w-3 shrink-0" style={{ color: 'var(--ok)' }} />
        ) : warn ? (
          <AlertCircle className="h-3 w-3 shrink-0" style={{ color: 'var(--audit)' }} />
        ) : optional ? null : (
          <XCircle className="h-3 w-3 shrink-0" style={{ color: 'var(--danger)' }} />
        )}
      </span>
    </div>
  );
}
