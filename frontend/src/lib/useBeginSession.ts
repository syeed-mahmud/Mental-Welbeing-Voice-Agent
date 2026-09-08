import { useCallback } from 'react';
import { useNavigate } from 'react-router-dom';
import { getSession } from '@/lib/auth';

/**
 * The one behaviour every "Begin a session" button on the landing page shares:
 * signed in → straight to /session; signed out → sign in first, then land on
 * /session (LoginPage honours `from`).
 *
 * Before this, the hero and the bottom CTA each had their own handler. The CTA
 * used `requireAuth()`, which redirects guests with a full page reload and, for
 * a signed-in user, returns the session and does nothing — so the button
 * appeared dead to anyone already logged in.
 */
export function useBeginSession() {
  const navigate = useNavigate();
  return useCallback(async () => {
    const session = await getSession();
    if (session) navigate('/session');
    else navigate(`/login?from=${encodeURIComponent('/session')}`);
  }, [navigate]);
}
