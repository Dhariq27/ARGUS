import { useRef, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { CircleAlert, CircleCheck, FileUp, Play, TriangleAlert, X } from 'lucide-react';
import { PageHeader } from '../layouts/AppLayout';
import { Button, ErrorState, Panel } from '../components/ui';
import { useApi } from '../hooks/useApi';
import { api } from '../services/api';
import { fmtInt } from '../utils/format';
import type { ValidationReport } from '../types';

const TABLES = ['claims', 'providers', 'members', 'facilities', 'referrals', 'relationships', 'investigations', 'locations'];
const REQUIRED: Record<string, string> = {
  claims: 'claim_id, member_id, provider_id, service_date, procedure_code, claim_amount',
  providers: 'provider_id, specialty', members: 'member_id', facilities: 'facility_id',
  referrals: 'referral_id, member_id, referring_provider_id, receiving_provider_id, referral_date',
  relationships: 'relationship_id, source_id, target_id, relationship_type', investigations: 'investigation_id',
  locations: 'location_id, x_km, y_km (optional table)',
};

function StatusIcon({ status }: { status: string }) {
  if (status === 'OK') return <CircleCheck className="size-4 text-low" aria-label="OK" />;
  if (status === 'WARNING') return <TriangleAlert className="size-4 text-med" aria-label="Warning" />;
  return <CircleAlert className="size-4 text-crit" aria-label="Error" />;
}

export default function DataUpload() {
  const nav = useNavigate();
  const inputRef = useRef<HTMLInputElement>(null);
  const [files, setFiles] = useState<File[]>([]);
  const [report, setReport] = useState<ValidationReport | null>(null);
  const [busy, setBusy] = useState<'upload' | 'analyze' | 'demo' | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [result, setResult] = useState<string | null>(null);
  const staged = useApi(() => api.uploadStatus(), []);

  const pick = (list: FileList | null) => {
    if (!list) return;
    const next = [...files];
    Array.from(list).forEach((f) => { if (!next.find((x) => x.name === f.name)) next.push(f); });
    setFiles(next);
  };

  const upload = async () => {
    setBusy('upload'); setError(null);
    try {
      const r = await api.upload(files);
      setReport(r.upload_report); setFiles([]); staged.reload();
    } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  };

  const run = async (source: 'demo' | 'uploaded') => {
    setBusy(source === 'demo' ? 'demo' : 'analyze'); setError(null); setResult(null);
    try {
      const r = await api.analyze(source);
      setResult(`Analysis complete: ${fmtInt(r.funnel.raw_claims)} claims, ${fmtInt(r.funnel.rule_alerts)} rule alerts, ${r.cases} cases.`);
      setTimeout(() => nav('/'), 900);
    } catch (e) { setError((e as Error).message); } finally { setBusy(null); }
  };

  const stagedTables = staged.data?.staged_tables ?? {};
  const rep = report ?? staged.data?.report ?? null;
  return (
    <>
      <PageHeader title="Data upload"
        description="Upload synthetic CSV files named after their table (claims.csv, providers.csv, …). Files are validated before anything is analyzed. Do not upload real member or patient data." />

      {error && <div className="mb-4"><ErrorState message={error} /></div>}
      {result && <div className="mb-4 rounded-md border border-low/30 bg-low-50 p-3 text-sm text-low">{result}</div>}

      <div className="grid gap-4 lg:grid-cols-3">
        <Panel title="Upload CSV files" className="lg:col-span-2">
          <div
            className="flex flex-col items-center justify-center gap-2 rounded border border-dashed border-rule bg-paper px-6 py-8 text-center"
            onDragOver={(e) => e.preventDefault()}
            onDrop={(e) => { e.preventDefault(); pick(e.dataTransfer.files); }}>
            <FileUp className="size-6 text-muted" aria-hidden />
            <p className="text-sm text-text">Drop CSV files here, or</p>
            <Button onClick={() => inputRef.current?.click()}>Choose files</Button>
            <input ref={inputRef} type="file" accept=".csv,text/csv" multiple className="hidden"
              onChange={(e) => { pick(e.target.files); e.target.value = ''; }} />
          </div>
          {files.length > 0 && (
            <ul className="mt-3 divide-y divide-rule rounded border border-rule text-sm">
              {files.map((f) => (
                <li key={f.name} className="flex items-center justify-between px-3 py-1.5">
                  <span className="id">{f.name}</span>
                  <span className="flex items-center gap-3 text-xs text-muted">
                    {(f.size / 1024).toFixed(0)} KB
                    {!TABLES.includes(f.name.replace(/\.csv$/i, '').toLowerCase()) && <span className="text-crit">unrecognised name</span>}
                    <button aria-label={`Remove ${f.name}`} onClick={() => setFiles(files.filter((x) => x !== f))}>
                      <X className="size-3.5" />
                    </button>
                  </span>
                </li>
              ))}
            </ul>
          )}
          <div className="mt-3 flex flex-wrap gap-2">
            <Button variant="primary" disabled={!files.length || busy !== null} onClick={upload}>
              {busy === 'upload' ? 'Validating…' : `Validate ${files.length || ''} file${files.length === 1 ? '' : 's'}`}
            </Button>
            <Button disabled={!staged.data?.staged_can_analyze || busy !== null} onClick={() => run('uploaded')}>
              <Play className="size-3.5" aria-hidden /> {busy === 'analyze' ? 'Running analysis…' : 'Run analysis on uploaded data'}
            </Button>
            {Object.keys(stagedTables).length > 0 && (
              <Button variant="ghost" disabled={busy !== null} onClick={async () => {
                await api.clearUpload(); setReport(null); staged.reload();
              }}>Clear staged files</Button>
            )}
          </div>
        </Panel>

        <Panel title="Use the demo dataset">
          <p className="text-sm text-text">
            A synthetic dataset built for this prototype: about 32,500 claims, 500 providers, 5,000 members,
            100 facilities and 8,000 referrals, with normal behaviour and injected suspicious scenarios (and ground truth
            for evaluation).
          </p>
          <Button variant="primary" className="mt-3 w-full" disabled={busy !== null} onClick={() => run('demo')}>
            <Play className="size-3.5" aria-hidden /> {busy === 'demo' ? 'Running analysis (about 30 seconds)…' : 'Load demo dataset'}
          </Button>
          <p className="mt-2 text-xs text-muted">Re-running analysis keeps investigator decisions on cases that still exist.</p>
        </Panel>
      </div>

      <Panel title="Staged tables and data quality" className="mt-4" bodyClass="p-0"
        subtitle={rep ? `Overall data quality: ${rep.data_quality_status}${rep.can_analyze ? '' : ' (claims and providers are required to analyze)'}` : 'No files staged yet'}>
        <div className="overflow-x-auto">
          <table className="w-full text-[13px]">
            <thead className="text-left text-xs text-muted">
              <tr className="border-b border-rule">
                <th className="px-4 py-2 font-medium">Table</th><th className="px-2 py-2 font-medium">Status</th>
                <th className="px-2 py-2 font-medium text-right">Rows</th><th className="px-2 py-2 font-medium">Columns detected</th>
                <th className="px-2 py-2 font-medium">Missing values</th><th className="px-2 py-2 font-medium text-right">Duplicates</th>
                <th className="px-4 py-2 font-medium">Validation messages</th>
              </tr>
            </thead>
            <tbody>
              {TABLES.map((t) => {
                const r = rep?.tables?.[t];
                const provided = r && r.row_count > 0;
                return (
                  <tr key={t} className="border-b border-rule/70 align-top last:border-0">
                    <td className="px-4 py-2">
                      <span className="id">{t}.csv</span>
                      <p className="text-[11px] text-muted max-w-56">Required: {REQUIRED[t]}</p>
                    </td>
                    <td className="px-2 py-2">{provided ? <StatusIcon status={r.status} /> : <span className="text-xs text-muted">Not provided</span>}</td>
                    <td className="num px-2 py-2 text-right">{provided ? fmtInt(r.row_count) : '–'}</td>
                    <td className="px-2 py-2 text-xs">{provided ? r.columns_detected.length : '–'}
                      {provided && r.missing_columns.length > 0 && <span className="text-med"> ({r.missing_columns.length} missing)</span>}</td>
                    <td className="px-2 py-2 text-xs">{provided ? (Object.keys(r.missing_values).length
                      ? Object.entries(r.missing_values).slice(0, 3).map(([c, n]) => `${c}: ${n}`).join(', ') : 'None') : '–'}</td>
                    <td className="num px-2 py-2 text-right">{provided ? r.duplicate_rows + r.duplicate_keys : '–'}</td>
                    <td className="px-4 py-2 text-xs">
                      {r && [...r.errors, ...r.warnings].length > 0
                        ? <ul className="space-y-0.5">{[...r.errors.map((m) => ['e', m]), ...r.warnings.map((m) => ['w', m])].map(([k, m]) => (
                          <li key={m} className={k === 'e' ? 'text-crit' : 'text-med'}>{m}</li>))}</ul>
                        : provided ? <span className="text-low">Passed</span> : null}
                    </td>
                  </tr>
                );
              })}
            </tbody>
          </table>
        </div>
        {rep && rep.cross_table_warnings.length > 0 && (
          <div className="border-t border-rule px-4 py-2 text-xs text-med">
            Cross-table checks: {rep.cross_table_warnings.join('; ')}. Incomplete relationships lower evidence strength.
          </div>
        )}
      </Panel>
    </>
  );
}
