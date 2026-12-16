import { useEffect, useMemo, useRef, useState } from 'react';
import cytoscape from 'cytoscape';
import { Maximize2, Minus, Plus } from 'lucide-react';
import type { GraphNode, GraphView } from '../types';
import { fmtMoney, fmtScore, riskBand, ruleLabel, sentence } from '../utils/format';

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
  REFERRED_TO: { color: '#101D2C', style: 'solid' }, OWNS: { color: '#6B4E8A', style: 'dashed' },
  WORKS_AT: { color: '#176B68', style: 'solid' }, TREATED: { color: '#C3CAD5', style: 'solid' },
  SUBMITTED: { color: '#B5571F', style: 'dotted' }, FOR_MEMBER: { color: '#E2B79C', style: 'dotted' },
  LOCATED_AT: { color: '#A9B7AE', style: 'dotted' }, INVESTIGATED: { color: '#C24444', style: 'dashed' },
};
// Layers an investigator can hide to declutter the graph on a small screen.
const LAYERS: { key: string; label: string; types: string[] }[] = [
  { key: 'members', label: 'Members', types: ['Member'] },
  { key: 'claims', label: 'Flagged claims', types: ['Claim'] },
  { key: 'places', label: 'Locations', types: ['Location'] },
];

export default function NetworkView({ view, caseProviderIds, onOpenProvider }: {
  view: GraphView; caseProviderIds: string[]; onOpenProvider: (providerId: string) => void;
}) {
  const ref = useRef<HTMLDivElement>(null);
  const cyRef = useRef<cytoscape.Core | null>(null);
  const [hidden, setHidden] = useState<Set<string>>(() => new Set(view.nodes.length > 60 ? ['members'] : []));
  const [selected, setSelected] = useState<GraphNode | null>(null);

  const shown = useMemo(() => {
    const hiddenTypes = new Set(LAYERS.filter((l) => hidden.has(l.key)).flatMap((l) => l.types));
    const nodes = view.nodes.filter((n) => !hiddenTypes.has(n.type));
    const ids = new Set(nodes.map((n) => n.id));
    return { nodes, edges: view.edges.filter((e) => ids.has(e.source) && ids.has(e.target)) };
  }, [view, hidden]);

  useEffect(() => {
    if (!ref.current) return;
    const byId = new Map(shown.nodes.map((n) => [n.id, n]));
    const cy = cytoscape({
      container: ref.current,
      elements: [
        ...shown.nodes.map((n) => {
          const t = TYPE_STYLE[n.type] ?? TYPE_STYLE.Member;
          const core = n.role === 'core';
          return {
            data: {
              id: n.id,
              label: n.type === 'Member' ? '' : n.type === 'Provider' ? `${n.entity_id}${n.risk !== null ? ` · ${fmtScore(n.risk)}` : ''}` : n.entity_id,
              color: t.color, shape: t.shape,
              size: n.type === 'Provider' ? (core ? 46 : 32) : n.type === 'Facility' ? 30 : n.type === 'Member' ? 14 : 22,
              border: n.type === 'Provider' && n.risk !== null ? BAND_COLOR[riskBand(n.risk)] : '#ffffff',
              borderWidth: n.type === 'Provider' ? (core ? 5 : 3) : 1.5,
            },
          };
        }),
        ...shown.edges.map((e) => {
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
      ],
      minZoom: 0.3, maxZoom: 2.5, wheelSensitivity: 0.25,
      style: [
        { selector: 'node', style: {
          'background-color': 'data(color)', shape: 'data(shape)' as never, width: 'data(size)', height: 'data(size)',
          'border-color': 'data(border)', 'border-width': 'data(borderWidth)', label: 'data(label)',
          'font-family': 'IBM Plex Sans, sans-serif', 'font-size': 10, color: '#1E2936', 'text-valign': 'bottom',
          'text-margin-y': 4, 'text-background-color': '#ffffff', 'text-background-opacity': 0.85, 'text-background-padding': '1px' } },
        { selector: 'edge', style: {
          width: 'data(width)', 'line-color': 'data(color)', 'line-style': 'data(lineStyle)' as never,
          'target-arrow-color': 'data(color)', 'target-arrow-shape': 'data(arrow)' as never, 'curve-style': 'bezier',
          'arrow-scale': 0.9, label: 'data(label)', 'font-size': 8, color: '#5B6B7F', 'text-rotation': 'autorotate',
          'text-background-color': '#ffffff', 'text-background-opacity': 0.8 } },
        { selector: 'node:selected', style: { 'overlay-color': '#176B68', 'overlay-opacity': 0.18, 'overlay-padding': 6 } },
        { selector: '.faded', style: { opacity: 0.18 } },
      ],
      layout: { name: 'cose', animate: false, padding: 24, nodeRepulsion: () => 9000, idealEdgeLength: () => 70,
        randomize: false } as cytoscape.LayoutOptions,
    });
    cy.on('tap', 'node', (evt) => {
      cy.elements().addClass('faded');
      evt.target.closedNeighborhood().removeClass('faded');
      setSelected(byId.get(evt.target.id()) ?? null);
    });
    cy.on('tap', (evt) => {
      if (evt.target === cy) { cy.elements().removeClass('faded'); setSelected(null); }
    });
    cyRef.current = cy;
    return () => { cy.destroy(); cyRef.current = null; };
  }, [shown]);

  const zoomBy = (f: number) => {
    const cy = cyRef.current;
    if (!cy) return;
    cy.zoom({ level: Math.min(cy.maxZoom(), Math.max(cy.minZoom(), cy.zoom() * f)),
      renderedPosition: { x: cy.width() / 2, y: cy.height() / 2 } });
  };
  const toggle = (k: string) => setHidden((h) => { const n = new Set(h); if (n.has(k)) n.delete(k); else n.add(k); return n; });
  const types = Array.from(new Set(shown.nodes.map((n) => n.type)));

  return (
    <div className="space-y-3">
      <div className="flex flex-wrap items-center gap-1.5">
        <span className="text-xs text-muted">Show:</span>
        {LAYERS.filter((l) => view.nodes.some((n) => l.types.includes(n.type))).map((l) => (
          <button key={l.key} onClick={() => toggle(l.key)} aria-pressed={!hidden.has(l.key)}
            className={`rounded-full border px-2.5 py-0.5 text-xs ${hidden.has(l.key) ? 'border-rule text-muted' : 'border-steel bg-steel-50 text-steel'}`}>
            {l.label}
          </button>
        ))}
      </div>
      <div className="relative">
        <div ref={ref} className="h-[60vh] max-h-[560px] min-h-[340px] w-full rounded border border-rule bg-[#FBFAF6]" role="img"
          aria-label="Network graph of providers, facilities and relationships in this case" />
        <div className="pointer-events-none absolute left-2 top-2 flex max-w-[85%] flex-wrap gap-x-3 gap-y-1 rounded border border-rule bg-white/90 px-2 py-1 text-[11px] text-muted">
          {types.map((t) => (
            <span key={t} className="inline-flex items-center gap-1">
              <span className="inline-block size-2.5 rounded-sm" style={{ background: (TYPE_STYLE[t] ?? TYPE_STYLE.Member).color }} />
              {(TYPE_STYLE[t] ?? { label: t }).label}
            </span>
          ))}
        </div>
        {/* Graph controls (pinch-zoom and drag-to-pan also work on touch screens) */}
        <div className="absolute bottom-2 right-2 flex gap-1">
          <button onClick={() => zoomBy(1.25)} aria-label="Zoom in"
            className="grid size-9 place-items-center rounded border border-rule bg-white text-ink shadow-sm sm:size-8"><Plus className="size-4" /></button>
          <button onClick={() => zoomBy(0.8)} aria-label="Zoom out"
            className="grid size-9 place-items-center rounded border border-rule bg-white text-ink shadow-sm sm:size-8"><Minus className="size-4" /></button>
          <button onClick={() => cyRef.current?.fit(undefined, 24)} aria-label="Fit graph to view"
            className="inline-flex h-9 items-center gap-1 rounded border border-rule bg-white px-2 text-xs text-ink shadow-sm sm:h-8">
            <Maximize2 className="size-3" />Fit
          </button>
        </div>
      </div>
      <NodeDetails node={selected} caseProviderIds={caseProviderIds} onOpenProvider={onOpenProvider} />
    </div>
  );
}

function NodeDetails({ node, caseProviderIds, onOpenProvider }: {
  node: GraphNode | null; caseProviderIds: string[]; onOpenProvider: (providerId: string) => void;
}) {
  if (!node) return <p className="text-xs text-muted">Tap a node to see its details and relationships.</p>;
  const d = node.details ?? {};
  const rels = node.relationships ?? [];
  const relCounts = rels.reduce<Record<string, number>>((a, r) => { a[r.type] = (a[r.type] ?? 0) + 1; return a; }, {});
  const rows: [string, string][] = [
    ['Type', (TYPE_STYLE[node.type] ?? { label: node.type }).label], ['ID', node.entity_id],
    ['Risk', node.risk !== null && node.risk !== undefined ? `${fmtScore(node.risk)}/100` : 'Not scored'],
  ];
  if (d.specialty) rows.push(['Specialty', String(d.specialty)]);
  if (d.claims !== undefined) rows.push(['Claims', String(d.claims)]);
  if (d.billed !== undefined) rows.push(['Billed', fmtMoney(d.billed as number)]);
  if (node.type === 'Claim') {
    ['procedure_code', 'amount', 'service_date', 'rule', 'member_id'].forEach((k) => {
      if (d[k] !== undefined) rows.push([sentence(k), k === 'amount' ? fmtMoney(d[k] as number) : k === 'rule' ? ruleLabel(String(d[k])) : String(d[k])]);
    });
  }
  const inCase = node.type === 'Provider' && caseProviderIds.includes(node.entity_id);
  return (
    <div className="rounded border border-rule bg-white p-3 text-sm">
      <dl className="grid grid-cols-[auto_1fr] gap-x-3 gap-y-0.5">
        {rows.map(([k, v]) => <div key={k} className="contents"><dt className="text-muted">{k}</dt><dd className="num text-ink">{v}</dd></div>)}
      </dl>
      {Object.keys(relCounts).length > 0 && (
        <p className="mt-2 text-xs text-muted">
          {Object.entries(relCounts).map(([t, n]) => `${t.replace(/_/g, ' ').toLowerCase()}: ${n}`).join(' · ')}
        </p>
      )}
      {inCase && (
        <button onClick={() => onOpenProvider(node.entity_id)} className="mt-2 text-xs font-medium text-steel underline">
          Open provider history
        </button>
      )}
    </div>
  );
}
