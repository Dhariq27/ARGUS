import { useEffect, useMemo, useRef, useState } from 'react';
import { Link } from 'react-router-dom';
import { ArrowRight, BellRing, FileSearch, RefreshCw } from 'lucide-react';
import { api } from '../api/client';
import { useAuth } from '../auth/AuthContext';
import { useConnectivity } from '../components/Shell';
import { Card, Empty, ErrorNote, Loading, Meter, Risk, Severity, Status, Strength } from '../components/ui';
import { useApi } from '../hooks/useApi';
import { useRefresh } from '../hooks/useOnline';
import type { MyCase } from '../types';
import { fmtAgo, fmtMoney, fmtScore, parseUtc } from '../utils/format';

type Filter = 'active' | 'new' | 'escalated' | 'closed';
type Sort = 'priority' | 'risk' | 'exposure' | 'future' | 'assigned';

const FILTERS: { key: Filter; label: string; test: (c: MyCase) => boolean }[] = [
  { key: 'active', label: 'Active', test: (c) => c.status !== 'CLOSED' },
  { key: 'new', label: 'New', test: (c) => c.is_new && c.status !== 'CLOSED' },
  { key: 'escalated', label: 'Escalated', test: (c) => c.status === 'ESCALATED' },
  { key: 'closed', label: 'Closed', test: (c) => c.status === 'CLOSED' },
];
const SORTS: { key: Sort; label: string; value: (c: MyCase) => number }[] = [
  { key: 'priority', label: 'Priority', value: (c) => c.priority_score },
  { key: 'risk', label: 'Risk score', value: (c) => c.risk_score },
  { key: 'exposure', label: 'Exposure', value: (c) => c.potential_exposure },
  { key: 'future', label: '90-day risk', value: (c) => c.future_risk_90 },
  { key: 'assigned', label: 'Recently assigned', value: (c) => (c.assigned_at ? parseUtc(c.assigned_at).getTime() : 0) },
];

