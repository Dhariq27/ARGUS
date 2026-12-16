import { useState } from 'react';
import { ArrowUpRight, CircleCheck, Eye, FileCheck2, NotebookPen, TriangleAlert } from 'lucide-react';
import { api } from '../../api/client';
import { Button, ErrorNote, Field, inputClass, Sheet } from '../../components/ui';
import { useApi } from '../../hooks/useApi';
import type { Workspace } from '../../types';
import { statusLabel } from '../../utils/format';

const CHOICES = [
  { action: 'MARK_UNDER_REVIEW', label: 'Mark under review', icon: Eye, body: 'You are actively investigating this case.' },
  { action: 'MONITOR', label: 'Monitor', icon: FileCheck2, body: 'Not enough to act on now; keep watching for new activity.' },
  { action: 'ESCALATE', label: 'Escalate to SIU', icon: ArrowUpRight, body: 'Hand the case to the SIU for formal action.' },
  { action: 'CLOSE', label: 'Record outcome & close', icon: CircleCheck, body: 'Record what the investigation concluded.' },
] as const;

/** Investigator decisions. Server-side rules (e.g. LOW-evidence escalation needs a justification) still apply. */
export default function ActionSheet({ initial, c, onClose, onDone, describeError }: {
  initial: string; c: Workspace; onClose: () => void; onDone: () => void; describeError: (e: unknown) => string;
}) {
  const [action, setAction] = useState(initial === 'MENU' ? '' : initial);
  const [notes, setNotes] = useState('');
  const [outcome, setOutcome] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const meta = useApi(() => api.meta(), []);
  const weak = c.evidence_strength === 'LOW';
  const reviewed = Object.keys(c.reviews).length;

  const submit = async () => {
    setBusy(true); setError(null);
    try {
      await api.action(c.case_id, { action, notes: notes.trim() || undefined, closure_outcome: action === 'CLOSE' ? outcome : undefined });
      onDone();
    } catch (e) {
      setError(describeError(e));
    } finally { setBusy(false); }
  };

  if (!action) {
    return (
      <Sheet title="Update case" onClose={onClose}>
        <p className="mb-3 text-xs text-muted">Current status: <span className="font-medium text-ink">{statusLabel(c.status)}</span></p>
        <ul className="space-y-2">
          {CHOICES.filter((ch) => !(ch.action === 'MARK_UNDER_REVIEW' && c.status === 'UNDER_REVIEW')).map((ch) => (
            <li key={ch.action}>
              <button onClick={() => setAction(ch.action)}
                className="flex w-full items-start gap-3 rounded-lg border border-rule p-3 text-left hover:border-ink/40">
                <ch.icon className="mt-0.5 size-4 shrink-0 text-steel" />
                <span><span className="block text-sm font-medium text-ink">{ch.label}</span><span className="block text-xs text-muted">{ch.body}</span></span>
              </button>
            </li>
          ))}
        </ul>
      </Sheet>
    );
  }

  const isNote = action === 'ADD_NOTE';
  const title = isNote ? 'Add investigation note' : CHOICES.find((ch) => ch.action === action)?.label ?? action;
  const needsJustification = action === 'ESCALATE' && weak;
  const canSubmit = (isNote ? notes.trim().length > 0 : true) && (action !== 'CLOSE' || !!outcome)
    && (!needsJustification || notes.trim().length >= 15);

  return (
    <Sheet title={title} onClose={onClose}>
      <div className="space-y-3">
        {action === 'ESCALATE' && (
          <p className={`flex items-start gap-1.5 rounded px-2.5 py-2 text-xs ${weak ? 'bg-med-50 text-med' : 'bg-steel-50 text-steel'}`}>
            <TriangleAlert className="mt-px size-3.5 shrink-0" />
            {weak ? 'This case has LOW system evidence strength. Explain the additional evidence you reviewed (at least 15 characters).'
              : `You have reviewed ${reviewed} evidence item(s). Summarise why this needs SIU action.`}
          </p>
        )}
        {action === 'CLOSE' && (
          <Field label="Investigation outcome">
            <select className={inputClass} value={outcome} onChange={(e) => setOutcome(e.target.value)}>
              <option value="">Select outcome…</option>
              {(meta.data?.closure_outcomes ?? []).map((o) => <option key={o}>{o}</option>)}
            </select>
          </Field>
        )}
        <Field label={isNote ? 'Note' : needsJustification ? 'Justification (required)' : 'Note (optional)'}>
          <textarea className={`${inputClass} h-28 py-2`} value={notes} onChange={(e) => setNotes(e.target.value)} autoFocus={isNote}
            placeholder={isNote ? 'What did you do or learn? e.g. Called facility billing office; records due Friday.' : 'Context for the audit trail'} />
        </Field>
        {error && <ErrorNote message={error} />}
        <div className="flex gap-2">
          {initial === 'MENU' && <Button onClick={() => { setAction(''); setError(null); }}>Back</Button>}
          <Button variant={action === 'CLOSE' ? 'danger' : 'primary'} className="flex-1" disabled={!canSubmit || busy} onClick={submit}>
            {isNote ? <><NotebookPen className="size-4" />Save note</> : busy ? 'Saving…' : `Confirm: ${title}`}
          </Button>
        </div>
        <p className="text-[11px] text-muted">Recorded in the case audit trail under your name and visible to administrators.</p>
      </div>
    </Sheet>
  );
}
