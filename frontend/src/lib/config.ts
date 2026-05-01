/** Runtime config — build-time VITE_* env vars are the primary source.
 *  Falls back to GET /api/config for local dev without VITE_ vars set. */

export interface KenshoConfig {
  supabaseUrl: string;
  supabaseAnonKey: string;
  livekitUrl: string;
  apiBaseUrl: string;
  agentName: string;
}

// Vite replaces import.meta.env.VITE_* at build time.
// Set these in Vercel project settings → Environment Variables.
// supabaseAnonKey and livekitUrl are safe to expose to the browser.
const BUILD_TIME: KenshoConfig = {
  supabaseUrl:     import.meta.env.VITE_SUPABASE_URL      || '',
  supabaseAnonKey: import.meta.env.VITE_SUPABASE_ANON_KEY || '',
  livekitUrl:      import.meta.env.VITE_LIVEKIT_URL       || '',
  apiBaseUrl:      import.meta.env.VITE_API_BASE_URL      || '',
  agentName:       import.meta.env.VITE_AGENT_NAME        || 'voice-support',
};

let _config: KenshoConfig | null = null;

export async function loadConfig(): Promise<KenshoConfig> {
  if (_config) return _config;

  // Happy path: Vite baked in the required keys at build time.
  if (BUILD_TIME.supabaseUrl && BUILD_TIME.supabaseAnonKey) {
    _config = { ...BUILD_TIME };
    return _config;
  }

  // Fallback: ask /api/config (Express proxy in local dev, or the
  // Vercel serverless function api/config.js in production when
  // VITE_* vars were not set at build time).
  try {
    const resp = await fetch('/api/config');
    if (resp.ok) {
      _config = { ...BUILD_TIME, ...(await resp.json()) };
    }
  } catch (err) {
    console.warn('[kensho] Failed to load /api/config:', err);
  }

  if (!_config) _config = { ...BUILD_TIME };
  return _config;
}

export function getConfig(): KenshoConfig | null {
  return _config;
}
