/** Runtime config fetched from the Express server's GET /api/config endpoint.
 *  In dev mode, Vite proxies this to localhost:3000. */

export interface KenshoConfig {
  supabaseUrl: string;
  supabaseAnonKey: string;
  livekitUrl: string;
  apiBaseUrl: string;
  agentName: string;
}

const DEFAULTS: KenshoConfig = {
  supabaseUrl: '',
  supabaseAnonKey: '',
  livekitUrl: '',
  apiBaseUrl: '',
  agentName: 'voice-support',
};

let _config: KenshoConfig | null = null;

export async function loadConfig(): Promise<KenshoConfig> {
  if (_config) return _config;

  try {
    const resp = await fetch('/api/config');
    if (resp.ok) {
      _config = { ...DEFAULTS, ...(await resp.json()) };
    }
  } catch (err) {
    console.warn('[kensho] Failed to load /api/config:', err);
  }

  if (!_config) _config = { ...DEFAULTS };
  return _config;
}

export function getConfig(): KenshoConfig | null {
  return _config;
}
