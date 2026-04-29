import { Routes, Route, useLocation, Navigate } from 'react-router-dom';
import { useEffect, useState } from 'react';
import LandingPage from './pages/LandingPage';
import LoginPage from './pages/LoginPage';
import SignupPage from './pages/SignupPage';
import ProfilePage from './pages/ProfilePage';
import SessionPage from './pages/SessionPage';
import { getSession } from './lib/auth';

function AuthGate({
  requireAuth,
  children,
}: {
  requireAuth: boolean;
  children: React.ReactElement;
}) {
  const [status, setStatus] = useState<'loading' | 'authed' | 'guest'>('loading');

  useEffect(() => {
    let mounted = true;
    (async () => {
      const session = await getSession();
      if (!mounted) return;
      setStatus(session ? 'authed' : 'guest');
    })();

    return () => {
      mounted = false;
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
    return <Navigate to="/login" replace />;
  }

  if (!requireAuth && status === 'authed') {
    return <Navigate to="/session" replace />;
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
      <Route path="/profile" element={<AuthGate requireAuth={true}><ProfilePage /></AuthGate>} />
      <Route path="/session" element={<AuthGate requireAuth={true}><SessionPage /></AuthGate>} />
    </Routes>
  );
}
