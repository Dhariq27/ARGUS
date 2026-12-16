import { useState } from 'react';
import { Plus, RefreshCw, Trash2 } from 'lucide-react';
import { PageHeader } from '../layouts/AppLayout';
import { Button, EmptyState, ErrorState, Field, inputClass, Loading, Panel } from '../components/ui';
import { useApi } from '../hooks/useApi';
import { api, ApiError } from '../services/api';
import type { CustomRule, CustomRuleInput, RuleCondition, RulePreview, RulesCatalogue } from '../types';
import { fmtDateTime, fmtInt, fmtMoney } from '../utils/format';

const BLANK: CustomRuleInput = {
  name: '', description: '', conditions: [{ field: 'claim_amount', op: '>', value: '' }], min_claims: 3, min_share: 0,
  weight: 20, active: true,
};
const OP_LABEL: Record<string, string> = { in: 'is one of', starts_with: 'starts with' };

export default function CustomRules() {
  const cat = useApi(() => api.rules(), []);
  const [editing, setEditing] = useState<CustomRule | null>(null);
  const [formKey, setFormKey] = useState(0);
  const [running, setRunning] = useState(false);
  const [notice, setNotice] = useState<{ ok: boolean; text: string } | null>(null);

  const d = cat.data;
  const refreshing = !!d && cat.loading;
  const pending = !!d && (d.custom.some((r) => r.pending) || d.stale_results);
  const rerun = async () => {
    setRunning(true); setNotice(null);
    try {
      const r = await api.analyze(d?.last_run?.dataset === 'uploaded' ? 'uploaded' : 'demo');
      setNotice({ ok: true, text: `Analysis complete: ${fmtInt(r.cases)} cases. Active custom rules were applied.` });
      cat.reload();
    } catch (e) {
      setNotice({ ok: false, text: e instanceof ApiError ? e.message : String(e) });
    } finally { setRunning(false); }
  };
  const startNew = () => { setEditing(null); setFormKey((k) => k + 1); };

  return (
    <>
      <PageHeader title="Custom rules"
        description="Add detection rules alongside the built-in ones. Active custom rules are evaluated on every analysis run and add weighted points to the rule risk score, exactly like the built-in rules."
        actions={<>
          <Button onClick={() => cat.reload()} disabled={refreshing} aria-busy={refreshing}>
            <RefreshCw className={`size-3.5 ${refreshing ? 'animate-spin' : ''}`} aria-hidden /> {refreshing ? 'Refreshing…' : 'Refresh'}
          </Button>
          <Button variant={pending ? 'primary' : 'secondary'} onClick={rerun} disabled={running || !d}>
            {running ? 'Running analysis…' : 'Re-run analysis'}
          </Button>
        </>} />

      {notice && <p className={`mb-4 rounded-md border px-3 py-2 text-sm ${notice.ok ? 'border-low/30 bg-low-50 text-low' : 'border-crit/25 bg-crit-50 text-crit'}`} role="status">{notice.text}</p>}
      {pending && !running && (
        <p className="mb-4 rounded-md border border-med/30 bg-med-50 px-3 py-2 text-sm text-med" role="status">
          Rule changes since the last analysis{d?.last_run?.finished_at ? ` (${fmtDateTime(d.last_run.finished_at)})` : ''} are not reflected in cases yet. Re-run analysis to apply them.
        </p>
      )}

      {cat.loading && !d ? <Loading label="Loading rules" /> : cat.error && !d ? <ErrorState message={cat.error} onRetry={cat.reload} /> : d && (
        <div className="grid grid-cols-1 gap-4 xl:grid-cols-[minmax(0,1fr)_420px]">
          <div className="min-w-0 space-y-4">
            {cat.error && <ErrorState message={cat.error} onRetry={cat.reload} />}
            <CustomRulesTable d={d} onEdit={(r) => { setEditing(r); setFormKey((k) => k + 1); }} onChanged={cat.reload}
              onNotice={setNotice} onNew={startNew} />
            <BuiltInTable d={d} />
          </div>
          <div className="min-w-0">
            <RuleForm key={formKey} d={d} rule={editing} onCancel={startNew}
              onSaved={(r, created) => {
                setNotice({ ok: true, text: `${created ? 'Created' : 'Updated'} “${r.name}”. It applies on the next analysis run.` });
                setEditing(null); setFormKey((k) => k + 1); cat.reload();
              }} />
          </div>
        </div>
      )}
    </>
  );
}

