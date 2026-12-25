import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { Settings } from 'lucide-react';
import { HealthBadge } from './HealthBadge';
import { GitHubLink } from './GitHubLink';
import { ThemeToggle } from './ThemeToggle';
import type { HealthStatus } from '../types/course';

interface AppTopNavProps {
  health: HealthStatus | null;
  onRefreshHealth: (next?: HealthStatus) => void;
  dark: boolean;
  onToggleTheme: () => void;
  transparentTop?: boolean;
}

export function AppTopNav({
  health,
  onRefreshHealth,
  dark,
  onToggleTheme,
  transparentTop = false,
}: AppTopNavProps) {
  const [scrolled, setScrolled] = useState(false);

  useEffect(() => {
    if (!transparentTop) return;
    const onScroll = () => setScrolled(window.scrollY > 12);
    onScroll();
    window.addEventListener('scroll', onScroll, { passive: true });
    return () => window.removeEventListener('scroll', onScroll);
  }, [transparentTop]);

  const showSurface = !transparentTop || scrolled;

  return (
    <header
      className="sticky top-0 z-30 border-b transition-[background-color,border-color,backdrop-filter] duration-200"
      style={{
        borderColor: showSurface ? 'var(--border)' : 'transparent',
        backgroundColor: showSurface
          ? dark
            ? 'rgba(11, 15, 23, 0.82)'
            : 'rgba(246, 247, 249, 0.82)'
          : 'transparent',
        backdropFilter: showSurface ? 'blur(12px)' : 'none',
        WebkitBackdropFilter: showSurface ? 'blur(12px)' : 'none',
      }}
    >
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between gap-4 px-5 sm:px-6">
        <Link to="/" className="group flex shrink-0 items-center gap-3">
          <div
            className="flex h-9 w-9 items-center justify-center rounded-xl text-white transition-transform duration-200 group-hover:scale-[1.03]"
            style={{
              backgroundColor: 'var(--accent)',
              boxShadow: '0 4px 14px -4px rgba(20, 72, 168, 0.45)',
            }}
          >
            {/* Geometric open-monograph + play mark */}
            <svg width="20" height="20" viewBox="0 0 24 24" fill="none" aria-hidden="true">
              <path
                d="M4.5 6.5C4.5 5.67 5.17 5 6 5H10.5C11.33 5 12 5.67 12 6.5V19C12 18.17 11.33 17.5 10.5 17.5H6C5.17 17.5 4.5 16.83 4.5 16V6.5Z"
                stroke="currentColor"
                strokeWidth="1.9"
                strokeLinejoin="round"
              />
              <path
                d="M19.5 6.5C19.5 5.67 18.83 5 18 5H13.5C12.67 5 12 5.67 12 6.5V19C12 18.17 12.67 17.5 13.5 17.5H18C18.83 17.5 19.5 16.83 19.5 16V6.5Z"
                stroke="currentColor"
                strokeWidth="1.9"
                strokeLinejoin="round"
              />
              <path d="M14.7 9.4L17.4 11.2L14.7 13V9.4Z" fill="currentColor" />
            </svg>
          </div>
          <span
            className="font-serif text-[21px] font-bold tracking-[-0.02em]"
            style={{ color: 'var(--ink)' }}
          >
            TubeTutor
          </span>
        </Link>

        <nav className="flex shrink-0 items-center gap-2.5">
          <HealthBadge health={health} onRefresh={onRefreshHealth} />
          <Link
            to="/settings"
            className="inline-flex h-8 items-center gap-1.5 rounded-lg border px-3 text-[13px] font-medium transition-[border-color,color,background-color] duration-150 hover:opacity-90"
            style={{
              borderColor: 'var(--border-strong)',
              backgroundColor: 'var(--bg-sheet)',
              color: 'var(--ink-secondary)',
            }}
          >
            <Settings className="h-3.5 w-3.5" />
            <span className="hidden sm:inline">模型与设置</span>
          </Link>
          <GitHubLink variant="pill" />
          <ThemeToggle dark={dark} onToggle={onToggleTheme} />
        </nav>
      </div>
    </header>
  );
}
