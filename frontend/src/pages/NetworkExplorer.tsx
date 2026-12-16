import { useState } from 'react';
import { Link, useNavigate, useParams } from 'react-router-dom';
import { Search } from 'lucide-react';
import { PageHeader } from '../layouts/AppLayout';
import { Button, EmptyState, ErrorState, inputClass, Loading, Panel, RiskScore } from '../components/ui';
import { NetworkGraph, NodeDetails } from '../components/NetworkGraph';
import { useApi } from '../hooks/useApi';
import { api } from '../services/api';
import { fmtInt, fmtMoney } from '../utils/format';
import type { GraphNode, GraphView } from '../types';
import { LoadDemoButton } from './Dashboard';

export default function NetworkExplorer() {
  const { networkId } = useParams();
  const nav = useNavigate();
  const list = useApi(() => api.networks(), []);
  const [providerQuery, setProviderQuery] = useState('');
  const [providerId, setProviderId] = useState<string | null>(null);
  const [selected, setSelected] = useState<GraphNode | null>(null);
  const activeNet = networkId ?? (providerId ? null : list.data?.items[0]?.network_id ?? null);
  const view = useApi<(GraphView & { network?: unknown }) | null>(() => {
    if (providerId) return api.providerGraph(providerId);
    if (activeNet) return api.network(activeNet);
    return Promise.resolve(null);
  }, [activeNet, providerId]);

  if (list.loading && !list.data) return <Loading label="Loading networks" />;
  if (list.error) return <ErrorState message={list.error} onRetry={list.reload} />;
  const nets = list.data?.items ?? [];
  if (!nets.length) {
    return <><PageHeader title="Network explorer" /><Panel><EmptyState title="No networks detected yet"
      body="Run an analysis to build the provider, member, facility and ownership graph." action={<LoadDemoButton onDone={list.reload} />} /></Panel></>;
  }
  const current = nets.find((n) => n.network_id === activeNet);
  return (
    <>
      <PageHeader title="Network explorer"
        description="Candidate networks are groups of providers bound by material ties: concentrated referral flows, ownership links that carry referrals, and heavily shared member panels. Select a network, or look up any provider." />
      <div className="grid gap-4 xl:grid-cols-[300px_1fr_280px]">
        <Panel title="Detected networks" bodyClass="max-h-[640px] overflow-y-auto p-0"
          subtitle={`${nets.length} groups, ${nets.filter((n) => n.risk_score >= 55).length} with elevated risk`}>
          <form className="flex gap-2 border-b border-rule p-3" onSubmit={(e) => {
            e.preventDefault();
            const q = providerQuery.trim().toUpperCase();
            if (q) { setProviderId(q); setSelected(null); }
          }}>
            <input className={`${inputClass} flex-1`} placeholder="Provider ID, e.g. P0102" value={providerQuery}
              onChange={(e) => setProviderQuery(e.target.value)} aria-label="Provider ID" />
            <Button type="submit" aria-label="Show provider network"><Search className="size-3.5" /></Button>
          </form>
          <ul>
            {nets.map((n) => {
              const active = !providerId && n.network_id === activeNet;
              return (
                <li key={n.network_id}>
                  <button onClick={() => { setProviderId(null); setSelected(null); nav(`/networks/${n.network_id}`); }}
                    className={`w-full border-b border-rule/70 px-4 py-2.5 text-left ${active ? 'bg-steel-50' : 'hover:bg-paper'}`}>
                    <span className="flex items-center gap-2"><RiskScore score={n.risk_score} /><span className="id text-ink">{n.network_id}</span>
                      <span className="text-xs text-muted">{n.provider_ids.length} providers</span></span>
                    <span className="mt-1 block truncate text-xs text-muted">{n.provider_ids.join(', ')}</span>
                  </button>
                </li>
              );
            })}
          </ul>
        </Panel>

        <Panel bodyClass="p-3" title={providerId ? `Provider ${providerId}: connected entities` : current ? `${current.network_id}` : 'Network'}
          subtitle={!providerId && current ? current.summary : undefined}
          action={!providerId && current?.case_id ? <Link className="text-xs text-steel hover:underline" to={`/cases/${current.case_id}`}>Open case {current.case_id}</Link> : undefined}>
          {view.loading ? <Loading label="Building graph" /> : view.error ? <ErrorState message={view.error} /> : view.data && view.data.nodes.length
            ? <NetworkGraph view={view.data} height={600} onSelect={setSelected} />
            : <EmptyState title="Nothing to show" body={view.data?.warning ?? 'Select a network.'} />}
        </Panel>

        <div className="space-y-4">
          <Panel title="Node details"><NodeDetails node={selected} /></Panel>
          {!providerId && current && (
            <Panel title="Network signals">
              <ul className="space-y-1.5 text-[13px] text-text">
                {current.signals.length ? current.signals.map((s) => <li key={s}>{s}</li>) : <li className="text-muted">No elevated signals.</li>}
              </ul>
              <dl className="mt-3 grid grid-cols-2 gap-2 text-xs">
                <div><dt className="text-muted">Members</dt><dd className="num text-ink">{fmtInt(current.member_count)}</dd></div>
                <div><dt className="text-muted">Claims</dt><dd className="num text-ink">{fmtInt(current.claim_count)}</dd></div>
                <div><dt className="text-muted">Billed</dt><dd className="num text-ink">{fmtMoney(current.total_billed)}</dd></div>
                <div><dt className="text-muted">Tie density</dt><dd className="num text-ink">{current.density.toFixed(2)}</dd></div>
                <div className="col-span-2"><dt className="text-muted">Facilities</dt><dd className="id text-ink">{current.facility_ids.join(', ') || '–'}</dd></div>
              </dl>
            </Panel>
          )}
        </div>
      </div>
    </>
  );
}
