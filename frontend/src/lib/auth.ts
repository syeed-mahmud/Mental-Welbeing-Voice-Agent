import { getSupabase, initSupabase } from './supabase';

async function getSupabaseOrInit() {
  const existing = getSupabase();
  if (existing) return existing;
  return initSupabase();
}

export async function signUp(opts: {
  email: string; password: string;
  firstName?: string; lastName?: string;
  age?: string | number; gender?: string;
}) {
  const sb = await getSupabaseOrInit();
  if (!sb) return { ok: false, error: 'auth not configured' };
  const fullName = [opts.firstName, opts.lastName].filter(Boolean).join(' ').trim();
  const meta: Record<string, unknown> = {};
  if (fullName) meta.full_name = fullName;
  if (opts.age !== null && opts.age !== undefined && opts.age !== '') {
    const n = Number(opts.age);
    if (Number.isFinite(n)) meta.age = n;
  }
  if (opts.gender) meta.gender = String(opts.gender).trim();
  const { data, error } = await sb.auth.signUp({ email: opts.email, password: opts.password, options: { data: meta } });
  if (error) return { ok: false, error: error.message };
  // data.session is null when email confirmation is required — caller
  // should branch on that and prompt the user to check their inbox.
  return { ok: true, user: data.user, session: data.session };
}

export async function signIn(opts: { email: string; password: string }) {
  const sb = await getSupabaseOrInit();
  if (!sb) return { ok: false, error: 'auth not configured' };
  const { data, error } = await sb.auth.signInWithPassword(opts);
  if (error) return { ok: false, error: error.message };
  if (!data.session) {
    return { ok: false, error: 'Sign in did not create a session. Please verify your email and try again.' };
  }
  return { ok: true, user: data.user, session: data.session };
}

export async function signInWithGoogle() {
  const sb = await getSupabaseOrInit();
  if (!sb) return { ok: false, error: 'auth not configured' };
  const { data, error } = await sb.auth.signInWithOAuth({
    provider: 'google',
    options: {
      redirectTo: `${window.location.origin}/`,
    },
  });
  if (error) return { ok: false, error: error.message };
  return { ok: true, url: data.url };
}

/** Start the Supabase password-recovery flow.
 *
 *  Supabase emails a link that returns to `redirectTo` with a one-time code;
 *  /reset-password exchanges it for a recovery session and lets the user set a
 *  new password via updatePassword(). Two things to know:
 *   - `redirectTo` MUST be on the project's allow-list (Supabase dashboard →
 *     Auth → URL Configuration → Redirect URLs), or Supabase silently falls
 *     back to the Site URL and the link lands on "/" with no handler.
 *   - The client uses flowType 'implicit', so the link works from any device
 *     (the session travels in the URL fragment). Each new request invalidates
 *     the previous link — users with several emails must open the newest.
 *  Supabase returns success whether or not the email exists — do not tell the
 *  user otherwise (prevents account enumeration). */
/** Turn Supabase's raw error strings into something a person can act on.
 *
 *  Two cases matter most here:
 *   - "email rate limit exceeded" — Supabase's built-in mailer allows only a
 *     couple of emails an hour across ALL auth mail. Shown raw, users assume
 *     the app is broken and retry, which burns the next hour too.
 *   - "Failed to fetch" — the network dropped the RESPONSE after the server
 *     had already acted. For sign-up that means the account may well exist
 *     and a confirmation email may already be on its way. */
export function friendlyAuthError(raw: string | undefined | null, context: 'signin' | 'signup' | 'reset' | 'update' = 'signin'): string {
  const m = (raw || '').toLowerCase();
  if (m.includes('rate limit')) {
    return 'Too many emails were sent in the last hour. Please wait a little while and try again.';
  }
  if (m.includes('failed to fetch') || m.includes('networkerror') || m.includes('load failed')) {
    if (context === 'signup') {
      return "The connection dropped before we got a reply. If a confirmation email arrives, your account was created — open the link and sign in. Otherwise, try again.";
    }
    if (context === 'reset') {
      return "The connection dropped before we got a reply. If a reset email arrives, it's valid — otherwise try again.";
    }
    return 'The connection dropped. Check your network and try again.';
  }
  if (m.includes('invalid login credentials')) return 'That email and password don\'t match. Try again, or reset your password.';
  if (m.includes('email not confirmed')) return 'Your email isn\'t confirmed yet. Open the confirmation link we sent you, then sign in.';
  if (m.includes('same password') || m.includes('different from the old')) return 'Choose a password you haven\'t used here before.';
  if (m.includes('password') && m.includes('at least')) return raw as string; // Supabase's own length message is fine
  return raw || 'Something went wrong. Please try again.';
}

export async function requestPasswordReset(email: string) {
  const sb = await getSupabaseOrInit();
  if (!sb) return { ok: false, error: 'auth not configured' };
  const redirectTo = `${window.location.origin}/reset-password`;
  const { error } = await sb.auth.resetPasswordForEmail(email.trim(), { redirectTo });
  if (error) return { ok: false, error: error.message };
  return { ok: true };
}

/** Set a new password for the currently signed-in (recovery) session. */
export async function updatePassword(password: string) {
  const sb = await getSupabaseOrInit();
  if (!sb) return { ok: false, error: 'auth not configured' };
  const { error } = await sb.auth.updateUser({ password });
  if (error) return { ok: false, error: error.message };
  return { ok: true };
}

export async function signOut() {
  const sb = await getSupabaseOrInit();
  if (!sb) return;
  await sb.auth.signOut();
}

export async function getSession() {
  const sb = await getSupabaseOrInit();
  if (!sb) return null;
  const { data } = await sb.auth.getSession();
  return data.session || null;
}

export async function getJwt() {
  const session = await getSession();
  return session ? session.access_token : null;
}

export async function requireAuth(redirectTo?: string) {
  const session = await getSession();
  if (!session) {
    window.location.href = redirectTo || '/login';
    return null;
  }
  return session;
}
