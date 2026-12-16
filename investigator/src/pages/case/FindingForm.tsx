import { useState } from 'react';
import { api, ApiError } from '../../api/client';
import { Button, ErrorNote, Field, inputClass } from '../../components/ui';
import { useApi } from '../../hooks/useApi';
import type { Evidence } from '../../types';

/** Records a structured finding, optionally tied to evidence items and claims. */
export default function FindingForm({ caseId, evidence = [], claimIds = [], disabled, onSaved }: {
  caseId: string; evidence?: Evidence[]; claimIds?: string[]; disabled: boolean; onSaved: () => void;
}) {
  const meta = useApi(() => api.meta(), []);
  const [category, setCategory] = useState('');
  const [summary, setSummary] = useState('');
  const [linked, setLinked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const linkable = evidence.filter((e) => e.method !== 'PREDICTION');

  const save = async () => {
    setBusy(true); setError(null);
    try {
      await api.addFinding(caseId, { category, summary: summary.trim(), evidence_ids: linked, claim_ids: claimIds });
      setCategory(''); setSummary(''); setLinked([]);
      onSaved();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally { setBusy(false); }
  };

  return (
    <div className="space-y-3">
      <Field label="Category">
        <select className={inputClass} value={category} onChange={(e) => setCategory(e.target.value)}>
          <option value="">Select…</option>
          {(meta.data?.finding_categories ?? []).map((c) => <option key={c}>{c}</option>)}
        </select>
      </Field>
      <Field label="Finding" hint="State what you verified and how. Avoid conclusions about intent.">
        <textarea className={`${inputClass} h-24 py-2`} value={summary} onChange={(e) => setSummary(e.target.value)}
          placeholder="e.g. Remittance records confirm 12 duplicate MRI claims on 4 service dates." />
      </Field>
      {claimIds.length > 0 && <p className="text-xs text-muted">Linked claims: <span className="id text-ink">{claimIds.join(', ')}</span></p>}
      {linkable.length > 0 && (
        <details className="text-xs">
          <summary className="cursor-pointer text-steel">Link evidence items ({linked.length} selected)</summary>
          <ul className="mt-2 max-h-40 space-y-1 overflow-y-auto">
            {linkable.map((e) => (
              <li key={e.evidence_id}>
                <label className="flex items-start gap-2">
                  <input type="checkbox" className="mt-0.5" checked={linked.includes(e.evidence_id)}
                    onChange={(ev) => setLinked((l) => ev.target.checked ? [...l, e.evidence_id] : l.filter((x) => x !== e.evidence_id))} />
                  <span className="text-text">{e.title}</span>
                </label>
              </li>
            ))}
          </ul>
        </details>
      )}
      {error && <ErrorNote message={error} />}
      <Button variant="primary" className="w-full" disabled={disabled || busy || !category || summary.trim().length < 5} onClick={save}>
        {busy ? 'Saving…' : 'Save finding'}
      </Button>
    </div>
  );
}
