export function formatTime(seconds: number): string {
  const total = Math.max(0, Math.floor(seconds));
  const h = Math.floor(total / 3600);
  const m = Math.floor((total % 3600) / 60);
  const s = total % 60;
  const pad = (n: number) => n.toString().padStart(2, '0');
  if (h > 0) return `${pad(h)}:${pad(m)}:${pad(s)}`;
  return `${pad(m)}:${pad(s)}`;
}

export function parseTimestampToSeconds(ts: string): number | null {
  const clean = ts.replace(/[\[\]\s]/g, '');
  const parts = clean.split(':').map((p) => Number(p));
  if (parts.some((n) => Number.isNaN(n) || n < 0)) return null;
  if (parts.length === 2) return parts[0] * 60 + parts[1];
  if (parts.length === 3) return parts[0] * 3600 + parts[1] * 60 + parts[2];
  return null;
}

export function formatBytes(bytes: number): string {
  if (!bytes || bytes <= 0) return '0 B';
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  if (bytes < 1024 * 1024 * 1024) return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
  return `${(bytes / (1024 * 1024 * 1024)).toFixed(2)} GB`;
}

export function isCourseActive(status: string): boolean {
  return [
    'queued',
    'extracting',
    'downloading',
    'capturing_frames',
    'chunking',
    'generating',
    'summarizing',
  ].includes(status);
}

export function providerLabel(provider: string): string {
  const map: Record<string, string> = {
    openai: 'OpenAI API',
    codex: 'Codex CLI',
    local_codex: 'Codex CLI',
    agy: 'Antigravity CLI',
    local_agy: 'Antigravity CLI',
    claude: 'Claude CLI',
    local_claude: 'Claude CLI',
    custom_cli: '自定义 CLI',
    mlx_cli: '本地 MLX TTS',
    local_mlx_tts: '本地 MLX TTS',
    local_mlx_stt: '本地 MLX STT',
    local_ollama: 'Ollama 本地',
    local_lmstudio: 'LM Studio',
    openai_http: 'HTTP API',
    disabled: '未启用',
  };
  return map[provider] || provider;
}
