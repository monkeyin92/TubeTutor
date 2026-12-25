import { Moon, Sun } from 'lucide-react';

interface ThemeToggleProps {
  dark: boolean;
  onToggle: () => void;
}

export function ThemeToggle({ dark, onToggle }: ThemeToggleProps) {
  return (
    <button
      type="button"
      onClick={onToggle}
      title={dark ? '切换到浅色模式' : '切换到深色模式'}
      className="inline-flex h-8 items-center gap-1.5 rounded-lg border px-2.5 text-[13px] font-medium transition-[background-color,border-color,color] duration-150"
      style={{
        borderColor: 'var(--border)',
        backgroundColor: 'var(--bg-sheet)',
        color: 'var(--ink-secondary)',
      }}
    >
      {dark ? <Sun className="h-3.5 w-3.5" /> : <Moon className="h-3.5 w-3.5" />}
      <span className="hidden sm:inline">{dark ? '浅色' : '深色'}</span>
    </button>
  );
}
