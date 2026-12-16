import { useEffect, useState } from 'react';
import { Link, Navigate, useParams } from 'react-router-dom';
import {
  ChevronDown, ChevronLeft, ChevronRight, CircleCheck, Download, FileText, Info, ShieldCheck, Sparkles,
} from 'lucide-react';
import {
  Button, CompositionBar, EmptyState, ErrorState, Field, inputClass, Loading, Panel, RiskScore, SeverityBadge,
  StatusPill, StrengthBadge,
} from '../components/ui';
import { NetworkGraph, NodeDetails } from '../components/NetworkGraph';
import { useApi } from '../hooks/useApi';
import { api, ApiError } from '../services/api';
import { fmtDate, fmtDateTime, fmtInt, fmtMoney, fmtScore, recLabel, ruleLabel, sentence } from '../utils/format';
import type { Brief, CaseDetail, Evidence, EvidenceRecords, GraphNode } from '../types';
import { LoadDemoButton } from './Dashboard';

const COMPONENT_COLORS = { rules: '#101D2C', ml: '#176B68', graph: '#6B4E8A', historical: '#9FC2BE' };
const METHOD_LABEL: Record<string, string> = {
  RULE: 'Rule', ML: 'ML anomaly', GRAPH: 'Graph', HISTORY: 'History', PREDICTION: 'Forecast', TREND: 'Trend',
};

export function WorkbenchLanding() {
  const top = useApi(() => api.cases({ sort: 'priority', limit: 1 }), []);
  if (top.loading) return <Loading label="Finding the highest-priority case" />;
  if (top.error) {
    return <Panel><EmptyState title="No cases to investigate yet" body={top.error} action={<LoadDemoButton onDone={top.reload} />} /></Panel>;
  }
  const first = top.data?.items[0];
  return first ? <Navigate to={`/cases/${first.case_id}`} replace /> : <Panel><EmptyState title="The queue is empty" /></Panel>;
}

function recommendationTone(rec: string) {
  if (rec.startsWith('PRIORITIZE')) return 'border-crit/30 bg-crit-50 text-crit';
  if (rec.startsWith('REQUEST')) return 'border-high/30 bg-high-50 text-high';
  return 'border-steel/30 bg-steel-50 text-steel';
}

function RiskBreakdown({ c }: { c: CaseDetail }) {
  const rc = c.risk_components;
  const parts = [
    { key: 'rules', label: 'Rules', ...rc.rules },
    { key: 'ml', label: 'ML anomaly', ...rc.ml },
    { key: 'graph', label: 'Graph', ...rc.graph },
    { key: 'historical', label: 'Historical', ...rc.historical },
  ] as const;
  const weighted = parts.map((p) => ({ label: p.label, value: p.score * (p.weight ?? 0), color: COMPONENT_COLORS[p.key] }));
  const blend = weighted.reduce((a, p) => a + p.value, 0);
  const floored = c.risk_score > blend + 0.5;
  return (
    <div>
      <div className="flex items-end justify-between">
        <div>
          <p className="text-xs text-muted">Risk score</p>
          <RiskScore score={c.risk_score} size="lg" />
        </div>
        <p className="max-w-56 text-right text-[11px] text-muted">Elevated FWA risk requiring review. Not a probability of fraud.</p>
      </div>
      <div className="mt-3"><CompositionBar parts={weighted} total={c.risk_score} /></div>
      <table className="mt-3 w-full text-[13px]">
        <tbody>
          {parts.map((p) => (
            <tr key={p.key} className="border-b border-rule/70 align-top last:border-0">
              <td className="py-1.5 pr-2">
                <span className="inline-flex items-center gap-1.5 font-medium text-ink">
                  <span className="size-2 rounded-sm" style={{ background: COMPONENT_COLORS[p.key] }} />{p.label}
                </span>
                <p className="text-[11px] leading-snug text-muted">{p.explanation}</p>
              </td>
              <td className="num py-1.5 text-right text-ink">{fmtScore(p.score)}</td>
              <td className="num w-14 py-1.5 text-right text-xs text-muted">× {(p.weight ?? 0).toFixed(2)}</td>
            </tr>
          ))}
          <tr>
            <td className="pt-2 font-semibold text-ink">Final</td>
            <td className="num pt-2 text-right font-semibold text-ink">{fmtScore(c.risk_score)}</td>
            <td className="num pt-2 text-right text-xs text-muted">{floored ? 'rule floor' : `= ${blend.toFixed(0)}`}</td>
          </tr>
        </tbody>
      </table>
      {floored && <p className="mt-1 text-[11px] text-muted">{rc.final.explanation}</p>}
    </div>
  );
}

