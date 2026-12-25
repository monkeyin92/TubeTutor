import { useState } from 'react';
import { Link } from 'react-router-dom';
import { AlertCircle, Check, Copy, Loader2, RefreshCw, Settings, XCircle } from 'lucide-react';
import type { HealthStatus } from '../types/course';

interface EnvironmentBannerProps {
  health: HealthStatus | null;
  onRecheck: () => Promise<void> | void;
}

export function EnvironmentBanner({ health, onRecheck }: EnvironmentBannerProps) {
  const [checking, setChecking] = useState(false);
  const [copiedKey, setCopiedKey] = useState<string | null>(null);

  if (!health || health.health_level === 'ok' || health.issues.length === 0) {
    return null;
  }

  const handleRecheck = async () => {
    setChecking(true);
    try {
      await onRecheck();
    } finally {
      setChecking(false);
    }
  };

  const handleCopy = async (key: string, text: string) => {
    try {
      await navigator.clipboard.writeText(text);
      setCopiedKey(key);
      window.setTimeout(() => setCopiedKey((cur) => (cur === key ? null : cur)), 1800);
    } catch {
      // ignore clipboard errors
    }
  };

  const errorIssues = health.issues.filter((i) => i.severity === 'error');
  const warnIssues = health.issues.filter((i) => i.severity === 'warn');

  if (errorIssues.length > 0) {
    return (
      <section
        className="mx-auto mb-8 max-w-3xl rounded-xl border p-4 text-left text-xs"
        style={{
          borderColor: 'var(--danger)',
          backgroundColor: 'var(--danger-soft)',
          color: 'var(--ink)',
        }}
      >
        <div className="flex flex-wrap items-center justify-between gap-2">
          <div className="flex items-center gap-2 font-semibold" style={{ color: 'var(--danger)' }}>
            <span className="h-2.5 w-2.5 rounded-full animate-pulse" style={{ backgroundColor: 'var(--danger)' }} />
            <span className="text-sm">运行环境缺少必需项，请先完成安装或配置</span>
          </div>
          <span
            className="rounded px-2 py-0.5 text-[11px] font-medium"
            style={{ backgroundColor: 'var(--bg-sheet)', color: 'var(--danger)' }}
          >
            共 {errorIssues.length} 项待处理
          </span>
        </div>

        <div className="mt-3 space-y-2.5">
          {errorIssues.map((issue) => (
            <div
              key={issue.code}
              className="rounded-lg border p-3"
              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)' }}
            >
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div className="flex items-center gap-1.5 font-semibold" style={{ color: 'var(--danger)' }}>
                  <XCircle className="h-4 w-4 shrink-0" />
                  <span>{issue.title}</span>
                </div>
                {issue.action_url && (
                  <Link
                    to={issue.action_url}
                    className="inline-flex h-7 items-center rounded-md px-2.5 text-[11px] font-medium text-white"
                    style={{ backgroundColor: 'var(--accent)' }}
                  >
                    {issue.action_label || '前往设置'}
                  </Link>
                )}
              </div>
              <p className="mt-1 leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
                {issue.detail}
              </p>
              {issue.install_cmd && (
                <div
                  className="mt-2 flex items-center justify-between gap-2 rounded-md border px-2.5 py-1.5 font-mono text-[11px]"
                  style={{
                    borderColor: 'var(--border)',
                    backgroundColor: 'var(--bg-canvas)',
                    color: 'var(--ink)',
                  }}
                >
                  <code className="min-w-0 truncate">{issue.install_cmd}</code>
                  <button
                    type="button"
                    onClick={() => void handleCopy(issue.code, issue.install_cmd)}
                    className="inline-flex shrink-0 items-center gap-1 rounded px-2 py-0.5 font-sans text-[11px] font-medium hover:opacity-80"
                    style={{ color: 'var(--accent)' }}
                  >
                    {copiedKey === issue.code ? (
                      <Check className="h-3 w-3" />
                    ) : (
                      <Copy className="h-3 w-3" />
                    )}
                    <span>{copiedKey === issue.code ? '已复制' : '复制命令'}</span>
                  </button>
                </div>
              )}
            </div>
          ))}
        </div>

        <div className="mt-3 flex flex-wrap items-center justify-end gap-2">
          <Link
            to="/settings"
            className="inline-flex h-8 items-center gap-1.5 rounded-md border px-3 font-medium"
            style={{
              borderColor: 'var(--border-strong)',
              backgroundColor: 'var(--bg-sheet)',
              color: 'var(--ink-secondary)',
            }}
          >
            <Settings className="h-3.5 w-3.5" />
            <span>打开模型与设置</span>
          </Link>
          <button
            type="button"
            disabled={checking}
            onClick={() => void handleRecheck()}
            className="inline-flex h-8 items-center gap-1.5 rounded-md px-3 font-medium text-white disabled:opacity-60"
            style={{ backgroundColor: 'var(--danger)' }}
          >
            {checking ? (
              <Loader2 className="h-3.5 w-3.5 animate-spin" />
            ) : (
              <RefreshCw className="h-3.5 w-3.5" />
            )}
            <span>{checking ? '检测中…' : '重新检测环境'}</span>
          </button>
        </div>
      </section>
    );
  }

  return (
    <section
      className="mx-auto mb-7 flex max-w-3xl flex-wrap items-center justify-between gap-3 rounded-xl border px-4 py-3 text-left text-xs"
      style={{
        borderColor: 'var(--audit)',
        backgroundColor: 'var(--audit-soft)',
        color: 'var(--ink)',
      }}
    >
      <div className="flex min-w-0 flex-1 items-start gap-2.5">
        <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" style={{ color: 'var(--audit)' }} />
        <div className="min-w-0">
          <div className="font-semibold">{warnIssues[0].title}</div>
          <p className="mt-0.5" style={{ color: 'var(--ink-secondary)' }}>
            {warnIssues[0].detail}
          </p>
        </div>
      </div>
      <div className="flex shrink-0 items-center gap-2">
        {warnIssues[0].action_url && (
          <Link
            to={warnIssues[0].action_url}
            className="inline-flex h-7 items-center rounded-md px-2.5 font-medium text-white"
            style={{ backgroundColor: 'var(--audit)' }}
          >
            {warnIssues[0].action_label || '前往配置'}
          </Link>
        )}
        <button
          type="button"
          disabled={checking}
          onClick={() => void handleRecheck()}
          className="inline-flex h-7 items-center gap-1 rounded-md border px-2.5 font-medium"
          style={{
            borderColor: 'var(--audit)',
            backgroundColor: 'var(--bg-sheet)',
            color: 'var(--audit)',
          }}
        >
          {checking ? <Loader2 className="h-3 w-3 animate-spin" /> : <RefreshCw className="h-3 w-3" />}
          <span>重新检测</span>
        </button>
      </div>
    </section>
  );
}
