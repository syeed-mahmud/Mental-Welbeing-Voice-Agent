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
    auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: false },
  });
  return _client;
}

export function getSupabase(): SupabaseClient | null {
  return _client;
}
