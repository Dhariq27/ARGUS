import { useEffect, useRef, useState } from 'react';
import { ChevronDown, CircleCheck, CircleDashed, CircleHelp, CircleX } from 'lucide-react';
import { api, ApiError } from '../../api/client';
import { Card, ErrorNote, inputClass, Meter } from '../../components/ui';
import type { Evidence, EvidenceRecords, Review, Verdict } from '../../types';
import { fmtDateTime, METHOD_LABEL, VERDICT_LABEL } from '../../utils/format';

type View = 'open' | 'reviewed' | 'all';
const VERDICT_STYLE: Record<Verdict, { icon: typeof CircleCheck; on: string }> = {
  CONFIRMED: { icon: CircleCheck, on: 'border-low bg-low-50 text-low' },
  DISPUTED: { icon: CircleX, on: 'border-crit bg-crit-50 text-crit' },
  NEEDS_RECORDS: { icon: CircleHelp, on: 'border-med bg-med-50 text-med' },
};

export default function EvidenceTab({ caseId, items, reviews, focusId, disabled, onChanged }: {
  caseId: string; items: Evidence[]; reviews: Record<string, Review>; focusId: string | null; disabled: boolean;
  onChanged: () => void;
}) {
  const [local, setLocal] = useState(reviews);
  useEffect(() => setLocal(reviews), [reviews]);
  const checklist = items.filter((e) => e.method !== 'PREDICTION').sort((a, b) => b.strength - a.strength);
  const forecasts = items.filter((e) => e.method === 'PREDICTION');
  const [view, setView] = useState<View>(() => (Object.keys(reviews).length ? 'all' : 'open'));
  const reviewed = checklist.filter((e) => local[e.evidence_id]).length;
  const shown = checklist.filter((e) => view === 'all' || (view === 'open' ? !local[e.evidence_id] : !!local[e.evidence_id]));
  const tally = (v: Verdict) => Object.values(local).filter((r) => r.verdict === v).length;

  return (
    <div className="space-y-3">
      <Card bodyClass="p-4">
        <div className="flex items-baseline justify-between text-[13px]">
          <span className="font-medium text-ink">Evidence checklist</span>
          <span className="num text-muted">{reviewed} of {checklist.length} reviewed</span>
        </div>
        <div className="my-2"><Meter value={reviewed} max={Math.max(checklist.length, 1)} tone={reviewed === checklist.length ? 'low' : 'steel'} /></div>
        <p className="num text-xs text-muted">
          {tally('CONFIRMED')} confirmed · {tally('DISPUTED')} disputed · {tally('NEEDS_RECORDS')} need records.
          Confirm what the data supports, dispute what it doesn't, and flag items that need records before you decide.
        </p>
        <div className="mt-3 flex gap-1" role="tablist">
          {([['open', 'To review'], ['reviewed', 'Reviewed'], ['all', 'All']] as [View, string][]).map(([v, l]) => (
            <button key={v} role="tab" aria-selected={view === v} onClick={() => setView(v)}
              className={`rounded-full border px-3 py-1 text-xs ${view === v ? 'border-steel bg-steel text-white' : 'border-rule bg-white text-ink'}`}>{l}</button>
          ))}
        </div>
      </Card>

      <ul className="space-y-2">
        {shown.map((e) => (
          <EvidenceCard key={e.evidence_id} e={e} caseId={caseId} review={local[e.evidence_id]} disabled={disabled}
            focus={focusId === e.evidence_id}
            onReviewed={(r) => { setLocal((cur) => { const n = { ...cur }; if (r) n[e.evidence_id] = r; else delete n[e.evidence_id]; return n; }); onChanged(); }} />
        ))}
        {!shown.length && <li className="rounded-lg border border-rule bg-white px-4 py-6 text-center text-xs text-muted">
          {view === 'open' ? 'Every evidence item has been reviewed.' : 'Nothing reviewed yet.'}</li>}
      </ul>

      {forecasts.length > 0 && (
        <Card title="Forecasts (context, not reviewable)" bodyClass="p-0">
          <ul>{forecasts.map((e) => (
            <li key={e.evidence_id} className="border-b border-rule/70 px-4 py-2 text-xs last:border-0">
              <p className="font-medium text-ink">{e.title}</p><p className="text-muted">{e.description}</p>
            </li>
          ))}</ul>
        </Card>
      )}
    </div>
  );
}

