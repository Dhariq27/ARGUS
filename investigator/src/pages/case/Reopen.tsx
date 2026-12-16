import { useState } from 'react';
import { RotateCcw } from 'lucide-react';
import { api, ApiError } from '../../api/client';
import { Button, ErrorNote, Field, inputClass, Sheet } from '../../components/ui';
import type { ReopenRequest } from '../../types';
import { fmtDateTime } from '../../utils/format';

const TONE = { PENDING: 'border-med/30 bg-med-50 text-med', APPROVED: 'border-low/30 bg-low-50 text-low',
  REJECTED: 'border-crit/25 bg-crit-50 text-crit' } as const;
const LABEL = { PENDING: 'Reopen request pending', APPROVED: 'Reopen approved', REJECTED: 'Reopen request rejected' } as const;

/** Status of the investigator's latest reopen request for this case. */
export function ReopenStatusCard({ r }: { r: ReopenRequest }) {
  return (
    <div className={`rounded-lg border px-3.5 py-2.5 text-xs ${TONE[r.status]}`} role="status">
      <p className="flex items-center gap-1.5 text-[13px] font-semibold"><RotateCcw className="size-3.5" />{LABEL[r.status]}</p>
      <p className="mt-0.5">Requested by {r.requested_by}, {fmtDateTime(r.requested_at)}: &ldquo;{r.reason}&rdquo;</p>
      {r.status === 'PENDING' && <p className="mt-0.5">An administrator will review it. The case stays closed and read-only until then.</p>}
      {r.status !== 'PENDING' && r.decided_at && (
        <p className="mt-0.5">{r.status === 'APPROVED' ? 'Approved' : 'Rejected'} {fmtDateTime(r.decided_at)}
          {r.decision_note && <>: &ldquo;{r.decision_note}&rdquo;</>}
          {r.status === 'REJECTED' && '. The case remains closed.'}</p>
      )}
    </div>
  );
}

/** Ask an administrator to reopen a closed case (e.g. submitted by mistake). */
export function ReopenSheet({ caseId, onClose, onDone }: { caseId: string; onClose: () => void; onDone: () => void }) {
  const [reason, setReason] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const submit = async () => {
    setBusy(true); setError(null);
    try {
      await api.requestReopen(caseId, reason.trim());
      onDone();
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally { setBusy(false); }
  };
  return (
    <Sheet title="Request reopen" onClose={onClose}>
      <div className="space-y-3">
        <p className="text-xs text-muted">An administrator reviews the request. If approved, the same case reopens with all its evidence, notes and findings.</p>
        <Field label="Reason" hint="At least 10 characters.">
          <textarea className={`${inputClass} h-28 py-2`} value={reason} onChange={(e) => setReason(e.target.value)} autoFocus maxLength={1000}
            placeholder="e.g. Case was accidentally submitted before the investigation was completed." />
        </Field>
        {error && <ErrorNote message={error} />}
        <Button variant="primary" className="w-full" disabled={busy || reason.trim().length < 10} onClick={submit}>
          {busy ? 'Sending…' : 'Send reopen request'}
        </Button>
      </div>
    </Sheet>
  );
}
