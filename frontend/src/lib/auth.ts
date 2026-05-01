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
