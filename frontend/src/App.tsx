import { Routes, Route, useLocation, Navigate, useSearchParams, useNavigate } from 'react-router-dom';
import { Suspense, lazy, useEffect, useRef, useState } from 'react';
import LandingPage from './pages/LandingPage';

/**
 * Every route except "/" is code-split. "/" stays a static import because it is
 * the one route rendered at build time (entry-server.tsx) and renderToString
 * does not resolve React.lazy.
 *
 * Each loader is kept next to its lazy component so the route can *preload* it:
 * AuthGate shows a spinner while it checks the session, and without preloading
 * the page chunk would only start downloading after that check finished — a
 * waterfall. Kicking off the import when the route matches overlaps the two.
 */
const loaders = {
  '/login': () => import('./pages/LoginPage'),
  '/signup': () => import('./pages/SignupPage'),
  '/profile': () => import('./pages/ProfilePage'),
  '/session': () => import('./pages/SessionPage'),
  '/reset-password': () => import('./pages/ResetPasswordPage'),
  '/docs': () => import('./pages/DocsPage'),
  '/docs/admin': () => import('./pages/DocsAdminPage'),
} as const;
const LoginPage = lazy(loaders['/login']);
const SignupPage = lazy(loaders['/signup']);
const ProfilePage = lazy(loaders['/profile']);
const SessionPage = lazy(loaders['/session']);
const ResetPasswordPage = lazy(loaders['/reset-password']);
const DocsPage = lazy(loaders['/docs']);
const DocsAdminPage = lazy(loaders['/docs/admin']);
const NotFoundPage = lazy(() => import('./pages/NotFoundPage'));

/** Same dark canvas AuthGate paints, minus the text, so nothing flashes twice. */
function RouteFallback() {
  return <div style={{ minHeight: '100vh', background: '#050507' }} />;
}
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

/** Route password-recovery arrivals to /reset-password no matter where
 *  Supabase dropped them.
 *
 *  Supabase only honours our `redirectTo` when it is on the project's
 *  Redirect URL allow-list; otherwise it falls back to the Site URL, which is
 *  "/". Observed in production: a recovery link landed on
 *  "/?error=access_denied&error_code=otp_expired…" and the landing page
 *  silently showed the dashboard. Two cases, both handled here:
 *    - error params on "/"  → /reset-password shows "this link can't be used"
 *    - a valid ?code= on "/" → the SDK exchanges it and fires PASSWORD_RECOVERY;
 *      we move to /reset-password so the user is actually asked for a password
 *  Belt-and-braces against the dashboard setting; the allow-list fix is still
 *  the right thing. */
function RecoveryRedirect() {
  const location = useLocation();
  const navigate = useNavigate();

  useEffect(() => {
    if (location.pathname === '/reset-password') return;

    const q = new URLSearchParams(location.search);
    const h = new URLSearchParams(location.hash.replace(/^#/, ''));
    const hasError = q.has('error_code') || h.has('error_code') || q.has('error_description') || h.has('error_description');
    const isRecoveryHash = h.get('type') === 'recovery';
    if (hasError || isRecoveryHash) {
      navigate({ pathname: '/reset-password', search: location.search, hash: location.hash }, { replace: true });
      return;
    }

    let unsubscribe: (() => void) | undefined;
    (async () => {
      const sb = getSupabase() ?? (await initSupabase());
      if (!sb) return;
      const { data } = sb.auth.onAuthStateChange((event) => {
        if (event === 'PASSWORD_RECOVERY') navigate('/reset-password', { replace: true });
      });
      unsubscribe = () => data.subscription.unsubscribe();
    })();
    return () => unsubscribe?.();
  }, [location.pathname, location.search, location.hash, navigate]);

  return null;
}

export default function App() {
  const location = useLocation();

  // Start fetching the matched route's chunk immediately (see `loaders`).
  useEffect(() => {
    loaders[location.pathname as keyof typeof loaders]?.();
  }, [location.pathname]);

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
    <>
    <RecoveryRedirect />
    <Suspense fallback={<RouteFallback />}>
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
        {/* Public; visibility is enforced by the database (docs_is_public). */}
        <Route path="/docs" element={<DocsPage />} />
        <Route path="/docs/admin" element={<AuthGate requireAuth={true}><DocsAdminPage /></AuthGate>} />
        <Route path="*" element={<NotFoundPage />} />
      </Routes>
    </Suspense>
    </>
  );
}
