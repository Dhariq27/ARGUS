import { useState } from 'react';
import { Copy, Sparkles } from 'lucide-react';
import { api, ApiError } from '../../api/client';
import { Button, Card, Empty, ErrorNote, Loading } from '../../components/ui';
import { useApi } from '../../hooks/useApi';
import { fmtDateTime } from '../../utils/format';

const SECTION_TITLES: Record<string, string> = {
  investigation_summary: 'Investigation summary', observed_evidence: 'Observed evidence', timeline: 'Timeline',
  network_context: 'Network context', financial_impact: 'Financial impact', risk_interpretation: 'Risk interpretation',
  recommended_human_action: 'Recommended human action', limitations: 'Limitations',
};

export default function BriefTab({ caseId, disabled }: { caseId: string; disabled: boolean }) {
  const b = useApi(() => api.brief(caseId), [caseId]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [copied, setCopied] = useState(false);
  const generate = async () => {
    setBusy(true); setError(null);
    try { b.setData(await api.generateBrief(caseId)); } catch (e) { setError(e instanceof ApiError ? e.message : String(e)); } finally { setBusy(false); }
  };
  if (b.loading) return <Loading label="Loading brief" />;
  if (b.error) return <ErrorNote message={b.error} onRetry={() => b.reload()} />;
  const brief = b.data?.brief;
  const copy = async () => {
    try { await navigator.clipboard.writeText(brief!.markdown); setCopied(true); window.setTimeout(() => setCopied(false), 1500); } catch { /* clipboard blocked */ }
  };
  return (
    <Card title="AI investigation summary" action={
      <div className="flex gap-1.5">
        {brief && <Button variant="ghost" onClick={copy}><Copy className="size-3.5" />{copied ? 'Copied' : 'Copy'}</Button>}
        <Button disabled={disabled || busy} onClick={generate}><Sparkles className="size-3.5" />{busy ? 'Generating…' : brief ? 'Regenerate' : 'Generate'}</Button>
      </div>}>
      {error && <div className="mb-3"><ErrorNote message={error} /></div>}
      {!brief ? (
        <Empty title="No brief yet" body="Generate a structured brief from this case's evidence package. Every statement cites evidence IDs; risk is never computed by the AI." />
      ) : (
        <article className="space-y-4">
          <p className="text-[11px] text-muted">
            Generated {fmtDateTime(brief.created_at)} by {brief.created_by} using {brief.generator === 'template' ? 'the deterministic template' : brief.generator}.
            {brief.notice && ` ${brief.notice}`}
          </p>
          {Object.keys(SECTION_TITLES).map((k) => (
            <section key={k}>
              <h3 className="mb-1 text-[13px] font-semibold text-ink">{SECTION_TITLES[k]}</h3>
              <ul className={`list-disc space-y-1 pl-4 text-[13px] text-text ${k === 'timeline' ? 'num' : ''}`}>
                {(brief.sections[k] ?? []).map((line, i) => <li key={i} className="leading-relaxed">{line}</li>)}
              </ul>
            </section>
          ))}
        </article>
      )}
    </Card>
  );
}
