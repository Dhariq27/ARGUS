import { useState } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import {
  Bar, BarChart, CartesianGrid, ComposedChart, Line, ResponsiveContainer, Tooltip, XAxis, YAxis,
} from 'recharts';
import { Play } from 'lucide-react';
import { PageHeader } from '../layouts/AppLayout';
import { Button, EmptyState, ErrorState, Loading, Panel, RiskScore, SeverityBadge, StrengthBadge } from '../components/ui';
import { useApi } from '../hooks/useApi';
import { api } from '../services/api';
import { fmtDate, fmtInt, fmtMoney, tip } from '../utils/format';
import type { Funnel } from '../types';

export function LoadDemoButton({ onDone, label = 'Load demo dataset and run analysis' }: { onDone?: () => void; label?: string }) {
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  return (
    <div className="flex flex-col items-center gap-2">
      <Button variant="primary" disabled={busy} onClick={async () => {
        setBusy(true); setErr(null);
        try { await api.analyze('demo'); onDone?.(); } catch (e) { setErr((e as Error).message); } finally { setBusy(false); }
      }}>
        <Play className="size-3.5" aria-hidden />
        {busy ? 'Running analysis (about 30 seconds)…' : label}
      </Button>
      {err && <p className="text-sm text-crit">{err}</p>}
    </div>
  );
}

function FunnelStrip({ f }: { f: Funnel }) {
  const steps = [
    { label: 'Claims analyzed', value: f.raw_claims, note: 'every claim in the window' },
    { label: 'Rule alerts', value: f.rule_alerts, note: 'individual rule firings' },
    { label: 'Suspicious claims', value: f.suspicious_claims, note: 'claim-level flags' },
    { label: 'Investigation cases', value: f.cases, note: `from ${f.providers_with_alerts} alerted providers` },
    { label: 'High-risk cases', value: f.high_risk_cases, note: 'risk score 70+' },
    { label: 'Recommended this week', value: f.recommended_this_week, note: 'within SIU capacity' },
  ];
  const max = Math.log10(f.raw_claims + 1);
  const reduction = f.rule_alerts ? 1 - f.recommended_this_week / f.rule_alerts : 0;
  return (
    <section className="rounded-md border border-rule bg-white px-5 py-4" aria-label="Alert reduction funnel">
      <div className="mb-3 flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="text-[15px] font-semibold text-ink">
          From {fmtInt(f.rule_alerts)} unexplained alerts to {f.recommended_this_week} evidence-backed cases
        </h2>
        <p className="text-sm text-muted num">{(reduction * 100).toFixed(1)}% fewer items for investigators to triage</p>
      </div>
      <ol className="space-y-1.5">
        {steps.map((s, i) => (
          <li key={s.label} className="grid grid-cols-[150px_1fr_72px] items-center gap-3 sm:grid-cols-[190px_1fr_90px]">
            <span className="text-[13px] text-text">{s.label}</span>
            <div className="h-5 rounded-sm bg-paper">
              <div className="funnel-bar h-5 rounded-sm" style={{
                width: `${Math.max(1.5, (Math.log10(s.value + 1) / max) * 100)}%`,
                background: i < 3 ? '#9FC2BE' : i < 5 ? '#176B68' : '#101D2C',
                animationDelay: `${i * 90}ms`,
              }} title={s.note} />
            </div>
            <span className="num text-right text-[13px] font-semibold text-ink">{fmtInt(s.value)}</span>
          </li>
        ))}
      </ol>
      <p className="mt-2 text-xs text-muted">Bar length is log-scaled so every stage stays visible.</p>
    </section>
  );
}

