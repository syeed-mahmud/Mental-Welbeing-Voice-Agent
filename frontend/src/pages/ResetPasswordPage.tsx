import { useState } from 'react';
import AuthShell from '@/components/auth/AuthShell';
import AuthFlow, { type AuthMode } from '@/components/auth/AuthFlow';
import { usePageMeta } from '@/lib/pageMeta';

const STATUS: Partial<Record<AuthMode, string>> = {
  recovery: 'New password',
  invalid: 'Reset password',
  forgot: 'Reset password',
  sent: 'Check your inbox',
  done: 'All set',
};

/** Landing page for the Supabase password-recovery email link.
 *
 *  Renders the SAME card as the sign-in page, in recovery mode: it shows the
 *  account email read off the recovery session, plus new-password and confirm
 *  fields. The SDK (detectSessionInUrl) reads the session from the URL
 *  fragment (#access_token=…&type=recovery) on its own; AuthFlow waits for it.
 *
 *  Deliberately mounted WITHOUT AuthGate in App.tsx: AuthGate(requireAuth=false)
 *  redirects signed-in users away, and a recovery session IS a session — the
 *  gate would bounce the user before they could set a password. */
export default function ResetPasswordPage() {
  usePageMeta({ title: 'New password' });
  const [mode, setMode] = useState<AuthMode>('recovery');

  return (
    <AuthShell status={STATUS[mode] ?? 'Reset password'} backTo="/login" backLabel="← Back to sign in">
      <AuthFlow initialMode="recovery" onModeChange={setMode} />
    </AuthShell>
  );
}
