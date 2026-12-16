import type { ReactNode } from 'react';
import { CircleAlert, Database, LoaderCircle } from 'lucide-react';
import { riskBand, sentence, STATUS_LABELS } from '../utils/format';
import type { Severity, Strength } from '../types';

const BAND_CLASSES = {
  crit: 'bg-crit-50 text-crit border-crit/25',
  high: 'bg-high-50 text-high border-high/25',
  med: 'bg-med-50 text-med border-med/25',
  low: 'bg-low-50 text-low border-low/25',
} as const;

export function Panel({ title, action, children, className = '', bodyClass = 'p-4', subtitle }: {
  title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string; bodyClass?: string; subtitle?: ReactNode;
}) {
  return (
    <section className={`bg-white border border-rule rounded-lg shadow-[0_1px_2px_rgba(16,29,44,0.05)] ${className}`}>
      {(title || action) && (
        <header className="flex items-start justify-between gap-3 px-4 pt-3 pb-2 border-b border-rule">
          <div>
            {title && <h2 className="text-[13px] font-semibold text-ink">{title}</h2>}
            {subtitle && <p className="text-xs text-muted mt-0.5">{subtitle}</p>}
          </div>
          {action}
        </header>
      )}
      <div className={bodyClass}>{children}</div>
    </section>
  );
}

export function RiskScore({ score, size = 'sm' }: { score: number | null | undefined; size?: 'sm' | 'lg' }) {
  const band = riskBand(score);
  if (size === 'lg') {
    return (
      <span className={`num inline-flex items-baseline gap-0.5 font-semibold ${BAND_CLASSES[band].split(' ')[1]}`}>
        <span className="text-4xl leading-none">{score === null || score === undefined ? '–' : Math.round(score)}</span>
        <span className="text-sm text-muted font-normal">/100</span>
      </span>
    );
  }
  return (
    <span className={`num inline-flex min-w-9 justify-center rounded border px-1.5 py-px text-xs font-semibold ${BAND_CLASSES[band]}`}>
      {score === null || score === undefined ? '–' : Math.round(score)}
    </span>
  );
}

export function SeverityBadge({ severity }: { severity: Severity | string }) {
  const map: Record<string, keyof typeof BAND_CLASSES> = { CRITICAL: 'crit', HIGH: 'high', MEDIUM: 'med', LOW: 'low' };
  const band = map[severity] ?? 'low';
  return (
    <span className={`inline-flex items-center gap-1 rounded border px-1.5 py-px text-xs font-medium ${BAND_CLASSES[band]}`}>
      <span className="size-1.5 rounded-full bg-current" aria-hidden />
      {sentence(severity)}
    </span>
  );
}

export function StrengthBadge({ strength }: { strength: Strength | string | null }) {
  const filled = strength === 'HIGH' ? 3 : strength === 'MEDIUM' ? 2 : 1;
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-text" title={`Evidence strength: ${strength}`}>
      <span className="inline-flex gap-0.5" aria-hidden>
        {[0, 1, 2].map((i) => (
          <span key={i} className={`h-2.5 w-1 rounded-sm ${i < filled ? 'bg-ink' : 'bg-rule'}`} />
        ))}
      </span>
      {strength ? sentence(strength) : '–'}
    </span>
  );
}

export function StatusPill({ status }: { status: string }) {
  const tone = status === 'ESCALATED' ? 'bg-ink text-white border-ink'
    : status === 'CLOSED' ? 'bg-paper text-muted border-rule'
      : status === 'NEW' ? 'bg-steel-50 text-steel border-steel/30'
        : 'bg-white text-text border-rule';
  return <span className={`inline-flex rounded-full border px-2 py-px text-xs ${tone}`}>{STATUS_LABELS[status] ?? status}</span>;
}

export function Button({ children, variant = 'secondary', className = '', ...props }:
  React.ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'secondary' | 'ghost' | 'danger' }) {
  const v = {
    primary: 'bg-steel text-white hover:bg-steel-dark border-steel shadow-sm',
    secondary: 'bg-white text-ink hover:bg-steel-50 hover:border-steel/30 border-rule',
    ghost: 'bg-transparent text-steel hover:bg-steel-50 border-transparent',
    danger: 'bg-white text-crit hover:bg-crit-50 border-crit/30',
  }[variant];
  return (
    <button
      {...props}
      className={`inline-flex items-center justify-center gap-1.5 rounded border px-3 py-1.5 text-[13px] font-medium
        transition-colors disabled:opacity-50 disabled:cursor-not-allowed ${v} ${className}`}
    >
      {children}
    </button>
  );
}

export function Loading({ label = 'Loading' }: { label?: string }) {
  return (
    <div className="flex items-center gap-2 p-6 text-sm text-muted" role="status">
      <LoaderCircle className="size-4 animate-spin" aria-hidden /> {label}…
    </div>
  );
}

export function ErrorState({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex items-start gap-3 rounded-md border border-crit/25 bg-crit-50 p-4 text-sm text-crit" role="alert">
      <CircleAlert className="mt-0.5 size-4 shrink-0" aria-hidden />
      <div className="flex-1">
        <p className="font-medium">{message}</p>
        {onRetry && <button className="mt-1 underline underline-offset-2" onClick={onRetry}>Try again</button>}
      </div>
    </div>
  );
}

export function EmptyState({ title, body, action }: { title: string; body?: ReactNode; action?: ReactNode }) {
  return (
    <div className="flex flex-col items-center justify-center gap-2 px-6 py-14 text-center">
      <Database className="size-6 text-muted" aria-hidden />
      <p className="font-medium text-ink">{title}</p>
      {body && <p className="max-w-md text-sm text-muted">{body}</p>}
      {action && <div className="mt-2">{action}</div>}
    </div>
  );
}

export function Field({ label, children }: { label: string; children: ReactNode }) {
  return (
    <label className="flex flex-col gap-1 text-xs text-muted">
      {label}
      {children}
    </label>
  );
}

export const inputClass =
  'h-8 rounded-md border border-rule bg-white px-2 text-[13px] text-text transition-shadow focus:border-steel focus:outline-none focus:ring-2 focus:ring-steel/15 disabled:bg-paper disabled:text-muted';

/** Horizontal stacked bar showing how weighted components add up to the final score. */
export function CompositionBar({ parts, total }: {
  parts: { label: string; value: number; color: string }[]; total: number;
}) {
  const sum = parts.reduce((a, p) => a + p.value, 0) || 1;
  return (
    <div>
      <div className="flex h-2.5 w-full overflow-hidden rounded-sm bg-paper" role="img"
        aria-label={parts.map((p) => `${p.label} ${p.value.toFixed(0)}`).join(', ')}>
        {parts.map((p) => (
          <div key={p.label} style={{ width: `${(p.value / Math.max(sum, total)) * 100}%`, background: p.color }}
            title={`${p.label}: ${p.value.toFixed(1)} weighted points`} />
        ))}
      </div>
    </div>
  );
}

export function Meter({ value, max = 100, tone = 'ink' }: { value: number; max?: number; tone?: 'ink' | 'steel' | 'crit' }) {
  const color = tone === 'crit' ? 'bg-crit' : tone === 'steel' ? 'bg-steel' : 'bg-ink';
  return (
    <div className="h-1.5 w-full rounded-sm bg-paper">
      <div className={`h-1.5 rounded-sm ${color}`} style={{ width: `${Math.min(100, (value / max) * 100)}%` }} />
    </div>
  );
}
