import { NavLink, Outlet } from 'react-router-dom';
import { ChartColumn, FileUp, LayoutDashboard, ListChecks, Network, ShieldCheck, SlidersHorizontal, Stethoscope } from 'lucide-react';
import { useApi } from '../hooks/useApi';
import { api, CURRENT_USER } from '../services/api';

const NAV = [
  { to: '/', label: 'Dashboard', icon: LayoutDashboard, end: true },
  { to: '/data', label: 'Data upload', icon: FileUp },
  { to: '/queue', label: 'SIU queue', icon: ListChecks },
  { to: '/workbench', label: 'Investigation workbench', icon: Stethoscope },
  { to: '/networks', label: 'Network explorer', icon: Network },
  { to: '/analytics', label: 'Analytics', icon: ChartColumn },
  { to: '/rules', label: 'Custom rules', icon: SlidersHorizontal },
];

export default function AppLayout() {
  const health = useApi(() => api.health(), []);
  return (
    <div className="flex min-h-full">
      <aside className="hidden md:flex w-60 shrink-0 flex-col bg-ink text-white/85">
        <div className="flex items-center gap-2.5 px-5 pt-5 pb-6">
          <svg viewBox="0 0 32 32" className="size-7" aria-hidden>
            <path d="M16 2 4 7v8c0 7.5 5.1 13.4 12 15 6.9-1.6 12-7.5 12-15V7z" fill="#176B68" />
            <path d="M10 16h4l2-5 3 10 2-5h1" stroke="#fff" strokeWidth="1.8" fill="none" strokeLinejoin="round" />
          </svg>
          <div>
            <p className="font-semibold tracking-wide text-white leading-tight">ARGUS</p>
            <p className="text-[11px] text-white/55">Healthcare Fraud Intelligence</p>
          </div>
        </div>
        <nav className="flex flex-col gap-0.5 px-3" aria-label="Primary">
          {NAV.map(({ to, label, icon: Icon, end }) => (
            <NavLink key={to} to={to} end={end}
              className={({ isActive }) => `flex items-center gap-2.5 rounded px-3 py-2 text-[13px] transition-colors ${
                isActive ? 'bg-steel text-white font-medium shadow-sm' : 'hover:bg-white/8 hover:text-white'}`}>
              <Icon className="size-4" aria-hidden />
              {label}
            </NavLink>
          ))}
        </nav>
        <div className="mt-auto space-y-3 px-5 py-5 text-[11px] text-white/55">
          <div className="flex items-start gap-2 rounded border border-white/15 p-2.5 text-white/70">
            <ShieldCheck className="mt-0.5 size-3.5 shrink-0" aria-hidden />
            <span>Synthetic data only. Risk scores support human review; they are not fraud determinations.</span>
          </div>
          <p>Signed in as <span className="text-white/80">{CURRENT_USER}</span></p>
          <p>
            API {health.data ? (health.data.database ? 'connected' : 'degraded') : health.error ? 'unreachable' : '…'}
            {health.data && `, brief generator: ${health.data.llm_configured ? 'LLM' : 'template'}`}
          </p>
        </div>
      </aside>
      <div className="flex min-w-0 flex-1 flex-col">
        <header className="md:hidden flex items-center gap-2 overflow-x-auto bg-ink px-3 py-2 text-white">
          {NAV.map(({ to, label, end }) => (
            <NavLink key={to} to={to} end={end}
              className={({ isActive }) => `whitespace-nowrap rounded px-2 py-1 text-xs ${isActive ? 'bg-steel' : ''}`}>
              {label}
            </NavLink>
          ))}
        </header>
        <main className="min-w-0 flex-1 px-4 py-5 md:px-8 md:py-6">
          <Outlet />
        </main>
      </div>
    </div>
  );
}

export function PageHeader({ title, description, actions }: {
  title: string; description?: React.ReactNode; actions?: React.ReactNode;
}) {
  return (
    <div className="mb-5 flex flex-wrap items-end justify-between gap-3">
      <div>
        <h1 className="text-xl font-semibold text-ink">{title}</h1>
        {description && <p className="mt-0.5 max-w-3xl text-sm text-muted">{description}</p>}
      </div>
      {actions && <div className="flex flex-wrap gap-2">{actions}</div>}
    </div>
  );
}
