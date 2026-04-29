import { useEffect, useState } from 'react';
import { Link } from 'react-router-dom';
import { getSession } from '@/lib/auth';

interface NavbarProps {
  variant?: 'dark' | 'light';
  onOpenAuth?: (view: 'login' | 'signup') => void;
}

export default function Navbar({ variant = 'dark', onOpenAuth }: NavbarProps) {
  const [loggedIn, setLoggedIn] = useState(false);

  useEffect(() => {
    getSession().then(s => setLoggedIn(!!s));
  }, []);

  return (
    <nav className="flex items-center justify-between w-full z-20">
      {/* Logo */}
      <a href="#hero" className="flex items-center gap-2.5 text-white cursor-pointer group">
        <iconify-icon icon="solar:soundwave-circle-linear" className="text-xl md:text-2xl text-white/80 group-hover:text-white transition-colors" />
        <span className="font-medium tracking-wide text-sm md:text-base">Kensho</span>
      </a>

      {/* Centre nav links */}
      <div className="hidden md:flex items-center gap-10 text-sm text-white/60 font-medium bg-white/[0.02] border border-white/5 backdrop-blur-md px-8 py-2.5 rounded-full shadow-[inset_0_1px_1px_rgba(255,255,255,0.05)]">
        <a href="#how" className="text-white relative after:content-[''] after:absolute after:left-0 after:-bottom-1.5 after:w-full after:h-[1px] after:bg-white/80 transition-colors">How it works</a>
        <a href="#agents" className="hover:text-white transition-colors">The team</a>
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
      <div className="md:hidden text-white/80 cursor-pointer" onClick={() => onOpenAuth?.('login')}>
        <iconify-icon icon="solar:hamburger-menu-linear" className="text-2xl" />
      </div>
    </nav>
  );
}
