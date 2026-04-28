/* Auth helpers shared by Sign Up / Log In / Profile / Kensho.
 * All methods are no-ops when window.kensho.supabase is null (see
 * supabase-client.js). They return rich result objects so the calling
 * page can render its own error UI. */

(function () {
  window.kensho = window.kensho || {};

  function client() {
    return window.kensho.supabase;
  }

  /** Sign up via Supabase Auth. Forwards full_name, age, and gender as
   * user_metadata; the handle_new_user trigger persists them into
   * public.profiles. Returns { ok, error, user }. */
  async function signUp({ email, password, firstName, lastName, age, gender }) {
    const sb = client();
    if (!sb) return { ok: false, error: "auth not configured" };

    const fullName = [firstName, lastName].filter(Boolean).join(" ").trim();
    const meta = {};
    if (fullName) meta.full_name = fullName;
    if (age !== null && age !== undefined && age !== "") {
      const n = Number(age);
      if (Number.isFinite(n)) meta.age = n;
    }
    if (gender) meta.gender = String(gender).trim();

    const { data, error } = await sb.auth.signUp({
      email,
      password,
      options: { data: meta },
    });
    if (error) return { ok: false, error: error.message };
    return { ok: true, user: data.user };
  }

  /** Returns { ok, error, user }. */
  async function signIn({ email, password }) {
    const sb = client();
    if (!sb) return { ok: false, error: "auth not configured" };
    const { data, error } = await sb.auth.signInWithPassword({
      email,
      password,
    });
    if (error) return { ok: false, error: error.message };
    return { ok: true, user: data.user };
  }

  async function signOut() {
    const sb = client();
    if (!sb) return;
    await sb.auth.signOut();
  }

  /** Returns the current Supabase session, or null. */
  async function getSession() {
    const sb = client();
    if (!sb) return null;
    const { data } = await sb.auth.getSession();
    return data.session || null;
  }

  /** Convenience: the access_token JWT, or null. */
  async function getJwt() {
    const session = await getSession();
    return session ? session.access_token : null;
  }

  /** Page-level guard. If not signed in, redirect to redirectTo. */
  async function requireAuth(redirectTo) {
    const session = await getSession();
    if (!session) {
      const target = redirectTo || "auth/Log In.html";
      window.location.href = target;
      return null;
    }
    return session;
  }

  window.kensho.auth = {
    signUp,
    signIn,
    signOut,
    getSession,
    getJwt,
    requireAuth,
  };
})();
