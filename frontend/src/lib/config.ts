/** Runtime config fetched from the Express server's GET /config.js endpoint.
 *  In dev mode, Vite proxies this to localhost:3000. */

export interface KenshoConfig {
  supabaseUrl: string;
  supabaseAnonKey: string;
  livekitUrl: string;
  apiBaseUrl: string;
  agentName: string;
}

let _config: KenshoConfig | null = null;

export async function loadConfig(): Promise<KenshoConfig> {
  if (_config) return _config;

  // The Express server serves /config.js which sets window.KENSHO_CONFIG
  // We fetch and eval it to populate the global, then read it.
  try {
    const resp = await fetch('/config.js');
    const text = await resp.text();
    // Execute the script to set window.KENSHO_CONFIG
    const fn = new Function(text);
    fn();
    _config = (window as any).KENSHO_CONFIG || null;
  } catch {
    console.warn('[kensho] Failed to load /config.js');
  }

  if (!_config) {
    _config = {
      supabaseUrl: '',
      supabaseAnonKey: '',
      livekitUrl: '',
      apiBaseUrl: '',
      agentName: 'voice-support',
    };
  }

  return _config;
}

export function getConfig(): KenshoConfig | null {
  return _config;
}
