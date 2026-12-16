import { Link } from 'react-router-dom';
import { Database } from 'lucide-react';
import { Card, Meter, Risk, Stat, Status } from '../../components/ui';
import type { Evidence, Workspace } from '../../types';
import { fmtDate, fmtInt, fmtMoney, fmtScore, METHOD_LABEL, ruleLabel, sentence } from '../../utils/format';

const COMPONENTS = [
  ['rules', 'Rules'], ['ml', 'ML anomaly'], ['graph', 'Graph'], ['historical', 'Historical'],
] as const;

export default function Overview({ k, evidence }: { k: Workspace; evidence: Evidence[] }) {
  const rc = k.risk_components;
  const methods = Array.from(new Set(evidence.filter((e) => e.method !== 'PREDICTION').map((e) => METHOD_LABEL[e.method] ?? e.method)));
  // Data sources: which tables and fields the evidence (and therefore the score) was computed from.
  const sources = Object.values(evidence.reduce<Record<string, { table: string; fields: Set<string>; items: number }>>((acc, e) => {
    const s = (acc[e.source_table] ??= { table: e.source_table, fields: new Set(), items: 0 });
    e.source_fields.forEach((f) => s.fields.add(f));
    s.items += 1;
    return acc;
  }, {})).sort((a, b) => b.items - a.items);

  return (
    <div className="space-y-4">
      <Card title="Quick summary">
        <p className="text-[13px] leading-relaxed text-text">
          {k.entity_name} has a risk score of <b className="num">{fmtScore(k.risk_score)}</b> ({sentence(k.severity)} severity) with{' '}
          {k.evidence_strength.toLowerCase()} evidence strength: {evidence.filter((e) => e.method !== 'PREDICTION').length} evidence items
          from {methods.join(', ') || 'the detection methods'}. Potential exposure is <b className="num">{fmtMoney(k.potential_exposure)}</b> across{' '}
          {fmtInt(k.member_impact)} members{k.first_signal_date ? `, first signal ${fmtDate(k.first_signal_date)}` : ''}.
          {k.categories.length > 0 && <> Signals: {Array.from(new Set(k.categories.map(ruleLabel))).join(', ')}.</>}
        </p>
        {k.recommendation_reason && <p className="mt-2 text-xs text-muted">Why the system recommends this: {k.recommendation_reason}</p>}
      </Card>

      <div className="grid grid-cols-1 gap-4 lg:grid-cols-[minmax(0,1.3fr)_minmax(0,1fr)]">
        <Card title="Risk score breakdown">
          <ul className="space-y-3">
            {COMPONENTS.map(([key, label]) => {
              const c = rc[key];
              return (
                <li key={key}>
                  <div className="flex items-baseline justify-between gap-2 text-[13px]">
                    <span className="font-medium text-ink">{label}</span>
                    <span className="num text-xs text-muted">
                      <b className="text-ink">{fmtScore(c.score)}</b> × {c.weight?.toFixed(2)} = {fmtScore(c.score * (c.weight ?? 0))} pts
                    </span>
                  </div>
                  <div className="my-1"><Meter value={c.score} /></div>
                  <p className="text-xs text-muted">{c.explanation}</p>
                </li>
              );
            })}
          </ul>
          <div className="mt-3 border-t border-rule pt-3">
            <div className="flex items-center justify-between"><span className="text-[13px] font-medium text-ink">Final risk</span><Risk score={rc.final.score} /></div>
            <p className="mt-1 text-xs text-muted">{rc.final.explanation}</p>
          </div>
        </Card>

        <div className="space-y-4">
          <Card title="Predicted repeat / escalation risk">
            <div className="grid grid-cols-3 gap-2 text-center">
              {([['30 days', k.future_risk_30], ['60 days', k.future_risk_60], ['90 days', k.future_risk_90]] as const).map(([l, v]) => (
                <div key={l} className="rounded border border-rule py-2"><p className="num text-lg font-semibold text-ink">{fmtScore(v)}</p><p className="text-[11px] text-muted">{l}</p></div>
              ))}
            </div>
            <p className="mt-2 text-xs text-muted">Forecast of continued rule-flagged activity (LSTM + gradient-boosted trees). Not a probability of fraud.</p>
          </Card>
          <Card bodyClass="grid grid-cols-2 gap-3 p-4">
            <Stat label="Potential exposure">{fmtMoney(k.potential_exposure)}</Stat>
            <Stat label="Members affected">{fmtInt(k.member_impact)}</Stat>
            <Stat label="Priority">{fmtScore(k.priority_score)}</Stat>
            <Stat label="Confidence">{sentence(k.confidence)}</Stat>
            <Stat label="Location">{k.location ?? '–'}</Stat>
            <Stat label="Facility">{k.facility_id ?? '–'}</Stat>
          </Card>
        </div>
      </div>

      <Card title={<span className="inline-flex items-center gap-1.5"><Database className="size-4" />Data sources behind this score</span>} bodyClass="p-0">
        <ul>
          {sources.map((s) => (
            <li key={s.table} className="border-b border-rule/70 px-4 py-2 last:border-0">
              <p className="text-[13px] text-ink"><span className="id">{s.table}</span> <span className="text-xs text-muted">· {s.items} evidence item(s)</span></p>
              <p className="text-xs text-muted">{Array.from(s.fields).join(', ') || 'derived features'}</p>
            </li>
          ))}
          {!sources.length && <li className="px-4 py-3 text-xs text-muted">Loading evidence…</li>}
        </ul>
      </Card>

      {k.providers.length > 1 && (
        <Card title="Providers in this network" bodyClass="p-0">
          <ul>
            {k.providers.map((p) => (
              <li key={p.provider_id} className="flex items-start justify-between gap-3 border-b border-rule/70 px-4 py-2.5 last:border-0">
                <div className="min-w-0">
                  <Link to={`?tab=providers&provider=${p.provider_id}`} className="id text-[13px] text-steel">{p.provider_id}</Link>
                  <span className="text-[13px] text-text"> {p.name}</span>
                  <p className="text-xs text-muted">{p.specialty} · {p.triggered_rules.map(ruleLabel).join(', ') || 'no rules triggered'}</p>
                </div>
                <div className="text-right"><Risk score={p.final_risk} /><p className="num mt-0.5 text-[11px] text-muted">{fmtMoney(p.exposure, true)}</p></div>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <Card title="Related cases" bodyClass="p-0">
        {k.related_cases.length === 0 ? <p className="px-4 py-3 text-xs text-muted">No other cases share providers, a network or facilities with this case.</p> : (
          <ul>
            {k.related_cases.map((r) => (
              <li key={r.case_id} className="flex items-start justify-between gap-3 border-b border-rule/70 px-4 py-2.5 last:border-0">
                <div className="min-w-0">
                  {r.assignment === 'you'
                    ? <Link to={`/cases/${r.case_id}`} className="id text-[13px] text-steel">{r.case_id}</Link>
                    : <span className="id text-[13px] text-ink">{r.case_id}</span>}
                  <span className="text-[13px] text-text"> {r.entity_name}</span>
                  <p className="text-xs text-muted">{r.reason} · {r.assignment === 'you' ? 'also assigned to you' : r.assignment === 'other' ? 'assigned to another investigator' : 'unassigned'}</p>
                </div>
                <div className="flex flex-col items-end gap-1"><Risk score={r.risk_score} /><Status status={r.status} /></div>
              </li>
            ))}
          </ul>
        )}
      </Card>
    </div>
  );
}
