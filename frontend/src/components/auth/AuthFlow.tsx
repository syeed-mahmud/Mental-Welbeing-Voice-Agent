import { useEffect, useRef, useState, FormEvent } from 'react';
import { Link, useNavigate } from 'react-router-dom';
import { getSupabase, initSupabase } from '@/lib/supabase';
import { loadConfig } from '@/lib/config';
import {
  friendlyAuthError,
  requestPasswordReset,
  signIn,
  signInWithGoogle,
  updatePassword,
} from '@/lib/auth';

/** The form side of the auth card, driven by a single `mode`.
 *
 *    signin   → email + password (+ Google)          ← Forgot? switches to…
 *    forgot   → one email box + "Send reset link"    ← same card, no page hop
 *    sent     → "check your inbox", resend w/ cooldown
 *    recovery → arrived from the email link: shows the account email, new
 *               password + confirm                    (ResetPasswordPage)
 *    invalid  → link expired / used / other browser
 *    done     → password updated
 *
 *  Every mode renders inside the same AuthShell, so the user never leaves the
 *  card. Each mode's form is keyed by mode so React remounts it: autoFocus
 *  lands on the first field and the enter animation replays. */

type Mode = 'signin' | 'forgot' | 'sent' | 'recovery' | 'invalid' | 'done';

const MIN_PASSWORD = 8;
const RESEND_SECONDS = 60;

const INPUT =
  'w-full px-4 py-3.5 rounded-xl bg-white/[0.04] border border-white/[0.07] text-white placeholder:text-white/35 text-sm focus:outline-none focus:border-white/20 focus:bg-white/[0.06] transition-all';
const PRIMARY =
  'relative overflow-hidden mt-2 w-full flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl bg-white text-[#050507] font-medium text-sm hover:bg-white/90 transition-all shadow-[0_8px_24px_rgba(255,255,255,0.15)] disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer';
const GHOST =
  'relative w-full flex items-center justify-center gap-3 px-6 py-3.5 rounded-xl bg-white/[0.04] border border-white/[0.07] text-white hover:bg-white/[0.08] transition-all cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed';
const LINK = 'text-white/80 hover:text-white underline underline-offset-2 transition-colors';

function Eyebrow({ children }: { children: React.ReactNode }) {
  return (
    <div className="flex items-center gap-3 text-[11px] tracking-[0.18em] uppercase text-white/45 mb-8">
      <span className="w-6 h-[1px] bg-white/30" />
      <span>{children}</span>
    </div>
  );
}

function Title({ children }: { children: React.ReactNode }) {
  return (
    <h1 className="font-serif text-3xl md:text-4xl font-normal leading-[1.1] tracking-tight text-white mb-2">
      {children}
    </h1>
  );
}

function Notice({ kind, children }: { kind: 'error' | 'info'; children: React.ReactNode }) {
  const cls =
    kind === 'error'
      ? 'bg-coral-500/10 border-coral-500/30 text-coral-500'
      : 'bg-sage-400/10 border-sage-400/30 text-sage-300';
  return (
    <div role={kind === 'error' ? 'alert' : 'status'} className={`mb-4 px-4 py-3 rounded-lg border text-sm ${cls}`}>
      {children}
    </div>
  );
}

function EmailChip({ email }: { email: string }) {
  return (
    <div className="mb-4 flex items-center gap-3 px-4 py-3 rounded-xl bg-white/[0.03] border border-white/[0.07]">
      <span className="w-8 h-8 rounded-full bg-sage-400/15 border border-sage-400/30 flex items-center justify-center flex-none">
        <iconify-icon icon="solar:letter-linear" className="text-sage-300" style={{ fontSize: '16px' }} />
      </span>
      <div className="min-w-0">
        <div className="text-[10px] tracking-[0.18em] uppercase text-white/35">Account</div>
        <div className="text-sm text-white/90 truncate">{email}</div>
      </div>
    </div>
  );
}

function EyeToggle({ on, onToggle }: { on: boolean; onToggle: () => void }) {
  return (
    <button
      type="button"
      aria-label={on ? 'Hide password' : 'Show password'}
      aria-pressed={on}
      onClick={onToggle}
      className="absolute right-4 top-1/2 -translate-y-1/2 text-white/40 hover:text-white transition-colors"
    >
      <iconify-icon icon={on ? 'solar:eye-closed-linear' : 'solar:eye-linear'} style={{ fontSize: '18px' }} />
    </button>
  );
}

