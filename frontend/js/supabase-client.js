/* Supabase client singleton for the static frontend.
 *
 * Loads after the UMD bundle from CDN and after /config.js (which sets
 * window.KENSHO_CONFIG). Exposes a global `kensho.supabase` for the
 * other helper scripts to use.
 *
 * If KENSHO_CONFIG is not present (e.g. someone opened the file with
 * file:// or the API server is not running), we expose a small stub that
 * throws on use, so failures are loud rather than mysteriously silent. */

(function () {
  const cfg = window.KENSHO_CONFIG;
  window.kensho = window.kensho || {};

  if (!cfg || !cfg.supabaseUrl || !cfg.supabaseAnonKey) {
    console.warn(
      "[kensho] runtime config missing — is /config.js reachable? " +
        "Auth and live data will not work."
    );
    window.kensho.supabase = null;
    return;
  }

  if (!window.supabase || !window.supabase.createClient) {
    console.error(
      "[kensho] @supabase/supabase-js failed to load. Check the CDN <script> tag."
    );
    window.kensho.supabase = null;
    return;
  }

  window.kensho.supabase = window.supabase.createClient(
    cfg.supabaseUrl,
    cfg.supabaseAnonKey,
    {
      auth: {
        // Persist the session in localStorage and auto-refresh.
        persistSession: true,
        autoRefreshToken: true,
        detectSessionInUrl: false,
      },
    }
  );
})();
