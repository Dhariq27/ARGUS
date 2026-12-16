import { useMemo, useState } from 'react';
import { useNavigate, useSearchParams } from 'react-router-dom';
import { ArrowDown, ArrowUp, Network as NetworkIcon, RefreshCw } from 'lucide-react';
import { PageHeader } from '../layouts/AppLayout';
import {
  Button, EmptyState, ErrorState, Field, inputClass, Loading, Panel, RiskScore, SeverityBadge, StatusPill, StrengthBadge,
} from '../components/ui';
import { useApi } from '../hooks/useApi';
import { api } from '../services/api';
import { fmtInt, fmtMoney, ruleLabel } from '../utils/format';
import { LoadDemoButton } from './Dashboard';

type SortKey = 'priority' | 'risk' | 'exposure' | 'future_risk' | 'member_impact';

const EMPTY = { severity: '', evidence_strength: '', status: '', specialty: '', provider: '', facility: '', location: '',
  min_risk: '', date_from: '', date_to: '', search: '', entity_type: '' };

export default function SiuQueue() {
  const nav = useNavigate();
  const [params, setParams] = useSearchParams();
  const [filters, setFilters] = useState({ ...EMPTY, severity: params.get('severity') ?? '' });
  const [sort, setSort] = useState<SortKey>((params.get('sort') as SortKey) || 'priority');
  const [order, setOrder] = useState<'desc' | 'asc'>('desc');
  const [recommended, setRecommended] = useState(params.get('recommended') === '1');
  const opts = useApi(() => api.caseFilters(), []);
  const query = useMemo(() => ({ ...filters, sort, order, recommended_only: recommended }), [filters, sort, order, recommended]);
  const cases = useApi(() => api.cases(query), [JSON.stringify(query)]);
  const reopen = useApi(() => api.reopenRequests({ status: 'PENDING' }), []);

  const set = (k: keyof typeof EMPTY, v: string) => setFilters((f) => ({ ...f, [k]: v }));
  const sortBy = (k: SortKey) => {
    if (k === sort) setOrder(order === 'desc' ? 'asc' : 'desc');
    else { setSort(k); setOrder('desc'); }
    setParams((p) => { p.set('sort', k); return p; }, { replace: true });
  };
  const SortHead = ({ k, children, right }: { k: SortKey; children: React.ReactNode; right?: boolean }) => (
    <th className={`px-2 py-2 font-medium ${right ? 'text-right' : ''}`} aria-sort={sort === k ? (order === 'desc' ? 'descending' : 'ascending') : 'none'}>
      <button className={`inline-flex items-center gap-1 hover:text-ink ${sort === k ? 'text-ink' : ''}`} onClick={() => sortBy(k)}>
        {children}
        {sort === k && (order === 'desc' ? <ArrowDown className="size-3" /> : <ArrowUp className="size-3" />)}
      </button>
    </th>
  );

  if (cases.error?.includes('No analysis')) {
    return <><PageHeader title="SIU queue" /><Panel><EmptyState title="No cases yet" body="Run an analysis to populate the queue."
      action={<LoadDemoButton onDone={cases.reload} />} /></Panel></>;
  }
  const o = opts.data;
  const items = cases.data?.items ?? [];
  const totalExposure = items.reduce((a, c) => a + c.potential_exposure, 0);
  return (
    <>
      <PageHeader title="SIU queue"
        description="Cases ranked by priority: risk, potential exposure, member impact, severity, evidence strength and predicted 90-day risk. Click a case to open the investigation workbench."
        actions={(() => {
          const refreshing = !!cases.data && (cases.loading || opts.loading);
          return (
            <Button onClick={() => { cases.reload(); opts.reload(); reopen.reload(); }} disabled={refreshing} aria-busy={refreshing}>
              <RefreshCw className={`size-3.5 ${refreshing ? 'animate-spin' : ''}`} aria-hidden /> {refreshing ? 'Refreshing…' : 'Refresh'}
            </Button>
          );
        })()} />

      <Panel className="mb-4" bodyClass="p-3">
        <div className="grid grid-cols-2 gap-2 md:grid-cols-4 xl:grid-cols-7">
          <Field label="Search">
            <input className={inputClass} placeholder="Case, provider or name" value={filters.search}
              onChange={(e) => set('search', e.target.value)} />
          </Field>
          <Field label="Minimum risk">
            <select className={inputClass} value={filters.min_risk} onChange={(e) => set('min_risk', e.target.value)}>
              <option value="">Any</option><option value="50">50+</option><option value="70">70+ (high)</option><option value="85">85+ (critical)</option>
            </select>
          </Field>
          <Field label="Severity">
            <select className={inputClass} value={filters.severity} onChange={(e) => set('severity', e.target.value)}>
              <option value="">Any</option>{['CRITICAL', 'HIGH', 'MEDIUM', 'LOW'].map((s) => <option key={s} value={s}>{s.charAt(0) + s.slice(1).toLowerCase()}</option>)}
            </select>
          </Field>
          <Field label="Evidence strength">
            <select className={inputClass} value={filters.evidence_strength} onChange={(e) => set('evidence_strength', e.target.value)}>
              <option value="">Any</option><option value="HIGH">High</option><option value="MEDIUM">Medium</option><option value="LOW">Low</option>
            </select>
          </Field>
          <Field label="Case status">
            <select className={inputClass} value={filters.status} onChange={(e) => set('status', e.target.value)}>
              <option value="">Any</option>
              {['NEW', 'ASSIGNED', 'UNDER_REVIEW', 'ESCALATED', 'MONITORING', 'CLOSED', 'REOPENED'].map((s) => <option key={s} value={s}>{s.replace('_', ' ').toLowerCase()}</option>)}
            </select>
          </Field>
          <Field label="Specialty">
            <select className={inputClass} value={filters.specialty} onChange={(e) => set('specialty', e.target.value)}>
              <option value="">Any</option>{o?.specialties.map((s) => <option key={s}>{s}</option>)}
            </select>
          </Field>
          <Field label="Entity">
            <select className={inputClass} value={filters.entity_type} onChange={(e) => set('entity_type', e.target.value)}>
              <option value="">Providers and networks</option><option value="PROVIDER">Providers</option><option value="NETWORK">Networks</option>
            </select>
          </Field>
          <Field label="Provider">
            <select className={inputClass} value={filters.provider} onChange={(e) => set('provider', e.target.value)}>
              <option value="">Any</option>{o?.providers.map((s) => <option key={s}>{s}</option>)}
            </select>
          </Field>
          <Field label="Facility">
            <select className={inputClass} value={filters.facility} onChange={(e) => set('facility', e.target.value)}>
              <option value="">Any</option>{o?.facilities.map((s) => <option key={s}>{s}</option>)}
            </select>
          </Field>
          <Field label="Location">
            <select className={inputClass} value={filters.location} onChange={(e) => set('location', e.target.value)}>
              <option value="">Any</option>{o?.locations.map((s) => <option key={s}>{s}</option>)}
            </select>
          </Field>
          <Field label="First signal from">
            <input type="date" className={inputClass} value={filters.date_from} onChange={(e) => set('date_from', e.target.value)} />
          </Field>
          <Field label="First signal to">
            <input type="date" className={inputClass} value={filters.date_to} onChange={(e) => set('date_to', e.target.value)} />
          </Field>
          <label className="col-span-2 flex items-end gap-2 pb-1.5 text-[13px] text-text">
            <input type="checkbox" checked={recommended} onChange={(e) => setRecommended(e.target.checked)} className="size-4 accent-ink" />
            Only cases recommended for this week's SIU capacity
          </label>
        </div>
        <div className="mt-2 flex items-center justify-between text-xs text-muted">
          <span className="num">{fmtInt(cases.data?.total ?? 0)} cases, {fmtMoney(totalExposure, true)} potential exposure</span>
          <button className="text-steel hover:underline" onClick={() => { setFilters(EMPTY); setRecommended(false); }}>Reset filters</button>
        </div>
      </Panel>

      {!!reopen.data?.items.length && (
        <p className="mb-4 rounded-md border border-med/30 bg-med-50 px-3 py-2 text-sm text-med" role="status">
          Reopen requests awaiting review:{' '}
          {reopen.data.items.map((r, i) => (
            <span key={r.request_id}>{i > 0 && ', '}
              <button className="id underline underline-offset-2" onClick={() => nav(`/cases/${r.case_id}`)}>{r.case_id}</button> ({r.requested_by})
            </span>
          ))}. Open a case to approve or reject.
        </p>
      )}
      {cases.error && !cases.error.includes('No analysis') && <ErrorState message={cases.error} onRetry={cases.reload} />}
      {cases.loading && !cases.data ? <Loading label="Loading cases" /> : (
        <Panel bodyClass="p-0 overflow-x-auto">
          {items.length === 0 ? <EmptyState title="No cases match these filters" body="Widen the filters or reset them." /> : (
            <table className="w-full min-w-[1080px] text-[13px]">
              <thead className="text-left text-xs text-muted">
                <tr className="border-b border-rule bg-paper/60">
                  <th className="px-4 py-2 font-medium">Case ID</th>
                  <th className="px-2 py-2 font-medium">Entity</th>
                  <SortHead k="risk">Risk</SortHead>
                  <SortHead k="future_risk">90-day risk</SortHead>
                  <SortHead k="exposure" right>Potential exposure</SortHead>
                  <SortHead k="member_impact" right>Member impact</SortHead>
                  <th className="px-2 py-2 font-medium">Severity</th>
                  <th className="px-2 py-2 font-medium">Evidence</th>
                  <th className="px-2 py-2 font-medium">Status</th>
                  <SortHead k="priority" right>Priority</SortHead>
                </tr>
              </thead>
              <tbody>
                {items.map((c) => (
                  <tr key={c.case_id} tabIndex={0}
                    className="cursor-pointer border-b border-rule/70 last:border-0 hover:bg-steel-50/50 focus:bg-steel-50/60"
                    onClick={() => nav(`/cases/${c.case_id}`)} onKeyDown={(e) => { if (e.key === 'Enter') nav(`/cases/${c.case_id}`); }}>
                    <td className="px-4 py-2 align-top">
                      <span className="id text-steel">{c.case_id}</span>
                      {c.recommended_this_week && <p className="mt-0.5 text-[11px] text-ink">Recommended this week</p>}
                    </td>
                    <td className="px-2 py-2 align-top">
                      <span className="inline-flex items-center gap-1 text-ink">
                        {c.entity_type === 'NETWORK' && <NetworkIcon className="size-3.5" aria-label="Network" />}
                        <span className="truncate max-w-72">{c.entity_name}</span>
                      </span>
                      <p className="text-[11px] text-muted truncate max-w-80">{c.categories.map(ruleLabel).join(', ') || 'Pattern signals'}</p>
                    </td>
                    <td className="px-2 py-2 align-top"><RiskScore score={c.risk_score} /></td>
                    <td className="px-2 py-2 align-top"><RiskScore score={c.future_risk_90} /></td>
                    <td className="num px-2 py-2 text-right align-top">{fmtMoney(c.potential_exposure)}</td>
                    <td className="num px-2 py-2 text-right align-top">{fmtInt(c.member_impact)}</td>
                    <td className="px-2 py-2 align-top"><SeverityBadge severity={c.severity} /></td>
                    <td className="px-2 py-2 align-top"><StrengthBadge strength={c.evidence_strength} /></td>
                    <td className="px-2 py-2 align-top"><StatusPill status={c.status} /></td>
                    <td className="num px-4 py-2 text-right align-top font-semibold text-ink">{c.priority_score.toFixed(0)}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </Panel>
      )}
    </>
  );
}