export type AuthMode = Mode;

export default function AuthFlow({
  initialMode,
  from = '/',
  onModeChange,
}: {
  initialMode: 'signin' | 'recovery';
  from?: string;
  /** Lets the page keep the top-bar label in step with the card. */
  onModeChange?: (mode: Mode) => void;
}) {
  const navigate = useNavigate();
  const [mode, setMode] = useState<Mode>(initialMode);
  useEffect(() => { onModeChange?.(mode); }, [mode, onModeChange]);

  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [confirm, setConfirm] = useState('');
  const [showPwd, setShowPwd] = useState(false);
  const [remember, setRemember] = useState(true);

  const [error, setError] = useState('');
  const [info, setInfo] = useState('');
  const [loading, setLoading] = useState(false);
  const [cooldown, setCooldown] = useState(0);
  const cooldownRef = useRef<number | null>(null);

  // Account email for recovery mode, read off the recovery session. Mirrored
  // in a ref because the give-up timer below must read the LIVE value — a
  // closure over state would see the initial '' forever and flip a working
  // form to "invalid" at the 8-second mark.
  const [accountEmail, setAccountEmailState] = useState('');
  const accountEmailRef = useRef('');
  const giveUpTimer = useRef<number | null>(null);
  const setAccountEmail = (v: string) => {
    accountEmailRef.current = v;
    setAccountEmailState(v);
    if (v && giveUpTimer.current) { window.clearTimeout(giveUpTimer.current); giveUpTimer.current = null; }
  };

  const go = (next: Mode) => {
    setError('');
    setInfo('');
    setMode(next);
  };

  // Resend countdown.
  useEffect(() => {
    if (cooldown <= 0) return;
    cooldownRef.current = window.setTimeout(() => setCooldown(c => c - 1), 1000);
    return () => { if (cooldownRef.current) window.clearTimeout(cooldownRef.current); };
  }, [cooldown]);

  // Sign-in page: just make sure the client is ready.
  useEffect(() => {
    if (initialMode !== 'signin') return;
    loadConfig().then(() => initSupabase());
  }, [initialMode]);

  // Recovery landing: the SDK (detectSessionInUrl) reads the session out of
  // the URL fragment (#access_token=…&type=recovery) on its own and fires
  // PASSWORD_RECOVERY. Wait for it, read the email off it, then show the
  // form. No session within 8s → the link is unusable.
  useEffect(() => {
    if (initialMode !== 'recovery') return;
    let mounted = true;
    let unsubscribe: (() => void) | undefined;
    giveUpTimer.current = window.setTimeout(() => {
      if (mounted && !accountEmailRef.current) setMode(m => (m === 'recovery' ? 'invalid' : m));
    }, 8000);

    const q = new URLSearchParams(window.location.search);
    const h = new URLSearchParams(window.location.hash.replace(/^#/, ''));
    const code = q.get('error_code') || h.get('error_code');
    const desc = q.get('error_description') || h.get('error_description');
    if (code || desc) {
      setError(code === 'otp_expired' ? 'This reset link has expired.' : (desc || 'This reset link is not valid.').replace(/\+/g, ' '));
      setMode('invalid');
      return () => { mounted = false; if (giveUpTimer.current) window.clearTimeout(giveUpTimer.current); };
    }

    (async () => {
      await loadConfig();
      const sb = getSupabase() ?? (await initSupabase());
      if (!mounted) return;
      if (!sb) { setError('Authentication is not configured.'); setMode('invalid'); return; }

      const { data } = sb.auth.onAuthStateChange((event, session) => {
        if (!mounted) return;
        if ((event === 'PASSWORD_RECOVERY' || event === 'SIGNED_IN') && session?.user?.email) {
          setAccountEmail(session.user.email);
        }
      });
      unsubscribe = () => data.subscription.unsubscribe();

      const { data: { session } } = await sb.auth.getSession();
      if (mounted && session?.user?.email) setAccountEmail(session.user.email);
    })();

    return () => { mounted = false; if (giveUpTimer.current) window.clearTimeout(giveUpTimer.current); unsubscribe?.(); };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [initialMode]);

  // On the email-link page, "sign in" is a different route; on the login page
  // it's just the first mode of this same card.
  const backToSignIn = () => (initialMode === 'recovery' ? navigate('/login') : go('signin'));

  // ---------------------------------------------------------------- handlers

  const handleSignIn = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    const result = await signIn({ email, password });
    setLoading(false);
    if (!result.ok) { setError(friendlyAuthError(result.error, 'signin')); return; }
    if (!result.session) { setError('Sign in did not create a session. Please verify your email and try again.'); return; }
    navigate(from, { replace: true });
  };

  const handleGoogle = async () => {
    setError('');
    setLoading(true);
    if (from !== '/') sessionStorage.setItem('auth_return_to', from);
    const result = await signInWithGoogle();
    setLoading(false);
    if (!result.ok) {
      sessionStorage.removeItem('auth_return_to');
      setError(friendlyAuthError(result.error, 'signin'));
    }
  };

  const sendReset = async (): Promise<boolean> => {
    const addr = email.trim();
    if (!addr || !/^\S+@\S+\.\S+$/.test(addr)) { setError('Enter the email address you signed up with.'); return false; }
    setError('');
    setLoading(true);
    const result = await requestPasswordReset(addr);
    setLoading(false);
    if (!result.ok) { setError(friendlyAuthError(result.error, 'reset')); return false; }
    setCooldown(RESEND_SECONDS);
    return true;
  };

  const handleForgot = async (e: FormEvent) => {
    e.preventDefault();
    if (await sendReset()) go('sent');
  };

  const handleResend = async () => {
    if (cooldown > 0) return;
    if (await sendReset()) setInfo('Sent again. Give it a minute, and check spam.');
  };

  const handleSetPassword = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    if (password.length < MIN_PASSWORD) { setError(`Use at least ${MIN_PASSWORD} characters.`); return; }
    if (password !== confirm) { setError("The two passwords don't match."); return; }
    setLoading(true);
    const result = await updatePassword(password);
    setLoading(false);
    if (!result.ok) { setError(friendlyAuthError(result.error, 'update')); return; }
    go('done');
  };

  const pwdTooShort = password.length > 0 && password.length < MIN_PASSWORD;
  const pwdMismatch = confirm.length > 0 && confirm !== password;
  const pwdReady = password.length >= MIN_PASSWORD && confirm === password;

  // ------------------------------------------------------------------ render

  return (
    <div key={mode === 'recovery' ? `recovery-${accountEmail ? 'form' : 'checking'}` : mode} className="auth-mode-in">
      {/* ─────────────────────────────── SIGN IN ─────────────────────────────── */}
      {mode === 'signin' && (
        <>
          <Eyebrow>Continue · Session 12</Eyebrow>
          <Title>Welcome <span className="italic">back</span></Title>
          <p className="text-white/50 text-sm mb-8">
            New here? <Link to="/signup" className={LINK}>Create an account</Link>.
          </p>

          {error && <Notice kind="error">{error}</Notice>}

          <form onSubmit={handleSignIn} noValidate className="flex flex-col gap-4">
            <input
              type="email" placeholder="Email or phone" aria-label="Email or phone" autoComplete="username" required autoFocus
              value={email} onChange={e => setEmail(e.target.value)} className={INPUT}
            />
            <div className="relative">
              <input
                type={showPwd ? 'text' : 'password'} placeholder="Password" aria-label="Password" autoComplete="current-password" required
                value={password} onChange={e => setPassword(e.target.value)} className={`${INPUT} pr-12`}
              />
              <EyeToggle on={showPwd} onToggle={() => setShowPwd(v => !v)} />
            </div>

            <div className="flex items-center justify-between">
              <label className="flex items-center gap-2.5 cursor-pointer group">
                <input type="checkbox" className="sr-only peer" checked={remember} onChange={e => setRemember(e.target.checked)} />
                <span className="w-4 h-4 rounded border border-white/20 bg-white/[0.04] flex items-center justify-center peer-checked:bg-sage-400 peer-checked:border-sage-400 transition-all group-hover:border-white/40">
                  {remember && <iconify-icon icon="solar:check-read-linear" className="text-[#050507]" style={{ fontSize: '12px' }} />}
                </span>
                <span className="text-xs text-white/50 group-hover:text-white/70 transition-colors">Stay signed in on this device</span>
              </label>
              <button
                type="button"
                onClick={() => go('forgot')}
                className="text-xs text-cyan-300/80 hover:text-cyan-300 transition-colors border-b border-cyan-300/30 pb-px cursor-pointer"
              >
                Forgot?
              </button>
            </div>

            <button type="submit" disabled={loading} className={PRIMARY}>
              {loading ? 'Signing in…' : 'Continue to your space'}
              <iconify-icon icon="solar:arrow-right-linear" style={{ fontSize: '16px' }} />
            </button>

            <div className="flex items-center gap-4 my-2">
              <span className="h-[1px] flex-1 bg-white/10" />
              <span className="text-xs text-white/40 uppercase tracking-widest">Or</span>
              <span className="h-[1px] flex-1 bg-white/10" />
            </div>

            <button type="button" onClick={handleGoogle} disabled={loading} className={GHOST}>
              <iconify-icon icon="logos:google-icon" style={{ fontSize: '18px' }} />
              <span className="text-sm font-medium text-white/90">Continue with Google</span>
            </button>
          </form>

          <p className="mt-8 text-center text-[11px] tracking-[0.18em] uppercase text-white/25">
            Encrypted in transit · no data sold · ever
          </p>
        </>
      )}

      {/* ─────────────────────────────── FORGOT ──────────────────────────────── */}
      {mode === 'forgot' && (
        <>
          <Eyebrow>Account · Reset password</Eyebrow>
          <Title>Forgot your <span className="italic">password?</span></Title>
          <p className="text-white/50 text-sm mb-8">
            Enter the email you signed up with. We'll send a link that lets you choose a new one.
          </p>

          {error && <Notice kind="error">{error}</Notice>}

          <form onSubmit={handleForgot} noValidate className="flex flex-col gap-4">
            <input
              type="email" placeholder="Email address" aria-label="Email address" autoComplete="username" required autoFocus
              value={email} onChange={e => setEmail(e.target.value)} className={INPUT}
            />
            <button type="submit" disabled={loading} className={PRIMARY}>
              {loading ? 'Sending…' : 'Send reset link'}
              <iconify-icon icon="solar:letter-linear" style={{ fontSize: '16px' }} />
            </button>
            <button type="button" onClick={backToSignIn} className={`${GHOST} mt-1`}>
              <iconify-icon icon="solar:arrow-left-linear" style={{ fontSize: '16px' }} />
              <span className="text-sm font-medium text-white/90">Back to sign in</span>
            </button>
          </form>

          <p className="mt-8 text-center text-[11px] tracking-[0.18em] uppercase text-white/25">
            The link works once · for one hour · on any device
          </p>
        </>
      )}

      {/* ─────────────────────────────── SENT ────────────────────────────────── */}
      {mode === 'sent' && (
        <>
          <Eyebrow>Account · Reset password</Eyebrow>
          <div className="w-12 h-12 rounded-full bg-sage-400/15 border border-sage-400/30 flex items-center justify-center mb-6">
            <iconify-icon icon="solar:letter-opened-linear" className="text-sage-300" style={{ fontSize: '22px' }} />
          </div>
          <Title>Check your <span className="italic">inbox</span></Title>
          <p className="text-white/50 text-sm mb-2">
            If there's an account for <span className="text-white/90">{email.trim()}</span>, a reset link is on its way.
          </p>
          <p className="text-white/40 text-xs mb-8">
            Not there in a minute? Check spam. Open the link on any device — and make sure it's the <em>newest</em> email; each new request replaces the last link.
          </p>

          {info && <Notice kind="info">{info}</Notice>}
          {error && <Notice kind="error">{error}</Notice>}

          <div className="flex flex-col gap-3">
            <button type="button" onClick={handleResend} disabled={loading || cooldown > 0} className={GHOST}>
              <iconify-icon icon="solar:refresh-linear" style={{ fontSize: '16px' }} />
              <span className="text-sm font-medium text-white/90">
                {cooldown > 0 ? `Resend in ${cooldown}s` : 'Resend link'}
              </span>
            </button>
            <div className="flex items-center justify-between text-xs text-white/50 px-1">
              <button type="button" onClick={() => go('forgot')} className={LINK}>Use a different email</button>
              <button type="button" onClick={backToSignIn} className={LINK}>Back to sign in</button>
            </div>
          </div>
        </>
      )}

      {/* ─────────────────────────────── RECOVERY ────────────────────────────── */}
      {mode === 'recovery' && !accountEmail && (
        <>
          <Eyebrow>Account · New password</Eyebrow>
          <Title>One <span className="italic">moment</span></Title>
          <p className="text-white/50 text-sm" role="status">Checking your reset link…</p>
        </>
      )}

      {mode === 'recovery' && accountEmail && (
        <>
          <Eyebrow>Account · New password</Eyebrow>
          <Title>Choose a new <span className="italic">password</span></Title>
          <p className="text-white/50 text-sm mb-6">You'll stay signed in on this device afterwards.</p>

          <EmailChip email={accountEmail} />

          {error && <Notice kind="error">{error}</Notice>}

          <form onSubmit={handleSetPassword} noValidate className="flex flex-col gap-4">
            <div className="relative">
              <input
                type={showPwd ? 'text' : 'password'} placeholder="New password" aria-label="New password" autoComplete="new-password" required autoFocus
                minLength={MIN_PASSWORD} value={password} onChange={e => setPassword(e.target.value)}
                aria-describedby="pwd-hint" className={`${INPUT} pr-12 ${pwdTooShort ? 'border-coral-500/40' : ''}`}
              />
              <EyeToggle on={showPwd} onToggle={() => setShowPwd(v => !v)} />
            </div>
            <input
              type={showPwd ? 'text' : 'password'} placeholder="Confirm new password" aria-label="Confirm new password" autoComplete="new-password" required
              value={confirm} onChange={e => setConfirm(e.target.value)}
              className={`${INPUT} ${pwdMismatch ? 'border-coral-500/40' : pwdReady ? 'border-sage-400/40' : ''}`}
            />
            <p id="pwd-hint" className="text-xs px-1 -mt-1" aria-live="polite">
              {pwdTooShort && <span className="text-coral-500/90">At least {MIN_PASSWORD} characters.</span>}
              {!pwdTooShort && pwdMismatch && <span className="text-coral-500/90">Passwords don't match yet.</span>}
              {pwdReady && <span className="text-sage-300">Looks good.</span>}
              {!pwdTooShort && !pwdMismatch && !pwdReady && <span className="text-white/35">At least {MIN_PASSWORD} characters.</span>}
            </p>
            <button type="submit" disabled={loading || !pwdReady} className={PRIMARY}>
              {loading ? 'Saving…' : 'Set new password'}
              <iconify-icon icon="solar:lock-password-linear" style={{ fontSize: '16px' }} />
            </button>
          </form>
        </>
      )}

      {/* ─────────────────────────────── INVALID ─────────────────────────────── */}
      {mode === 'invalid' && (
        <>
          <Eyebrow>Account · New password</Eyebrow>
          <div className="w-12 h-12 rounded-full bg-coral-500/10 border border-coral-500/30 flex items-center justify-center mb-6">
            <iconify-icon icon="solar:link-broken-minimalistic-linear" className="text-coral-500" style={{ fontSize: '22px' }} />
          </div>
          <Title>This link can't be <span className="italic">used</span></Title>
          <p className="text-white/50 text-sm mb-3">{error || 'The reset link is invalid, has expired, or was already used.'}</p>
          <p className="text-white/40 text-xs mb-8">
            Each link works once and for one hour, and requesting a new one replaces the old. If you have several reset emails, open the <em>newest</em>.
          </p>
          <button type="button" onClick={() => { setError(''); go('forgot'); }} className={PRIMARY}>
            Request a new link
            <iconify-icon icon="solar:arrow-right-linear" style={{ fontSize: '16px' }} />
          </button>
          <div className="mt-4 text-center text-xs text-white/50">
            <Link to="/login" className={LINK}>Back to sign in</Link>
          </div>
        </>
      )}

      {/* ─────────────────────────────── DONE ────────────────────────────────── */}
      {mode === 'done' && (
        <>
          <Eyebrow>Account · New password</Eyebrow>
          <div className="w-12 h-12 rounded-full bg-sage-400/15 border border-sage-400/30 flex items-center justify-center mb-6">
            <iconify-icon icon="solar:check-circle-linear" className="text-sage-300" style={{ fontSize: '22px' }} />
          </div>
          <Title>Password <span className="italic">updated</span></Title>
          <p className="text-white/50 text-sm mb-8" role="status">
            You're signed in{accountEmail ? <> as <span className="text-white/90">{accountEmail}</span></> : ''}. Use the new password next time.
          </p>
          <button type="button" onClick={() => navigate('/', { replace: true })} className={PRIMARY}>
            Continue
            <iconify-icon icon="solar:arrow-right-linear" style={{ fontSize: '16px' }} />
          </button>
        </>
      )}
    </div>
  );
}
