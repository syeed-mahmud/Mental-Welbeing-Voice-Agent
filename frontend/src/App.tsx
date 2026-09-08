import { Routes, Route, useLocation, Navigate, useSearchParams } from 'react-router-dom';
import { useEffect, useRef, useState } from 'react';
import LandingPage from './pages/LandingPage';
import LoginPage from './pages/LoginPage';
import SignupPage from './pages/SignupPage';
import ProfilePage from './pages/ProfilePage';
import SessionPage from './pages/SessionPage';
import ResetPasswordPage from './pages/ResetPasswordPage';
import { getSupabase, initSupabase } from './lib/supabase';
import { safeInternalPath } from './lib/safePath';

function AuthGate({
  requireAuth,
  children,
}: {
  requireAuth: boolean;
  children: React.ReactElement;
}) {
  const [status, setStatus] = useState<'loading' | 'authed' | 'guest'>('loading');
  const location = useLocation();
  const [searchParams] = useSearchParams();
  const from = safeInternalPath(searchParams.get('from'));
  const subRef = useRef<{ unsubscribe: () => void } | null>(null);

  useEffect(() => {
    let mounted = true;

    (async () => {
      // Use already-initialised client if available, otherwise init
      const sb = getSupabase() ?? (await initSupabase());
      if (!mounted || !sb) {
        if (mounted) setStatus('guest');
        return;
      }

      // Subscribe FIRST so we catch any auth state change that arrives
      // while getSession() is in-flight (handles post-login race condition)
      const { data } = sb.auth.onAuthStateChange((_event, session) => {
        if (mounted) setStatus(session ? 'authed' : 'guest');
      });
      subRef.current = data.subscription;

      // Then read the current session
      const { data: { session } } = await sb.auth.getSession();
      if (mounted) setStatus(session ? 'authed' : 'guest');
    })();

    return () => {
      mounted = false;
      subRef.current?.unsubscribe();
      subRef.current = null;
    };
  }, []);

  if (status === 'loading') {
    return (
      <div style={{ display: 'flex', alignItems: 'center', justifyContent: 'center', minHeight: '100vh', background: '#050507', color: '#fff' }}>
        <p>Checking authentication…</p>
      </div>
    );
  }

  if (requireAuth && status === 'guest') {
    return <Navigate to={`/login?from=${encodeURIComponent(location.pathname)}`} replace />;
  }

  if (!requireAuth && status === 'authed') {
    return <Navigate to={from} replace />;
  }

  return children;
}

export default function App() {
  const location = useLocation();

  useEffect(() => {
    const observer = new IntersectionObserver(
      (entries) => {
        entries.forEach((entry) => {
          if (entry.isIntersecting) {
            entry.target.classList.add('is-in');
          }
        });
      },
      { threshold: 0.1 }
    );

    const reveals = document.querySelectorAll('.k-reveal');
    reveals.forEach((el) => observer.observe(el));

    return () => observer.disconnect();
  }, [location.pathname]); // Re-run when route changes

  return (
    <Routes>
      <Route path="/" element={<LandingPage />} />
      <Route path="/login" element={<AuthGate requireAuth={false}><LoginPage /></AuthGate>} />
      <Route path="/signup" element={<AuthGate requireAuth={false}><SignupPage /></AuthGate>} />
      {/* No AuthGate on purpose: the recovery link creates a session, and
          AuthGate(requireAuth=false) would redirect the user away before they
          could set a new password. The page handles both states itself. */}
      <Route path="/reset-password" element={<ResetPasswordPage />} />
      <Route path="/profile" element={<AuthGate requireAuth={true}><ProfilePage /></AuthGate>} />
      <Route path="/session" element={<AuthGate requireAuth={true}><SessionPage /></AuthGate>} />
    </Routes>
  );
}
