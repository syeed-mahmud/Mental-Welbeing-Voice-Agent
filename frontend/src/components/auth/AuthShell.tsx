import { ReactNode } from 'react';
import { Link } from 'react-router-dom';
import KenshoLogo from '@/components/KenshoLogo';

/** Page chrome shared by every auth surface — sign in, forgot password, and
 *  the password-reset landing from the email link. One shell means those three
 *  states are guaranteed to look identical; before this, the login page and the
 *  reset page each carried their own copy of the background, frame, header and
 *  card, and drifted. */
export default function AuthShell({
  status,
  backTo = '/',
  backLabel = '← Back to home',
  children,
}: {
  /** Small label in the top bar, e.g. "Welcome back" / "Reset password". */
  status: string;
  backTo?: string;
  backLabel?: string;
  children: ReactNode;
}) {
  return (
    <div className="min-h-screen bg-[#050507] text-white relative overflow-hidden flex flex-col font-sans">
      {/* Background overlays (mirrors hero) */}
      <div className="fixed inset-0 -z-30 bg-black">
        <div className="absolute inset-0 bg-[radial-gradient(circle_at_center,transparent_0%,#050507_100%)] opacity-90 z-10" />
        <div className="absolute inset-0 bg-gradient-to-b from-[#050507]/20 via-transparent to-[#050507] opacity-90 z-10" />
      </div>

      {/* Diagonal texture */}
      <div
        className="fixed inset-0 pointer-events-none -z-10 opacity-[0.02]"
        style={{ backgroundImage: 'repeating-linear-gradient(45deg, #ffffff 0, #ffffff 1px, transparent 1px, transparent 12px)' }}
      />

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
          <span>{status}</span>
          <Link to={backTo} className="text-white/60 hover:text-white transition-colors ml-2">{backLabel}</Link>
        </div>
      </header>

      {/* Main: two-column card */}
      <main className="flex-1 flex items-center justify-center px-6 py-10 md:px-16">
        <div className="w-full max-w-[920px] grid grid-cols-1 md:grid-cols-2 rounded-2xl overflow-hidden border border-white/[0.07] bg-white/[0.02] backdrop-blur-3xl shadow-[0_8px_32px_rgba(0,0,0,0.5),inset_0_1px_1px_rgba(255,255,255,0.08)]">
          {/* Form side — supplied by the page */}
          <section className="p-8 md:p-12 flex flex-col justify-center md:min-h-[560px]">
            {children}
          </section>

          {/* Art side */}
          <section className="hidden md:flex flex-col items-center justify-center p-12 bg-white/[0.02] border-l border-white/[0.06] relative overflow-hidden">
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
