import { useEffect, useRef, useState } from 'react';
import { Headphones, Loader2, Pause, Play, RefreshCw, Volume2 } from 'lucide-react';
import { api } from '../api/client';
import type { ModuleAudioManifest } from '../types/course';
import { formatTime } from '../utils/format';

interface ModuleAudioPlayerProps {
  courseId: string;
  moduleId: number;
  disabled?: boolean;
}

export function ModuleAudioPlayer({ courseId, moduleId, disabled = false }: ModuleAudioPlayerProps) {
  const [manifest, setManifest] = useState<ModuleAudioManifest | null>(null);
  const [generating, setGenerating] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [playing, setPlaying] = useState(false);
  const [currentTime, setCurrentTime] = useState(0);
  const [duration, setDuration] = useState(0);
  const [rate, setRate] = useState(1.0);
  const [showSegments, setShowSegments] = useState(false);
  const audioRef = useRef<HTMLAudioElement | null>(null);

  useEffect(() => {
    let active = true;
    setManifest(null);
    setError(null);
    setPlaying(false);
    setCurrentTime(0);
    setDuration(0);
    api
      .getModuleAudio(courseId, moduleId)
      .then((data) => {
        if (active) {
          setManifest(data);
          setDuration(data.total_duration_sec || 0);
        }
      })
      .catch(() => undefined);
    return () => {
      active = false;
    };
  }, [courseId, moduleId]);

  useEffect(() => {
    if (audioRef.current) {
      audioRef.current.playbackRate = rate;
    }
  }, [rate]);

  const handleGenerate = async (force = false) => {
    setGenerating(true);
    setError(null);
    try {
      const data = await api.generateModuleAudio(courseId, moduleId, force);
      setManifest(data);
      setDuration(data.total_duration_sec || 0);
    } catch (err) {
      setError(err instanceof Error ? err.message : '音频生成失败');
    } finally {
      setGenerating(false);
    }
  };

  const togglePlay = () => {
    const a = audioRef.current;
    if (!a) return;
    if (a.paused) {
      void a.play();
    } else {
      a.pause();
    }
  };

  const jumpToSegment = (segIndex: number) => {
    if (!manifest || !audioRef.current) return;
    const offset = manifest.segments
      .slice(0, segIndex)
      .reduce((acc, s) => acc + (s.duration_sec || 0), 0);
    audioRef.current.currentTime = offset;
    void audioRef.current.play();
  };

  if (!manifest) return null;

  if (!manifest.ready) {
    if (!manifest.tts_configured) {
      return (
        <div
          className="mb-5 flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3.5 py-2.5 text-xs"
          style={{
            borderColor: 'var(--border)',
            backgroundColor: 'var(--bg-elevated)',
            color: 'var(--ink-muted)',
          }}
        >
          <div className="flex items-center gap-2">
            <Headphones className="h-4 w-4" />
            <span>有声精讲未启用（可在「模型与设置」中配置本地 Qwen3-TTS）</span>
          </div>
        </div>
      );
    }
    return (
      <div
        className="mb-5 flex flex-wrap items-center justify-between gap-2 rounded-lg border px-3.5 py-2.5"
        style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)' }}
      >
        <div className="flex items-center gap-2 text-xs" style={{ color: 'var(--ink-secondary)' }}>
          <Volume2 className="h-4 w-4" style={{ color: 'var(--accent)' }} />
          <span>听本节精讲（本地 Qwen3-TTS）</span>
        </div>
        <div className="flex items-center gap-2">
          {error && (
            <span className="max-w-xs truncate text-xs" style={{ color: 'var(--danger)' }}>
              {error}
            </span>
          )}
          <button
            type="button"
            disabled={disabled || generating}
            onClick={() => void handleGenerate(false)}
            className="inline-flex h-7 items-center gap-1.5 rounded-md px-3 text-xs font-medium text-white disabled:opacity-60"
            style={{ backgroundColor: 'var(--accent)' }}
          >
            {generating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <Headphones className="h-3.5 w-3.5" />}
            <span>{generating ? '合成中…' : '生成有声精讲'}</span>
          </button>
        </div>
      </div>
    );
  }

  return (
    <div
      className="mb-5 rounded-lg border px-3.5 py-2.5"
      style={{ borderColor: 'var(--border)', backgroundColor: 'var(--bg-elevated)' }}
    >
      <audio
        ref={audioRef}
        src={manifest.full_audio_url || undefined}
        onPlay={() => setPlaying(true)}
        onPause={() => setPlaying(false)}
        onEnded={() => setPlaying(false)}
        onTimeUpdate={(e) => setCurrentTime(e.currentTarget.currentTime)}
        onLoadedMetadata={(e) => setDuration(e.currentTarget.duration || manifest.total_duration_sec)}
      />
      <div className="flex flex-wrap items-center gap-2.5">
        <button
          type="button"
          onClick={togglePlay}
          className="inline-flex h-8 w-8 shrink-0 items-center justify-center rounded-full text-white"
          style={{ backgroundColor: 'var(--accent)' }}
          aria-label={playing ? '暂停朗读' : '播放精讲音频'}
        >
          {playing ? <Pause className="h-3.5 w-3.5" /> : <Play className="ml-0.5 h-3.5 w-3.5" />}
        </button>

        <div className="flex min-w-[160px] flex-1 flex-col gap-1">
          <input
            type="range"
            min={0}
            max={Math.max(1, duration)}
            step={0.1}
            value={Math.min(currentTime, duration || 1)}
            onChange={(e) => {
              const t = Number(e.target.value);
              setCurrentTime(t);
              if (audioRef.current) audioRef.current.currentTime = t;
            }}
            className="h-1.5 w-full cursor-pointer accent-[#1448a8]"
          />
          <div className="flex justify-between font-mono text-[11px]" style={{ color: 'var(--ink-muted)' }}>
            <span>{formatTime(currentTime)}</span>
            <span>{formatTime(duration)}</span>
          </div>
        </div>

        <button
          type="button"
          onClick={() => setRate((r) => (r === 1 ? 1.25 : r === 1.25 ? 1.5 : r === 1.5 ? 2 : 1))}
          className="h-7 rounded border px-2 font-mono text-xs"
          style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink-secondary)' }}
          title="切换倍速"
        >
          {rate}x
        </button>

        <button
          type="button"
          onClick={() => setShowSegments((v) => !v)}
          className="h-7 rounded border px-2 text-xs"
          style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink-secondary)' }}
        >
          分段 ({manifest.segments.length})
        </button>

        <button
          type="button"
          disabled={generating}
          onClick={() => void handleGenerate(true)}
          title="重新合成音频"
          className="inline-flex h-7 w-7 items-center justify-center rounded border hover:opacity-80 disabled:opacity-50"
          style={{ borderColor: 'var(--border-strong)', backgroundColor: 'var(--bg-sheet)', color: 'var(--ink-muted)' }}
        >
          {generating ? <Loader2 className="h-3.5 w-3.5 animate-spin" /> : <RefreshCw className="h-3.5 w-3.5" />}
        </button>
      </div>

      {error && (
        <p className="mt-2 text-xs" style={{ color: 'var(--danger)' }}>
          {error}
        </p>
      )}

      {showSegments && manifest.segments.length > 0 && (
        <div className="mt-2.5 max-h-48 space-y-1 overflow-y-auto border-t pt-2" style={{ borderColor: 'var(--border)' }}>
          {manifest.segments.map((seg) => (
            <button
              key={seg.index}
              type="button"
              onClick={() => jumpToSegment(seg.index)}
              className="flex w-full items-start justify-between gap-2 rounded px-2 py-1 text-left text-xs transition-colors hover:opacity-80"
              style={{ backgroundColor: 'var(--bg-sheet)', color: 'var(--ink-secondary)' }}
            >
              <span className="line-clamp-1">
                <strong className="mr-1.5" style={{ color: 'var(--ink)' }}>
                  {seg.index + 1}. {seg.heading}
                </strong>
                {seg.text}
              </span>
              <span className="shrink-0 font-mono text-[11px]" style={{ color: 'var(--ink-muted)' }}>
                {formatTime(seg.duration_sec)}
              </span>
            </button>
          ))}
        </div>
      )}
    </div>
  );
}
