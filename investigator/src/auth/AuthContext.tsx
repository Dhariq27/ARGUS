import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from 'react';
import { api, session, setUnauthorizedHandler, type Session } from '../api/client';
import type { Investigator } from '../types';

interface AuthState {
  investigator: Investigator | null;
  signIn: (username: string, password: string) => Promise<void>;
  register: (name: string, email: string, password: string) => Promise<void>;
  signOut: (reason?: string) => void;
  notice: string | null;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [current, setCurrent] = useState<Session | null>(() => session.get());
  const [notice, setNotice] = useState<string | null>(null);

  const signOut = useCallback((reason?: string) => {
    session.clear();
    setCurrent(null);
    setNotice(reason ?? null);
  }, []);

  useEffect(() => {
    setUnauthorizedHandler(() => signOut('Your session ended. Please sign in again.'));
  }, [signOut]);

  // Sign out automatically when the token expires while the app stays open.
  useEffect(() => {
    if (!current) return;
    const ms = current.expires_at * 1000 - Date.now();
    const t = window.setTimeout(() => signOut('Your session expired. Please sign in again.'), Math.max(ms, 0));
    return () => window.clearTimeout(t);
  }, [current, signOut]);

  const signIn = useCallback(async (username: string, password: string) => {
    const s = await api.login(username, password);
    session.set(s);
    setNotice(null);
    setCurrent(s);
  }, []);

  const register = useCallback(async (name: string, email: string, password: string) => {
    const s = await api.register(name, email, password);
    session.set(s);
    setNotice(null);
    setCurrent(s);
  }, []);

  const value = useMemo(() => ({ investigator: current?.investigator ?? null, signIn, register, signOut, notice }),
    [current, signIn, register, signOut, notice]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth() {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error('useAuth must be used inside AuthProvider');
  return ctx;
}
