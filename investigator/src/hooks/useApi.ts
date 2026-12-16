import { useCallback, useEffect, useRef, useState } from 'react';

export interface ApiState<T> {
  data: T | null;
  error: string | null;
  loading: boolean;
  /** Re-fetch. `quiet` keeps current data on screen (background refresh) instead of showing a loader. */
  reload: (quiet?: boolean) => void;
  /** Background re-fetch that resolves when the request settles (for a "Refreshing…" button state). */
  refresh: () => Promise<void>;
  setData: (d: T | null) => void;
}

/** Loads data from an async function; re-runs when `deps` change. Errors are captured, never thrown. */
export function useApi<T>(fn: () => Promise<T>, deps: unknown[] = []): ApiState<T> {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const [tick, setTick] = useState({ n: 0, quiet: false });
  const fnRef = useRef(fn);
  fnRef.current = fn;
  const waiters = useRef<(() => void)[]>([]);

  useEffect(() => {
    let alive = true;
    if (!tick.quiet) setLoading(true);
    fnRef.current()
      .then((d) => { if (alive) { setData(d); setError(null); } })
      .catch((e: unknown) => { if (alive) setError(e instanceof Error ? e.message : String(e)); })
      .finally(() => {
        if (alive) setLoading(false);
        if (alive) waiters.current.splice(0).forEach((w) => w());
      });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [...deps, tick]);

  const reload = useCallback((quiet = false) => setTick((t) => ({ n: t.n + 1, quiet })), []);
  const refresh = useCallback(() => new Promise<void>((resolve) => {
    waiters.current.push(resolve);
    setTick((t) => ({ n: t.n + 1, quiet: true }));
  }), []);
  return { data, error, loading, reload, refresh, setData };
}
