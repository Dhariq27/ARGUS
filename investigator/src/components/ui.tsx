import type { ButtonHTMLAttributes, ReactNode } from 'react';
import { CircleAlert, LoaderCircle, X } from 'lucide-react';
import { fmtScore, riskBand, statusLabel } from '../utils/format';

const BAND: Record<string, string> = {
  crit: 'bg-crit-50 text-crit border-crit/25', high: 'bg-high-50 text-high border-high/25',
  med: 'bg-med-50 text-med border-med/25', low: 'bg-low-50 text-low border-low/25',
};

export function Card({ title, action, children, className = '', bodyClass = 'p-4' }: {
  title?: ReactNode; action?: ReactNode; children: ReactNode; className?: string; bodyClass?: string;
}) {
  return (
    <section className={`rounded-lg border border-rule bg-white shadow-[0_1px_2px_rgba(16,29,44,0.05)] ${className}`}>
      {(title || action) && (
        <header className="flex items-center justify-between gap-2 border-b border-rule px-4 py-2.5">
          <h2 className="text-[13px] font-semibold text-ink">{title}</h2>
          {action}
        </header>
      )}
      <div className={bodyClass}>{children}</div>
    </section>
  );
}

export function Risk({ score, size = 'sm' }: { score: number | null | undefined; size?: 'sm' | 'lg' }) {
  const cls = size === 'lg' ? 'min-w-12 px-2 py-1 text-xl' : 'min-w-8 px-1.5 py-0.5 text-[13px]';
  return <span className={`num inline-flex justify-center rounded border font-semibold ${BAND[riskBand(score)]} ${cls}`}>{fmtScore(score)}</span>;
}

const SEV: Record<string, string> = { CRITICAL: 'crit', HIGH: 'high', MEDIUM: 'med', LOW: 'low' };
export function Severity({ severity }: { severity: string }) {
  return (
    <span className={`inline-flex items-center gap-1 rounded border px-1.5 py-px text-[11px] font-medium ${BAND[SEV[severity] ?? 'low']}`}>
      {severity.charAt(0) + severity.slice(1).toLowerCase()}
    </span>
  );
}

export function Strength({ strength }: { strength: string | null }) {
  const n = strength === 'HIGH' ? 3 : strength === 'MEDIUM' ? 2 : 1;
  return (
    <span className="inline-flex items-center gap-1.5 text-xs text-text" title="Evidence strength">
      <span className="flex items-end gap-px" aria-hidden>
        {[1, 2, 3].map((i) => <span key={i} className={`w-1 rounded-sm ${i <= n ? 'bg-ink' : 'bg-rule'}`} style={{ height: 4 + i * 3 }} />)}
      </span>
      {strength ? strength.charAt(0) + strength.slice(1).toLowerCase() : '–'}
    </span>
  );
}

const STATUS_TONE: Record<string, string> = {
  NEW: 'bg-steel-50 text-steel', ASSIGNED: 'bg-steel-50 text-steel', UNDER_REVIEW: 'bg-med-50 text-med',
  MONITORING: 'bg-low-50 text-low', ESCALATED: 'bg-crit-50 text-crit', CLOSED: 'bg-paper text-muted',
  REOPENED: 'bg-steel-50 text-steel',
};
export function Status({ status }: { status: string }) {
  return <span className={`inline-flex rounded-full px-2 py-px text-[11px] font-medium ${STATUS_TONE[status] ?? 'bg-paper text-muted'}`}>{statusLabel(status)}</span>;
}

export function Button({ children, variant = 'secondary', className = '', ...props }:
  ButtonHTMLAttributes<HTMLButtonElement> & { variant?: 'primary' | 'secondary' | 'danger' | 'ghost' }) {
  const v = {
    primary: 'bg-steel text-white hover:bg-steel-dark border-steel shadow-sm',
    secondary: 'bg-white text-ink hover:bg-steel-50 hover:border-steel/30 border-rule',
    danger: 'bg-white text-crit hover:bg-crit-50 border-crit/40',
    ghost: 'bg-transparent text-steel hover:bg-steel-50 border-transparent',
  }[variant];
  return (
    <button {...props}
      className={`inline-flex min-h-10 items-center justify-center gap-1.5 rounded border px-3 text-[13px] font-medium transition-colors disabled:cursor-not-allowed disabled:opacity-50 sm:min-h-9 ${v} ${className}`}>
      {children}
    </button>
  );
}

export function Loading({ label = 'Loading' }: { label?: string }) {
  return <p className="flex items-center gap-2 p-4 text-sm text-muted"><LoaderCircle className="size-4 animate-spin" />{label}…</p>;
}

export function ErrorNote({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <div className="flex items-start gap-2 rounded border border-crit/30 bg-crit-50 p-3 text-sm text-crit" role="alert">
      <CircleAlert className="mt-0.5 size-4 shrink-0" />
      <div className="flex-1">{message}</div>
      {onRetry && <button className="-my-2 px-2 py-2 text-xs font-medium underline" onClick={onRetry}>Retry</button>}
    </div>
  );
}

export function Empty({ title, body }: { title: string; body?: ReactNode }) {
  return (
    <div className="px-4 py-10 text-center">
      <p className="text-sm font-medium text-ink">{title}</p>
      {body && <div className="mx-auto mt-1 max-w-sm text-xs text-muted">{body}</div>}
    </div>
  );
}

export function Field({ label, children, hint }: { label: string; children: ReactNode; hint?: string }) {
  return (
    <label className="flex flex-col gap-1 text-xs text-muted">
      {label}
      {children}
      {hint && <span className="text-[11px]">{hint}</span>}
    </label>
  );
}

export const inputClass =
  'min-h-9 rounded-md border border-rule bg-white px-2.5 text-[14px] text-text transition-shadow focus:border-steel focus:outline-none focus:ring-2 focus:ring-steel/15 disabled:bg-paper disabled:text-muted';

export function Meter({ value, max = 100, tone = 'ink' }: { value: number; max?: number; tone?: 'ink' | 'steel' | 'low' }) {
  const pct = Math.max(0, Math.min(100, (value / max) * 100));
  const bg = { ink: 'bg-ink', steel: 'bg-steel', low: 'bg-low' }[tone];
  return <div className="h-1.5 w-full rounded-full bg-rule/70"><div className={`h-1.5 rounded-full ${bg}`} style={{ width: `${pct}%` }} /></div>;
}

/** Bottom sheet on phones, centred dialog on larger screens. */
export function Sheet({ title, onClose, children }: { title: string; onClose: () => void; children: ReactNode }) {
  return (
    <div className="fixed inset-0 z-40 flex items-end justify-center bg-ink/40 sm:items-center" onClick={onClose} role="presentation">
      <div role="dialog" aria-modal="true" aria-label={title} onClick={(e) => e.stopPropagation()}
        className="sheet safe-bottom max-h-[90vh] w-full overflow-y-auto rounded-t-xl bg-white sm:max-w-lg sm:rounded-xl">
        <div className="sticky top-0 flex items-center justify-between border-b border-rule bg-white px-4 py-3">
          <h2 className="text-sm font-semibold text-ink">{title}</h2>
          <button onClick={onClose} aria-label="Close" className="rounded p-1 text-muted hover:bg-paper"><X className="size-4" /></button>
        </div>
        <div className="p-4">{children}</div>
      </div>
    </div>
  );
}

export function Stat({ label, children }: { label: string; children: ReactNode }) {
  return <div><p className="text-[11px] text-muted">{label}</p><div className="num text-[15px] font-semibold text-ink">{children}</div></div>;
}