export default function MyCases() {
  const { investigator } = useAuth();
  const { online, reconnects } = useConnectivity();
  const cases = useApi(() => api.myCases(), [reconnects]);
  const [filter, setFilter] = useState<Filter>('active');
  const [sort, setSort] = useState<Sort>('priority');
  const [arrived, setArrived] = useState<string[]>([]);
  const [refreshing, setRefreshing] = useState(false);
  const known = useRef<Set<string> | null>(null);

  useRefresh(() => cases.reload(true), 45000);

  // Announce cases the admin assigned while the app was open.
  useEffect(() => {
    const ids = (cases.data?.items ?? []).map((c) => c.case_id);
    if (!cases.data) return;
    if (known.current) {
      const fresh = ids.filter((id) => !known.current!.has(id));
      if (fresh.length) setArrived(fresh);
    }
    known.current = new Set(ids);
  }, [cases.data]);

  const items = cases.data?.items ?? [];
  const counts = Object.fromEntries(FILTERS.map((f) => [f.key, items.filter(f.test).length])) as Record<Filter, number>;
  const list = useMemo(() => {
    const f = FILTERS.find((x) => x.key === filter)!;
    const s = SORTS.find((x) => x.key === sort)!;
    return items.filter(f.test).sort((a, b) => s.value(b) - s.value(a));
  }, [items, filter, sort]);
  // "Start here": the highest-priority active case that still has evidence to review.
  const startHere = useMemo(() => [...items].filter((c) => c.status !== 'CLOSED')
    .sort((a, b) => b.priority_score - a.priority_score)
    .find((c) => c.progress.reviewed < c.progress.total) ?? null, [items]);

  const firstName = investigator?.name.split(' ')[0] ?? '';
  return (
    <div className="space-y-4">
      <div className="flex items-end justify-between gap-3">
        <div>
          <h1 className="text-lg font-semibold text-ink">My cases</h1>
          <p className="text-xs text-muted">
            {firstName ? `${firstName}, ` : ''}{counts.active} active case{counts.active === 1 ? '' : 's'} assigned to you
            {counts.new ? `, ${counts.new} new` : ''}.
          </p>
        </div>
        <button onClick={async () => { setRefreshing(true); await cases.refresh(); setRefreshing(false); }}
          disabled={!online || refreshing} aria-busy={refreshing} aria-label="Refresh cases"
          className="inline-flex min-h-9 items-center gap-1 rounded border border-rule bg-white px-2.5 py-1.5 text-xs text-ink disabled:opacity-50">
          <RefreshCw className={`size-3.5 ${refreshing || cases.loading ? 'animate-spin' : ''}`} />{refreshing ? 'Refreshing…' : 'Refresh'}
        </button>
      </div>

      {arrived.length > 0 && (
        <div className="flex items-center gap-2 rounded-lg border border-steel/30 bg-steel-50 px-3 py-2 text-sm text-steel" role="status">
          <BellRing className="size-4 shrink-0" />
          <span className="flex-1">New case{arrived.length > 1 ? 's' : ''} assigned to you: <span className="id">{arrived.join(', ')}</span></span>
          <button className="text-xs underline" onClick={() => setArrived([])}>Dismiss</button>
        </div>
      )}

      {startHere && filter === 'active' && (
        <Link to={`/cases/${startHere.case_id}`}
          className="flex items-center gap-3 rounded-lg border border-ink/15 bg-white p-3 transition-colors hover:border-ink/40">
          <span className="grid size-9 shrink-0 place-items-center rounded-full bg-steel text-white"><FileSearch className="size-4" /></span>
          <span className="min-w-0 flex-1">
            <span className="block text-[11px] font-medium uppercase tracking-wide text-muted">Start here</span>
            <span className="block truncate text-sm text-ink"><span className="id">{startHere.case_id}</span> · {startHere.entity_name}</span>
            <span className="block text-xs text-muted">Highest priority with {startHere.progress.total - startHere.progress.reviewed} evidence item(s) still to review</span>
          </span>
          <ArrowRight className="size-4 shrink-0 text-muted" />
        </Link>
      )}

      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="no-scrollbar -mx-1 flex min-w-0 max-w-full gap-1 overflow-x-auto px-1" role="tablist" aria-label="Filter cases">
          {FILTERS.map((f) => (
            <button key={f.key} role="tab" aria-selected={filter === f.key} onClick={() => setFilter(f.key)}
              className={`shrink-0 rounded-full border px-3 py-1 text-xs ${filter === f.key ? 'border-steel bg-steel text-white' : 'border-rule bg-white text-ink'}`}>
              {f.label} <span className="num opacity-70">{counts[f.key]}</span>
            </button>
          ))}
        </div>
        <label className="flex items-center gap-1.5 text-xs text-muted">
          Sort
          <select value={sort} onChange={(e) => setSort(e.target.value as Sort)} className="min-h-9 rounded border border-rule bg-white px-2 py-1 text-xs text-ink">
            {SORTS.map((s) => <option key={s.key} value={s.key}>{s.label}</option>)}
          </select>
        </label>
      </div>

      {cases.loading && !cases.data ? <Loading label="Loading your cases" />
        : cases.error && !cases.data ? <ErrorNote message={cases.error} onRetry={() => cases.reload()} />
        : items.length === 0 ? (
          <Card><Empty title="No cases assigned to you yet"
            body={`When an administrator assigns a case to ${investigator?.name ?? 'you'}, it appears here automatically.`} /></Card>
        ) : list.length === 0 ? (
          <Card><Empty title="Nothing in this view" body="Try another filter." /></Card>
        ) : (
          <ul className="grid grid-cols-1 gap-3 md:grid-cols-2">
            {list.map((c) => <li key={c.case_id} className="min-w-0"><CaseCard c={c} /></li>)}
          </ul>
        )}
      {cases.error && cases.data && <p className="text-xs text-muted">Couldn't refresh: {cases.error}</p>}
    </div>
  );
}

function CaseCard({ c }: { c: MyCase }) {
  const { reviewed, total } = c.progress;
  return (
    <Link to={`/cases/${c.case_id}`}
      className={`block rounded-lg border bg-white p-3.5 transition-colors hover:border-ink/40 ${c.is_new ? 'border-steel/50' : 'border-rule'}`}>
      <div className="flex items-start justify-between gap-2">
        <div className="min-w-0">
          <div className="flex flex-wrap items-center gap-1.5">
            <span className="id text-[13px] font-medium text-ink">{c.case_id}</span>
            {c.is_new && <span className="rounded bg-steel px-1.5 py-px text-[10px] font-semibold uppercase tracking-wide text-white">New</span>}
            <Status status={c.status} />
            {c.status === 'CLOSED' && c.reopen_status === 'PENDING' && <span className="rounded bg-med-50 px-1.5 py-px text-[10px] font-medium text-med">Reopen requested</span>}
            {c.status === 'CLOSED' && c.reopen_status === 'REJECTED' && <span className="rounded bg-crit-50 px-1.5 py-px text-[10px] font-medium text-crit">Reopen rejected</span>}
          </div>
          <p className="mt-0.5 truncate text-[14px] text-text">{c.entity_name}</p>
          <p className="text-xs text-muted">
            {c.entity_type === 'NETWORK' ? `Network of ${c.provider_ids.length} providers` : c.specialty}
            {c.assigned_at && ` · assigned ${fmtAgo(c.assigned_at)}`}
          </p>
        </div>
        <div className="text-center">
          <Risk score={c.risk_score} size="lg" />
          <p className="mt-0.5 text-[10px] text-muted">risk</p>
        </div>
      </div>
      <dl className="mt-3 grid grid-cols-3 gap-2 text-xs min-[420px]:grid-cols-5 md:grid-cols-3 lg:grid-cols-5">
        <div><dt className="text-muted">Priority</dt><dd className="num font-medium text-ink">{fmtScore(c.priority_score)}</dd></div>
        <div><dt className="text-muted">Exposure</dt><dd className="num font-medium text-ink">{fmtMoney(c.potential_exposure, true)}</dd></div>
        <div><dt className="text-muted">90-day risk</dt><dd className="num font-medium text-ink">{fmtScore(c.future_risk_90)}</dd></div>
        <div><dt className="text-muted">Severity</dt><dd><Severity severity={c.severity} /></dd></div>
        <div><dt className="text-muted">Evidence</dt><dd><Strength strength={c.evidence_strength} /></dd></div>
      </dl>
      <div className="mt-3 flex items-center gap-2">
        <div className="flex-1"><Meter value={reviewed} max={Math.max(total, 1)} tone={reviewed === total && total ? 'low' : 'steel'} /></div>
        <span className="num shrink-0 text-[11px] text-muted">{reviewed}/{total} evidence reviewed{c.findings ? ` · ${c.findings} finding${c.findings > 1 ? 's' : ''}` : ''}</span>
      </div>
    </Link>
  );
}
