import { useState } from 'react';
import { Card, ErrorNote, Loading, Meter, Sheet } from '../../components/ui';
import { api } from '../../api/client';
import { useApi } from '../../hooks/useApi';
import { fmtDate, fmtMoney, ruleLabel } from '../../utils/format';
import FindingForm from './FindingForm';

export default function ClaimsTab({ caseId, disabled, onChanged }: { caseId: string; disabled: boolean; onChanged: () => void }) {
  const claims = useApi(() => api.claims(caseId), [caseId]);
  const [rule, setRule] = useState('');
  const [selected, setSelected] = useState<string[]>([]);
  const [finding, setFinding] = useState(false);
  if (claims.loading) return <Loading label="Loading flagged claims" />;
  if (claims.error) return <ErrorNote message={claims.error} onRetry={() => claims.reload()} />;
  const d = claims.data!;
  const maxRule = Math.max(...d.by_rule.map((r) => r.amount_at_risk), 1);
  const items = rule ? d.items.filter((c) => c.rules.includes(rule)) : d.items;
  const toggle = (id: string) => setSelected((s) => s.includes(id) ? s.filter((x) => x !== id) : [...s, id]);

  return (
    <div className="space-y-4">
      <Card title="Suspicious claims">
        <p className="num text-[13px] text-text">
          <b>{d.total_flagged_claims}</b> flagged claims, <b>{fmtMoney(d.amount_at_risk)}</b> estimated at risk (each claim counted once).
          {d.shown < d.total_flagged_claims && ` Showing the ${d.shown} with the most at risk.`}
        </p>
        <ul className="mt-3 space-y-2">
          {d.by_rule.map((r) => (
            <li key={r.rule}>
              <button onClick={() => setRule(rule === r.rule ? '' : r.rule)} className="w-full text-left" aria-pressed={rule === r.rule}>
                <div className="flex justify-between text-xs">
                  <span className={rule === r.rule ? 'font-semibold text-ink' : 'text-text'}>{ruleLabel(r.rule)}</span>
                  <span className="num text-muted">{r.claims} claims · {fmtMoney(r.amount_at_risk, true)}</span>
                </div>
                <div className="mt-1"><Meter value={r.amount_at_risk} max={maxRule} tone={rule === r.rule ? 'ink' : 'steel'} /></div>
              </button>
            </li>
          ))}
        </ul>
        {rule && <button className="mt-2 text-xs text-steel underline" onClick={() => setRule('')}>Show all rules</button>}
      </Card>

      {d.top_members.length > 0 && (
        <Card title="Members with the most flagged claims" bodyClass="p-0">
          <ul className="grid grid-cols-2 sm:grid-cols-3">
            {d.top_members.slice(0, 6).map((m) => (
              <li key={m.member_id} className="border-b border-r border-rule/70 px-4 py-2 text-xs">
                <span className="id text-ink">{m.member_id}</span>
                <p className="text-muted">{m.flagged_claims} flagged{m.age ? ` · age ${m.age}` : ''}{m.location ? ` · ${m.location}` : ''}</p>
              </li>
            ))}
          </ul>
        </Card>
      )}

      <ul className="space-y-2">
        {items.map((c) => (
          <li key={c.claim_id} className={`rounded-lg border bg-white p-3 ${selected.includes(c.claim_id) ? 'border-steel' : 'border-rule'}`}>
            <div className="flex items-start gap-2.5">
              <input type="checkbox" className="mt-1" checked={selected.includes(c.claim_id)} onChange={() => toggle(c.claim_id)}
                aria-label={`Select claim ${c.claim_id}`} />
              <div className="min-w-0 flex-1">
                <div className="flex flex-wrap items-baseline justify-between gap-x-2">
                  <span className="id text-[13px] text-ink">{c.claim_id}</span>
                  <span className="num text-[13px] text-ink">{fmtMoney(c.claim_amount)} <span className="text-xs text-crit">({fmtMoney(c.amount_at_risk)} at risk)</span></span>
                </div>
                <p className="num text-xs text-muted">
                  {fmtDate(c.service_date)} · {c.procedure_code}{c.quantity > 1 ? ` ×${c.quantity}` : ''} · {c.provider_id}
                  {c.facility_id ? ` at ${c.facility_id}` : ''} · {c.status.toLowerCase()}
                </p>
                <p className="text-xs text-muted">
                  Member <span className="id">{c.member_id}</span>
                  {c.member && ` · ${[c.member.age && `age ${c.member.age}`, c.member.gender, c.member.location,
                    c.member.enrollment_date && `enrolled ${fmtDate(c.member.enrollment_date)}`].filter(Boolean).join(', ')}`}
                  {c.referral_provider_id && ` · referred by ${c.referral_provider_id}`}
                </p>
                <div className="mt-1.5 flex flex-wrap gap-1">
                  {c.rules.map((r) => <span key={r} className="rounded bg-high-50 px-1.5 py-px text-[11px] text-high">{ruleLabel(r)}</span>)}
                </div>
                {c.details[0] && <p className="mt-1 text-[11px] text-muted">{c.details[0]}</p>}
              </div>
            </div>
          </li>
        ))}
      </ul>

      {selected.length > 0 && (
        <div className="sticky bottom-16 z-20 flex items-center gap-2 rounded-lg border border-ink/20 bg-white p-2 shadow-md">
          <span className="flex-1 pl-1 text-xs text-ink">{selected.length} claim(s) selected</span>
          <button className="text-xs text-muted underline" onClick={() => setSelected([])}>Clear</button>
          <button className="rounded bg-steel px-3 py-1.5 text-xs font-medium text-white hover:bg-steel-dark disabled:opacity-50" disabled={disabled}
            onClick={() => setFinding(true)}>Record finding</button>
        </div>
      )}
      {finding && (
        <Sheet title="Record finding about selected claims" onClose={() => setFinding(false)}>
          <FindingForm caseId={caseId} claimIds={selected} disabled={disabled}
            onSaved={() => { setFinding(false); setSelected([]); onChanged(); }} />
        </Sheet>
      )}
    </div>
  );
}
