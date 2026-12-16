import { useEffect, useRef, useState } from 'react';

/** Tracks connectivity. `onReconnect` fires when the connection comes back (used to resync data). */
export function useOnline(onReconnect?: () => void) {
  const [online, setOnline] = useState(() => navigator.onLine);
  const cb = useRef(onReconnect);
  cb.current = onReconnect;
  useEffect(() => {
    const up = () => { setOnline(true); cb.current?.(); };
    const down = () => setOnline(false);
    window.addEventListener('online', up);
    window.addEventListener('offline', down);
    return () => { window.removeEventListener('online', up); window.removeEventListener('offline', down); };
  }, []);
  return online;
}

/** Calls `fn` when the app returns to the foreground and every `ms` while visible and online. */
export function useRefresh(fn: () => void, ms = 60000) {
  const cb = useRef(fn);
  cb.current = fn;
  useEffect(() => {
    const vis = () => { if (document.visibilityState === 'visible' && navigator.onLine) cb.current(); };
    document.addEventListener('visibilitychange', vis);
    const t = window.setInterval(() => {
      if (document.visibilityState === 'visible' && navigator.onLine) cb.current();
    }, ms);
    return () => { document.removeEventListener('visibilitychange', vis); window.clearInterval(t); };
  }, [ms]);
}
