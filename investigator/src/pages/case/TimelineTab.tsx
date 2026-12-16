import { api } from '../../api/client';
import { Card, Empty, ErrorNote, Loading } from '../../components/ui';
import { useApi } from '../../hooks/useApi';
import { fmtDate, sentence } from '../../utils/format';

export default function TimelineTab({ caseId }: { caseId: string }) {
  const tl = useApi(() => api.timeline(caseId), [caseId]);
  if (tl.loading) return <Loading label="Loading timeline" />;
  if (tl.error) return <ErrorNote message={tl.error} onRetry={() => tl.reload()} />;
  const items = tl.data!.items;
  return (
    <Card title="Case timeline (from the data)">
      {items.length === 0 ? <Empty title="No timeline events" /> : (
        <ol className="relative ml-1.5 space-y-4 border-l border-rule pl-4">
          {items.map((e) => (
            <li key={e.timeline_id} className="relative">
              <span className="absolute -left-[21.5px] top-1 size-2.5 rounded-full border-2 border-white bg-steel" />
              <p className="num text-xs text-muted">{fmtDate(e.event_date)} · {sentence(e.event_type)}</p>
              <p className="text-[13px] text-text">{e.description}</p>
              {e.source_id && <p className="text-[11px] text-muted">Source: <span className="id">{e.source_table}/{e.source_id}</span></p>}
            </li>
          ))}
        </ol>
      )}
    </Card>
  );
}
