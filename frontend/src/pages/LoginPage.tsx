import { useState } from 'react';
import { useSearchParams } from 'react-router-dom';
import { safeInternalPath } from '@/lib/safePath';
import AuthShell from '@/components/auth/AuthShell';
import AuthFlow, { type AuthMode } from '@/components/auth/AuthFlow';
import { usePageMeta } from '@/lib/pageMeta';

const STATUS: Record<AuthMode, string> = {
  signin: 'Welcome back',
  forgot: 'Reset password',
  sent: 'Check your inbox',
  recovery: 'New password',
  invalid: 'Reset password',
  done: 'All set',
};

/** Sign in. "Forgot?" switches the SAME card into the reset flow — it does
 *  not navigate anywhere. See components/auth/AuthFlow.tsx for the modes. */
export default function LoginPage() {
  usePageMeta({ title: 'Sign in' });
  const [searchParams] = useSearchParams();
  const from = safeInternalPath(searchParams.get('from'));
  const [mode, setMode] = useState<AuthMode>('signin');

  return (
    <AuthShell status={STATUS[mode]}>
      <AuthFlow initialMode="signin" from={from} onModeChange={setMode} />
    </AuthShell>
  );
}