function FutureRisk({ c }: { c: CaseDetail }) {
  const pts = [{ h: '30 days', v: c.future_risk_30 }, { h: '60 days', v: c.future_risk_60 }, { h: '90 days', v: c.future_risk_90 }];
  return (
    <div>
      <p className="text-xs text-muted">Predicted repeat/escalation risk</p>
      <div className="mt-2 grid grid-cols-3 gap-2">
        {pts.map((p) => (
          <div key={p.h} className="rounded border border-rule px-2 py-2 text-center">
            <p className="num text-xl font-semibold text-ink">{fmtScore(p.v)}</p>
            <p className="text-[11px] text-muted">{p.h}</p>
          </div>
        ))}
      </div>
      <p className="mt-2 text-[11px] leading-snug text-muted">
        Hybrid model: an LSTM over 16 weeks of billing and flag history feeds gradient-boosted trees. Predicts continued
        rule-flagged activity, not fraud.
      </p>
    </div>
  );
}

function RecordsTable({ evidenceId }: { evidenceId: string }) {
  const r = useApi<EvidenceRecords>(() => api.evidenceRecords(evidenceId), [evidenceId]);
  if (r.loading) return <Loading label="Loading source records" />;
  if (r.error) return <ErrorState message={r.error} />;
  const d = r.data!;
  if (!d.rows.length) return <p className="text-xs text-muted">{d.note ?? 'No row-level records for this evidence item.'}</p>;
  const cols = (d.columns ?? Object.keys(d.rows[0])).filter((c) => !['diagnosis_code', 'investigator_notes'].includes(c));
  return (
    <div className="overflow-x-auto">
      <p className="mb-1 text-[11px] text-muted">Showing {d.rows.length} of {fmtInt(d.total_ids)} source records from <span className="id">{d.source_table}</span></p>
      <table className="w-full text-[11px]">
        <thead><tr className="border-b border-rule text-left text-muted">{cols.map((c) => <th key={c} className="px-1.5 py-1 font-medium whitespace-nowrap">{c}</th>)}</tr></thead>
        <tbody>
          {d.rows.map((row, i) => (
            <tr key={i} className="border-b border-rule/60">
              {cols.map((c) => {
                const v = row[c];
                return <td key={c} className="px-1.5 py-1 whitespace-nowrap num">
                  {Array.isArray(v) ? v.map((x) => ruleLabel(String(x))).join(', ')
                    : c === 'claim_amount' ? fmtMoney(v as number) : v === null ? '–' : String(v)}
                </td>;
              })}
            </tr>
          ))}
        </tbody>
      </table>
    </div>
  );
}