export default function Dashboard() {
  const nav = useNavigate();
  const d = useApi(() => api.dashboard(), []);
  if (d.loading && !d.data) return <Loading label="Loading dashboard" />;
  if (d.error) return <ErrorState message={d.error} onRetry={d.reload} />;
  const data = d.data!;
  if (data.status === 'empty') {
    return (
      <>
        <PageHeader title="Dashboard" />
        <Panel>
          <EmptyState title="No analysis has been run yet"
            body="Load the synthetic demo dataset (32K claims, 500 providers, 5,000 members) or upload your own CSV files to start."
            action={<div className="flex flex-col items-center gap-3"><LoadDemoButton onDone={d.reload} />
              <Link to="/data" className="text-sm text-steel underline underline-offset-2">Upload CSV files instead</Link></div>} />
        </Panel>
      </>
    );
  }
  const k = data.kpis!;
  const cats = [...(data.category_distribution ?? [])].sort((a, b) => b.claims - a.claims);
  const fut = data.case_mean_future_risk ?? {};
  const futBars = ['30', '60', '90'].map((h) => ({ horizon: `${h}-day`, risk: fut[h] ?? 0 }));
  return (
    <>
      <PageHeader title="Dashboard"
        description={<>Analysis of the {data.run?.dataset === 'demo' ? 'synthetic demo' : 'uploaded'} dataset as of {fmtDate(data.run?.as_of_date)}.
          All figures are computed by the backend pipeline.</>}
        actions={<Button onClick={() => nav('/queue')}>Open SIU queue</Button>} />

      <FunnelStrip f={data.funnel!} />

      <div className="mt-4 grid grid-cols-2 gap-4 lg:grid-cols-4">
        {[
          { label: 'Claims analyzed', value: fmtInt(k.claims_analyzed), sub: `${fmtMoney(k.total_billed, true)} billed` },
          { label: 'Suspicious claims', value: fmtInt(k.suspicious_claims), sub: `${((k.suspicious_claims / k.claims_analyzed) * 100).toFixed(1)}% of claims` },
          { label: 'High-risk cases', value: fmtInt(k.high_risk_cases), sub: `${k.total_cases} cases total, ${k.suspicious_networks} networks` },
          { label: 'Potential exposure', value: fmtMoney(k.potential_exposure, true), sub: 'each flagged claim counted once' },
        ].map((s) => (
          <div key={s.label} className="rounded-md border border-rule bg-white px-4 py-3">
            <p className="text-xs text-muted">{s.label}</p>
            <p className="num mt-0.5 text-2xl font-semibold text-ink">{s.value}</p>
            <p className="text-xs text-muted">{s.sub}</p>
          </div>
        ))}
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <Panel title="Risk trend" subtitle="Suspicious claims and their estimated exposure by service month" className="xl:col-span-2">
          <div className="h-64">
            <ResponsiveContainer>
              <ComposedChart data={data.trend} margin={{ top: 5, right: 10, left: 0, bottom: 0 }}>
                <CartesianGrid stroke="#EDF1EF" vertical={false} />
                <XAxis dataKey="month" tick={{ fontSize: 11, fill: '#5B6B7F' }} tickLine={false} axisLine={{ stroke: '#E2E8E6' }} />
                <YAxis yAxisId="l" tick={{ fontSize: 11, fill: '#5B6B7F' }} tickLine={false} axisLine={false} width={40} />
                <YAxis yAxisId="r" orientation="right" tick={{ fontSize: 11, fill: '#5B6B7F' }} tickLine={false} axisLine={false}
                  width={52} tickFormatter={(v: number) => fmtMoney(v, true)} />
                <Tooltip formatter={(v, name) => (name === 'Exposure' ? fmtMoney(Number(v)) : fmtInt(Number(v)))} />
                <Bar yAxisId="l" dataKey="suspicious_claims" name="Suspicious claims" fill="#9FC2BE" radius={[2, 2, 0, 0]} />
                <Line yAxisId="r" dataKey="exposure" name="Exposure" stroke="#C24444" strokeWidth={2} dot={false} />
              </ComposedChart>
            </ResponsiveContainer>
          </div>
        </Panel>
        <Panel title="Predicted repeat/escalation risk" subtitle="Mean across open cases, by horizon">
          <div className="h-40">
            <ResponsiveContainer>
              <BarChart data={futBars} layout="vertical" margin={{ left: 10, right: 20 }}>
                <XAxis type="number" domain={[0, 100]} tick={{ fontSize: 11, fill: '#5B6B7F' }} tickLine={false} />
                <YAxis type="category" dataKey="horizon" tick={{ fontSize: 12, fill: '#1E2936' }} tickLine={false} axisLine={false} width={56} />
                <Tooltip formatter={tip((v) => `${v.toFixed(0)}/100`)} />
                <Bar dataKey="risk" name="Mean predicted risk" fill="#176B68" radius={[0, 2, 2, 0]} barSize={16} />
              </BarChart>
            </ResponsiveContainer>
          </div>
          <p className="mt-2 text-xs text-muted">
            Forecast of continued rule-flagged activity, not a probability of fraud. Providers above 70 at 90 days:{' '}
            <span className="num font-medium text-ink">
              {fmtInt(Object.entries(data.future_risk_distribution?.['90'] ?? {}).filter(([b]) => b === '70-85' || b === '85-100')
                .reduce((a, [, v]) => a + v, 0))}
            </span>
          </p>
        </Panel>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <Panel title="Highest-priority cases" className="xl:col-span-2" bodyClass="p-0 overflow-x-auto"
          action={<Link to="/queue" className="text-xs text-steel hover:underline">View full queue</Link>}>
          <table className="w-full text-[13px]">
            <thead className="text-left text-xs text-muted">
              <tr className="border-b border-rule">
                <th className="px-4 py-2 font-medium">Case</th><th className="px-2 py-2 font-medium">Risk</th>
                <th className="px-2 py-2 font-medium">Severity</th><th className="px-2 py-2 font-medium">Evidence</th>
                <th className="px-2 py-2 font-medium text-right">Exposure</th><th className="px-4 py-2 font-medium text-right">Priority</th>
              </tr>
            </thead>
            <tbody>
              {data.top_cases!.map((c) => (
                <tr key={c.case_id} className="cursor-pointer border-b border-rule/70 last:border-0 hover:bg-paper"
                  onClick={() => nav(`/cases/${c.case_id}`)}>
                  <td className="px-4 py-2">
                    <Link to={`/cases/${c.case_id}`} className="id text-steel">{c.case_id}</Link>
                    <p className="text-xs text-muted truncate max-w-72">{c.entity_name}</p>
                  </td>
                  <td className="px-2 py-2"><RiskScore score={c.risk_score} /></td>
                  <td className="px-2 py-2"><SeverityBadge severity={c.severity} /></td>
                  <td className="px-2 py-2"><StrengthBadge strength={c.evidence_strength} /></td>
                  <td className="num px-2 py-2 text-right">{fmtMoney(c.potential_exposure)}</td>
                  <td className="num px-4 py-2 text-right font-semibold text-ink">{c.priority_score.toFixed(0)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
        <Panel title="FWA category distribution" subtitle="Claims flagged by each detection rule">
          <div className="h-72">
            <ResponsiveContainer>
              <BarChart data={cats} layout="vertical" margin={{ left: 0, right: 16 }}>
                <XAxis type="number" tick={{ fontSize: 11, fill: '#5B6B7F' }} tickLine={false} />
                <YAxis type="category" dataKey="label" width={130} tick={{ fontSize: 11, fill: '#1E2936' }} tickLine={false} axisLine={false} />
                <Tooltip formatter={tip(fmtInt)} />
                <Bar dataKey="claims" name="Flagged claims" fill="#101D2C" radius={[0, 2, 2, 0]} barSize={14} />
              </BarChart>
            </ResponsiveContainer>
          </div>
        </Panel>
      </div>

      <Panel title="Top suspicious networks" className="mt-4" bodyClass="divide-y divide-rule"
        action={<Link to="/networks" className="text-xs text-steel hover:underline">Open network explorer</Link>}>
        {data.top_networks!.slice(0, 4).map((n) => (
          <Link key={n.network_id} to={`/networks/${n.network_id}`}
            className="flex flex-wrap items-center gap-x-4 gap-y-1 px-4 py-2.5 hover:bg-paper">
            <RiskScore score={n.risk_score} />
            <span className="id text-ink">{n.network_id}</span>
            <span className="text-[13px] text-text">{n.provider_ids.join(', ')}</span>
            <span className="text-xs text-muted">{n.member_count} members, {fmtMoney(n.total_billed, true)} billed</span>
          </Link>
        ))}
      </Panel>
    </>
  );
}
