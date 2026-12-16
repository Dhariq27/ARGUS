import { useState } from 'react';
import { api } from '../../api/client';
import { Card, ErrorNote, Loading, Risk, Stat } from '../../components/ui';
import { useApi } from '../../hooks/useApi';
import type { CaseProvider } from '../../types';
import { fmtDate, fmtInt, fmtMoney, fmtScore, ruleLabel } from '../../utils/format';

export default function ProvidersTab({ caseId, providers, initial }: { caseId: string; providers: CaseProvider[]; initial: string | null }) {
  const [pid, setPid] = useState(initial && providers.some((p) => p.provider_id === initial) ? initial : providers[0]?.provider_id);
  const prov = useApi(() => api.provider(caseId, pid!), [caseId, pid]);
  const score = providers.find((p) => p.provider_id === pid);

  return (
    <div className="space-y-4">
      {providers.length > 1 && (
        <div className="no-scrollbar flex gap-1 overflow-x-auto" role="tablist">
          {providers.map((p) => (
            <button key={p.provider_id} role="tab" aria-selected={pid === p.provider_id} onClick={() => setPid(p.provider_id)}
              className={`shrink-0 rounded-full border px-3 py-1 text-xs ${pid === p.provider_id ? 'border-steel bg-steel text-white' : 'border-rule bg-white text-ink'}`}>
              {p.provider_id} · {p.specialty}
            </button>
          ))}
        </div>
      )}
      {prov.loading ? <Loading label="Loading provider history" /> : prov.error ? <ErrorNote message={prov.error} onRetry={() => prov.reload()} /> : (() => {
        const d = prov.data!;
        const p = d.provider;
        const months = d.claims.monthly;
        const maxBilled = Math.max(...months.map((m) => m.billed), 1);
        return (
          <>
            <Card>
              <div className="flex items-start justify-between gap-3">
                <div>
                  <p className="text-[15px] font-semibold text-ink">{p.name}</p>
                  <p className="text-xs text-muted"><span className="id">{p.provider_id}</span> · {p.specialty}{p.years_experience ? ` · ${p.years_experience} yrs experience` : ''}{p.location ? ` · ${p.location}` : ''}</p>
                </div>
                {score && <Risk score={score.final_risk} size="lg" />}
              </div>
              <div className="mt-3 grid grid-cols-2 gap-3 sm:grid-cols-4">
                <Stat label="Claims">{fmtInt(d.claims.count)}</Stat>
                <Stat label="Billed">{fmtMoney(d.claims.billed, true)}</Stat>
                <Stat label="Exposure">{fmtMoney(score?.exposure, true)}</Stat>
                <Stat label="Rules / ML / graph / history">
                  <span className="text-[13px]">{score ? [score.rule_risk, score.ml_risk, score.graph_risk, score.historical_risk].map(fmtScore).join(' / ') : '–'}</span>
                </Stat>
              </div>
              {d.facility && (
                <p className="mt-3 text-xs text-text">
                  Practices at <b>{d.facility.name}</b> (<span className="id">{d.facility.facility_id}</span>, {d.facility.facility_type ?? 'facility'})
                  {d.facility.ownership_group && <> · facility ownership group <span className="id">{d.facility.ownership_group}</span></>}
                  {p.ownership_group && <> · provider ownership group <span className="id">{p.ownership_group}</span></>}
                </p>
              )}
            </Card>

            {score && score.ml_explanation.length > 0 && (
              <Card title="Why the ML model finds this profile unusual">
                <ul className="space-y-1 text-xs">
                  {score.ml_explanation.slice(0, 5).map((m) => (
                    <li key={m.feature} className="flex justify-between gap-2"><span className="text-text">{m.label}</span>
                      <span className="num text-muted">{m.direction} peers ({m.deviation > 0 ? '+' : ''}{m.deviation.toFixed(1)} SD)</span></li>
                  ))}
                </ul>
              </Card>
            )}

            <Card title="Billing history by month">
              {months.length === 0 ? <p className="text-xs text-muted">No claims.</p> : (
                <>
                  <div className="flex h-28 items-end gap-0.5" role="img" aria-label="Monthly billed amount">
                    {months.map((m) => (
                      <div key={m.month} className="group relative flex-1">
                        <div className="w-full rounded-t-sm bg-steel/80 group-hover:bg-ink" style={{ height: `${Math.max(2, (m.billed / maxBilled) * 100)}%` }}
                          title={`${m.month}: ${fmtMoney(m.billed)} across ${m.claims} claims`} />
                      </div>
                    ))}
                  </div>
                  <div className="mt-1 flex justify-between text-[10px] text-muted"><span>{months[0].month}</span><span>{months[months.length - 1].month}</span></div>
                </>
              )}
              {Object.keys(d.claims.top_procedures).length > 0 && (
                <p className="mt-3 text-xs text-muted">Top procedures: {Object.entries(d.claims.top_procedures).slice(0, 6).map(([k, v]) => `${k} (${v})`).join(', ')}</p>
              )}
            </Card>

            <Card title="Rule flags" bodyClass="p-0">
              {d.flags.length === 0 ? <p className="px-4 py-3 text-xs text-muted">No rule flags.</p> : (
                <ul>{d.flags.sort((a, b) => b.amount_at_risk - a.amount_at_risk).map((f) => (
                  <li key={f.rule} className="flex justify-between border-b border-rule/70 px-4 py-2 text-xs last:border-0">
                    <span className="text-text">{ruleLabel(f.rule)}</span><span className="num text-muted">{f.claims} claims · {fmtMoney(f.amount_at_risk)}</span>
                  </li>
                ))}</ul>
              )}
            </Card>

            <Card title="Previous investigations" bodyClass="p-0">
              {d.investigations.length === 0 ? <p className="px-4 py-3 text-xs text-muted">No prior investigations on record.</p> : (
                <ul>{d.investigations.map((i) => (
                  <li key={i.investigation_id} className="border-b border-rule/70 px-4 py-2 text-xs last:border-0">
                    <p className="text-ink"><span className="id">{i.investigation_id}</span> · opened {fmtDate(i.opened_date)} · {i.status ?? 'status unknown'}</p>
                    <p className="text-muted">Outcome: {i.outcome ?? '–'}{i.severity ? ` · severity ${i.severity.toLowerCase()}` : ''}</p>
                    {i.investigator_notes && <p className="mt-0.5 text-text">{i.investigator_notes}</p>}
                  </li>
                ))}</ul>
              )}
              <p className="border-t border-rule px-4 py-2 text-[11px] text-muted">Prior outcomes are context only and may reflect historical bias.</p>
            </Card>

            {score && score.triggered_rules.length > 0 && (
              <p className="text-xs text-muted">Triggered rules: {score.triggered_rules.map(ruleLabel).join(', ')}. Appears in cases: {d.cases.join(', ')}.</p>
            )}
          </>
        );
      })()}
    </div>
  );
}
