import { createContext, useContext, useState } from 'react';
import { Link, Outlet } from 'react-router-dom';
import { LogOut, WifiOff } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import { useOnline } from '../hooks/useOnline';
import { InstallApp, UpdateBanner } from './InstallApp';

const ConnectivityContext = createContext({ online: true, reconnects: 0 });
/** `reconnects` increments each time the connection returns, so pages can resync. */
export const useConnectivity = () => useContext(ConnectivityContext);

export default function Shell() {
  const { investigator, signOut } = useAuth();
  const [reconnects, setReconnects] = useState(0);
  const online = useOnline(() => setReconnects((n) => n + 1));
  return (
    <ConnectivityContext.Provider value={{ online, reconnects }}>
      <div className="min-h-full">
        <header className="safe-top sticky top-0 z-30 bg-ink text-white">
          <div className="mx-auto flex h-12 max-w-5xl items-center justify-between gap-3 px-4">
            <Link to="/" className="flex items-center gap-2">
              <img src="/icons/icon.svg" alt="" className="size-6 rounded" />
              <span className="text-sm font-semibold tracking-wide">ARGUS</span>
              <span className="text-xs text-white/60">Investigator</span>
            </Link>
            <div className="flex items-center gap-1.5 text-xs sm:gap-3">
              <span className="hidden text-right leading-tight sm:block">
                <span className="block text-white/90">{investigator?.name}</span>
                <span className="block text-white/50">{investigator?.title}</span>
              </span>
              <InstallApp />
              <button onClick={() => signOut()} className="inline-flex min-h-9 items-center gap-1 rounded px-2 py-1 text-white/80 hover:bg-white/10" aria-label="Sign out">
                <LogOut className="size-4" /><span className="hidden sm:inline">Sign out</span>
              </button>
            </div>
          </div>
          <UpdateBanner />
          {!online && (
            <div className="flex items-center justify-center gap-1.5 bg-med px-4 py-1 text-xs text-white" role="status">
              <WifiOff className="size-3.5" />Offline: showing what's already loaded. Actions are paused until you reconnect.
            </div>
          )}
        </header>
        <main className="mx-auto max-w-5xl px-3 pb-24 pt-4 sm:px-4">
          <Outlet />
        </main>
        <footer className="pb-6 text-center text-[11px] text-muted">
          Synthetic data only. Risk scores support human review; they are not fraud determinations.
        </footer>
      </div>
    </ConnectivityContext.Provider>
  );
}
