import { Link } from 'react-router-dom';
import {
  Bar, BarChart, CartesianGrid, Legend, ResponsiveContainer, Scatter, ScatterChart, Tooltip, XAxis, YAxis, ZAxis,
} from 'recharts';
import { PageHeader } from '../layouts/AppLayout';
import { EmptyState, ErrorState, Loading, Panel, RiskScore } from '../components/ui';
import { useApi } from '../hooks/useApi';
import { api } from '../services/api';
import { fmtInt, fmtMoney, fmtPct } from '../utils/format';
import { LoadDemoButton } from './Dashboard';

/* eslint-disable @typescript-eslint/no-explicit-any */
type Any = any;
const AXIS = { fontSize: 11, fill: '#5B6B7F' };

function Metric({ label, value, hint }: { label: string; value: string; hint?: string }) {
  return (
    <div className="rounded border border-rule px-3 py-2">
      <p className="text-xs text-muted">{label}</p>
      <p className="num text-lg font-semibold text-ink">{value}</p>
      {hint && <p className="text-[11px] text-muted">{hint}</p>}
    </div>
  );
}

function Confusion({ cm }: { cm: { tp: number; fp: number; fn: number; tn: number } }) {
  const cell = 'num px-3 py-2 text-center';
  return (
    <table className="text-[13px]">
      <thead><tr className="text-xs text-muted"><th /><th className="px-3 font-medium">Predicted suspicious</th><th className="px-3 font-medium">Predicted normal</th></tr></thead>
      <tbody>
        <tr><th className="pr-3 text-right text-xs font-medium text-muted">Injected suspicious</th>
          <td className={`${cell} bg-low-50 font-semibold text-low`}>{cm.tp}</td><td className={`${cell} bg-high-50 text-high`}>{cm.fn}</td></tr>
        <tr><th className="pr-3 text-right text-xs font-medium text-muted">Normal</th>
          <td className={`${cell} bg-high-50 text-high`}>{cm.fp}</td><td className={`${cell} bg-paper text-text`}>{fmtInt(cm.tn)}</td></tr>
      </tbody>
    </table>
  );
}