function EvidenceCard({ e, caseId, review, disabled, focus, onReviewed }: {
  e: Evidence; caseId: string; review?: Review; disabled: boolean; focus: boolean; onReviewed: (r: Review | null) => void;
}) {
  const [open, setOpen] = useState(focus);
  const [note, setNote] = useState(review?.note ?? '');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [records, setRecords] = useState<EvidenceRecords | null>(null);
  const [recErr, setRecErr] = useState<string | null>(null);
  const ref = useRef<HTMLLIElement>(null);
  useEffect(() => { if (focus) ref.current?.scrollIntoView({ block: 'center' }); }, [focus]);

  const save = async (verdict: Verdict | null) => {
    setBusy(true); setError(null);
    try {
      const r = await api.review(caseId, e.evidence_id, verdict, note.trim() || undefined);
      onReviewed(r.review);
    } catch (err) {
      setError(err instanceof ApiError ? err.message : String(err));
    } finally { setBusy(false); }
  };
  const loadRecords = async () => {
    setRecErr(null);
    try { setRecords(await api.evidenceRecords(e.evidence_id)); } catch (err) { setRecErr(err instanceof Error ? err.message : String(err)); }
  };
  const StatusIcon = review ? VERDICT_STYLE[review.verdict].icon : CircleDashed;

  return (
    <li ref={ref} className={`rounded-lg border bg-white ${focus ? 'border-steel' : 'border-rule'}`}>
      <button onClick={() => setOpen((o) => !o)} aria-expanded={open} className="flex w-full items-start gap-2.5 p-3 text-left">
        <StatusIcon className={`mt-0.5 size-4 shrink-0 ${review ? VERDICT_STYLE[review.verdict].on.split(' ').pop() : 'text-muted'}`} />
        <span className="min-w-0 flex-1">
          <span className="block text-[13px] font-medium text-ink">{e.title}</span>
          <span className="block text-xs text-muted">{e.description}</span>
          {review && <span className="mt-0.5 block text-[11px] text-muted">{VERDICT_LABEL[review.verdict]} by {review.reviewed_by}, {fmtDateTime(review.reviewed_at)}</span>}
        </span>
        <span className="flex shrink-0 flex-col items-end gap-1">
          <span className="rounded bg-paper px-1.5 py-px text-[11px] text-text">{METHOD_LABEL[e.method] ?? e.method}</span>
          <span className="num text-[11px] text-muted">strength {Math.round(e.strength * 100)}</span>
        </span>
        <ChevronDown className={`mt-0.5 size-4 shrink-0 text-muted transition-transform ${open ? 'rotate-180' : ''}`} />
      </button>
      {open && (
        <div className="space-y-3 border-t border-rule px-3 pb-3 pt-2.5">
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
            <dt className="text-muted">Evidence ID</dt><dd className="id text-ink">{e.evidence_id}</dd>
            <dt className="text-muted">Source table</dt><dd className="id text-ink">{e.source_table}</dd>
            <dt className="text-muted">Fields</dt><dd className="text-ink">{e.source_fields.join(', ') || '–'}</dd>
            <dt className="text-muted">Records</dt><dd className="num text-ink">{e.source_ids.length}</dd>
            {Object.entries(e.metrics).slice(0, 8).map(([k, v]) => (
              <div key={k} className="contents"><dt className="text-muted">{k.replace(/_/g, ' ')}</dt>
                <dd className="num break-words text-ink">{typeof v === 'object' ? JSON.stringify(v) : String(v)}</dd></div>
            ))}
          </dl>

          {e.source_ids.length > 0 && !records && (
            <button onClick={loadRecords} className="text-xs font-medium text-steel underline">View source records</button>
          )}
          {recErr && <ErrorNote message={recErr} />}
          {records && <RecordsTable r={records} />}

          <div>
            <p className="mb-1.5 text-xs text-muted">Your review</p>
            <div className="grid grid-cols-3 gap-1.5">
              {(Object.keys(VERDICT_STYLE) as Verdict[]).map((v) => {
                const Icon = VERDICT_STYLE[v].icon;
                const on = review?.verdict === v;
                return (
                  <button key={v} disabled={disabled || busy} onClick={() => save(on ? null : v)} aria-pressed={on}
                    className={`inline-flex min-h-9 items-center justify-center gap-1 rounded border px-1 text-xs font-medium disabled:opacity-50 ${on ? VERDICT_STYLE[v].on : 'border-rule bg-white text-ink'}`}>
                    <Icon className="size-3.5" />{VERDICT_LABEL[v]}
                  </button>
                );
              })}
            </div>
            <input className={`${inputClass} mt-2 w-full text-[13px]`} value={note} onChange={(ev) => setNote(ev.target.value)}
              placeholder="Optional note, saved with your verdict" disabled={disabled} />
            {error && <div className="mt-2"><ErrorNote message={error} /></div>}
          </div>
        </div>
      )}
    </li>
  );
}

function RecordsTable({ r }: { r: EvidenceRecords }) {
  if (!r.rows.length) return <p className="text-xs text-muted">{r.note ?? 'No source rows available.'}</p>;
  const cols = (r.columns ?? Object.keys(r.rows[0])).filter((c) => !['diagnosis_code', 'investigator_notes'].includes(c));
  return (
    <div>
      <p className="mb-1 text-[11px] text-muted">Showing {r.rows.length} of {r.total_ids} record(s) from <span className="id">{r.source_table}</span></p>
      <div className="max-h-72 overflow-auto rounded border border-rule">
        <table className="w-full text-[11px]">
          <thead className="sticky top-0 bg-paper text-left text-muted"><tr>{cols.map((c) => <th key={c} className="whitespace-nowrap px-2 py-1 font-medium">{c.replace(/_/g, ' ')}</th>)}</tr></thead>
          <tbody>
            {r.rows.map((row, i) => (
              <tr key={i} className="border-t border-rule/70">
                {cols.map((c) => <td key={c} className="num whitespace-nowrap px-2 py-1 text-ink">{Array.isArray(row[c]) ? (row[c] as string[]).join(', ') : String(row[c] ?? '–')}</td>)}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </div>
  );
}
