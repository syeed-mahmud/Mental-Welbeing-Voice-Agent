import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { getSession } from '@/lib/auth';
import { getSupabase, initSupabase } from '@/lib/supabase';
import KenshoLogo from '@/components/KenshoLogo';

interface NavbarProps {
  variant?: 'dark' | 'light';
  onOpenAuth?: (view: 'login' | 'signup') => void;
}

const NAV_LINKS = [
  { href: '#how', label: 'How it works' },
  { href: '#agents', label: 'The team' },
  { href: '#capabilities', label: 'Features' },
  { to: '/session', label: 'A session' },
  { href: '#privacy', label: 'Privacy' },
] as const;

export default function Navbar({ variant = 'dark', onOpenAuth }: NavbarProps) {
  const [loggedIn, setLoggedIn] = useState(false);
  const [menuOpen, setMenuOpen] = useState(false);

  // Track auth state. A one-shot getSession() misses the post-login race
  // (esp. the OAuth code exchange after redirect back to "/"), leaving the
  // navbar stuck in the logged-out state. Subscribe so it self-corrects.
  useEffect(() => {
    let mounted = true;
    let unsubscribe: (() => void) | undefined;

    (async () => {
      const sb = getSupabase() ?? (await initSupabase());
      if (!mounted) return;

      if (sb) {
        const { data } = sb.auth.onAuthStateChange((_event, session) => {
          if (mounted) setLoggedIn(!!session);
        });
        unsubscribe = () => data.subscription.unsubscribe();
      }

      // Read current session after subscribing so nothing is missed
      const session = await getSession();
      if (mounted) setLoggedIn(!!session);
    })();

    return () => {
      mounted = false;
      unsubscribe?.();
    };
  }, []);

  // Lock body scroll while the mobile drawer is open
  useEffect(() => {
    document.body.style.overflow = menuOpen ? 'hidden' : '';
    return () => { document.body.style.overflow = ''; };
  }, [menuOpen]);

  return (
    <nav className="flex items-center justify-between w-full z-20">
      {/* Logo */}
      <KenshoLogo href="/" size="md" />

      {/* Centre nav links */}
      <div className="hidden md:flex items-center gap-10 text-sm text-white/60 font-medium bg-white/[0.02] border border-white/5 backdrop-blur-md px-8 py-2.5 rounded-full shadow-[inset_0_1px_1px_rgba(255,255,255,0.05)]">
        <a href="#how" className="text-white relative after:content-[''] after:absolute after:left-0 after:-bottom-1.5 after:w-full after:h-[1px] after:bg-white/80 transition-colors">How it works</a>
        <a href="#agents" className="hover:text-white transition-colors">The team</a>
        <a href="#capabilities" className="hover:text-white transition-colors">Features</a>
        <Link to="/session" className="hover:text-white transition-colors">A session</Link>
        <a href="#privacy" className="hover:text-white transition-colors">Privacy</a>
      </div>

      {/* Right side */}
      <div className="hidden md:flex items-center gap-3">
        {/* Language picker */}
        <button className="flex items-center gap-1.5 text-xs text-white/60 hover:text-white transition-colors px-3 py-2 rounded-full border border-white/5 bg-white/[0.02] backdrop-blur-md cursor-pointer">
          <iconify-icon icon="solar:global-linear" className="text-sm" />
          <span>EN</span>
        </button>

        {!loggedIn ? (
          <>
            <button
              onClick={() => onOpenAuth?.('login')}
              className="text-sm font-medium text-white/70 hover:text-white transition-colors cursor-pointer px-2 hidden sm:block"
            >
              Log in
            </button>
            <button
              onClick={() => onOpenAuth?.('signup')}
              className="relative overflow-hidden text-sm font-medium text-white/90 hover:text-white transition-all px-5 py-2.5 rounded-full border border-white/10 bg-white/[0.03] backdrop-blur-xl shadow-[inset_0_1px_1px_rgba(255,255,255,0.15)] group flex items-center gap-2 cursor-pointer"
            >
              Begin a session
              <div className="absolute inset-0 bg-gradient-to-r from-transparent via-white/5 to-transparent -translate-x-full group-hover:translate-x-full transition-transform duration-1000" />
              <iconify-icon icon="solar:arrow-right-linear" className="text-base opacity-0 -translate-x-2 group-hover:opacity-100 group-hover:translate-x-0 transition-all duration-300" />
            </button>
          </>
        ) : (
          <Link to="/profile" className="flex items-center gap-2 pl-2 pr-3 py-1.5 rounded-full border border-white/10 bg-white/[0.03] hover:bg-white/[0.08] backdrop-blur-md transition-all cursor-pointer">
            <div className="w-7 h-7 rounded-full bg-gradient-to-br from-sage-400 to-teal-500 flex items-center justify-center shadow-[0_2px_8px_rgba(255,255,255,0.1)] border border-white/10">
              <iconify-icon icon="solar:user-rounded-bold" className="text-white/90 text-[13px]" />
            </div>
            <span className="text-xs font-medium text-white/70">Profile</span>
          </Link>
        )}
      </div>

      {/* Mobile hamburger */}
      <button
        type="button"
        aria-label="Open menu"
        aria-expanded={menuOpen}
        className="md:hidden text-white/80 cursor-pointer p-1 -mr-1"
        onClick={() => setMenuOpen(true)}
      >
        <iconify-icon icon="solar:hamburger-menu-linear" className="text-2xl" />
      </button>

      {/* Mobile drawer */}
      <div
        className={`fixed inset-0 z-[60] md:hidden transition-opacity duration-300 ${
          menuOpen ? 'opacity-100' : 'opacity-0 pointer-events-none'
        }`}
      >
        {/* Backdrop */}
        <div
          className="absolute inset-0 bg-black/70 backdrop-blur-sm"
          onClick={() => setMenuOpen(false)}
        />

        {/* Panel */}
        <div
          className={`absolute top-0 right-0 h-full w-[82%] max-w-[340px] bg-[#0A0A0C]/95 backdrop-blur-2xl border-l border-white/10 shadow-[-20px_0_60px_rgba(0,0,0,0.6)] flex flex-col transition-transform duration-300 ease-out ${
            menuOpen ? 'translate-x-0' : 'translate-x-full'
          }`}
          style={{
            paddingTop: 'max(24px, env(safe-area-inset-top))',
            paddingBottom: 'max(24px, env(safe-area-inset-bottom))',
          }}
        >
          <div className="flex items-center justify-between px-6 pb-6">
            <KenshoLogo href="/" size="md" />
            <button
              type="button"
              aria-label="Close menu"
              className="text-white/70 hover:text-white transition-colors cursor-pointer p-1"
              onClick={() => setMenuOpen(false)}
            >
              <iconify-icon icon="solar:close-circle-linear" className="text-2xl" />
            </button>
          </div>

          {/* Links */}
          <div className="flex flex-col px-4 gap-1">
            {NAV_LINKS.map(link =>
              'to' in link ? (
                <Link
                  key={link.label}
                  to={link.to}
                  onClick={() => setMenuOpen(false)}
                  className="text-base text-white/80 hover:text-white hover:bg-white/[0.06] transition-colors rounded-xl px-4 py-3.5 min-h-[48px] flex items-center"
                >
                  {link.label}
                </Link>
              ) : (
                <a
                  key={link.label}
                  href={link.href}
                  onClick={() => setMenuOpen(false)}
                  className="text-base text-white/80 hover:text-white hover:bg-white/[0.06] transition-colors rounded-xl px-4 py-3.5 min-h-[48px] flex items-center"
                >
                  {link.label}
                </a>
              )
            )}
          </div>

          {/* Language picker */}
          <div className="px-4 mt-4">
            <div className="border-t border-white/10 pt-4">
              <button
                type="button"
                className="w-full flex items-center justify-between text-base text-white/80 hover:text-white hover:bg-white/[0.06] transition-colors rounded-xl px-4 py-3.5 min-h-[48px] cursor-pointer"
              >
                <span className="flex items-center gap-2.5">
                  <iconify-icon icon="solar:global-linear" className="text-lg" />
                  Language
                </span>
                <span className="text-sm text-white/50">EN</span>
              </button>
            </div>
          </div>

          {/* Auth actions pinned to bottom */}
          <div className="mt-auto px-4 pt-6 flex flex-col gap-3">
            {!loggedIn ? (
              <>
                <button
                  onClick={() => { setMenuOpen(false); onOpenAuth?.('login'); }}
                  className="text-base font-medium text-white/80 hover:text-white transition-colors rounded-xl px-4 py-3.5 min-h-[52px] border border-white/10 bg-white/[0.03] cursor-pointer"
                >
                  Log in
                </button>
                <button
                  onClick={() => { setMenuOpen(false); onOpenAuth?.('signup'); }}
                  className="text-base font-medium text-white rounded-xl px-4 py-3.5 min-h-[52px] border border-white/15 bg-white/[0.08] backdrop-blur-xl flex items-center justify-center gap-2 cursor-pointer"
                >
                  Begin a session
                  <iconify-icon icon="solar:arrow-right-linear" className="text-base" />
                </button>
              </>
            ) : (
              <Link
                to="/profile"
                onClick={() => setMenuOpen(false)}
                className="flex items-center gap-3 rounded-xl px-4 py-3.5 min-h-[52px] border border-white/10 bg-white/[0.03] hover:bg-white/[0.08] transition-all cursor-pointer"
              >
                <div className="w-8 h-8 rounded-full bg-gradient-to-br from-sage-400 to-teal-500 flex items-center justify-center border border-white/10">
                  <iconify-icon icon="solar:user-rounded-bold" className="text-white/90 text-sm" />
                </div>
                <span className="text-base font-medium text-white/80">Profile</span>
              </Link>
            )}
          </div>
        </div>
      </div>
    </nav>
  );
}
