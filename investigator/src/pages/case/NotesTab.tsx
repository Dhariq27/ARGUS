import { api } from '../../api/client';
import { Card, ErrorNote, Loading } from '../../components/ui';
import { useApi } from '../../hooks/useApi';
import type { Evidence, Finding } from '../../types';
import { fmtDateTime, sentence, VERDICT_LABEL } from '../../utils/format';
import FindingForm from './FindingForm';

const ACTION_LABEL: Record<string, string> = {
  CASE_OPENED: 'Case opened by analysis', CASE_ASSIGNED: 'Case assigned', NOTE_ADDED: 'Note',
  STATUS_CHANGED: 'Status changed', CASE_ESCALATED: 'Escalated to SIU', CASE_CLOSED: 'Case closed',
  INVESTIGATOR_DECISION: 'Decision recorded', EVIDENCE_REVIEWED: 'Evidence reviewed', FINDING_ADDED: 'Finding added',
  BRIEF_GENERATED: 'Brief generated', CASE_VIEWED: 'Case viewed', EVIDENCE_VIEWED: 'Evidence viewed',
};
const QUIET = new Set(['CASE_VIEWED', 'EVIDENCE_VIEWED']);

export default function NotesTab({ caseId, findings, evidence, disabled, onChanged }: {
  caseId: string; findings: Finding[]; evidence: Evidence[]; disabled: boolean; onChanged: () => void;
}) {
  const activity = useApi(() => api.activity(caseId), [caseId, findings.length]);
  const titles = Object.fromEntries(evidence.map((e) => [e.evidence_id, e.title]));
  const log = (activity.data?.items ?? []).filter((a) => !QUIET.has(a.action));

  return (
    <div className="grid grid-cols-1 gap-4 lg:grid-cols-2">
      <div className="space-y-4">
        <Card title="Record a finding">
          <FindingForm caseId={caseId} evidence={evidence} disabled={disabled} onSaved={() => { onChanged(); activity.reload(true); }} />
        </Card>
        <Card title={`Findings (${findings.length})`} bodyClass="p-0">
          {findings.length === 0 ? <p className="px-4 py-3 text-xs text-muted">No findings yet.</p> : (
            <ul>{findings.map((f) => (
              <li key={f.finding_id} className="border-b border-rule/70 px-4 py-2.5 last:border-0">
                <p className="text-[11px] text-muted"><span className="font-medium text-ink">{f.category}</span> · {f.created_by}, {fmtDateTime(f.created_at)}</p>
                <p className="text-[13px] text-text">{f.summary}</p>
                {f.evidence_ids.length > 0 && <p className="text-[11px] text-muted">Evidence: {f.evidence_ids.map((id) => titles[id] ?? id).join('; ')}</p>}
                {f.claim_ids.length > 0 && <p className="text-[11px] text-muted">Claims: <span className="id">{f.claim_ids.join(', ')}</span></p>}
              </li>
            ))}</ul>
          )}
        </Card>
      </div>
      <Card title="Case activity" bodyClass="p-0">
        {activity.loading && !activity.data ? <Loading /> : activity.error ? <div className="p-4"><ErrorNote message={activity.error} /></div> : (
          <ol className="max-h-[70vh] overflow-y-auto">
            {log.map((a) => (
              <li key={a.log_id} className="border-b border-rule/70 px-4 py-2 text-xs last:border-0">
                <p className="text-ink">
                  <span className="font-medium">{ACTION_LABEL[a.action] ?? sentence(a.action)}</span>
                  {a.details?.to_status && a.details?.from_status !== a.details?.to_status ? ` → ${sentence(String(a.details.to_status))}` : ''}
                  {a.details?.assignee ? ` to ${String(a.details.assignee)}` : ''}
                  {a.details?.verdict ? `: ${VERDICT_LABEL[String(a.details.verdict)] ?? 'cleared'} “${String(a.details.title ?? '')}”` : ''}
                  {a.details?.closure_outcome ? ` (${String(a.details.closure_outcome)})` : ''}
                </p>
                <p className="text-muted">{a.user_id}, {fmtDateTime(a.timestamp)}</p>
                {a.notes && <p className="mt-0.5 whitespace-pre-wrap text-text">{a.notes}</p>}
              </li>
            ))}
            {!log.length && <li className="px-4 py-3 text-xs text-muted">No activity yet.</li>}
          </ol>
        )}
      </Card>
    </div>
  );
}