function CustomRulesTable({ d, onEdit, onChanged, onNotice, onNew }: {
  d: RulesCatalogue; onEdit: (r: CustomRule) => void; onChanged: () => void;
  onNotice: (n: { ok: boolean; text: string }) => void; onNew: () => void;
}) {
  const [busy, setBusy] = useState<number | null>(null);
  const [confirm, setConfirm] = useState<number | null>(null);
  const act = async (r: CustomRule, fn: () => Promise<unknown>, text: string) => {
    setBusy(r.rule_id);
    try { await fn(); onNotice({ ok: true, text }); onChanged(); }
    catch (e) { onNotice({ ok: false, text: e instanceof ApiError ? e.message : String(e) }); }
    finally { setBusy(null); setConfirm(null); }
  };
  return (
    <Panel title="Custom rules" subtitle={`${d.custom.filter((r) => r.active).length} active of ${d.custom.length}`}
      action={<Button variant="ghost" onClick={onNew}><Plus className="size-3.5" aria-hidden />New rule</Button>} bodyClass="p-0 overflow-x-auto">
      {d.custom.length === 0 ? (
        <EmptyState title="No custom rules yet" body="Define a rule with the form. Preview how many claims it matches before saving." />
      ) : (
        <table className="w-full min-w-[760px] text-[13px]">
          <thead className="text-left text-xs text-muted">
            <tr className="border-b border-rule bg-paper/60">
              <th className="px-4 py-2 font-medium">Rule</th><th className="px-2 py-2 font-medium">Condition and trigger</th>
              <th className="px-2 py-2 text-right font-medium">Weight</th><th className="px-2 py-2 font-medium">Last analysis</th>
              <th className="px-2 py-2 font-medium">Status</th><th className="px-4 py-2 text-right font-medium">Actions</th>
            </tr>
          </thead>
          <tbody>
            {d.custom.map((r) => (
              <tr key={r.rule_id} className="border-b border-rule/70 align-top last:border-0">
                <td className="px-4 py-2.5"><p className="font-medium text-ink">{r.name}</p><p className="text-xs text-muted">{r.description}</p></td>
                <td className="px-2 py-2.5 text-xs text-text">
                  <p>Claims where {r.condition_text}</p>
                  <p className="text-muted">Triggers at {r.min_claims}+ matching claims{r.min_share > 0 ? ` and ${Math.round(r.min_share * 100)}%+ of the provider's claims` : ''}</p>
                </td>
                <td className="num px-2 py-2.5 text-right">{r.weight} pts</td>
                <td className="px-2 py-2.5 text-xs">
                  {r.pending ? <span className="text-med">Pending re-analysis</span>
                    : <span className="num text-text">{fmtInt(r.providers_triggered)} providers, {fmtInt(r.claims_flagged)} claims</span>}
                </td>
                <td className="px-2 py-2.5">
                  <button disabled={busy === r.rule_id} aria-pressed={r.active}
                    onClick={() => act(r, () => api.setRuleActive(r.rule_id, !r.active), `“${r.name}” ${r.active ? 'disabled' : 'enabled'}. Re-run analysis to apply.`)}
                    className={`inline-flex rounded-full border px-2 py-px text-xs ${r.active ? 'border-low/40 bg-low-50 text-low' : 'border-rule bg-paper text-muted'}`}>
                    {r.active ? 'Active' : 'Inactive'}
                  </button>
                </td>
                <td className="whitespace-nowrap px-4 py-2.5 text-right">
                  <Button variant="ghost" onClick={() => onEdit(r)}>Edit</Button>
                  {confirm === r.rule_id ? (
                    <Button variant="danger" disabled={busy === r.rule_id}
                      onClick={() => act(r, () => api.deleteRule(r.rule_id), `Deleted “${r.name}”. Re-run analysis to remove its results.`)}>Confirm delete</Button>
                  ) : (
                    <Button variant="ghost" onClick={() => setConfirm(r.rule_id)} aria-label={`Delete ${r.name}`}><Trash2 className="size-3.5" aria-hidden /></Button>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      )}
    </Panel>
  );
}

function BuiltInTable({ d }: { d: RulesCatalogue }) {
  return (
    <Panel title="Built-in rules" subtitle="Read-only. These rules and their weights are unchanged by custom rules." bodyClass="p-0 overflow-x-auto">
      <table className="w-full min-w-[760px] text-[13px]">
        <thead className="text-left text-xs text-muted">
          <tr className="border-b border-rule bg-paper/60">
            <th className="px-4 py-2 font-medium">Rule</th><th className="px-2 py-2 font-medium">What it detects</th>
            <th className="px-2 py-2 text-right font-medium">Weight</th><th className="px-2 py-2 font-medium">Score component</th>
            <th className="px-4 py-2 text-right font-medium">Last analysis</th>
          </tr>
        </thead>
        <tbody>
          {d.built_in.map((r) => (
            <tr key={r.rule_key} className="border-b border-rule/70 align-top last:border-0">
              <td className="px-4 py-2.5 font-medium text-ink">{r.name}</td>
              <td className="px-2 py-2.5 text-xs text-text">{r.description}</td>
              <td className="num px-2 py-2.5 text-right">{r.weight ?? '–'} pts</td>
              <td className="px-2 py-2.5 text-xs text-text">{r.component}</td>
              <td className="num px-4 py-2.5 text-right text-xs text-text">{fmtInt(r.providers_triggered)} providers, {fmtInt(r.claims_flagged)} claims</td>
            </tr>
          ))}
        </tbody>
      </table>
    </Panel>
  );
}

function RuleForm({ d, rule, onSaved, onCancel }: {
  d: RulesCatalogue; rule: CustomRule | null; onSaved: (r: CustomRule, created: boolean) => void; onCancel: () => void;
}) {
  const [f, setF] = useState<CustomRuleInput>(() => rule ? {
    name: rule.name, description: rule.description, conditions: rule.conditions.map((c) => ({ ...c })),
    min_claims: rule.min_claims, min_share: rule.min_share, weight: rule.weight, active: rule.active,
  } : { ...BLANK, conditions: BLANK.conditions.map((c) => ({ ...c })) });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [preview, setPreview] = useState<RulePreview | null>(null);
  const fieldType = (field: string) => d.fields.find((x) => x.field === field)?.type ?? 'text';
  const builtInWeights = d.built_in.map((r) => r.weight ?? 0).filter(Boolean);

  const setCond = (i: number, patch: Partial<RuleCondition>) => {
    setPreview(null);
    setF((cur) => ({ ...cur, conditions: cur.conditions.map((c, j) => {
      if (j !== i) return c;
      const next = { ...c, ...patch };
      if (patch.field && !d.operators[fieldType(patch.field)].includes(next.op)) next.op = d.operators[fieldType(patch.field)][0];
      return next;
    }) }));
  };
  const problems = (): string[] => {
    const p: string[] = [];
    if (f.name.trim().length < 3) p.push('Enter a rule name (at least 3 characters).');
    if (f.description.trim().length < 5) p.push('Describe what the rule looks for.');
    f.conditions.forEach((c, i) => {
      if (!c.value.trim()) p.push(`Condition ${i + 1}: enter a value.`);
      else if (fieldType(c.field) === 'number' && Number.isNaN(Number(c.value))) p.push(`Condition ${i + 1}: enter a number.`);
    });
    if (!(f.weight >= 1 && f.weight <= 50)) p.push('Weight must be between 1 and 50 points.');
    if (!(f.min_claims >= 1)) p.push('Minimum matching claims must be at least 1.');
    if (!(f.min_share >= 0 && f.min_share <= 1)) p.push('Minimum share must be between 0% and 100%.');
    return p;
  };
  const run = async (kind: 'preview' | 'save') => {
    const p = problems();
    if (p.length) { setError(p.join(' ')); return; }
    setBusy(true); setError(null);
    try {
      if (kind === 'preview') {
        setPreview(await api.previewRule({ conditions: f.conditions, min_claims: f.min_claims, min_share: f.min_share }));
      } else {
        const r = rule ? await api.updateRule(rule.rule_id, f) : await api.createRule(f);
        onSaved(r.rule, !rule);
      }
    } catch (e) {
      setError(e instanceof ApiError ? e.message : String(e));
    } finally { setBusy(false); }
  };

  return (
    <Panel title={rule ? `Edit: ${rule.name}` : 'New custom rule'}
      subtitle="Claims matching all conditions are flagged for a provider once the trigger threshold is met.">
      <div className="space-y-3">
        <Field label="Rule name">
          <input className={inputClass} value={f.name} maxLength={60} onChange={(e) => setF({ ...f, name: e.target.value })} placeholder="e.g. High value claim" />
        </Field>
        <Field label="Description">
          <textarea className={`${inputClass} h-16 py-1.5`} value={f.description} maxLength={500}
            onChange={(e) => setF({ ...f, description: e.target.value })} placeholder="What pattern this rule looks for and why" />
        </Field>

        <div>
          <p className="mb-1 text-xs text-muted">Conditions (all must match)</p>
          <div className="space-y-2">
            {f.conditions.map((c, i) => (
              <div key={i} className="flex flex-wrap gap-1.5 sm:flex-nowrap">
                <select className={`${inputClass} w-36`} value={c.field} onChange={(e) => setCond(i, { field: e.target.value })} aria-label={`Condition ${i + 1} field`}>
                  {d.fields.map((x) => <option key={x.field} value={x.field}>{x.label}</option>)}
                </select>
                <select className={`${inputClass} w-24`} value={c.op} onChange={(e) => setCond(i, { op: e.target.value })} aria-label={`Condition ${i + 1} operator`}>
                  {d.operators[fieldType(c.field)].map((o) => <option key={o} value={o}>{OP_LABEL[o] ?? o}</option>)}
                </select>
                <input className={`${inputClass} min-w-0 flex-1`} value={c.value} onChange={(e) => setCond(i, { value: e.target.value })}
                  inputMode={fieldType(c.field) === 'number' ? 'decimal' : 'text'} aria-label={`Condition ${i + 1} value`}
                  placeholder={fieldType(c.field) === 'number' ? '1000' : c.op === 'in' ? 'IMG301, IMG303' : 'Value'} />
                {f.conditions.length > 1 && (
                  <button className="px-1 text-muted hover:text-crit" aria-label={`Remove condition ${i + 1}`}
                    onClick={() => { setPreview(null); setF({ ...f, conditions: f.conditions.filter((_, j) => j !== i) }); }}>
                    <Trash2 className="size-3.5" />
                  </button>
                )}
              </div>
            ))}
          </div>
          {f.conditions.length < 5 && (
            <button className="mt-1.5 text-xs text-steel hover:underline"
              onClick={() => setF({ ...f, conditions: [...f.conditions, { field: 'procedure_code', op: '=', value: '' }] })}>+ Add condition</button>
          )}
        </div>

        <div className="grid grid-cols-1 gap-2 sm:grid-cols-3">
          <Field label="Min. matching claims">
            <input className={inputClass} type="number" min={1} value={f.min_claims}
              onChange={(e) => { setPreview(null); setF({ ...f, min_claims: Number(e.target.value) }); }} />
          </Field>
          <Field label="Min. share of claims (%)">
            <input className={inputClass} type="number" min={0} max={100} value={Math.round(f.min_share * 1000) / 10}
              onChange={(e) => { setPreview(null); setF({ ...f, min_share: Number(e.target.value) / 100 }); }} />
          </Field>
          <Field label="Weight (points)">
            <input className={inputClass} type="number" min={1} max={50} value={f.weight}
              onChange={(e) => setF({ ...f, weight: Number(e.target.value) })} />
          </Field>
        </div>
        <p className="text-[11px] text-muted">
          Built-in rules use {Math.min(...builtInWeights)}–{Math.max(...builtInWeights)} points. Points are scaled by signal strength
          (0.5 at the threshold, 1.0 at three times the minimum) and combined with diminishing returns, so one rule cannot dominate.
        </p>
        <label className="flex items-center gap-2 text-[13px] text-text">
          <input type="checkbox" checked={f.active} onChange={(e) => setF({ ...f, active: e.target.checked })} /> Active
        </label>

        {preview && (
          <div className="rounded border border-rule bg-paper/60 p-3 text-xs text-text" role="status">
            <p>On the current data, <b className="num">{fmtInt(preview.matching_claims)}</b> of {fmtInt(preview.total_claims)} claims match.</p>
            <p><b className="num">{fmtInt(preview.triggered_providers)}</b> provider(s) would trigger the rule, flagging {fmtInt(preview.flagged_claims)} claims ({fmtMoney(preview.flagged_amount, true)}).</p>
            {preview.top.length > 0 && <p className="mt-1 text-muted">Top: {preview.top.slice(0, 5).map((t) => `${t.provider_id} (${t.claims})`).join(', ')}</p>}
          </div>
        )}
        {error && <p className="rounded border border-crit/25 bg-crit-50 px-3 py-2 text-xs text-crit" role="alert">{error}</p>}
        <div className="flex flex-wrap gap-2">
          <Button onClick={() => run('preview')} disabled={busy}>Preview matches</Button>
          <Button variant="primary" onClick={() => run('save')} disabled={busy}>{busy ? 'Saving…' : rule ? 'Save changes' : 'Create rule'}</Button>
          {rule && <Button variant="ghost" onClick={onCancel}>Cancel</Button>}
        </div>
      </div>
    </Panel>
  );
}