function EvidenceItem({ e, defaultOpen = false }: { e: Evidence; defaultOpen?: boolean }) {
  const [open, setOpen] = useState(defaultOpen);
  const [records, setRecords] = useState(false);
  const weak = e.title.includes('(weak signal)');
  return (
    <li className="border-b border-rule/70 last:border-0">
      <button className="flex w-full items-start gap-2.5 px-4 py-2.5 text-left hover:bg-paper" onClick={() => setOpen(!open)} aria-expanded={open}>
        {weak ? <Info className="mt-0.5 size-4 shrink-0 text-muted" aria-hidden /> : <CircleCheck className="mt-0.5 size-4 shrink-0 text-ink" aria-hidden />}
        <span className="flex-1">
          <span className={`block text-[13px] ${weak ? 'text-muted' : 'font-medium text-ink'}`}>{e.title}</span>
          {!open && <span className="block text-xs text-muted line-clamp-1">{e.description}</span>}
        </span>
        <span className="flex shrink-0 items-center gap-2">
          <span className="rounded bg-paper px-1.5 py-px text-[11px] text-text">{METHOD_LABEL[e.method] ?? e.method}</span>
          <span className="num w-8 text-right text-xs text-muted" title="Signal strength">{(e.strength * 100).toFixed(0)}</span>
          {open ? <ChevronDown className="size-4 text-muted" /> : <ChevronRight className="size-4 text-muted" />}
        </span>
      </button>
      {open && (
        <div className="space-y-2 bg-paper/50 px-4 pb-3 pl-11 text-[13px]">
          <p className="text-text">{e.description}</p>
          <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5 text-xs">
            <dt className="text-muted">Evidence ID</dt><dd className="id">{e.evidence_id}</dd>
            <dt className="text-muted">Source table</dt><dd className="id">{e.source_table}</dd>
            <dt className="text-muted">Data fields</dt><dd>{e.source_fields.join(', ') || '–'}</dd>
            <dt className="text-muted">Source records</dt>
            <dd><span className="num">{fmtInt(e.source_ids.length)}</span>
              {e.source_ids.length > 0 && <span className="id text-muted">: {e.source_ids.slice(0, 6).join(', ')}{e.source_ids.length > 6 ? ', …' : ''}</span>}</dd>
          </dl>
          {['claims', 'referrals', 'investigations', 'relationships'].includes(e.source_table) && e.source_ids.length > 0 && (
            records ? <RecordsTable evidenceId={e.evidence_id} />
              : <Button variant="ghost" className="!px-0" onClick={() => setRecords(true)}>View source records</Button>
          )}
        </div>
      )}
    </li>
  );
}

function Timeline({ caseId }: { caseId: string }) {
  const t = useApi(() => api.timeline(caseId), [caseId]);
  if (t.loading) return <Loading label="Loading timeline" />;
  if (t.error) return <ErrorState message={t.error} />;
  const items = t.data!.items;
  const tone: Record<string, string> = { PRIOR_INVESTIGATION: 'bg-crit', SIGNAL: 'bg-high', THRESHOLD: 'bg-crit', CASE: 'bg-ink',
    REFERRAL: 'bg-steel', OWNERSHIP: 'bg-[#6B4E8A]', VOLUME: 'bg-med', CLAIM: 'bg-[#9FC2BE]' };
  return (
    <ol className="relative ml-2 border-l border-rule">
      {items.map((e) => (
        <li key={e.timeline_id} className="relative pb-3 pl-5 last:pb-0">
          <span className={`absolute -left-[5px] top-1.5 size-2.5 rounded-full ring-2 ring-white ${tone[e.event_type] ?? 'bg-muted'}`} />
          <p className="num text-xs text-muted">{fmtDate(e.event_date)} <span className="ml-1 text-[11px]">{sentence(e.event_type)}</span></p>
          <p className="text-[13px] text-ink">{e.description}</p>
          {e.source_id && <p className="text-[11px] text-muted">Source: <span className="id">{e.source_table ?? ''} {e.source_id}</span></p>}
        </li>
      ))}
    </ol>
  );
}

function CaseNetwork({ caseId }: { caseId: string }) {
  const g = useApi(() => api.caseNetwork(caseId), [caseId]);
  const [sel, setSel] = useState<GraphNode | null>(null);
  if (g.loading) return <Loading label="Building network view" />;
  if (g.error) return <ErrorState message={g.error} />;
  const v = g.data!;
  if (!v.nodes.length) return <EmptyState title="No network data" body={v.warning} />;
  return (
    <div className="grid gap-4 lg:grid-cols-[1fr_260px]">
      <div>
        {v.network && <p className="mb-2 text-xs text-muted">{v.network.summary}</p>}
        <NetworkGraph view={v} height={460} onSelect={setSel} />
        <p className="mt-1 text-[11px] text-muted">Click a node to inspect it. Provider ring colour shows risk; arrows show referral direction and volume.</p>
      </div>
      <div className="rounded border border-rule p-3"><p className="mb-2 text-xs font-semibold text-ink">Node details</p><NodeDetails node={sel} /></div>
    </div>
  );
}

const SECTION_TITLES: Record<string, string> = {
  investigation_summary: 'Investigation summary', observed_evidence: 'Observed evidence', timeline: 'Timeline',
  network_context: 'Network context', financial_impact: 'Financial impact', risk_interpretation: 'Risk interpretation',
  recommended_human_action: 'Recommended human action', limitations: 'Limitations',
};

