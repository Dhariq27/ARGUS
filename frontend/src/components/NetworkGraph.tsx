import { useEffect, useRef } from 'react';
import cytoscape from 'cytoscape';
import type { GraphNode, GraphView } from '../types';
import { fmtMoney, fmtScore, riskBand, sentence } from '../utils/format';

const TYPE_STYLE: Record<string, { color: string; shape: string; label: string }> = {
  Provider: { color: '#101D2C', shape: 'ellipse', label: 'Provider' },
  Facility: { color: '#176B68', shape: 'round-rectangle', label: 'Facility' },
  Member: { color: '#8A96A8', shape: 'ellipse', label: 'Member' },
  Claim: { color: '#B5571F', shape: 'diamond', label: 'Flagged claim' },
  Location: { color: '#31816B', shape: 'triangle', label: 'Location' },
  OwnershipGroup: { color: '#6B4E8A', shape: 'hexagon', label: 'Ownership group' },
  Investigation: { color: '#C24444', shape: 'tag', label: 'Prior investigation' },
};
const BAND_COLOR = { crit: '#C24444', high: '#B5571F', med: '#94640F', low: '#31816B' };
const EDGE_STYLE: Record<string, { color: string; style: string }> = {
  REFERRED_TO: { color: '#101D2C', style: 'solid' },
  OWNS: { color: '#6B4E8A', style: 'dashed' },
  WORKS_AT: { color: '#176B68', style: 'solid' },
  TREATED: { color: '#C3CAD5', style: 'solid' },
  SUBMITTED: { color: '#B5571F', style: 'dotted' },
  FOR_MEMBER: { color: '#E2B79C', style: 'dotted' },
  LOCATED_AT: { color: '#A9B7AE', style: 'dotted' },
  INVESTIGATED: { color: '#C24444', style: 'dashed' },
};

