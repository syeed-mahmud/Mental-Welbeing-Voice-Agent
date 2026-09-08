import { useState, useEffect, FormEvent, lazy, Suspense } from 'react';
import { Link, useNavigate, useSearchParams } from 'react-router-dom';
import { initSupabase } from '@/lib/supabase';
import { loadConfig } from '@/lib/config';
import { signUp, signInWithGoogle } from '@/lib/auth';
import { safeInternalPath } from '@/lib/safePath';
import KenshoLogo from '@/components/KenshoLogo';
import { usePageMeta } from '@/lib/pageMeta';

const TermsModal = lazy(() => import('@/components/legal/TermsModal'));

export default function SignupPage() {
  const [termsOpen, setTermsOpen] = useState(false);
  usePageMeta({ title: 'Create account' });
  const navigate = useNavigate();
  const [searchParams] = useSearchParams();
  const from = safeInternalPath(searchParams.get('from'));
  const [firstName, setFirstName] = useState('');
  const [lastName, setLastName] = useState('');
  const [email, setEmail] = useState('');
  const [password, setPassword] = useState('');
  const [age, setAge] = useState('');
  const [gender, setGender] = useState('');
  const [showPwd, setShowPwd] = useState(false);
  const [agreed, setAgreed] = useState(false);
  const [error, setError] = useState('');
  const [info, setInfo] = useState('');
  const [loading, setLoading] = useState(false);

  useEffect(() => { loadConfig().then(() => initSupabase()); }, []);

  const handleSubmit = async (e: FormEvent) => {
    e.preventDefault();
    setError('');
    setInfo('');
    setLoading(true);
    const result = await signUp({ email, password, firstName, lastName, age, gender });
    setLoading(false);
    if (!result.ok) { setError(result.error || 'Sign up failed'); return; }

    // If Supabase auto-creates a session (email confirmation off), go straight in.
    if (result.session) {
      navigate(from, { replace: true });
      return;
    }
    // Otherwise email confirmation is pending — surface a clear instruction.
    setInfo(`We sent a confirmation link to ${email}. Open it, then sign in.`);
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
    <div className="min-h-screen bg-[#050507] text-white relative overflow-x-hidden flex flex-col font-sans">

      {/* Background overlays */}
      <div className="fixed inset-0 -z-30 bg-black">
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_center,transparent_0%,#050507_100%)] opacity-90 z-10" />
        <div className="absolute inset-0 bg-gradient-to-b from-[#050507]/20 via-transparent to-[#050507] opacity-90 z-10" />
      </div>
      <div className="fixed inset-0 pointer-events-none -z-10 opacity-[0.02]"
        style={{ backgroundImage: 'repeating-linear-gradient(45deg, #ffffff 0, #ffffff 1px, transparent 1px, transparent 12px)' }} />

      {/* Grid frame */}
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
          <span>Create your space</span>
          <Link to="/" className="text-white/60 hover:text-white transition-colors ml-2">← Back to home</Link>
        </div>
      </header>

      {/* Main: two-column card */}
      <main className="flex-1 flex items-center justify-center px-6 py-10 md:px-16">
        <div className="w-full max-w-[960px] grid grid-cols-1 md:grid-cols-2 rounded-2xl overflow-hidden border border-white/[0.07] bg-white/[0.02] backdrop-blur-3xl shadow-[0_8px_32px_rgba(0,0,0,0.5),inset_0_1px_1px_rgba(255,255,255,0.08)]">

          {/* Art side */}
          <section className="hidden md:flex flex-col items-center justify-center p-12 bg-white/[0.02] border-r border-white/[0.06] relative overflow-hidden">
            <div className="absolute inset-0 pointer-events-none">
              <div className="absolute top-1/2 left-1/2 -translate-x-1/2 -translate-y-1/2 w-64 h-64 rounded-full bg-gradient-to-br from-sage-400 to-teal-500 opacity-20 blur-3xl" />
            </div>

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

            <blockquote className="text-center max-w-[260px]">
              <p className="font-serif italic text-white/70 text-[15px] leading-[1.65] mb-4">
                "You don't have to have it all figured out to begin."
              </p>
              <cite className="text-[11px] tracking-[0.18em] uppercase text-white/35 not-italic">— Kensho</cite>
            </blockquote>
          </section>

          {/* Form side */}
          <section className="p-8 md:p-12 flex flex-col justify-center">
            <div className="flex items-center gap-3 text-[11px] tracking-[0.18em] uppercase text-white/45 mb-8">
              <span className="w-6 h-[1px] bg-white/30" />
              <span>New account</span>
            </div>

            <h1 className="font-serif text-3xl md:text-4xl font-normal leading-[1.1] tracking-tight text-white mb-2">
              Create your <span className="italic">space</span>
            </h1>
            <p className="text-white/50 text-sm mb-8">
              Already have one?{' '}
              <Link to="/login" className="text-white/80 hover:text-white underline underline-offset-2 transition-colors">Sign in</Link>.
            </p>

            {error && (
              <div className="mb-4 px-4 py-3 rounded-lg bg-coral-500/10 border border-coral-500/30 text-coral-500 text-sm">{error}</div>
            )}
            {info && (
              <div className="mb-4 px-4 py-3 rounded-lg bg-sage-400/10 border border-sage-400/30 text-sage-300 text-sm">
                {info}{' '}
                <Link to="/login" className="underline underline-offset-2 hover:text-white transition-colors">Go to sign in →</Link>
              </div>
            )}

            <form onSubmit={handleSubmit} noValidate className="flex flex-col gap-4">
              {/* Name row */}
              <div className="grid grid-cols-2 gap-3">
                <input
                  type="text"
                  placeholder="First name"
                  value={firstName}
                  onChange={e => setFirstName(e.target.value)}
                  className="w-full px-4 py-3 rounded-xl bg-white/[0.04] border border-white/[0.07] text-white placeholder:text-white/35 text-sm focus:outline-none focus:border-white/20 transition-all"
                />
                <input
                  type="text"
                  placeholder="Last name"
                  value={lastName}
                  onChange={e => setLastName(e.target.value)}
                  className="w-full px-4 py-3 rounded-xl bg-white/[0.04] border border-white/[0.07] text-white placeholder:text-white/35 text-sm focus:outline-none focus:border-white/20 transition-all"
                />
              </div>

              {/* Email */}
              <input
                type="email"
                placeholder="Email address"
                autoComplete="email"
                required
                value={email}
                onChange={e => setEmail(e.target.value)}
                className="w-full px-4 py-3 rounded-xl bg-white/[0.04] border border-white/[0.07] text-white placeholder:text-white/35 text-sm focus:outline-none focus:border-white/20 transition-all"
              />

              {/* Password */}
              <div className="relative">
                <input
                  type={showPwd ? 'text' : 'password'}
                  placeholder="Create a password"
                  autoComplete="new-password"
                  required
                  value={password}
                  onChange={e => setPassword(e.target.value)}
                  className="w-full px-4 py-3 pr-12 rounded-xl bg-white/[0.04] border border-white/[0.07] text-white placeholder:text-white/35 text-sm focus:outline-none focus:border-white/20 transition-all"
                />
                <button
                  type="button"
                  onClick={() => setShowPwd(!showPwd)}
                  className="absolute right-4 top-1/2 -translate-y-1/2 text-white/40 hover:text-white transition-colors"
                >
                  <iconify-icon icon={showPwd ? 'solar:eye-closed-linear' : 'solar:eye-linear'} style={{ fontSize: '18px' }} />
                </button>
              </div>

              {/* Age + Gender row */}
              <div className="grid grid-cols-2 gap-3">
                <input
                  type="number"
                  placeholder="Age"
                  min="13"
                  max="120"
                  value={age}
                  onChange={e => setAge(e.target.value)}
                  className="w-full px-4 py-3 rounded-xl bg-white/[0.04] border border-white/[0.07] text-white placeholder:text-white/35 text-sm focus:outline-none focus:border-white/20 transition-all"
                />
                <select
                  value={gender}
                  onChange={e => setGender(e.target.value)}
                  className="w-full px-4 py-3 rounded-xl bg-white/[0.04] border border-white/[0.07] text-white text-sm focus:outline-none focus:border-white/20 transition-all appearance-none"
                >
                  <option value="" className="bg-[#1a1b1e] text-white/60">Gender (optional)</option>
                  <option value="female" className="bg-[#1a1b1e]">Female</option>
                  <option value="male" className="bg-[#1a1b1e]">Male</option>
                  <option value="non-binary" className="bg-[#1a1b1e]">Non-binary</option>
                  <option value="prefer-not" className="bg-[#1a1b1e]">Prefer not to say</option>
                </select>
              </div>

              {/* T&C */}
              <label className="flex items-start gap-2.5 cursor-pointer group mt-1">
                <input type="checkbox" required checked={agreed} onChange={e => setAgreed(e.target.checked)} className="sr-only" />
                <span className={`mt-0.5 w-4 h-4 shrink-0 rounded border flex items-center justify-center transition-colors ${agreed ? 'bg-white border-white' : 'bg-transparent border-white/20'}`}>
                  {agreed && (
                    <svg width="10" height="10" viewBox="0 0 10 10" fill="none">
                      <path d="M2 5L4 7.5L8.5 2.5" stroke="#050507" strokeWidth="1.8" strokeLinecap="round" strokeLinejoin="round" />
                    </svg>
                  )}
                </span>
                <span className="text-xs text-white/50 leading-relaxed">
                  I agree to the{' '}
                  <button type="button" onClick={() => setTermsOpen(true)} className="text-white/70 hover:text-white underline underline-offset-2 transition-colors cursor-pointer bg-transparent border-0 p-0 font-inherit">Terms &amp; Conditions</button>
                  {' '}and{' '}
                  <a href="#" className="text-white/70 hover:text-white underline underline-offset-2 transition-colors">Privacy Policy</a>
                </span>
              </label>

              {/* Submit */}
              <button
                type="submit"
                disabled={loading}
                className="relative overflow-hidden mt-2 w-full flex items-center justify-center gap-2 px-6 py-3.5 rounded-xl bg-white text-[#050507] font-medium text-sm hover:bg-white/90 transition-all shadow-[0_8px_24px_rgba(255,255,255,0.15)] disabled:opacity-50 disabled:cursor-not-allowed cursor-pointer"
              >
                {loading ? 'Creating…' : 'Begin your journey'}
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
          </section>
        </div>
      </main>
      {termsOpen && (
        <Suspense fallback={null}>
          <TermsModal onClose={() => setTermsOpen(false)} />
        </Suspense>
      )}
    </div>
  );
}