function BriefPanel({ caseId }: { caseId: string }) {
  const b = useApi(() => api.brief(caseId), [caseId]);
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);
  const generate = async () => {
    setBusy(true); setErr(null);
    try { const r = await api.generateBrief(caseId); b.setData({ brief: r.brief }); } catch (e) { setErr((e as Error).message); }
    finally { setBusy(false); }
  };
  const brief: Brief | null = b.data?.brief ?? null;
  const download = () => {
    if (!brief) return;
    const url = URL.createObjectURL(new Blob([brief.markdown], { type: 'text/markdown' }));
    const a = document.createElement('a'); a.href = url; a.download = `${caseId}-brief.md`; a.click(); URL.revokeObjectURL(url);
  };
  if (b.loading) return <Loading label="Loading brief" />;
  return (
    <div>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <Button variant="primary" onClick={generate} disabled={busy}>
          <Sparkles className="size-3.5" aria-hidden /> {busy ? 'Generating brief…' : brief ? 'Regenerate brief' : 'Generate investigation brief'}
        </Button>
        {brief && <Button onClick={download}><Download className="size-3.5" aria-hidden /> Download (.md)</Button>}
        {brief && <span className="text-xs text-muted">Generated {fmtDateTime(brief.created_at)} by {brief.created_by} using {brief.generator === 'template' ? 'the deterministic template' : brief.generator}</span>}
      </div>
      {err && <ErrorState message={err} />}
      {!brief && !busy && (
        <p className="text-sm text-muted">The brief is written only from the structured evidence on this page (scores, evidence items with source IDs, timeline and network). It never changes the risk calculation.</p>
      )}
      {brief && (
        <article className="space-y-4">
          {brief.notice && <p className="flex items-start gap-2 rounded border border-rule bg-paper px-3 py-2 text-xs text-muted"><Info className="mt-0.5 size-3.5 shrink-0" />{brief.notice}</p>}
          {Object.keys(SECTION_TITLES).map((k) => (
            <section key={k}>
              <h3 className="mb-1 text-[13px] font-semibold text-ink">{SECTION_TITLES[k]}</h3>
              <ul className={`space-y-1 text-[13px] text-text ${k === 'timeline' ? 'num' : ''}`}>
                {(brief.sections[k] ?? []).map((line, i) => <li key={i} className="leading-relaxed">{line}</li>)}
              </ul>
            </section>
          ))}
        </article>
      )}
    </div>
  );
}