export function NetworkGraph({ view, height = 520, onSelect, selectedId }: {
  view: GraphView; height?: number; onSelect?: (n: GraphNode | null) => void; selectedId?: string | null;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const cyRef = useRef<cytoscape.Core | null>(null);
  const onSelectRef = useRef(onSelect);
  onSelectRef.current = onSelect;

  useEffect(() => {
    if (!ref.current) return;
    const byId = new Map(view.nodes.map((n) => [n.id, n]));
    const elements: cytoscape.ElementDefinition[] = [
      ...view.nodes.map((n) => {
        const t = TYPE_STYLE[n.type] ?? TYPE_STYLE.Member;
        const core = n.role === 'core';
        const size = n.type === 'Provider' ? (core ? 46 : 32) : n.type === 'Facility' ? 30 : n.type === 'Member' ? 14 : 22;
        return {
          data: {
            id: n.id,
            label: n.type === 'Member' ? '' : n.type === 'Provider' ? `${n.entity_id}${n.risk !== null ? ` · ${fmtScore(n.risk)}` : ''}` : n.entity_id,
            color: t.color, shape: t.shape, size,
            border: n.type === 'Provider' && n.risk !== null ? BAND_COLOR[riskBand(n.risk)] : '#ffffff',
            borderWidth: n.type === 'Provider' ? (core ? 5 : 3) : 1.5,
          },
        };
      }),
      ...view.edges.filter((e) => byId.has(e.source) && byId.has(e.target)).map((e) => {
        const s = EDGE_STYLE[e.type] ?? { color: '#C3CAD5', style: 'solid' };
        return {
          data: {
            id: e.id, source: e.source, target: e.target, color: s.color, lineStyle: s.style,
            width: e.type === 'REFERRED_TO' ? Math.min(8, 1.5 + Math.log2(1 + (e.weight ?? 1))) : e.type === 'TREATED' ? 1 : 1.5,
            arrow: e.type === 'REFERRED_TO' || e.type === 'OWNS' ? 'triangle' : 'none',
            label: e.type === 'REFERRED_TO' ? `${e.weight ?? ''} referrals` : e.type === 'OWNS' ? 'owns' : '',
          },
        };
      }),
    ];
    const cy = cytoscape({
      container: ref.current,
      elements,
      minZoom: 0.3,
      maxZoom: 2.5,
      wheelSensitivity: 0.25,
      style: [
        {
          selector: 'node',
          style: {
            'background-color': 'data(color)', shape: 'data(shape)' as never, width: 'data(size)', height: 'data(size)',
            'border-color': 'data(border)', 'border-width': 'data(borderWidth)', label: 'data(label)',
            'font-family': 'IBM Plex Sans, sans-serif', 'font-size': 10, color: '#1E2936', 'text-valign': 'bottom',
            'text-margin-y': 4, 'text-background-color': '#ffffff', 'text-background-opacity': 0.85,
            'text-background-padding': '1px',
          },
        },
        {
          selector: 'edge',
          style: {
            width: 'data(width)', 'line-color': 'data(color)', 'line-style': 'data(lineStyle)' as never,
            'target-arrow-color': 'data(color)', 'target-arrow-shape': 'data(arrow)' as never, 'curve-style': 'bezier',
            'arrow-scale': 0.9, label: 'data(label)', 'font-size': 8, color: '#5B6B7F',
            'text-rotation': 'autorotate', 'text-background-color': '#ffffff', 'text-background-opacity': 0.8,
          },
        },
        { selector: 'node:selected', style: { 'overlay-color': '#176B68', 'overlay-opacity': 0.18, 'overlay-padding': 6 } },
        { selector: '.faded', style: { opacity: 0.18 } },
      ],
      layout: { name: 'cose', animate: false, padding: 24, nodeRepulsion: () => 9000, idealEdgeLength: () => 70,
        randomize: false } as cytoscape.LayoutOptions,
    });
    cy.on('tap', 'node', (evt) => {
      const n = byId.get(evt.target.id()) ?? null;
      cy.elements().addClass('faded');
      evt.target.closedNeighborhood().removeClass('faded');
      onSelectRef.current?.(n);
    });
    cy.on('tap', (evt) => {
      if (evt.target === cy) {
        cy.elements().removeClass('faded');
        onSelectRef.current?.(null);
      }
    });
    cyRef.current = cy;
    return () => { cy.destroy(); cyRef.current = null; };
  }, [view]);

  useEffect(() => {
    const cy = cyRef.current;
    if (!cy || !selectedId) return;
    const n = cy.getElementById(selectedId);
    if (n.nonempty()) { cy.elements().unselect(); n.select(); }
  }, [selectedId]);

  const types = Array.from(new Set(view.nodes.map((n) => n.type)));
  return (
    <div className="relative">
      <div ref={ref} style={{ height }} className="w-full rounded bg-[#FBFAF6]" aria-label="Network graph" role="img" />
      <div className="absolute left-2 top-2 flex flex-wrap gap-x-3 gap-y-1 rounded bg-white/90 px-2 py-1 text-[11px] text-muted border border-rule">
        {types.map((t) => (
          <span key={t} className="inline-flex items-center gap-1">
            <span className="inline-block size-2.5 rounded-sm" style={{ background: (TYPE_STYLE[t] ?? TYPE_STYLE.Member).color }} />
            {(TYPE_STYLE[t] ?? { label: t }).label}
          </span>
        ))}
      </div>
      <div className="absolute bottom-2 right-2 flex gap-1">
        <button className="rounded border border-rule bg-white px-2 py-0.5 text-xs text-ink hover:bg-paper"
          onClick={() => cyRef.current?.fit(undefined, 24)}>Fit to view</button>
      </div>
    </div>
  );
}

export function NodeDetails({ node }: { node: GraphNode | null }) {
  if (!node) {
    return <p className="text-sm text-muted">Select a node to see its type, risk, related claims and relationships.</p>;
  }
  const d = node.details ?? {};
  const sample = (d.sample_claims as string[] | undefined) ?? [];
  const rels = node.relationships ?? [];
  const relCounts = rels.reduce<Record<string, number>>((a, r) => { a[r.type] = (a[r.type] ?? 0) + 1; return a; }, {});
  const rows: [string, React.ReactNode][] = [
    ['Entity type', (TYPE_STYLE[node.type] ?? { label: node.type }).label],
    ['Entity ID', <span className="id">{node.entity_id}</span>],
    ['Risk', node.risk !== null && node.risk !== undefined ? `${fmtScore(node.risk)}/100` : 'Not scored'],
  ];
  if (d.specialty) rows.push(['Specialty', String(d.specialty)]);
  if (d.claims !== undefined) rows.push(['Claims', String(d.claims)]);
  if (d.billed !== undefined) rows.push(['Billed', fmtMoney(d.billed as number)]);
  if (d.evidence_strength) rows.push(['Evidence strength', sentence(String(d.evidence_strength))]);
  if (d.network_id) rows.push(['Network', String(d.network_id)]);
  if (node.type === 'Claim') {
    ['procedure_code', 'amount', 'service_date', 'rule', 'member_id', 'status'].forEach((k) => {
      if (d[k] !== undefined) rows.push([sentence(k), k === 'amount' ? fmtMoney(d[k] as number) : String(d[k])]);
    });
  }
  if (node.type === 'Member') {
    const a = node.attrs ?? {};
    if (a.flagged_claims !== undefined) rows.push(['Flagged claims (with case providers)', String(a.flagged_claims)]);
    if (a.core_providers !== undefined) rows.push(['Case providers seen', String(a.core_providers)]);
  }
  return (
    <div className="space-y-3 text-sm">
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-1">
        {rows.map(([k, v]) => (
          <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className="text-ink num">{v}</dd></div>
        ))}
      </dl>
      {Array.isArray(d.triggered_rules) && (d.triggered_rules as string[]).length > 0 && (
        <div>
          <p className="text-xs text-muted mb-1">Triggered rules</p>
          <div className="flex flex-wrap gap-1">
            {(d.triggered_rules as string[]).map((r) => (
              <span key={r} className="rounded bg-paper px-1.5 py-px text-xs">{r.replace(/_/g, ' ')}</span>
            ))}
          </div>
        </div>
      )}
      {sample.length > 0 && (
        <div>
          <p className="text-xs text-muted mb-1">Related claims (sample)</p>
          <p className="id text-xs text-ink">{sample.join(', ')}</p>
        </div>
      )}
      <div>
        <p className="text-xs text-muted mb-1">Relationships in this view</p>
        <ul className="text-xs space-y-0.5">
          {Object.entries(relCounts).map(([t, n]) => <li key={t}>{t.replace(/_/g, ' ').toLowerCase()}: {n}</li>)}
          {rels.length === 0 && <li className="text-muted">None</li>}
        </ul>
      </div>
    </div>
  );
}
