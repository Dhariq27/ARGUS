import { lazy, Suspense, useState } from 'react';
import { Link, useParams, useSearchParams } from 'react-router-dom';
import { ChevronLeft, Lightbulb, ShieldAlert } from 'lucide-react';
import { api, ApiError } from '../api/client';
import { useConnectivity } from '../components/Shell';
import { Button, Card, ErrorNote, Loading, Risk, Severity, Status, Strength } from '../components/ui';
import { useApi } from '../hooks/useApi';
import type { NextStep } from '../types';
import { fmtAgo, fmtMoney, recLabel } from '../utils/format';
import ActionSheet from './case/ActionSheet';
import BriefTab from './case/BriefTab';
import ClaimsTab from './case/ClaimsTab';
import EvidenceTab from './case/EvidenceTab';
import NotesTab from './case/NotesTab';
import { ReopenSheet, ReopenStatusCard } from './case/Reopen';
import Overview from './case/Overview';
import ProvidersTab from './case/ProvidersTab';
import TimelineTab from './case/TimelineTab';

const NetworkView = lazy(() => import('../components/NetworkView'));

const TABS = [
  ['overview', 'Overview'], ['evidence', 'Evidence'], ['claims', 'Claims'], ['providers', 'Providers'],
  ['network', 'Network'], ['timeline', 'Timeline'], ['brief', 'Brief'], ['findings', 'Findings & notes'],
] as const;
type Tab = (typeof TABS)[number][0];

