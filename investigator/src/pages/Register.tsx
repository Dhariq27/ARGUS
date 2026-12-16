import { useState, type FormEvent } from 'react';
import { Link } from 'react-router-dom';
import { ShieldCheck } from 'lucide-react';
import { useAuth } from '../auth/AuthContext';
import { Button, ErrorNote, Field, inputClass } from '../components/ui';

export default function Register() {
  const { register } = useAuth();
  const [name, setName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const submit = async (e: FormEvent) => {
    e.preventDefault();
    if (password !== confirm) { setError('The passwords do not match.'); return; }
    if (password.length < 8 || !/[A-Za-z]/.test(password) || !/\d/.test(password)) {
      setError('Use a password of at least 8 characters with letters and numbers.');
      return;
    }
    setBusy(true); setError(null);
    try {
      await register(name.trim(), email.trim(), password);   // signs in on success
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally { setBusy(false); }
  };

  return (
    <div className="safe-top flex min-h-screen flex-col items-center justify-center bg-ink px-4 py-10">
      <div className="mb-6 flex flex-col items-center text-center text-white">
        <img src="/icons/icon.svg" alt="" className="mb-3 size-14 rounded-xl" />
        <h1 className="text-xl font-semibold">Create investigator account</h1>
        <p className="mt-1 text-sm text-white/60">An administrator assigns cases to you after you register</p>
      </div>
      <form onSubmit={submit} className="w-full max-w-sm space-y-3 rounded-xl bg-white p-5 shadow-lg">
        <Field label="Full name" hint="This is the name administrators see when assigning cases.">
          <input className={inputClass} value={name} onChange={(e) => setName(e.target.value)} autoComplete="name" required maxLength={60} />
        </Field>
        <Field label="Email">
          <input className={inputClass} type="email" value={email} onChange={(e) => setEmail(e.target.value)} autoComplete="email"
            autoCapitalize="none" spellCheck={false} required maxLength={254} />
        </Field>
        <Field label="Password" hint="At least 8 characters, with letters and numbers.">
          <input className={inputClass} type="password" value={password} onChange={(e) => setPassword(e.target.value)}
            autoComplete="new-password" required minLength={8} />
        </Field>
        <Field label="Confirm password">
          <input className={inputClass} type="password" value={confirm} onChange={(e) => setConfirm(e.target.value)}
            autoComplete="new-password" required />
        </Field>
        {error && <ErrorNote message={error} />}
        <Button variant="primary" type="submit" disabled={busy || !name || !email || !password || !confirm} className="w-full">
          {busy ? 'Creating account…' : 'Create account'}
        </Button>
        <p className="text-center text-xs text-muted">Already registered? <Link to="/" className="font-medium text-steel underline">Sign in</Link></p>
        <p className="flex items-start gap-1.5 pt-1 text-[11px] text-muted">
          <ShieldCheck className="mt-px size-3.5 shrink-0" />
          Demo environment with synthetic data. Your password is stored only as a salted hash.
        </p>
      </form>
    </div>
  );
}
