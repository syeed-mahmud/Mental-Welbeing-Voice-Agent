import { createClient, SupabaseClient } from '@supabase/supabase-js';
import { loadConfig } from './config';

let _client: SupabaseClient | null = null;

export async function initSupabase(): Promise<SupabaseClient | null> {
  if (_client) return _client;
  const cfg = await loadConfig();
  if (!cfg.supabaseUrl || !cfg.supabaseAnonKey) {
    console.warn('[kensho] Supabase config missing — auth will not work.');
    return null;
  }
  _client = createClient(cfg.supabaseUrl, cfg.supabaseAnonKey, {
    auth: {
      persistSession: true,
      autoRefreshToken: true,
      // Required: after Google OAuth or an email link (password reset, magic
      // link), Supabase returns the session in the URL fragment
      // (`#access_token=…&type=recovery`). The SDK only picks it up when this
      // is true.
      detectSessionInUrl: true,
      // 'implicit', deliberately. PKCE keeps a code verifier in the browser
      // that REQUESTED the link, so a password reset requested on a laptop
      // and opened on a phone dead-ends — observed in production. Implicit
      // carries the session in the fragment, which works from any device.
      // Trade-off: the fragment sits in that browser's history until the SDK
      // strips it; it is never sent to a server. For a single-use, 1-hour
      // reset link that is the accepted consumer-app trade.
      flowType: 'implicit',
    },
  });
  return _client;
}

export function getSupabase(): SupabaseClient | null {
  return _client;
}