export default function Analytics() {
  const a = useApi<Any>(() => api.analytics(), []);
  const m = useApi<Any>(() => api.modelPerformance(), []);
  if (a.loading || m.loading) return <Loading label="Loading analytics" />;
  if (a.error?.includes('No analysis')) {
    return <><PageHeader title="Analytics" /><Panel><EmptyState title="No analysis yet" action={<LoadDemoButton onDone={() => { a.reload(); m.reload(); }} />} /></Panel></>;
  }
  if (a.error || m.error) return <ErrorState message={(a.error || m.error)!} onRetry={() => { a.reload(); m.reload(); }} />;
  const d = a.data;
  const ev = m.data.evaluation;
  const fm = m.data.future_model;
  const riskDist = Object.entries(d.risk_distribution as Record<string, number>).map(([band, n]) => ({ band, providers: n }));
  const futDist = ['0-25', '25-50', '50-70', '70-85', '85-100'].map((band) => ({
    band, d30: d.future_risk_distribution['30'][band], d60: d.future_risk_distribution['60'][band], d90: d.future_risk_distribution['90'][band],
  }));
  const cats = [...d.exposure_by_category];
  const contrib = Object.entries(d.method_contribution as Record<string, number>).map(([k, v]) => ({ method: k.replace('_', ' '), points: v }));
  const aucRows = ev?.available ? Object.entries(ev.roc_auc as Record<string, number | null>) : [];
  return (
    <>
      <PageHeader title="Analytics" description={`Portfolio view of the latest analysis (as of ${d.as_of_date}) and model evaluation.`} />

      <div className="grid gap-4 xl:grid-cols-2">
        <Panel title="FWA category distribution" subtitle="Flagged claims and estimated exposure by detection rule">
          <div className="h-72"><ResponsiveContainer>
            <BarChart data={cats} layout="vertical" margin={{ left: 0, right: 20 }}>
              <CartesianGrid stroke="#EDF1EF" horizontal={false} />
              <XAxis type="number" tick={AXIS} tickFormatter={(v: number) => fmtMoney(v, true)} />
              <YAxis type="category" dataKey="label" width={140} tick={{ ...AXIS, fill: '#1E2936' }} axisLine={false} tickLine={false} />
              <Tooltip formatter={(v, n) => (n === 'Exposure' ? fmtMoney(Number(v)) : fmtInt(Number(v)))} />
              <Bar dataKey="amount" name="Exposure" fill="#C24444" barSize={12} radius={[0, 2, 2, 0]} />
            </BarChart>
          </ResponsiveContainer></div>
        </Panel>
        <Panel title="Risk distribution" subtitle="Providers by final risk score band">
          <div className="h-72"><ResponsiveContainer>
            <BarChart data={riskDist} margin={{ right: 10 }}>
              <CartesianGrid stroke="#EDF1EF" vertical={false} />
              <XAxis dataKey="band" tick={AXIS} /><YAxis scale="log" domain={[1, 'auto']} allowDataOverflow tick={AXIS} width={36} />
              <Tooltip /><Bar dataKey="providers" name="Providers" fill="#101D2C" radius={[2, 2, 0, 0]} />
            </BarChart>
          </ResponsiveContainer></div>
          <p className="text-[11px] text-muted">Log scale: most providers score near zero, as expected in a mostly legitimate population.</p>
        </Panel>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <Panel title="30/60/90-day predicted risk" subtitle="Providers per band, by horizon" className="xl:col-span-2">
          <div className="h-64"><ResponsiveContainer>
            <BarChart data={futDist}>
              <CartesianGrid stroke="#EDF1EF" vertical={false} />
              <XAxis dataKey="band" tick={AXIS} /><YAxis scale="log" domain={[1, 'auto']} allowDataOverflow tick={AXIS} width={36} />
              <Tooltip /><Legend wrapperStyle={{ fontSize: 12 }} />
              <Bar dataKey="d30" name="30-day" fill="#9FC2BE" /><Bar dataKey="d60" name="60-day" fill="#176B68" /><Bar dataKey="d90" name="90-day" fill="#101D2C" />
            </BarChart>
          </ResponsiveContainer></div>
        </Panel>
        <Panel title="Detection method contribution" subtitle="Weighted risk points contributed across all providers">
          <div className="h-64"><ResponsiveContainer>
            <BarChart data={contrib} layout="vertical" margin={{ left: 10, right: 20 }}>
              <XAxis type="number" tick={AXIS} /><YAxis type="category" dataKey="method" width={80} tick={{ ...AXIS, fill: '#1E2936' }} axisLine={false} tickLine={false} />
              <Tooltip /><Bar dataKey="points" name="Weighted points" fill="#176B68" barSize={14} />
            </BarChart>
          </ResponsiveContainer></div>
        </Panel>
      </div>

      <div className="mt-4 grid gap-4 xl:grid-cols-3">
        <Panel title="Top suspicious providers" bodyClass="p-0" className="xl:col-span-2">
          <table className="w-full text-[13px]">
            <thead className="text-left text-xs text-muted"><tr className="border-b border-rule">
              <th className="px-4 py-2 font-medium">Provider</th><th className="px-2 py-2 font-medium">Specialty</th>
              <th className="px-2 py-2 font-medium">Risk</th><th className="px-2 py-2 font-medium">90-day</th>
              <th className="px-2 py-2 font-medium">Rules / ML / graph</th><th className="px-4 py-2 font-medium text-right">Exposure</th></tr></thead>
            <tbody>
              {d.top_providers.slice(0, 10).map((p: Any) => (
                <tr key={p.provider_id} className="border-b border-rule/70 last:border-0">
                  <td className="px-4 py-1.5"><Link to={`/cases/CASE-${p.provider_id}`} className="id text-steel">{p.provider_id}</Link> <span className="text-xs text-muted">{p.name}</span></td>
                  <td className="px-2 py-1.5 text-xs">{p.specialty}</td>
                  <td className="px-2 py-1.5"><RiskScore score={p.final_risk} /></td>
                  <td className="px-2 py-1.5"><RiskScore score={p.future_risk_90} /></td>
                  <td className="num px-2 py-1.5 text-xs">{Math.round(p.rule_risk)} / {Math.round(p.ml_risk)} / {Math.round(p.graph_risk)}</td>
                  <td className="num px-4 py-1.5 text-right">{fmtMoney(p.exposure)}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </Panel>
        <div className="space-y-4">
          <Panel title="Top facilities by exposure" bodyClass="p-0">
            <ul>{d.top_facilities.slice(0, 6).map((f: Any) => (
              <li key={f.facility_id} className="flex items-center justify-between border-b border-rule/70 px-4 py-1.5 text-[13px] last:border-0">
                <span><span className="id">{f.facility_id}</span> <span className="text-xs text-muted">{f.name}</span></span>
                <span className="num">{fmtMoney(f.exposure, true)}</span>
              </li>))}</ul>
          </Panel>
          <Panel title="Network risk" bodyClass="p-0">
            <ul>{d.networks.slice(0, 6).map((n: Any) => (
              <li key={n.network_id} className="flex items-center gap-2 border-b border-rule/70 px-4 py-1.5 text-[13px] last:border-0">
                <RiskScore score={n.risk_score} /><Link to={`/networks/${n.network_id}`} className="id text-steel">{n.network_id}</Link>
                <span className="ml-auto text-xs text-muted">{n.providers} providers, {fmtInt(n.members)} members</span>
              </li>))}</ul>
          </Panel>
        </div>
      </div>

      <Panel title="Provider risk by specialty" className="mt-4" bodyClass="p-0 overflow-x-auto">
        <table className="w-full text-[13px]">
          <thead className="text-left text-xs text-muted"><tr className="border-b border-rule">
            <th className="px-4 py-2 font-medium">Specialty</th><th className="px-2 py-2 text-right font-medium">Providers</th>
            <th className="px-2 py-2 text-right font-medium">Mean risk</th><th className="px-2 py-2 text-right font-medium">High risk (70+)</th>
            <th className="px-4 py-2 text-right font-medium">Exposure</th></tr></thead>
          <tbody>{[...d.provider_risk_by_specialty].sort((x: Any, y: Any) => y.exposure - x.exposure).map((s: Any) => (
            <tr key={s.specialty} className="border-b border-rule/70 last:border-0">
              <td className="px-4 py-1.5">{s.specialty}</td><td className="num px-2 py-1.5 text-right">{s.providers}</td>
              <td className="num px-2 py-1.5 text-right">{s.mean_risk.toFixed(1)}</td><td className="num px-2 py-1.5 text-right">{s.high_risk}</td>
              <td className="num px-4 py-1.5 text-right">{fmtMoney(s.exposure)}</td></tr>))}</tbody>
        </table>
      </Panel>

      <h2 className="mt-8 text-lg font-semibold text-ink">Model evaluation</h2>
      <p className="mb-3 text-sm text-muted">Evaluation on synthetic benchmark data. The generator injected known suspicious behaviour with ground-truth labels;
        these numbers measure how well the pipeline recovers it. They do not predict performance on real claims.</p>
      {!ev?.available ? <Panel><p className="text-sm text-muted">{ev?.reason ?? 'No ground truth available for this dataset.'}</p></Panel> : (
        <>
          <div className="grid gap-4 xl:grid-cols-3">
            <Panel title="Alert reduction" subtitle="Computed from this run">
              <div className="grid grid-cols-2 gap-2">
                <Metric label="Raw claims" value={fmtInt(ev.alert_reduction.raw_claims)} />
                <Metric label="Initial rule alerts" value={fmtInt(ev.alert_reduction.initial_alerts)} />
                <Metric label="Cases" value={fmtInt(ev.alert_reduction.cases)} hint={`${fmtPct(ev.alert_reduction.reduction_alerts_to_cases, 1)} fewer than alerts`} />
                <Metric label="Top SIU cases" value={fmtInt(ev.alert_reduction.top_siu_cases)} hint={`precision ${fmtPct(ev.alert_reduction.top_siu_precision)}`} />
              </div>
            </Panel>
            <Panel title="Provider-level detection" className="xl:col-span-2" bodyClass="p-0 overflow-x-auto">
              <table className="w-full text-[13px]">
                <thead className="text-left text-xs text-muted"><tr className="border-b border-rule">
                  <th className="px-4 py-2 font-medium">Decision threshold</th><th className="px-2 py-2 text-right font-medium">Precision</th>
                  <th className="px-2 py-2 text-right font-medium">Recall</th><th className="px-2 py-2 text-right font-medium">F1</th>
                  <th className="px-4 py-2 text-right font-medium">TP / FP / FN</th></tr></thead>
                <tbody>{Object.entries(ev.provider_level as Record<string, Any>).map(([k, v]) => (
                  <tr key={k} className="border-b border-rule/70 last:border-0">
                    <td className="px-4 py-1.5">{k.replace(/_/g, ' ')}</td>
                    <td className="num px-2 py-1.5 text-right">{v.precision.toFixed(3)}</td><td className="num px-2 py-1.5 text-right">{v.recall.toFixed(3)}</td>
                    <td className="num px-2 py-1.5 text-right">{v.f1.toFixed(3)}</td>
                    <td className="num px-4 py-1.5 text-right">{v.confusion_matrix.tp} / {v.confusion_matrix.fp} / {v.confusion_matrix.fn}</td></tr>))}
                </tbody>
              </table>
              <p className="px-4 py-2 text-[11px] text-muted">
                {ev.n_providers} providers, {ev.n_suspicious} injected suspicious. "Actionable" counts only cases with MEDIUM or HIGH evidence strength.
                Borderline providers (label 0, one mild deviation): {ev.borderline_handling.count}; with a case: {ev.borderline_handling.with_case};
                escalated by the system: {ev.borderline_handling['escalated (PRIORITIZE)']}.
              </p>
            </Panel>
          </div>
          <div className="mt-4 grid gap-4 xl:grid-cols-3">
            <Panel title="Confusion matrix" subtitle="Case generated vs ground truth (providers)">
              <Confusion cm={ev.provider_level.case_generated.confusion_matrix} />
              <p className="mt-3 text-xs text-muted">Claim level: precision {ev.claim_level.precision.toFixed(3)}, recall {ev.claim_level.recall.toFixed(3)}.
                {' '}{ev.claim_level.note}</p>
            </Panel>
            <Panel title="ROC-AUC by method" subtitle="Ranking quality of each component alone, and of the fused score">
              <table className="w-full text-[13px]"><tbody>
                {aucRows.map(([k, v]) => (
                  <tr key={k} className="border-b border-rule/70 last:border-0"><td className="py-1.5">{k.replace(/_/g, ' ')}</td>
                    <td className="num py-1.5 text-right font-medium">{v === null ? '–' : v.toFixed(3)}</td></tr>))}
              </tbody></table>
              <p className="mt-2 text-[11px] text-muted">Ablation (AUC without one component): {Object.entries(ev.ablation_auc as Record<string, number>)
                .map(([k, v]) => `${k.replace('without_', 'no ')} ${v.toFixed(3)}`).join(', ')}.</p>
            </Panel>
            <Panel title="Future-risk model (30/60/90 days)" subtitle={`${fm?.sequence_model ?? ''} + ${fm?.learner ?? ''}; provider-grouped cross-validation`}>
              {fm?.horizons ? (
                <table className="w-full text-[13px]">
                  <thead className="text-left text-xs text-muted"><tr className="border-b border-rule"><th className="py-1 font-medium">Horizon</th>
                    <th className="py-1 text-right font-medium">Hybrid</th><th className="py-1 text-right font-medium">Trees</th>
                    <th className="py-1 text-right font-medium">LSTM</th><th className="py-1 text-right font-medium">Base rate</th></tr></thead>
                  <tbody>{Object.entries(fm.horizons as Record<string, Any>).map(([h, v]) => (
                    <tr key={h} className="border-b border-rule/70 last:border-0"><td className="py-1.5">{h} days</td>
                      <td className="num py-1.5 text-right font-medium">{v.auc_hybrid?.toFixed(3) ?? '–'}</td>
                      <td className="num py-1.5 text-right">{v.auc_trees_only?.toFixed(3) ?? '–'}</td>
                      <td className="num py-1.5 text-right">{v.auc_lstm_only?.toFixed(3) ?? '–'}</td>
                      <td className="num py-1.5 text-right">{v.positive_rate !== undefined ? fmtPct(v.positive_rate, 1) : '–'}</td></tr>))}</tbody>
                </table>
              ) : <p className="text-sm text-muted">{fm?.reason ?? 'Not available'}</p>}
              <p className="mt-2 text-[11px] text-muted">ROC-AUC. The target is recurrence of rule-flagged activity, so it is easier to predict than real-world fraud outcomes.</p>
            </Panel>
          </div>
          <Panel title="Network recovery" className="mt-4">
            <ul className="text-[13px] space-y-1">{Object.entries(ev.network_detection as Record<string, Any>).map(([k, v]) => (
              <li key={k}><span className="id">{k}</span> ({v.providers.join(', ')}): {v.recovered ? 'recovered as a network case' : 'not fully recovered'},
                overlap {fmtPct(v.best_overlap)}</li>))}</ul>
          </Panel>
        </>
      )}

      <Panel title="Rule risk vs ML anomaly risk" subtitle="Each dot is a provider. Agreement between methods raises evidence strength." className="mt-4">
        <div className="h-72"><ResponsiveContainer>
          <ScatterChart margin={{ right: 20 }}>
            <CartesianGrid stroke="#EDF1EF" />
            <XAxis type="number" dataKey="rule_risk" name="Rule risk" domain={[0, 100]} tick={AXIS} />
            <YAxis type="number" dataKey="ml_risk" name="ML anomaly risk" domain={[0, 100]} tick={AXIS} width={36} />
            <ZAxis type="number" dataKey="final_risk" range={[12, 90]} name="Final risk" />
            <Tooltip cursor={{ strokeDasharray: '3 3' }} />
            <Scatter data={d.rule_vs_ml} fill="#176B68" fillOpacity={0.55} />
          </ScatterChart>
        </ResponsiveContainer></div>
      </Panel>
    </>
  );
}
