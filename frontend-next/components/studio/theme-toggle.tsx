'use client';

import { useEffect, useRef, useState } from 'react';
import { useTheme } from 'next-themes';
import { Sun, Moon, MoonStar, Waves, Sunset, Check, ChevronDown } from 'lucide-react';
import { cn } from '@/lib/utils';

const THEMES = [
  { value: 'light', label: 'Light', icon: Sun, swatch: 'from-amber-100 to-white' },
  { value: 'dark', label: 'Dark', icon: Moon, swatch: 'from-slate-600 to-slate-900' },
  { value: 'midnight', label: 'Midnight', icon: MoonStar, swatch: 'from-indigo-700 to-black' },
  { value: 'ocean', label: 'Ocean', icon: Waves, swatch: 'from-cyan-500 to-teal-900' },
  { value: 'sunset', label: 'Sunset', icon: Sunset, swatch: 'from-orange-500 to-rose-900' },
];

export function ThemeToggle() {
  const { theme, setTheme } = useTheme();
  const [mounted, setMounted] = useState(false);
  const [open, setOpen] = useState(false);
  const ref = useRef<HTMLDivElement>(null);

  useEffect(() => setMounted(true), []);

  useEffect(() => {
    function onClick(e: MouseEvent) {
      if (ref.current && !ref.current.contains(e.target as Node)) setOpen(false);
    }
    function onKey(e: KeyboardEvent) {
      if (e.key === 'Escape') setOpen(false);
    }
    document.addEventListener('mousedown', onClick);
    document.addEventListener('keydown', onKey);
    return () => {
      document.removeEventListener('mousedown', onClick);
      document.removeEventListener('keydown', onKey);
    };
  }, []);

  if (!mounted) {
    return <div className="h-9 w-24 animate-pulse rounded-lg bg-slate-200 dark:bg-slate-800" />;
  }

  const current = THEMES.find((t) => t.value === theme) || THEMES[1];
  const CurrentIcon = current.icon;

  return (
    <div className="relative" ref={ref}>
      <button
        type="button"
        onClick={() => setOpen((o) => !o)}
        title="Change theme"
        className="flex h-9 items-center gap-2 rounded-lg border border-slate-200 bg-white/80 px-2.5 text-sm font-medium text-slate-600 transition hover:bg-slate-100 dark:border-slate-800 dark:bg-slate-900/80 dark:text-slate-300 dark:hover:bg-slate-800"
      >
        <CurrentIcon className="h-4 w-4" />
        <span className="hidden md:inline">{current.label}</span>
        <ChevronDown className={cn('h-3.5 w-3.5 opacity-60 transition-transform', open && 'rotate-180')} />
      </button>

      {open && (
        <div className="absolute right-0 z-50 mt-2 w-44 overflow-hidden rounded-xl border border-slate-200 bg-white shadow-xl dark:border-slate-800 dark:bg-slate-900">
          <div className="border-b border-slate-200 px-3 py-1.5 text-[10px] font-semibold uppercase tracking-wider text-slate-400 dark:border-slate-800">
            Theme
          </div>
          {THEMES.map((t) => {
            const TIcon = t.icon;
            const active = t.value === theme;
            return (
              <button
                key={t.value}
                type="button"
                onClick={() => {
                  setTheme(t.value);
                  setOpen(false);
                }}
                className={cn(
                  'flex w-full items-center gap-2.5 px-3 py-2 text-left text-sm transition',
                  active
                    ? 'bg-emerald-500/10 text-emerald-600 dark:text-emerald-400'
                    : 'text-slate-600 hover:bg-slate-100 dark:text-slate-300 dark:hover:bg-slate-800'
                )}
              >
                <span className={cn('h-4 w-4 shrink-0 rounded-full bg-gradient-to-br ring-1 ring-black/10 dark:ring-white/10', t.swatch)} />
                <TIcon className="h-4 w-4 shrink-0" />
                <span className="flex-1">{t.label}</span>
                {active && <Check className="h-4 w-4 shrink-0" />}
              </button>
            );
          })}
        </div>
      )}
    </div>
  );
}