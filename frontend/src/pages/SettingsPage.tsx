import { useEffect, useMemo, useRef, useState } from 'react';
import { Link, useSearchParams } from 'react-router-dom';
import {
  ArrowLeft,
  CheckCircle2,
  Cpu,
  Globe,
  Headphones,
  Image as ImageIcon,
  Loader2,
  PlugZap,
  Plus,
  RefreshCw,
  Save,
  Server,
  Sparkles,
  Trash2,
  Volume2,
  XCircle,
} from 'lucide-react';
import { api } from '../api/client';
import { GitHubLink } from '../components/GitHubLink';
import { ModelCombobox, type ComboboxOption } from '../components/ModelCombobox';
import { ThemeToggle } from '../components/ThemeToggle';
import type {
  ApiConnection,
  DiscoveredModel,
  LocalDiscoveryResponse,
  LocalProviderStatus,
  RuntimeSettings,
  SlotBinding,
  SlotTestResponse,
} from '../types/course';

interface SettingsPageProps {
  dark: boolean;
  onToggleTheme: () => void;
}

type SectionKey = 'local' | 'apis' | 'slots' | 'network';

export function SettingsPage({ dark, onToggleTheme }: SettingsPageProps) {
  const [searchParams] = useSearchParams();
  const initialTab = searchParams.get('tab');
  const [section, setSection] = useState<SectionKey>(
    initialTab === 'apis' || initialTab === 'slots' || initialTab === 'network' || initialTab === 'local'
      ? initialTab
      : 'local'
  );
  const [settings, setSettings] = useState<RuntimeSettings | null>(null);
  const [discovery, setDiscovery] = useState<LocalDiscoveryResponse | null>(null);
  const [loading, setLoading] = useState(true);
  const [discovering, setDiscovering] = useState(false);
  const [saving, setSaving] = useState(false);
  const [toast, setToast] = useState<{ kind: 'ok' | 'err'; text: string } | null>(null);

  const [testingConnId, setTestingConnId] = useState<string | null>(null);
  const [testingSlot, setTestingSlot] = useState<string | null>(null);
  const [slotResults, setSlotResults] = useState<Record<string, SlotTestResponse>>({});
  const audioRef = useRef<HTMLAudioElement | null>(null);

  const showToast = (kind: 'ok' | 'err', text: string) => {
    setToast({ kind, text });
    window.setTimeout(() => setToast(null), 4000);
  };

  const loadDiscovery = async () => {
    setDiscovering(true);
    try {
      const d = await api.discoverProviders();
      setDiscovery(d);
    } catch (err) {
      showToast('err', err instanceof Error ? err.message : '自动探测失败');
    } finally {
      setDiscovering(false);
    }
  };

  useEffect(() => {
    Promise.all([api.getSettings(), api.discoverProviders()])
      .then(([s, d]) => {
        setSettings(s);
        setDiscovery(d);
      })
      .catch((err) => showToast('err', err instanceof Error ? err.message : '加载设置失败'))
      .finally(() => setLoading(false));
  }, []);

  useEffect(() => {
    if (!loading && window.location.hash === '#slot-image') {
      window.setTimeout(() => {
        document.getElementById('slot-image')?.scrollIntoView({ behavior: 'smooth', block: 'center' });
      }, 80);
    }
  }, [loading, section]);

  const handleSave = async (override?: RuntimeSettings) => {
    const payload = override || settings;
    if (!payload) return;
    setSaving(true);
    try {
      const saved = await api.saveSettings(payload);
      setSettings(saved);
      showToast('ok', `已保存并热生效（版本 r${saved.revision}）`);
    } catch (err) {
      showToast('err', err instanceof Error ? err.message : '保存失败');
    } finally {
      setSaving(false);
    }
  };

  const handleSourceChange = (slotKey: string, newSource: string) => {
    const srcInfo = sourceOptions.find((o) => o.id === newSource);
    const models = srcInfo?.models || [];
    const expectedCategory =
      slotKey === 'tts' ? 'tts' : slotKey === 'image' ? 'image' : slotKey === 'stt' ? 'stt' : 'llm';

    let nextModel = '';
    let nextEffort = '';
    const extraPatch: Partial<SlotBinding> = {};

    if (newSource === 'local_codex') {
      nextModel = models.find((m) => m.id === 'gpt-6.3-astra')?.id || models[0]?.id || 'gpt-6.3-astra';
      nextEffort = slotKey === 'image' ? 'medium' : 'max';
    } else if (newSource === 'local_agy') {
      if (slotKey === 'image') {
        nextModel = 'nano-banana';
      } else {
        nextModel =
          models.find((m) => m.id === 'claude-opus-5-5-high')?.id ||
          models.find((m) => m.category === 'llm')?.id ||
          models[0]?.id ||
          '';
      }
      nextEffort = '';
    } else if (newSource === 'local_claude') {
      nextModel = 'default';
      nextEffort = '';
    } else if (newSource === 'local_mlx_tts') {
      const preferred =
        models.find((m) => m.id.includes('CustomVoice')) ||
        models.find((m) => m.category === 'tts') ||
        models[0];
      nextModel = preferred?.id || '';
      extraPatch.voice = preferred?.voices?.[0] || 'Vivian';
      extraPatch.lang_code = preferred?.languages?.includes('chinese') ? 'chinese' : 'auto';
    } else if (newSource === 'local_mlx_stt') {
      nextModel = models[0]?.id || '';
    } else {
      const matching = models.find((m) => m.category === expectedCategory) || models[0];
      nextModel = matching?.id || '';
      nextEffort = '';
    }

    updateSlot(slotKey, {
      source: newSource,
      model: nextModel,
      reasoning_effort: nextEffort,
      ...extraPatch,
    });
  };

  const buildModelOptions = (slotKey: string, source: string, models: DiscoveredModel[]): ComboboxOption[] => {
    const expectedCategory =
      slotKey === 'tts' ? 'tts' : slotKey === 'image' ? 'image' : slotKey === 'stt' ? 'stt' : 'llm';

    const list: ComboboxOption[] = models.map((m) => ({
      id: m.id,
      label:
        source === 'local_codex' && slotKey === 'image' && m.id === 'gpt-6.3-astra'
          ? `${m.label || m.id} · 内置 image_generation`
          : m.label || m.id,
      badge:
        source === 'local_codex' && slotKey === 'image'
          ? 'image'
          : m.category,
    }));

    // Ensure local_agy image slot always includes nano-banana at top
    if (source === 'local_agy' && slotKey === 'image' && !list.some((x) => x.id === 'nano-banana')) {
      list.unshift({
        id: 'nano-banana',
        label: 'Nano Banana（Antigravity 内置生图）',
        badge: 'image',
      });
    }

    // Prioritize matching category first
    list.sort((a, b) => {
      const aMatch = a.badge === expectedCategory ? 0 : 1;
      const bMatch = b.badge === expectedCategory ? 0 : 1;
      return aMatch - bMatch;
    });
    return list;
  };

  const updateSlot = (slotKey: string, patch: Partial<SlotBinding>) => {
    setSettings((prev) => {
      if (!prev) return prev;
      const cur = prev.slots[slotKey] || {
        source: '',
        model: '',
        reasoning_effort: '',
        enabled: true,
        voice: '',
        lang_code: 'chinese',
        speed: 1.0,
        instruct: '',
        size: '1024x1024',
        language: '',
      };
      return {
        ...prev,
        slots: {
          ...prev.slots,
          [slotKey]: { ...cur, ...patch },
        },
      };
    });
  };

  const quickConnectLocal = async (p: LocalProviderStatus) => {
    if (!settings) return;
    const firstModel = p.models[0];
    const next: RuntimeSettings = { ...settings, slots: { ...settings.slots } };

    if (p.id === 'local_codex' || p.id === 'local_agy' || p.id === 'local_claude' || p.id === 'local_ollama' || p.id === 'local_lmstudio') {
      const defaultModel =
        p.id === 'local_codex'
          ? (p.models.find((m) => m.id === 'gpt-6.3-astra')?.id || firstModel?.id || '')
          : p.id === 'local_agy'
            ? (p.models.find((m) => m.id === 'claude-opus-5-5-high')?.id || firstModel?.id || '')
            : (firstModel?.id || '');
      const defaultEffort = p.id === 'local_codex' ? 'max' : '';
      const binding: SlotBinding = {
        ...next.slots.lecture_llm,
        source: p.id,
        model: defaultModel,
        reasoning_effort: defaultEffort,
        enabled: true,
      };
      next.slots.lecture_llm = binding;
      next.slots.audit_llm = { ...binding };
      next.slots.tutor_llm = { ...binding };
    } else if (p.id === 'local_mlx_tts') {
      next.slots.tts = {
        ...next.slots.tts,
        source: 'local_mlx_tts',
        model: firstModel?.id || 'mlx-community/Qwen3-TTS-12Hz-1.7B-CustomVoice-8bit',
        voice: firstModel?.voices?.[0] || 'Vivian',
        lang_code: firstModel?.languages?.includes('chinese') ? 'chinese' : 'auto',
        enabled: true,
      };
    } else if (p.id === 'local_mlx_stt') {
      next.slots.stt = {
        ...next.slots.stt,
        source: 'local_mlx_stt',
        model: firstModel?.id || '',
        enabled: Boolean(firstModel?.id),
      };
    }
    setSettings(next);
    await handleSave(next);
  };

  const addConnection = () => {
    if (!settings) return;
    const id = `api_${Date.now().toString(36)}`;
    const nextConn: ApiConnection = {
      id,
      name: '新第三方 API',
      kind: 'openai_compatible',
      base_url: 'https://api.openai.com/v1',
      api_key: '',
      has_api_key: false,
      enabled: true,
      models: [],
    };
    setSettings({
      ...settings,
      api_connections: [...settings.api_connections, nextConn],
    });
    setSection('apis');
  };

  const updateConnection = (id: string, patch: Partial<ApiConnection>) => {
    setSettings((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        api_connections: prev.api_connections.map((c) => (c.id === id ? { ...c, ...patch } : c)),
      };
    });
  };

  const deleteConnection = (id: string) => {
    setSettings((prev) => {
      if (!prev) return prev;
      return {
        ...prev,
        api_connections: prev.api_connections.filter((c) => c.id !== id),
      };
    });
  };

  const handleTestApiConn = async (conn: ApiConnection) => {
    setTestingConnId(conn.id);
    try {
      const res = await api.testConnection({
        connection_id: conn.id,
        base_url: conn.base_url,
        api_key: conn.api_key || conn.api_key_masked || '',
      });
      if (res.ok) {
        updateConnection(conn.id, {
          models: res.models,
          last_latency_ms: res.latency_ms,
          last_tested_at: new Date().toISOString(),
        });
        showToast('ok', `${conn.name}：${res.message}（${res.latency_ms}ms）`);
      } else {
        showToast('err', `${conn.name} 连接失败：${res.error}`);
      }
    } catch (err) {
      showToast('err', err instanceof Error ? err.message : '测试失败');
    } finally {
      setTestingConnId(null);
    }
  };

  const handleTestSlot = async (slotKey: string) => {
    if (!settings) return;
    setTestingSlot(slotKey);
    try {
      const res = await api.testSlot(slotKey, settings.slots[slotKey]);
      setSlotResults((prev) => ({ ...prev, [slotKey]: res }));
      if (res.ok && res.audio_base64 && audioRef.current) {
        audioRef.current.src = `data:${res.audio_mime || 'audio/mpeg'};base64,${res.audio_base64}`;
        void audioRef.current.play().catch(() => undefined);
      }
      if (!res.ok) {
        showToast('err', `测试失败：${res.error}`);
      } else {
        showToast('ok', `槽位测试通过（${res.latency_ms}ms）`);
      }
    } catch (err) {
      showToast('err', err instanceof Error ? err.message : '测试失败');
    } finally {
      setTestingSlot(null);
    }
  };

  // All selectable sources & models grouped cleanly
  const sourceOptions = useMemo(() => {
    const opts: Array<{ id: string; label: string; models: DiscoveredModel[]; kind: string }> = [];
    for (const p of discovery?.providers || []) {
      if (p.available || p.kind === 'local_http') {
        opts.push({
          id: p.id,
          label: `${p.name}${p.status === 'ready' ? ' · 本地就绪' : ' · 未启动'}`,
          models: p.models,
          kind: p.kind,
        });
      }
    }
    for (const c of settings?.api_connections || []) {
      opts.push({
        id: c.id,
        label: `${c.name}（API）`,
        models: c.models,
        kind: 'api',
      });
    }
    return opts;
  }, [discovery, settings]);

  if (loading || !settings) {
    return (
      <div className="flex h-screen items-center justify-center gap-2 text-sm" style={{ backgroundColor: 'var(--bg-canvas)', color: 'var(--ink-muted)' }}>
        <Loader2 className="h-5 w-5 animate-spin" />
        <span>正在探测本地模型与读取设置…</span>
      </div>
    );
  }

  return (
    <div className="min-h-screen" style={{ backgroundColor: 'var(--bg-canvas)' }}>
      <audio ref={audioRef} className="hidden" />

      {/* Top Bar */}
      <header
        className="sticky top-0 z-30 border-b backdrop-blur-sm"
        style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)' }}
      >
        <div className="mx-auto flex h-14 max-w-6xl items-center justify-between gap-3 px-5">
          <div className="flex items-center gap-3">
            <Link
              to="/"
              className="inline-flex h-9 items-center gap-1.5 rounded-lg border px-3 text-sm font-medium"
              style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-secondary)' }}
            >
              <ArrowLeft className="h-4 w-4" />
              <span>返回课程库</span>
            </Link>
            <h1 className="font-serif text-lg font-bold" style={{ color: 'var(--ink)' }}>
              模型与设置中心
            </h1>
          </div>

          <div className="flex items-center gap-2">
            {toast && (
              <span
                className="hidden max-w-sm truncate rounded-md px-3 py-1.5 text-xs font-medium sm:inline-flex"
                style={{
                  backgroundColor: toast.kind === 'ok' ? 'var(--ok-soft)' : 'var(--danger-soft)',
                  color: toast.kind === 'ok' ? 'var(--ok)' : 'var(--danger)',
                }}
              >
                {toast.text}
              </span>
            )}
            <GitHubLink variant="icon" className="hidden sm:inline-flex" />
            <ThemeToggle dark={dark} onToggle={onToggleTheme} />
            <button
              type="button"
              disabled={saving}
              onClick={() => void handleSave()}
              className="inline-flex h-9 items-center gap-1.5 rounded-lg px-4 text-sm font-medium text-white disabled:opacity-60"
              style={{ backgroundColor: 'var(--accent)' }}
            >
              {saving ? <Loader2 className="h-4 w-4 animate-spin" /> : <Save className="h-4 w-4" />}
              <span>保存并热生效</span>
            </button>
          </div>
        </div>
      </header>

      <div className="mx-auto flex max-w-6xl flex-col gap-6 px-5 py-8 md:flex-row">
        {/* Left Nav */}
        <nav className="flex shrink-0 flex-row gap-1 overflow-x-auto md:w-56 md:flex-col">
          {(
            [
              { key: 'local', label: '本机自动探测', icon: Server },
              { key: 'apis', label: '第三方 API 接口', icon: PlugZap },
              { key: 'slots', label: '模型分工与试测', icon: Cpu },
              { key: 'network', label: '网络与抓取偏好', icon: Globe },
            ] as const
          ).map((item) => {
            const Icon = item.icon;
            const active = section === item.key;
            return (
              <button
                key={item.key}
                type="button"
                onClick={() => setSection(item.key)}
                className="flex h-10 shrink-0 items-center gap-2.5 rounded-lg px-3 text-sm font-medium transition-colors"
                style={{
                  backgroundColor: active ? 'var(--accent-soft)' : 'transparent',
                  color: active ? 'var(--accent)' : 'var(--ink-secondary)',
                }}
              >
                <Icon className="h-4 w-4" />
                <span>{item.label}</span>
              </button>
            );
          })}
        </nav>

        {/* Main Content */}
        <div className="min-w-0 flex-1 space-y-6">
          {section === 'local' && (
            <section className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="font-serif text-2xl font-bold" style={{ color: 'var(--ink)' }}>
                    本机 Agent CLI 与本地模型探测
                  </h2>
                  <p className="mt-1 text-sm" style={{ color: 'var(--ink-muted)' }}>
                    自动发现已安装的 Codex、Antigravity、Claude CLI、本地 Qwen3-TTS 与 Ollama/LM Studio，点击即可一键连接。
                  </p>
                </div>
                <button
                  type="button"
                  disabled={discovering}
                  onClick={() => void loadDiscovery()}
                  className="inline-flex h-9 items-center gap-1.5 rounded-lg border px-3 text-sm font-medium"
                  style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink)' }}
                >
                  <RefreshCw className={`h-4 w-4 ${discovering ? 'animate-spin' : ''}`} />
                  <span>重新扫描</span>
                </button>
              </div>

              <div className="grid gap-4 sm:grid-cols-2">
                {(discovery?.providers || []).map((p) => {
                  const isConnected = Object.values(settings.slots).some(
                    (s) => s.enabled && s.source === p.id
                  );
                  return (
                    <div
                      key={p.id}
                      className="flex flex-col rounded-2xl border p-5"
                      style={{
                        borderColor: isConnected ? 'var(--ok)' : 'var(--border)',
                        backgroundColor: 'var(--bg-sheet)',
                        boxShadow: 'var(--shadow-card)',
                      }}
                    >
                      <div className="flex items-start justify-between gap-2">
                        <div>
                          <div className="flex items-center gap-2">
                            <span
                              className="h-2.5 w-2.5 rounded-full"
                              style={{
                                backgroundColor:
                                  p.status === 'ready'
                                    ? 'var(--ok)'
                                    : p.status === 'offline'
                                      ? 'var(--audit)'
                                      : 'var(--border-strong)',
                              }}
                            />
                            <h3 className="text-[16px] font-semibold" style={{ color: 'var(--ink)' }}>
                              {p.name}
                            </h3>
                          </div>
                          {p.version && (
                            <p className="mt-0.5 font-mono text-xs" style={{ color: 'var(--ink-muted)' }}>
                              {p.version}
                            </p>
                          )}
                        </div>
                        {isConnected && (
                          <span
                            className="shrink-0 rounded-full px-2.5 py-0.5 text-xs font-semibold"
                            style={{ backgroundColor: 'var(--ok-soft)', color: 'var(--ok)' }}
                          >
                            已连接
                          </span>
                        )}
                      </div>

                      <p className="mt-2.5 text-xs leading-relaxed" style={{ color: 'var(--ink-secondary)' }}>
                        {p.detail}
                      </p>

                      {p.models.length > 0 && (
                        <div className="mt-3 flex flex-wrap gap-1.5">
                          {p.models.slice(0, 5).map((m) => (
                            <span
                              key={m.id}
                              className="rounded border px-2 py-0.5 font-mono text-[11px]"
                              style={{
                                borderColor: 'var(--border)',
                                backgroundColor: 'var(--bg-elevated)',
                                color: 'var(--ink-secondary)',
                              }}
                            >
                              {m.id.split('/').pop()}
                            </span>
                          ))}
                          {p.models.length > 5 && (
                            <span className="px-1 py-0.5 text-[11px]" style={{ color: 'var(--ink-muted)' }}>
                              +{p.models.length - 5}
                            </span>
                          )}
                        </div>
                      )}

                      <div className="mt-auto flex items-center gap-2 pt-4">
                        <button
                          type="button"
                          disabled={!p.available && p.status !== 'ready'}
                          onClick={() => void quickConnectLocal(p)}
                          className="inline-flex h-9 flex-1 items-center justify-center gap-1.5 rounded-lg text-sm font-medium text-white disabled:opacity-40"
                          style={{ backgroundColor: isConnected ? 'var(--ok)' : 'var(--accent)' }}
                        >
                          <Sparkles className="h-3.5 w-3.5" />
                          <span>{isConnected ? '已设为当前使用' : '一键连接'}</span>
                        </button>
                      </div>
                    </div>
                  );
                })}
              </div>
            </section>
          )}

          {section === 'apis' && (
            <section className="space-y-4">
              <div className="flex flex-wrap items-center justify-between gap-2">
                <div>
                  <h2 className="font-serif text-2xl font-bold" style={{ color: 'var(--ink)' }}>
                    第三方 OpenAI 兼容 API
                  </h2>
                  <p className="mt-1 text-sm" style={{ color: 'var(--ink-muted)' }}>
                    填写 Base URL 与 API Key，点击测试连接自动拉取 `/models` 并按 LLM / TTS / Image / STT 自动分类。密钥安全存储在后端，前端仅脱敏显示。
                  </p>
                </div>
                <button
                  type="button"
                  onClick={addConnection}
                  className="inline-flex h-9 items-center gap-1.5 rounded-lg px-3.5 text-sm font-medium text-white"
                  style={{ backgroundColor: 'var(--accent)' }}
                >
                  <Plus className="h-4 w-4" />
                  <span>添加接口</span>
                </button>
              </div>

              {settings.api_connections.length === 0 ? (
                <div
                  className="rounded-xl border border-dashed py-12 text-center text-sm"
                  style={{ borderColor: 'var(--border-strong)', color: 'var(--ink-muted)' }}
                >
                  尚未添加第三方 API 连接。你可以直接使用本机 Codex / AGY CLI，或点击右上角「添加接口」接入云端中转与生图模型。
                </div>
              ) : (
                <div className="space-y-4">
                  {settings.api_connections.map((conn) => {
                    const isTesting = testingConnId === conn.id;
                    return (
                      <div
                        key={conn.id}
                        className="rounded-xl border p-5"
                        style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)' }}
                      >
                        <div className="grid gap-3 sm:grid-cols-3">
                          <div>
                            <label className="mb-1 block text-xs font-medium" style={{ color: 'var(--ink-muted)' }}>
                              连接名称
                            </label>
                            <input
                              type="text"
                              value={conn.name}
                              onChange={(e) => updateConnection(conn.id, { name: e.target.value })}
                              className="h-9 w-full rounded-lg border px-3 text-sm outline-none focus:border-[#1448a8]"
                              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)', color: 'var(--ink)' }}
                            />
                          </div>
                          <div>
                            <label className="mb-1 block text-xs font-medium" style={{ color: 'var(--ink-muted)' }}>
                              Base URL
                            </label>
                            <input
                              type="url"
                              value={conn.base_url}
                              onChange={(e) => updateConnection(conn.id, { base_url: e.target.value })}
                              placeholder="https://api.openai.com/v1"
                              className="h-9 w-full rounded-lg border px-3 font-mono text-xs outline-none focus:border-[#1448a8]"
                              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)', color: 'var(--ink)' }}
                            />
                          </div>
                          <div>
                            <label className="mb-1 block text-xs font-medium" style={{ color: 'var(--ink-muted)' }}>
                              API Key {conn.has_api_key ? `（已存：${conn.api_key_masked}）` : ''}
                            </label>
                            <input
                              type="password"
                              value={conn.api_key ?? ''}
                              onChange={(e) => updateConnection(conn.id, { api_key: e.target.value })}
                              placeholder={conn.has_api_key ? '留空保持原密钥' : 'sk-...'}
                              className="h-9 w-full rounded-lg border px-3 font-mono text-xs outline-none focus:border-[#1448a8]"
                              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)', color: 'var(--ink)' }}
                            />
                          </div>
                        </div>

                        <div className="mt-4 flex flex-wrap items-center justify-between gap-2">
                          <div className="flex items-center gap-2">
                            <button
                              type="button"
                              disabled={isTesting}
                              onClick={() => void handleTestApiConn(conn)}
                              className="inline-flex h-9 items-center gap-1.5 rounded-lg border px-3 text-xs font-medium"
                              style={{
                                borderColor: 'var(--accent)',
                                backgroundColor: 'var(--accent-soft)',
                                color: 'var(--accent)',
                              }}
                            >
                              {isTesting ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
                              <span>测试连接并拉取模型</span>
                            </button>
                            {conn.models.length > 0 && (
                              <span className="text-xs" style={{ color: 'var(--ok)' }}>
                                已发现 {conn.models.length} 个模型
                                {conn.last_latency_ms ? ` · ${conn.last_latency_ms}ms` : ''}
                              </span>
                            )}
                          </div>
                          <button
                            type="button"
                            onClick={() => deleteConnection(conn.id)}
                            className="inline-flex h-8 items-center gap-1 rounded px-2 text-xs hover:opacity-80"
                            style={{ color: 'var(--danger)' }}
                          >
                            <Trash2 className="h-3.5 w-3.5" />
                            删除
                          </button>
                        </div>

                        {conn.models.length > 0 && (
                          <div className="mt-3 max-h-36 overflow-y-auto rounded-lg border p-2.5" style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)' }}>
                            <div className="flex flex-wrap gap-1.5">
                              {conn.models.map((m) => (
                                <span
                                  key={m.id}
                                  className="rounded border px-2 py-0.5 font-mono text-[11px]"
                                  style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink-secondary)' }}
                                >
                                  <strong className="mr-1 uppercase" style={{ color: 'var(--accent)' }}>
                                    {m.category}
                                  </strong>
                                  {m.id}
                                </span>
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    );
                  })}
                </div>
              )}
            </section>
          )}

          {section === 'slots' && (
            <section className="space-y-4">
              <div>
                <h2 className="font-serif text-2xl font-bold" style={{ color: 'var(--ink)' }}>
                  按功能自由分配模型（LLM / TTS / Image / STT）
                </h2>
                <p className="mt-1 text-sm" style={{ color: 'var(--ink-muted)' }}>
                  支持本地 CLI 与第三方云端 API 自由混搭，点击「测试」可验证文本响应、试听语音音色或生成测试缩略图。
                </p>
              </div>

              {(
                [
                  { key: 'lecture_llm', title: '主精讲 LLM（多模态视觉必需）', desc: '负责学习字幕与参考幻灯片，生成通俗费曼精讲与交互式图解', icon: Sparkles, allowToggle: false },
                  { key: 'audit_llm', title: '防漏审计 & 导读 LLM', desc: '核对核心知识点覆盖度、生成全局知识地图与双语字幕翻译', icon: CheckCircle2, allowToggle: false },
                  { key: 'tutor_llm', title: 'AI 私教 & 简答批改 LLM', desc: '负责右栏实时问答与随堂简答题批改', icon: Cpu, allowToggle: false },
                  { key: 'tts', title: '有声精讲 TTS（本地 Qwen3-TTS / 云端）', desc: '把本节讲义合成自然中文音频，随时点击收听', icon: Volume2, allowToggle: true },
                  { key: 'image', title: '概念配图生图模型（生成新内容必需）', desc: '为新课程自动生成概念插画；失败时任务会暂停并引导你切换本地生图 Agent 或第三方 URL', icon: ImageIcon, allowToggle: true },
                  { key: 'stt', title: '无字幕视频语音转写 STT（可选）', desc: '仅在视频没有任何字幕轨道时自动启用', icon: Headphones, allowToggle: true },
                ] as const
              ).map((meta) => {
                const Icon = meta.icon;
                const slot = settings.slots[meta.key] || {
                  source: '', model: '', reasoning_effort: '', enabled: false, voice: '', lang_code: 'chinese', speed: 1.0, instruct: '', size: '1024x1024', language: '',
                };
                const srcInfo = sourceOptions.find((o) => o.id === slot.source);
                const modelsForSrc = srcInfo?.models || [];
                const activeModelMeta = modelsForSrc.find((m) => m.id === slot.model);
                const res = slotResults[meta.key];
                const isTesting = testingSlot === meta.key;

                return (
                  <div
                    key={meta.key}
                    id={`slot-${meta.key}`}
                    className="rounded-2xl border p-5"
                    style={{
                      borderColor: meta.key === 'image' && !slot.enabled ? 'var(--audit)' : 'var(--border)',
                      backgroundColor: 'var(--bg-sheet)',
                      boxShadow: 'var(--shadow-card)',
                    }}
                  >
                    {meta.key === 'image' && (
                      <div className="mb-3 flex flex-wrap items-center gap-2 text-xs">
                        <span style={{ color: 'var(--ink-muted)' }}>快捷预设：</span>
                        <button
                          type="button"
                          onClick={() => updateSlot('image', { source: 'local_codex', model: 'gpt-6.3-astra', reasoning_effort: 'medium', enabled: true })}
                          className="rounded-md border px-2.5 py-1 font-medium"
                          style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-elevated)', color: 'var(--ink)' }}
                        >
                          Codex 内置生图
                        </button>
                        <button
                          type="button"
                          onClick={() => updateSlot('image', { source: 'local_agy', model: 'nano-banana', reasoning_effort: '', enabled: true })}
                          className="rounded-md border px-2.5 py-1 font-medium"
                          style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-elevated)', color: 'var(--ink)' }}
                        >
                          Antigravity Nano Banana
                        </button>
                      </div>
                    )}
                    <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
                      <div className="flex items-center gap-2.5">
                        <Icon className="h-4.5 w-4.5" style={{ color: 'var(--accent)' }} />
                        <div>
                          <h3 className="text-[15.5px] font-semibold" style={{ color: 'var(--ink)' }}>
                            {meta.title}
                          </h3>
                          <p className="text-xs" style={{ color: 'var(--ink-muted)' }}>{meta.desc}</p>
                        </div>
                      </div>
                      <div className="flex items-center gap-2">
                        {meta.allowToggle && (
                          <label className="flex cursor-pointer items-center gap-1.5 text-xs" style={{ color: 'var(--ink-secondary)' }}>
                            <input
                              type="checkbox"
                              checked={slot.enabled}
                              onChange={(e) => updateSlot(meta.key, { enabled: e.target.checked })}
                              className="rounded accent-[#1448a8]"
                            />
                            <span>启用</span>
                          </label>
                        )}
                        <button
                          type="button"
                          disabled={isTesting || !slot.enabled || !slot.source}
                          onClick={() => void handleTestSlot(meta.key)}
                          className="inline-flex h-8 items-center gap-1 rounded-lg border px-3 text-xs font-medium disabled:opacity-40"
                          style={{
                            borderColor: 'var(--accent)',
                            backgroundColor: 'var(--accent-soft)',
                            color: 'var(--accent)',
                          }}
                        >
                          {isTesting && <Loader2 className="h-3.5 w-3.5 animate-spin" />}
                          <span>{meta.key === 'tts' ? '试听音色' : '测试'}</span>
                        </button>
                      </div>
                    </div>

                    <div className="grid gap-3 sm:grid-cols-3">
                      <div>
                        <label className="mb-1 block text-xs font-medium" style={{ color: 'var(--ink-muted)' }}>
                          服务来源
                        </label>
                        <select
                          value={slot.source}
                          onChange={(e) => handleSourceChange(meta.key, e.target.value)}
                          className="h-9 w-full rounded-lg border px-2.5 text-xs outline-none"
                          style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)', color: 'var(--ink)' }}
                        >
                          <option value="">-- 选择本地服务或 API --</option>
                          {sourceOptions.map((o) => (
                            <option key={o.id} value={o.id}>
                              {o.label}
                            </option>
                          ))}
                        </select>
                      </div>

                      <div className={slot.source === 'local_codex' ? 'flex gap-2 sm:col-span-2' : 'sm:col-span-2'}>
                        <div className="min-w-0 flex-1">
                          <label className="mb-1 block text-xs font-medium" style={{ color: 'var(--ink-muted)' }}>
                            模型 ID（点击展开全部可选模型，或搜索/输入自定义 ID）
                          </label>
                          <ModelCombobox
                            value={slot.model}
                            options={buildModelOptions(meta.key, slot.source, modelsForSrc)}
                            placeholder="选择或输入模型 ID"
                            onChange={(val) => updateSlot(meta.key, { model: val })}
                          />
                        </div>

                        {slot.source === 'local_codex' && (
                          <div className="w-28 shrink-0">
                            <label className="mb-1 block text-xs font-medium" style={{ color: 'var(--ink-muted)' }}>
                              推理强度
                            </label>
                            <select
                              value={slot.reasoning_effort}
                              onChange={(e) => updateSlot(meta.key, { reasoning_effort: e.target.value })}
                              className="h-9 w-full rounded-lg border px-2 text-xs outline-none"
                              style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)', color: 'var(--ink)' }}
                            >
                              {(activeModelMeta?.efforts?.length
                                ? activeModelMeta.efforts
                                : ['low', 'medium', 'high', 'xhigh', 'max']
                              ).map((ef) => (
                                <option key={ef} value={ef}>
                                  {ef}
                                </option>
                              ))}
                            </select>
                          </div>
                        )}
                      </div>
                    </div>

                    {meta.key === 'tts' && (
                      <div className="mt-3 grid gap-3 sm:grid-cols-3">
                        <div>
                          <label className="mb-1 block text-xs font-medium" style={{ color: 'var(--ink-muted)' }}>
                            音色 (Voice)
                          </label>
                          <ModelCombobox
                            value={slot.voice}
                            options={(activeModelMeta?.voices?.length
                              ? activeModelMeta.voices
                              : ['Vivian', 'Serena', 'Uncle_Fu', 'Ryan', 'Aiden', 'Eric', 'Dylan']
                            ).map((v) => ({ id: v, label: v }))}
                            placeholder="选择或输入音色"
                            onChange={(val) => updateSlot('tts', { voice: val })}
                          />
                        </div>
                        <div>
                          <label className="mb-1 block text-xs font-medium" style={{ color: 'var(--ink-muted)' }}>
                            语言代码
                          </label>
                          <input
                            type="text"
                            value={slot.lang_code}
                            onChange={(e) => updateSlot('tts', { lang_code: e.target.value })}
                            placeholder="chinese / english / auto"
                            className="h-9 w-full rounded-lg border px-3 text-xs outline-none"
                            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)', color: 'var(--ink)' }}
                          />
                        </div>
                        <div>
                          <label className="mb-1 block text-xs font-medium" style={{ color: 'var(--ink-muted)' }}>
                            语速 ({slot.speed}x)
                          </label>
                          <input
                            type="number"
                            min={0.5}
                            max={2.0}
                            step={0.1}
                            value={slot.speed}
                            onChange={(e) => updateSlot('tts', { speed: Number(e.target.value) || 1.0 })}
                            className="h-9 w-full rounded-lg border px-3 text-xs outline-none"
                            style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)', color: 'var(--ink)' }}
                          />
                        </div>
                      </div>
                    )}

                    {meta.key === 'image' && (
                      <div className="mt-3 flex flex-wrap items-center gap-4">
                        <label className="flex cursor-pointer items-center gap-2 text-xs" style={{ color: 'var(--ink-secondary)' }}>
                          <input
                            type="checkbox"
                            checked={settings.pedagogy.generate_illustrations}
                            onChange={(e) =>
                              setSettings({
                                ...settings,
                                pedagogy: { ...settings.pedagogy, generate_illustrations: e.target.checked },
                              })
                            }
                            className="rounded accent-[#1448a8]"
                          />
                          <span>生成课程时自动调用生图模型补充概念插画</span>
                        </label>
                        <select
                          value={slot.size}
                          onChange={(e) => updateSlot('image', { size: e.target.value })}
                          className="h-8 rounded-lg border px-2 text-xs outline-none"
                          style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)', color: 'var(--ink)' }}
                        >
                          <option value="1024x1024">1024x1024</option>
                          <option value="1536x1024">1536x1024</option>
                          <option value="1024x1536">1024x1536</option>
                        </select>
                      </div>
                    )}

                    {res && (
                      <div
                        className="mt-3 flex flex-wrap items-center gap-2 rounded-lg border px-3 py-2 text-xs"
                        style={{
                          borderColor: res.ok ? 'var(--ok)' : 'var(--danger)',
                          backgroundColor: res.ok ? 'var(--ok-soft)' : 'var(--danger-soft)',
                          color: res.ok ? 'var(--ok)' : 'var(--danger)',
                        }}
                      >
                        {res.ok ? <CheckCircle2 className="h-3.5 w-3.5" /> : <XCircle className="h-3.5 w-3.5" />}
                        <span>
                          {res.ok ? `${res.reply || '测试成功'}（${res.latency_ms}ms）` : res.error}
                        </span>
                        {res.image_base64 && (
                          <img
                            src={`data:${res.image_mime || 'image/png'};base64,${res.image_base64}`}
                            alt="生图测试预览"
                            className="mt-2 h-28 w-28 rounded-md border object-cover"
                          />
                        )}
                      </div>
                    )}
                  </div>
                );
              })}
            </section>
          )}

          {section === 'network' && (
            <section className="rounded-xl border p-6" style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)' }}>
              <h2 className="font-serif text-2xl font-bold" style={{ color: 'var(--ink)' }}>
                网络代理与流水线并发
              </h2>
              <div className="mt-5 grid gap-4 sm:grid-cols-2">
                <div>
                  <label className="mb-1 block text-xs font-medium" style={{ color: 'var(--ink-muted)' }}>
                    yt-dlp 代理地址
                  </label>
                  <input
                    type="text"
                    value={settings.network.ytdlp_proxy}
                    onChange={(e) =>
                      setSettings({ ...settings, network: { ...settings.network, ytdlp_proxy: e.target.value } })
                    }
                    placeholder="http://127.0.0.1:7890"
                    className="h-9 w-full rounded-lg border px-3 font-mono text-xs outline-none"
                    style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)', color: 'var(--ink)' }}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium" style={{ color: 'var(--ink-muted)' }}>
                    浏览器 Cookie（防风控）
                  </label>
                  <select
                    value={settings.network.ytdlp_cookies_from_browser}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        network: { ...settings.network, ytdlp_cookies_from_browser: e.target.value },
                      })
                    }
                    className="h-9 w-full rounded-lg border px-3 text-xs outline-none"
                    style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)', color: 'var(--ink)' }}
                  >
                    <option value="">不使用</option>
                    <option value="chrome">Chrome</option>
                    <option value="safari">Safari</option>
                    <option value="firefox">Firefox</option>
                    <option value="edge">Edge</option>
                    <option value="brave">Brave</option>
                  </select>
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium" style={{ color: 'var(--ink-muted)' }}>
                    小节并发生成数
                  </label>
                  <input
                    type="number"
                    min={1}
                    max={8}
                    value={settings.network.max_concurrent_modules}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        network: { ...settings.network, max_concurrent_modules: Number(e.target.value) || 3 },
                      })
                    }
                    className="h-9 w-full rounded-lg border px-3 text-xs outline-none"
                    style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)', color: 'var(--ink)' }}
                  />
                </div>
                <div>
                  <label className="mb-1 block text-xs font-medium" style={{ color: 'var(--ink-muted)' }}>
                    单次模型超时（秒）
                  </label>
                  <input
                    type="number"
                    min={60}
                    max={1800}
                    value={settings.network.llm_timeout_sec}
                    onChange={(e) =>
                      setSettings({
                        ...settings,
                        network: { ...settings.network, llm_timeout_sec: Number(e.target.value) || 600 },
                      })
                    }
                    className="h-9 w-full rounded-lg border px-3 text-xs outline-none"
                    style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-canvas)', color: 'var(--ink)' }}
                  />
                </div>
              </div>
            </section>
          )}
        </div>
      </div>
    </div>
  );
}