export default function CaseWorkspace() {
  const { caseId = '' } = useParams();
  const [params, setParams] = useSearchParams();
  const tab = (TABS.some(([t]) => t === params.get('tab')) ? params.get('tab') : 'overview') as Tab;
  const { online, reconnects } = useConnectivity();
  const ws = useApi(() => api.workspace(caseId), [caseId, reconnects]);
  const evidence = useApi(() => api.evidence(caseId), [caseId, reconnects]);
  const [sheet, setSheet] = useState<string | null>(null);

  const go = (t: Tab, extra: Record<string, string> = {}) => {
    setParams({ tab: t, ...extra }, { replace: false });
    window.scrollTo({ top: 0 });
  };
  const refresh = () => ws.reload(true);

  if (ws.loading && !ws.data) return <Loading label="Opening case" />;
  if (ws.error && !ws.data) {
    const forbidden = ws.error.includes('not assigned to you');
    return (
      <div className="space-y-3">
        <Link to="/" className="inline-flex items-center gap-1 text-sm text-steel"><ChevronLeft className="size-4" />My cases</Link>
        <ErrorNote message={forbidden ? 'This case is no longer assigned to you. It may have been reassigned by an administrator.' : ws.error}
          onRetry={forbidden ? undefined : () => ws.reload()} />
      </div>
    );
  }
  const k = ws.data!;
  const closed = k.status === 'CLOSED';
  const latestReopen = k.reopen_requests[0];
  const reopenPending = latestReopen?.status === 'PENDING';
  const openStep = (s: NextStep) => {
    if (s.action) setSheet(s.action);
    else if (s.tab) go(s.tab as Tab, s.evidence_id ? { ev: s.evidence_id } : {});
  };

  return (
    <div className="space-y-4">
      <Link to="/" className="inline-flex items-center gap-1 text-sm text-steel"><ChevronLeft className="size-4" />My cases</Link>

      <Card bodyClass="p-4">
        <div className="flex items-start justify-between gap-3">
          <div className="min-w-0">
            <div className="flex flex-wrap items-center gap-1.5">
              <h1 className="id text-lg font-semibold text-ink">{k.case_id}</h1>
              <Status status={k.status} />
              {k.closure_outcome && <span className="text-xs text-muted">Outcome: {k.closure_outcome}</span>}
            </div>
            <p className="text-[15px] text-text">{k.entity_name}</p>
            <p className="text-xs text-muted">
              {k.entity_type === 'NETWORK' ? `Network of ${k.provider_ids.length} providers` : `${k.specialty ?? 'Provider'} · ${k.entity_id}`}
              {k.assigned_at && ` · assigned to you ${fmtAgo(k.assigned_at)}`}
            </p>
          </div>
          <div className="text-center"><Risk score={k.risk_score} size="lg" /><p className="mt-0.5 text-[10px] text-muted">risk</p></div>
        </div>
        <div className="mt-3 flex flex-wrap items-center gap-x-4 gap-y-1.5 text-xs">
          <Severity severity={k.severity} />
          <Strength strength={k.evidence_strength} />
          <span className="num text-text">{fmtMoney(k.potential_exposure)} exposure</span>
          <span className="num text-text">90-day risk {Math.round(k.future_risk_90)}</span>
        </div>
        <p className={`mt-3 flex items-start gap-1.5 rounded px-2.5 py-1.5 text-xs ${k.recommendation.startsWith('PRIORITIZE') ? 'bg-crit-50 text-crit' : k.recommendation.startsWith('REQUEST') ? 'bg-high-50 text-high' : 'bg-steel-50 text-steel'}`}>
          <ShieldAlert className="mt-px size-3.5 shrink-0" />
          <span><span className="font-semibold">System recommendation: {recLabel(k.recommendation)}.</span> You decide.</span>
        </p>
      </Card>

      {/* Closed: show a pending/rejected request (an approval belongs to an earlier closure). Reopened: show the approval. */}
      {latestReopen && ((closed && latestReopen.status !== 'APPROVED')
        || (k.status === 'REOPENED' && latestReopen.status === 'APPROVED')) && (
        <ReopenStatusCard r={latestReopen} />
      )}

      {k.next_steps.length > 0 && (
        <Card title={<span className="inline-flex items-center gap-1.5"><Lightbulb className="size-4" />Suggested next steps</span>} bodyClass="p-0">
          <ul>
            {k.next_steps.map((s) => (
              <li key={s.key} className="border-b border-rule/70 last:border-0">
                <button onClick={() => openStep(s)} disabled={!!s.action && (!online || (closed && s.action !== 'ADD_NOTE'))}
                  className="flex w-full items-start gap-2 px-4 py-2.5 text-left text-[13px] text-text hover:bg-paper disabled:opacity-60">
                  <span className="mt-1.5 size-1.5 shrink-0 rounded-full bg-steel" />
                  <span className="flex-1">{s.text}</span>
                  {(s.tab || s.action) && <span className="shrink-0 text-xs font-medium text-steel">{s.action ? 'Act' : 'Open'}</span>}
                </button>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <nav className="no-scrollbar sticky top-12 z-20 -mx-3 flex gap-1 overflow-x-auto border-b border-rule bg-paper/95 px-3 backdrop-blur sm:mx-0 sm:px-0" role="tablist">
        {TABS.map(([t, label]) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => go(t)}
            className={`-mb-px shrink-0 border-b-2 px-3 py-2.5 text-[13px] ${tab === t ? 'border-steel font-medium text-ink' : 'border-transparent text-muted'}`}>
            {label}
            {t === 'evidence' && evidence.data && (
              <span className="num ml-1 text-[11px] text-muted">
                {Object.keys(k.reviews).length}/{evidence.data.items.filter((e) => e.method !== 'PREDICTION').length}
              </span>
            )}
          </button>
        ))}
      </nav>

      <div role="tabpanel">
        {tab === 'overview' && <Overview k={k} evidence={evidence.data?.items ?? []} />}
        {tab === 'evidence' && (evidence.error ? <ErrorNote message={evidence.error} onRetry={() => evidence.reload()} />
          : !evidence.data ? <Loading /> : (
            <EvidenceTab caseId={caseId} items={evidence.data.items} reviews={k.reviews} focusId={params.get('ev')}
              disabled={!online || closed} onChanged={refresh} />
          ))}
        {tab === 'claims' && <ClaimsTab caseId={caseId} disabled={!online || closed} onChanged={refresh} />}
        {tab === 'providers' && <ProvidersTab caseId={caseId} providers={k.providers} initial={params.get('provider')} />}
        {tab === 'network' && <NetworkTab caseId={caseId} providerIds={k.provider_ids}
          onOpenProvider={(p) => go('providers', { provider: p })} />}
        {tab === 'timeline' && <TimelineTab caseId={caseId} />}
        {tab === 'brief' && <BriefTab caseId={caseId} disabled={!online} />}
        {tab === 'findings' && <NotesTab caseId={caseId} findings={k.findings} evidence={evidence.data?.items ?? []}
          disabled={!online || closed} onChanged={refresh} />}
      </div>

      <div className="safe-bottom fixed inset-x-0 bottom-0 z-30 border-t border-rule bg-white/95 backdrop-blur">
        <div className="mx-auto flex max-w-5xl gap-2 px-3 py-2 sm:px-4">
          <Button className="flex-1" disabled={!online} onClick={() => setSheet('ADD_NOTE')}>Add note</Button>
          {closed ? (
            <Button variant="primary" className="flex-[2]" disabled={!online || reopenPending} onClick={() => setSheet('REOPEN')}>
              {reopenPending ? 'Reopen requested' : 'Request reopen'}
            </Button>
          ) : (
            <Button variant="primary" className="flex-[2]" disabled={!online} onClick={() => setSheet('MENU')}>Update case</Button>
          )}
        </div>
      </div>

      {sheet === 'REOPEN' && (
        <ReopenSheet caseId={k.case_id} onClose={() => setSheet(null)} onDone={() => { setSheet(null); refresh(); }} />
      )}
      {sheet && sheet !== 'REOPEN' && (
        <ActionSheet initial={sheet} c={k} onClose={() => setSheet(null)}
          onDone={() => { setSheet(null); refresh(); }}
          describeError={(e) => (e instanceof ApiError ? e.message : String(e))} />
      )}
    </div>
  );
}

function NetworkTab({ caseId, providerIds, onOpenProvider }: {
  caseId: string; providerIds: string[]; onOpenProvider: (p: string) => void;
}) {
  const net = useApi(() => api.network(caseId), [caseId]);
  if (net.loading) return <Loading label="Building network" />;
  if (net.error) return <ErrorNote message={net.error} onRetry={() => net.reload()} />;
  const v = net.data!;
  return (
    <div className="space-y-3">
      {v.network && (
        <Card title={`Network ${v.network.network_id} · risk ${Math.round(v.network.risk_score)}`}>
          <p className="text-[13px] text-text">{v.network.summary}</p>
          {v.network.signals.length > 0 && (
            <ul className="mt-2 flex flex-wrap gap-1">
              {v.network.signals.map((s) => <li key={s} className="rounded bg-paper px-1.5 py-0.5 text-xs text-text">{s}</li>)}
            </ul>
          )}
        </Card>
      )}
      {v.warning && <p className="text-xs text-med">{v.warning}</p>}
      <Suspense fallback={<Loading label="Loading graph" />}>
        <NetworkView view={v} caseProviderIds={providerIds} onOpenProvider={onOpenProvider} />
      </Suspense>
    </div>
  );
}
