import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ShieldCheck } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import { Button, ErrorNote, Field, inputClass } from '../components/ui';
import { InstallApp } from '../components/InstallApp';

export default function Login() {
  const { signIn, notice } = useAuth();
  const [username, setUsername] = useState('');
  const [password, setPassword] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    setBusy(true); setError(null);
    try {
      await signIn(username.trim(), password);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally { setBusy(false); }
  };

  return (
    <div className="safe-top flex min-h-screen flex-col items-center justify-center bg-ink px-4 py-10">
      <div className="mb-6 flex flex-col items-center text-center text-white">
        <img src="/icons/icon.svg" alt="" className="mb-3 size-14 rounded-xl" />
        <h1 className="text-xl font-semibold tracking-wide">ARGUS</h1>
        <p className="text-sm font-medium text-white/80">Investigator</p>
        <p className="mt-1 text-sm text-white/60">Healthcare fraud intelligence for your assigned SIU cases</p>
      </div>
      <form onSubmit={submit} className="w-full max-w-sm space-y-3 rounded-xl bg-white p-5 shadow-lg">
        {notice && <p className="rounded bg-steel-50 px-3 py-2 text-xs text-steel" role="status">{notice}</p>}
        <Field label="Username or email">
          <input className={inputClass} value={username} onChange={(e) => setUsername(e.target.value)} autoComplete="username"
            autoCapitalize="none" spellCheck={false} placeholder="e.g. marcus.brennan" required />
        </Field>
        <Field label="Password">
          <input className={inputClass} type="password" value={password} onChange={(e) => setPassword(e.target.value)}
            autoComplete="current-password" required />
        </Field>
        {error && <ErrorNote message={error} />}
        <Button variant="primary" type="submit" disabled={busy || !username || !password} className="w-full">
          {busy ? 'Signing in…' : 'Sign in'}
        </Button>
        <p className="text-center text-xs text-muted">New investigator? <Link to="/register" className="font-medium text-steel underline">Create an account</Link></p>
        <p className="flex items-start gap-1.5 pt-1 text-[11px] text-muted">
          <ShieldCheck className="mt-px size-3.5 shrink-0" />
          Demo environment with synthetic data. Accounts are the SIU investigators the admin can assign cases to.
        </p>
      </form>
      <div className="mt-4"><InstallApp variant="link" /></div>
    </div>
  );
}
