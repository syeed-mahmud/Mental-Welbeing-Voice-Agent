import { useState, useEffect, FormEvent } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { initSupabase } from '@/lib/supabase';
import { loadConfig } from '@/lib/config';
import { signIn, signInWithGoogle } from '@/lib/auth';
import { safeInternalPath } from '@/lib/safePath';
import KenshoLogo from '@/components/KenshoLogo';

export default function LoginPage() {
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const from = safeInternalPath(searchParams.get('from'));
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [showPwd, setShowPwd] = useState(false);
  const [remember, setRemember] = useState(true);
  const [error, setError] = useState('');
  const [loading, setLoading] = useState(false);

  useEffect(() => {
    loadConfig().then(() => initSupabase());
  }, []);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setLoading(true);
    const result = await signIn({ email, password });
    setLoading(false);
    if (!result.ok) { setError(result.error || 'Login failed'); return; }
    if (!result.session) { setError('Login failed: no active session was created.'); return; }
    navigate(from, { replace: true });
  };

  const handleGoogleSignIn = async () => {
    setError('');
    setLoading(true);
    if (from !== '/') sessionStorage.setItem('auth_return_to', from);
    const result = await signInWithGoogle();
    setLoading(false);
    if (!result.ok) {
      sessionStorage.removeItem('auth_return_to');
      setError(result.error || 'Google login failed');
    }
  };

  return (
    <div className="min-h-screen bg-[#050507] text-white relative overflow-hidden flex flex-col font-sans">

      {/* Background overlays (mirrors hero) */}
      <div className="fixed inset-0 -z-30 bg-black">
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_center,transparent_0%,#050507_100%)] opacity-90 z-10" />
        <div className="absolute inset-0 bg-gradient-to-b from-[#050507]/20 via-transparent to-[#050507] opacity-90 z-10" />
      </div>

      {/* Diagonal texture */}
      <div className="fixed inset-0 pointer-events-none -z-10 opacity-[0.02]"
        style={{ backgroundImage: 'repeating-linear-gradient(45deg, #ffffff 0, #ffffff 1px, transparent 1px, transparent 12px)' }} />

      {/* Frame grid corners */}
      <div className="fixed inset-3 md:inset-6 border border-white/5 pointer-events-none z-50">
        <div className="absolute -top-[1px] -left-[1px] w-4 h-4 border-t border-l border-white/30" />
        <div className="absolute -top-[1px] -right-[1px] w-4 h-4 border-t border-r border-white/30" />
        <div className="absolute -bottom-[1px] -left-[1px] w-4 h-4 border-b border-l border-white/30" />
        <div className="absolute -bottom-[1px] -right-[1px] w-4 h-4 border-b border-r border-white/30" />
        <div className="absolute top-1/2 left-0 w-2 h-[1px] bg-white/10" />
        <div className="absolute top-1/2 right-0 w-2 h-[1px] bg-white/10" />
      </div>

      {/* Top bar */}
      <header className="relative z-20 px-6 py-6 md:px-16 md:py-8 flex items-center justify-between">
        <KenshoLogo size="md" />
        <div className="flex items-center gap-3 text-xs text-white/40">
          <span className="w-1.5 h-1.5 rounded-full bg-sage-400 inline-block" />
          <span>Welcome back</span>
          <Link to="/" className="text-white/60 hover:text-white transition-colors ml-2">← Back to home</Link>
        </div>
      </header>

      {/* Main: two-column card */}
      <main className="flex-1 flex items-center justify-center px-6 py-10 md:px-16">
        <div className="w-full max-w-[920px] grid grid-cols-1 md:grid-cols-2 rounded-2xl overflow-hidden border border-white/[0.07] bg-white/[0.02] backdrop-blur-3xl shadow-[0_8px_32px_rgba(0,0,0,0.5),inset_0_1px_1px_rgba(255,255,255,0.08)]">

          {/* Form side */}
          <section className="p-8 md:p-12 flex flex-col justify-center">
            <div className="flex items-center gap-3 text-[11px] tracking-[0.18em] uppercase text-white/45 mb-8">
              <span className="w-6 h-[1px] bg-white/30" />
              <span>Continue · Session 12</span>
            </div>

            <h1 className="font-serif text-3xl md:text-4xl font-normal leading-[1.1] tracking-tight text-white mb-2">
              Welcome <span className="italic">back</span>
            </h1>
            <p className="text-white/50 text-sm mb-8">
              New here?{' '}
              <Link to="/signup" className="text-white/80 hover:text-white underline underline-offset-2 transition-colors">Create an account</Link>
              {' '}· Or{' '}
              <Link to="/session" className="text-white/80 hover:text-white underline underline-offset-2 transition-colors">begin without one</Link>.
            </p>

            {error && (
              <div className="mb-4 px-4 py-3 rounded-lg bg-coral-500/10 border border-coral-500/30 text-coral-500 text-sm">{error}</div>
            )}

            <form onSubmit={handleSubmit} noValidate className="flex flex-col gap-4">
              {/* Email */}
              <div className="relative">
                <input
                  type="email"
                  placeholder="Email or phone"
                  autoComplete="username"
                  required
                  value={email}
                  onChange={e => setEmail(e.target.value)}
                  className="w-full px-4 py-3.5 rounded-xl bg-white/[0.04] border border-white/[0.07] text-white placeholder:text-white/35 text-sm focus:outline-none focus:border-white/20 focus:bg-white/[0.06] transition-all"
                />
              </div>

              {/* Password */}
              <div className="relative">
                <input
                  type={showPwd ? 'text' : 'password'}
                  placeholder="Password"
                  autoComplete="current-password"
                  required
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                  className="w-full px-4 py-3.5 pr-12 rounded-xl bg-white/[0.04] border border-white/[0.07] text-white placeholder:text-white/35 text-sm focus:outline-none focus:border-white/20 focus:bg-white/[0.06] transition-all"
                />
                <button
                  type="button"
                  aria-label="Toggle password visibility"
                  onClick={() => setShowPwd(!showPwd)}
                  className="absolute right-4 top-1/2 -translate-y-1/2 text-white/40 hover:text-white transition-colors"
                >
                  <iconify-icon icon={showPwd ? 'solar:eye-closed-linear' : 'solar:eye-linear'} style={{ fontSize: '18px' }} />
                </button>
              </div>

              {/* Remember + Forgot */}
              <div className="flex items-center justify-between">
                <label className="flex items-center gap-2.5 cursor-pointer group">
                  <input
                    type="checkbox"
                    checked={remember}
                    onChange={e => setRemember(e.target.checked)}
                    className="sr-only"
                  />
                  <span className={`w-4 h-4 rounded border flex items-center justify-center transition-colors ${remember ? 'bg-white border-white' : 'bg-transparent border-white/20'}`}>
                    {remember && (
                      <svg width="10" height="10" viewBox="0 0 10 10" fill="none">
                        <path d="M2 5L4 7.5L8.5 2.5" stroke="#050507" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                      </svg>
                    )}
                  </span>
                  <span className="text-xs text-white/50 group-hover:text-white/70 transition-colors">Stay signed in on this device</span>
                </label>
                <a href="#" className="text-xs text-cyan-300/80 hover:text-cyan-300 transition-colors border-b border-cyan-300/30 pb-px">Forgot?</a>
              </div>

              {/* Submit */}
              <button
                type="submit"
                disabled={loading}
                className="relative overflow-hidden mt-2 w-full flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl bg-white text-[#050507] font-medium text-sm hover:bg-white/90 transition-all shadow-[0_8px_24px_rgba(255,255,255,0.15)] disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
              >
                {loading ? 'Signing in…' : 'Continue to your space'}
                <iconify-icon icon="solar:arrow-right-linear" style={{ fontSize: '16px' }} />
              </button>

              <div className="flex items-center gap-4 my-2">
                <span className="h-[1px] flex-1 bg-white/10" />
                <span className="text-xs text-white/40 uppercase tracking-widest">Or</span>
                <span className="h-[1px] flex-1 bg-white/10" />
              </div>

              <button
                type="button"
                onClick={handleGoogleSignIn}
                disabled={loading}
                className="relative w-full flex items-center justify-center gap-3 px-6 py-3.5 rounded-xl bg-white/[0.04] border border-white/[0.07] text-white hover:bg-white/[0.08] transition-all cursor-pointer disabled:opacity-50 disabled:cursor-not-allowed"
              >
                <iconify-icon icon="logos:google-icon" style={{ fontSize: '18px' }} />
                <span className="text-sm font-medium text-white/90">Continue with Google</span>
              </button>
            </form>

            <p className="mt-8 text-center text-[11px] tracking-[0.18em] uppercase text-white/25">
              Encrypted in transit · no data sold · ever
            </p>
          </section>

          {/* Art side */}
          <section className="hidden md:flex flex-col items-center justify-center p-12 bg-white/[0.02] border-l border-white/[0.06] relative overflow-hidden">
            {/* Glow orb */}
            <div className="absolute inset-0 pointer-events-none">
              <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-64 h-64 rounded-full bg-gradient-to-br from-sage-400 to-teal-500 opacity-20 blur-3xl" />
            </div>

            {/* Breathing orb */}
            <div className="relative flex items-center justify-center mb-8">
              <span className="absolute w-44 h-44 rounded-full border border-sage-400/30 ring-pulse" />
              <span className="absolute w-44 h-44 rounded-full border border-sage-400/20 ring-pulse" style={{ animationDelay: '1.2s' }} />
              <div className="orb-breathe relative w-36 h-36 rounded-full bg-gradient-to-br from-sage-300 via-teal-500 to-sage-600 shadow-[0_0_60px_rgba(45,168,157,0.35)]">
                <div className="absolute inset-0 rounded-full bg-gradient-to-tl from-white/30 to-transparent mix-blend-overlay" />
                <div className="absolute inset-3 rounded-full border border-white/20" />
                <div className="absolute inset-0 flex items-center justify-center gap-[3px]">
                  {['h-5', 'h-8', 'h-11', 'h-8', 'h-5'].map((h, i) => (
                    <span key={i} className={`bar w-[3px] ${h} bg-white/75 rounded-full`} style={{ animationDelay: `${i * 0.15}s` }} />
                  ))}
                </div>
              </div>
            </div>

            {/* Quote */}
            <blockquote className="text-center max-w-[260px]">
              <p className="font-serif italic text-white/70 text-[15px] leading-[1.65] mb-4">
                "The soul always knows what to do to heal itself. The challenge is to silence the mind."
              </p>
              <cite className="text-[11px] tracking-[0.18em] uppercase text-white/35 not-italic">— Caroline Myss</cite>
            </blockquote>
          </section>
        </div>
      </main>
    </div>
  );
}