// Admin view: assignment only. Investigator workflow actions (notes, review, escalate, close) remain available via the decision API.
function ActionsPanel({ c, onChange }: { c: CaseDetail; onChange: (k: Pick<CaseDetail, 'status' | 'assigned_to' | 'closure_outcome'>) => void }) {
  const [assignee, setAssignee] = useState(c.assigned_to ?? '');
  const [busy, setBusy] = useState(false);
  const [msg, setMsg] = useState<{ ok: boolean; text: string } | null>(null);
  // Investigators come from the shared database (seeded roster + accounts registered in the Investigator PWA).
  // The case stores the investigator's name in `assigned_to`. Re-fetched when the window regains focus.
  const roster = useApi(() => api.investigators(), []);
  useEffect(() => {
    const onFocus = () => roster.reload();
    window.addEventListener('focus', onFocus);
    return () => window.removeEventListener('focus', onFocus);
  }, [roster.reload]);
  const names = (roster.data?.items ?? []).map((i) => i.name);
  // Keep an existing assignee selectable even if it isn't on the roster (e.g. assigned before the roster existed)
  const investigators = c.assigned_to && !names.includes(c.assigned_to) ? [c.assigned_to, ...names] : names;
  const assign = async () => {
    setBusy(true); setMsg(null);
    try {
      const r = await api.decision(c.case_id, { action: 'ASSIGN', assignee });
      onChange(r.case);
      setMsg({ ok: true, text: `Case assigned to ${assignee}; recorded in the audit log.` });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof ApiError ? e.message : String(e) });
    } finally { setBusy(false); }
  };
  // Closed cases are locked: no (re)assignment until an investigator's reopen request is approved.
  const requests = useApi(() => api.reopenRequests({ case_id: c.case_id }), [c.case_id, c.status]);
  const [note, setNote] = useState('');
  const pending = requests.data?.items.find((r) => r.status === 'PENDING');
  const latest = requests.data?.items[0];
  const decide = async (decision: 'approve' | 'reject') => {
    if (!pending) return;
    setBusy(true); setMsg(null);
    try {
      const r = await api.decideReopen(pending.request_id, decision, note.trim() || undefined);
      if (r.case) onChange(r.case);
      setNote('');
      requests.reload();
      setMsg({ ok: true, text: decision === 'approve'
        ? 'Reopen approved. The case is reopened and can be assigned again; recorded in the audit log.'
        : 'Reopen request rejected. The case stays closed; recorded in the audit log.' });
    } catch (e) {
      setMsg({ ok: false, text: e instanceof ApiError ? e.message : String(e) });
    } finally { setBusy(false); }
  };
  if (c.status === 'CLOSED') {
    return (
      <div className="space-y-3">
        <div className="flex flex-col gap-1 text-xs text-muted">
          Assignment status
          <p className="text-[13px] text-ink">
            <span className="font-medium">Closed</span>{c.assigned_to && <> · assigned to {c.assigned_to}</>}
          </p>
          <p>Reassignment unavailable because this case is closed.</p>
        </div>
        {pending ? (
          <div className="space-y-2 rounded border border-rule bg-paper/60 p-3 text-xs">
            <p className="text-ink"><span className="font-medium">Reopen request</span> · Pending</p>
            <p className="text-muted">Requested by {pending.requested_by}, {fmtDateTime(pending.requested_at)}</p>
            <p className="text-text">&ldquo;{pending.reason}&rdquo;</p>
            <input className={`${inputClass} w-full`} value={note} onChange={(e) => setNote(e.target.value)}
              placeholder="Note to the investigator (optional)" aria-label="Decision note" />
            <div className="flex gap-2">
              <Button variant="primary" disabled={busy} onClick={() => decide('approve')}>Approve reopen</Button>
              <Button variant="danger" disabled={busy} onClick={() => decide('reject')}>Reject request</Button>
            </div>
          </div>
        ) : latest && (
          <p className="text-xs text-muted">
            Last reopen request ({latest.requested_by}): {latest.status.toLowerCase()}
            {latest.decided_at && `, ${fmtDateTime(latest.decided_at)}`}{latest.decision_note && ` – “${latest.decision_note}”`}
          </p>
        )}
        {requests.error && <p className="text-xs text-crit" role="status">Couldn't load reopen requests: {requests.error}</p>}
        {msg && <p className={`text-xs ${msg.ok ? 'text-low' : 'text-crit'}`} role="status">{msg.text}</p>}
      </div>
    );
  }
  return (
    <div className="space-y-3">
      <div className="flex flex-col gap-1 text-xs text-muted">
        Assignment status
        <p className="text-[13px] text-ink">
          {c.assigned_to ? <><span className="font-medium">Assigned</span> to {c.assigned_to}</> : <span className="font-medium">Unassigned</span>}
        </p>
        {c.status === 'REOPENED' && <p>Reopened after an approved reopen request. Keep or reassign the investigator.</p>}
      </div>
      <Field label="Investigator">
        <div className="flex gap-2">
          <select className={`${inputClass} flex-1`} value={assignee} onChange={(e) => setAssignee(e.target.value)} aria-label="Investigator">
            <option value="">Select investigator…</option>{investigators.map((i) => <option key={i}>{i}</option>)}
          </select>
          <Button disabled={!assignee || assignee === c.assigned_to || busy} onClick={assign}>
            {c.assigned_to ? 'Reassign' : 'Assign case'}
          </Button>
        </div>
      </Field>
      {roster.error && <p className="text-xs text-crit" role="status">Couldn't load investigators: {roster.error}</p>}
      {msg && <p className={`text-xs ${msg.ok ? 'text-low' : 'text-crit'}`} role="status">{msg.text}</p>}
    </div>
  );
}

function SafetyPanel() {
  const items = [
    'Uses synthetic data only; no real PHI.',
    'The risk score is not a fraud determination.',
    'Human investigator review is required before any action.',
    'Evidence and source records are shown for every important output.',
    'Low-confidence cases are not escalated automatically.',
    'Models can produce false positives and false negatives.',
    'Missing or incomplete data can create or hide signals.',
    'Historical investigation patterns may carry bias.',
    'Final decisions belong to authorised investigators.',
  ];
  return (
    <Panel title={<span className="inline-flex items-center gap-1.5"><ShieldCheck className="size-4" />AI safety and limitations</span>}>
      <ul className="space-y-1 text-xs text-text">{items.map((i) => <li key={i} className="flex gap-1.5"><span className="text-muted">–</span>{i}</li>)}</ul>
    </Panel>
  );
}

type Tab = 'evidence' | 'timeline' | 'network' | 'brief';

export default function Workbench() {
  const { caseId = '' } = useParams();
  const c = useApi(() => api.case(caseId, true), [caseId]);
  const ev = useApi(() => api.evidence(caseId, true), [caseId]);
  const [tab, setTab] = useState<Tab>('evidence');
  useEffect(() => { setTab('evidence'); }, [caseId]);

  if (c.loading && !c.data) return <Loading label="Opening case" />;
  if (c.error) {
    return (
      <div className="space-y-3">
        <Link to="/queue" className="inline-flex items-center gap-1 text-sm text-steel"><ChevronLeft className="size-4" />Back to SIU queue</Link>
        <ErrorState message={c.error} onRetry={c.reload} />
      </div>
    );
  }
  const k = c.data!;
  const evidence = ev.data?.items ?? [];
  // "Why flagged": the strongest item of each distinct signal type, so the list shows the breadth of
  // evidence (duplicates, utilisation, referrals, ownership, growth, history...) rather than many items of one kind.
  const strong = evidence.filter((e) => !e.title.includes('(weak signal)') && e.method !== 'PREDICTION');
  const whyFlagged = Object.values(strong.reduce<Record<string, Evidence>>((acc, e) => {
    const cur = acc[e.evidence_type];
    if (!cur || e.strength > cur.strength) acc[e.evidence_type] = e;
    return acc;
  }, {})).sort((a, b) => Number(a.provider_id !== null) - Number(b.provider_id !== null) || b.strength - a.strength);
  return (
    <>
      <Link to="/queue" className="mb-3 inline-flex items-center gap-1 text-sm text-steel hover:underline"><ChevronLeft className="size-4" />SIU queue</Link>
      <div className="mb-4 flex flex-wrap items-start justify-between gap-3">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <h1 className="id text-xl font-semibold text-ink">{k.case_id}</h1>
            <StatusPill status={k.status} />
            {k.closure_outcome && <span className="text-xs text-muted">Outcome: {k.closure_outcome}</span>}
          </div>
          <p className="mt-0.5 text-[15px] text-text">{k.entity_name}</p>
          <p className="text-xs text-muted">
            {k.entity_type === 'NETWORK' ? `Network of ${k.provider_ids.length} providers` : `Provider ${k.entity_id}`}
            {k.first_signal_date && `, first signal ${fmtDate(k.first_signal_date)}`}
            {k.assigned_to && `, assigned to ${k.assigned_to}`}
          </p>
        </div>
        <div className={`max-w-xl rounded-md border px-3 py-2 ${recommendationTone(k.recommendation)}`}>
          <p className="text-xs opacity-80">System recommendation (requires human decision)</p>
          <p className="text-sm font-semibold">{recLabel(k.recommendation)}</p>
          <p className="mt-0.5 text-xs text-text">{k.recommendation_reason}</p>
        </div>
      </div>

      <div className="grid gap-4 xl:grid-cols-[1fr_340px]">
        <div className="min-w-0 space-y-4">
          <div className="grid gap-4 lg:grid-cols-[1.2fr_1fr]">
            <Panel><RiskBreakdown c={k} /></Panel>
            <div className="space-y-4">
              <Panel><FutureRisk c={k} /></Panel>
              <Panel bodyClass="grid grid-cols-2 gap-3 p-4">
                <div><p className="text-xs text-muted">Potential exposure</p><p className="num text-lg font-semibold text-ink">{fmtMoney(k.potential_exposure)}</p></div>
                <div><p className="text-xs text-muted">Member impact</p><p className="num text-lg font-semibold text-ink">{fmtInt(k.member_impact)} members</p></div>
                <div><p className="text-xs text-muted">Severity</p><div className="mt-1"><SeverityBadge severity={k.severity} /></div></div>
                <div><p className="text-xs text-muted">Evidence strength / confidence</p><div className="mt-1"><StrengthBadge strength={k.evidence_strength} /></div></div>
              </Panel>
            </div>
          </div>

          <Panel title="Why this case was flagged" bodyClass="p-0"
            subtitle={`${whyFlagged.length} distinct signal types (${strong.length} evidence items) across ${new Set(strong.map((e) => e.method)).size} detection methods. Expand an item for its data fields and source records; all items are under "All evidence".`}>
            {ev.loading ? <Loading /> : ev.error ? <div className="p-4"><ErrorState message={ev.error} /></div> : (
              <ul>{whyFlagged.map((e, i) => <EvidenceItem key={e.evidence_id} e={e} defaultOpen={i === 0} />)}</ul>
            )}
          </Panel>

          {k.providers.length > 1 && (
            <Panel title="Providers in this network" bodyClass="p-0 overflow-x-auto">
              <table className="w-full text-[13px]">
                <thead className="text-left text-xs text-muted"><tr className="border-b border-rule">
                  <th className="px-4 py-2 font-medium">Provider</th><th className="px-2 py-2 font-medium">Risk</th>
                  <th className="px-2 py-2 font-medium">Rules / ML / graph / history</th><th className="px-2 py-2 font-medium">Triggered rules</th>
                  <th className="px-4 py-2 font-medium text-right">Exposure</th></tr></thead>
                <tbody>
                  {k.providers.map((p) => (
                    <tr key={p.provider_id} className="border-b border-rule/70 last:border-0">
                      <td className="px-4 py-2"><Link className="id text-steel" to={`/cases/CASE-${p.provider_id}`}>{p.provider_id}</Link>
                        <p className="text-xs text-muted">{p.name}, {p.specialty}</p></td>
                      <td className="px-2 py-2"><RiskScore score={p.final_risk} /></td>
                      <td className="num px-2 py-2 text-xs">{[p.rule_risk, p.ml_risk, p.graph_risk, p.historical_risk].map(fmtScore).join(' / ')}</td>
                      <td className="px-2 py-2 text-xs">{p.triggered_rules.map(ruleLabel).join(', ') || '–'}</td>
                      <td className="num px-4 py-2 text-right">{fmtMoney(p.exposure)}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Panel>
          )}

          <Panel bodyClass="p-0">
            <div className="flex gap-1 border-b border-rule px-2" role="tablist">
              {([['evidence', 'All evidence'], ['timeline', 'Timeline'], ['network', 'Network'], ['brief', 'Investigation brief']] as [Tab, string][]).map(([t, label]) => (
                <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)}
                  className={`-mb-px border-b-2 px-3 py-2.5 text-[13px] ${tab === t ? 'border-steel font-medium text-ink' : 'border-transparent text-muted hover:text-ink'}`}>
                  {t === 'brief' && <FileText className="mr-1 inline size-3.5" aria-hidden />}{label}
                </button>
              ))}
            </div>
            <div className={tab === 'evidence' ? 'p-0' : 'p-4'}>
              {tab === 'evidence' && <ul>{evidence.map((e) => <EvidenceItem key={e.evidence_id} e={e} />)}</ul>}
              {tab === 'timeline' && <Timeline caseId={caseId} />}
              {tab === 'network' && <CaseNetwork caseId={caseId} />}
              {tab === 'brief' && <BriefPanel caseId={caseId} />}
            </div>
          </Panel>
        </div>

        <div className="space-y-4">
          <Panel title="Investigator actions">
            <ActionsPanel key={k.case_id} c={k}
              onChange={(u) => c.setData({ ...k, status: u.status, assigned_to: u.assigned_to, closure_outcome: u.closure_outcome })} />
          </Panel>
          <SafetyPanel />
        </div>
      </div>
    </>
  );
}
